"""Offline map tile cache (P5, item 116) — cached map tiles, NOT routing.

What this module IS: an offline cache for OpenStreetMap raster tiles
("slippy map" tiles). While online, Peter downloads the tiles for an
area the user names; later, with networking off, the cached tiles are
served from the user's local profile directory. A tile cache lets the
phone show a map with no connection — it does not tell the user how to
get anywhere.

What this module is NOT — the documented gap: there is NO offline
routing here. No routing engine (OSRM, Valhalla, GraphHopper, or a
bundled road graph) exists in this repo, and none is implemented by
this module. Turn-by-turn directions still need the online Google Maps
directions tool (``peter/tools/directions.py`` / ``peter.skills``
``directions``). Closing that gap needs a routing engine plus an
offline road-graph download, which is a separate, much larger item;
do not present cached tiles as "offline navigation".

Tiles come from OpenStreetMap's tile server under the OpenStreetMap
tile usage policy (https://operations.osmfoundation.org/policies/tiles/):
a valid ``User-Agent`` identifying this application is sent on every
request, downloads are sequential and only for areas the user
explicitly asks to cache, bulk scraping is not done, and every use of
the tiles must carry the attribution "© OpenStreetMap contributors"
(see :data:`ATTRIBUTION`). Tiles are stored under the user's local
profile directory (``~/.peter/profile/offline_maps/`` by default,
``PETER_PROFILE_DIR`` overrides it) — never in the repo — with a size
cap and least-recently-used eviction, so the cache cannot grow
without bound on a phone.

Storage layout (all paths under the cache root)::

    tiles/<z>/<x>/<y>.png      one PNG per tile
    areas/<slug>.json          saved cached-area definitions

The tile fetcher is injectable (``fetcher`` argument) so tests can
prove the offline path without any network: a cache hit is served
with networking disabled and the fetcher is never called.
"""

from __future__ import annotations

import http.client
import json
import logging
import math
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any

from .knowledge import profile_dir as _profile_dir

log = logging.getLogger(__name__)

#: Attribution that must accompany any display of these tiles.
ATTRIBUTION = "© OpenStreetMap contributors"

#: Tile server base URL (OpenStreetMap's own tile server).
TILE_URL_TEMPLATE = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"

#: User-Agent sent on every tile request, per the OSM tile usage
#: policy (must identify the application; no personal data in it).
USER_AGENT = "PETER-voice-assistant/4.1 (offline tile cache)"

#: Default cache size cap: 256 MiB of tiles.
DEFAULT_MAX_BYTES = 256 * 1024 * 1024

#: Highest zoom the cache will store (OSM serves 0-19).
MAX_ZOOM = 19

#: Refuse to pre-download an area needing more tiles than this:
#: a guard against an accidental whole-city / whole-country download
#: (a bulk download the tile usage policy forbids).
MAX_AREA_TILES = 10_000

#: PNG signature; a downloaded tile that is not a PNG is a bad
#: response (error page, captive portal) and is never cached.
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

#: Directory names inside the profile dir.
_TILES_DIRNAME = "tiles"
_AREAS_DIRNAME = "areas"


# ---------------------------------------------------------------- tile math

def latlon_to_tile(lat: float, lon: float, zoom: int) -> tuple[int, int]:
    """Slippy-map tile ``(x, y)`` containing ``lat``/``lon`` at ``zoom``.

    Standard Web Mercator math. Raises :class:`ValueError` for an
    out-of-range latitude, longitude, or zoom (0..19).
    """
    _check_zoom(zoom)
    if not -90.0 <= lat <= 90.0:
        raise ValueError(f"latitude out of range: {lat!r}")
    if not -180.0 <= lon <= 180.0:
        raise ValueError(f"longitude out of range: {lon!r}")
    lat_rad = math.radians(lat)
    n = 2.0 ** zoom
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return min(max(x, 0), int(n) - 1), min(max(y, 0), int(n) - 1)


def tile_to_bbox(x: int, y: int, zoom: int) -> tuple[float, float, float, float]:
    """Bounding box ``(min_lat, min_lon, max_lat, max_lon)`` of a tile."""
    _check_tile(x, y, zoom)
    n = 2.0 ** zoom

    def _lon(tx: int) -> float:
        return tx / n * 360.0 - 180.0

    def _lat(ty: int) -> float:
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * ty / n))))

    return _lat(y + 1), _lon(x), _lat(y), _lon(x + 1)


def tile_url(z: int, x: int, y: int) -> str:
    """Download URL for one tile."""
    _check_tile(x, y, z)
    return TILE_URL_TEMPLATE.format(z=z, x=x, y=y)


def _check_zoom(zoom: int) -> None:
    if not isinstance(zoom, int) or isinstance(zoom, bool) or not 0 <= zoom <= MAX_ZOOM:
        raise ValueError(f"zoom must be an int in 0..{MAX_ZOOM}, got {zoom!r}")


def _check_tile(x: int, y: int, zoom: int) -> None:
    _check_zoom(zoom)
    n = 2 ** zoom
    if not isinstance(x, int) or isinstance(x, bool) or not 0 <= x < n:
        raise ValueError(f"tile x out of range for zoom {zoom}: {x!r}")
    if not isinstance(y, int) or isinstance(y, bool) or not 0 <= y < n:
        raise ValueError(f"tile y out of range for zoom {zoom}: {y!r}")


# ---------------------------------------------------------------- fetching

def default_fetcher(url: str, timeout_s: float = 30.0) -> bytes:
    """Download one tile with the identifying User-Agent.

    Raises on any HTTP/network failure; the caller decides what a
    failure means (a failed tile is never cached).
    """
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # nosec B310 -- URL always comes from tile_url(): fixed https template + validated int coords
            if resp.status != 200:
                raise IOError(f"tile server returned HTTP {resp.status} for {url}")
            return resp.read()
    except urllib.error.HTTPError as exc:
        raise IOError(f"tile server returned HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise IOError(f"tile download failed for {url}: {exc}") from exc


# ---------------------------------------------------------------- cache

def default_cache_root() -> str:
    """``<profile dir>/offline_maps`` — tiles live outside the repo."""
    return os.path.join(_profile_dir(), "offline_maps")


class TileCache:
    """An offline tile cache with a size cap and LRU eviction.

    ``cache_dir`` defaults to ``<profile>/offline_maps``; tests point
    it at a temp dir. ``max_bytes`` caps total stored tile bytes
    (default 256 MiB). ``fetcher`` is ``default_fetcher`` unless a
    test injects a fake; it takes a URL and returns PNG bytes (or
    raises). ``min_interval_s`` inserts a pause between downloads in
    area pre-downloads (politeness to the tile server; 0 by default).
    """

    def __init__(
        self,
        cache_dir: str | None = None,
        max_bytes: int = DEFAULT_MAX_BYTES,
        fetcher=None,
        min_interval_s: float = 0.0,
    ):
        self.cache_dir = cache_dir or default_cache_root()
        self.tiles_dir = os.path.join(self.cache_dir, _TILES_DIRNAME)
        self.areas_dir = os.path.join(self.cache_dir, _AREAS_DIRNAME)
        if max_bytes <= 0:
            raise ValueError(f"max_bytes must be positive, got {max_bytes!r}")
        self.max_bytes = int(max_bytes)
        self.fetcher = fetcher or default_fetcher
        self.min_interval_s = float(min_interval_s)
        self._last_fetch_at = 0.0

    # -- paths ---------------------------------------------------

    def tile_path(self, z: int, x: int, y: int) -> str:
        """Filesystem path of a tile (may not exist yet)."""
        _check_tile(x, y, z)
        return os.path.join(self.tiles_dir, str(z), str(x), f"{y}.png")

    # -- reads ---------------------------------------------------

    def has_tile(self, z: int, x: int, y: int) -> bool:
        """True when the tile is already cached on disk."""
        return os.path.isfile(self.tile_path(z, x, y))

    def get_tile(
        self, z: int, x: int, y: int, *, allow_network: bool = True
    ) -> bytes | None:
        """Serve one tile: cache hit first, else download if allowed.

        With ``allow_network=False`` this never touches the network:
        a hit returns the cached PNG bytes, a miss returns None. A
        downloaded tile is validated as a PNG before it is stored; a
        failed download or a non-PNG response returns None and caches
        nothing. A cache hit refreshes the file's mtime (LRU recency).
        """
        path = self.tile_path(z, x, y)
        if os.path.isfile(path):
            try:
                with open(path, "rb") as fh:
                    data = fh.read()
            except OSError:
                log.warning("cached tile unreadable: %s", path)
                return None
            if data.startswith(_PNG_MAGIC):
                os.utime(path, None)  # mark recently used
                return data
            log.warning("cached tile is not a PNG, ignoring: %s", path)
            return None
        if not allow_network:
            return None
        return self._download_and_store(z, x, y, path)

    # -- writes --------------------------------------------------

    def _download_and_store(self, z: int, x: int, y: int, path: str) -> bytes | None:
        url = tile_url(z, x, y)
        wait = self.min_interval_s - (time.monotonic() - self._last_fetch_at)
        if wait > 0:
            time.sleep(wait)
        try:
            data = self.fetcher(url)
        except (OSError, RuntimeError, ValueError, AttributeError, TypeError, http.client.HTTPException) as exc:
            # Fetcher failure: no cache, no crash.
            log.warning("tile download failed (%s): %s", url, exc)
            return None
        finally:
            self._last_fetch_at = time.monotonic()
        if not isinstance(data, bytes) or not data.startswith(_PNG_MAGIC):
            log.warning("tile response for %s is not a PNG, not cached", url)
            return None
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp_path = f"{path}.tmp-{os.getpid()}"
        try:
            with open(tmp_path, "wb") as fh:
                fh.write(data)
            os.replace(tmp_path, path)  # atomic publish
        except OSError:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            log.warning("could not store tile %s", path)
            return None
        self._evict_to_fit()
        return data

    def _iter_tiles(self) -> list[tuple[float, str, int]]:
        """``(mtime, path, size)`` for every cached tile file."""
        found: list[tuple[float, str, int]] = []
        if not os.path.isdir(self.tiles_dir):
            return found
        for root, _dirs, files in os.walk(self.tiles_dir):
            for name in files:
                if not name.endswith(".png"):
                    continue
                path = os.path.join(root, name)
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                found.append((st.st_mtime, path, st.st_size))
        return found

    def _evict_to_fit(self) -> int:
        """Delete least-recently-used tiles until under the cap.

        Returns the number of tiles evicted. The tile just written is
        never evicted by its own store (it is the newest file) unless
        a single tile alone exceeds the cap, in which case it is
        removed too — a cache that cannot hold one tile holds nothing.
        """
        tiles = self._iter_tiles()
        total = sum(size for _mt, _p, size in tiles)
        evicted = 0
        tiles.sort(key=lambda item: item[0])  # oldest first
        while total > self.max_bytes and tiles:
            _mt, path, size = tiles.pop(0)
            try:
                os.remove(path)
            except OSError:
                continue
            total -= size
            evicted += 1
        self._prune_empty_dirs()
        return evicted

    def _prune_empty_dirs(self) -> None:
        if not os.path.isdir(self.tiles_dir):
            return
        for root, dirs, _files in os.walk(self.tiles_dir, topdown=False):
            for d in dirs:
                path = os.path.join(root, d)
                try:
                    os.rmdir(path)
                except OSError:
                    pass  # not empty — fine

    # -- stats ---------------------------------------------------

    def cache_size_bytes(self) -> int:
        """Total bytes currently stored as tiles."""
        return sum(size for _mt, _p, size in self._iter_tiles())

    def tile_count(self) -> int:
        """Number of tiles currently cached."""
        return len(self._iter_tiles())

    def clear(self) -> int:
        """Delete every cached tile. Returns the number removed."""
        tiles = self._iter_tiles()
        removed = 0
        for _mt, path, _size in tiles:
            try:
                os.remove(path)
                removed += 1
            except OSError:
                pass
        self._prune_empty_dirs()
        return removed


# ---------------------------------------------------------------- areas

def slugify_area_name(name: str) -> str:
    """Filesystem-safe slug for a cached-area name."""
    slug = re.sub(r"[^a-z0-9_-]+", "-", name.strip().lower())
    slug = slug.strip("-")
    if not slug:
        raise ValueError("area name must contain a letter or digit")
    return slug


class CachedArea:
    """A named area to keep offline: bounding box + zoom range.

    ``min_zoom``/``max_zoom`` bound the detail cached (higher zoom =
    more tiles). :func:`tiles_for_area` lists every tile the area
    needs; :func:`predownload_area` fetches the missing ones.
    """

    def __init__(
        self,
        name: str,
        min_lat: float,
        min_lon: float,
        max_lat: float,
        max_lon: float,
        min_zoom: int = 12,
        max_zoom: int = 16,
    ):
        if not name or not name.strip():
            raise ValueError("area name must not be empty")
        if not -90.0 <= min_lat <= 90.0 or not -90.0 <= max_lat <= 90.0:
            raise ValueError("area latitudes must be in -90..90")
        if not -180.0 <= min_lon <= 180.0 or not -180.0 <= max_lon <= 180.0:
            raise ValueError("area longitudes must be in -180..180")
        if min_lat >= max_lat or min_lon >= max_lon:
            raise ValueError("area min bounds must be below max bounds")
        _check_zoom(min_zoom)
        _check_zoom(max_zoom)
        if min_zoom > max_zoom:
            raise ValueError("min_zoom must not exceed max_zoom")
        self.name = name.strip()
        self.min_lat = min_lat
        self.min_lon = min_lon
        self.max_lat = max_lat
        self.max_lon = max_lon
        self.min_zoom = min_zoom
        self.max_zoom = max_zoom

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "min_lat": self.min_lat,
            "min_lon": self.min_lon,
            "max_lat": self.max_lat,
            "max_lon": self.max_lon,
            "min_zoom": self.min_zoom,
            "max_zoom": self.max_zoom,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CachedArea":
        return cls(
            name=data["name"],
            min_lat=float(data["min_lat"]),
            min_lon=float(data["min_lon"]),
            max_lat=float(data["max_lat"]),
            max_lon=float(data["max_lon"]),
            min_zoom=int(data["min_zoom"]),
            max_zoom=int(data["max_zoom"]),
        )


def tiles_for_area(area: CachedArea) -> list[tuple[int, int, int]]:
    """Every ``(z, x, y)`` tile the area needs, zoom by zoom.

    Raises :class:`ValueError` when the area would need more than
    :data:`MAX_AREA_TILES` tiles — the caller should narrow the box
    or the zoom range instead of bulk-downloading a huge region.
    """
    tiles: list[tuple[int, int, int]] = []
    for zoom in range(area.min_zoom, area.max_zoom + 1):
        x0, y0 = latlon_to_tile(area.max_lat, area.min_lon, zoom)
        x1, y1 = latlon_to_tile(area.min_lat, area.max_lon, zoom)
        for x in range(min(x0, x1), max(x0, x1) + 1):
            for y in range(min(y0, y1), max(y0, y1) + 1):
                tiles.append((zoom, x, y))
    if len(tiles) > MAX_AREA_TILES:
        raise ValueError(
            f"area {area.name!r} needs {len(tiles)} tiles, over the "
            f"{MAX_AREA_TILES} cap — narrow the box or zoom range"
        )
    return tiles


def predownload_area(
    area: CachedArea, cache: TileCache, *, allow_network: bool = True
) -> dict:
    """Download every missing tile of ``area`` into ``cache``.

    Returns a report: ``requested`` (tiles in the area),
    ``already_cached``, ``downloaded``, ``failed``, ``bytes`` (bytes
    downloaded this run). With ``allow_network=False`` nothing is
    fetched and every missing tile counts as ``failed``. Downloads are
    sequential (one request at a time, per the tile usage policy).
    """
    tiles = tiles_for_area(area)
    report: dict[str, Any] = {
        "area": area.name,
        "requested": len(tiles),
        "already_cached": 0,
        "downloaded": 0,
        "failed": 0,
        "bytes": 0,
    }
    for z, x, y in tiles:
        if cache.has_tile(z, x, y):
            report["already_cached"] += 1
            continue
        data = cache.get_tile(z, x, y, allow_network=allow_network)
        if data is None:
            report["failed"] += 1
        else:
            report["downloaded"] += 1
            report["bytes"] += len(data)
    return report


def coverage(area: CachedArea, cache: TileCache) -> dict:
    """How much of ``area`` is cached: counts, bytes, and fraction.

    ``fraction`` is ``cached / total`` (0.0 when the area has no
    tiles, which cannot happen for a valid area). ``bytes_cached``
    is the on-disk size of the cached tiles of this area.
    """
    tiles = tiles_for_area(area)
    cached = 0
    bytes_cached = 0
    for z, x, y in tiles:
        path = cache.tile_path(z, x, y)
        if os.path.isfile(path):
            cached += 1
            try:
                bytes_cached += os.path.getsize(path)
            except OSError:
                pass
    total = len(tiles)
    return {
        "area": area.name,
        "total": total,
        "cached": cached,
        "missing": total - cached,
        "fraction": (cached / total) if total else 0.0,
        "bytes_cached": bytes_cached,
    }


# ---------------------------------------------------------------- persistence

def save_area(area: CachedArea, cache: TileCache) -> str:
    """Save an area definition as JSON under the cache dir.

    Returns the path written. Area definitions are small metadata
    (no tiles, no personal data beyond the name the user chose).
    """
    os.makedirs(cache.areas_dir, exist_ok=True)
    path = os.path.join(cache.areas_dir, f"{slugify_area_name(area.name)}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(area.to_dict(), fh, indent=2)
    return path


def list_areas(cache: TileCache) -> list[CachedArea]:
    """Saved area definitions, sorted by name (empty list if none)."""
    areas: list[CachedArea] = []
    if not os.path.isdir(cache.areas_dir):
        return areas
    for name in sorted(os.listdir(cache.areas_dir)):
        if not name.endswith(".json"):
            continue
        path = os.path.join(cache.areas_dir, name)
        try:
            with open(path, encoding="utf-8") as fh:
                areas.append(CachedArea.from_dict(json.load(fh)))
        except (OSError, ValueError, KeyError, TypeError):
            log.warning("ignoring unreadable area file: %s", path)
    areas.sort(key=lambda a: a.name)
    return areas


def load_area(name: str, cache: TileCache) -> CachedArea | None:
    """Load one saved area by name, or None when not saved."""
    path = os.path.join(cache.areas_dir, f"{slugify_area_name(name)}.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return CachedArea.from_dict(json.load(fh))


__all__ = [
    "ATTRIBUTION",
    "CachedArea",
    "DEFAULT_MAX_BYTES",
    "MAX_AREA_TILES",
    "MAX_ZOOM",
    "TILE_URL_TEMPLATE",
    "USER_AGENT",
    "TileCache",
    "coverage",
    "default_cache_root",
    "default_fetcher",
    "latlon_to_tile",
    "list_areas",
    "load_area",
    "predownload_area",
    "save_area",
    "slugify_area_name",
    "tile_to_bbox",
    "tile_url",
    "tiles_for_area",
]

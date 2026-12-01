"""Tests for peter.offline_maps (P5, item 116): offline tile cache.

Run:  python -m pytest tests/test_p5_offline_maps.py -q -p no:cacheprovider

No network is used anywhere here: the tile HTTP layer is always a
fake fetcher (or a monkeypatched urlopen). The offline path is proved
by a fetcher that raises if it is ever called.
"""

import json
import os

import pytest

from peter import offline_maps
from peter.offline_maps import (
    ATTRIBUTION,
    USER_AGENT,
    CachedArea,
    TileCache,
    coverage,
    default_cache_root,
    default_fetcher,
    latlon_to_tile,
    list_areas,
    load_area,
    predownload_area,
    save_area,
    tile_to_bbox,
    tile_url,
    tiles_for_area,
)

# A minimal valid PNG (signature + filler): 108 bytes.
FAKE_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
GARBAGE = b"this is not a png at all"


class FakeFetcher:
    """Stand-in for the tile HTTP layer: records URLs, returns PNGs."""

    def __init__(self, payload: bytes = FAKE_PNG):
        self.payload = payload
        self.urls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.urls.append(url)
        return self.payload


class ExplodingFetcher:
    """Fails the test if the network is ever touched."""

    def __init__(self):
        self.calls = 0

    def __call__(self, url: str) -> bytes:
        self.calls += 1
        raise AssertionError(f"network used while offline: {url}")


class FailingFetcher:
    """Simulates a dead tile server."""

    def __call__(self, url: str) -> bytes:
        raise IOError("tile server down")


@pytest.fixture()
def cache(tmp_path):
    return TileCache(cache_dir=str(tmp_path / "maps"), fetcher=FakeFetcher())


@pytest.fixture()
def small_area():
    # ~2 km box around Example City; zooms 14-15 keep the tile count small.
    return CachedArea("example city-test", 28.59, 77.32, 28.61, 77.34,
                       min_zoom=14, max_zoom=15)


# ------------------------------------------------------------- tile math

def test_latlon_to_tile_known_values() -> None:
    assert latlon_to_tile(0.0, 0.0, 0) == (0, 0)
    assert latlon_to_tile(0.0, 0.0, 1) == (1, 1)
    assert latlon_to_tile(85.0511, -180.0, 2) == (0, 0)
    # Example City is in one tile at zoom 15; the tile contains the point.
    x, y = latlon_to_tile(28.60, 77.33, 15)
    min_lat, min_lon, max_lat, max_lon = tile_to_bbox(x, y, 15)
    assert min_lat <= 28.60 <= max_lat
    assert min_lon <= 77.33 <= max_lon


def test_tile_to_bbox_round_trip() -> None:
    for z, x, y in ((0, 0, 0), (5, 10, 12), (15, 23200, 14200)):
        min_lat, min_lon, max_lat, max_lon = tile_to_bbox(x, y, z)
        assert min_lat < max_lat and min_lon < max_lon
        cx, cy = latlon_to_tile((min_lat + max_lat) / 2,
                                (min_lon + max_lon) / 2, z)
        assert (cx, cy) == (x, y)


def test_tile_url_format() -> None:
    assert tile_url(15, 23200, 14200) == (
        "https://tile.openstreetmap.org/15/23200/14200.png")


def test_invalid_zoom_and_tiles_rejected() -> None:
    with pytest.raises(ValueError):
        latlon_to_tile(0.0, 0.0, 20)
    with pytest.raises(ValueError):
        latlon_to_tile(0.0, 0.0, -1)
    with pytest.raises(ValueError):
        latlon_to_tile(91.0, 0.0, 10)
    with pytest.raises(ValueError):
        latlon_to_tile(0.0, 181.0, 10)
    with pytest.raises(ValueError):
        tile_url(1, 2, 0)  # x out of range at zoom 1
    with pytest.raises(ValueError):
        tile_url(1, 0, 2)  # y out of range at zoom 1


def test_attribution_and_user_agent() -> None:
    assert "OpenStreetMap" in ATTRIBUTION
    assert "PETER" in USER_AGENT
    # The module documents the gap explicitly: tiles are not routing.
    doc_flat = " ".join(offline_maps.__doc__.split())
    assert "NO offline routing" in doc_flat
    assert "offline_maps" in offline_maps.__doc__


# ------------------------------------------------------------- cache hits

def test_cache_miss_offline_returns_none_and_never_fetches(cache) -> None:
    cache.fetcher = ExplodingFetcher()
    assert cache.get_tile(15, 23200, 14200, allow_network=False) is None
    assert cache.fetcher.calls == 0
    assert not cache.has_tile(15, 23200, 14200)


def test_download_stores_then_cache_hit_serves_offline(cache) -> None:
    fetcher = cache.fetcher
    data = cache.get_tile(15, 23200, 14200)
    assert data == FAKE_PNG
    assert fetcher.urls == [tile_url(15, 23200, 14200)]
    assert cache.has_tile(15, 23200, 14200)

    # Networking disabled now: the hit is served, the fetcher untouched.
    cache.fetcher = ExplodingFetcher()
    assert cache.get_tile(15, 23200, 14200, allow_network=False) == FAKE_PNG
    assert cache.fetcher.calls == 0


def test_failed_download_returns_none_and_caches_nothing(tmp_path) -> None:
    cache = TileCache(cache_dir=str(tmp_path / "m"), fetcher=FailingFetcher())
    assert cache.get_tile(10, 100, 100) is None
    assert cache.tile_count() == 0
    assert cache.cache_size_bytes() == 0


def test_non_png_response_is_never_cached(tmp_path) -> None:
    cache = TileCache(cache_dir=str(tmp_path / "m"),
                      fetcher=FakeFetcher(payload=GARBAGE))
    assert cache.get_tile(10, 100, 100) is None
    assert cache.tile_count() == 0


def test_default_fetcher_sends_identifying_user_agent(monkeypatch):
    seen = {}

    class FakeResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return FAKE_PNG

    def fake_urlopen(req, timeout=None):
        seen["url"] = req.full_url
        seen["ua"] = req.get_header("User-agent")
        return FakeResponse()

    monkeypatch.setattr(offline_maps.urllib.request, "urlopen", fake_urlopen)
    assert default_fetcher(tile_url(12, 100, 100)) == FAKE_PNG
    assert seen["url"] == tile_url(12, 100, 100)
    assert seen["ua"] == USER_AGENT


# ------------------------------------------------------------- eviction

def test_eviction_under_the_cap(tmp_path) -> None:
    # 108-byte tiles, 250-byte cap: two tiles fit (216), a third (324)
    # forces eviction of the oldest.
    cache = TileCache(cache_dir=str(tmp_path / "m"), max_bytes=250,
                      fetcher=FakeFetcher())
    cache.get_tile(10, 1, 1)
    cache.get_tile(10, 2, 2)
    assert cache.tile_count() == 2
    cache.get_tile(10, 3, 3)
    assert cache.cache_size_bytes() <= 250
    assert cache.tile_count() == 2
    assert not cache.has_tile(10, 1, 1)  # oldest evicted
    assert cache.has_tile(10, 2, 2)
    assert cache.has_tile(10, 3, 3)


def test_recently_used_tile_survives_eviction(tmp_path) -> None:
    cache = TileCache(cache_dir=str(tmp_path / "m"), max_bytes=250,
                      fetcher=FakeFetcher())
    cache.get_tile(10, 1, 1)
    cache.get_tile(10, 2, 2)
    # Pin the starting order, then re-read tile (10,1,1): the hit
    # refreshes its mtime, so it is no longer the oldest.
    os.utime(cache.tile_path(10, 1, 1), (1_000_000, 1_000_000))
    os.utime(cache.tile_path(10, 2, 2), (1_000_001, 1_000_001))
    assert cache.get_tile(10, 1, 1, allow_network=False) == FAKE_PNG
    cache.get_tile(10, 3, 3)
    assert cache.cache_size_bytes() <= 250
    assert cache.has_tile(10, 1, 1)
    assert not cache.has_tile(10, 2, 2)  # least recently used evicted
    assert cache.has_tile(10, 3, 3)


def test_single_tile_larger_than_cap_is_not_retained(tmp_path) -> None:
    cache = TileCache(cache_dir=str(tmp_path / "m"), max_bytes=50,
                      fetcher=FakeFetcher())
    assert cache.get_tile(10, 1, 1) == FAKE_PNG  # download still served
    assert cache.tile_count() == 0  # but the cache cannot hold it
    assert cache.cache_size_bytes() == 0


def test_clear_removes_everything(cache) -> None:
    cache.get_tile(10, 1, 1)
    cache.get_tile(10, 2, 2)
    assert cache.clear() == 2
    assert cache.tile_count() == 0
    assert cache.cache_size_bytes() == 0


# ------------------------------------------------------------- areas

def test_tiles_for_area_covers_bbox_corners(small_area) -> None:
    tiles = tiles_for_area(small_area)
    assert tiles
    assert all(z in (14, 15) for z, _x, _y in tiles)
    # Every corner of the box maps to a tile in the list.
    for lat, lon in ((28.59, 77.32), (28.61, 77.34)):
        for zoom in (14, 15):
            x, y = latlon_to_tile(lat, lon, zoom)
            assert (zoom, x, y) in tiles


def test_area_tile_count_guard() -> None:
    huge = CachedArea("too-big", 0.0, 0.0, 1.0, 1.0,
                      min_zoom=14, max_zoom=16)
    with pytest.raises(ValueError, match="over the .* cap"):
        tiles_for_area(huge)


def test_cached_area_validation() -> None:
    with pytest.raises(ValueError):
        CachedArea("x", 28.61, 77.32, 28.59, 77.34)  # min_lat > max_lat
    with pytest.raises(ValueError):
        CachedArea("x", 28.59, 77.32, 28.61, 77.34,
                   min_zoom=16, max_zoom=14)  # inverted zooms
    with pytest.raises(ValueError):
        CachedArea("x", 28.59, 77.32, 28.61, 77.34, min_zoom=20)
    with pytest.raises(ValueError):
        CachedArea("", 28.59, 77.32, 28.61, 77.34)


def test_predownload_and_coverage(cache, small_area) -> None:
    total = len(tiles_for_area(small_area))
    before = coverage(small_area, cache)
    assert before == {"area": "example city-test", "total": total, "cached": 0,
                      "missing": total, "fraction": 0.0, "bytes_cached": 0}

    report = predownload_area(small_area, cache)
    assert report["requested"] == total
    assert report["downloaded"] == total
    assert report["already_cached"] == 0
    assert report["failed"] == 0
    assert report["bytes"] == total * len(FAKE_PNG)

    after = coverage(small_area, cache)
    assert after["cached"] == total
    assert after["missing"] == 0
    assert after["fraction"] == 1.0
    assert after["bytes_cached"] == total * len(FAKE_PNG)

    # Second run: everything already cached, nothing downloaded.
    again = predownload_area(small_area, cache)
    assert again["already_cached"] == total
    assert again["downloaded"] == 0


def test_partial_coverage_fraction(cache, small_area) -> None:
    tiles = tiles_for_area(small_area)
    z, x, y = tiles[0]
    cache.get_tile(z, x, y)
    cov = coverage(small_area, cache)
    assert cov["cached"] == 1
    assert cov["fraction"] == pytest.approx(1 / len(tiles))
    assert cov["missing"] == len(tiles) - 1


def test_predownload_offline_counts_missing_as_failed(cache, small_area) -> None:
    total = len(tiles_for_area(small_area))
    report = predownload_area(small_area, cache, allow_network=False)
    assert report["downloaded"] == 0
    assert report["failed"] == total
    assert cache.tile_count() == 0


def test_area_save_list_load_round_trip(cache, small_area) -> None:
    path = save_area(small_area, cache)
    assert os.path.isfile(path)
    assert json.load(open(path, encoding="utf-8"))["name"] == "example city-test"

    areas = list_areas(cache)
    assert [a.name for a in areas] == ["example city-test"]
    loaded = load_area("example city-test", cache)
    assert loaded is not None
    assert loaded.to_dict() == small_area.to_dict()
    assert load_area("no-such-area", cache) is None


def test_default_cache_root_uses_profile_dir(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path / "profile"))
    assert default_cache_root() == str(tmp_path / "profile" / "offline_maps")

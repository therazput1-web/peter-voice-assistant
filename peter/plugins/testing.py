"""Test harness for Peter plugins (PETER 4.0, Phase 7 prep — AD.5).

Plugin authors test their plugin without touching a real Peter
installation: the harness builds a throwaway plugins directory, writes
a plugin from inline source, loads it through the real
:class:`peter.plugins.loader.PluginLoader` (so manifest validation,
version checks and the static scan all run for real), and then offers:

* :meth:`PluginTestHarness.run_tool` — call a declared tool.
* :meth:`PluginTestHarness.assert_denied` — assert an operation raises
  :class:`peter.plugins.sandbox.PermissionDeniedError`.
* :meth:`PluginTestHarness.stub_urlopen` — fake HTTP responses for
  declared-network plugins, so tests never touch the real network.
* :meth:`PluginTestHarness.denials` — the sandbox denial log, for
  asserting that a refusal was recorded as well as raised.

Example::

    def test_greet(tmp_path):
        harness = PluginTestHarness(tmp_path)
        plugin = harness.load_plugin_from_source(
            "hello-world",
            manifest={...},   # or omit to use the hello-world fixture
            code='def register(api): ...',
        )
        assert harness.run_tool(plugin, "greet", {"name": "Alex"}) == {...}
        harness.assert_denied(lambda: plugin.api.read_text("../secret.txt"))

The harness is a context manager (or use :meth:`close`); it deletes
its temporary directory and unloads every plugin it loaded.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator
from unittest import mock

from .loader import LoadedPlugin, PluginLoader
from .manifest import validate_manifest
from .sandbox import PermissionDeniedError

# The bundled hello-world sample, used as the default fixture.
_EXAMPLES_DIR = Path(__file__).resolve().parent / "examples"


class PluginTestHarness:
    """Build, load and exercise plugins in a throwaway directory."""

    def __init__(self, base_dir: str | Path | None = None) -> None:
        if base_dir is None:
            self._temp_dir: Path | None = Path(tempfile.mkdtemp(prefix="peter-plugin-test-"))
            self.base_dir = self._temp_dir
        else:
            self._temp_dir = None
            self.base_dir = Path(base_dir)
        self.plugins_dir = self.base_dir / "plugins"
        self.plugins_dir.mkdir(parents=True, exist_ok=True)
        self.loader = PluginLoader(self.plugins_dir)
        self._loaded: list[LoadedPlugin] = []

    # -- context management -------------------------------------------------

    def __enter__(self) -> "PluginTestHarness":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self.loader.unload_all()
        if self._temp_dir is not None:
            shutil.rmtree(self._temp_dir, ignore_errors=True)
            self._temp_dir = None

    # -- building plugins from inline source ---------------------------------

    def write_plugin(
        self,
        name: str,
        manifest_data: dict[str, Any],
        files: dict[str, str],
    ) -> Path:
        """Write a plugin directory under the harness plugins dir.

        *manifest_data* is validated before anything is written, so a
        bad fixture fails fast with :class:`ManifestError` instead of
        a confusing load error. *files* maps relative paths to contents.
        """
        validate_manifest(manifest_data, source=f"{name}/plugin.json")
        plugin_dir = self.plugins_dir / name
        if plugin_dir.exists():
            raise ValueError(f"Plugin {name!r} already exists in the harness")
        plugin_dir.mkdir(parents=True)
        (plugin_dir / "plugin.json").write_text(
            json.dumps(manifest_data, indent=2) + "\n", encoding="utf-8"
        )
        for rel_path, content in files.items():
            target = plugin_dir / rel_path
            if ".." in Path(rel_path).parts or Path(rel_path).is_absolute():
                raise ValueError(f"Fixture file {rel_path!r} escapes the plugin directory")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        return plugin_dir

    def load_plugin_from_source(
        self,
        name: str,
        manifest_data: dict[str, Any],
        code: str,
        entry_point: str = "main.py",
    ) -> LoadedPlugin:
        """Write a one-file plugin from inline source and load it for real."""
        manifest_data = dict(manifest_data)
        manifest_data["name"] = name
        manifest_data.setdefault("entry_point", entry_point)
        self.write_plugin(name, manifest_data, {entry_point: code})
        plugin = self.loader.load(name)
        self._loaded.append(plugin)
        return plugin

    def load_example(self, example_name: str = "hello-world") -> LoadedPlugin:
        """Load a bundled example plugin (copied, so the fixture stays pristine)."""
        source = _EXAMPLES_DIR / example_name
        if not source.is_dir():
            raise ValueError(f"No bundled example named {example_name!r}")
        plugin = self.loader.install(source)
        self._loaded.append(plugin)
        return plugin

    # -- exercising a loaded plugin ------------------------------------------

    def run_tool(
        self, plugin: LoadedPlugin, tool_name: str, args: dict[str, Any] | None = None
    ) -> Any:
        """Call a declared tool on *plugin* and return its result."""
        return plugin.call_tool(tool_name, args)

    def assert_denied(self, func: Callable[[], Any], *args: Any, **kwargs: Any) -> PermissionDeniedError:
        """Assert *func* raises :class:`PermissionDeniedError`; return it.

        Use this instead of ``pytest.raises`` when the test also wants
        the error's ``action``/``target``/``reason`` fields.
        """
        try:
            func(*args, **kwargs)
        except PermissionDeniedError as exc:
            return exc
        raise AssertionError(f"Expected PermissionDeniedError, but {func} succeeded")

    @property
    def denials(self) -> list[dict[str, str]]:
        """Every denial recorded so far, as plain dicts (easy to assert on)."""
        return [
            {
                "plugin": record.plugin_name,
                "action": record.action,
                "target": record.target,
                "reason": record.reason,
            }
            for record in self.loader.denials.records
        ]

    # -- faking the network ---------------------------------------------------

    @contextmanager
    def stub_urlopen(
        self, responses: dict[str, bytes]
    ) -> Iterator[mock._patch]:
        """Fake HTTP responses keyed by exact URL, for declared-network tests.

        ``responses`` maps a full URL to the bytes it should return.
        Any URL not in the map raises as if the host were unreachable —
        the sandbox host check still runs first, so undeclared hosts
        are refused before the stub is even consulted.
        """
        import io
        import urllib.error

        class _FakeResponse:
            def __init__(self, body: bytes) -> None:
                self._body = io.BytesIO(body)

            def read(self, size: int = -1) -> bytes:
                return self._body.read(size)

            def __enter__(self) -> "_FakeResponse":
                return self

            def __exit__(self, *exc: object) -> None:
                return None

        def _fake_urlopen(request: Any, timeout: float | None = None) -> _FakeResponse:
            url = request.full_url if hasattr(request, "full_url") else str(request)
            if url in responses:
                return _FakeResponse(responses[url])
            raise urllib.error.URLError(f"stub: no fake response for {url}")

        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen) as patched:
            yield patched

"""G3  Window independence: the same set exported with the driver's base window at 1600 x 1000, 900 x 700 and 2560 x 1440 gives
byte-identical files, on the staged path and on the fallback.

Red until the recipe rule and W1 of Amendment 4 land (s19): a zoomed Equal-aspect plot writes the view the live page resolved for its
tile into the recipe, and that depends on the window. Every pixel and every other file already match.

Needs a browser; skipped without one unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import shutil

import pytest

from annzarro.tests.headless.need_browser import require_browser

require_browser()

from annzarro import export  # noqa: E402
from annzarro.tests.integration.test_export_exact import FIXTURE  # noqa: E402
from annzarro.tests.integration.test_export_gates import WINDOW_ROWS, window_set  # noqa: E402

WINDOWS = [(1600, 1000), (900, 700), (2560, 1440)]


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    path = tmp_path_factory.mktemp("window") / "bm.zarr"
    shutil.copytree(FIXTURE, path)
    return path


@pytest.mark.parametrize("path", ["staged", "full"])
def test_the_files_do_not_depend_on_the_window(store, tmp_path, monkeypatch, path):
    monkeypatch.setenv("ANNZARRO_EXPORT_PATH", path)
    made = {}
    for width, height in WINDOWS:
        out = tmp_path / f"{width}x{height}"
        result = export.export_panels(store, window_set(), formats="png,svg,jpeg,webp", out=out, timeout=240,
                                      _base_window=(width, height))
        assert result.ok, result.failed
        made[(width, height)] = {p.name: p.read_bytes() for p in out.iterdir()}
    reference = made[WINDOWS[0]]
    assert len(reference) == 4 * len(WINDOW_ROWS)
    for window in WINDOWS[1:]:
        assert sorted(made[window]) == sorted(reference)
        for name, data in reference.items():
            assert made[window][name] == data, f"{path}: {name} differs between the windows {WINDOWS[0]} and {window}"

"""The colour row of a Cell Plot and of a Gene Plot reads "Color by", whole, in a wide and in a narrow tile.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import urllib.parse

import pytest

from annzarro.tests.browser import test_focus_outside_subset as _focus
from annzarro.tests.browser.test_large_plot_resize_stretch import page  # noqa: F401 (the fixture)
from annzarro.tests.browser.test_names_dataset_scope import _serve
from annzarro.tests.browser.test_resize_stretch_divider import _make_store

PLOTS = ["cell-plot-A", "gene-plot-B"]


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    original = _focus._make_store
    _focus._make_store = _make_store
    try:
        proc, root, store = _serve(tmp_path_factory)
    finally:
        _focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


def _link(root, store):
    view = {"v": 1, "constants": {}, "layout": {"v": 1, "controlState": {p: True for p in PLOTS},
            "panelConfigs": {p: {"id": p, "title": p} for p in PLOTS},
            "hierarchy": [{"type": "tile", "id": p, "controlsVisible": True} for p in PLOTS]}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


LABELS = """() => [...document.querySelectorAll('.color-selector-container > .axis-selector-label')]
  .filter((l) => l.offsetParent).map((l) => [l.textContent, l.scrollWidth <= l.clientWidth])"""


@pytest.mark.parametrize("width", [1400, 700], ids=["wide", "narrow"])
def test_the_colour_row_of_each_plot_reads_color_by(page, served, width):
    root, store = served
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(_link(root, store))
    page.wait_for_function("(n) => (" + LABELS + ")().length === n", arg=len(PLOTS), timeout=60000)
    assert page.evaluate(LABELS) == [["Color by", True]] * len(PLOTS)
    assert not page.errors, page.errors

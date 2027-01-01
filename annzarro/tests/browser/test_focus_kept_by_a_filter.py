"""A link names a focused cell that its dataset does not have: the page keeps it, and its panels say so. Choosing other cells changes nothing about that, so the
focus stays there; it went to another cell without a word.

The user opens the link (the page's own address), then sets a filter in the subset dialog.
"""
import base64
import json
import urllib.parse

import pytest

from annzarro.tests.browser.subset_menu_helpers import PLOT, make_stores, open_dialog, row, tick_levels, wait_count, wait_preview
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.e2e.dsb_servers import Session, start
from annzarro.tests.ui_helpers import wait_until_settled

FOCUS = "() => [window.sessionManager.captureView().constants.focusedCell, document.getElementById('focused-cell').value]"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("focus_kept")
    data = tmp / "data"
    data.mkdir()
    make_stores(data)
    base, proc = start(tmp, data)
    yield base, str(data / "a.zarr")
    proc.terminate()
    proc.wait(20)


@pytest.mark.parametrize("cell", ["no_such_cell", "c7"])
def test_a_filter_leaves_the_focused_cell(server, cell):
    base, store = server
    umap = {axis: {"type": "obsm", "key": "X_umap", "column": str(i)} for i, axis in enumerate("xy")}
    panels = {PLOT: {"id": PLOT, "title": PLOT, **umap, "z": None, "color": {"type": "none", "key": "", "column": ""}}}
    view = {"v": 1, "constants": {"focusedCell": cell},
            "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PLOT, "controlsVisible": True}], "controlState": {PLOT: True}, "panelConfigs": panels}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    s = Session(base, width=1400, height=900)
    try:
        page = s.page
        page.goto(f"{base}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}")
        wait_count(page, "600")
        wait_until_settled(page)
        assert page.evaluate(FOCUS)[0] == cell, "the case: the link's cell is focused"
        for donor in ("donor_1", "donor_2"):
            open_dialog(page)
            if donor == "donor_1":
                page.click("#subset-add-condition")
                row(page).locator(".subset-col").select_option("donor")
            tick_levels(page, 0, on=[donor], off=["donor_1"] if donor == "donor_2" else [])
            wait_preview(page, "pass the filter")
            page.click("#subset-apply")
            page.wait_for_selector("#subset-apply", state="hidden")
            wait_count(page, "100 of 600")
            wait_until_settled(page)
            _wait(page, lambda: page.evaluate(FOCUS) == [cell, cell], "the same cell, in the page and in its field")
        expect_stays(lambda: page.evaluate(FOCUS) == [cell, cell], "nothing late moves it", page=page, seconds=2.0, interval=0.25)
    finally:
        s.close()

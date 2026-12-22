"""Back past more than one view while another dataset is on its way: the view reached stands on its own cells, not on those of the view between.
And where the view gone back to has no dataset any more, the header does not go on saying that it is loading.

Chromium and WebKit. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import shutil

import pytest

from annzarro.tests.browser.loading_helpers import OPEN_TILES, make_link, start_server
from annzarro.tests.browser.test_back_ends_the_load import COUNT, FORTY, STATUS, _Held, _link, _mine_stays, _start, page  # noqa: F401  (page: a fixture)
from annzarro.tests.browser.test_view_undo import _paste_link
from annzarro.tests.ui_helpers import wait_for_open

INDEX = "() => (history.state && history.state.azIdx) || 0"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=lambda d: shutil.copytree(d / "fixture_small.zarr", d / "goes_small.zarr"))
    yield root, data
    proc.terminate()
    proc.wait(10)


def _hold_other(page, server, name="structure", what="/data/dataset_structure"):
    """A link to the other dataset is opened, and its structure (or `what`) does not come."""
    held = _Held(page)
    held.hold(name, lambda url: what in url and "other_small" in url)
    _paste_link(page, _link(server[0], server[1] / "other_small.zarr", FORTY))
    page.click("#open-link-open")
    held.wait(name)
    return held


def test_two_steps_back_past_a_view_on_some_cells_show_every_cell(page, server):  # noqa: F811
    count = _start(page, server)
    first = page.evaluate(INDEX)
    _paste_link(page, _link(server[0], server[1] / "fixture_small.zarr", FORTY))
    page.click("#open-link-open")
    page.wait_for_function(f"() => ({STATUS})() === 'open' && ({OPEN_TILES})().length === 1 && ({COUNT})().startsWith('40 ')", timeout=30000)
    page.wait_for_function(f"(n) => ({INDEX})() === n + 1", arg=first, timeout=30000)
    held = _hold_other(page, server)
    page.wait_for_function(f"(n) => ({INDEX})() === n + 2", arg=first, timeout=30000)
    page.evaluate("() => history.go(-2)")
    _mine_stays(page, count)
    held.release("structure")
    _mine_stays(page, count)


def test_back_to_a_view_whose_dataset_is_gone_does_not_say_loading(page, server):  # noqa: F811
    root, data = server
    store, away = data / "goes_small.zarr", data.parent / "away.zarr"
    page.goto(make_link(root, store))
    wait_for_open(page)
    page.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30000)
    _hold_other(page, server)
    store.rename(away)
    try:
        page.evaluate("() => history.back()")
        page.wait_for_function(f"() => ({STATUS})() === 'nodata'", timeout=30000)
        page.wait_for_function(f"() => ({OPEN_TILES})().length === 3", timeout=30000)
        header = page.evaluate("() => ['cell-count', 'gene-count'].map(id => document.getElementById(id).textContent)")
        assert header == ["No dataset loaded", "No dataset loaded"]
    finally:
        away.rename(store)

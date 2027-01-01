"""A link or a panel set that names no cells, opened over a part of the same dataset, keeps the part. Its entry of the history, written as it begins to load, names
that part: so the address bar, a reload, and a step out of it and into it again give the cells the page shows."""
import base64
import json
import os
import urllib.parse

import numpy as np
import pytest

from annzarro.tests.browser.loading_helpers import hold
from annzarro.tests.browser.waits import _wait
from annzarro.tests.e2e.dsb_servers import _require, start
from annzarro.tests.server.test_focus_rows import _array, _dataframe
from annzarro.tests.ui_helpers import wait_until_settled
from annzarro.tests.zarr_compat import open_group

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright
else:
    playwright = pytest.importorskip("playwright.sync_api")

N, P, PART, WORDS = 200, "cell-plot-A", {"n": 50, "seed": 1, "part": 1}, "names no cells: the cells you had shown stay"


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    _require()
    tmp = tmp_path_factory.mktemp("cells")
    data = tmp / "data"
    data.mkdir()
    rng = np.random.default_rng(3)
    for name in ("a", "b"):
        root = open_group(str(data / f"{name}.zarr"))
        root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
        _array(root, "X", rng.random((N, 3), dtype=np.float32))
        _array(root.create_group("obsm"), "X_umap", rng.random((N, 2)).astype(np.float32))
        _dataframe(root, "obs", [f"{name}{i:03d}" for i in range(N)], {"one": np.arange(N, dtype=np.float64), "two": rng.random(N)})
        _dataframe(root, "var", [f"g{i}" for i in range(3)], {"mean": np.zeros(3)})
    base, proc = start(tmp, data)
    yield base, str(data / "a.zarr")
    proc.terminate()
    proc.wait(20)


@pytest.fixture(scope="module")
def opens_on_a_part(tmp_path_factory, served):
    """The same dataset on a server that opens it on 100 of its 200 cells, as one above the size limit."""
    tmp = tmp_path_factory.mktemp("limit")
    (tmp / "config.yaml").write_text("ui:\n  defaults:\n    subset_threshold: 150\n    subset_size: 100\n")
    base, proc = start(tmp, os.path.dirname(served[1]), extra=("--config", str(tmp / "config.yaml")))
    yield base, served[1]
    proc.terminate()
    proc.wait(20)


@pytest.fixture(params=["chromium", "webkit", "firefox"])
def page(served, request):
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        yield browser.new_page(viewport={"width": 1300, "height": 900})
        browser.close()


def _view(color, **cells):
    x = {"type": "obsm", "key": "X_umap", "column": "0"}
    config = {"id": P, "title": "A", "x": x, "y": {**x, "column": "1"}, "z": None, "color": {"type": "obs", "key": color, "column": ""}}
    return {"v": 1, "layout": {"v": 1, "controlState": {P: True}, "panelConfigs": {P: config}, "hierarchy": [{"type": "tile", "id": P, "controlsVisible": True}]}, **cells}


def _link(served, color, store=None, **cells):
    code = base64.urlsafe_b64encode(json.dumps(_view(color, **cells)).encode()).decode().rstrip("=")
    return f"{served[0]}/?dataset_path={urllib.parse.quote(store or served[1], safe='/')}#view={code}"


#: the cells the address names: a spec, null for every cell, or 'none named'
ADDRESS = """async () => { const deep = await import('/static/js/utils/deeplink.js'), link = deep.parseDeepLinkLocation(new URL(location.href));
    const view = await deep.decodeViewPayload(link.payload); return 'subset' in view ? view.subset : 'none named'; }"""
STANDS = """([id, points, color]) => { const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    const n = ((gd && gd._fullData) || []).filter((t) => t.x && !/Focused/.test(t.name || '')).reduce((sum, t) => sum + t.x.length, 0);
    return n === points && window.PanelManager.getPanel(id).getConfig().color.key === color; }"""


def _stands(page, points, color):
    page.wait_for_function(STANDS, arg=[P, points, color], timeout=60000)
    wait_until_settled(page)


def _start(page, served, points=50, **cells):
    page.goto(_link(served, "one", **cells))
    page.wait_for_function("() => window.PanelManager && window.PanelManager.getPanel('cell-plot-A')", timeout=60000)
    _stands(page, points, "one")
    page.wait_for_function("() => !!(history.state && history.state.azPage)", timeout=20000)


def _press_link(page, link):
    page.evaluate("() => document.getElementById('btn-open-link').click()")
    # the cursor stands in the field once the dialog has come; the field of the one before is still in sight while that fades
    _wait(page, lambda: page.evaluate("() => document.activeElement.id === 'open-link-field'"), "the dialog's field has the cursor")
    page.fill("#open-link-field", link)
    page.wait_for_function("() => !document.getElementById('open-link-open').disabled", timeout=60000)
    page.click("#open-link-open")


def _begin(page, served, door, **cells):
    """The view with another color, its values held; returns once its entry stands."""
    release = hold(page, ("/data/obs",))
    if door == "a link":
        _press_link(page, _link(served, "two", **cells))
    else:
        page.evaluate("(set) => { window.sessionManager.loadSessionDocument(set, { mode: 'full', name: 'a set' }); }", {"name": "a set", "dataset_path": served[1], "view": _view("two", **cells)})
    page.wait_for_function("() => (history.state || {}).azIdx === 1", timeout=30000)
    return release


def _told(page):
    return " ".join(page.eval_on_selector_all(".notification", "all => all.map((one) => one.innerText)"))


@pytest.mark.parametrize("out, back", [("Back", "Forward"), ("Undo", "Redo")])
@pytest.mark.parametrize("door", ["a link", "a panel set"])
def test_left_while_it_loads_and_opened_again(page, served, door, out, back):
    def step(way):
        page.evaluate(f"() => history.{way.lower()}()") if way in ("Back", "Forward") else page.click(f"#view-{way.lower()}")
    _start(page, served, subset=PART)
    release = _begin(page, served, door)
    assert page.evaluate(ADDRESS) == PART, "while it loads"
    step(out)
    page.wait_for_function("() => !(history.state || {}).azIdx", timeout=20000)
    release()
    _stands(page, 50, "one")
    step(back)
    _stands(page, 50, "two")
    assert page.evaluate(ADDRESS) == PART
    assert page.locator("#subset-part-input").input_value() == "2", "part 1 of the address is the second"


@pytest.mark.parametrize("door", ["a link", "a panel set"])
def test_the_address_while_it_loads_opens_on_the_same_cells(page, served, door):
    _start(page, served, subset=PART)
    release = _begin(page, served, door)
    copied = page.url
    other = page.context.browser.new_page()
    other.goto(copied)
    _stands(other, 50, "two")
    other.close()
    # the page opens it by itself, or offers it first (Chromium), as a view that had not finished loading
    page.reload()
    release()
    offer = page.locator(".sessions-list .last-session .session-load").first
    page.wait_for_function(f"([stands, offered]) => ({STANDS})(stands) || !!document.querySelector(offered)", arg=[[P, 50, "two"], ".sessions-list .last-session .session-load"], timeout=60000)
    if offer.count() and offer.is_visible():
        offer.click()
    _stands(page, 50, "two")


@pytest.mark.parametrize("door", ["a link", "a panel set"])
def test_every_cell_of_a_dataset_that_opens_on_a_part(page, opens_on_a_part, door):
    """The address of the view that loads opens on every cell for another too, not on the part this server chooses."""
    _start(page, opens_on_a_part, 200, subset=None)
    release = _begin(page, opens_on_a_part, door)
    assert page.evaluate(ADDRESS) is None
    other = page.context.browser.new_page()
    other.goto(page.url)
    _stands(other, 200, "two")
    release()
    _stands(page, 200, "two")
    assert page.evaluate(ADDRESS) is None


def test_the_notice_says_that_the_cells_stay(page, served):
    _start(page, served, subset=PART)
    _begin(page, served, "a link")()
    _stands(page, 50, "two")
    page.locator(".notification", has_text=WORDS).wait_for(timeout=20000)
    assert page.evaluate(ADDRESS) == PART


@pytest.mark.parametrize("name, points, shown, given, address", [
    ("a view that says every cell", 200, {"subset": PART}, {"subset": None}, None),
    ("a view that names its own", 30, {"subset": PART}, {"subset": {"n": 30, "seed": 2, "part": 1}}, {"n": 30, "seed": 2, "part": 1}),
    ("with every cell shown", 200, {}, {}, "none named")], ids=lambda value: value if isinstance(value, str) else "")
@pytest.mark.parametrize("door", ["a link", "a panel set"])
def test_other_views_keep_what_they_say(page, served, door, name, points, shown, given, address):
    _start(page, served, 50 if shown else 200, **shown)
    release = _begin(page, served, door, **given)
    assert page.evaluate(ADDRESS) == address
    release()
    _stands(page, points, "two")
    if door == "a link":
        page.locator(".notification", has_text="Link opened").wait_for(timeout=20000)
    assert WORDS not in _told(page)


@pytest.mark.parametrize("store, words", [("b.zarr", "Link opened"), ("not_there.zarr", "Link opened")])
def test_a_link_to_another_dataset_has_none_of_these_cells(page, served, store, words):
    _start(page, served, subset=PART)
    _press_link(page, _link(served, "two", store=served[1].replace("a.zarr", store)))
    page.locator(".notification", has_text=words).wait_for(timeout=60000)
    assert WORDS not in _told(page)
    if store == "b.zarr":
        _stands(page, 200, "two")
        assert page.evaluate(ADDRESS) == "none named"

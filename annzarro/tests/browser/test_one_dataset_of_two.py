"""A user who sees one dataset of two meets the other one in an address, in a pasted link, in a panel set from a file, and in a set of their own from before."""
import json
import os
import re
import shutil
import urllib.parse

import anndata
import pytest

from annzarro.server import access
from annzarro.tests.browser.test_a_link_without_its_dataset import _open, _own, _sized
from annzarro.tests.browser.test_restricted_collaborator import SHOWN_DATASET, served, sign_in  # noqa: F401
from annzarro.tests.browser.test_subset_filter_carry import PLOT, _link
from annzarro.tests.ui_helpers import BROWSER, wait_until_settled

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

ENGINES = [e for e in os.environ.get("ANNZARRO_BROWSERS", "chromium").split(",") if e]
OF_THE_OTHER = "zqother"      # in every name of the other dataset, and nowhere else
NAME = "earlier"
#: [the open dataset's path, the points of the plot]
SEEN = f"""() => {{ const gd = document.querySelector(".tile[data-tile-id='{PLOT}'] .js-plotly-plot");
    return [({SHOWN_DATASET})(), gd && gd._fullLayout ? (gd.data || []).reduce((n, t) => n + (t.x || []).length, 0) : 0]; }}"""
STANDS = f"([dataset, points]) => {{ const [open, n] = ({SEEN})(); return !!open && open.endsWith(dataset) && n > 0 && (points === null || n === points); }}"


#: the view that was brought stands, by the size of its points: drawn on some dataset, or without data
BROUGHT = f"""() => {{ if (!window.PanelManager || !window.PanelManager.isReady() || !window.sessionManager) return false; const cfg = window.sessionManager.captureView().layout.panelConfigs['{PLOT}'];
    const said = [...document.querySelectorAll('.notification-title')].some((t) => t.textContent.trim() === 'Dataset not available');
    return !!cfg && Math.abs(cfg.pointSize - 7) < 0.1 && (said || ({SEEN})()[1] > 0); }}"""


@pytest.fixture(params=ENGINES)
def browser(request):
    with playwright.sync_playwright() as p:
        b = getattr(p, request.param).launch()
        yield b
        b.close()


def _names(text):
    """The names of the other dataset that `text` holds."""
    return set(re.findall(OF_THE_OTHER + r"_\w+", text))


def _drawn(page, dataset, points=None):
    page.wait_for_function(STANDS, arg=[dataset, points], timeout=60000)
    page.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30000)
    return page.evaluate(SEEN)[1]


@pytest.fixture
def before(browser, served):  # noqa: F811
    """While bob had both: a set of his own on the server and the address of a view of the other one, which has seven cells less and names of its own."""
    app, base, data = served
    other = f"{data}/out.zarr"
    adata = anndata.read_zarr(other)[:-7].copy()
    adata.obs[f"{OF_THE_OTHER}_column"] = f"{OF_THE_OTHER}_value"
    adata.var_names = [f"{OF_THE_OTHER}_gene{n}" for n in range(adata.n_vars)]
    shutil.rmtree(other)
    adata.write_zarr(other)
    access.add_grant(app.config, "bob", "store", other, actor="alice")
    context, page, errors = sign_in(browser, base, "bob")
    page.goto(_sized(base, other, 7))
    points = _drawn(page, "out.zarr")
    page.click("#btn-save-session")
    page.fill("#session-name", NAME)
    with page.expect_response(lambda r: "/sessions/save" in r.url, timeout=30000) as answer:
        page.click("#btn-confirm-session")
    assert answer.value.status == 200, answer.value.text()
    held = page.evaluate("(name) => fetch('/api/v1/sessions/load?name=' + encodeURIComponent(name)).then((r) => r.json())", NAME)
    assert "out.zarr" in json.dumps(held) and PLOT in json.dumps(held), "the case: a whole set, which names the other dataset"
    assert len(_names(json.dumps(held))) < 3 < adata.n_vars, "the case: the set names the gene in focus, not the dataset's"
    address = page.url
    assert not _own(errors), errors
    context.close()
    return app, base, data, other, points, address, held


WAYS = ["its address", "a pasted link", "a set from a file", "a set of their own"]


def _go(page, way, address, held, tmp_path):
    if way == "its address":
        page.goto(address)
    elif way == "a pasted link":
        _open(page, address)
    else:
        page.click("#btn-load-session")
        page.wait_for_selector("#session-modal", state="visible")
        if way == "a set from a file":
            (tmp_path / "set.json").write_text(json.dumps(held), encoding="utf-8")
            page.click("#toggle-upload-btn")
            page.set_input_files("#session-file-upload", str(tmp_path / "set.json"))
            page.click("#upload-card .session-load", timeout=30000)
        else:
            page.locator(f"#session-grid .session-card[data-session-name='{NAME}'] .session-load").first.click(timeout=30000)


@pytest.mark.parametrize("way", WAYS)
def test_nothing_of_the_other_dataset_comes_and_the_own_view_is_there_after_it(browser, before, tmp_path, way):  # noqa: F811
    app, base, data, other, points, address, held = before
    access.remove_grant(app.config, "bob", other)
    context, page, errors = sign_in(browser, base, "bob")
    replies = []

    def heard(route):
        reply = route.fetch()
        replies.append((urllib.parse.unquote(route.request.url), route.request.post_data or "", reply.status, reply.body()))
        try:
            route.fulfill(response=reply)
        except playwright.Error as cut:      # a request that a reload cut off: its reply is noted all the same
            assert "already handled" in str(cut), cut
    try:
        page.goto(_link(base, f"{data}/in.zarr"))
        own = _drawn(page, "in.zarr")
        assert own != points, "the case: the two can be told by their cells"
        context.route("**/api/**", heard)
        _go(page, way, address, held, tmp_path)
        page.wait_for_function(BROUGHT, timeout=60000)
        wait_until_settled(page)
        known = _names(json.dumps(held))      # the view and the set name the gene in focus themselves
        told = {r[0]: names for r in replies if (names := _names(r[3].decode("utf-8", "replace")) - known)}
        assert told == {}, "no reply names anything of the other dataset"
        if way in ("its address", "a pasted link"):      # the layout alone, and what is not there is said in the user's words
            page.wait_for_selector(".notification-title:text-is('Dataset not available')", timeout=30000)
            assert page.evaluate(SEEN) == [None, 0], "no cell is drawn"
            if way == "a pasted link":
                page.reload()
            else:
                page.go_back()
        else:                                            # the set opens on the dataset that is open, with that one's own cells
            page.wait_for_function("() => document.getElementById('session-modal').offsetParent === null", timeout=30000)
        assert _drawn(page, "in.zarr", own) == own
        asked = [r for r in replies if "out.zarr" in r[0] + r[1] and r[2] == 200 and "/sessions/" not in r[0]]
        told = {r[0]: names for r in replies if (names := _names(r[3].decode("utf-8", "replace")) - known)}
        assert told == {}, "nor any reply after it"
        for url, _, _, body in asked:      # a question that names it may be answered: that it is not there
            assert str(points).encode() not in body, (url, body[:300])
        assert _names(page.content()) <= known
        assert replies, "the case: the page asked the server"
        assert not _own(errors), errors
    finally:
        context.unroute("**/api/**")
        context.close()


@pytest.mark.parametrize("way", WAYS)
def test_who_sees_both_gets_the_other_dataset_by_the_same_way(browser, before, tmp_path, way):  # noqa: F811
    app, base, data, other, points, address, held = before
    context, page, errors = sign_in(browser, base, "bob")
    try:
        page.goto(_link(base, f"{data}/in.zarr"))
        _drawn(page, "in.zarr")
        _go(page, way, address, held, tmp_path)
        assert _drawn(page, "out.zarr", points) == points
        assert not _own(errors), errors
    finally:
        context.close()


def test_what_is_drawn_stays_and_nothing_more_comes_when_the_dataset_is_taken_away(browser, before):  # noqa: F811
    app, base, data, other, points, address, held = before
    context, page, errors = sign_in(browser, base, "bob")
    try:
        page.goto(address)
        _drawn(page, "out.zarr", points)
        read = """async () => { const { DataManager } = await import('/static/js/data-manager.js'); DataManager.clearCache();
            try { return JSON.stringify(await DataManager.loadObs({ datasetPath: DataManager.getCurrentDataset(), columns: ['cell_type'] })); } catch (e) { return e.status; } }"""
        assert page.evaluate(read) != 404, "the case: it is read while it is theirs"
        access.remove_grant(app.config, "bob", other)
        assert page.evaluate(read) == 404, "the next request is refused"
        page.locator(BROWSER).wait_for(state="visible")
        banner = page.inner_text("#dataset-browser-banner")
        assert "not available to you, or no longer exists" in banner, banner
        drawn = page.evaluate(SEEN.replace(f"[({SHOWN_DATASET})(), ", "[0, "))[1]
        assert drawn == points, "what the page has drawn stays on it"
        assert not _own(errors), errors
    finally:
        context.close()

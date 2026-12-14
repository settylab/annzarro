"""A link opened from the address bar shows what it would load and asks first (design-next/portable-links.md, Amendment 1), in a real browser.

Every browser test starts as a user who ticked "Don't ask again" (conftest.py); these tests opt back in with `asks_before_links`.

- the card and the choices: Open, Cancel (the welcome screen, the link offered there, the address keeps it), the tick, and a second link
  opening at once; the check box in Open link… asks again;
- a heavy link (above the subset threshold, in large-plot mode) asks with the tick set, says why, and "Open N cells" opens the subsample
  with no growth-guard question after it (one dialog in the run);
- a reload, Back, a link without a view never ask; `ui.defaults.confirm_links: off` opens an ordinary link at once and still asks about a heavy one.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import urllib.parse

import pytest

from annzarro.tests.browser import waits
from annzarro.tests.browser.test_subset_filter_carry import PLOT, _store
from annzarro.tests.e2e.dsb_servers import Session, _require, start

pytestmark = pytest.mark.asks_before_links

MODAL = "#open-link-modal.show"
CARD = "#open-link-card"
THRESHOLDS = "ui:\n  defaults:\n    subset_threshold: 500\n    subset_size: 200\n    large_plot_points: 1500\n"
KEY = "annzarro.linkConfirm"


def _holds(condition, message):
    if not condition:
        raise AssertionError(message)
    return True


@pytest.fixture(scope="module")
def servers(tmp_path_factory):
    """Two servers over the same stores (a.zarr 300 cells, c.zarr 2,000), both asking above 500 cells; the second has `confirm_links: off`."""
    _require()
    procs, out = [], {}
    for name, extra in (("ask", ""), ("off", "    confirm_links: \"off\"\n")):
        tmp = tmp_path_factory.mktemp(f"link_confirm_{name}")
        data = tmp / "data"
        data.mkdir()
        _store(data / "a.zarr", 300, ["B", "T", "NK"])
        _store(data / "c.zarr", 2000, ["B", "T", "NK"])
        cfg = tmp / "site.yaml"
        cfg.write_text(THRESHOLDS + extra)
        base, proc = start(tmp, data, extra=("--config", str(cfg)))
        procs.append(proc)
        out[name] = (base, data)
    yield out
    for proc in procs:
        proc.terminate()
        proc.wait(20)


def _view(store_name, n_obs, subset="absent"):
    umap = {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}}
    view = {"v": 1, "annzarro": "0.8.3",
            "store": {"path": store_name, "name": store_name, "fp": {"v": 1, "n_obs": n_obs, "n_var": 3}},
            "layout": {"v": 1, "controlState": {}, "hierarchy": [{"type": "tile", "id": PLOT}],
                       "panelConfigs": {PLOT: {"id": PLOT, "title": "Cells", **umap}}}}
    if subset != "absent":
        view["subset"] = subset
    return view


def _url(base, view, with_view=True):
    payload = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    store = urllib.parse.quote(view["store"]["path"], safe="/")
    return f"{base}/?dataset_path={store}" + (f"#view={payload}" if with_view else "")


def _ticked(page):
    return page.evaluate("(k) => localStorage.getItem(k)", KEY)


def _wait_plot(page):
    page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)


def _count(page, text):
    page.wait_for_function("(t) => document.getElementById('cell-count').textContent === t", arg=text, timeout=60_000)


def _no_dialog(page, why):
    waits.expect_stays(lambda: _holds(page.locator(MODAL).count() == 0, f"asked: {why}"),
                       f"a negative check, nothing to wait for: the question must not appear ({why})", page=page)


def test_open_link_draws_the_card_with_no_toggle_and_names_the_size_from_the_fingerprint(servers):
    base, _ = servers["ask"]
    s = Session(base, width=1300, height=900)
    page = s.page
    try:
        page.click("#btn-open-link")
        page.wait_for_selector("#open-link-field", state="visible", timeout=10_000)
        page.fill("#open-link-field", _url(base, _view("a.zarr", 300, subset={"n": 200, "seed": 0})))
        page.wait_for_selector(f"{CARD} .open-link-size", timeout=30_000)
        assert page.locator("#open-link-details").count() == 0, "no Show details or Hide details"
        assert page.inner_text(f"{CARD} .open-link-size") == "200 of 300 cells × 3 genes"
        # text that is not a link shows only the message, no card
        page.fill("#open-link-field", "hello there")
        page.wait_for_function("() => /not a link/.test(document.getElementById('open-link-preview').textContent)", timeout=10_000)
        assert page.is_hidden(CARD) and page.locator(f"{CARD} .open-link-size").count() == 0
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_a_link_in_the_address_bar_asks_first_and_open_and_cancel_do_what_they_say(servers):
    base, _ = servers["ask"]
    link = _url(base, _view("a.zarr", 300))
    s = Session(base, width=1300, height=900)
    page = s.page
    try:
        requests = []
        page.on("request", lambda r: requests.append(r.url))
        page.goto(link)
        page.wait_for_selector(MODAL, timeout=60_000)
        assert page.inner_text("#open-link-title") == "Open this link?"
        assert page.is_hidden("#open-link-field"), "no text field in the question"
        page.wait_for_selector(f"{CARD} .session-card-title", timeout=30_000)
        card = page.inner_text(CARD)
        assert "a.zarr" in card and "300 of 300 cells × 3 genes" in card and "1 open, 0 closed" in card, card
        # nothing of the dataset is loaded behind the question
        assert not [u for u in requests if "/data/cells" in u or "/data/subset" in u], requests
        assert page.locator(f".tile[data-tile-id='{PLOT}']").count() == 0
        page.wait_for_function("() => document.activeElement && document.activeElement.id === 'open-link-open'", timeout=10_000)  # Open is focused: one Enter
        # Cancel: the welcome screen, with the link offered there, and the link still in the address
        page.click("#open-link-cancel")
        page.wait_for_function("() => !document.querySelector('#open-link-modal.show')", timeout=10_000)
        page.wait_for_function("() => /Link not opened/.test(document.body.innerText)", timeout=30_000)
        assert page.locator(f".tile[data-tile-id='{PLOT}']").count() == 0
        assert "#view=" in page.evaluate("() => location.hash") and "dataset_path=a.zarr" in page.evaluate("() => location.search")
        # Open: the view, with the dataset (a fresh visit of the same link, in another tab)
        page2 = s.context.new_page()
        page2.goto(link)
        page2.wait_for_selector(MODAL, timeout=60_000)
        page2.wait_for_selector(f"{CARD} .session-card-title", timeout=30_000)
        page2.click("#open-link-open")
        _wait_plot(page2)
        _count(page2, "300")
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_a_cancelled_link_asks_again_on_reload_instead_of_opening(servers):
    base, _ = servers["ask"]
    s = Session(base, width=1300, height=900)
    page = s.page
    try:
        page.goto(_url(base, _view("a.zarr", 300)))
        page.wait_for_selector(MODAL, timeout=60_000)
        page.click("#open-link-cancel")
        page.wait_for_function("() => !document.querySelector('#open-link-modal.show')", timeout=10_000)
        page.wait_for_function("() => /Link not opened/.test(document.body.innerText)", timeout=30_000)
        page.reload()
        page.wait_for_selector(MODAL, timeout=60_000)
        assert page.locator(f".tile[data-tile-id='{PLOT}']").count() == 0, "a reload is not a yes"
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_ticking_stops_the_question_and_the_check_box_in_open_link_brings_it_back(servers):
    base, _ = servers["ask"]
    link = _url(base, _view("a.zarr", 300))
    s = Session(base, width=1300, height=900)
    page = s.page
    try:
        page.goto(link)
        page.wait_for_selector(f"{CARD} .session-card-title", timeout=30_000)
        page.check("#open-link-tick")
        page.click("#open-link-open")
        _wait_plot(page)
        assert _ticked(page) == "off", "the tick is kept in this browser"
        # a second link, a fresh navigation: opens at once
        page.goto(_url(base, _view("c.zarr", 2000, subset={"n": 300, "seed": 0})))
        _wait_plot(page)
        _no_dialog(page, "the tick is set")
        # the check box at the foot of Open link… mirrors it; unticking it makes the next link ask
        page.click("#btn-open-link")
        page.wait_for_selector("#open-link-ask", state="visible", timeout=10_000)
        assert not page.is_checked("#open-link-ask")
        page.check("#open-link-ask")
        assert _ticked(page) is None
        page.goto(link)
        page.wait_for_selector(MODAL, timeout=60_000)
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_a_heavy_link_asks_with_the_tick_set_and_open_n_cells_opens_the_subsample_without_a_second_question(servers):
    base, _ = servers["ask"]
    heavy = _url(base, _view("c.zarr", 2000, subset=None))      # every one of 2,000 cells: above the 500 line and past the 1,500 of large-plot mode
    s = Session(base, width=1300, height=900)
    page = s.page
    try:
        page.goto(base + "/")
        page.evaluate("(k) => localStorage.setItem(k, 'off')", KEY)
        page.goto(heavy)
        page.wait_for_selector(MODAL, timeout=60_000)
        page.wait_for_selector(f"{CARD} .open-link-heavy", timeout=30_000)
        said = page.inner_text(f"{CARD} .open-link-heavy")
        assert "Asked because this link shows 2,000 cells." in said and "Estimated time to draw" in said and "large-plot mode" in said, said
        assert page.is_hidden("#open-link-tick-row"), "the tick is for ordinary links"
        sample = page.inner_text("#open-link-sample")
        assert sample == "Open 1,000 cells", sample
        page.click("#open-link-sample")
        _wait_plot(page)
        _count(page, "1,000 of 2,000")
        # one question in the whole run: no growth-guard question after the card's, and one dialog at a time
        _no_dialog(page, "the card was the one question")
        assert page.locator(".notification-ask").count() == 0, "the growth guard did not ask again"
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_a_reload_back_and_a_link_without_a_view_never_ask(servers):
    base, _ = servers["ask"]
    link = _url(base, _view("a.zarr", 300))
    s = Session(base, width=1300, height=900)
    page = s.page
    try:
        # a link without a view opens the dataset at the server's default: no question
        page.goto(_url(base, _view("a.zarr", 300), with_view=False))
        _no_dialog(page, "a link without a view")
        page.wait_for_function("() => /a\\.zarr/.test(document.getElementById('dataset-button').textContent)", timeout=60_000)
        # a link with a view asks once; opened, a reload does not ask
        page = s.context.new_page()
        page.goto(link)
        page.wait_for_selector(f"{CARD} .session-card-title", timeout=30_000)
        page.click("#open-link-open")
        _wait_plot(page)
        # drawn, so a reload is not mistaken for the end of a page that did not finish (utils/last-sessions.js linkDidNotFinish)
        page.wait_for_function("() => { const g = document.querySelector('.js-plotly-plot'); return !!g && !!g._fullData && g._fullData.length > 0; }", timeout=60_000)
        _count(page, "300")
        page.wait_for_function("() => !(window.sessionManager && window.sessionManager.restoreMarker && window.sessionManager.restoreMarker())", timeout=60_000)
        page.reload()
        _wait_plot(page)
        _no_dialog(page, "a reload")
        # Back and Forward to a page of the history are not a fresh visit either
        page.goto(base + "/?dataset_path=" + urllib.parse.quote("c.zarr"))
        page.wait_for_function("() => /c\\.zarr/.test(document.getElementById('dataset-button').textContent)", timeout=60_000)
        page.go_back()
        _no_dialog(page, "Back")
        page.go_forward()
        _no_dialog(page, "Forward")
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_confirm_links_off_opens_an_ordinary_link_at_once_and_a_heavy_one_still_asks(servers):
    base, _ = servers["off"]
    s = Session(base, width=1300, height=900)
    page = s.page
    try:
        page.goto(_url(base, _view("a.zarr", 300)))
        _wait_plot(page)
        _no_dialog(page, "the site says off")
        page.goto(_url(base, _view("c.zarr", 2000, subset=None)))
        page.wait_for_selector(MODAL, timeout=60_000)
        page.wait_for_selector(f"{CARD} .open-link-heavy", timeout=30_000)
        assert s.errors == [], s.errors
    finally:
        s.close()

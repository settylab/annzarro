"""A link is pasted into an open view, and its dataset cannot be opened: the layout is shown without data and gets no entry in the history.

The view before it stands in the address with its last change: a reload opens it, as the notice says, and nothing the user does from there
writes over it. A link whose dataset is there and differs has its entry before the user is asked: there Back returns, as the notice says.
"""
import base64
import json
import os
import urllib.parse

import pytest

from annzarro.tests.browser.test_plot_options import _menu
from annzarro.tests.browser.test_restricted_collaborator import SHOWN_DATASET, served, sign_in  # noqa: F401
from annzarro.tests.browser.test_subset_filter_carry import PLOT, _link
from annzarro.tests.ui_helpers import BROWSER, browser_row

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

ENGINES = [e for e in os.environ.get("ANNZARRO_BROWSERS", "chromium").split(",") if e]
OPENED = ".notification:has(.notification-title:text-is('Link opened'))"
SAID = "Link opened on this server. Reload the page to return to the view you had."
#: the dataset, and the size the plot has in the panel's settings, once it is drawn
STANDS = f"""([dataset, size]) => {{ if (!window.PanelManager || !window.PanelManager.isReady() || !window.sessionManager) return false; const gd = document.querySelector(".tile[data-tile-id='{PLOT}'] .js-plotly-plot"), cfg = window.sessionManager.captureView().layout.panelConfigs['{PLOT}'];
    return ({SHOWN_DATASET})()?.endsWith(dataset) && !!(gd && gd._fullLayout && (gd.data || []).some((t) => t.x && t.x.length)) && !!cfg && Math.abs(cfg.pointSize - size) < 0.1; }}"""


@pytest.fixture(params=ENGINES)
def browser(request):
    with playwright.sync_playwright() as p:
        b = getattr(p, request.param).launch()
        yield b
        b.close()


def _own(errors):
    """WebKit calls a request that a reload or a step cuts off an error of the page."""
    return [e for e in errors if "due to access control checks" not in e]


def _sized(base, path, size, **extra):
    """The address of a view on `path` whose plot has points of `size`."""
    head, view = _link(base, path).split("#view=")
    view = json.loads(base64.urlsafe_b64decode(view + "=" * (-len(view) % 4)))
    view["layout"]["panelConfigs"][PLOT]["pointSize"] = size
    view.update(extra)
    return f"{head}#view={base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip('=')}"


def _open(page, link, was=None):
    """Open link..., the link, Open; `was`: the address the page still has as the dialog is asked for."""
    held = page.evaluate("() => { const at = location.href; document.getElementById('btn-open-link').click(); return at; }")
    assert was is None or held == was, "the case: the last change is not written yet"
    page.wait_for_selector("#open-link-field", state="visible", timeout=20000)
    page.fill("#open-link-field", link)
    page.wait_for_function("() => !document.getElementById('open-link-open').disabled", timeout=60000)
    page.click("#open-link-open")


def _paste(page, link, was=None):
    _open(page, link, was)
    page.wait_for_selector(OPENED, timeout=30000)
    page.wait_for_function(f"() => !({SHOWN_DATASET})()", timeout=20000)
    page.wait_for_selector(".notification-title:text-is('Dataset not available')", timeout=20000)


def _close_notices(page):
    """Each by its own button, in one step of the page: a short notice may go by itself between a look at it and a click."""
    page.wait_for_function("""() => { const left = document.querySelectorAll('.notification .notification-close');
        for (const button of left) button.click();
        return !left.length; }""", timeout=10000)


def _own_view(page, base, data, start):
    """bob's own view, by one of three ways; the size its points have at last."""
    page.goto(_sized(base, f"{data}/in.zarr", 5))
    page.wait_for_function(STANDS, arg=["in.zarr", 5], timeout=60000)
    page.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30000)
    if start == "opened by its link":
        _paste(page, _sized(base, f"{data}/out.zarr", 3))
        return 5
    if start == "a second link after a first":
        _paste(page, _sized(base, f"{data}/out.zarr", 3))
        page.locator(OPENED).locator(".notification-close").click()
        page.wait_for_selector(OPENED, state="detached")
        _paste(page, _sized(base, f"{data}/hidden/deep.zarr", 4))
        return 5
    _menu(page, PLOT, "points")
    was = page.url
    page.fill(f"#point-size-input-{PLOT}", "9")
    page.press(f"#point-size-input-{PLOT}", "Tab")
    _paste(page, _sized(base, f"{data}/out.zarr", 3), was)
    return 9


STARTS = ["opened by its link", "a change just before", "a second link after a first"]


@pytest.mark.parametrize("start", STARTS)
def test_a_reload_returns_to_the_view_before_as_the_notice_says(browser, served, start):  # noqa: F811
    app, base, data = served
    context, page, errors = sign_in(browser, base, "bob")
    try:
        size = _own_view(page, base, data, start)
        assert SAID in page.inner_text(OPENED) and "Back" not in page.inner_text(OPENED)
        page.reload()
        page.wait_for_function(STANDS, arg=["in.zarr", size], timeout=60000)
        assert not _own(errors), errors
    finally:
        context.close()


def test_what_is_closed_in_the_layout_without_data_is_not_closed_in_the_view_before(browser, served):  # noqa: F811
    """A plot without data has no settings to change; it can be closed."""
    app, base, data = served
    context, page, errors = sign_in(browser, base, "bob")
    try:
        size = _own_view(page, base, data, "a change just before")
        _close_notices(page)
        page.click(f".tile[data-tile-id='{PLOT}'] .tile-close")
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", state="detached", timeout=20000)
        page.reload()
        page.wait_for_function(STANDS, arg=["in.zarr", size], timeout=60000)
        assert not _own(errors), errors
    finally:
        context.close()


@pytest.mark.parametrize("answer", ["Keep without data", "Change dataset"])
def test_a_link_whose_dataset_differs_has_its_entry_and_back_returns_as_the_notice_says(browser, served, answer):  # noqa: F811
    app, base, data = served
    context, page, errors = sign_in(browser, base, "bob")
    try:
        page.goto(_sized(base, f"{data}/in.zarr", 5))
        page.wait_for_function(STANDS, arg=["in.zarr", 5], timeout=60000)
        page.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30000)
        page.wait_for_function("() => !!((window.sessionManager.captureView().store || {}).fp || {}).n_obs", timeout=30000)
        store = page.evaluate("() => window.sessionManager.captureView().store")
        store["fp"]["n_obs"] += 1
        _menu(page, PLOT, "points")
        was = page.url
        page.fill(f"#point-size-input-{PLOT}", "9")
        page.press(f"#point-size-input-{PLOT}", "Tab")
        _open(page, _sized(base, f"{data}/in.zarr", 3, store=store), was)
        page.locator(".notification-ask button", has_text=answer).click(timeout=30000)
        page.wait_for_selector(OPENED, timeout=30000)
        told = page.inner_text(OPENED)
        assert "Link opened on this server. Back returns to the view you had." in told and "Reload" not in told, told
        if answer == "Change dataset":
            page.locator(BROWSER).wait_for(state="visible", timeout=20000)
            page.keyboard.press("Escape")
            page.locator(BROWSER).wait_for(state="hidden", timeout=20000)
        page.go_back()
        page.wait_for_function(STANDS, arg=["in.zarr", 9], timeout=60000)
        assert not _own(errors), errors
    finally:
        context.close()


@pytest.mark.parametrize("chosen", ["in.zarr", "p.zarr"], ids=["their own again", "another one"])
@pytest.mark.parametrize("start", STARTS)
def test_a_dataset_chosen_there_leaves_the_view_before_one_step_back(browser, served, start, chosen):  # noqa: F811
    app, base, data = served
    context, page, errors = sign_in(browser, base, "bob")
    try:
        size = _own_view(page, base, data, start)
        page.locator(".notification button", has_text="Change dataset").last.click()
        if chosen == "p.zarr":
            browser_row(page, "pub").locator(".dsb-name").click()
        browser_row(page, chosen).locator(".dsb-name").click()
        page.locator(BROWSER).wait_for(state="hidden", timeout=30000)
        page.wait_for_function(STANDS, arg=[chosen, 4 if start == STARTS[2] else 3], timeout=60000)
        page.wait_for_function("() => window.history.state && window.history.state.azIdx > 0", timeout=20000)
        page.go_back()
        page.wait_for_function(STANDS, arg=["in.zarr", size], timeout=60000)
        assert not _own(errors), errors
    finally:
        context.close()


def test_where_there_was_no_view_no_way_back_is_promised(browser, served):  # noqa: F811
    app, base, data = served
    context, page, errors = sign_in(browser, base, "bob")
    try:
        page.goto(base + "/")
        page.wait_for_function("() => !!(window.annzarro && window.annzarro.ready)", timeout=30000)
        page.evaluate("() => window.annzarro.ready")
        _paste(page, _sized(base, f"{data}/out.zarr", 3))
        told = page.inner_text(OPENED)
        assert "Link opened on this server." in told and "return" not in told, told
        assert not _own(errors), errors
    finally:
        context.close()


def test_the_last_session_has_the_view_before_too(browser, served):  # noqa: F811
    """In Load panel set, once the notices are closed: as it was last autosaved. A change of the last moment is brought by the reload alone."""
    app, base, data = served
    context, page, errors = sign_in(browser, base, "bob")
    try:
        page.goto(_sized(base, f"{data}/in.zarr", 5))
        page.wait_for_function("() => [localStorage, sessionStorage].some((s) => Object.keys(s).some((k) => /\"pointSize\":5[,}]/.test(s.getItem(k) || '')))", timeout=60000)
        _paste(page, _sized(base, f"{data}/out.zarr", 3))
        _close_notices(page)
        page.click("#btn-load-session")
        page.wait_for_selector("#session-modal", state="visible")
        page.locator("#session-modal .last-session .session-load").first.click(timeout=20000)
        page.wait_for_function(STANDS, arg=["in.zarr", 5], timeout=60000)
        assert not _own(errors), errors
    finally:
        context.close()

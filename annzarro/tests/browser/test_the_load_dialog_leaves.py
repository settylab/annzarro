"""A last session loaded from the Load dialog: the dialog leaves at the press, so nothing covers the page while it loads, and none stands there when a Back ends the load."""
from annzarro.tests.browser.loading_helpers import hold
from annzarro.tests.browser.test_an_entry_names_the_cells_shown import _link, _press_link, _stands, _start, page, served  # noqa: F401  (page, served: fixtures)
from annzarro.tests.browser.waits import expect_stays


def test_a_back_while_the_last_session_loads_leaves_no_dialog(page, served):  # noqa: F811
    _start(page, served, 200)
    page.evaluate("() => window.sessionManager.saveToLocalStorage && window.sessionManager.saveToLocalStorage()")
    page.wait_for_function("() => [localStorage, sessionStorage].some((s) => Object.keys(s).some((k) => /cell-plot-A/.test(s.getItem(k) || '')))", timeout=60000)
    _press_link(page, _link(served, "two"))
    _stands(page, 200, "two")
    for close in page.locator(".notification-close").all():
        close.click()
    release = hold(page, ("/data/obs", "/data/structure"))
    page.click("#btn-load-session")
    page.wait_for_selector("#session-modal", state="visible")
    at = page.evaluate("() => (history.state || {}).azIdx || 0")
    page.locator("#session-modal .last-session .session-load").first.click(timeout=20000)
    page.wait_for_function("(at) => ((history.state || {}).azIdx || 0) > at", arg=at, timeout=30000)
    page.evaluate("() => history.back()")
    page.wait_for_function("(at) => ((history.state || {}).azIdx || 0) === at", arg=at, timeout=20000)
    release()
    _stands(page, 200, "two")
    expect_stays(lambda: page.locator("#session-modal").is_hidden(), "no dialog over the view", page=page, seconds=2)


def test_nothing_covers_the_page_while_the_last_session_loads(page, served):  # noqa: F811
    """The dialog leaves at the press, not once the session is there."""
    _start(page, served, 200)
    page.evaluate("() => window.sessionManager.saveToLocalStorage()")
    _press_link(page, _link(served, "two"))
    _stands(page, 200, "two")
    page.click("#btn-load-session")
    page.wait_for_selector("#session-modal", state="visible")
    load = page.locator("#session-modal .last-session .session-load").first
    load.wait_for(timeout=20000)
    page.wait_for_function("() => { const b = document.querySelector('#session-modal .last-session .session-load'); return b && !b.disabled; }", timeout=30000)
    release = hold(page, ("/data/fingerprint", "/data/structure", "/data/cells", "/data/subset", "/data/obs"))
    load.click()
    try:
        page.locator("#session-modal").wait_for(state="hidden", timeout=8000)      # AT THE QUESTION: the session still loads
    finally:
        release()
    _stands(page, 200, "one")


def test_a_last_session_that_is_not_there_any_more_is_said_on_the_page(page, served):  # noqa: F811
    """Another tab forgot it meanwhile: the dialog is gone, so the page says it."""
    _start(page, served, 200)
    page.evaluate("() => window.sessionManager.saveToLocalStorage()")
    _press_link(page, _link(served, "two"))
    _stands(page, 200, "two")
    page.click("#btn-load-session")
    page.wait_for_selector("#session-modal", state="visible")
    page.locator("#session-modal .last-session .session-load").first.wait_for(timeout=20000)
    page.wait_for_function("() => { const b = document.querySelector('#session-modal .last-session .session-load'); return b && !b.disabled; }", timeout=30000)
    page.evaluate("() => { for (const s of [localStorage, sessionStorage]) for (const k of Object.keys(s)) if (/cell-plot-A/.test(s.getItem(k) || '')) s.removeItem(k); }")
    page.locator("#session-modal .last-session .session-load").first.click()
    page.locator("#session-modal").wait_for(state="hidden", timeout=8000)
    page.locator(".notification", has_text="no longer kept in this browser").wait_for(timeout=20000)
    _stands(page, 200, "two")

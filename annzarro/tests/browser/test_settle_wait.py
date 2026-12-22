"""The wait in settle.py itself, on a page of a few lines: it must not pass before a late answer has landed, and a page
it has finished with must still be heard when it throws afterwards."""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.settle import check_late, count_due, retire, wait_state, watch  # noqa: E402

PAGE = "http://settle.test/"
TEXT = "() => document.body.textContent"
# the worker's own timers are not the page's: only the message it was asked for tells the page that something is due
WORKER = """(ms) => {
  const code = 'onmessage = (e) => setTimeout(() => postMessage("answered"), e.data);';
  const w = new Worker(URL.createObjectURL(new Blob([code], { type: 'text/javascript' })));
  w.onmessage = (e) => { document.body.textContent = e.data; };
  w.postMessage(ms);
}"""


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        try:
            yield b
        finally:
            b.close()


def _open(browser):
    context = watch(browser.new_context())
    page = context.new_page()
    count_due(page)
    page.route(PAGE, lambda route: route.fulfill(content_type="text/html", body="<body>asked</body>"))
    page.goto(PAGE)
    return context, page


@pytest.mark.parametrize("ms", [300, 700])
def test_a_late_answer_of_a_worker_is_waited_for(browser, ms):
    context, page = _open(browser)
    try:
        page.evaluate(WORKER, ms)
        assert wait_state(page, TEXT) == "answered"
    finally:
        context.close()


def test_a_late_timer_is_waited_for(browser):
    context, page = _open(browser)
    try:
        page.evaluate("() => { setTimeout(() => { document.body.textContent = 'redrawn'; }, 700); }")
        assert wait_state(page, TEXT) == "redrawn"
    finally:
        context.close()


def test_an_error_thrown_after_the_wait_fails_the_module(browser):
    context, page = _open(browser)
    # frames are not counted: the wait passes, and the error comes half a second later
    page.evaluate("""() => { const t = performance.now(); const tick = () => {
        if (performance.now() - t > 500) throw new Error('thrown late'); requestAnimationFrame(tick); }; tick(); }""")
    assert wait_state(page, TEXT) == "asked"
    assert not context.az_errors, "the error came before the wait had passed: this test says nothing"
    retire(context)
    with pytest.raises(AssertionError, match="thrown late"):
        check_late(browser)

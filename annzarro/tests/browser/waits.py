"""Waiting in browser tests (0.8.0 rule): wait on a condition, never on the clock.

Use ``expect(...)``, ``page.wait_for_function``, ``page.expect_response`` or a ``[data-state]`` attribute to wait for
something to happen. The one place a clock is right is before a NEGATIVE assertion, where nothing is there to wait
for: "the request never goes out", "the panel does not change". ``expect_stays`` is that place, and it takes the
reason, so a reader sees why the test cannot wait on a condition. A new browser test file that calls
``page.wait_for_timeout`` or ``time.sleep`` itself fails ``tests/static/test_no_fixed_waits.py``.
"""
import time

MIN_REASON = 12


def expect_stays(check, reason, *, page=None, seconds=0.5, interval=0.05):
    """Assert that ``check()`` holds now, at every ``interval`` seconds and at the end of ``seconds``.

    ``check`` returns a truthy value or raises ``AssertionError`` (a Playwright ``expect(...)`` with a short
    timeout does). ``reason`` says why this assertion is negative and cannot wait for an event. With ``page``
    the pause is ``page.wait_for_timeout`` (route handlers and events run only while Playwright waits); without
    it, ``time.sleep``. Returns the number of times ``check`` ran.
    """
    if not isinstance(reason, str) or len(reason.strip()) < MIN_REASON:
        raise ValueError("expect_stays needs a reason of at least a few words: why can the test not wait on a condition?")
    if seconds <= 0 or interval <= 0:
        raise ValueError("seconds and interval must be positive")
    deadline = time.monotonic() + seconds
    runs = 0
    while True:
        result = check()
        runs += 1
        if result is not None and not result:
            raise AssertionError(f"expected to stay true for {seconds}s ({reason}); failed at run {runs}")
        left = deadline - time.monotonic()
        if left <= 0:
            return runs
        pause = min(interval, left)
        if page is not None:
            page.wait_for_timeout(pause * 1000)
        else:
            time.sleep(pause)


def _wait(page, condition, what, timeout=30.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return
        page.evaluate("() => new Promise((r) => requestAnimationFrame(r))")      # lets the page and the route handlers run
    raise AssertionError(what)


def dialog_open(page, timeout=30000):
    """Until the question of the Agents interface is fully open. ``.show`` stands from the first moment of the fade, and until its end no
    answer counts, nor before it has stood its time (static/js/agents/modal.js, which marks it): a click that comes sooner does nothing, as it should. Says what it saw where it gives up."""
    try:
        page.wait_for_function("""() => {
            const el = document.querySelector('.agents-dialog.show'), modal = el && window.bootstrap.Modal.getInstance(el);
            if (el && !el.__shownSince) el.__shownSince = performance.now();
            return !!modal && modal._isShown && !modal._isTransitioning && el.hasAttribute('data-answers'); }""", timeout=timeout)
    except Exception as error:
        raise AssertionError(f"the question is not fully open after {timeout} ms: {page.evaluate(DIALOG_STATE)}") from error


DIALOG_STATE = """() => [...document.querySelectorAll('.agents-dialog')].map((el) => {
    const modal = window.bootstrap.Modal.getInstance(el), of = (e) => { const c = getComputedStyle(e); return { opacity: c.opacity, transform: c.transform, transition: c.transition }; };
    return { classes: el.className, isShown: modal && modal._isShown, isTransitioning: modal && modal._isTransitioning, dialog: of(el), box: of(el.querySelector('.modal-dialog')),
        reducedMotion: matchMedia('(prefers-reduced-motion: reduce)').matches, visibility: document.visibilityState, focus: document.hasFocus(),
        msSinceShow: el.__shownSince ? Math.round(performance.now() - el.__shownSince) : null }; })"""


#: a little more than static/js/agents/press-guard.js asks for
CARD_STOOD_MS = 700


def card_stood(page):
    """Let the cards of the Agents panel stand as long as a press on one needs (press-guard.js). There the time itself is the condition, and the frames that the page
    paints add it up: a page that stands still meanwhile adds little. The page sees a new button at one frame and begins its time at the next, so that one is not counted."""
    page.evaluate("""(ms) => new Promise((done) => { let left = ms, was = 0, frames = 0;
        const step = () => { const now = performance.now(); if (frames > 1) left -= Math.min(now - was, 200); was = now; frames += 1;
            if (left <= 0) done(); else requestAnimationFrame(step); };
        requestAnimationFrame(step); })""", CARD_STOOD_MS)

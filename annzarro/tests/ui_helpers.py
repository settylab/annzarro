"""Helpers for the browser and end-to-end tests that drive the page with Playwright.

``open_dataset`` is how a test opens a dataset: through the page's one entry point
(``DatasetState``, static/js/utils/dataset-state.js), or by loading the link
``?dataset_path=``. No test needs to know which control the page offers for choosing a dataset, so
replacing that control changes this module and not the tests. A test of the control itself
(test_dataset_browser.py, test_dataset_browser_a11y.py) drives the dataset button and the browser;
the helpers at the end of this module are what those tests and the ones that choose a dataset
through the dialog share.
"""
import time
import urllib.parse

from annzarro.tests.browser.waits import expect_stays

#: The state of the page's current dataset (``window.annzarro.getDataset()``), as a JavaScript function.
STATE = "() => (window.annzarro && window.annzarro.getDataset) ? window.annzarro.getDataset() : null"


#: The path of the dataset that is opening or open in the page, or null (``window.annzarro.getDataset()``).
SHOWN_DATASET = ("() => { const s = window.annzarro && window.annzarro.getDataset && window.annzarro.getDataset();"
                 " return s && (s.status === 'open' || s.status === 'opening') ? s.path : null; }")


def dataset_state(page):
    """The page's current dataset: ``{path, label, status, error, failed}``, or None before the page starts."""
    return page.evaluate(STATE)


def dataset_path(page):
    """The path of the dataset that is opening or open in the page, or None."""
    state = dataset_state(page)
    return state["path"] if state and state["status"] in ("opening", "open") else None


def wait_for_open(page, path=None, *, timeout=60_000):
    """Wait until the page's dataset is open (and is ``path``, or ends with it, when given); returns the state.

    A dataset that failed to open is raised at once with the page's reason instead of timing out.
    """
    page.wait_for_function(
        """([want]) => {
            const s = window.annzarro && window.annzarro.getDataset && window.annzarro.getDataset();
            if (!s) return false;
            if (s.failed) throw new Error('the dataset did not open: ' + s.failed.message);
            if (s.status === 'none' && s.error) throw new Error('the dataset did not open: ' + s.error);
            return s.status === 'open' && !!s.path && (!want || s.path === want || s.path.endsWith(want));
        }""", arg=[path], timeout=timeout)
    return dataset_state(page)


def start_open_dataset(page, path, *, timeout=60_000):
    """Ask the page to open ``path`` and return at once, for a test that holds the page's requests meanwhile."""
    page.wait_for_function("() => !!(window.annzarro && window.annzarro.openDataset)", timeout=timeout)
    page.evaluate("(path) => { window.annzarro.openDataset(path); }", path)


def open_dataset(page, path, *, base=None, timeout=60_000):
    """Open the dataset ``path`` in ``page`` and wait until it is open; returns the state.

    With ``base`` (the server's URL) the page loads ``<base>/?dataset_path=<path>``, as a share link does.
    Without it the page must already have loaded the app, and the dataset is opened as the user would
    choose it (source ``user``, so it is also recorded as recently opened).
    """
    if base is not None:
        page.goto(f"{base.rstrip('/')}/?dataset_path={urllib.parse.quote(path, safe='/:')}")
    else:
        start_open_dataset(page, path, timeout=timeout)
    return wait_for_open(page, path, timeout=timeout)


# ---- the dataset button and the dataset browser (static/js/utils/dataset-button.js, dataset-browser.js) ----

#: The button at the left of the dataset bar that names the open dataset and opens the browser.
BUTTON = "#dataset-button"
#: The dataset browser dialog.
BROWSER = "#dataset-browser"
#: A table row of the browser (a store or a folder), and its name button.
ROW = f"{BROWSER} #dsb-table tbody tr.dsb-row"


def button_text(page):
    """What the dataset button says (the cut name, or "Open a dataset...", "No data: ...")."""
    return page.inner_text(f"{BUTTON} .dataset-button-name").strip()


def button_state(page):
    """``none``, ``opening``, ``open``, ``nodata`` or ``unavailable``: the state the button shows."""
    return page.get_attribute(BUTTON, "data-state")


def open_browser(page, *, query=None, shortcut=False, timeout=30_000):
    """Open the dataset browser (the button, or Ctrl+O with ``shortcut``) and wait until it has listed something.

    ``query`` is typed into its search field. Returns the dialog locator.
    """
    # The button is in the page's HTML and the app wires it (and Ctrl+O) while it starts; a click or a
    # key before that is lost, so wait until the app says it has finished starting.
    page.wait_for_function("() => !!(window.annzarro && window.annzarro.ready)", timeout=timeout)
    page.evaluate("() => window.annzarro.ready")
    if shortcut:
        page.keyboard.press("Control+o")
    else:
        page.click(BUTTON)
    dialog = page.locator(BROWSER)
    dialog.wait_for(state="visible", timeout=timeout)
    page.wait_for_function(
        "() => { const w = document.querySelector('#dsb-table-wrap');"
        " return w && (w.querySelector('#dsb-table tbody tr') || w.querySelector('.dsb-state')) && !/Loading/.test(w.innerText); }",
        timeout=timeout)
    page.wait_for_function("() => document.activeElement && document.activeElement.id === 'dsb-search'", timeout=5_000)
    if query is not None:
        page.fill("#dsb-search", query)
    return dialog


def browser_rows(page):
    """The path of every row of the browser's table, in order."""
    return page.eval_on_selector_all(f"{ROW}[data-kind]", "rows => rows.map(r => r.dataset.path)")


def browser_row(page, suffix):
    """The row whose path ends with ``suffix``."""
    return page.locator(f"{ROW}[data-path$='{suffix}']")


def choose_in_browser(page, suffix, *, query=None):
    """Open the browser, search for ``query`` if given, and open the store whose path ends with ``suffix`` (a click on its name)."""
    open_browser(page, query=query)
    row = browser_row(page, suffix)
    row.first.wait_for(timeout=30_000)
    row.first.locator(".dsb-name").click()


def close_browser(page):
    """Close the browser with Escape and wait until it is gone."""
    page.keyboard.press("Escape")
    page.locator(BROWSER).wait_for(state="hidden", timeout=10_000)


_CHOOSE_PALETTE = """([selector, value]) => {
  const select = document.querySelector(selector);
  if (!select) return {error: 'no such select: ' + selector};
  const option = Array.from(select.options).find((o) => o.value === value);
  if (!option) return {error: 'no option ' + JSON.stringify(value) + ' in ' + selector};
  select.value = value;
  select.dispatchEvent(new Event('change', {bubbles: true}));
  return {text: option.textContent};
}"""

_PICKER_SHOWS = """([selector, text]) => {
  const select = document.querySelector(selector);
  const key = select.id || select.classList[select.classList.length - 1];
  const root = Array.from(document.querySelectorAll('[data-palette-picker]')).find((r) => r.dataset.palettePicker === key);
  return !!root && root.querySelector('.az-map-picker__name').textContent === text;
}"""


def choose_palette(page, selector, value, *, timeout=10_000):
    """Choose palette `value` in the palette menu whose value holder is the <select> at `selector`.

    The menu (ui/palette-picker.js) keeps its <select> in the page as the value holder, hidden, so Playwright's
    ``select_option`` (which waits for a visible select) cannot reach it. This sets the select to the option and
    dispatches ``change`` on it, the event the picker sends on a choice, so the application path under test is the
    same. It fails, as ``select_option`` did, when the select or the option does not exist, and then waits until the
    picker's button shows the option's name, which a ``select_option`` on a hidden holder could never check.
    """
    got = page.evaluate(_CHOOSE_PALETTE, [selector, value])
    assert "error" not in got, got["error"]
    page.wait_for_function(_PICKER_SHOWS, arg=[selector, got["text"]], timeout=timeout)


_PICKER_NAME = """([selector, name]) => {
  const select = document.querySelector(selector);
  const shown = select.parentElement.querySelector('.az-strip-picker__name');
  return !!shown && shown.textContent === name;
}"""


def choose_map(page, selector, value, *, timeout=10_000):
    """Choose color map `value` in the map menu whose value holder is the <select> at `selector`.

    The map menus (ui/map-picker.js) keep their <select> in the page as the value holder, hidden, so ``select_option`` (which waits
    for a visible select) cannot reach it. This sets the select to the option and dispatches ``change`` on it, the event the picker
    sends on a choice, so the application path under test is the same. It fails, as ``select_option`` did, when the select or the
    option does not exist, and then waits until the menu's button shows the map's name.
    """
    got = page.evaluate(_CHOOSE_PALETTE, [selector, value])
    assert "error" not in got, got["error"]
    page.wait_for_function(_PICKER_NAME, arg=[selector, value], timeout=timeout)


# ---- the page at rest ----

# the value of `snapshot` (a JavaScript function) unchanged over `frames` animation frames; a page that never rests fails
_STILL = """async ({ frames, ms }) => {
  const snapshot = %s;
  const frame = () => new Promise((resolve) => requestAnimationFrame(resolve));
  const end = performance.now() + ms;
  let last = JSON.stringify(snapshot());
  for (let still = 0; still < frames; still += 1) {
    await frame();
    const now = JSON.stringify(snapshot());
    if (now !== last) { still = 0; last = now; }
    if (performance.now() > end) throw new Error('still moving after ' + ms + ' ms: ' + now.slice(0, 2000));
  }
}"""


def wait_still(page, snapshot, *, frames=10, timeout=30_000):
    """Wait until ``snapshot()`` (JavaScript) has not changed for ``frames`` frames. An old state is still too: wait
    for what the test is about first, and for this afterwards."""
    page.evaluate(_STILL % snapshot, {"frames": frames, "ms": timeout})


_TILES = """() => [...document.querySelectorAll('.tile, .js-plotly-plot, .notification')]
    .map((e) => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height, e.className]; })"""


def wait_until_settled(page, *, timeout=60_000):
    """Wait until the page says its figures are final (``annzarroHeadless.settled``, what ``annzarro export`` waits
    for: no dataset or figure load in flight, every plot drawn or saying why not), then until no tile, plot or notice
    has moved for 10 frames. For a view that was just loaded; after a change on a settled page, wait for the change first.
    Use this where the app's own word that its figures are final is enough; use browser/settle.py (count_due, wait_state) to
    count requests and timers from outside and to get back a state to compare.
    """
    page.wait_for_function("() => !!(window.annzarroHeadless && window.annzarroPlots)", timeout=timeout)
    page.evaluate("""async (ms) => {
        const reply = await window.annzarroHeadless.settled(window.annzarroPlots(), { timeoutMs: ms });
        if (!reply.ok) throw new Error('the page did not settle: ' + JSON.stringify(reply));
    }""", timeout)
    wait_still(page, _TILES, timeout=timeout)


_HEADER = """() => [...document.querySelectorAll('#app-header, #app-header *, #dataset-stats, #dataset-stats *')]
    .map((e) => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height, e.getAttribute('class'), e.value, e.scrollLeft, e.childElementCount ? '' : e.textContent]; })"""


def wait_header_still(page, frames=10):
    """For layout measurements of the header and the dataset bar, after what the test waits for has arrived: fonts
    loaded, and the header, the bar and the focus inputs unmoved and unchanged for ``frames`` frames."""
    page.evaluate("async () => { await document.fonts.ready; }")
    wait_still(page, _HEADER, frames=frames)


# A page may throw from a timer a while after it has loaded, and no event says that none is coming. Where a test fails on
# page errors, the page therefore stays open for as long as its loading used to sleep: a test that runs longer pays
# nothing, a shorter one waits out the rest at its end.
def expect_late_errors(page, seconds):
    """Call where a page has finished loading."""
    page._late_errors_until = max(getattr(page, "_late_errors_until", 0.0), time.monotonic() + seconds)


def wait_for_late_errors(page):
    """Call before the page is closed and its errors are read."""
    if page.is_closed():
        return
    left = getattr(page, "_late_errors_until", 0.0) - time.monotonic()
    if left > 0:
        expect_stays(lambda: True, "a timer of the loaded page may still throw: no event says none is coming",
                     page=page, seconds=left)
    try:
        page.evaluate("() => 0")     # errors are delivered only while a call runs: one more call brings in those already thrown
    except Exception:                # a page that crashed or is navigating: the call has run all the same, and the list is still read
        pass

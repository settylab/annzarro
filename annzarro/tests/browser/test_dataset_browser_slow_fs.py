"""Opening a dataset from the browser while the file system is slow.

The slow file system is a request the page holds (``page.route`` that never answers) and a page-side record
of every ``fetch`` (``window.__fetches``: pending, aborted or done), so a test waits on a state, never on the
clock. Covered: closing the dialog gives up everything it was reading, and a dataset opening in the
background never cancels the listing the dialog shows.

Needs Playwright with Chromium; skipped without it, or failed when ANNZARRO_REQUIRE_BROWSER=1.
"""
from annzarro.tests.e2e.dsb_servers import Session, server  # noqa: F401  (fixture)
import time

from annzarro.tests.ui_helpers import BROWSER, BUTTON, ROW, browser_row, close_browser, dataset_state, open_browser, open_dataset, start_open_dataset, wait_for_open

#: Record every fetch of the page and how it ended (the dialog's requests are plain fetches).
RECORD = """() => {
    if (window.__fetches) return;
    window.__fetches = [];
    const real = window.fetch;
    window.fetch = function (input, init) {
        const record = { url: typeof input === 'string' ? input : input.url, state: 'pending' };
        window.__fetches.push(record);
        const signal = (init && init.signal) || (input && input.signal);
        if (signal) signal.addEventListener('abort', () => { if (record.state === 'pending') record.state = 'aborted'; });
        const promise = real.apply(this, arguments);
        promise.then(() => { if (record.state === 'pending') record.state = 'done'; }, () => { if (record.state === 'pending') record.state = 'failed'; });
        return promise;
    };
}"""
STATE_OF = """([pattern, state]) => (window.__fetches || []).filter(f => new RegExp(pattern).test(f.url) && f.state === state).length"""


def record(page):
    page.evaluate(RECORD)


def wait_fetches(page, pattern, state, count=1):
    try:
        page.wait_for_function(f"([p, s, n]) => ({STATE_OF})([p, s]) >= n", arg=[pattern, state, count], timeout=30_000)
    except Exception as exc:
        seen = page.evaluate("() => (window.__fetches || []).map(f => f.state + ' ' + f.url)")
        raise AssertionError(f"no {state} fetch of {pattern}; the page made: {seen[-12:]}") from exc


def wait_shown(page):
    """The dialog has finished fading in (it takes the focus then); Escape before that is ignored."""
    page.locator(BROWSER).wait_for(state="visible")
    page.wait_for_function("() => document.activeElement && document.activeElement.id === 'dsb-search'", timeout=5_000)


class Held(list):
    """The requests taken by ``hold`` (their routes); ``release`` lets them, and every later request, through."""

    def __init__(self):
        super().__init__()
        self.open = False

    def release(self):
        self.open = True
        for route in self:
            route.continue_()
        self.clear()


def hold(page, pattern):
    """Requests matching ``pattern`` are taken and never answered until ``release()``; returns the ``Held`` taken."""
    held = Held()

    def take(route):
        if held.open:
            route.continue_()
        else:
            held.append(route)

    page.route(pattern, take)
    return held


def test_closing_the_dialog_gives_up_what_a_refresh_and_a_details_read_were_doing(server):
    base, data = server
    s = Session(base)
    page = s.page
    try:
        record(page)
        open_dataset(page, f"{data}/other_small.zarr")          # it becomes a recent: the refresh has a lookup to make
        open_browser(page)
        for pattern in ("**/api/v1/datasets/folder*", "**/api/v1/datasets/lookup", "**/api/v1/datasets/details*"):
            hold(page, pattern)
        page.click("#dsb-refresh")
        wait_fetches(page, r"/api/v1/datasets/folder", "pending")
        wait_fetches(page, r"/api/v1/datasets/lookup", "pending")
        browser_row(page, "other_small.zarr").first.click()
        wait_fetches(page, r"/api/v1/datasets/details", "pending")
        close_browser(page)
        for pattern in (r"/api/v1/datasets/folder", r"/api/v1/datasets/lookup", r"/api/v1/datasets/details"):
            wait_fetches(page, pattern, "aborted")
            assert page.evaluate(STATE_OF, [pattern, "pending"]) == 0, f"{pattern} is still held after the dialog closed"
    finally:
        s.close()


def test_closing_the_dialog_gives_up_what_it_was_reading_to_open(server):
    base, data = server
    s = Session(base)
    page = s.page
    try:
        record(page)
        open_dataset(page, f"{data}/other_small.zarr")
        for pattern in ("**/api/v1/datasets/folder*", "**/api/v1/datasets/lookup", "**/api/v1/datasets?*"):
            hold(page, pattern)
        page.click(BUTTON)
        wait_shown(page)
        wait_fetches(page, r"/api/v1/datasets/lookup", "pending")
        wait_fetches(page, r"/api/v1/datasets\?", "pending")
        close_browser(page)
        for pattern in (r"/api/v1/datasets/lookup", r"/api/v1/datasets\?"):
            wait_fetches(page, pattern, "aborted")
            assert page.evaluate(STATE_OF, [pattern, "pending"]) == 0, f"{pattern} is still held after the dialog closed"
    finally:
        s.close()


def test_a_dataset_opening_does_not_cancel_the_listing_the_dialog_shows(server):
    base, data = server
    s = Session(base)
    page = s.page
    try:
        record(page)
        open_dataset(page, f"{data}/other_small.zarr")
        open_browser(page)
        page.click("[data-place='root']")                        # the data directory's listing is read, and kept for the next showing
        browser_row(page, "short.zarr").first.wait_for(timeout=30_000)
        close_browser(page)
        structure = hold(page, "**/api/v1/data/dataset_structure*short.zarr*")
        folder = hold(page, "**/api/v1/datasets/folder*")
        start_open_dataset(page, f"{data}/short.zarr")
        wait_fetches(page, r"/data/dataset_structure", "pending")
        page.click(BUTTON)                                       # reopened while the dataset opens: the kept listing is shown at once
        wait_shown(page)
        page.click("[data-place='root']")                        # and read again behind it
        wait_fetches(page, r"/api/v1/datasets/folder", "pending")
        structure.release()
        wait_for_open(page, f"{data}/short.zarr")
        assert page.evaluate(STATE_OF, [r"/api/v1/datasets/folder", "aborted"]) == 0, "the open cancelled the folder read of the dialog"
        assert page.evaluate(STATE_OF, [r"/api/v1/datasets/folder", "pending"]) >= 1
        folder.release()
        wait_fetches(page, r"/api/v1/datasets/folder", "done")
        assert page.locator("#dsb-refresh-note").is_hidden() and page.locator(ROW).count() > 0
    finally:
        s.close()


def test_the_dialog_lists_a_folder_while_a_dataset_is_still_opening(server):
    base, data = server
    s = Session(base)
    page = s.page
    try:
        record(page)
        open_dataset(page, f"{data}/other_small.zarr")
        # a panel is open: the dialog used to read the structure of the dataset being opened to say which keys it uses
        page.evaluate("() => window.PanelManager.createPanelInLayout('cell-table', {})")
        page.wait_for_function("() => window.PanelManager.getActivePanels().length > 0", timeout=30_000)
        structure = hold(page, "**/api/v1/data/dataset_structure*short.zarr*")
        start_open_dataset(page, f"{data}/short.zarr")
        wait_fetches(page, r"/data/dataset_structure\?.*short\.zarr", "pending")
        page.click(BUTTON)
        wait_shown(page)
        page.click("[data-place='root']")
        browser_row(page, "short.zarr").first.wait_for(timeout=30_000)          # listed while the open is still held
        assert page.evaluate(STATE_OF, [r"/data/dataset_structure\?.*short\.zarr", "pending"]) >= 1
        structure.release()
        wait_for_open(page, f"{data}/short.zarr")
    finally:
        s.close()


# ---- the click -----------------------------------------------------------------------------------------------------

#: Click the name of the row and say, in the same task, what the page shows.
CLICK_ROW = """(suffix) => {
    const tr = [...document.querySelectorAll('#dsb-table tbody tr.dsb-row')].find(r => r.dataset.path.endsWith(suffix));
    tr.querySelector('.dsb-name').click();
    return { busy: tr.getAttribute('aria-busy'), busyClass: tr.classList.contains('dsb-row-busy'),
             status: document.getElementById('dsb-status').textContent, lookups: window.__fetches.filter(f => /datasets\\/lookup/.test(f.url)).length };
}"""


def kept_listing_shown(page, data):
    """Open a dataset and the browser, keep the data directory's listing, and show it again with its fresh read held and every lookup held."""
    open_dataset(page, f"{data}/other_small.zarr")
    open_browser(page)
    page.click("[data-place='root']")
    browser_row(page, "short.zarr").first.wait_for(timeout=30_000)
    close_browser(page)
    hold(page, "**/api/v1/datasets/folder*")
    hold(page, "**/api/v1/datasets/lookup")
    page.click(BUTTON)
    wait_shown(page)
    page.click("[data-place='root']")
    browser_row(page, "short.zarr").first.wait_for(timeout=30_000)            # the kept rows: nothing has confirmed them yet


def test_a_click_on_a_row_the_server_has_not_confirmed_shows_busy_in_the_same_task(server):
    base, data = server
    s = Session(base)
    page = s.page
    try:
        record(page)
        kept_listing_shown(page, data)
        first = page.evaluate(CLICK_ROW, "short.zarr")
        assert first["busy"] == "true" and first["busyClass"], "the row is busy in the task of the click"
        assert first["status"].startswith("Checking ") and "short" in first["status"]
        again = [page.evaluate(CLICK_ROW, "short.zarr") for _ in range(3)]
        assert [a["lookups"] for a in again] == [first["lookups"]] * 3, "clicks on a row being checked send no further lookup"
    finally:
        s.close()


def test_a_check_that_never_answers_gives_up_after_two_seconds_and_opens_the_dataset(server):
    base, data = server
    s = Session(base)
    page = s.page
    try:
        record(page)
        kept_listing_shown(page, data)
        started = time.monotonic()
        page.evaluate(CLICK_ROW, "short.zarr")
        wait_for_open(page, f"{data}/short.zarr")
        waited = time.monotonic() - started
        assert waited >= 1.9, f"opened after {waited:.1f} s: the check was not waited for"
        assert waited < 15, f"opened after {waited:.1f} s"
        page.locator(BROWSER).wait_for(state="hidden", timeout=10_000)
    finally:
        s.close()


def test_a_row_the_server_listed_opens_without_any_lookup(server):
    base, data = server
    s = Session(base)
    page = s.page
    try:
        record(page)
        open_dataset(page, f"{data}/other_small.zarr")
        open_browser(page)
        page.click("[data-place='root']")
        browser_row(page, "short.zarr").first.wait_for(timeout=30_000)
        wait_fetches(page, r"/api/v1/datasets/folder", "done", 2)      # the fresh listing confirmed its rows
        before = page.evaluate("() => window.__fetches.filter(f => /datasets\\/lookup/.test(f.url)).length")
        result = page.evaluate(CLICK_ROW, "short.zarr")
        assert result["busy"] is None and result["lookups"] == before, "a confirmed row is not checked"
        wait_for_open(page, f"{data}/short.zarr")
    finally:
        s.close()


# ---- the open --------------------------------------------------------------------------------------------------------

PROGRESS = "#load-progress"


def progress_text(page):
    return page.inner_text(PROGRESS) if page.is_visible(PROGRESS) else ""


def test_the_open_says_it_started_before_the_server_has_answered_anything(server):
    base, data = server
    s = Session(base)
    page = s.page
    try:
        record(page)
        held = hold(page, "**/api/v1/dataset/panel-sets*")           # the default panel set is looked for first, on the welcome screen
        start_open_dataset(page, f"{data}/short.zarr")
        page.wait_for_function("() => /Opening short\\.zarr/.test(document.getElementById('load-progress').innerText)", timeout=10_000)
        wait_fetches(page, r"/api/v1/dataset/panel-sets", "pending")
        held.release()
        wait_for_open(page, f"{data}/short.zarr")
        page.wait_for_function("() => document.getElementById('load-progress').hidden", timeout=10_000)
    finally:
        s.close()


def test_repeated_opens_of_one_dataset_send_one_request_each(server):
    base, data = server
    s = Session(base)
    page = s.page
    try:
        record(page)
        structure = hold(page, "**/api/v1/data/dataset_structure*short.zarr*")
        for _ in range(3):
            start_open_dataset(page, f"{data}/short.zarr")
        wait_fetches(page, r"/data/dataset_structure\?.*short\.zarr", "pending")
        structure.release()
        wait_for_open(page, f"{data}/short.zarr")
        assert page.evaluate(STATE_OF, [r"/data/dataset_structure\?.*short\.zarr", "done"]) == 1
        assert page.evaluate("() => window.__fetches.filter(f => /dataset\\/panel-sets\\?/.test(f.url)).length") == 1
    finally:
        s.close()


def test_when_the_network_stalls_the_click_the_opening_and_the_cancel_are_all_shown(server):
    """Every API request is held and never answered (the browser's queue is full, or the server is stuck)."""
    base, data = server
    s = Session(base)
    page = s.page
    try:
        record(page)
        open_dataset(page, f"{data}/short.zarr")
        open_dataset(page, f"{data}/other_small.zarr")                 # both are recents; short.zarr is not the open one
        hold(page, "**/api/**")
        page.click(BUTTON)
        wait_shown(page)
        row = browser_row(page, "short.zarr")
        row.first.wait_for(timeout=30_000)                             # Recent, named by its stored label: no answer is needed
        clicked = page.evaluate(CLICK_ROW, "short.zarr")
        assert clicked["busy"] == "true" and clicked["busyClass"] and clicked["status"].startswith("Checking "), "the click is shown in its own task"
        # nothing answers: after the check's cap the dataset is opened anyway, and the dataset bar says so
        page.wait_for_function("() => /Opening short\\.zarr/.test(document.getElementById('load-progress').innerText)", timeout=30_000)
        page.wait_for_function("() => /Still waiting for the server/.test(document.getElementById('load-progress').innerText)", timeout=30_000)
        page.locator("#load-progress .load-progress-cancel").click()
        page.wait_for_function("() => document.getElementById('load-progress').hidden", timeout=10_000)
        page.locator(BROWSER).wait_for(state="visible", timeout=10_000)         # back where the user chose
        assert dataset_state(page)["path"].endswith("other_small.zarr") and dataset_state(page)["status"] == "open"
    finally:
        s.close()

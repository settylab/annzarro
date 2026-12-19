"""The desktop app's "Clear stale flag…" (design 2.7): an .h5ad file a killed program left marked "open for writing".

The page is made to look like the desktop app's (<html data-desktop>) and the server is its own (ANNZARRO_ELECTRON_MODE=1). A file really
flagged by a killed writer will not open; the notice says what the mark is and offers the action, which asks once (Cancel has the focus),
clears 5 bytes, opens the dataset and keeps an Undo. A file a live program holds, and the browser's page, get no button.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import os
import signal
import urllib.parse

import pytest

from annzarro.core import h5ad_write_flag as wf
from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.core.panel_sets_store import make_store
from annzarro.tests.core.test_h5ad_write_flag import make_file, writer
from annzarro.tests.ui_helpers import wait_for_open

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

pytestmark = pytest.mark.skipif(os.name == "nt", reason="needs flock and signals")
# runs before the page's own scripts, as the desktop app's preload does
DESKTOP = """(() => {
  const set = () => document.documentElement.setAttribute('data-desktop', '');
  if (document.documentElement) set();
  else new MutationObserver((_, o) => { if (document.documentElement) { o.disconnect(); set(); } }).observe(document, {childList: true});
})()"""


def _flag(path):
    proc = writer(path)
    proc.send_signal(signal.SIGKILL)
    proc.wait()


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    old = os.environ.get("ANNZARRO_ELECTRON_MODE")
    os.environ["ANNZARRO_ELECTRON_MODE"] = "1"
    try:
        root, proc, data = start_server(tmp_path_factory, prepare=lambda d: make_store("h5ad", d, {}, name="clean"))
    finally:
        if old is None:
            os.environ.pop("ANNZARRO_ELECTRON_MODE", None)
        else:
            os.environ["ANNZARRO_ELECTRON_MODE"] = old
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _page(browser, desktop=True):
    ctx = browser.new_context(viewport={"width": 1400, "height": 1000})
    if desktop:
        ctx.add_init_script(DESKTOP)
    page = ctx.new_page()
    page.ctx = ctx
    return page


def _open(page, root, path):
    """The desktop app hands the page a path to open (window.annzarro.openDataset); not awaited: it settles when the open ends."""
    page.goto(root + "/")
    page.wait_for_function("() => window.annzarro && window.annzarro.getDataset")
    page.evaluate("p => { window.annzarro.openDataset(p); }", str(path))


def _notice(page, text):
    note = page.locator(".notification", has_text=text)
    note.first.wait_for(timeout=30000)
    return note.first


def test_the_notice_of_a_flagged_file_offers_to_clear_it_and_undo_puts_it_back(server, browser):
    root, data = server
    path = make_file(data / "flagged.h5ad")
    _flag(path)
    before = open(path, "rb").read()
    page = _page(browser)
    try:
        _open(page, root, path)
        note = _notice(page, "marked as open for writing")
        text = note.inner_text()
        assert "If that program crashed, the mark is stale." in text and "annzarro store repair" not in text
        button = note.locator("button", has_text="Clear stale flag")
        button.click()
        modal = page.locator("#write-flag-modal.show")
        modal.wait_for()
        assert modal.locator(".modal-title").inner_text() == 'Clear the "open for writing" mark?'
        assert "flagged.h5ad is marked as open for writing." in modal.inner_text()
        assert "changes 5 bytes in the file's header and keeps the old ones" in modal.inner_text()
        page.wait_for_function("() => document.activeElement && document.activeElement.classList.contains('wf-no')")
        modal.locator(".wf-no").click()
        page.locator("#write-flag-modal").wait_for(state="detached")
        assert open(path, "rb").read() == before
        # Cancel keeps the way back: the notice is shown again, with its button
        assert "marked as open for writing" in _notice(page, "marked as open for writing").inner_text()
        _notice(page, "marked as open for writing").locator("button", has_text="Clear stale flag").click()
        page.locator("#write-flag-modal.show .wf-yes").click()
        cleared = _notice(page, "The mark was cleared and flagged.h5ad opens again.")
        assert cleared.locator("button", has_text="Undo").count() == 1
        assert not wf.write_flag_set(path)
        wait_for_open(page, "flagged.h5ad")
        cleared.locator("button", has_text="Undo").click()
        _notice(page, "flagged.h5ad is marked as open for writing again.")
        assert wf.write_flag_set(path) and open(path, "rb").read() == before
        _notice(page, "marked as open for writing")             # the open that follows fails again, with the action
    finally:
        page.ctx.close()


#: Give both answers while the dialog fades (in: before it is shown, out: after the first answer), then note that it is gone.
BOTH = """([fade, first, second]) => {
    const slow = document.createElement('style');
    slow.textContent = '.modal.fade .modal-dialog { transition-duration: 1s !important; }';
    document.head.appendChild(slow);
    window.__both = { shown: false };
    const el = () => document.getElementById('write-flag-modal');
    const press = (how) => {
        if (how === 'Escape') el().dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        else el().querySelector(how).click();
    };
    const both = () => {
        window.__both.before = !window.__both.shown;
        press(first);
        press(second);
    };
    document.addEventListener('shown.bs.modal', () => { window.__both.shown = true; if (fade === 'out') both(); }, { once: true });
    if (fade === 'in') document.addEventListener('show.bs.modal', () => {
        const wait = () => (el().classList.contains('show') ? both() : requestAnimationFrame(wait));
        requestAnimationFrame(wait);
    }, { once: true });
    document.addEventListener('hidden.bs.modal', () => { window.__both.gone = true; }, { once: true });
}"""


@pytest.mark.parametrize("fade", ["in", "out"])
@pytest.mark.parametrize("first, second, clears", [
    (".wf-no", ".wf-yes", False), (".btn-close", ".wf-yes", False), ("Escape", ".wf-yes", False), (".wf-yes", ".wf-no", True),
], ids=["Cancel", "the cross", "Escape", "Clear the mark"])
def test_the_first_answer_wins_while_the_dialog_fades(server, browser, fade, first, second, clears):
    root, data = server
    path = make_file(data / f"fade-{fade}-{first.strip('.')}.h5ad")
    _flag(path)
    page = _page(browser)
    sent = []
    page.on("request", lambda r: sent.append(r.url) if "write-flag/clear" in r.url else None)
    try:
        _open(page, root, path)
        button = _notice(page, "marked as open for writing").locator("button", has_text="Clear stale flag")
        button.wait_for()
        page.evaluate(BOTH, [fade, first, second])
        button.click()
        page.wait_for_function("() => window.__both.gone", timeout=20000)
        assert page.evaluate("() => window.__both.before") is (fade == "in")
        if clears:
            _notice(page, "The mark was cleared and")
        else:                                                   # what follows a Cancel: the notice again, and nothing was sent
            _notice(page, "marked as open for writing").locator("button", has_text="Clear stale flag").wait_for()
        assert bool(sent) is clears and wf.write_flag_set(path) is not clears
    finally:
        page.ctx.close()


def test_a_file_a_live_program_holds_gets_no_button(server, browser):
    root, data = server
    path = make_file(data / "live.h5ad")
    proc = writer(path)
    try:
        page = _page(browser)
        try:
            _open(page, root, path)
            note = _notice(page, "marked as open for writing")
            note.wait_for()
            page.wait_for_function("() => /A program has this file open/.test(document.querySelector('.notification').innerText)", timeout=30000)
            assert note.locator("button", has_text="Clear stale flag").count() == 0
        finally:
            page.ctx.close()
    finally:
        proc.kill()
        proc.wait()


def test_the_browser_page_has_no_such_action(server, browser):
    root, data = server
    path = make_file(data / "flagged2.h5ad")
    _flag(path)
    page = _page(browser, desktop=False)
    try:
        _open(page, root, path)
        note = _notice(page, "marked as open for writing")
        assert "annzarro store repair --clear-write-flag" in note.inner_text()
        assert note.locator("button", has_text="Clear stale flag").count() == 0
    finally:
        page.ctx.close()


def test_the_save_dialogs_lock_line_offers_the_action_only_to_the_desktop_app_and_only_when_free(server, browser):
    """The Save dialog of a dataset whose file turned out to be marked (the server's answer is staged: a file cannot be open
    here and marked at once): free => "Clear stale flag…" beside "Check again", which opens the confirmation; a program has it => none."""
    root, data = server
    make_file(data / "marked.h5ad")
    stage = {"lock": "free"}

    def answer(route):
        if "write-check" not in route.request.url:
            return route.continue_()
        body = {"can_write": False, "lock": stage["lock"], "stale_write_flag": True, "holders": None,
                "refusal": {"reason": "stale_write_flag", "message": "This file is marked as open for writing."}}
        route.fulfill(status=200, content_type="application/json", body=__import__("json").dumps(body))

    for desktop, lock, want in ((True, "free", 1), (True, "in_use", 0), (False, "free", 0)):
        stage["lock"] = lock
        page = _page(browser, desktop=desktop)
        try:
            page.route("**/api/v1/dataset/panel-sets/write-check*", answer)
            _open(page, root, data / "marked.h5ad")
            wait_for_open(page)
            page.wait_for_selector(".panel-type-option[data-type='cell-plot']", timeout=30000)
            page.locator(".tile-selector .panel-type-option[data-type='cell-plot']").first.click()      # a view with a panel: a style alone cannot go in a dataset
            page.wait_for_selector(".tile-container .js-plotly-plot", timeout=30000)
            page.click("#btn-save-session")
            # the lock is asked, and its line shown, when "In this dataset" is chosen under Save to (design-091-panel-set-places.md section 4)
            page.wait_for_function("() => { const r = document.getElementById('save-dest-dataset'); return !!r && !r.closest('.save-dest').hidden && !r.disabled; }", timeout=30000)
            assert page.locator("#session-lock-line").is_hidden()
            page.check("#save-dest-dataset")
            page.wait_for_function("() => !document.getElementById('session-lock-line').hidden", timeout=30000)
            buttons = page.locator("#session-lock-line .dataset-clear-flag")
            assert buttons.count() == want, (desktop, lock)
            if want:
                assert buttons.first.inner_text() == "Clear stale flag…"
                buttons.first.click()
                page.locator("#write-flag-modal.show").wait_for()
                page.wait_for_function("() => document.activeElement && document.activeElement.classList.contains('wf-no')")
        finally:
            page.ctx.close()


def test_a_view_link_of_a_flagged_file_gets_the_same_notice_and_action(server, browser):
    """The link flow probes the store (fingerprint route) before it opens anything: the answer carries the reason too."""
    root, data = server
    path = make_file(data / "flagged3.h5ad")
    _flag(path)
    page = _page(browser)
    try:
        page.goto(f"{root}/?dataset_path={urllib.parse.quote(str(path), safe='/')}")
        note = _notice(page, "marked as open for writing")
        assert "annzarro store repair" not in note.inner_text()
        assert note.locator("button", has_text="Clear stale flag").count() == 1
    finally:
        page.ctx.close()

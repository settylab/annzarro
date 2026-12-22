"""A dialog closed while it is still fading in closes (utils/dialog-close.js): Bootstrap alone ignores the click and leaves it open.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser.subset_menu_helpers import make_stores, open_view
from annzarro.tests.e2e.dsb_servers import Session, start


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("early_close")
    data = tmp / "data"
    data.mkdir()
    make_stores(data)
    base, proc = start(tmp, data)
    yield base, str(data / "a.zarr")
    proc.terminate()
    proc.wait(20)


@pytest.fixture
def page(server):
    s = Session(server[0], width=1400, height=900)
    try:
        open_view(s.page, server[0], server[1], "600")
        s.page.wait_for_function("() => !document.querySelector('.modal.show, .modal-backdrop')")
        yield s.page
        wait_for_late_errors(s.page)
        assert not s.errors, s.errors
    finally:
        s.close()


#: Press `how` while the dialog fades in, as soon as its button takes a click (Apply waits for the count of cells), and note whether that was
#: before it was shown. The fade is made long, so that the answer of the server always arrives within it.
EARLY = """(how) => {
    const slow = document.createElement('style');
    slow.textContent = '.modal.fade .modal-dialog { transition-duration: 3s !important; }';
    document.head.appendChild(slow);
    window.__early = null;
    let shown = false;
    document.addEventListener('shown.bs.modal', () => { shown = true; }, { once: true, capture: true });
    document.addEventListener('show.bs.modal', (e) => {
        const press = () => {
            const button = how === 'Escape' ? null : e.target.querySelector(how);
            if (!e.target.classList.contains('show') || (button && button.disabled)) { requestAnimationFrame(press); return; }
            window.__early = { before: !shown, id: e.target.id };
            if (button) button.click();
            else e.target.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        };
        requestAnimationFrame(press);
    }, { once: true });
}"""
GONE = "() => window.__early && !document.querySelector('.modal.show, .modal-backdrop')"


@pytest.mark.parametrize("opener, dialog, how", [
    ("#subset-button", "subset-modal", "#subset-apply"),
    ("#subset-button", "subset-modal", ".btn-close"),
    ("#subset-button", "subset-modal", "Escape"),
    (None, "open-link-modal", "#open-link-cancel"),
    ("#dataset-button", "dataset-browser", ".btn-close"),
], ids=["subset, Apply", "subset, the cross", "subset, Escape", "open link, Cancel", "dataset browser, the cross"])
def test_a_close_during_the_fade_is_kept(page, opener, dialog, how):
    page.evaluate(EARLY, how)
    if opener:
        page.click(opener)
    else:
        page.evaluate("() => { window.annzarro.openLink(); }")
    page.wait_for_function(GONE, timeout=20_000)
    assert page.evaluate("() => window.__early") == {"before": True, "id": dialog}

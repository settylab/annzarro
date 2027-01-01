"""Cancel in the admin pages' password dialog closes it while it is still fading in, and it opens again afterwards; what is typed by then is kept.

The admin pages do not load main.js, so the dialog brings utils/dialog-close.js itself (admin/reauth-modal.js).
Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
from annzarro.tests.browser.test_outbound_policy import Session, browser, server  # noqa: F401  (fixtures)

#: Ask for the password, press Cancel as soon as the dialog starts to show, and say how the request ended. The fade is made long.
ASK_AND_CANCEL = """async () => {
    const { createReauthModal } = await import('/static/js/admin/reauth-modal.js');
    window.__dialog = window.__dialog || createReauthModal({ api: { reauth: async () => {} }, parent: document.body });
    const element = window.__dialog.element;
    element.querySelector('.modal-dialog').style.transitionDuration = '1s';
    let shown = false;
    element.addEventListener('shown.bs.modal', () => { shown = true; }, { once: true });
    const ended = window.__dialog.request().then(() => 'confirmed', () => 'cancelled');
    while (!element.classList.contains('show')) await new Promise(requestAnimationFrame);
    const early = !shown;
    [...element.querySelectorAll('button')].find((b) => b.textContent === 'Cancel').click();
    return { early, ended: await ended };
}"""
GONE = "() => !window.__dialog.element.classList.contains('show') && !document.querySelector('.modal-backdrop')"


def test_cancel_during_the_fade_closes_the_password_dialog_every_time(browser, server):  # noqa: F811
    s = Session(browser, server, "root")
    try:
        s.page.goto(server + "/admin")
        s.page.wait_for_selector("#admin-nav .nav-link", timeout=30000)
        for _ in range(2):
            assert s.page.evaluate(ASK_AND_CANCEL) == {"early": True, "ended": "cancelled"}
            s.page.wait_for_function(GONE, timeout=20000)
    finally:
        s.context.close()


#: Ask for the password with a long fade; the page notes when the dialog stands.
ASK = """async () => {
    const { createReauthModal } = await import('/static/js/admin/reauth-modal.js');
    window.__dialog = createReauthModal({ api: { reauth: async () => {} }, parent: document.body });
    const element = window.__dialog.element;
    element.querySelector('.modal-dialog').style.transitionDuration = '1.5s';
    window.__shown = false;
    element.addEventListener('shown.bs.modal', () => { window.__shown = true; }, { once: true });
    window.__dialog.request().catch(() => {});
}"""


def test_a_password_begun_during_the_fade_is_whole(browser, server):  # noqa: F811
    s = Session(browser, server, "root")
    try:
        s.page.goto(server + "/admin")
        s.page.wait_for_selector("#admin-nav .nav-link", timeout=30000)
        s.page.evaluate(ASK)
        field = s.page.locator("#admin-reauth.show #reauth-password")      # the page has a dialog of its own, which is not asked here
        field.wait_for(state="visible")
        box = field.bounding_box()
        s.page.mouse.click(box["x"] + 12, box["y"] + box["height"] / 2)      # page.click() waits until the dialog moves no more
        for key in "made":
            s.page.keyboard.press(key)
        assert s.page.evaluate("window.__shown") is False, "the case: these keys come while the dialog opens"
        s.page.wait_for_function("() => window.__shown", timeout=20000)
        for key in "up":
            s.page.keyboard.press(key)
        assert field.input_value() == "madeup", "AT THE QUESTION: the field holds what was typed"
        s.page.click("#admin-reauth.show button.btn-outline-secondary")
        s.page.wait_for_function(GONE, timeout=20000)
    finally:
        s.context.close()

"""The desktop app's frameless window: room for the window controls, and the drag region.

On macOS and Windows the Electron app has no native title bar; its preload marks
``<html data-desktop-frame="mac|win">`` (and ``data-desktop-fullscreen`` in full screen) and
static/css/desktop-frame.css does the rest. This test sets the same attributes in a headless
Chromium (the page cannot tell the difference) and measures the header on the page:

- both: the header is exactly as tall as in the browser at the same width (no extra strip);
- mac: nothing in the header reaches into the area at the top left that the traffic lights
  float over, at window widths from the 800 px minimum to 1920; only the title drops (into the
  space the signed-in line has in the browser), at the same x; in full screen it is back where it was;
- win: nothing in the header reaches under the window controls at the top right (also with the
  dataset box on a row of its own), and the panel set buttons sit below them; the controls
  get the header's colours, light and dark;
- all: the panel set buttons line up with the dataset and focus boxes, not with the middle
  of their labelled columns (on a row of their own when the window is too narrow);
- both: the header is the drag region, everything you can use in it (and the popups over it)
  is not; with no flag (browser, Linux) nothing changes.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import _serve  # noqa: E402
from annzarro.tests.ui_helpers import expect_late_errors, wait_for_late_errors, wait_header_still  # noqa: E402

WIDTHS = [800, 900, 1000, 1100, 1280, 1500, 1920]
MAC_LIGHTS = (0, 0, 80, 24)          # x0, y0, x1, y1: the traffic lights (14..~66 px, 8..24 px)
OVERLAY_W, OVERLAY_H = 140, 32       # the window controls, at the top right

# What you use in the header: visible boxes of these must stay out of the controls' way.
USABLE = "#app-header :is(a, button, input, select, textarea, label, h1, .auth-indicator)"

BOXES = """(sel) => [...document.querySelectorAll(sel)].map(e => {
    const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
    return {id: e.id || e.className || e.tagName, x0: r.left, y0: r.top, x1: r.right, y1: r.bottom,
            shown: r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && !e.closest('[hidden]')};
}).filter(b => b.shown)"""

# Runs before the page's own scripts, as the preload does.
FLAG = """(() => {
  const set = () => { const r = document.documentElement; r.setAttribute('data-desktop', '');
    r.setAttribute('data-desktop-platform', %(platform)r); r.setAttribute('data-desktop-frame', %(frame)r); };
  if (document.documentElement) set();
  else new MutationObserver((_, o) => { if (document.documentElement) { o.disconnect(); set(); } })
    .observe(document, {childList: true});
  window.__overlay = [];
  window.api = {setTitleBarOverlay: (c) => { window.__overlay.push(c); return Promise.resolve(true); }};
})()"""


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc = _serve(tmp_path_factory)
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def open_page(browser, server):
    contexts = []

    def make(frame=None, width=1280, height=800, scheme="light"):
        ctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme)
        contexts.append(ctx)
        if frame:
            ctx.add_init_script(FLAG % {"platform": {"mac": "darwin", "win": "win32"}[frame], "frame": frame})
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(server + "/")
        page.wait_for_selector("#app-header .app-title")
        page.wait_for_function("() => document.getElementById('theme-toggle').children.length > 0")
        page.wait_for_function("() => !!(window.annzarro && window.annzarro.ready)")
        page.evaluate("() => window.annzarro.ready")       # the page has finished starting
        wait_header_still(page)                            # and the header's fitting (header-fit.js) with it
        expect_late_errors(page, 0.4)
        page.errors = errors
        return page
    yield make
    late = []
    for c in contexts:
        for page in c.pages:
            wait_for_late_errors(page)
            late += getattr(page, "errors", [])
        c.close()
    assert not late, late


def _hits(box, rect):
    x0, y0, x1, y1 = rect
    return box["x0"] < x1 and box["x1"] > x0 and box["y0"] < y1 and box["y1"] > y0


def _title_top(page):
    return page.evaluate("document.querySelector('#app-header .app-title').getBoundingClientRect().top")


def test_browser_and_linux_are_unchanged(open_page):
    page = open_page(None)
    assert page.evaluate("document.documentElement.hasAttribute('data-desktop-frame')") is False
    assert _title_top(page) < MAC_LIGHTS[3]
    for sel in ("#app-header", "#app-header button", "#dataset-stats"):
        assert page.evaluate("(s) => getComputedStyle(document.querySelector(s)).webkitAppRegion || 'none'", sel) == "none", sel
    assert not page.errors


@pytest.mark.parametrize("width", WIDTHS)
def test_mac_keeps_the_header_out_of_the_traffic_lights(open_page, width):
    plain = open_page(None, width)
    base_top, base_h = _title_top(plain), plain.evaluate("document.getElementById('app-header').offsetHeight")
    page = open_page("mac", width)
    boxes = page.evaluate(BOXES, USABLE)
    assert boxes, "nothing measured"
    under = [b["id"] for b in boxes if _hits(b, MAC_LIGHTS)]
    assert not under, f"under the traffic lights at {width}px: {under}"
    # the header keeps its height; only the title drops, below the lights, and does not move right
    assert page.evaluate("document.getElementById('app-header').offsetHeight") == base_h
    assert _title_top(page) >= MAC_LIGHTS[3]
    assert _title_top(page) > base_top  # it did move down (by the height of the line)
    left = "document.querySelector('#app-header .app-title').getBoundingClientRect().left"
    assert page.evaluate(left) == plain.evaluate(left)
    # nothing else in the header moved
    others = "[...document.querySelectorAll('#app-header :is(input, select, .btn)')].map(e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })"
    assert page.evaluate(others) == plain.evaluate(others)
    # full screen: no traffic lights, the title is back where it was
    page.evaluate("document.documentElement.setAttribute('data-desktop-fullscreen', '')")
    assert abs(_title_top(page) - base_top) < 1
    page.evaluate("document.documentElement.removeAttribute('data-desktop-fullscreen')")
    assert _title_top(page) >= MAC_LIGHTS[3]
    assert not page.errors


@pytest.mark.parametrize("frame", [None, "mac", "win"])
@pytest.mark.parametrize("width", WIDTHS)
def test_panel_set_buttons_sit_on_the_row_of_the_input_boxes(open_page, width, frame):
    page = open_page(frame, width)
    plain = open_page(None, width)
    height = "document.getElementById('app-header').offsetHeight"
    assert page.evaluate(height) == plain.evaluate(height)
    box = "(s) => { const r = document.querySelector(s).getBoundingClientRect(); return [r.top, r.bottom]; }"
    (b_top, b_bottom), (g_top, g_bottom), (c_top, _) = (
        page.evaluate(box, s) for s in ("#btn-save-session", "#focused-gene", "#focused-cell"))
    assert abs(g_top - c_top) < 1
    if b_top < g_bottom:  # on the row of the focus boxes: the same top and bottom as the boxes
        assert abs(b_top - g_top) < 1 and abs(b_bottom - g_bottom) < 1, \
            f"buttons at {b_top}, input boxes at {g_top} ({width}px, {frame})"
    else:  # narrow: a row of their own below the boxes
        assert width < 900, f"buttons on a row of their own at {width}px"
    assert not page.errors


@pytest.mark.parametrize("stacked", [False, True])
@pytest.mark.parametrize("width", WIDTHS)
def test_windows_keeps_the_header_out_of_the_window_controls(open_page, width, stacked):
    page = open_page("win", width)
    if stacked:  # the buttons on a row of their own (header-fit.js does this when the row is short)
        page.evaluate("document.getElementById('app-header').classList.add('header-wrapped')")
    rect = (width - OVERLAY_W, 0, width, OVERLAY_H)
    if not stacked:  # the header keeps the browser's height
        plain = open_page(None, width)
        assert page.evaluate("document.getElementById('app-header').offsetHeight") == \
            plain.evaluate("document.getElementById('app-header').offsetHeight")
    boxes = page.evaluate(BOXES, USABLE)
    assert boxes, "nothing measured"
    under = [b["id"] for b in boxes if _hits(b, rect)]
    assert not under, f"under the window controls at {width}px (stacked={stacked}): {under}"
    actions = page.evaluate(BOXES, "#app-header .header-actions .btn")
    assert actions and all(b["y0"] >= OVERLAY_H or b["x1"] <= width - OVERLAY_W for b in actions)
    # the panel set buttons are at the right edge, moved down rather than left
    assert max(b["x1"] for b in actions) > width - 24
    # full screen has no window controls: the header is the browser's again
    page.evaluate("document.documentElement.setAttribute('data-desktop-fullscreen', '')")
    if not stacked:
        plain = open_page(None, width)
        assert page.evaluate("document.getElementById('app-header').offsetHeight") == \
            plain.evaluate("document.getElementById('app-header').offsetHeight")
    assert not page.errors


def test_windows_controls_follow_the_header_colours_through_theme_changes(open_page):
    page = open_page("win", scheme="light")
    header_hex = """() => { const c = getComputedStyle(document.getElementById('app-header')); 
        const h = (s) => '#' + s.match(/\\d+/g).slice(0, 3).map(n => (+n).toString(16).padStart(2, '0')).join('');
        return {color: h(c.backgroundColor), symbolColor: h(c.color)}; }"""
    first = page.evaluate("window.__overlay.at(-1)")
    assert first == page.evaluate(header_hex)
    page.click("#theme-toggle button[title*='dark']")
    page.wait_for_function("() => document.documentElement.getAttribute('data-theme') === 'dark'")
    page.wait_for_function("(c) => window.__overlay.at(-1).color !== c", arg=first["color"])
    dark = page.evaluate("window.__overlay.at(-1)")
    assert dark == page.evaluate(header_hex) and dark != first
    page.click("#theme-toggle button[title*='light']")
    page.wait_for_function("(c) => window.__overlay.at(-1).color === c", arg=first["color"])
    assert not page.errors


TOAST = """(kind) => document.dispatchEvent(new CustomEvent('annzarro:notify', {detail: {
    title: 'Default panel set opened', message: 'Back returns to the view you had.', type: kind, duration: 0}}))"""


@pytest.mark.parametrize("width", [800, 1280, 1920])
@pytest.mark.parametrize("kind", ["info", "error"])
def test_windows_toasts_stay_out_of_the_window_controls(open_page, width, kind):
    page = open_page("win", width)
    page.evaluate(TOAST, kind)
    page.wait_for_selector("#notification-container .notification")
    page.wait_for_function("() => getComputedStyle(document.querySelector('#notification-container .notification')).opacity === '1'")
    rect = (width - OVERLAY_W, 0, width, OVERLAY_H)
    boxes = page.evaluate(BOXES, "#notification-container .notification, #notification-container .notification *")
    assert boxes and any(b["id"] == "notification-close" or "close" in str(b["id"]) for b in boxes), boxes
    assert [b["id"] for b in boxes if _hits(b, rect)] == []
    # full screen has no controls: the toast is where the browser puts it
    page.evaluate("document.documentElement.setAttribute('data-desktop-fullscreen', '')")
    assert page.evaluate("document.getElementById('notification-container').getBoundingClientRect().top") == 10
    assert not page.errors


@pytest.mark.parametrize("frame", [None, "mac"])
def test_toasts_are_unchanged_without_window_controls_at_the_right(open_page, frame):
    page = open_page(frame)
    page.evaluate(TOAST, "info")
    page.wait_for_selector("#notification-container .notification")
    assert page.evaluate("document.getElementById('notification-container').getBoundingClientRect().top") == 10
    assert not page.errors


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_windows_controls_follow_a_modal_backdrop_and_its_going(open_page, scheme):
    page = open_page("win", scheme=scheme)
    # the theme the page starts in decides the header colour; the controls have it
    page.wait_for_function("() => window.__overlay.length > 0")
    plain = page.evaluate("window.__overlay.at(-1)")
    count = page.evaluate("window.__overlay.length")
    page.evaluate("document.addEventListener('shown.bs.modal', () => { window.__shown = true; })")
    page.click("#dataset-button")
    page.wait_for_function("() => window.__shown === true")  # Bootstrap is done with its transitions
    page.wait_for_selector(".modal-backdrop.show")
    # what the page draws at the controls once the backdrop has faded in: the overlay says the same
    page.evaluate("""() => { window.__drawn = () => {
        const op = parseFloat(getComputedStyle(document.querySelector('.modal-backdrop')).opacity);
        const bd = getComputedStyle(document.querySelector('.modal-backdrop')).backgroundColor.match(/\\d+/g).map(Number);
        const hd = getComputedStyle(document.getElementById('app-header')).backgroundColor.match(/\\d+/g).map(Number);
        return '#' + hd.slice(0, 3).map((v, i) => Math.round(v * (1 - op) + bd[i] * op).toString(16).padStart(2, '0')).join('');
    }; }""")
    page.wait_for_function("() => parseFloat(getComputedStyle(document.querySelector('.modal-backdrop')).opacity) === 0.5"
                           " && getComputedStyle(document.getElementById('dataset-browser')).opacity === '1'"
                           " && window.__overlay.at(-1).color === window.__drawn()", timeout=5000)
    dimmed = page.evaluate("window.__overlay.at(-1)")
    drawn = page.evaluate("window.__drawn()")
    assert dimmed["color"] != plain["color"], (scheme, plain, dimmed)
    assert page.evaluate("window.__overlay.length") > count
    assert dimmed["color"] == drawn, (dimmed, drawn)
    page.keyboard.press("Escape")
    page.wait_for_selector("#dataset-browser.show", state="detached")
    page.wait_for_function("(c) => window.__overlay.at(-1).color === c", arg=plain["color"], timeout=5000)
    assert page.evaluate("window.__overlay.at(-1)") == plain
    assert not page.errors


@pytest.mark.parametrize("frame", ["mac", "win"])
def test_header_drags_the_window_and_what_you_use_does_not(open_page, frame):
    page = open_page(frame)
    region = "(s) => getComputedStyle(document.querySelector(s)).webkitAppRegion"
    assert page.evaluate(region, "#app-header") == "drag"
    assert page.evaluate(region, "#app-header .app-title") != "no-drag"
    usable = page.evaluate("""() => [...document.querySelectorAll(
        '#app-header :is(a, button, input, select, textarea, label, .name-picker)')]
        .filter(e => e.getBoundingClientRect().width > 0 && !e.matches('.focus-col > label'))
        .map(e => [e.id || e.className || e.tagName, getComputedStyle(e).webkitAppRegion])""")
    assert len(usable) > 8
    assert [u for u in usable if u[1] != "no-drag"] == []
    # the signed-in line is empty in the app: a box beside the traffic lights that must still drag
    # (it was a 96 x 24 px dead zone at 1100 px and wider); with links in it, they are clickable
    assert page.evaluate("document.getElementById('account-links').textContent") == ""
    assert page.evaluate(region, "#account-links") == "drag"
    page.evaluate("document.getElementById('account-links').innerHTML = '<a href=\"#\">Change password</a>'")
    assert page.evaluate(region, "#account-links") == "no-drag"
    assert page.evaluate(region, "#account-links a") == "no-drag"
    page.evaluate("document.getElementById('account-links').textContent = ''")
    # everything outside the header: the dataset bar (and its button), the panels, and dialogs that open over the header
    # the bar and the panel area have no region (not no-drag: a no-drag scroller cuts the header's drag region away once scrolled,
    # test_desktop_frame_scrolled.py); outside the header nothing drags, so their buttons take the click all the same
    assert page.evaluate(region, "#dataset-stats") == "none"
    assert page.evaluate(region, "#dataset-button") == "none"
    assert page.evaluate(region, "#tile-container") == "none"
    page.click("#dataset-button")
    page.wait_for_selector("#dataset-browser.show")
    assert page.evaluate("getComputedStyle(document.querySelector('#dataset-browser').closest('body > *')).webkitAppRegion") == "no-drag"
    assert not page.errors


INTERACTIVE = """() => [...document.querySelectorAll('#app-header *')]
    .filter(e => e.getBoundingClientRect().width > 0 && !e.closest('[hidden]')
        && (e.matches('a, button, input, select, textarea, summary, [role=button], [role=combobox], [tabindex]:not([tabindex="-1"])')
            || e.matches('.btn, .form-control, .form-select, .name-picker')))
    .map(e => [e.id || e.className || e.tagName, getComputedStyle(e).webkitAppRegion])"""


@pytest.mark.parametrize("frame", ["mac", "win"])
def test_the_focus_labels_drag_and_cannot_be_selected_and_every_control_in_the_header_does_not_drag(open_page, frame):
    page = open_page(frame)
    labels = page.evaluate("""() => [...document.querySelectorAll('#app-header .focus-col > label')]
        .map(e => [e.textContent.trim(), getComputedStyle(e).userSelect, getComputedStyle(e).webkitAppRegion])""")
    assert [l[0] for l in labels] == ["Focused gene:", "Focused cell:"], labels
    assert all(l[1] == "none" and l[2] == "drag" for l in labels), labels
    controls = page.evaluate(INTERACTIVE)
    names = [c[0] for c in controls]
    assert {"view-undo", "view-redo", "gene-history-back", "focused-gene", "focused-cell"} <= set(names), names
    assert [c for c in controls if c[1] != "no-drag"] == [], "a control in the header that would drag the window instead of taking the click"
    assert page.evaluate("getComputedStyle(document.querySelector('#app-header .global-controls')).webkitAppRegion") != "no-drag"
    assert not page.errors


def test_the_focus_labels_cannot_be_selected_in_the_browser_either(open_page):
    page = open_page(None)
    assert page.evaluate("getComputedStyle(document.querySelector('#app-header .focus-col > label')).userSelect") == "none"
    assert page.evaluate("getComputedStyle(document.querySelector('#app-header .focus-col > label')).webkitAppRegion") != "drag"


MODALS = [("#dataset-button", "#dataset-browser"), ("#about-modal", "#about-modal")]


def _open_modal(page, sel):
    """Open a modal by id the way Bootstrap does (the about and panel set dialogs have no stable button)."""
    page.evaluate("document.addEventListener('shown.bs.modal', () => { window.__shown = true; })")
    page.evaluate("window.__shown = false")
    if sel == "#dataset-browser":
        page.click("#dataset-button")
    else:
        page.evaluate("(s) => bootstrap.Modal.getOrCreateInstance(document.querySelector(s)).show()", sel)
    page.wait_for_function("() => window.__shown === true")
    # Bootstrap's shown comes on a timer of the fade's length; on a busy machine the slide in (translate -50px to 0)
    # can still be running then, and the box is read a pixel or two high
    page.wait_for_function("(s) => document.querySelector(s + ' .modal-dialog').getAnimations().length === 0", arg=sel)


def _dialog_box(page, sel):
    return page.evaluate("""(s) => { const r = document.querySelector(s + ' .modal-dialog').getBoundingClientRect();
        const c = document.querySelector(s + ' .modal-content').getBoundingClientRect();
        return {x0: r.left, y0: r.top, x1: r.right, y1: r.bottom, cy1: c.bottom, h: innerHeight}; }""", sel)


@pytest.mark.parametrize("size", [(800, 600), (1280, 800)])
@pytest.mark.parametrize("sel", ["#dataset-browser", "#about-modal", "#session-modal"])
def test_windows_dialogs_stay_below_the_window_controls(open_page, size, sel):
    width, height = size
    page = open_page("win", width, height)
    _open_modal(page, sel)
    box = _dialog_box(page, sel)
    controls = (width - OVERLAY_W, 0, width, OVERLAY_H)
    assert not _hits(box, controls), (sel, size, box)
    assert box["y0"] >= OVERLAY_H + 8 - 0.5, (sel, size, box)
    assert box["cy1"] <= height + 0.5, f"clipped at the bottom: {box}"
    # full screen has no controls: the dialog is where the browser puts it
    page.evaluate("document.documentElement.setAttribute('data-desktop-fullscreen', '')")
    assert _dialog_box(page, sel)["y0"] < OVERLAY_H + 8
    assert not page.errors


@pytest.mark.parametrize("frame", [None, "mac"])
@pytest.mark.parametrize("sel", ["#dataset-browser", "#about-modal", "#session-modal"])
def test_dialogs_are_unchanged_outside_the_windows_frame(open_page, frame, sel):
    page = open_page(frame, 800, 600)
    _open_modal(page, sel)
    # Bootstrap's own margin: 1.75rem from 576 px (the dataset browser is full screen below 992 px: 0)
    top = _dialog_box(page, sel)["y0"]
    assert top < OVERLAY_H + 8, (frame, sel, top)
    assert not page.errors


def test_windows_modal_screenshot(open_page, tmp_path):
    import os
    page = open_page("win", 800, 600)
    _open_modal(page, "#dataset-browser")
    out = os.environ.get("AZ_MODAL_PNG") or str(tmp_path / "win-modal.png")
    page.screenshot(path=out)

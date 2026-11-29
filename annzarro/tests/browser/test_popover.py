"""The pop-over primitive (static/js/ui/popover.js, static/css/popover.css).

Mounted on a minimal fixture page (pages/popover.html), no app server: a stdlib file server on the repository
root, started and stopped inside the fixture. Covers Escape from anywhere (and the focus return), a press outside,
a drag that starts inside, the one-open rule, Tab cycling, the panel box staying put, the menu variant, the
viewport clamp and both themes.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import functools
import http.server
import os
import threading

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
PAGE = "/annzarro/tests/browser/pages/popover.html"


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def root():
    handler = functools.partial(_Quiet, directory=REPO)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{srv.server_address[1]}"
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(5)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        try:
            yield b
        finally:
            b.close()


@pytest.fixture
def page(browser, root):
    ctx = browser.new_context(viewport={"width": 1000, "height": 700})
    pg = ctx.new_page()
    pg.goto(root + PAGE)
    pg.wait_for_function("() => window.ready === true", timeout=15000)
    yield pg
    ctx.close()


def surface(page, name):
    return page.locator(f"[data-popover={name}]")


def active_id(page):
    return page.evaluate("document.activeElement && document.activeElement.id")


def closes(page):
    return page.evaluate("window.closes")


def test_click_opens_a_dialog_and_sets_the_anchor_state(page):
    page.click("#a1")
    s = surface(page, "plot-options")
    assert s.count() == 1
    assert s.get_attribute("role") == "dialog"
    labelled = s.get_attribute("aria-labelledby")
    assert page.locator(f"#{labelled}").inner_text() == "Plot Options"
    assert page.get_attribute("#a1", "aria-expanded") == "true"
    assert page.get_attribute("#a1", "aria-haspopup") == "dialog"
    assert page.get_attribute("#a1", "aria-controls") == s.get_attribute("id")
    # Focus goes into it, to the first control.
    assert active_id(page) == "p-text"


def test_it_lives_in_the_body_layer_and_is_fixed(page):
    page.click("#a1")
    pos = page.evaluate("""() => { const s = document.querySelector('[data-popover=plot-options]');
        return [getComputedStyle(s).position, s.parentElement.id, s.closest('#tile') === null]; }""")
    assert pos == ["fixed", "az-popover-layer", True]


def test_escape_from_inside_closes_and_refocuses_the_anchor(page):
    page.click("#a1")
    page.keyboard.press("Escape")
    assert surface(page, "plot-options").count() == 0
    assert active_id(page) == "a1"
    assert page.get_attribute("#a1", "aria-expanded") == "false"
    assert closes(page) == [["a1", "escape"]]


def test_escape_from_anywhere_closes(page):
    page.click("#a1")
    page.focus("#far")                       # focus left the surface; the pop-over is still open
    assert surface(page, "plot-options").count() == 1
    page.keyboard.press("Escape")
    assert surface(page, "plot-options").count() == 0
    assert active_id(page) == "a1"


def test_a_panel_keydown_handler_cannot_eat_escape(page):
    page.evaluate("document.getElementById('tile').addEventListener('keydown', e => e.stopPropagation())")
    page.click("#a1")
    page.focus("#a2")
    page.keyboard.press("Escape")
    assert surface(page, "plot-options").count() == 0


def test_a_press_outside_closes_and_leaves_focus_where_the_click_put_it(page):
    page.click("#a1")
    page.click("#outside")
    assert surface(page, "plot-options").count() == 0
    assert active_id(page) == "outside"
    assert closes(page) == [["a1", "outside"]]


def test_a_press_inside_does_not_close(page):
    page.click("#a1")
    page.click("#p-b1")
    page.click(".az-popover-header")
    assert surface(page, "plot-options").count() == 1


def test_a_drag_that_starts_inside_and_ends_outside_does_not_close(page):
    page.click("#a1")
    box = page.locator("#p-range").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + 300, steps=5)
    page.mouse.move(850, 400, steps=5)
    page.mouse.up()
    assert surface(page, "plot-options").count() == 1
    # And a text selection dragged out of the box.
    t = page.locator("#p-text").bounding_box()
    page.mouse.move(t["x"] + 10, t["y"] + t["height"] / 2)
    page.mouse.down()
    page.mouse.move(900, 600, steps=5)
    page.mouse.up()
    assert surface(page, "plot-options").count() == 1


def test_the_anchor_again_closes_and_refocuses(page):
    page.click("#a1")
    page.click("#a1")
    assert surface(page, "plot-options").count() == 0
    assert closes(page) == [["a1", "anchor"]]
    assert active_id(page) == "a1"


def test_the_close_button_closes_and_refocuses(page):
    page.click("#a1")
    page.click("[data-popover=plot-options] .az-popover-close")
    assert surface(page, "plot-options").count() == 0
    assert active_id(page) == "a1"


def test_keyboard_opens_with_enter_and_space(page):
    page.focus("#a1")
    page.keyboard.press("Enter")
    assert surface(page, "plot-options").count() == 1
    page.keyboard.press("Escape")
    page.keyboard.press("Space")
    assert surface(page, "plot-options").count() == 1


def test_a_second_popover_closes_the_first(page):
    page.click("#a1")
    page.click("#a2")
    assert surface(page, "plot-options").count() == 0
    assert surface(page, "color").count() == 1
    assert page.locator(".az-popover").count() == 1
    assert closes(page) == [["a1", "other"]]


def test_opening_through_the_api_also_closes_the_other(page):
    page.click("#a1")
    page.evaluate("window.pops.a2.open()")
    assert surface(page, "plot-options").count() == 0
    assert closes(page) == [["a1", "other"]]


def test_tab_and_shift_tab_cycle_inside(page):
    page.click("#a1")
    order = []
    for _ in range(7):
        order.append(active_id(page) or "close")
        page.keyboard.press("Tab")
    assert set(order) <= {"p-text", "p-range", "p-b1", "p-b2", "close"}
    assert order[:3] == ["p-text", "p-range", "p-b1"]
    inside = page.evaluate("document.activeElement.closest('[data-popover]') !== null")
    assert inside
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Shift+Tab")
    assert page.evaluate("document.activeElement.closest('[data-popover]') !== null")


def test_tab_from_the_last_control_wraps_to_the_first(page):
    page.click("#a1")
    page.focus("#p-b2")
    page.keyboard.press("Tab")
    first = page.evaluate("""() => { const s = document.querySelector('[data-popover=plot-options]');
        return document.activeElement === s.querySelector('.az-popover-close'); }""")
    assert first or active_id(page) == "p-text"
    page.focus("#p-text")
    page.keyboard.press("Shift+Tab")
    assert page.evaluate("document.activeElement.closest('[data-popover]') !== null")


def test_the_last_used_control_is_focused_on_the_next_open(page):
    page.click("#a1")
    page.focus("#p-b2")
    page.keyboard.press("Escape")
    page.keyboard.press("Enter")
    assert active_id(page) == "p-b2"


def test_the_panel_box_and_scroll_do_not_change_while_open(page):
    def measure():
        return page.evaluate("""() => { const t = document.getElementById('tile'), p = document.getElementById('plot');
            const r = (e) => { const b = e.getBoundingClientRect(); return [b.x, b.y, b.width, b.height]; };
            return {tile: r(t), plot: r(p), scroll: [t.scrollTop, t.scrollHeight, t.clientHeight],
                    doc: [document.documentElement.scrollWidth, document.documentElement.scrollHeight]}; }""")
    before = measure()
    page.click("#a1")
    assert measure() == before
    page.click("#a2")
    assert measure() == before
    page.keyboard.press("Escape")
    assert measure() == before


def test_it_stays_inside_the_viewport_with_a_margin(page):
    page.evaluate("document.getElementById('far').style.left = '980px'")
    page.evaluate("""() => { const b = document.getElementById('a2'); b.style.position = 'absolute'; b.style.left = '960px'; b.style.top = '600px'; }""")
    page.click("#a2")
    r = page.locator("[data-popover=color]").bounding_box()
    assert r["x"] >= 8 - 0.5 and r["x"] + r["width"] <= 1000 - 8 + 0.5
    assert r["y"] >= 8 - 0.5 and r["y"] + r["height"] <= 700 - 8 + 0.5
    assert page.locator("[data-popover=color]").get_attribute("data-side") == "above"


def test_a_narrow_viewport_gives_a_full_width_sheet(browser, root):
    ctx = browser.new_context(viewport={"width": 400, "height": 700})
    try:
        pg = ctx.new_page()
        pg.goto(root + PAGE)
        pg.wait_for_function("() => window.ready === true")
        pg.click("#a1")
        r = pg.locator("[data-popover=plot-options]").bounding_box()
        assert abs(r["x"] - 8) < 1 and abs(r["width"] - 384) < 1
    finally:
        ctx.close()


def test_it_follows_the_anchor_on_scroll(page):
    page.evaluate("document.body.style.height = '3000px'")
    page.click("#a1")
    y0 = page.locator("[data-popover=plot-options]").bounding_box()["y"]
    page.evaluate("window.scrollBy(0, 5)")
    page.wait_for_function("(y) => document.querySelector('[data-popover=plot-options]').getBoundingClientRect().y !== y", arg=y0)
    y1 = page.locator("[data-popover=plot-options]").bounding_box()["y"]
    assert abs((y0 - y1) - 5) < 1.5


def test_it_closes_when_the_anchor_is_removed(page):
    page.click("#a1")
    page.evaluate("document.getElementById('a1').remove()")
    page.wait_for_function("() => !document.querySelector('[data-popover=plot-options]')")
    assert closes(page) == [["a1", "anchor-gone"]]


def test_the_menu_variant(page):
    page.click("#m1")
    s = surface(page, "add")
    assert s.get_attribute("role") == "menu"
    assert page.get_attribute("#m1", "aria-haspopup") == "menu"
    assert s.locator(".az-popover-header").count() == 0
    assert active_id(page) == "mi1"
    page.keyboard.press("ArrowDown")
    assert active_id(page) == "mi2"
    page.keyboard.press("ArrowDown")
    assert active_id(page) == "mi1"
    page.keyboard.press("ArrowUp")
    assert active_id(page) == "mi2"
    page.keyboard.press("Enter")
    page.wait_for_function("() => !document.querySelector('[data-popover=add]')")
    assert active_id(page) == "m1"
    assert closes(page) == [["m1", "select"]]


def test_the_menu_opens_with_arrow_down_from_the_anchor(page):
    page.focus("#m1")
    page.keyboard.press("ArrowDown")
    assert surface(page, "add").count() == 1


def test_menu_rows_with_a_radio_a_heading_and_a_separator_are_reached_by_the_arrows_and_choosing_one_closes(page):
    page.click("#m2")
    s = surface(page, "order")
    assert s.get_attribute("role") == "menu"
    assert active_id(page) == "r1", "the first item, not the heading, takes the focus"
    page.keyboard.press("ArrowDown")
    assert active_id(page) == "r2"
    page.keyboard.press("ArrowDown")
    assert active_id(page) == "a1x", "the separator is stepped over"
    page.keyboard.press("ArrowDown")
    assert active_id(page) == "a2x", "a disabled action stays reachable and says why"
    page.keyboard.press("ArrowDown")
    assert active_id(page) == "r1", "wraps over the heading"
    page.keyboard.press("End")
    assert active_id(page) == "a2x"
    page.keyboard.press("Home")
    assert active_id(page) == "r1"
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    page.wait_for_function("() => !document.querySelector('[data-popover=order]')")
    assert closes(page) == [["m2", "select"]]
    assert active_id(page) == "m2"


def test_a_click_on_a_radio_row_closes_the_menu_with_select_and_a_click_on_the_heading_does_not(page):
    page.click("#m2")
    page.click("#mt")
    assert surface(page, "order").count() == 1 and closes(page) == []
    page.click("#ms", force=True)
    assert surface(page, "order").count() == 1 and closes(page) == []
    page.click("#r2")
    page.wait_for_function("() => !document.querySelector('[data-popover=order]')")
    assert closes(page) == [["m2", "select"]]


def test_menu_rows_are_laid_out_as_the_design_has_them_and_plain_rows_are_as_before(page):
    page.click("#m2")
    got = page.evaluate("""() => { const q = (id) => document.getElementById(id);
        const cs = (e) => getComputedStyle(e);
        const row = q('r1');
        return { rowDisplay: cs(row).display, subAt: row.querySelector('.az-menu-sub').getBoundingClientRect().right - row.getBoundingClientRect().right,
                 sepH: q('ms').getBoundingClientRect().height, titleTransform: cs(q('mt')).textTransform, titleSize: cs(q('mt')).fontSize,
                 disabled: cs(q('a2x')).color, plain: cs(q('a1x')).color, checkW: row.querySelector('.az-menu-check').getBoundingClientRect().width }; }""")
    assert got["rowDisplay"] == "flex"
    assert got["subAt"] <= 0 and got["subAt"] > -20, "the note sits at the row's right end"
    assert got["sepH"] == 1 and got["titleTransform"] == "uppercase" and got["titleSize"] == "11px"
    assert got["disabled"] != got["plain"], "a disabled action is muted"
    assert 14 <= got["checkW"] <= 18
    page.keyboard.press("Escape")
    page.click("#m1")
    assert page.evaluate("() => getComputedStyle(document.getElementById('mi1')).display") == "block", "a plain menu is drawn as it was"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_tokens_give_readable_surfaces_in_both_themes(page, theme):
    page.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
    page.click("#a1")
    got = page.evaluate("""() => { const s = document.querySelector('[data-popover=plot-options]');
        const cs = getComputedStyle(s), hs = getComputedStyle(s.querySelector('.az-popover-header'));
        const root = getComputedStyle(document.documentElement);
        return {bg: cs.backgroundColor, fg: cs.color, head: hs.backgroundColor,
                surface: root.getPropertyValue('--az-surface').trim(), text: root.getPropertyValue('--az-text').trim(),
                shadow: root.getPropertyValue('--az-popover-shadow').trim(), z: cs.zIndex}; }""")
    def rgb(c):
        return [int(float(x)) for x in c[c.index("(") + 1:c.index(")")].split(",")[:3]]
    def lum(c):
        def f(v):
            v /= 255
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        r, g, b = (f(v) for v in rgb(c))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    a, b = sorted([lum(got["bg"]), lum(got["fg"])], reverse=True)
    assert (a + 0.05) / (b + 0.05) >= 4.5
    assert got["z"] == "1040"
    assert (theme == "dark") == (lum(got["bg"]) < 0.2)
    assert ("0.6" in got["shadow"]) == (theme == "dark")


# ------------------------------------------------------------------ a long pop-over, a download

def _body_scroll(page):
    return page.evaluate("() => { const b = document.querySelector('[data-popover=tall] .az-popover-body'); return [b.scrollTop, b.scrollHeight - b.clientHeight]; }")


def test_a_long_pop_over_scrolled_to_the_bottom_stays_there_through_a_repaint(page):
    """Its body scrolls, and a scroll inside it is kept: it used to place the surface again on every scroll (a scroll
    inside the surface reached the window's capture listener), which measured it at its natural height and so put the
    body back at the top; the operator saw it jitter and stick to the top."""
    page.click("#t1")
    page.wait_for_selector("[data-popover=tall]")
    top, room = _body_scroll(page)
    assert room > 0, "taller than its room"
    page.evaluate("() => { const b = document.querySelector('[data-popover=tall] .az-popover-body'); b.scrollTop = b.scrollHeight; }")
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    top, room = _body_scroll(page)
    assert top == room, "at the bottom after the scroll's own events"
    assert page.is_visible("#p-last")
    # a repaint (the surface placed again: a resize, a change of its content) keeps the place
    page.evaluate("() => { window.pops.t1.update(); window.dispatchEvent(new Event('resize')); }")
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    assert _body_scroll(page)[0] == room
    # and the wheel scrolls it back up a little, from there
    b = page.locator("[data-popover=tall] .az-popover-body").bounding_box()
    page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    page.mouse.wheel(0, -60)
    page.wait_for_function("(r) => { const s = document.querySelector('[data-popover=tall] .az-popover-body').scrollTop; return s > 0 && s < r; }", arg=room)


def test_a_download_from_the_pop_over_leaves_it_open(page):
    """An export or Download CSV saves through a link the page clicks for itself: that click is not the user's click
    outside, and the pop-over stays open."""
    page.click("#t1")
    page.wait_for_selector("[data-popover=tall]")
    page.locator("#p-download").scroll_into_view_if_needed()
    with page.expect_download() as dl:
        page.click("#p-download")
    assert dl.value.suggested_filename == "hello.txt"
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    assert surface(page, "tall").count() == 1
    assert ["t1", "outside"] not in closes(page)

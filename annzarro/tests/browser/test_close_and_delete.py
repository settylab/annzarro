"""The X of a panel: a click closes and keeps; hold 600 ms, right-click, Shift+F10 or Shift+W open Close / Close and delete
(panels-groups-083.md 2.2, slice X2). A hold alone never deletes; a panel in use asks first, with the focus on Cancel.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_cell_group_plots import (  # noqa: E402,F401  (fixtures: served, page)
    C, GA, P, _grouping, _plot, by, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

MENU = "[data-popover='tile-close-menu']"
X = f"{C} .tile-close"
UNDO = ".notification .notification-action"


def _open(page, served, configs, open_ids):
    root, store = served
    tiles = [{"type": "tile", "id": i, "controlsVisible": True} for i in open_ids]
    hierarchy = tiles if len(tiles) == 1 else [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}], "children": tiles}]
    view = {"v": 1, "layout": {"v": 1, "hierarchy": hierarchy + [{"type": "selector"}] if len(tiles) == 1 else [hierarchy[0]],
                               "controlState": {i: True for i in open_ids}, "panelConfigs": configs}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}")
    page.wait_for_selector(f"{C} .js-plotly-plot", timeout=30000)
    until(page, "() => !!document.querySelector('%s')" % X.replace("'", "\\'"))


def _state(page, pid=P):
    return page.evaluate("""(id) => { const p = window.PanelManager.getPanel(id);
        return p ? { open: window.PanelManager.getActivePanels().includes(p) } : null; }""", pid)


def _centre(page):
    box = page.locator(X).bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def _plain(page, served):
    _open(page, served, {P: _plot()}, [P])


def test_a_click_closes_and_keeps_and_so_does_w(page, served):
    _plain(page, served)
    page.click(X)
    until(page, "(id) => { const p = window.PanelManager.getPanel(id); return !!p && !window.PanelManager.getActivePanels().includes(p); }", P)
    assert not page.locator(MENU).count()
    _plain(page, served)
    page.mouse.move(*_centre(page))
    page.keyboard.press("w")
    until(page, "(id) => { const p = window.PanelManager.getPanel(id); return !!p && !window.PanelManager.getActivePanels().includes(p); }", P)


def test_a_slow_click_shows_the_ring_and_still_closes_with_no_menu(page, served):
    _plain(page, served)
    page.mouse.move(*_centre(page))
    page.mouse.down()
    page.wait_for_selector(f"{X} .hold-ring")
    assert not page.locator(MENU).count()
    page.mouse.up()
    until(page, "(id) => !window.PanelManager.getActivePanels().includes(window.PanelManager.getPanel(id))", P)
    assert not page.locator(MENU).count()
    assert _state(page) == {"open": False}, "closed and kept, nothing deleted"


def test_a_hold_opens_the_menu_with_the_focus_on_close_and_does_not_close_the_panel(page, served):
    _plain(page, served)
    page.mouse.move(*_centre(page))
    page.mouse.down()
    page.wait_for_selector(MENU, timeout=5000)
    page.mouse.up()
    waits.expect_stays(lambda: _state(page) == {"open": True} and page.locator(MENU).count() == 1, "the release does not close the panel", page=page, seconds=0.8)
    assert page.evaluate("() => document.activeElement.textContent.startsWith('Close') && !document.activeElement.textContent.startsWith('Close and')")
    page.keyboard.press("Escape")
    page.wait_for_selector(MENU, state="detached")
    assert _state(page) == {"open": True}


def test_close_and_delete_removes_the_panel_and_undo_opens_it_again_under_the_same_id(page, served):
    _plain(page, served)
    page.mouse.move(*_centre(page))
    page.mouse.down()
    page.wait_for_selector(MENU, timeout=5000)
    page.mouse.up()
    page.click(f"{MENU} .tile-close-menu__danger")
    until(page, "(id) => !window.PanelManager.getPanel(id)", P)
    page.wait_for_selector(UNDO)
    assert "was closed and deleted." in page.inner_text(".notification .notification-message")
    page.click(UNDO)
    until(page, "(id) => window.PanelManager.getActivePanels().includes(window.PanelManager.getPanel(id))", P)


def test_right_click_opens_the_menu_without_the_browsers_and_shift_f10_and_shift_w_do_too(page, served):
    _plain(page, served)
    page.click(X, button="right")
    page.wait_for_selector(MENU)
    assert _state(page) == {"open": True}
    page.keyboard.press("Escape")
    page.wait_for_selector(MENU, state="detached")
    page.focus(X)
    page.keyboard.press("Shift+F10")
    page.wait_for_selector(MENU)
    page.keyboard.press("Escape")
    page.wait_for_selector(MENU, state="detached")
    page.mouse.move(*_centre(page))
    page.keyboard.press("Shift+W")
    page.wait_for_selector(MENU)
    assert page.evaluate("() => document.activeElement.textContent.startsWith('Close')")
    assert _state(page) == {"open": True}


def test_leaving_the_x_during_the_hold_opens_nothing_and_closes_nothing(page, served):
    _plain(page, served)
    x, y = _centre(page)
    page.mouse.move(x, y)
    page.mouse.down()
    page.wait_for_selector(f"{X} .hold-ring")
    page.mouse.move(x - 60, y + 60)
    page.mouse.up()
    waits.expect_stays(lambda: _state(page) == {"open": True} and not page.locator(MENU).count(), "no menu, no close", page=page, seconds=1.0)


def test_a_panel_in_use_asks_first_with_the_focus_on_cancel(page, served):
    configs = {P: _plot(color=by(GA)), GA: _grouping()}
    _open(page, served, configs, [P, GA])
    gx = f".tile[data-tile-id='{GA}'] .tile-close"
    page.wait_for_selector(gx)
    page.click(gx, button="right")
    page.wait_for_selector(MENU)
    assert "1 plot uses it" in page.inner_text(MENU)
    page.click(f"{MENU} .tile-close-menu__danger")
    assert page.evaluate("() => document.activeElement.className.includes('tile-close-menu__cancel')")
    assert "Delete 'Grouping 1'?" in page.inner_text(MENU)
    page.click(f"{MENU} .tile-close-menu__cancel")
    page.wait_for_selector(MENU, state="detached")
    assert _state(page, GA) == {"open": True}
    page.click(gx, button="right")
    page.click(f"{MENU} .tile-close-menu__danger")
    page.click(f"{MENU} .tile-close-menu__delete")
    until(page, "(id) => !window.PanelManager.getPanel(id)", GA)


def test_reduced_motion_has_no_running_animation_on_the_ring(page, served):
    page.emulate_media(reduced_motion="reduce")
    _plain(page, served)
    page.mouse.move(*_centre(page))
    page.mouse.down()
    page.wait_for_selector(f"{X} .hold-ring")
    assert page.evaluate("(s) => getComputedStyle(document.querySelector(s + ' .hold-ring circle')).animationName", X) == "none"
    page.mouse.up()


def test_on_a_touch_screen_a_tap_closes_and_a_held_touch_opens_the_menu(served):
    root, store = served
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            ctx = browser.new_context(has_touch=True, viewport={"width": 1500, "height": 1000})
            for hold in (False, True):
                page = ctx.new_page()
                _plain(page, served)
                x, y = _centre(page)
                if hold:
                    client = ctx.new_cdp_session(page)
                    client.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
                    page.wait_for_selector(MENU, timeout=5000)
                    client.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
                    assert _state(page) == {"open": True}
                else:
                    page.touchscreen.tap(x, y)
                    until(page, "(id) => !window.PanelManager.getActivePanels().includes(window.PanelManager.getPanel(id))", P)
                page.close()
        finally:
            browser.close()

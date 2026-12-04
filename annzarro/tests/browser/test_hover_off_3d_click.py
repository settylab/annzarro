"""A 3D plot with Show hover info off still takes a click: it picks on press and emits plotly_click, and no plotly_hover.

The app focuses the clicked cell whichever way the press and Plotly's plotly_click are ordered: the click may come while
the button is down (as in upstream Plotly 3D) or, because the scene reports it from the frame after the press's pick, a
moment after the release (plot-make-helper.js trackGesture, LATE_CLICK_MS). Both orders are driven here by hand.

The fork's on-demand 3D picking (annzarro/perf-083) picks under hovermode false only on a press, never while the
pointer moves or a button is held, so plotly_hover no longer fires there. The app's click-to-focus rides on
plotly_click (plot-make-helper.js), so a click on a point of such a plot must still focus its cell, with a real mouse
and no hover event on the way.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import io
import json
import os
import urllib.parse

import pytest
from PIL import Image

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_keep_3d_camera import PLOT, STATE, _settle, server  # noqa: E402,F401 (the fixture)


def _link_hover(root, store, on):
    plot = {"id": "cell-plot-C", "showHoverInfo": on,
            "x": {"type": "obsm", "key": "X_umap", "column": "0"},
            "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "z": {"type": "obs", "key": "total_counts", "column": ""},
            "color": {"type": "obs", "key": "cell_type", "column": ""}}
    view = {"v": 1, "subset": {"n": 50, "seed": 1}, "constants": {"focusedCell": "cell_0000"},
            "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-C", "controlsVisible": True}],
                       "controlState": {"cell-plot-C": True}, "panelConfigs": {"cell-plot-C": plot}}}
    payload = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={payload}"


def _drawn_pixels(page):
    """Page coordinates of pixels inside a drawn point: the canvas's non-background pixels with the same colour to
    their left and right (a point's body, not its anti-aliased edge)."""
    box = page.evaluate("(sel) => { const r = document.querySelector(sel)._fullLayout.scene._scene.glplot.canvas.getBoundingClientRect();"
                        " return { x: r.left, y: r.top, width: r.width, height: r.height }; }", PLOT)
    img = Image.open(io.BytesIO(page.screenshot(clip=box))).convert("RGB")
    px, w, h = img.load(), img.width, img.height
    bg = px[2, 2]
    out = []
    for y in range(4, h - 4, 3):
        for x in range(4, w - 4, 3):
            c = px[x, y]
            if sum(abs(a - b) for a, b in zip(c, bg)) > 120 and px[x - 1, y] == c and px[x + 1, y] == c:
                out.append((box["x"] + x, box["y"] + y))
    return out


@pytest.mark.parametrize("on", [False, True], ids=["hover-off", "hover-on-control"])
def test_a_click_on_a_3d_point_with_hover_info_off_fires_plotly_click_and_no_plotly_hover(server, on):
    root, store = server
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(_link_hover(root, store, on))
            _settle(page, lambda s: s["part"] == "1" and s["mark"] is not None)
            assert page.evaluate("(sel) => document.querySelector(sel)._fullLayout.hovermode", PLOT) == ("closest" if on else False)
            page.evaluate("""(sel) => { const g = document.querySelector(sel); window.__ev = { hover: 0, click: [], order: [] };
                for (const t of ['pointerdown', 'pointerup']) window.addEventListener(t, () => window.__ev.order.push(t), true);
                g.on('plotly_hover', () => { window.__ev.hover++; });
                g.on('plotly_click', () => { window.__ev.order.push('plotly_click'); });
                g.on('plotly_click', (e) => { e.points.forEach((p) => { if (g.data[p.curveNumber].name !== 'Focused Cell') window.__ev.click.push([p.customdata || p.pointNumber]); }); }); }""", PLOT)
            spots = _drawn_pixels(page)
            assert spots, "no point is drawn on the canvas (the probe, not the app)"
            before = page.evaluate(STATE)["focused"]
            for x, y in spots[:: max(1, len(spots) // 12)]:
                page.mouse.move(x - 30, y - 30)
                page.mouse.move(x, y, steps=6)      # the pointer moves over points: no hover without a button
                page.mouse.down()
                page.mouse.up()
                try:                                  # a press that missed every point emits no click: try the next spot
                    page.wait_for_function("() => window.__ev.click.length > 0", timeout=1500)
                    break
                except playwright.TimeoutError:
                    continue
            assert page.evaluate("() => window.__ev.click.length"), "no press on a drawn point emitted plotly_click"
            ev = page.evaluate("() => window.__ev")
            print("EVENT ORDER", "hover-on" if on else "hover-off", ev["order"], "hover events", ev["hover"])
            # the control: with hover on the same pointer path does hover, so the count of 0 above means something
            assert (ev["hover"] > 0) == on, ev
            assert ev["click"][0], ev
            s = _settle(page, lambda s: s["focused"] != before, timeout=30)
            assert s["focused"] == str(ev["click"][0][0]), (s["focused"], ev)
            assert not errors, errors
        finally:
            browser.close()


ORDERS = {
    "click-while-down": "down click up",
    "click-after-release": "down up click",
}


@pytest.mark.parametrize("order", list(ORDERS), ids=list(ORDERS))
@pytest.mark.parametrize("on", [False, True], ids=["hover-off", "hover-on"])
def test_the_click_focuses_whichever_way_the_press_and_plotly_click_are_ordered(server, on, order):
    """A quick, still press on a 3D plot focuses the cell of its plotly_click, before or after the release."""
    root, store = server
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.goto(_link_hover(root, store, on))
            s = _settle(page, lambda s: s["part"] == "1" and s["mark"] is not None)
            before = s["focused"]
            clicked = page.evaluate("""([sel, order]) => {
                const g = document.querySelector(sel);
                const n = g.data.findIndex(t => t.name !== 'Focused Cell' && (t.customdata || t.text) && t.x.length > 5);
                const t = g.data[n], i = 5, name = (t.customdata || t.text)[i];
                const r = g.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
                const ev = (type) => new PointerEvent(type, {pointerId: 1, isPrimary: true, button: 0, pointerType: 'mouse',
                                                              clientX: x, clientY: y, bubbles: true, cancelable: true});
                const step = {
                  down: () => g.dispatchEvent(ev('pointerdown')),
                  up: () => window.dispatchEvent(ev('pointerup')),
                  click: () => g.emit('plotly_click', {points: [{curveNumber: n, pointNumber: i, x: t.x[i], y: t.y[i], z: t.z[i],
                                                                  customdata: name}]})
                };
                for (const k of order.split(' ')) step[k]();
                return name;
            }""", [PLOT, ORDERS[order]])
            assert clicked != before
            _settle(page, lambda s: s["focused"] == clicked)
        finally:
            browser.close()

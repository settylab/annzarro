"""The ring of a focused cell outside the subset looks the same in 2D and 3D.

The ring is a circle with a transparent fill and an edge in the focused fill colour, at least 1 px wide, in both
(utils/focus-style.js focusMarker with `ring`). In 3D it was the open-circle symbol, whose ring followed the marker
size; since the disc-edge bundle draws a 3D edge at its width, it is drawn as in 2D. Checked on the plots: the 2D and
3D rings have the same symbol, fill and line, and the 3D ring's line, on screen too, follows Edge width.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import io
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from PIL import Image  # noqa: E402

from annzarro.tests.browser.test_focus_outside_subset import _link, _part_rows, server  # noqa: E402,F401 (the fixture)
from annzarro.tests.browser.test_plot_options import _close_menu, _menu  # noqa: E402

PID = "cell-plot-F"
NO_FILL = "rgba(0,0,0,0)"
RING = """() => {
  const g = document.querySelector('.tile[data-tile-id="cell-plot-F"] .js-plotly-plot');
  const t = g && g._fullData && g._fullData.find(t => t.name === 'Focused Cell');
  if (!t || t.meta !== 'focused-ring') return null;
  const m = t.marker;
  return { type: t.type, symbol: m.symbol, color: String(m.color).replace(/ /g, ''),
           line: [String(m.line.color).replace(/ /g, ''), m.line.width], z: t.z ? Array.from(t.z) : null };
}"""


def _with_z(url, z):
    """The same link with the Cell Plot's z axis set."""
    head, enc = url.split("#view=")
    view = json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)))
    view["layout"]["panelConfigs"][PID]["z"] = z
    return head + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")


def _ring(page, cond="true"):
    """The ring's marker once it is drawn and `cond` (JavaScript on `r`, the RING record) holds."""
    handle = page.wait_for_function("() => { const r = (%s)(); return r && (%s) ? r : null; }" % (RING, cond), timeout=30000)
    return handle.json_value()


def _red(page):
    page.mouse.move(2, 2)
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    img = Image.open(io.BytesIO(page.locator(f'.tile[data-tile-id="{PID}"] .js-plotly-plot').screenshot())).convert("RGB")
    return sum(1 for p in img.getdata() if p[0] > 220 and p[1] < 50 and p[2] < 50)


def _edge(page, w):
    """Edge width set in Plot Options (opened for it, closed after, so it covers nothing of the plot)."""
    _menu(page, PID, "focused")
    page.evaluate("""([id, v]) => { const el = document.querySelector(`#focused-edge-width-${id}`); el.value = v;
        el.dispatchEvent(new Event('change', { bubbles: true })); }""", [PID, str(w)])
    ring = _ring(page, "r.line[1] === %s" % w)
    _close_menu(page, PID)
    return ring


def test_the_outside_ring_is_the_same_in_2d_and_3d_and_follows_edge_width_in_3d(server):
    root, store = server
    parts = [_part_rows(root, store, p) for p in range(2)]
    x = next(r for r in parts[0] if r not in parts[1])          # a cell part 2 does not show
    url = _link(root, store, 1, f"c{x}")
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.goto(url)
            flat = _ring(page)
            assert flat["type"] == "scattergl"
            page.close()
            # a page of its own: the same link with only another #view is a same-document navigation the app reloads on
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.goto(_with_z(url, {"type": "obsm", "key": "X_umap", "column": "0"}))
            deep = _ring(page, "r.type === 'scatter3d'")
            assert deep["z"] == [x]
            # the same ring: a circle with a transparent fill, edged in the fill colour (red by default), 2 px
            want = {"symbol": "circle", "color": NO_FILL, "line": ["#ff0000", 2]}
            assert {k: flat[k] for k in want} == want, flat
            assert {k: deep[k] for k in want} == want, deep
            # the 3D ring's edge follows Edge width, in the trace and on screen
            thin = (_edge(page, 1), _red(page))
            wide = (_edge(page, 8), _red(page))
            assert thin[0]["symbol"] == wide[0]["symbol"] == "circle" and wide[0]["color"] == NO_FILL
            assert thin[1] > 0 and wide[1] >= 3 * thin[1], ("the 3D ring's edge width on screen", thin[1], wide[1])
        finally:
            browser.close()

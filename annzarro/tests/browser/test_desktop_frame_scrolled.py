"""The header keeps dragging the window after the panels have been scrolled (0.9.7, operator: "after some use the header no
longer drags the window, and dragging there selects its text").

``-webkit-app-region`` is inherited. With the panel area marked no-drag, every box inside it is no-drag too, and Chromium
collects those boxes with their absolute bounds, not clipped by the scroller; Electron subtracts them from the drag region.
Scrolled panels have boxes above the visible area, over the header, so the header lost its drag region until the page was
scrolled back to the top (measured in Electron 44.5.1: 0,0 700x87 at the top, 692,0 8x87 at scrollTop 400).

Plain Chromium exposes the computed value (``getComputedStyle(el).webkitAppRegion``) but not the region it sends, so this
test rebuilds it as Chromium does: every box with a region, in document order, by its unclipped border box; a drag box adds,
a no-drag box subtracts. A point is draggable when the last box over it was a drag box. The real thing, in Electron, is
checked by the unpackaged run with ELECTRON_DEBUG_DRAGGABLE_REGIONS=1 (see the commit).
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

import urllib.parse  # noqa: E402

from annzarro.tests.browser.test_desktop_frame import FLAG  # noqa: E402
from annzarro.tests.browser.test_nested_split_links import (  # noqa: E402,F401
    _choose, _open, browser, server)

# the regions as Chromium sends them: [x0, y0, x1, y1, drag?] in document order, boxes not clipped by any scroller
REGIONS = """() => {
  const out = [];
  for (const e of document.querySelectorAll('body, body *')) {
    const cs = getComputedStyle(e), v = cs.webkitAppRegion;
    if (v !== 'drag' && v !== 'no-drag') continue;
    if (cs.display === 'none' || cs.visibility !== 'visible') continue;
    const r = e.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) continue;
    out.push([r.left, r.top, r.right, r.bottom, v === 'drag']);
  }
  return out;
}"""

# what is in the header: the labels of the focus fields (static text) and the controls
POINTS = """() => {
  const mid = (e) => { const r = e.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; };
  const one = (sel) => { const e = document.querySelector(sel); return e && e.getBoundingClientRect().width ? [sel, mid(e)] : null; };
  const labels = [...document.querySelectorAll('#app-header .focus-col > label')].map((e) => [e.textContent.trim(), mid(e)]);
  const header = document.getElementById('app-header').getBoundingClientRect();
  return {
    labels, header: [header.left, header.top, header.right, header.bottom],
    controls: ['#focused-gene', '#focused-cell', '#view-undo', '#view-redo', '#gene-history-back', '#about-open'].map(one).filter(Boolean),
    stats: document.getElementById('dataset-stats').getBoundingClientRect().top,
    statsButtons: [...document.querySelectorAll('#dataset-stats button')].filter((b) => b.getBoundingClientRect().width).map((b) => [b.id || b.className, mid(b)]),
  };
}"""


def draggable(regions, x, y):
    state = False
    for x0, y0, x1, y1, drag in regions:
        if x0 <= x < x1 and y0 <= y < y1:
            state = drag
    return state


@pytest.mark.parametrize("frame", ["mac", "win"])
def test_the_header_drags_at_the_top_and_when_the_panels_are_scrolled(server, browser, frame):
    server, store = server
    ctx = browser.new_context(viewport={"width": 1100, "height": 560})
    try:
        ctx.add_init_script(FLAG % {"platform": {"mac": "darwin", "win": "win32"}[frame], "frame": frame})
        page = ctx.new_page()
        _open(page, f"{server}/?dataset_path={urllib.parse.quote(store, safe='/')}")
        page.wait_for_selector(".panel-type-option[data-type='cell-plot']", timeout=30000)
        _choose(page, ".tile-selector", "cell-plot")
        for _ in range(2):
            _choose(page, ".tile-container > .tile-selector", "cell-plot")
        page.wait_for_function("() => document.querySelector('#app-header .focus-col > label')")
        room = page.evaluate("() => { const t = document.getElementById('tile-container'); return t.scrollHeight - t.clientHeight; }")
        assert room > 200, f"the panels must overflow the window to scroll: {room}"
        where = page.evaluate(POINTS)
        assert [l[0] for l in where["labels"]] == ["Focused Gene:", "Focused Cell:"]
        assert where["controls"], "the header controls are found"
        # the bar and the panel area sit below the header, never over it
        assert where["stats"] >= where["header"][3] - 1

        for scroll in (0, 150, room // 2, room):
            page.evaluate("(y) => { document.getElementById('tile-container').scrollTop = y; }", scroll)
            page.wait_for_function("(y) => Math.abs(document.getElementById('tile-container').scrollTop - Math.min(y, document.getElementById('tile-container').scrollHeight - document.getElementById('tile-container').clientHeight)) < 2", arg=scroll)
            regions = page.evaluate(REGIONS)
            for name, (x, y) in where["labels"]:
                assert draggable(regions, x, y), f"the label {name!r} drags the window at scrollTop {scroll}"
            for name, (x, y) in where["controls"]:
                assert not draggable(regions, x, y), f"{name} takes the click, not the window drag, at scrollTop {scroll}"
            # a free spot of the header, at its bottom edge between the controls, drags too
            assert any(draggable(regions, x, where["header"][3] - 3) for x in range(120, 1000, 6)), f"no free header spot drags at scrollTop {scroll}"
            for name, (x, y) in where["statsButtons"]:
                assert not draggable(regions, x, y), f"the dataset bar's {name} must take clicks at scrollTop {scroll}"
    finally:
        ctx.close()

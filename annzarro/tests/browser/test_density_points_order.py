"""The Cell points of a 2D density coloured by a grouping are drawn in the densities' order (0.8.3; operator: turning on Cell points drew the
groups in the reverse order of the densities, which were right).

The density layers draw the group list's first group last, so it lies on top (draw-density.js `onTop`). The points of a level used to be one
run per level in the list's order, so the LAST group lay on top of them. Read from the figure's traces (gd.data): the order of the groups of
the density traces and the order of the groups of the point traces (by colour) are the same, on a fresh load and after the group list's
order is changed (Reverse, then a move).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser import test_count_order_follow as follow  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

served = cc.served
page = cc.page
CC, S = cc.CC, cc.S
LEVELS = follow.LEVELS

# the groups' names in the order the traces draw them: the density traces (contours or the hover carriers) by name, the point traces by
# the group whose legend marker has their color (the legend markers are one scatter trace per group)
ORDERS = """(s) => { const gd = document.querySelector(s + ' .ccnt-plot');
  if (!gd || !gd.data) return null;
  const rgb = (c) => { const m = /^rgba?\\(\\s*(\\d+),\\s*(\\d+),\\s*(\\d+)/.exec(c); if (m) return m.slice(1, 4).join(); const h = /^#([0-9a-f]{6})$/i.exec(c);
    return h ? [1, 3, 5].map((i) => parseInt(h[1].slice(i - 1, i + 1), 16)).join() : null; };
  const marks = gd.data.filter((t) => t.type === 'scatter' && t.mode === 'markers' && t.marker && typeof t.marker.color === 'string');
  const byColour = new Map(marks.map((t) => [rgb(t.marker.color), t.name]));
  const dens = gd.data.filter((t) => t.type === 'contour' || t.type === 'heatmap').map((t) => t.name);
  const pts = []; for (const t of gd.data) { if (t.type !== 'scattergl') continue; const n = byColour.get(rgb(t.marker.color)); if (n !== undefined && pts[pts.length - 1] !== n) pts.push(n); }
  return { dens, pts, marks: marks.map((t) => t.name) }; }"""


def _open(page, served, **layers):
    cc._open(page, served, {CC: cc._count(mode="density2d", x={"source": {"type": "obs", "key": "depth"}}, y={"source": {"type": "obs", "key": "score"}},
                                          split={"source": follow.GROUPING}, layers={"points": True, **layers}),
                           follow.GA: follow._grouping()}, open_ids=(CC, follow.GA))
    page.wait_for_selector(f"{follow.G} .cgg-row", timeout=30000)


def _same_order(page, want_first_group_on_top):
    """Wait for the density traces in the group list's order (the first group last) and return both orders."""
    names = follow._list(page)
    until(page, "([s, want]) => { const o = (%s)(s); return !!o && o.dens.join() === want.join() && o.pts.length > 0; }" % ORDERS,
          [S, names[::-1] if want_first_group_on_top else names], timeout=60)
    until(page, "(s) => { const g = document.querySelector(s + ' .ccnt-plot'); return !!g && g.data.some((t) => t.type === 'scattergl'); }", S)
    return page.evaluate(ORDERS, S)


def _check(page):
    got = _same_order(page, True)
    dens_with_points = [n for n in got["dens"] if n in got["pts"]]
    assert len(got["pts"]) >= 2, got
    assert got["pts"] == dens_with_points, f"the points are drawn in another group order than the densities: {got}"
    return got


@pytest.mark.parametrize("layers", [{"fill": True}, {"fill": True, "lines": True}, {}], ids=["fill", "fill-lines", "points-alone"])
def test_the_points_follow_the_densities_order_on_load(page, served, layers):
    _open(page, served, **layers)
    got = _check(page)
    assert got["dens"] == LEVELS[::-1] or len(got["dens"]) == len(LEVELS), got


def test_the_points_follow_the_densities_after_the_group_order_changes(page, served):
    _open(page, served, fill=True)
    _check(page)
    follow._choose(page, "reverse")
    got = _check(page)
    assert got["dens"] == LEVELS, got           # the reversed list's first group is the last of LEVELS: drawn last
    follow._focus_row(page, "Platelet")
    page.keyboard.press("Alt+Home")
    until(page, "(g) => [...document.querySelectorAll(g + ' .cgg-name')][0].textContent === 'Platelet'", follow.G)
    got = _check(page)
    assert got["dens"][-1] == "Platelet", got

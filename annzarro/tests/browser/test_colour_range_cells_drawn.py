"""The Min/Max boxes, the trace's cmin/cmax and the colour bar say one range: that of the cells drawn.

Each step reads all three, and the cells drawn (Hide outliers on: none beyond the range); a test lists every disagreement and fails
once. With a table link that removes the other cells the boxes stated the range of all cells while the trace drew the table's, and
Lock range then held the boxes' numbers; Hide outliers took its range from cells with no place. Chromium and WebKit; normal and large
plots where a large plot has the feature. The steps and readings follow the review trials of the lean colour limits.
"""
import math
import os

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_plot_points_and_range import BASE, IN_TABLE, NO_PLACE, SIGNED, TEXT_DATES, TEXT_NUMBERS, Plot, served  # noqa: E402,F401
from annzarro.tests.browser.test_render_drift import CP, CT_TABLE, OBS, TILE, _new_page, _settle  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402

SCORE = BASE.obs["score"].to_numpy()
DEPTH = BASE.obs["depth"].to_numpy()

READ = """([sel, id]) => { const gd = document.querySelector(sel + ' .js-plotly-plot');
  if (!gd || !gd.data) return null;
  const i = gd.data.findIndex((t) => t.marker && t.marker.colorscale !== undefined && t.marker.cmin !== undefined && t.name !== 'Not in table');
  const t = i >= 0 ? gd.data[i] : null, f = i >= 0 ? (gd._fullData || []).find((x) => x.index === i) : null;
  const at = (p, k) => p.x && p.y && p.x[k] !== null && p.y[k] !== null && !Number.isNaN(Number(p.x[k])) && !Number.isNaN(Number(p.y[k]));
  let lo = Infinity, hi = -Infinity, n = 0;
  for (const p of gd.data) {
    if (p.meta === 'az-legend' || p.meta === 'az-colorbar' || p.name === 'Not in table') continue;
    const c = p.marker && p.marker.color;
    if (!c || typeof c === 'string' || !c.length) continue;
    for (let k = 0; k < c.length; k++) if (at(p, k) && typeof c[k] === 'number' && Number.isFinite(c[k])) { n++; if (c[k] < lo) lo = c[k]; if (c[k] > hi) hi = c[k]; }
  }
  const ticks = Array.from(gd.querySelectorAll('.colorbar text')).filter((e) => !e.closest('.cbtitle')).map((e) => e.textContent);
  const cfg = window.PanelManager.getPanel(id).getConfig();
  const box = (w) => document.getElementById(`color-${w}-${id}`).value;
  return { range: t ? [t.marker.cmin, t.marker.cmax] : null, full: f ? [f.marker.cmin, f.marker.cmax] : null, lo, hi, n,
    boxes: [box('min'), box('max')], ticks, config: [cfg.colorMin, cfg.colorMax], log: !!(cfg.color && cfg.color.log),
    hide: !!cfg.hideOutliers, hint: document.getElementById(`color-log-hint-${id}`).textContent.trim() }; }"""


@pytest.fixture(scope="module", params=["chromium", "webkit"])
def browser(request):
    with playwright.sync_playwright() as p:
        b = getattr(p, request.param).launch()
        try:
            yield b
        finally:
            b.close()


@pytest.fixture
def page(browser):
    ctx, page = _new_page(browser)
    yield page
    errors = list(page.errors)
    ctx.close()
    assert not errors, errors


def _num(text):
    try:
        return float(str(text).replace("\u2212", "-").replace(",", "").strip())
    except ValueError:
        return None


def _close(a, b, rel=6e-3, span=1.0):
    if a is None or b is None or not all(map(math.isfinite, (a, b))):
        return a == b
    return abs(a - b) <= rel * max(abs(b), 1e-3 * span) + 1e-12


def _ends(v):
    return [float(np.nanmin(v)), float(np.nanmax(v))]


class Steps:
    """Steps on the Cell Plot; each step's reading checked, every disagreement kept."""

    def __init__(self, page, served, **config):
        Plot(page, served, **config)
        self.page, self.found = page, []

    def check(self, label, want=None):
        got = self.page.evaluate(READ, [TILE.format(CP), CP])
        if not got or not got["range"]:
            self.found.append(f"{label}: no coloured trace")
            return got
        lo, hi = got["range"]
        span = abs(hi - lo) if math.isfinite(hi - lo) and hi != lo else 1.0
        d = (lambda v: 10 ** v) if got["log"] else (lambda v: v)
        if got["full"] and not (_close(got["full"][0], lo, 1e-9, span) and _close(got["full"][1], hi, 1e-9, span)):
            self.found.append(f"{label}: gd.data range {got['range']} but _fullData {got['full']}")
        boxes = [_num(b) for b in got["boxes"]]
        dspan = abs(d(hi) - d(lo)) or 1.0
        if not (_close(boxes[0], d(lo), span=dspan) and _close(boxes[1], d(hi), span=dspan)):
            self.found.append(f"{label}: boxes {got['boxes']} but the trace draws {[d(lo), d(hi)]}")
        a, b = sorted((d(lo), d(hi)))
        out = [t for t in map(_num, got["ticks"]) if t is not None and (t < a - 1e-6 * max(1, abs(a)) or t > b + 1e-6 * max(1, abs(b)))]
        if out:
            self.found.append(f"{label}: colour-bar labels {out} outside the trace range {[a, b]}")
        if got["hide"] and got["n"] and (got["lo"] < min(lo, hi) - 1e-9 or got["hi"] > max(lo, hi) + 1e-9):
            self.found.append(f"{label}: Hide outliers on, yet points drawn at {[got['lo'], got['hi']]} beyond the range {got['range']}")
        if want is not None and not (_close(lo, want[0], 1e-6, span) and _close(hi, want[1], 1e-6, span)):
            self.found.append(f"{label}: range {got['range']}, want {list(want)}")
        return got

    def _settled(self, label, want):
        _settle(self.page, CP, "plot")
        return self.check(label, want)

    def click(self, what, key, on, label, want=None):
        self.page.evaluate("([w, id]) => document.getElementById(`${w}-${id}`).click()", [what, CP])
        until(self.page, "([id, k, on]) => { const c = window.PanelManager.getPanel(id).getConfig(); return !!(k === 'log' ? c.color.log : c[k]) === on; }",
              [CP, key, on])
        return self._settled(label, want)

    def colour(self, key, label, want=None):
        self.page.select_option(f'{TILE.format(CP)} select.axis-key-select[data-axis="color"]', key)
        until(self.page, "([id, k]) => window.PanelManager.getPanel(id).getConfig().color.key === k", [CP, key])
        return self._settled(label, want)

    def box(self, which, value, label, want=None, stored=None):
        """Type `value` (None: empty the box) and press Enter; `stored`: the limit the config then holds, if not `value`."""
        self.page.fill(f"#color-{which}-{CP}", "" if value is None else str(value))
        self.page.press(f"#color-{which}-{CP}", "Enter")
        v = value if stored is None else stored
        v = None if v is None else float(v)
        until(self.page, "([id, k, v]) => { const c = window.PanelManager.getPanel(id).getConfig()[k]; return v === null ? c === null : c !== null && Math.abs(c - v) < 1e-9 * Math.max(1, Math.abs(v)); }",
              [CP, f"color{which.title()}", v])
        return self._settled(label, want)

    def redraw(self, label, want=None):
        self.page.evaluate("(id) => window.PanelManager.getPanel(id).refreshPlot()", CP)
        return self._settled(label, want)

    def done(self):
        assert not self.found, "\n".join(self.found)


def test_numbers_stored_as_text_are_drawn_and_limited_as_numbers(page, served):
    if served[2]:
        pytest.skip("a large plot takes a text column as groups")
    s = Steps(page, served, color=OBS("text_numbers"))
    placed = TEXT_NUMBERS
    opened = s.check("open", _ends(placed))
    hidden = s.click("hide-outliers", "hideOutliers", True, "Hide outliers on", _ends(placed))
    assert opened["n"] == hidden["n"] == len(placed), (opened, hidden)
    limited = s.box("max", 10, "Max 10", [float(placed.min()), 10.0])
    assert limited["n"] == int((placed <= 10).sum()), limited
    s.done()


def _traces(page, key, holds):
    """`key` of the plot's traces, flat, once one value of it contains `holds`."""
    js = """([sel, key]) => { const gd = document.querySelector(sel + ' .js-plotly-plot');
      return gd && gd.data ? gd.data.flatMap((t) => (Array.isArray(t[key]) ? t[key] : [])).filter((v) => v !== null).map(String) : []; }"""
    until(page, f"([sel, key, holds]) => ({js})([sel, key]).some((v) => v.includes(holds))", [TILE.format(CP), key, holds])
    return page.evaluate(js, [TILE.format(CP), key])


def test_a_text_that_begins_with_a_number_is_whole_in_the_hover(page, served):
    if served[2]:
        pytest.skip("a large plot asks for a point's hover")
    Plot(page, served, hoverInfo=[OBS("text_dates"), OBS("text_numbers")])
    said = "\n".join(_traces(page, "hovertext", "text_dates"))
    assert all(d in said for d in TEXT_DATES), said[:200]
    assert "text_numbers: 2.0" in said, said[:200]                   # as it is written


def test_a_text_that_begins_with_a_number_has_its_own_place_on_an_axis(page, served):
    if served[2]:
        pytest.skip("a large plot takes a text column as groups")
    Plot(page, served, x=OBS("text_dates"))
    assert sorted(set(_traces(page, "x", TEXT_DATES[0]))) == TEXT_DATES


@pytest.mark.parametrize("remove", [True, False], ids=["removed", "greyed"])
def test_with_a_table_link_boxes_trace_and_bar_say_the_range_of_the_cells_drawn(page, served, remove):
    if served[2]:
        pytest.skip("a large plot applies no table filter")
    s = Steps(page, served, color=OBS("signed"), tableFilter=CT_TABLE, removeNonTableEntries=remove)
    drawn = SIGNED[IN_TABLE] if remove else SIGNED
    m = float(np.abs(drawn).max())
    s.check("open", _ends(drawn))
    s.click("center-colormap", "centeringActive", True, "Center on", [-m, m])
    s.click("center-colormap", "centeringActive", False, "Center off", _ends(drawn))
    s.box("max", 1, "Max typed 1", [drawn.min(), 1])
    s.box("max", None, "Max emptied", _ends(drawn))
    score = SCORE[IN_TABLE] if remove else SCORE
    s.colour("score", "another colour", _ends(score))
    got = s.click("lock-range", "lockColorRange", True, "Lock on", _ends(score))
    assert got["config"] == pytest.approx(_ends(score), rel=1e-6), "Lock holds the range drawn"
    s.redraw("redrawn, locked", _ends(score))
    s.done()


@pytest.mark.parametrize("table", [False, True], ids=["no-place", "table"])
def test_hide_outliers_with_center_and_one_limit_draws_no_point_beyond_the_range(page, served, table):
    if table and served[2]:
        pytest.skip("a large plot applies no table filter")
    gaps = lambda c: {"type": "obsm", "key": "X_gaps", "column": str(c)}  # noqa: E731
    extra = {"tableFilter": CT_TABLE, "removeNonTableEntries": True} if table else {"x": gaps(0), "y": gaps(1)}
    s = Steps(page, served, color=OBS("signed"), hideOutliers=True, **extra)
    drawn = SIGNED[IN_TABLE] if table else SIGNED[~NO_PLACE]
    s.check("open", _ends(drawn))
    s.box("max", 0.3, "Max typed 0.3")
    m = max(abs(float(drawn.min())), 0.3)
    s.click("center-colormap", "centeringActive", True, "Center on", [-m, m])
    s.redraw("redrawn", [-m, m])
    s.click("center-colormap", "centeringActive", False, "Center off", [drawn.min(), 0.3])
    s.done()


@pytest.mark.parametrize("which", ["min", "max"])
def test_a_limit_typed_under_center_sets_both_ends_around_0(page, served, which):
    s = Steps(page, served, color=OBS("signed"), centeringActive=True)
    m = float(np.abs(SIGNED).max())
    s.check("open", [-m, m])
    s.box(which, 0.5, f"{which.title()} typed 0.5 under Center", [-0.5, 0.5], stored=-0.5 if which == "min" else 0.5)
    got = s.click("center-colormap", "centeringActive", False, "Center off", [-0.5, 0.5])
    assert got["config"] == [-0.5, 0.5], got
    s.redraw("redrawn", [-0.5, 0.5])
    s.done()


def test_log_says_that_a_locked_min_at_0_no_longer_holds(page, served):
    s = Steps(page, served, color=OBS("depth"))
    s.box("min", 0, "Min typed 0", [0, DEPTH.max()])
    s.click("lock-range", "lockColorRange", True, "Lock on", [0, DEPTH.max()])
    got = s.click("log-color", "log", True, "Log on")
    assert got["config"][0] is None, got
    assert "Min no longer holds: it follows the data." in got["hint"], got["hint"]
    s.done()


@pytest.mark.parametrize("which", ["min", "max"])
def test_enter_on_the_number_a_box_shows_sets_that_limit(page, served, which):
    """A limit nobody set shows the end drawn; typing that very text and Enter fired no change, so nothing was set."""
    Steps(page, served, color=OBS("signed"))
    sel = f"#color-{which}-{CP}"
    shown = page.input_value(sel)
    page.click(sel)
    page.keyboard.press("ControlOrMeta+A")
    page.keyboard.type(shown)
    page.keyboard.press("Enter")
    key = f"color{which.title()}"
    until(page, "([id, k, v]) => window.PanelManager.getPanel(id).getConfig()[k] === v", [CP, key, _num(shown)])
    expect_stays(lambda: page.evaluate("([id, k]) => window.PanelManager.getPanel(id).getConfig()[k]", [CP, key]) == _num(shown),
                 "the limit stays as typed", page=page, seconds=1)

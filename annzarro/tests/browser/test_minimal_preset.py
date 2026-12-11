"""The Minimal preset: Bare with its legend.

Everything Bare hides stays hidden (axis titles, labels, lines, ticks, grid, zero lines, the margins, the scale bar); the legend
stays, and so does the colour bar of a numeric colour, which is the legend of numbers. The legend makes the room it needs itself,
so only the right margin may be more than 0. It is only a set of Plot Options (Bare's rule), so ticking Grid again draws it, and
Default undoes it. On every plot kind that has presets, in 2D and in 3D:

1. Cell Plot and Gene Plot, in 2D with a categorical colour (a legend) and a numeric colour (a colour bar), and in 3D.
2. Cell-Gene Plot, in 2D and in 3D.
3. Count Plot, a stacked bar (a legend) and a 2D histogram in 2D and in 3D.
4. Minimal is the fourth button of the presets row, after Bare.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_cell_count_3d import HIST2D  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import served, page, _plot, _sig, GENES, P, S1  # noqa: E402,F401 (the fixtures)
from annzarro.tests.browser.test_cell_gene_plot_options import (  # noqa: E402
    POP, _open, _open_options, _section, _settings, _tile)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

Z = {"type": "obs", "key": "depth", "column": ""}
NUMERIC = {"type": "obs", "key": "depth", "column": ""}
OBS = {"type": "obs", "key": "cell_type"}
CC, S = cc.CC, cc.S
CG = f'.tile[data-tile-id="{P}"] .cgene-plot'
CN = f"{S} .ccnt-plot"

# what a graph draws besides its points and legend, by selector of the plot's div (a string -> the element)
STATE = """(sel) => { const gd = document.querySelector(sel); const l = gd._fullLayout;
  const axes = l.scene ? [l.scene.xaxis, l.scene.yaxis, l.scene.zaxis] : [l.xaxis, l.yaxis].filter(Boolean);
  return { axes: axes.map((a) => ({ grid: !!a.showgrid, line: !!a.showline, zero: !!a.zeroline, labels: a.showticklabels !== false,
      ticks: !!a.ticks, title: !!(a.title && a.title.text), bg: !!a.showbackground })),
    margin: l.margin, three: !!l.scene,
    legend: !!l.showlegend && gd.querySelectorAll('.legend').length > 0, bar: gd.querySelectorAll('.colorbar').length > 0,
    scaleBar: (l.shapes || []).filter((s) => /scale/i.test(s.name || '')).length }; }"""

OFF = {"grid": False, "line": False, "zero": False, "labels": False, "ticks": False, "title": False, "bg": False}


def _assert_minimal(st, legend=True):
    for a in st["axes"]:
        assert a == OFF, st
    m = st["margin"]
    assert m["l"] == m["t"] == m["b"] == 0, st                  # nothing but the legend's room, which sits on the right
    assert st["scaleBar"] == 0, st
    if legend:
        assert st["legend"] or st["bar"], f"the legend stays: {st}"


CONFIG = "(id) => JSON.stringify(window.PanelManager.getPanel(id).getConfig())"
READY = "(s) => { const p = document.querySelector(s).closest('.cgene-panel, .ccnt-panel'); return !!p && p.dataset.state === 'ready'; }"


def _apply_preset(page, name, sel, pid):
    """Click a preset in the open pop-over, wait for the panel's config to change and for the plot to be ready, and read it."""
    page.wait_for_selector(POP)
    page.evaluate("() => document.querySelectorAll(\"[data-popover='plot-options'] details\").forEach((d) => { d.open = true; })")
    before = page.evaluate(CONFIG, pid)
    page.click(f"{POP} [data-preset='{name}']")
    until(page, "([id, was]) => JSON.stringify(window.PanelManager.getPanel(id).getConfig()) !== was", [pid, before])
    until(page, READY, sel)
    return page.evaluate(STATE, sel)


def _minimal_is_bare_with_the_legend(page, sel, pid, legend_in_state=True, bare_legendless=True):
    """Bare, then Minimal, on the plot at `sel` (its Plot Options open): the axes and margins are Bare's, the legend is back."""
    bare = _apply_preset(page, "bare", sel, pid)
    minimal = _apply_preset(page, "minimal", sel, pid)
    assert minimal["axes"] == bare["axes"], (bare, minimal)
    assert minimal["margin"]["l"] == bare["margin"]["l"] and minimal["margin"]["t"] == bare["margin"]["t"] \
        and minimal["margin"]["b"] == bare["margin"]["b"], (bare, minimal)
    assert minimal["scaleBar"] == 0, minimal
    if bare_legendless:       # the Count Plot's 2D histogram has no switch for its colour bar: Bare keeps it, and so does Minimal
        assert not (bare["legend"] or bare["bar"]), f"Bare draws no legend: {bare}"
    if legend_in_state:
        assert minimal["legend"] or minimal["bar"], f"Minimal draws the legend: {minimal}"
    return bare, minimal


def _margins_zero(sel):
    return ("(s) => { const l = document.querySelector(s)._fullLayout; return l.margin.l === 0 && l.margin.t === 0 && l.margin.b === 0; }", sel)


# ------------------------------------------------------------------ 1. Cell Plot and Gene Plot

@pytest.mark.parametrize("z", [False, True], ids=["2d", "3d"])
@pytest.mark.parametrize("which,color", [("cell-plot", "legend"), ("cell-plot", "colour-bar"), ("gene-plot", "legend")])
def test_minimal_keeps_the_legend_and_draws_no_axes(page, served, which, color, z):
    extra = {"z": Z} if z else {}
    if color == "colour-bar":
        extra["color"] = NUMERIC
    pid = _open(page, served, which, **extra)
    sel = f"#plot-container-{pid}"
    _open_options(page, pid)
    _section(page, pid, "presets")
    page.click(f"#preset-minimal-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showGrid === false", pid)
    until(page, *_margins_zero(sel))
    st = page.evaluate(STATE, sel)
    _assert_minimal(st)
    assert st["three"] is z
    s = _settings(page, pid)
    assert s["showLegend"] is True and s["showGrid"] is False and s["margins"]["l"] == 0 and "bare" not in s, s
    # the legend is the only difference from Bare
    page.click(f"#preset-bare-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showLegend === false", pid)
    # Default undoes it
    page.click(f"#preset-default-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showGrid === true", pid)


@pytest.mark.parametrize("which", ["cell-plot", "gene-plot"])
def test_ticking_grid_after_minimal_draws_the_grid(page, served, which):
    pid = _open(page, served, which)
    _open_options(page, pid)
    _section(page, pid, "presets")
    page.click(f"#preset-minimal-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showGrid === false", pid)
    _section(page, pid, "axes")
    page.check(f"#grid-toggle-{pid}")
    until(page, "(id) => { const a = document.getElementById('plot-container-' + id)._fullLayout.xaxis; return !!a.showgrid; }", pid)


# ------------------------------------------------------------------ 2. Cell-Gene Plot

def _cgene(page, served, **fields):
    from annzarro.tests.browser.test_cell_gene_panel import _url
    page.goto(_url(served, [P, S1], {P: _plot(cellAxis=OBS, sections=[{"source": S1}], **fields), S1: _sig(S1, "Markers", GENES[:4])}))
    page.wait_for_selector(f".tile[data-tile-id='{P}'] .cgene-panel[data-state='ready']", timeout=60000)


@pytest.mark.parametrize("view", ["2d", "3d"])
def test_minimal_on_the_cell_gene_plot(page, served, view):
    _cgene(page, served, **({"view": "3d"} if view == "3d" else {}))
    if view == "3d":
        until(page, "(s) => { const g = document.querySelector(s); return !!g && !!g._fullLayout && !!g._fullLayout.scene; }", CG)
    page.click(f".tile[data-tile-id='{P}'] .cgene-options-btn")
    _minimal_is_bare_with_the_legend(page, CG, P, legend_in_state=False)   # the legend column is the panel's own: its switches, below
    c = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig()", P)
    assert c["legend"].get("colorBar", True) is not False and c["legend"].get("sizeLegend", True) is not False, c["legend"]


# ------------------------------------------------------------------ 3. Count Plot

@pytest.mark.parametrize("name,config", [
    ("bar-2d", {"mode": "bar", "x": cc.CONDITION, "split": cc.CELL_TYPE}),
    ("hist2d-2d", dict(HIST2D)),
    ("hist2d-3d", dict(HIST2D, view="3d")),
], ids=["bar", "hist2d", "hist2d-3d"])
def test_minimal_on_the_count_plot(page, served, name, config):
    cc._open(page, served, {CC: {"id": CC, "title": "Count 1", "version": 1, **config}})
    cc._drawn(page, config["mode"], "c.view === '3d'" if config.get("view") else "true")
    page.click(f"{S} .ccnt-options-btn")
    _minimal_is_bare_with_the_legend(page, CN, CC, legend_in_state=name != "hist2d-3d", bare_legendless=name == "bar-2d")
    c = cc._config(page)
    assert c["look"].get("showLegend", True) is True, c["look"]


# ------------------------------------------------------------------ 4. the button

@pytest.mark.parametrize("which", ["cell-plot", "gene-plot"])
def test_minimal_is_the_fourth_preset_button_after_bare(page, served, which):
    pid = _open(page, served, which)
    _open_options(page, pid)
    _section(page, pid, "presets")
    got = page.evaluate("(p) => [...document.querySelectorAll(p + ' .az-pop-preset')].map((b) => [b.dataset.preset, b.textContent.trim()])", POP)
    assert got == [["default", "Default"], ["publication", "Publication"], ["bare", "Bare"], ["minimal", "Minimal"]], got
    assert _tile(pid)

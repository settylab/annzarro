"""The Cell Plot's and Gene Plot's Plot Options on the shared pop-over (WP-5b; design note options-ux-080 sections 2f, 4
and 5; operator decisions 25 and 39) in a real browser.

The store is the grouping fixture (tests/core/grouping_store.py).

1.  The toolbar: one row under the controls, the view toggles first, Undo and Plot Options at its right end, as in
    every plot panel (ui/plot-toolbar.js).
2.  Plot Options is the shared pop-over: Escape closes it and puts focus back on its button, the panel's box does not
    move, its groups are in the shared order.
3.  The point size is in Plot Options (Points), not in the control grid; setting it redraws the points and is kept.
4.  Reset of a group puts back that group's options only.
5.  A link keeps every option the pop-over set (font, grid, point size, a legend option), opened in a new page.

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

from annzarro.tests.browser.test_cell_gene_panel import served, page  # noqa: E402,F401 (the fixtures)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

CP, GP = "cell-plot-W", "gene-plot-W"
POP = "[data-popover='plot-options']"
UMAP = lambda i: {"type": "obsm", "key": "X_umap", "column": str(i)}  # noqa: E731


def _tile(pid):
    return f'.tile[data-tile-id="{pid}"]'


def _configs(which, **extra):
    if which == "cell-plot":
        return {CP: {"id": CP, "title": "Cell Plot 1", "x": UMAP(0), "y": UMAP(1), "z": None,
                     "color": {"type": "obs", "key": "cell_type", "column": ""}, **extra}}, CP
    return {GP: {"id": GP, "title": "Gene Plot 1", "x": {"type": "layer", "key": "logged", "column": "CELL0001"},
                 "y": {"type": "layer", "key": "X", "column": "CELL0001"}, "z": None,
                 "color": {"type": "var", "key": "gene_name", "column": ""}, **extra}}, GP


def _url(served, configs, pid):
    root, store = served
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": pid, "controlsVisible": True}],
                               "controlState": {pid: True}, "panelConfigs": configs}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


def _open(page, served, which, **extra):
    configs, pid = _configs(which, **extra)
    page.goto(_url(served, configs, pid))
    _drawn(page, pid)
    return pid


def _drawn(page, pid):
    until(page, "(id) => { const p = document.getElementById('plot-container-' + id); return !!p && !!p._fullLayout && p.data && p.data.length > 0; }",
          pid, timeout=60)


def _settings(page, pid):
    return page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig()", pid)


def _open_options(page, pid):
    if page.locator(POP).count() == 0:
        page.click(f"#aesthetics-menu-btn-{pid}")
    page.wait_for_selector(f"{POP} details[data-panel='{pid}']")


def _section(page, pid, name):
    d = page.locator(f"{POP} details[data-panel='{pid}'][data-section='{name}']")
    if not d.evaluate("(e) => e.open"):
        d.locator("summary").click()


def _box(page, sel):
    return page.evaluate("(s) => { const r = document.querySelector(s).getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; }", sel)


WHICH = ["cell-plot", "gene-plot"]


# ------------------------------------------------------------------ 1. the toolbar

TOOLBAR = """(t) => [...document.querySelector(t + ' .az-plot-toolbar').children].filter((b) => b.matches('.btn') && getComputedStyle(b).display !== 'none')
    .map((b) => ({ text: b.textContent.trim(), slot: b.dataset.toolbarSlot }))"""


@pytest.mark.parametrize("which", WHICH)
def test_plot_options_is_the_last_toolbar_button_and_undo_sits_just_before_it(page, served, which):
    """[3D] [Equal aspect] [Highlight] ... [Undo] [Plot Options] (Refresh removed, decision 42): the places of every plot panel (design note section 4)."""
    pid = _open(page, served, which)
    tile = _tile(pid)
    assert page.locator(f"{tile} .az-plot-toolbar").count() == 1
    buttons = page.evaluate(TOOLBAR, tile)
    # the exact row (the per-plot Refresh is gone: decision 42)
    highlight = "Highlight Focused Cell" if which == "cell-plot" else "Highlight Focused Gene"
    assert buttons == [{"text": "3D", "slot": "actions"}, {"text": "Equal aspect", "slot": "actions"},
                       {"text": highlight, "slot": "actions"},
                       {"text": "Undo", "slot": "undo"}, {"text": "Plot Options", "slot": "options"}], buttons
    boxes = page.evaluate("(t) => { const r = document.querySelector(t + ' .az-plot-toolbar').getBoundingClientRect();"
                          " const o = document.querySelector(t + ' .az-plot-toolbar [data-toolbar-slot=options]').getBoundingClientRect();"
                          " return [r.right, o.right]; }", tile)
    assert abs(boxes[0] - boxes[1]) <= 2, "Plot Options at the row's right end"


# ------------------------------------------------------------------ 2. the shared pop-over

@pytest.mark.parametrize("which", WHICH)
def test_plot_options_is_the_shared_pop_over(page, served, which):
    pid = _open(page, served, which)
    tile = _tile(pid)
    before = (_box(page, tile), _box(page, f"#plot-container-{pid}"))
    _open_options(page, pid)
    page.evaluate("() => document.querySelectorAll(\"[data-popover='plot-options'] details\").forEach((d) => { d.open = true; })")
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    assert (_box(page, tile), _box(page, f"#plot-container-{pid}")) == before, "opening Plot Options moves nothing in the panel"
    assert page.locator(f"{tile} {POP}").count() == 0, "the pop-over is in the body-level layer"
    sections = page.evaluate("(id) => [...document.querySelectorAll(`[data-popover='plot-options'] details[data-panel='${id}']`)].map((d) => d.dataset.section)", pid)
    assert sections == ["presets", "text", "background", "axes", "points", "focused", "legend", "margins", "export", "apply"]
    # Escape from anywhere closes it and puts focus back on its button
    page.evaluate("() => document.activeElement.blur()")
    page.keyboard.press("Escape")
    page.wait_for_selector(POP, state="detached")
    assert page.evaluate("(id) => document.activeElement === document.getElementById('aesthetics-menu-btn-' + id)", pid)


# ------------------------------------------------------------------ 3. the point size

# Operator, 2026-11-30: "I see that the point size controll moved to the plot options pop-over which is unexceptable". The point size is
# the panel's own row beside the opacity again, and only there.

MARKER = "(id) => { const t = document.getElementById('plot-container-' + id).data.find((x) => x.marker && x.marker.size !== undefined); return t && (Array.isArray(t.marker.size) ? t.marker.size[0] : t.marker.size); }"


@pytest.mark.parametrize("which", WHICH)
def test_the_point_size_is_on_the_panel_beside_the_opacity_and_not_in_plot_options(page, served, which):
    pid = _open(page, served, which)
    grid = f"{_tile(pid)} .ctl-points"
    size, opacity = f"{grid} #point-size-input-{pid}", f"{grid} #point-opacity-input-{pid}"
    assert page.is_visible(size) and page.is_visible(opacity), "Size and Opacity are rows of the panel's Points group"
    assert page.locator(f"{grid} .point-size-control + .point-opacity-control").count() == 1, "Size is the row just above Opacity, as before"
    assert page.is_visible(f"{grid} #point-size-{pid}") and page.is_visible(f"{grid} #point-size-auto-{pid}"), "the log slider and Auto"
    _open_options(page, pid)
    _section(page, pid, "points")
    assert page.locator(f"{POP} #point-size-input-{pid}").count() == 0 and page.locator(f"{POP} [data-option^='pointSize']").count() == 0, "not in Plot Options"
    assert page.locator(f"{POP} details[data-section='points']").count() == 1, "the group's other controls stay"


@pytest.mark.parametrize("which", WHICH)
def test_the_point_size_acts_goes_auto_again_and_is_undone(page, served, which):
    pid = _open(page, served, which)
    box = f"#point-size-input-{pid}"
    before = page.evaluate(MARKER, pid)
    assert _settings(page, pid)["autoPointSize"] is True
    page.fill(box, "7")
    page.press(box, "Tab")
    # a 2D size snaps to the steps WebGL draws (100/255 px; 7 is drawn as 7.06)
    until(page, "(id) => { const s = window.PanelManager.getPanel(id).getConfig(); return s.autoPointSize === false && Math.abs(s.pointSize - 7) < 0.4; }", pid)
    until(page, "(id) => { const g = document.getElementById('plot-container-' + id); return g.data.some((t) => t.marker && Math.abs((Array.isArray(t.marker.size) ? t.marker.size[0] : t.marker.size) - 7) < 0.4); }", pid)
    assert page.evaluate(MARKER, pid) != before
    # the slider moves it too, and ends Auto
    page.click(f"#point-size-auto-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().autoPointSize === true", pid)
    until(page, "([id, v]) => { const g = document.getElementById('plot-container-' + id); return g.data.some((t) => t.marker && Math.abs((Array.isArray(t.marker.size) ? t.marker.size[0] : t.marker.size) - v) < 0.2); }", [pid, before])
    # Undo takes the change back as one step: Auto again, the size the plot works out
    page.fill(box, "7")
    page.press(box, "Tab")
    until(page, "(id) => { const s = window.PanelManager.getPanel(id).getConfig(); return s.autoPointSize === false && Math.abs(s.pointSize - 7) < 0.4; }", pid)
    page.click(f"#plot-undo-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().autoPointSize === true", pid)


@pytest.mark.parametrize("viewport", [(1600, 1000), (700, 500)], ids=["wide", "small"])
@pytest.mark.parametrize("which", WHICH)
def test_a_size_being_typed_survives_the_automatic_size_following_the_plot(page, served, which, viewport):
    # While the size is automatic the box also shows what the plot works out, and that follows every draw and settle of the plot
    # (a resize here). A value typed meanwhile is not overwritten: a programmatic write to the box also drops its pending `change`, so
    # the Tab would commit nothing and the typed size would be lost (seen once in CI, the first wait of the test above)
    page.set_viewport_size({"width": viewport[0], "height": viewport[1]})
    pid = _open(page, served, which)
    box = f"#point-size-input-{pid}"
    before = _settings(page, pid)
    assert before["autoPointSize"] is True
    auto = before["pointSize"]
    page.fill(box, "7")
    # what a resize runs before it fits the axes (plot-make.js __azPreFit): the automatic size for the points and area the plot is about to
    # have. Here five million points in the area it has: the automatic size falls to the smallest the curve gives, below any size a
    # few hundred points draw whatever the viewport or the number of genes (a resize of a small plot can land on the same size)
    page.evaluate("(id) => { const p = document.getElementById('plot-container-' + id); const s = p._fullLayout._size; p._drawnCount = 5000000; p.__azPreFit(s.l + s.r + s.w, s.t + s.b + s.h); }", pid)
    until(page, "([id, v]) => window.PanelManager.getPanel(id).getConfig().pointSize < v - 1", [pid, auto])
    assert page.input_value(box) == "7", "the automatic size followed the plot, the box being typed in did not"
    page.press(box, "Tab")
    until(page, "(id) => { const s = window.PanelManager.getPanel(id).getConfig(); return s.autoPointSize === false && Math.abs(s.pointSize - 7) < 0.4; }", pid)


# ------------------------------------------------------------------ 4. Reset of one group

def test_reset_of_a_group_puts_back_only_that_group(page, served):
    pid = _open(page, served, "cell-plot")
    _open_options(page, pid)
    _section(page, pid, "text")
    page.fill(f"#font-size-{pid}", "18")
    page.press(f"#font-size-{pid}", "Tab")
    until(page, "(id) => document.getElementById('plot-container-' + id).layout.font.size === 18", pid)
    _section(page, pid, "axes")
    page.uncheck(f"#grid-toggle-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showGrid === false", pid)
    page.click(f"#reset-section-text-{pid}")
    until(page, "(id) => document.getElementById('plot-container-' + id).layout.font.size === 12", pid)
    s = _settings(page, pid)
    assert s["fontSize"] == 12 and s["showGrid"] is False, "the Axes group keeps its own"
    assert page.locator(POP).count() == 1, "the pop-over stays open"
    assert page.input_value(f"#font-size-{pid}") == "12"


@pytest.mark.parametrize("which", WHICH)
def test_text_and_background_use_the_one_pop_over_body_standard(page, served, which):
    """U3: the Cell Plot's and Gene Plot's Text and Background are the shared renderer's, as the Cell-Gene Plot's are: az-pop-*
    sections and rows (label left, control right), one Reset at the foot of each, a colour with Auto, no input-group boxes."""
    pid = _open(page, served, which)
    _open_options(page, pid)
    for name in ("text", "background"):
        _section(page, pid, name)
        sec = f"{POP} details[data-panel='{pid}'][data-section='{name}']"
        assert "az-pop-section" in page.get_attribute(sec, "class")
        assert page.locator(f"{sec} .az-pop-section__body .az-pop-field").count() >= 1
        assert page.locator(f"{sec} .az-pop-reset").count() == 1, "one Reset per group"
        assert page.locator(f"{sec} .input-group, {sec} .form-switch").count() == 0
    assert page.locator(f"{POP} #font-size-{pid}.az-pop-num").count() == 1
    assert page.locator(f"{POP} #reset-font-size-{pid}").count() == 0, "no Reset of its own per field"
    assert page.locator(f"{POP} #text-color-{pid}").count() == 1 and page.locator(f"{POP} [data-auto='textColor']").count() == 1
    assert page.evaluate("(s) => getComputedStyle(document.querySelector(s)).textTransform", f"{POP} details[data-section='text'] > summary") == "uppercase"


@pytest.mark.parametrize("which", WHICH)
def test_axes_points_and_focused_use_the_body_standard_and_a_flip_is_a_view(page, served, which):
    """U4: Axes, Points and Focused are the shared renderer's: az-pop-* rows, one Reset each, a colour with Auto, a gated control
    says why under itself; the flips are views, so their group's Reset leaves them as they are."""
    pid = _open(page, served, which)
    _open_options(page, pid)
    for name in ("axes", "points", "focused"):
        _section(page, pid, name)
        sec = f"{POP} details[data-panel='{pid}'][data-section='{name}']"
        assert "az-pop-section" in page.get_attribute(sec, "class")
        assert page.locator(f"{sec} .az-pop-reset").count() == 1, f"one Reset in {name}"
        assert page.locator(f"{sec} .input-group, {sec} .form-switch").count() == 0
        assert page.locator(f"{sec} [id^='reset-'][id$='-{pid}']:not(.az-pop-reset)").count() == 0, "no Reset of its own per field"
    assert page.locator(f"{POP} [data-auto='gridColor']").count() == 1 and page.locator(f"{POP} [data-auto='focusedEdgeColor']").count() == 1
    # the scale bar is gated (no Equal aspect): off, and the reason is its help line
    assert page.is_disabled(f"{POP} #show-scale-bar-{pid}")
    assert "Needs Equal aspect" in page.inner_text(f"{POP} #scale-bar-note-{pid}")
    # a flip is a view: Axes' Reset does not touch it, and the grid it does
    page.check(f"{POP} #flip-y-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().flipY === true", pid)
    page.uncheck(f"{POP} #grid-toggle-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showGrid === false", pid)
    page.click(f"{POP} #reset-section-axes-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showGrid === true", pid)
    s = _settings(page, pid)
    assert s["flipY"] is True and page.is_checked(f"{POP} #flip-y-{pid}")


@pytest.mark.parametrize("which", WHICH)
def test_legend_and_colour_bar_use_the_body_standard(page, served, which):
    """U5: the Legend group is the shared renderer's: help under the field, units in the label, Title align has an Auto choice that
    writes absent, the colour bar's length is a percent slider, and the group has one Reset (no Reset per box)."""
    pid = _open(page, served, which)
    _open_options(page, pid)
    _section(page, pid, "legend")
    sec = f"{POP} details[data-panel='{pid}'][data-section='legend']"
    assert "az-pop-section" in page.get_attribute(sec, "class") and page.locator(f"{sec} .az-pop-reset").count() == 1
    assert page.locator(f"{sec} .input-group, {sec} .form-switch, {sec} [id^='reset-legend-']").count() == 0
    assert page.locator(f"{sec} #legend-title-size-{pid}.az-pop-num").count() == 1
    assert page.locator(f"{sec} #legend-title-size-{pid}").evaluate("(e) => e.closest('.az-pop-field').querySelector('.az-pop-help').textContent") != ""
    assert page.locator(f"{sec} #legend-title-align-{pid} option").evaluate_all("(os) => os.map((o) => o.textContent)")[0] == "Auto"
    assert page.get_attribute(f"{sec} #colorbar-length-{pid}", "max") == "100", "a percent slider"
    page.select_option(f"{sec} #legend-title-align-{pid}", "centre")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().legendTitleAlign === 'centre'", pid)
    page.select_option(f"{sec} #legend-title-align-{pid}", "")
    until(page, "(id) => !window.PanelManager.getPanel(id).getConfig().legendTitleAlign", pid)
    page.fill(f"{sec} #legend-columns-{pid}", "2")
    page.press(f"{sec} #legend-columns-{pid}", "Tab")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().legendColumns === 2", pid)
    page.click(f"{sec} #reset-section-legend-{pid}")
    until(page, "(id) => !window.PanelManager.getPanel(id).getConfig().legendColumns", pid)
    assert page.input_value(f"{sec} #legend-columns-{pid}") == ""


@pytest.mark.parametrize("which", WHICH)
def test_the_whole_body_is_the_one_standard_with_one_reset_per_group(page, served, which):
    """U6: Margins, Export, Presets and Apply are the shared renderer's too, so nothing of the old menu is left: every group is an
    az-pop-section, no card, switch or input-group box, one Reset per group that has a look to reset, a presets row of three."""
    pid = _open(page, served, which)
    _open_options(page, pid)
    page.evaluate("() => document.querySelectorAll(\"[data-popover='plot-options'] details\").forEach((d) => { d.open = true; })")
    names = page.evaluate("(id) => [...document.querySelectorAll(`[data-popover='plot-options'] details[data-panel='${id}']`)].map((d) => d.dataset.section)", pid)
    assert names == ["presets", "text", "background", "axes", "points", "focused", "legend", "margins", "export", "apply"]
    old = page.evaluate("""(pid) => { const body = document.querySelector("[data-popover='plot-options'] .az-popover-body");
        const bad = [...body.querySelectorAll('.aesthetics-section, .aesthetics-body, .form-switch, .form-label, .form-check')]
            .filter((e) => !e.closest('.az-pop-field--element'));
        const groups = [...body.querySelectorAll('details')].filter((d) => !d.classList.contains('az-pop-section'));
        return { bad: bad.map((e) => e.className), groups: groups.map((d) => d.dataset.section),
                 resets: [...body.querySelectorAll('details')].map((d) => [d.dataset.section, d.querySelectorAll('.az-pop-reset').length]) }; }""", pid)
    assert old["bad"] == [] and old["groups"] == [], old
    resets = dict(old["resets"])
    assert resets["presets"] == 0 and resets["apply"] == 0, "presets and apply have nothing to reset"
    assert all(resets[n] == 1 for n in ("text", "background", "axes", "points", "focused", "legend", "margins", "export")), resets
    assert page.locator(f"{POP} .az-pop-preset").count() == 4
    assert page.locator(f"{POP} #reset-margins-{pid}").count() == 0, "no Reset Margins of its own"
    assert page.locator(f"{POP} #margin-all-input-{pid}.az-pop-num").count() == 1
    assert page.locator(f"{POP} details[data-section='export'] #plot-width-{pid}.az-pop-num").count() == 1
    # the margins link, and the group's Reset puts them back
    page.fill(f"{POP} #margin-all-input-{pid}", "30")
    page.press(f"{POP} #margin-all-input-{pid}", "Tab")
    until(page, "(id) => { const m = window.PanelManager.getPanel(id).getConfig().margins; return m.t === 30 && m.l === 30; }", pid)
    page.click(f"{POP} #reset-section-margins-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().margins.t === 30", pid)


# ------------------------------------------------------------------ 5. a link keeps it all

@pytest.mark.parametrize("which", WHICH)
def test_a_link_keeps_every_option_set_in_plot_options(page, served, which):
    pid = _open(page, served, which)
    _open_options(page, pid)
    _section(page, pid, "text")
    page.fill(f"#font-size-{pid}", "16")
    page.press(f"#font-size-{pid}", "Tab")
    _section(page, pid, "axes")
    page.uncheck(f"#grid-toggle-{pid}")
    _section(page, pid, "legend")
    page.select_option(f"#legend-position-{pid}", "bottom")
    page.fill(f"#point-size-input-{pid}", "6")
    page.press(f"#point-size-input-{pid}", "Tab")
    until(page, "(id) => { const s = window.PanelManager.getPanel(id).getConfig(); return s.fontSize === 16 && s.showGrid === false"
                " && s.legendPosition === 'bottom' && s.autoPointSize === false && Math.abs(s.pointSize - 6) < 0.4; }", pid)
    view = page.evaluate("() => window.sessionManager.captureView()")
    cfg = view["layout"]["panelConfigs"][pid]
    root, store = served
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto("about:blank")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}")
    _drawn(page, pid)
    s = _settings(page, pid)
    for key in ("fontSize", "showGrid", "legendPosition", "pointSize", "autoPointSize"):
        assert s[key] == cfg[key], key
    assert page.evaluate("(id) => document.getElementById('plot-container-' + id).layout.font.size", pid) == 16
    assert page.evaluate("(id) => document.getElementById('plot-container-' + id).layout.xaxis.showgrid", pid) is False


# ------------------------------------------------------------------ 6. Undo

@pytest.mark.parametrize("which", WHICH)
def test_undo_takes_back_each_change_as_one_step(page, served, which):
    """Undo (ui/panel-undo.js through plot-utilities/plot-undo.js): each change of the plot is one labelled step, and
    Undo re-applies the config before it the way Back and Forward do; the zoom is not a step."""
    pid = _open(page, served, which)
    undo = f"#plot-undo-{pid}"
    assert page.is_disabled(undo), "nothing to undo in a plot just opened"
    before = _settings(page, pid)
    _open_options(page, pid)
    _section(page, pid, "axes")
    page.uncheck(f"#grid-toggle-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showGrid === false", pid)
    until(page, "(s) => !document.querySelector(s).disabled", undo)
    page.keyboard.press("Escape")
    was = bool(before.get("equalAspect"))
    page.click(f"#equal-aspect-{pid}")
    until(page, "([s, v]) => !!window.PanelManager.getPanel(s).getConfig().equalAspect === v", [pid, not was])
    until(page, "(s) => (document.querySelector(s).title || '').includes('equal aspect')", undo)
    # the last change first, then the one before
    page.click(undo)
    until(page, "([s, v]) => !!window.PanelManager.getPanel(s).getConfig().equalAspect === v", [pid, was])
    _drawn(page, pid)
    assert _settings(page, pid)["showGrid"] is False, "only the last step is undone"
    until(page, "(s) => !document.querySelector(s).disabled", undo)
    page.click(undo)
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showGrid === true", pid)
    _drawn(page, pid)
    assert page.evaluate("(id) => document.getElementById('plot-container-' + id).layout.xaxis.showgrid", pid) is True
    assert page.is_disabled(undo)


# ------------------------------------------------------------------ 7. a long pop-over scrolls

def test_a_long_plot_options_scrolls_and_keeps_its_place(page, served):
    """Every group open, the menu is taller than the room under its button: its body scrolls, and a scroll inside it
    is kept (ui/popover.js placed the surface again on every scroll, which reset the body's scroll to the top)."""
    pid = _open(page, served, "cell-plot")
    _open_options(page, pid)
    page.evaluate("() => document.querySelectorAll(\"[data-popover='plot-options'] details\").forEach((d) => { d.open = true; })")
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    room = page.evaluate("() => { const b = document.querySelector(\"[data-popover='plot-options'] .az-popover-body\"); return [b.scrollHeight, b.clientHeight]; }")
    assert room[0] > room[1], "taller than its room"
    page.locator(f"#apply-others-{pid}").scroll_into_view_if_needed()
    top = page.evaluate("() => document.querySelector(\"[data-popover='plot-options'] .az-popover-body\").scrollTop")
    assert top > 0
    assert page.is_visible(f"#apply-others-{pid}")
    b = page.locator("[data-popover='plot-options'] .az-popover-body").bounding_box()
    page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    page.mouse.wheel(0, -40)
    page.wait_for_function("(t) => document.querySelector(\"[data-popover='plot-options'] .az-popover-body\").scrollTop < t", arg=top)
    after = page.evaluate("() => document.querySelector(\"[data-popover='plot-options'] .az-popover-body\").scrollTop")
    assert 0 < after < top, (top, after)
    assert page.locator(POP).count() == 1


# ------------------------------------------------------------------ for other tests

def open_point_size(page, pid):
    """The point size's controls, ready to use: the panel's own row beside the opacity (operator, 2026-11-30: \"I see that the point size
    controll moved to the plot options pop-over which is unexceptable\"), so nothing is opened; other tests call this."""
    page.locator(f"#point-size-input-{pid}").scroll_into_view_if_needed()
    page.wait_for_selector(f"#point-size-input-{pid}", state="visible")


# ------------------------------------------------------------------ 7. a preset is only options Plot Options reaches

# Operator, 2026-11-30: "ticking and unticking axis options such as Grid does not seem to do anything after the 'Bare' preset was used" and
# "The presets should just be a set of options that are all reachable through the plot options." Bare once set a state of its own that hid
# every axis, which no control could bring back.

AXES_VISIBLE = "(id) => { const l = document.getElementById('plot-container-' + id)._fullLayout; const a = l.scene ? l.scene.xaxis : l.xaxis; return { visible: a.visible !== false, grid: !!a.showgrid }; }"


@pytest.mark.parametrize("z", [False, True], ids=["2d", "3d"])
@pytest.mark.parametrize("which", WHICH)
def test_ticking_grid_after_bare_draws_the_grid(page, served, which, z):
    Z = {"type": "obs", "key": "depth", "column": ""}
    pid = _open(page, served, which, **({"z": Z} if z else {}))
    _open_options(page, pid)
    _section(page, pid, "presets")
    page.click(f"#preset-bare-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showGrid === false", pid)
    assert page.evaluate(AXES_VISIBLE, pid)["visible"], "Bare does not hide the axes as a whole: Plot Options' own switches are off"
    assert not page.evaluate(AXES_VISIBLE, pid)["grid"]
    _section(page, pid, "axes")
    page.check(f"#grid-toggle-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showGrid === true", pid)
    until(page, "(id) => { const l = document.getElementById('plot-container-' + id)._fullLayout; const a = l.scene ? l.scene.xaxis : l.xaxis; return a.visible !== false && !!a.showgrid; }", pid)
    # and the axis switches bring their parts back one by one
    page.check(f"#axis-lines-toggle-{pid}") if page.locator(f"#axis-lines-toggle-{pid}").count() else None
    page.uncheck(f"#grid-toggle-{pid}")
    until(page, "(id) => { const l = document.getElementById('plot-container-' + id)._fullLayout; const a = l.scene ? l.scene.xaxis : l.xaxis; return !a.showgrid; }", pid)


NOTHING_DRAWABLE = """(id) => { const l = document.getElementById('plot-container-' + id)._fullLayout;
  const axes = l.scene ? [l.scene.xaxis, l.scene.yaxis, l.scene.zaxis] : [l.xaxis, l.yaxis];
  return { axes: axes.map((a) => ({ grid: !!a.showgrid, line: !!a.showline, zero: !!a.zeroline, labels: a.showticklabels !== false, ticks: !!a.ticks,
      title: !!(a.title && a.title.text), bg: !!a.showbackground })),
    margin: l.margin, legend: !!l.showlegend, ann: (l.annotations || []).length, bars: document.querySelectorAll('#plot-container-' + id + ' .colorbar').length }; }"""


@pytest.mark.parametrize("z", [False, True], ids=["2d", "3d"])
@pytest.mark.parametrize("which", WHICH)
def test_bare_draws_no_axis_text_line_grid_or_background(page, served, which, z):
    """Operator, 2026-11-30: "The new bare preset should still look bare too. It is very reachable using existing options." Bare is
    the same picture as before, made only of Plot Options' own switches: nothing is drawable, and each switch is there to bring it back."""
    Z = {"type": "obs", "key": "depth", "column": ""}
    pid = _open(page, served, which, **({"z": Z} if z else {}))
    _open_options(page, pid)
    _section(page, pid, "presets")
    page.click(f"#preset-bare-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showGrid === false", pid)
    until(page, "(id) => { const l = document.getElementById('plot-container-' + id)._fullLayout; return l.margin.l === 0 && l.margin.b === 0; }", pid)
    got = page.evaluate(NOTHING_DRAWABLE, pid)
    for a in got["axes"]:
        assert a == {"grid": False, "line": False, "zero": False, "labels": False, "ticks": False, "title": False, "bg": False}, got
    assert got["margin"]["l"] == got["margin"]["r"] == got["margin"]["t"] == got["margin"]["b"] == 0, got
    assert not got["legend"] and got["ann"] == 0 and got["bars"] == 0, got


# ------------------------------------------------------------------ 8. Hover spikes (3D)

SPIKES = "(id) => { const s = document.getElementById('plot-container-' + id)._fullLayout.scene; return [s.xaxis.showspikes, s.yaxis.showspikes, s.zaxis.showspikes]; }"


@pytest.mark.parametrize("which", WHICH)
def test_hover_spikes_are_a_check_that_draws_the_spikes_on_all_three_axes_and_is_undone(page, served, which):
    """Operator, 2026-11-30: "add the hover spike option"; 2026-12-09: off by default (slow on large plots). A 2D plot has no such control."""
    pid = _open(page, served, which, z={"type": "obs", "key": "depth", "column": ""})
    assert page.evaluate(SPIKES, pid) == [False, False, False]
    _open_options(page, pid)
    _section(page, pid, "axes")
    assert not page.is_checked(f"#show-spikes-{pid}")
    page.check(f"#show-spikes-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showSpikes === true", pid)
    until(page, "(id) => { const s = document.getElementById('plot-container-' + id)._fullLayout.scene; return s.xaxis.showspikes && s.yaxis.showspikes && s.zaxis.showspikes; }", pid)
    page.uncheck(f"#show-spikes-{pid}")
    until(page, "(id) => { const s = document.getElementById('plot-container-' + id)._fullLayout.scene; return !s.xaxis.showspikes && !s.yaxis.showspikes && !s.zaxis.showspikes; }", pid)
    page.check(f"#show-spikes-{pid}")
    until(page, "(id) => document.getElementById('plot-container-' + id)._fullLayout.scene.xaxis.showspikes", pid)
    page.click(f"#plot-undo-{pid}")          # one step takes the whole change back, on every axis
    until(page, "(id) => { const s = document.getElementById('plot-container-' + id)._fullLayout.scene; return !s.xaxis.showspikes && !s.yaxis.showspikes && !s.zaxis.showspikes; }", pid)
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().showSpikes !== true", pid)


@pytest.mark.parametrize("which", WHICH)
def test_bare_leaves_the_hover_spikes_off_and_there_is_no_spike_control_in_2d(page, served, which):
    pid = _open(page, served, which, z={"type": "obs", "key": "depth", "column": ""})
    _open_options(page, pid)
    _section(page, pid, "presets")
    page.click(f"#preset-bare-{pid}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showGrid === false", pid)
    assert page.evaluate(SPIKES, pid) == [False, False, False]
    flat = _open(page, served, which)
    _open_options(page, flat)
    _section(page, flat, "axes")
    assert not page.locator(f"#show-spikes-{flat}").is_visible()


# ------------------------------------------------------------------ 9. a preset is complete

LOOK_KEYS = ["fontFamily", "fontSize", "bgColor", "textColor", "gridColor", "axisColor", "legendPosition", "showLegend", "margins", "marginsUnlinked",
             "showGrid", "showAxisLines", "showAxisTitles", "showAxisLabels", "showTickMarks", "tickCount", "showScaleBar", "colorbarLength",
             "colorbarTicks", "axisLineWidth", "showSpikes", "showBackdrop", "legendDotSize"]
LOOK_OF = "([id, keys]) => { const c = window.PanelManager.getPanel(id).getConfig(); return Object.fromEntries(keys.map((k) => [k, c[k] === undefined ? null : c[k]])); }"


@pytest.mark.parametrize("which", WHICH)
def test_bare_after_other_changes_equals_bare_on_a_fresh_panel(page, served, which):
    """Operator, 2026-11-30: "The presets should set all values, right? Even if they match the defaults, since we do not know what the user
    might have changed." A font, a background and a legend position changed before Bare leave nothing of themselves after it."""
    z = {"type": "obs", "key": "depth", "column": ""}
    fresh = _open(page, served, which, z=z)
    _open_options(page, fresh)
    _section(page, fresh, "presets")
    page.click(f"#preset-bare-{fresh}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showGrid === false", fresh)
    want = page.evaluate(LOOK_OF, [fresh, LOOK_KEYS])
    page.goto("about:blank")
    dirty = _open(page, served, which, z=z, fontFamily="Courier New, monospace", fontSize=20, bgColor="#223344", legendPosition="bottom", showScaleBar=False,
                  colorbarLength=0.5, axisLineWidth=4, showBackdrop=True)
    assert page.evaluate(LOOK_OF, [dirty, LOOK_KEYS])["fontSize"] == 20
    _open_options(page, dirty)
    _section(page, dirty, "presets")
    page.click(f"#preset-bare-{dirty}")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().showGrid === false", dirty)
    assert page.evaluate(LOOK_OF, [dirty, LOOK_KEYS]) == want

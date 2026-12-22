"""Plot options: folded groups, tick controls, linked margins, colour bar, scale bar, presets, copying.

Two cell plots on the 200-cell fixture: A coloured by cell type (legend) with
Equal aspect on, B coloured by total counts (colour bar). Every control is
checked by what the plot draws, not by the setting it writes, and the options
travel with the panel (saved layout, link, a config from before them).

Needs Playwright with Chromium; skipped otherwise, unless
ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import base64
import json
import os
import urllib.parse

import pytest
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import STORE, _serve  # noqa: E402
from annzarro.tests.ui_helpers import expect_late_errors, wait_for_late_errors, wait_until_settled  # noqa: E402

A, B = "cell-plot-A", "cell-plot-B"
# the shared order of Plot options (WP-5b, options-ux-080 section 4): Text after Presets, the plot's own groups after Axes
GROUPS = ["Presets", "Text", "Background", "Axes", "Points", "Focused cell", "Legend", "Margins", "Export",
          "Apply"]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc = _serve(tmp_path_factory)
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("dialog", lambda d: errors.append(f"browser dialog: {d.message}") or d.dismiss())
            yield page
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


def _cfgs(extra_a=None, extra_b=None):
    x = {"type": "obsm", "key": "X_umap", "column": "0"}
    y = {"type": "obsm", "key": "X_umap", "column": "1"}
    a = {"id": A, "x": x, "y": y, "z": None, "equalAspect": True,
         "color": {"type": "obs", "key": "cell_type", "column": ""}, **(extra_a or {})}
    b = {"id": B, "x": x, "y": y, "z": None, "color": {"type": "obs", "key": "total_counts", "column": ""},
         **(extra_b or {})}
    return {A: a, B: b}


def _link(root, cfgs=None):
    cfgs = cfgs or _cfgs()
    tiles = [{"type": "tile", "id": i, "controlsVisible": True} for i in (A, B)]
    layout = {"v": 1, "hierarchy": [{"type": "split", "direction": "horizontal",
                                      "panes": [{"percentage": 50}, {"percentage": 50}], "children": tiles}],
              "controlState": {i: True for i in (A, B)}, "panelConfigs": cfgs}
    enc = base64.urlsafe_b64encode(json.dumps({"v": 1, "subset": None, "layout": layout}).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={enc}"


GD = """(id) => document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`)"""
DRAWN = """(id) => { const gd = (%s)(id); return !!(gd && gd._fullLayout && gd.data && gd.data.some(t => t.x && t.x.length > 1)
    && gd._fullLayout.xaxis && gd._fullLayout.xaxis.range); }""" % GD


def _open(page, root, cfgs=None):
    page.goto(_link(root, cfgs))
    for pid in (A, B):
        page.wait_for_function(DRAWN, arg=pid, timeout=60000)
    wait_until_settled(page)
    expect_late_errors(page, 1.5)


def _full(page, pid, path):
    """A value of the plot's drawn layout: 'xaxis.nticks', 'margin.t', ..."""
    return page.evaluate("""([id, path]) => path.split('.').reduce((o, k) => (o == null ? o : o[k]), (%s)(id)._fullLayout)"""
                         % GD, [pid, path])


def _menu(page, pid, section=None):
    """Open the plot's menu (once) and a group of it."""
    if not page.query_selector(f"details[data-panel='{pid}']"):
        page.click(f"#aesthetics-menu-btn-{pid}")
        page.wait_for_selector(f"details[data-panel='{pid}']", state="visible")
    if section:
        d = page.query_selector(f"details[data-panel='{pid}'][data-section='{section}']")
        if not d.evaluate("e => e.open"):
            d.query_selector("summary").click()
        page.wait_for_function("(e) => e.open", arg=d)


def _close_menu(page, pid):
    page.click(f"#aesthetics-menu-btn-{pid}")
    page.wait_for_selector(f"details[data-panel='{pid}']", state="detached")


def _change(page, selector, value):
    """Type into a number or text box and leave it (the change event)."""
    page.fill(selector, str(value))
    page.press(selector, "Tab")
    page.wait_for_timeout(400)


def _settings(page, pid):
    return page.evaluate("(id) => window.PanelManager.saveLayout().panelConfigs[id]", pid)


def test_menu_is_grouped_in_folding_sections_that_stay_as_left(page, server):
    _open(page, server)
    _menu(page, A)
    titles = page.eval_on_selector_all(f"details[data-panel='{A}'] > summary", "els => els.map(e => e.textContent.trim())")
    assert titles == GROUPS
    opened = page.eval_on_selector_all(f"details[data-panel='{A}']", "els => els.filter(e => e.open).map(e => e.dataset.section)")
    assert opened == ["export"]          # a panel with no remembered state: only Export starts open
    _menu(page, A, "margins")
    _close_menu(page, A)
    _menu(page, A)
    opened = page.eval_on_selector_all(f"details[data-panel='{A}']", "els => els.filter(e => e.open).map(e => e.dataset.section)")
    assert sorted(opened) == ["export", "margins"]
    # the Not in table group lives under Points
    _menu(page, A, "points")
    assert page.is_visible(f"#not-in-table-scale-{A}")


def test_tick_marks_labels_and_count(page, server):
    _open(page, server)
    _menu(page, A, "axes")
    assert _full(page, A, "xaxis.ticks") == "outside" and _full(page, A, "xaxis.showticklabels") is True
    page.uncheck(f"#show-tick-marks-{A}")
    page.wait_for_function("(id) => (%s)(id)._fullLayout.xaxis.ticks === ''" % GD, arg=A)
    assert _full(page, A, "xaxis.showticklabels") is True          # the labels stay
    assert page.evaluate("(id) => (%s)(id).querySelectorAll('.xtick text').length > 0" % GD, A)
    page.check(f"#show-tick-marks-{A}")
    page.uncheck(f"#show-axis-labels-{A}")
    page.wait_for_function("(id) => (%s)(id)._fullLayout.xaxis.showticklabels === false" % GD, arg=A)
    assert _full(page, A, "xaxis.ticks") == "outside"              # the marks stay
    assert page.evaluate("(id) => (%s)(id).querySelectorAll('.xtick text').length" % GD, A) == 0
    page.check(f"#show-axis-labels-{A}")
    many = page.evaluate("(id) => (%s)(id).querySelectorAll('.xtick').length" % GD, A)
    _change(page, f"#tick-count-{A}", 3)
    assert _full(page, A, "xaxis.nticks") == 3 and _full(page, A, "yaxis.nticks") == 3
    few = page.evaluate("(id) => (%s)(id).querySelectorAll('.xtick').length" % GD, A)
    assert 0 < few < many, (few, many)
    _change(page, f"#tick-count-{A}", "")                          # empty: automatic again
    assert _full(page, A, "xaxis.nticks") == 0
    assert page.evaluate("(id) => (%s)(id).querySelectorAll('.xtick').length" % GD, A) == many


def test_margins_one_slider_for_all_sides_unlink_for_each(page, server):
    _open(page, server)
    _menu(page, A, "margins")
    assert not page.is_visible(f"#margin-sides-{A}")
    _change(page, f"#margin-all-input-{A}", 25)
    assert [_full(page, A, f"margin.{k}") for k in "ltrb"] == [25] * 4
    page.eval_on_selector(f"#margin-all-{A}", "e => { e.value = 40; e.dispatchEvent(new Event('input', {bubbles: true})); }")
    page.wait_for_timeout(300)
    assert [_full(page, A, f"margin.{k}") for k in "ltrb"] == [40] * 4
    page.check(f"#margins-unlink-{A}")
    assert page.is_visible(f"#margin-sides-{A}")
    assert page.is_disabled(f"#margin-all-{A}")
    _change(page, f"#margin-top-{A}", 70)
    assert _full(page, A, "margin.t") == 70 and _full(page, A, "margin.l") == 40
    cfg = _settings(page, A)
    assert cfg["marginsUnlinked"] is True and cfg["margins"]["t"] == 70 and cfg["margins"]["l"] == 40
    page.uncheck(f"#margins-unlink-{A}")                           # linked again: one value for all
    assert not page.is_visible(f"#margin-sides-{A}")
    assert len({_full(page, A, f"margin.{k}") for k in "ltrb"}) == 1


def test_colour_bar_position_length_and_ticks(page, server):
    _open(page, server)
    _menu(page, B, "legend")
    bar = """(id) => { const t = (%s)(id).data.find(t => t.marker && t.marker.colorbar); return t.marker.colorbar; }""" % GD
    assert page.evaluate(bar, B)["orientation"] == "v"
    page.select_option(f"#colorbar-position-{B}", "bottom")
    until(page, "(a) => (%s)(a[0]).data.find(t => t.marker && t.marker.colorbar).marker.colorbar.orientation === 'h'" % GD, [B])
    page.eval_on_selector(f"#colorbar-length-{B}", "e => { e.value = 50; e.dispatchEvent(new Event('input', {bubbles: true})); }")
    until(page, "(id) => (%s)(id).data.find(t => t.marker && t.marker.colorbar).marker.colorbar.len === 0.5" % GD, B)
    cbar_h = page.evaluate("(id) => (%s)(id).querySelector('.colorbar .cbfills').getBoundingClientRect().width" % GD, B)
    full_w = page.evaluate("(id) => (%s)(id)._fullLayout._size.w" % GD, B)
    assert cbar_h < 0.6 * full_w, (cbar_h, full_w)
    ticks = "(id) => (%s)(id).querySelectorAll('.colorbar .cbaxis text').length" % GD
    auto = page.evaluate(ticks, B)
    _change(page, f"#colorbar-ticks-{B}", 2)
    until(page, "(id) => (%s)(id).data.find(t => t.marker && t.marker.colorbar).marker.colorbar.nticks === 2" % GD, B)
    page.wait_for_timeout(500)
    assert 0 < page.evaluate(ticks, B) < auto, (page.evaluate(ticks, B), auto)
    # with the legend again
    page.select_option(f"#colorbar-position-{B}", "legend")
    until(page, "(id) => (%s)(id).data.find(t => t.marker && t.marker.colorbar).marker.colorbar.orientation === 'v'" % GD, B)
    # the colour bar settings are the panel's own
    assert _settings(page, A)["colorbarLength"] == 1


SB = """(id) => { const gd = (%s)(id);
    const s = (gd.layout.shapes || []).filter(s => s.name === 'az-scalebar');
    const a = (gd.layout.annotations || []).filter(a => a.name === 'az-scalebar');
    return {shapes: s.length, annotations: a.length, text: a[0] && a[0].text, x: s[0] && [s[0].x0, s[0].x1],
            drawn: gd.querySelectorAll('.shapelayer path').length}; }""" % GD


def _slide(page, selector, value):
    page.eval_on_selector(selector, "(e, v) => { e.value = v; e.dispatchEvent(new Event('input', {bubbles: true})); }", value)
    page.wait_for_timeout(400)


def test_scale_bar_round_length_size_unit_corner_and_zoom(page, server):
    _open(page, server)
    _menu(page, A, "axes")
    assert page.evaluate(SB, A)["shapes"] == 0
    assert not page.is_checked(f"#show-scale-bar-{A}")                  # off by default
    page.check(f"#show-scale-bar-{A}")
    until(page, "(id) => (%s)(id).layout.shapes && (%s)(id).layout.shapes.some(s => s.name === 'az-scalebar')" % (GD, GD), A)
    first = page.evaluate(SB, A)
    assert first["shapes"] == 1 and first["annotations"] == 1
    n = first["text"]                                                   # coordinate units, no suffix yet
    assert float(n) > 0
    # a round length: 1, 2 or 5 times a power of ten
    mant = float(f"{float(n):.6e}".split("e")[0])
    assert round(mant) in (1, 2, 5) and abs(mant - round(mant)) < 1e-9, first["text"]
    # about a fifth of the visible width
    width = page.evaluate("(id) => { const r = (%s)(id)._fullLayout.xaxis.range; return Math.abs(r[1] - r[0]); }" % GD, A)
    assert 0.5 * (width / 5) <= float(n) <= 2 * (width / 5), (n, width)
    assert abs(abs(first["x"][1] - first["x"][0]) * width - float(n)) < 1e-6       # a share of the plot area: its length in units is the label
    assert first["drawn"] >= 1
    # the size control: a larger bar, with a thicker line
    line = "(id) => (%s)(id).layout.shapes.find(s => s.name === 'az-scalebar').line.width" % GD
    w1 = page.evaluate(line, A)
    _slide(page, f"#scale-bar-size-{A}", 400)
    big = page.evaluate(SB, A)
    assert float(big["text"]) > float(n) and page.evaluate(line, A) > w1, (first, big)
    _slide(page, f"#scale-bar-size-{A}", 100)
    # the optional unit suffix
    _change(page, f"#scale-bar-unit-{A}", "µm")
    assert page.evaluate(SB, A)["text"] == f"{n} µm"
    _change(page, f"#scale-bar-unit-{A}", "")
    assert page.evaluate(SB, A)["text"] == n
    # zoomed in to a tenth, it is shorter
    page.evaluate("""async (id) => { const gd = (%s)(id); const [a, b] = gd._fullLayout.xaxis.range; const m = (a + b) / 2, w = (b - a) / 10;
        await Plotly.relayout(gd, {'xaxis.range': [m - w / 2, m + w / 2]}); }""" % GD, A)
    page.wait_for_timeout(500)
    zoomed = page.evaluate(SB, A)
    assert zoomed["shapes"] == 1 and float(zoomed["text"].split(" ")[0]) < float(n), (first, zoomed)
    # a resized panel: Equal aspect changes the x range with the width, and the bar follows it
    page.evaluate("""async (id) => { await Plotly.relayout((%s)(id), {'xaxis.autorange': true}); }""" % GD, A)
    page.wait_for_timeout(300)
    RANGE = "(id) => (%s)(id)._fullLayout.xaxis.range.slice()" % GD
    before = page.evaluate(RANGE, A)
    # The plot area changes shape and Equal aspect changes the x range with it, and the bar follows. It was 1000 px wide that did it; with the fixed
    # axis padding (design-090) the x axis binds at 1000 px as it does at 700, and widens only once the plot area is wide enough for the y axis to
    # bind (about 1.16 times as wide as high): 2200 px. The framing moved by the marker padding; the check (the range follows the plot area) is the same.
    page.set_viewport_size({"width": 2200, "height": 700})
    page.wait_for_timeout(1500)
    after = page.evaluate(RANGE, A)
    assert abs((after[1] - after[0]) - (before[1] - before[0])) > 0.05 * (before[1] - before[0]), (before, after)
    right_edge = page.evaluate("""(id) => { const gd = (%s)(id); const r = gd._fullLayout.xaxis.range; const w = Math.abs(r[1] - r[0]);
        const s = gd.layout.shapes.find(s => s.name === 'az-scalebar'); const a = gd.layout.annotations.find(a => a.name === 'az-scalebar');
        return [s.x1, 0.96, Math.abs(s.x1 - s.x0) * w, parseFloat(a.text)]; }""" % GD, A)
    assert abs(right_edge[0] - right_edge[1]) < 1e-9, right_edge                  # 4% in from the right edge of the plot area
    assert abs(right_edge[2] - right_edge[3]) < 1e-6 * max(1, right_edge[3]), right_edge   # and its length in units on the new range is its label
    # the corner
    page.evaluate("""async (id) => { await Plotly.relayout((%s)(id), {'xaxis.autorange': true}); }""" % GD, A)
    page.select_option(f"#scale-bar-corner-{A}", "top-left")
    page.wait_for_timeout(500)
    corner = page.evaluate("(id) => { const s = (%s)(id).layout.shapes.find(s => s.name === 'az-scalebar'); return [s.y0, s.x0, s.x1]; }" % GD, A)
    assert corner[0] == 0.95 and abs(corner[1] - 0.04) < 1e-9 and corner[2] < 0.5, corner     # the top left of the plot area
    # off again
    page.uncheck(f"#show-scale-bar-{A}")
    until(page, "(id) => !(%s)(id).layout.shapes || !(%s)(id).layout.shapes.some(s => s.name === 'az-scalebar')" % (GD, GD), A)
    assert page.evaluate(SB, A)["annotations"] == 0


def test_scale_bar_is_greyed_with_its_reason_without_equal_aspect(page, server):
    _open(page, server)
    _menu(page, B, "axes")
    assert page.is_disabled(f"#show-scale-bar-{B}")
    assert page.is_disabled(f"#scale-bar-size-{B}")
    assert "Equal aspect" in page.inner_text(f"#scale-bar-note-{B}")
    assert "Needs Equal aspect" in page.get_attribute(f"#show-scale-bar-{B}", "title")
    assert page.evaluate(SB, B)["shapes"] == 0


def test_turning_equal_aspect_off_switches_the_scale_bar_off_for_good(page, server):
    _open(page, server, _cfgs(extra_a={"showScaleBar": True}))
    until(page, "(id) => (%s)(id).layout.shapes && (%s)(id).layout.shapes.some(s => s.name === 'az-scalebar')" % (GD, GD), A)
    page.click(f"#equal-aspect-{A}")                                    # Equal aspect off
    until(page, "(id) => !(%s)(id).layout.shapes || !(%s)(id).layout.shapes.some(s => s.name === 'az-scalebar')" % (GD, GD), A)
    assert _settings(page, A)["showScaleBar"] is False                  # the setting itself is off
    page.click(f"#equal-aspect-{A}")                                    # back on: the bar stays off
    page.wait_for_timeout(800)
    assert _settings(page, A)["showScaleBar"] is False
    assert page.evaluate(SB, A)["shapes"] == 0
    _menu(page, A, "axes")
    assert not page.is_checked(f"#show-scale-bar-{A}") and not page.is_disabled(f"#show-scale-bar-{A}")


def test_publication_and_default_presets(page, server):
    _open(page, server, _cfgs(extra_a={"showScaleBar": True}))
    until(page, "(id) => (%s)(id).layout.shapes && (%s)(id).layout.shapes.some(s => s.name === 'az-scalebar')" % (GD, GD), A)
    base_font = _full(page, A, "font.size")
    assert _full(page, A, "xaxis.showgrid") is True
    _menu(page, A, "presets")
    page.click(f"#preset-publication-{A}")
    page.wait_for_function("(id) => (%s)(id)._fullLayout.xaxis.showgrid === false" % GD, arg=A)
    assert _full(page, A, "yaxis.showgrid") is False
    assert _full(page, A, "paper_bgcolor") == "#ffffff"
    assert _full(page, A, "font.size") > base_font
    assert _full(page, A, "xaxis.nticks") == 5 and _full(page, A, "xaxis.ticks") == "outside"
    cfg = _settings(page, A)
    assert cfg["showGrid"] is False and cfg["tickCount"] == 5
    # every preset sets every option of the look, the scale bar included (operator, 2026-11-30: "The presets should set all values, right? Even
    # if they match the defaults, since we do not know what the user might have changed"): it goes to its default, off
    assert cfg["showScaleBar"] is False
    until(page, "(id) => !(%s)(id).layout.shapes || !(%s)(id).layout.shapes.some(s => s.name === 'az-scalebar')" % (GD, GD), A)
    # the menu shows what it did
    assert not page.is_checked(f"#grid-toggle-{A}") if page.query_selector(f"#grid-toggle-{A}") else True
    page.click(f"#preset-default-{A}")
    page.wait_for_function("(id) => (%s)(id)._fullLayout.xaxis.showgrid === true" % GD, arg=A)
    assert _full(page, A, "font.size") == base_font
    assert _full(page, A, "xaxis.nticks") == 0
    until(page, "(id) => !(%s)(id).layout.shapes || !(%s)(id).layout.shapes.some(s => s.name === 'az-scalebar')" % (GD, GD), A)
    cfg = _settings(page, A)
    assert cfg["showGrid"] is True and cfg["tickCount"] is None and cfg["showScaleBar"] is False


def test_apply_to_other_panels_asks_in_the_page_and_copies_only_the_look(page, server):
    _open(page, server)
    page.evaluate("""async (id) => { const gd = (%s)(id); await Plotly.relayout(gd, {paper_bgcolor: '#ffffff'}); }""" % GD, B)
    _menu(page, A, "background")
    page.eval_on_selector(f"#plot-bg-color-{A}", "e => { e.value = '#223344'; e.dispatchEvent(new Event('input', {bubbles: true})); }")
    page.wait_for_timeout(300)
    _menu(page, A, "text")
    _change(page, f"#font-size-{A}", 18)
    _menu(page, A, "axes")
    _change(page, f"#tick-count-{A}", 4)
    assert _full(page, B, "paper_bgcolor") == "#ffffff"
    _menu(page, A, "apply")
    assert not page.is_visible(f"#apply-others-ask-{A}")
    page.click(f"#apply-others-{A}")
    assert page.is_visible(f"#apply-others-ask-{A}")                  # a question in the page, not a dialog
    assert "1 other plot" in page.inner_text(f"#apply-others-text-{A}")
    page.click(f"#apply-others-no-{A}")                               # cancel: nothing changes
    page.wait_for_timeout(300)
    assert _full(page, B, "paper_bgcolor") == "#ffffff" and _settings(page, B).get("tickCount") is None
    page.click(f"#apply-others-{A}")
    page.click(f"#apply-others-yes-{A}")
    page.wait_for_function("(id) => (%s)(id)._fullLayout.paper_bgcolor === '#223344'" % GD, arg=B)
    assert _full(page, B, "font.size") == 18 and _full(page, B, "xaxis.nticks") == 4
    assert "Applied to 1 plot" in page.inner_text(f"#apply-others-done-{A}")
    cfg_a, cfg_b = _settings(page, A), _settings(page, B)
    # the look moved, what the plot shows did not
    assert cfg_b["bgColor"] == "#223344" and cfg_b["tickCount"] == 4 and cfg_b["fontSize"] == 18
    assert cfg_b["color"]["key"] == "total_counts" and cfg_a["color"]["key"] == "cell_type"
    assert not cfg_b.get("equalAspect")
    assert cfg_b["id"] == B


def test_options_travel_with_the_panel_and_old_configs_get_defaults(page, server):
    # a config from before these options
    _open(page, server)
    old = _settings(page, A)
    for key in ("tickCount", "marginsUnlinked", "colorbarPosition", "colorbarLength", "colorbarTicks", "showScaleBar",
                "scaleBarCorner", "scaleBarSize", "scaleBarUnit"):
        assert key in old, key
    assert old["tickCount"] is None and old["marginsUnlinked"] is False and old["colorbarPosition"] == "legend"
    assert old["colorbarLength"] == 1 and old["showScaleBar"] is False and old["scaleBarUnit"] == ""
    # set several, read the saved layout, open it as a link: the plot draws them
    _menu(page, A, "axes")
    _change(page, f"#tick-count-{A}", 4)
    page.uncheck(f"#show-tick-marks-{A}")
    _slide(page, f"#scale-bar-size-{A}", 200)
    _change(page, f"#scale-bar-unit-{A}", "nm")
    page.select_option(f"#scale-bar-corner-{A}", "bottom-left")
    page.check(f"#show-scale-bar-{A}")
    _menu(page, A, "margins")
    page.check(f"#margins-unlink-{A}")
    _change(page, f"#margin-left-{A}", 33)
    layout = page.evaluate("() => window.PanelManager.saveLayout()")
    cfg = layout["panelConfigs"][A]
    assert (cfg["tickCount"], cfg["showTickMarks"], cfg["scaleBarUnit"], cfg["scaleBarCorner"], cfg["showScaleBar"],
            cfg["marginsUnlinked"], cfg["margins"]["l"]) == (4, False, "nm", "bottom-left", True, True, 33)
    page.goto("about:blank")
    page.goto(_link(server, {A: cfg, B: layout["panelConfigs"][B]}))
    for pid in (A, B):
        page.wait_for_function(DRAWN, arg=pid, timeout=60000)
    page.wait_for_timeout(1500)
    assert _full(page, A, "xaxis.nticks") == 4 and _full(page, A, "xaxis.ticks") == ""
    assert _full(page, A, "margin.l") == 33
    until(page, "(id) => (%s)(id).layout.shapes && (%s)(id).layout.shapes.some(s => s.name === 'az-scalebar')" % (GD, GD), A)
    assert page.evaluate(SB, A)["text"].endswith(" nm") and cfg["scaleBarSize"] == 2
    assert _settings(page, B)["tickCount"] is None


def test_each_panel_has_its_own_margins(page, server):
    """One plot's margins are not another's."""
    _open(page, server)
    _menu(page, A, "margins")
    _change(page, f"#margin-all-input-{A}", 15)
    assert _settings(page, A)["margins"]["t"] == 15
    assert _settings(page, B)["margins"]["t"] == 30


def test_grid_off_keeps_the_tick_labels_on_the_first_draw(page, server):
    """Tick labels follow their own switch: a plot opened with the grid off (a Publication look) shows them."""
    _open(page, server, _cfgs(extra_a={"showGrid": False}))
    assert _full(page, A, "xaxis.showgrid") is False
    assert _full(page, A, "xaxis.showticklabels") is True
    assert page.evaluate("(id) => (%s)(id).querySelectorAll('.xtick text').length > 0" % GD, A)


def _bar_vs_axis(page, pid):
    """The bar as drawn against the x range on screen: its length in coordinate units (its share of the plot area times the
    width in view; a bar in axis coordinates, as before 0.8.2, is its own length), its label, the width in view."""
    return page.evaluate("""(id) => { const gd = (%s)(id); const r = gd._fullLayout.xaxis.range; const w = Math.abs(r[1] - r[0]);
        const s = gd.layout.shapes.find(s => s.name === 'az-scalebar'); const a = gd.layout.annotations.find(a => a.name === 'az-scalebar');
        return {len: Math.abs(s.x1 - s.x0) * (s.xref === 'paper' ? w : 1), label: parseFloat(a.text), width: w, range: r.slice()}; }""" % GD, pid)


def _bar_is_true(page, pid):
    b = _bar_vs_axis(page, pid)
    assert abs(b["len"] - b["label"]) < 1e-6 * max(1, b["len"]), b            # the label is the line's length
    assert 0.5 * b["width"] / 5 <= b["len"] <= 2 * b["width"] / 5, b          # about a fifth of the width in view
    return b


def test_scale_bar_does_not_widen_the_axis_through_resizes(page, server):
    """Plotly fits an autoranged axis around shapes in axis coordinates: the bar, 4% in from the edge, widened the range
    at every fit after a resize, so a plot resized narrow and back zoomed out step by step and the bar stopped matching
    the view. In paper coordinates it takes no part in the fit: every fit comes out as it does with the bar switched off.

    The same sequence (resizes 500, 1500, 400, 1200, 400, 1500, a fit at each size and 3 more) is run with the bar on and
    with it off, and every x range must be the same to 1e-9 of its width. (A plot as such settles on one of two ranges at
    a size, about 10% apart, with or without a bar: the first fit after a resize and a repeat differ by the point-size
    padding. That is not the bar's, so the bar-off run is the baseline, not a single range.) The 0.8.0 code grew the
    range by about 2.5% per fit with the bar on ([-5.3, 5.3] to [-7.0, 7.8] over six fits). The label is always the bar's
    length. The wait is for the plot to settle (x range and bar unchanged over 10 animation frames), never for a time."""
    _open(page, server, _cfgs(extra_a={"showScaleBar": True}))
    until(page, "(id) => (%s)(id).layout.shapes && (%s)(id).layout.shapes.some(s => s.name === 'az-scalebar')" % (GD, GD), A)
    fit = """async (id) => { const gd = (%s)(id);
        await Plotly.relayout(gd, {'xaxis.autorange': true, 'yaxis.autorange': true});
        const view = () => JSON.stringify([gd._fullLayout.xaxis.range, (gd.layout.shapes || []).map(s => [s.x0, s.x1])]);
        let last = view(), same = 0;
        while (same < 10) { await new Promise(r => requestAnimationFrame(r)); const now = view(); same = now === last ? same + 1 : 0; last = now; } }""" % GD
    full = "(id) => (%s)(id)._fullLayout.xaxis.range.slice()" % GD

    def run(bar):
        ranges = []
        page.set_viewport_size({"width": 1500, "height": 1000})
        page.wait_for_function("(id) => { const gd = (%s)(id); return Math.abs(gd._fullLayout.width - gd.clientWidth) < 1; }" % GD, arg=A)
        page.evaluate(fit, A)
        for width in (500, 1500, 400, 1200, 400, 1500):
            page.set_viewport_size({"width": width, "height": 1000})
            page.wait_for_function("(id) => { const gd = (%s)(id); return Math.abs(gd._fullLayout.width - gd.clientWidth) < 1; }" % GD, arg=A)
            for _ in range(4):
                page.evaluate(fit, A)
                if bar:
                    _bar_is_true(page, A)
                ranges.append(page.evaluate(full, A))
        return ranges

    with_bar = run(True)
    _menu(page, A, "axes")
    page.uncheck(f"#show-scale-bar-{A}")
    until(page, "(id) => !(%s)(id).layout.shapes || !(%s)(id).layout.shapes.some(s => s.name === 'az-scalebar')" % (GD, GD), A)
    without = run(False)
    assert len(with_bar) == len(without) == 24
    for n, (a, b) in enumerate(zip(with_bar, without)):
        assert all(abs(x - y) < 1e-9 * abs(b[1] - b[0]) for x, y in zip(a, b)), (n, a, b)


def test_hidden_z_row_is_left_alone_and_filled_when_3d_turns_on(page, server):
    """With 3D off the z row is hidden and its setting is null: filling its selectors is a no-op, not a throw, and turning
    3D on afterwards builds the row (a source, an item list)."""
    _open(page, server)
    assert page.evaluate("""async (id) => {
        const UI = await import('/static/js/panels/plot-utilities/panel-ui-update.js');
        const { DataManager } = await import('/static/js/data-manager.js');
        const root = document.querySelector(`.tile[data-tile-id="${id}"]`);
        const structure = await DataManager.getDatasetStructure();
        UI.setupAxisSelector(root, 'z', null, 'cells', structure, { consumer: 'cell-plot', roles: ['z'], aggregate: true });
        document.dispatchEvent(new Event('annzarro:panels-changed'));
        return true; }""", A)
    toggle = f"#z-axis-toggle-{A}"
    page.click(toggle)
    page.wait_for_function("(id) => { const z = document.querySelector(`#z-axis-container-${id}`);"
                           " const c = z && z.querySelector('.axis-column-select');"
                           " return z && z.offsetParent !== null && c && c.options.length > 1 && !!z.querySelector('.axis-key-select').value; }", arg=A)
    until(page, "(id) => { const gd = (%s)(id); return gd.data.some(t => t.type === 'scatter3d'); }" % GD, A)


def test_scale_bar_is_true_in_an_export_at_another_size(page, server):
    """A full export draws the plot again at the export's size, and with Equal aspect its x range is not the one on
    screen. The bar is a share of the plot area, so it is worked out again for the export: its length in units is its label."""
    _open(page, server, _cfgs(extra_a={"showScaleBar": True}))
    until(page, "(id) => (%s)(id).layout.shapes && (%s)(id).layout.shapes.some(s => s.name === 'az-scalebar')" % (GD, GD), A)
    got = page.evaluate("""async (id) => {
        const { fullImage } = await import('/static/js/utils/plot-export.js');
        const gd = (%s)(id);
        const screen = gd._fullLayout.xaxis.range.slice();
        const hook = gd.__azExportScaleBar; let seen = null;
        gd.__azExportScaleBar = async (copy) => {
            await hook(copy);
            const r = copy._fullLayout.xaxis.range;
            const s = copy.layout.shapes.find(s => s.name === 'az-scalebar'), a = copy.layout.annotations.find(a => a.name === 'az-scalebar');
            seen = { width: Math.abs(r[1] - r[0]), units: Math.abs(s.x1 - s.x0) * Math.abs(r[1] - r[0]), label: parseFloat(a.text), xref: s.xref };
        };
        const svg = await fullImage(gd, { format: 'svg', width: 500, height: 900 });
        gd.__azExportScaleBar = hook;
        return { screen: Math.abs(screen[1] - screen[0]), seen, svg: svg.length > 0 };
    }""" % GD, A)
    seen = got["seen"]
    assert got["svg"] and seen is not None, got
    assert abs(seen["width"] - got["screen"]) > 0.05 * got["screen"], got       # the export's x range is another one
    assert seen["xref"] == "paper" and abs(seen["units"] - seen["label"]) < 1e-6 * max(1, seen["label"]), seen

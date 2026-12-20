"""A Gene Plot coloured by a statistic of one group of a Cell Grouping (SO-8b), in a real browser against the real
cell_groups route (`shape: "genes"`, SO-8a).

1.  Color > layer logged > Grouping 1 / B cell (in the item picker, under Cell groupings) sends ONE `genes` POST, and the
    colours are the mean of each gene over the B cells.
2.  Switching between statistics of the same moments (Fraction of cells, SD, mean of expressing cells) sends none; Fraction of cells
    is in the Cell-Gene Plot's units (Fraction of cells is 0 to 1).
3.  Expressed above edited in the grouping's Methods sends one, at the new threshold.
4.  A grouping whose level was renamed keeps the colour: the group is keyed by its key, the label is display.
5.  A group that is no longer one says "No longer a group" and asks for nothing.
6.  A link round trip keeps the setting and the colours.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import re
import urllib.parse

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import axis_sets, waits  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import DATA, _url, page, served  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.core import grouping_store as gstore  # noqa: E402

G, GA = "gene-plot-G", "cell-grouping-A"
C = f'.tile[data-tile-id="{G}"]'
TG = f'.tile[data-tile-id="{GA}"]'
CELL_TYPE = {"source": {"type": "obs", "key": "cell_type"}}
B_KEY = json.dumps(["c:B cell"], separators=(",", ":"))
NONE = {"type": "none", "key": "", "column": ""}
POP = "[data-popover='methods']"
B = (DATA.obs["cell_type"] == "B cell").to_numpy()


def _plot(**extra):
    cfg = {"id": G, "title": "Gene Plot 1", "x": {"type": "layer", "key": "logged", "column": "CELL0000"},
           "y": {"type": "layer", "key": "logged", "column": "CELL0001"}, "z": None, "color": NONE, "pointSize": 6,
           "pointOpacity": 1, "categoryPalette": "uns"}
    cfg.update(extra)
    return cfg


def _grouping(**extra):
    return {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [CELL_TYPE], **extra}


def _stat(**extra):
    return {"type": "group-stat", "key": GA, "column": B_KEY, "stat": "mean", "layer": "logged", "groupWas": ["B cell"], **extra}


def _open(page, served, configs, open_ids=(G, GA)):
    # not the load event: on a busy machine it waits on every script and font, and the explicit wait below is what the test needs
    page.goto(_url(served, list(open_ids), configs), wait_until="commit")
    page.wait_for_selector(f"{C} .js-plotly-plot", timeout=30000)


def _genes(page):
    return [c for c in page.calls if c.get("shape") == "genes"]


def _colours(page):
    """The colour of every gene as drawn, sorted (the plot may order its points by colour)."""
    return page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        const v = ((gd && gd.data) || []).flatMap(d => Array.from((d.marker && d.marker.color) || []));
        return v.filter(x => typeof x === 'number').sort((a, b) => a - b); }""", C)


def _wait_colours(page, n):
    until(page, """([t, n]) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        return !!gd && ((gd && gd.data) || []).flatMap(d => Array.from((d.marker && d.marker.color) || [])).filter(x => typeof x === 'number').length === n; }""",
          [C, n], timeout=60)


def _pick(page, kind, value):
    page.select_option(f'{C} select.axis-{kind}-select[data-axis="color"]', value)


def _config(page):
    return page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().color", G)


def _notice(page):
    return page.evaluate("""(t) => { const el = document.querySelector(t + ' .score-notice');
        return el ? { state: el.dataset.state, text: el.textContent.replace(/\\s+/g, ' ').trim() } : null; }""", C)


def _numbers(stat, layer="logged", threshold=0.0):
    """The statistic of every gene over the B cells, from the dataset, by NumPy (as the plot should show it)."""
    x = DATA.layer(layer)[B].astype(np.float64)
    above = x > threshold
    if stat == "mean":
        out = x.mean(axis=0)
    elif stat == "sum":
        out = x.sum(axis=0)
    elif stat == "sd":
        out = x.std(axis=0)
    elif stat == "fraction_of_cells":
        out = above.mean(axis=0)                              # Fraction of cells, as the Cell-Gene Plot has it: 0 to 1
    else:
        out = np.where(above.sum(axis=0) > 0, (x * above).sum(axis=0) / np.maximum(above.sum(axis=0), 1), 0.0)
    return np.sort(out)


def _close(got, want):
    return len(got) == len(want) and np.allclose(got, want, rtol=1e-6, atol=1e-7)


# ------------------------------------------------------------------ helpers of the row: layer, item picker, aggregation

def _entry(grouping=GA):
    """The item picker's value of a grouping: the groups of it are the row's next select."""
    return axis_sets.set_value("group-stat", grouping)


def _member(axis="color"):
    return axis_sets.sel(C, axis, "member")


def _members(page, axis="color"):
    return page.evaluate("(s) => [...document.querySelector(s).options].map(o => [o.value, o.textContent, o.disabled])", _member(axis))


def _items(page, axis="color"):
    return page.evaluate("""(s) => [...document.querySelector(s).options].map(o => [o.value, o.textContent, o.parentElement.tagName === 'OPTGROUP' ? o.parentElement.label : '', o.hidden])""",
                         axis_sets.sel(C, axis, "column"))


def _wait_stat(page, stat):
    """Wait until the colours drawn are the statistic of the genes over the B cells."""
    until(page, """([t, want]) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        const v = ((gd && gd.data) || []).flatMap(d => Array.from((d.marker && d.marker.color) || [])).filter(x => typeof x === 'number').sort((a, b) => a - b);
        return v.length === want.length && v.every((x, i) => Math.abs(x - want[i]) < 1e-6 * Math.max(1, Math.abs(want[i])) + 1e-7); }""",
          [C, _numbers(stat).tolist()], timeout=30)


def _computes_genes(request):
    body = json.loads(request.post_data or "{}")
    return "/data/cell_groups" in request.url and request.method == "POST" and body.get("shape") == "genes" and not body.get("estimate_only")


def _pick_grouping(page, axis="color", layer="logged", grouping=GA):
    """Layer source, its layer, then the grouping in the item picker: the row takes its first group (one request)."""
    page.select_option(axis_sets.sel(C, axis, "type"), "layer")
    until(page, "([s]) => document.querySelector(s).options.length > 1", [axis_sets.sel(C, axis, "key")])
    if page.input_value(axis_sets.sel(C, axis, "key")) != layer:
        page.select_option(axis_sets.sel(C, axis, "key"), layer)
    until(page, "([s, v]) => [...document.querySelector(s).options].some(o => o.value === v)", [axis_sets.sel(C, axis, "column"), _entry(grouping)])
    page.select_option(axis_sets.sel(C, axis, "column"), _entry(grouping))
    page.wait_for_selector(axis_sets.button(C, axis))


# ------------------------------------------------------------------ 1 and 2: the path, and a switch of statistic

def test_the_path_through_the_row_sends_one_request_and_a_switch_of_statistic_sends_none(page, served):
    _open(page, served, {G: _plot(), GA: _grouping()})
    until(page, "(t) => !!document.querySelector(t + ' select.axis-type-select[data-axis=\"color\"] option[value=\"layer\"]')", C)
    shown = page.evaluate("(t) => [...document.querySelectorAll(t + ' select.axis-type-select[data-axis=\"color\"] option')].map(o => o.value)", C)
    assert "group-stat" not in shown, f"a group is no source: it is picked in the item picker of a layer ({shown})"
    page.select_option(axis_sets.sel(C, "color", "type"), "layer")
    until(page, "(s) => [...document.querySelector(s).options].some(o => o.textContent === 'Grouping 1')", axis_sets.sel(C, "color", "column"))
    items = _items(page)
    groupings = [(t, g) for _, t, g, _ in items if g == "Cell groupings"]
    assert groupings == [("Grouping 1", "Cell groupings"), ("New grouping…", "Cell groupings")], "one entry per grouping, by its name (the groups are the next select), then New grouping…"
    assert not [g for _, _, g, _ in items if g == "Gene signatures"], "a Gene Plot lists cell sets only"
    assert not page.is_visible(_member()) if page.locator(_member()).count() else True
    assert not _genes(page), "nothing is asked before a grouping is chosen"
    layers = [o["v"] for o in axis_sets.layer_options(page, C, "color")]
    assert "logged" in layers and "X" in layers, layers
    page.select_option(axis_sets.sel(C, "color", "key"), "logged")
    waits.expect_stays(lambda: not _genes(page), "no grouping is chosen: nothing is asked", page=page, seconds=1.0)
    with page.expect_request(_computes_genes):
        page.select_option(axis_sets.sel(C, "color", "column"), _entry())
    # the groups of the grouping follow, in its order, all of them, with the first chosen
    until(page, "([s]) => !!document.querySelector(s) && document.querySelector(s).options.length === 7", [_member()])
    members = _members(page)
    assert members[0] == ["", "Choose a group", True] and [t for _, t, _ in members[1:]] == [n for n, _ in gstore.CELL_TYPES], members
    assert page.input_value(_member()) == B_KEY
    page.wait_for_selector(axis_sets.button(C, "color"))
    _wait_stat(page, "mean")
    assert len(_genes(page)) == 1, _genes(page)
    request = _genes(page)[0]
    assert request["group"] == ["c:B cell"] and request["layer"] == "logged" and request["thresholds"] == [0]
    assert _close(_colours(page), _numbers("mean"))
    cfg = _config(page)
    assert (cfg["type"], cfg["key"], cfg["column"], cfg["stat"], cfg["layer"], cfg["groupWas"]) == \
        ("group-stat", GA, B_KEY, "mean", "logged", ["B cell"])
    assert page.get_attribute(axis_sets.button(C, "color"), "aria-label") == "Aggregation: Mean"
    stats = axis_sets.aggregations(page, C, "color")
    assert [r["v"] for r in stats] == ["zscore_mean", "mean", "mean_vs_rest", "fraction_of_cells", "mean_expressing", "sum", "sd"], "every statistic but Cell count"
    assert [r["text"].split(" ", 1)[1] for r in stats] == ["Z-score mean", "Mean", "Mean difference vs. rest", "Fraction of cells", "Mean of expressing cells", "Sum", "SD"]
    # A5 P2b: the rest is read with the group (the universe the route sends with it): offered like the other statistics
    vs = next(r for r in stats if r["v"] == "mean_vs_rest")
    assert vs["off"] is False and vs["title"] == "", vs
    # the other statistics are the same moments: no request; Fraction of cells is 0 to 1
    for stat in ("fraction_of_cells", "sd", "mean_expressing", "sum", "mean"):
        axis_sets.choose_aggregation(page, C, "color", stat)
        until(page, "([id, s]) => window.PanelManager.getPanel(id).getConfig().color.stat === s", [G, stat])
        _wait_stat(page, stat)
    assert len(_genes(page)) == 1, "switching between statistics of the same moments sent nothing"
    assert max(_numbers("fraction_of_cells")) <= 1.0


def test_another_layer_is_another_request(page, served):
    _open(page, served, {G: _plot(color=_stat()), GA: _grouping()})
    _wait_colours(page, 40)
    assert len(_genes(page)) == 1
    with page.expect_request(_computes_genes):
        page.select_option(axis_sets.sel(C, "color", "key"), "counts")
    assert _genes(page)[1]["layer"] == "counts" and _genes(page)[1]["group"] == ["c:B cell"]
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().color.layer === 'counts'", G)
    waits.expect_stays(lambda: len(_genes(page)) == 2, "one request for the new layer", page=page, seconds=1.0)


# ------------------------------------------------------------------ 3: Expressed above

def test_expressed_above_edited_in_the_groupings_methods_sends_one_request(page, served):
    _open(page, served, {G: _plot(color=_stat(stat="fraction_of_cells")), GA: _grouping()})
    _wait_colours(page, 40)
    assert _close(_colours(page), _numbers("fraction_of_cells"))
    n = len(_genes(page))
    page.wait_for_selector(f"{TG} .cgrp-controls .cmeth__toggle", timeout=30000)
    page.click(f"{TG} .cmeth__toggle")
    page.locator(POP).wait_for(state="visible")
    box = f"{POP} [data-param='detect_above']"
    page.fill(box, "0.5")
    with page.expect_request(_computes_genes):
        page.press(box, "Enter")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().detect_above === 0.5", GA)
    until(page, """([t, want]) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        const v = ((gd && gd.data) || []).flatMap(d => Array.from((d.marker && d.marker.color) || [])).filter(x => typeof x === 'number').sort((a, b) => a - b);
        return v.length === want.length && v.every((x, i) => Math.abs(x - want[i]) < 1e-6); }""", [C, _numbers("fraction_of_cells", threshold=0.5).tolist()], timeout=60)
    new = _genes(page)[n:]
    assert len(new) == 1 and new[0]["thresholds"] == [0.5], new


# ------------------------------------------------------------------ 3b: the clip of the z-score mean

def _open_methods(page):
    page.wait_for_selector(f"{TG} .cgrp-controls .cmeth__toggle", timeout=30000)
    if not page.locator(POP).is_visible():
        page.click(f"{TG} .cmeth__toggle")
        page.locator(POP).wait_for(state="visible")


def test_the_clip_edited_in_the_groupings_methods_asks_the_z_score_again_at_the_new_clip_and_reset_restores_ten(page, served):
    _open(page, served, {G: _plot(color=_stat(stat="zscore_mean")), GA: _grouping()})
    _wait_colours(page, 40)
    first = _genes(page)[-1]
    assert first["transform"] == "zscore" and first["clip"] == 10, first
    first_colours = [c for c in _colours(page) if c == c]
    n = len(_genes(page))
    _open_methods(page)
    row = f"{POP} [data-param-row='clip']"
    assert page.locator(row).is_visible()
    assert "Used by z-score mean." in page.inner_text(row) and "cut at \u00b110" in page.inner_text(row)
    assert page.is_checked(f"{POP} .cmeth__clipbox") and page.input_value(f"{POP} [data-param='clip']") == "10"
    assert page.locator(f"{TG} .cmeth__toggle .cmeth__dot").is_hidden() and page.locator(f"{POP} .cmeth__reset").is_disabled()
    # a number: asked again at it, one undo step, the button says so
    page.fill(f"{POP} [data-param='clip']", "5")
    with page.expect_request(_computes_genes):
        page.press(f"{POP} [data-param='clip']", "Enter")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().clip === 5", GA)
    new = _genes(page)[n:]
    assert len(new) == 1 and new[0]["transform"] == "zscore" and new[0]["clip"] == 5, new
    assert "clipped at \u00b15" in page.get_attribute(f"{TG} .cmeth__toggle", "title")
    assert page.locator(f"{TG} .cmeth__toggle .cmeth__dot").is_visible()
    assert page.get_attribute(f"{TG} .cgrp-undo", "title") == "Undo: clip at \u00b15"
    # a link keeps it: the recipe saved is the recipe opened
    saved = page.evaluate("() => window.sessionManager.captureView().layout.panelConfigs")
    assert saved[GA]["clip"] == 5 and "detect_above" not in saved[GA]
    # off: asked again with no clip; the box keeps its number for when it is switched on again
    n = len(_genes(page))
    with page.expect_request(_computes_genes):
        page.uncheck(f"{POP} .cmeth__clipbox")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().clip === null", GA)
    new = _genes(page)[n:]
    assert len(new) == 1 and new[0]["transform"] == "zscore" and "clip" in new[0] and new[0]["clip"] is None, new
    assert page.input_value(f"{POP} [data-param='clip']") == "5" and page.is_disabled(f"{POP} [data-param='clip']")
    assert "Not clipped" in page.inner_text(row) and "not clipped" in page.get_attribute(f"{TG} .cmeth__toggle", "title")
    # on again: the number it had (what was asked at it is kept, so nothing is asked twice)
    page.check(f"{POP} .cmeth__clipbox")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().clip === 5", GA)
    # Reset restores 10 and removes the field; the plot is drawn at 10 again (the first reading's colours)
    page.click(f"{POP} .cmeth__reset")
    until(page, "(id) => !('clip' in window.PanelManager.getPanel(id).getConfig())", GA)
    _until_colours(page, first_colours)
    assert page.locator(f"{POP} .cmeth__reset").is_disabled()
    assert page.input_value(f"{POP} [data-param='clip']") == "10" and page.locator(f"{TG} .cmeth__toggle .cmeth__dot").is_hidden()
    # a number that is not one keeps the last valid value and says what is expected
    page.fill(f"{POP} [data-param='clip']", "zero")
    page.press(f"{POP} [data-param='clip']", "Enter")
    assert page.input_value(f"{POP} [data-param='clip']") == "10"
    assert page.inner_text(f"{row} .cmeth__error") == "Enter a number above 0."


@pytest.mark.parametrize("clip", [5, None])
def test_a_link_with_a_clip_opens_the_z_score_at_it(page, served, clip):
    _open(page, served, {G: _plot(color=_stat(stat="zscore_mean")), GA: _grouping(clip=clip)})
    _wait_colours(page, 40)
    assert [c for c in _genes(page) if c.get("transform") == "zscore"][-1]["clip"] == clip
    _open_methods(page)
    assert page.is_checked(f"{POP} .cmeth__clipbox") == (clip is not None)
    assert page.input_value(f"{POP} [data-param='clip']") == ("5" if clip else "10")
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().clip", GA) == clip


# ------------------------------------------------------------------ 4 and 5: a renamed group, a group that is gone

def test_a_renamed_level_keeps_the_colour_and_the_group_is_listed_by_its_new_name(page, served):
    renamed = {**CELL_TYPE, "labels": {"c:B cell": "B lymphocyte"}}
    _open(page, served, {G: _plot(color=_stat()), GA: _grouping(partitionings=[renamed])})
    _wait_colours(page, 40)
    assert _close(_colours(page), _numbers("mean"))
    assert _notice(page) is None, "a rename is display only: no notice"
    names = [t for _, t, _ in _members(page)]
    assert "B lymphocyte" in names and "B cell" not in names, names
    assert page.evaluate("(s) => document.querySelector(s).selectedOptions[0].textContent", _member()) == "B lymphocyte"
    assert _config(page)["column"] == B_KEY


def test_a_group_that_is_no_longer_one_says_so_and_asks_for_nothing(page, served):
    gone = _stat(column=json.dumps(["c:Ghost"], separators=(",", ":")), groupWas=["Ghost"])
    _open(page, served, {G: _plot(color=gone), GA: _grouping()})
    until(page, "(t) => { const n = document.querySelector(t + ' .score-notice'); return !!n && n.dataset.state === 'gone'; }", C, timeout=60)
    assert "no longer a group" in _notice(page)["text"].lower()
    waits.expect_stays(lambda: not _genes(page), "a group that is gone asks for nothing", page=page, seconds=1.0)


ROW = f"{TG} .cgg-row:has(.cgg-name:text-is('B cell'))"
FIELD = f"{TG} .cgg-edit input.cgg-edit__name"
LEVELS = "[data-popover='levels']"


def test_a_group_renamed_live_in_the_grouping_grid_keeps_colouring_with_the_new_name(page, served):
    _open(page, served, {G: _plot(color=_stat()), GA: _grouping()})
    _wait_colours(page, 40)
    want = _colours(page)
    asked = len(_genes(page))
    page.dblclick(f"{ROW} .cgg-name")
    page.wait_for_selector(FIELD)
    page.fill(FIELD, "B lymphocytes")
    page.keyboard.press("Enter")
    until(page, """(s) => [...document.querySelectorAll(s + ' option')].some(o => o.textContent === 'B lymphocytes')""", _member())
    names = [t for _, t, _ in _members(page)]
    assert "B cell" not in names, names
    assert page.evaluate("(s) => document.querySelector(s).selectedOptions[0].textContent", _member()) == "B lymphocytes"
    until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().color.labelFull || '').includes('B lymphocytes')", G)
    assert _config(page)["column"] == B_KEY, "the key is the group's; the name is display"
    assert _notice(page) is None
    assert _close(_colours(page), want)
    waits.expect_stays(lambda: len(_genes(page)) == asked, "a name is a label: nothing is asked", page=page, seconds=1.0)


def test_a_group_removed_live_from_the_grouping_says_it_is_no_longer_a_group(page, served):
    _open(page, served, {G: _plot(color=_stat()), GA: _grouping()})
    _wait_colours(page, 40)
    asked = len(_genes(page))
    page.click(f"{TG} .az-card[data-index='0'] .az-card__edit")
    page.wait_for_selector(LEVELS, state="visible")
    page.uncheck(f"{LEVELS} .cgrp-level[data-id='c:B cell'] input[type=checkbox]")      # B cell joins the others: no such group now
    until(page, "(t) => { const n = document.querySelector(t + ' .score-notice'); return !!n && n.dataset.state === 'gone'; }", C, timeout=60)
    assert "no longer a group" in _notice(page)["text"].lower()
    assert _config(page)["column"] == B_KEY, "the setting is kept, so Choose another is a choice"
    waits.expect_stays(lambda: len(_genes(page)) == asked, "a group that is gone asks for nothing", page=page, seconds=1.0)


def test_a_group_the_edit_takes_away_is_asked_nothing_while_the_cost_of_the_groups_is_not_known(page, served):
    """The plot asked what the edit costs at the same moment as the grouping. With the plot's answer first, it asked for a group that was gone.
    Now it asks nothing, not even the cost, before the groups of the edit are there."""
    _open(page, served, {G: _plot(color=_stat()), GA: _grouping()})
    _wait_colours(page, 40)
    asked = len(_genes(page))
    page.click(f"{TG} .az-card[data-index='0'] .az-card__edit")
    page.wait_for_selector(LEVELS, state="visible")
    held, holding, costs = [], [True], []

    def cost(request, genes):
        body = json.loads(request.post_data or "{}")
        return request.method == "POST" and bool(body.get("estimate_only")) and (body.get("shape") == "genes") is genes

    page.on("request", lambda r: costs.append(r) if "/data/cell_groups" in r.url and cost(r, True) else None)
    page.route("**/data/cell_groups*", lambda route: held.append(route) if holding[0] and cost(route.request, False) else route.continue_())
    with page.expect_request(lambda r: "/data/cell_groups" in r.url and cost(r, False)):
        page.uncheck(f"{LEVELS} .cgrp-level[data-id='c:B cell'] input[type=checkbox]")
    waits.expect_stays(lambda: len(_genes(page)) == asked and not costs, "the groups of the edit are not known yet", page=page, seconds=0.5)
    assert held, "the grouping asked what the edit costs"
    holding[0] = False
    for route in held:
        route.continue_()
    until(page, "(t) => { const n = document.querySelector(t + ' .score-notice'); return !!n && n.dataset.state === 'gone'; }", C, timeout=60)
    assert len(_genes(page)) == asked and not costs, "a group that is gone asks for nothing"


COLUMN = 'select.axis-column-select[data-axis="color"]'


def _many(page, served, **grouping):
    many = {"source": {"type": "obs", "key": "many"}}
    _open(page, served, {G: _plot(), GA: _grouping(partitionings=[many], **grouping)})
    until(page, "(t) => !!document.querySelector(t + ' select.axis-type-select[data-axis=\"color\"] option[value=\"layer\"]')", C)
    _pick_grouping(page)
    until(page, "([s]) => !!document.querySelector(s) && document.querySelector(s).options.length > 1000", [_member()])


def test_a_grouping_of_many_groups_lists_every_group_in_a_native_select_and_has_no_filter_field(page, served):
    _many(page, served)
    select = _member()
    assert page.is_visible(select) and page.is_enabled(select), "the groups are a select like every other"
    assert page.evaluate("(s) => { const e = document.querySelector(s); return e.tagName === 'SELECT' && e.className.includes('form-select-sm') && e.tabIndex >= 0; }", select)
    options = _members(page)
    assert [t for v, t, _ in options if v] == [f"m{i:04d}" for i in range(1200)], "all 1,200 groups, in the grouping's order, with no typing"
    assert page.locator(f"{C} input.group-filter, {C} .axis-selector input[type=search]").count() == 0, "no filter field in any axis row"
    # choosing one is a native choice: one request for that group
    with page.expect_request(_computes_genes) as asked:
        page.select_option(select, json.dumps(["c:m0007"], separators=(",", ":")))
    assert json.loads(asked.value.post_data)["group"] == ["c:m0007"]
    assert _config(page)["column"] == json.dumps(["c:m0007"], separators=(",", ":"))
    assert page.evaluate("(s) => document.querySelector(s).selectedOptions[0].textContent", select) == "m0007"
    assert len(_members(page)) == 1201


def test_new_grouping_in_the_gene_plots_list_opens_an_empty_grouping_beside_it_with_the_focus_and_a_strip(page, served):
    _open(page, served, {G: _plot(), GA: _grouping()})
    until(page, "(t) => !!document.querySelector(t + ' select.axis-type-select[data-axis=\"color\"] option[value=\"layer\"]')", C)
    page.select_option(axis_sets.sel(C, "color", "type"), "layer")
    sel = axis_sets.sel(C, "color", "column")
    until(page, "(s) => [...document.querySelector(s).options].some(o => o.textContent === 'New grouping…')", sel)
    known = page.evaluate("() => window.PanelManager.getAllPanels().filter(p => p.getType() === 'cell-grouping').map(p => p.getId())")
    page.select_option(sel, label="New grouping…")
    until(page, "(n) => window.PanelManager.getAllPanels().filter(p => p.getType() === 'cell-grouping').length > n", len(known))
    made = page.evaluate("""(known) => window.PanelManager.getAllPanels().filter(p => p.getType() === 'cell-grouping' && !known.includes(p.getId())).map(p => p.getId())[0]""", known)
    until(page, "([id]) => { const a = document.activeElement; const t = a && a.closest ? a.closest('.tile') : null; return !!t && t.dataset.tileId === id && /Add factor/.test(a.textContent); }", [made])
    until(page, "(t) => !!document.querySelector(t + ' .az-made-strip')", C)
    assert page.inner_text(f"{C} .az-made-strip").startswith("Made an empty Cell Grouping. Add a factor to it to see groups here.")


def test_a_group_with_a_custom_name_is_listed_by_it_and_a_renamed_grouping_by_its_new_name(page, served):
    _many(page, served, groupOverrides=[{"name": "m0100", "label": "Zeta cluster"}])
    names = [t for _, t, _ in _members(page)]
    assert "Zeta cluster" in names and "m0100" not in names, "the select lists the displayed name"
    page.evaluate("(id) => window.PanelManager.getPanel(id).setTitle('Many')", GA)
    until(page, "(s) => [...document.querySelector(s).options].some(o => o.textContent === 'Many')", axis_sets.sel(C, "color", "column"))
    items = [t for _, t, g, _ in _items(page) if g == "Cell groupings"]
    assert items == ["Many", "New grouping…"], items


def test_switching_the_grouping_keeps_the_group_of_the_same_name_or_takes_the_first_with_one_request(page, served):
    # Grouping 2 is the cell types without Platelet: another key, so another request, and no group called Platelet
    other = {"id": "cell-grouping-B", "title": "Grouping 2", "version": 1, "partitionings": [{**CELL_TYPE, "levels": ["c:B cell", "c:T cell", "c:NK cell"], "rest": "exclude"}]}
    t_cell = json.dumps(["c:T cell"], separators=(",", ":"))
    platelet = json.dumps(["c:Platelet"], separators=(",", ":"))
    _open(page, served, {G: _plot(color=_stat(column=t_cell, groupWas=["T cell"])), GA: _grouping(), "cell-grouping-B": other})
    page.wait_for_selector(_member(), timeout=30000)
    until(page, "([s, v]) => [...document.querySelector(s).options].some(o => o.value === v)", [axis_sets.sel(C, "color", "column"), _entry("cell-grouping-B")])
    # the groups of Grouping 2 are known (it is asked for when listed): a grouping picked before they are shows no group yet
    until(page, """async () => { const R = await import('/static/js/utils/source-registry.js');
        const m = R.getSource('group-stat').aggregate.members({ type: 'group-stat', key: 'cell-grouping-B', column: '' });
        return !!m && m.options.length > 1; }""")
    _wait_colours(page, 40)              # the first draw has asked and landed: its request is not counted as the switch's
    n = len(_genes(page))
    assert n == 1, "the plot's own first request"
    with page.expect_request(_computes_genes) as asked:
        page.select_option(axis_sets.sel(C, "color", "column"), _entry("cell-grouping-B"))
    assert json.loads(asked.value.post_data)["group"] == ["c:T cell"], "T cell is a group of both: it is kept"
    assert page.input_value(_member()) == t_cell and _config(page)["key"] == "cell-grouping-B"
    waits.expect_stays(lambda: len(_genes(page)) == n + 1, "one request for the switch, and the plot redraws once", page=page, seconds=1.0)
    # a group the other grouping lacks: the first group of it
    page.select_option(axis_sets.sel(C, "color", "column"), _entry())
    page.select_option(_member(), platelet)
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().color.column === '[\"c:Platelet\"]'", G)
    with page.expect_request(_computes_genes) as asked:
        page.select_option(axis_sets.sel(C, "color", "column"), _entry("cell-grouping-B"))
    assert json.loads(asked.value.post_data)["group"] == ["c:B cell"], "Platelet is not in Grouping 2: its first group"
    assert page.input_value(_member()) == B_KEY


def test_the_columns_of_a_grouping_row_a_plain_row_and_a_row_with_a_lock_keep_their_edges(page, served):
    _open(page, served, {G: _plot(x=_stat(), y={"type": "layer", "key": "logged", "column": "CELL0003"}, color=_stat(stat="sd")), GA: _grouping()})
    page.wait_for_selector(axis_sets.button(C, "x"), timeout=30000)
    edges = page.evaluate("""(t) => Object.fromEntries(['x', 'y', 'color'].map((a) => {
        const row = document.querySelector(t + ` select.axis-type-select[data-axis="${a}"]`).closest('.axis-selector');
        const left = (s) => { const e = row.querySelector(s); return e ? Math.round(e.getBoundingClientRect().left) : null; };
        const right = (s) => { const e = row.querySelector(s); return e ? Math.round(e.getBoundingClientRect().right) : null; };
        const last = [...row.children].filter((e) => e.offsetParent !== null).pop();
        return [a, { type: left('.axis-type-select'), key: left('.axis-key-select'), item: left('.axis-column-select'), member: left('.axis-member-select'),
                     itemRight: right('.axis-column-select'), memberRight: right('.axis-member-select'), rowRight: Math.round(row.getBoundingClientRect().right),
                     button: Math.round(last.getBoundingClientRect().left) }];
    }))""", C)
    assert len({e["type"] for e in edges.values()}) == 1 and len({e["key"] for e in edges.values()}) == 1 and len({e["item"] for e in edges.values()}) == 1, edges
    assert edges["x"]["member"] and edges["color"]["member"] and edges["y"]["member"] is None, "only a grouping's row has the group select"
    # the item column and the group select share the width the item column has on a plain row
    assert abs(edges["x"]["memberRight"] - edges["y"]["itemRight"]) <= 2, edges
    assert edges["x"]["memberRight"] - edges["x"]["item"] == edges["y"]["itemRight"] - edges["y"]["item"] or abs((edges["x"]["memberRight"] - edges["x"]["item"]) - (edges["y"]["itemRight"] - edges["y"]["item"])) <= 2, edges
    # the aggregation button of a grouping's row and the lock of a plain row are in the same place
    assert abs(edges["x"]["button"] - edges["y"]["button"]) <= 2 and abs(edges["color"]["button"] - edges["x"]["button"]) <= 2, edges


# ------------------------------------------------------------------ every axis

def _same_set(got, want):
    """The distinct values drawn equal the statistic of the genes (a point may be drawn twice, as the focused one)."""
    return np.allclose(np.unique(np.round(got, 6)), np.unique(np.round(want, 6)), rtol=1e-6, atol=1e-6)


def _axis_values(page, axis):
    return page.evaluate("""([t, axis]) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        const v = ((gd && gd.data) || []).flatMap(d => Array.from(d[axis] || [])).filter(x => typeof x === 'number');
        return v; }""", [C, axis])


def _wait_axis(page, axis, want):
    """Wait until the axis draws the distinct values `want` (the statistic of the genes)."""
    until(page, """([t, axis, want]) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        const v = [...new Set((gd && gd.data || []).flatMap(d => Array.from(d[axis] || [])).filter(x => typeof x === 'number').map(x => Math.round(x * 1e6) / 1e6))].sort((a, b) => a - b);
        const w = [...new Set(want.map(x => Math.round(x * 1e6) / 1e6))].sort((a, b) => a - b);
        return v.length === w.length && v.every((x, i) => Math.abs(x - w[i]) < 2e-6); }""", [C, axis, [float(x) for x in want]], timeout=60)


def test_x_and_y_take_a_group_statistic_and_two_axes_on_one_group_share_one_request(page, served):
    stat_x = _stat(stat="mean")
    stat_y = _stat(stat="sd")                     # another statistic of the same moments
    _open(page, served, {G: _plot(x=stat_x, y=stat_y), GA: _grouping()})
    until(page, "([t]) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && ((gd && gd.data) || []).some(d => (d.x || []).filter(v => typeof v === 'number').length === 40); }", [C], timeout=60)
    xs, ys = _axis_values(page, "x"), _axis_values(page, "y")
    want_x, want_y = DATA.logged[B].astype(np.float64).mean(axis=0), DATA.logged[B].astype(np.float64).std(axis=0)
    assert _same_set(xs, want_x) and _same_set(ys, want_y)
    assert len(_genes(page)) == 1, f"the moments are shared by the two axes: {_genes(page)}"
    cfg = page.evaluate("(id) => { const c = window.PanelManager.getPanel(id).getConfig(); return [c.x, c.y]; }", G)
    assert [c["stat"] for c in cfg] == ["mean", "sd"] and all(c["type"] == "group-stat" for c in cfg), "each axis has its own setting"


def test_an_axis_is_chosen_in_its_own_row_and_survives_a_link(page, served):
    _open(page, served, {G: _plot(), GA: _grouping()})
    until(page, "(t) => !!document.querySelector(t + ' select.axis-type-select[data-axis=\"x\"] option[value=\"layer\"]')", C)
    page.select_option(axis_sets.sel(C, "x", "type"), "layer")
    until(page, "([s, v]) => [...document.querySelector(s).options].some(o => o.value === v)", [axis_sets.sel(C, "x", "column"), _entry()])
    page.select_option(axis_sets.sel(C, "x", "key"), "logged")
    until(page, "([s, v]) => [...document.querySelector(s).options].some(o => o.value === v)", [axis_sets.sel(C, "x", "column"), _entry()])
    with page.expect_request(_computes_genes):
        page.select_option(axis_sets.sel(C, "x", "column"), _entry())
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().x.type === 'group-stat'", G)
    _wait_axis(page, "x", DATA.logged[B].astype(np.float64).mean(axis=0))
    root, store = served
    payload = page.evaluate("""async () => { const { encodeViewPayload } = await import('/static/js/utils/deeplink.js');
        return await encodeViewPayload(window.sessionManager.captureView()); }""")
    cfg = page.evaluate("() => window.sessionManager.captureView()")["layout"]["panelConfigs"][G]["x"]
    assert (cfg["type"], cfg["key"], cfg["column"], cfg["stat"], cfg["layer"]) == ("group-stat", GA, B_KEY, "mean", "logged")
    page.goto("about:blank")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={payload}")
    page.wait_for_selector(f"{C} .js-plotly-plot", timeout=30000)
    _wait_axis(page, "x", DATA.logged[B].astype(np.float64).mean(axis=0))
    assert page.input_value(axis_sets.sel(C, "x", "type")) == "layer" and page.input_value(axis_sets.sel(C, "x", "key")) == "logged"


def test_three_aggregated_axes_are_three_one_line_rows_and_leaving_the_layer_clears_the_set(page, served):
    _open(page, served, {G: _plot(x=_stat(), y=_stat(stat="sd"), color=_stat(stat="fraction_of_cells")), GA: _grouping()})
    for axis in ("x", "y", "color"):
        page.wait_for_selector(axis_sets.button(C, axis), timeout=30000)
    boxes = page.evaluate("""(t) => ['x', 'y', 'color'].map((a) => { const row = document.querySelector(t + ` select.axis-type-select[data-axis="${a}"]`).closest('.axis-selector');
        const one = row.querySelector('.axis-type-select').getBoundingClientRect().height;
        return { axis: a, height: Math.round(row.getBoundingClientRect().height), select: Math.round(one),
                 extra: row.querySelectorAll('.axis-layer-select, .axis-stat-select').length }; })""", C)
    for b in boxes:
        assert b["extra"] == 0 and b["height"] <= b["select"] + 6, f"one line per axis: {b}"
    # each axis says its own aggregation, so the rows can be told apart
    assert [page.get_attribute(axis_sets.button(C, a), "aria-label") for a in ("x", "y", "color")] == \
        ["Aggregation: Mean", "Aggregation: SD", "Aggregation: Fraction of cells"]
    # leaving the layer source clears the set completely: no stale statistic or group, and the axis is a plain one
    page.select_option(axis_sets.sel(C, "y", "type"), "var")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().y.type === 'var'", G)
    left = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().y", G)
    assert not [f for f in ("stat", "groupWas", "layer", "label", "labelFull", "follow") if f in left], left
    assert not page.is_visible(axis_sets.button(C, "y"))


# ------------------------------------------------------------------ 6: a link

def test_a_link_round_trip_keeps_the_setting_and_the_colours(page, served):
    _open(page, served, {G: _plot(color=_stat(stat="sd")), GA: _grouping()})
    _wait_colours(page, 40)
    want = _colours(page)
    root, store = served
    payload = page.evaluate("""async () => { const { encodeViewPayload } = await import('/static/js/utils/deeplink.js');
        return await encodeViewPayload(window.sessionManager.captureView()); }""")
    view = page.evaluate("() => window.sessionManager.captureView()")
    cfg = view["layout"]["panelConfigs"][G]["color"]
    assert (cfg["type"], cfg["key"], cfg["column"], cfg["stat"], cfg["layer"], cfg["groupWas"]) == \
        ("group-stat", GA, B_KEY, "sd", "logged", ["B cell"])
    page.goto("about:blank")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={payload}")
    page.wait_for_selector(f"{C} .js-plotly-plot", timeout=30000)
    _wait_colours(page, 40)
    assert _close(_colours(page), want)


SHOTS = os.environ.get("ANNZARRO_SHOTS")


@pytest.mark.skipif(not SHOTS, reason="screenshots only when ANNZARRO_SHOTS names a directory")
def test_screenshots_of_a_grouping_row_above_a_plain_row(page, served):
    """X on grouping > group (type, layer, grouping, group, x with a bar) above a plain Y row."""
    _open(page, served, {G: _plot(x=_stat(), y={"type": "layer", "key": "logged", "column": "CELL0003"}), GA: _grouping()}, open_ids=(G,))
    page.wait_for_selector(axis_sets.button(C, "x"), timeout=30000)
    os.makedirs(SHOTS, exist_ok=True)
    for theme in ("light", "dark"):
        page.evaluate("(t) => { document.documentElement.setAttribute('data-theme', t); document.documentElement.setAttribute('data-bs-theme', t); }", theme)
        box = page.locator(f"{C} .plot-controls").bounding_box()
        page.screenshot(path=os.path.join(SHOTS, f"agg-d-gene-grouping-group-above-plain-{theme}.png"), clip={**box, "height": 150})


# ------------------------------------------------------------------ G1a: z-score mean of a group

def _zmeans():
    """The mean of each gene's clipped z-score (over ALL cells) over the B cells, by NumPy; genes with no spread have none."""
    x = DATA.logged.astype(np.float64)
    sd = x.std(axis=0)
    ok = sd > 0
    z = np.clip((x[:, ok] - x[:, ok].mean(axis=0)) / sd[ok], -10, 10)
    return np.sort(z[B].mean(axis=0))


def test_zscore_mean_on_csc_equals_cell_gene_row(page, served):
    """On a CSC store the Gene Plot offers z-score mean of a group: one `genes` request with the transform, and every
    gene's colour is the number the Cell-Gene Plot's gene row shows (the mean of its clipped z-score over all cells)."""
    _open(page, served, {G: _plot(color=_stat()), GA: _grouping()})
    _wait_colours(page, 40)
    axis_sets.until_methods(page, G, "color", "(o) => o.some((e) => e.value === 'zscore_mean' && !e.disabled)")
    with page.expect_request(_computes_genes):
        axis_sets.choose_aggregation(page, C, "color", "zscore_mean")
    want = _zmeans()
    until(page, """([t, want]) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        const v = ((gd && gd.data) || []).flatMap(d => Array.from((d.marker && d.marker.color) || [])).filter(x => typeof x === 'number' && x === x).sort((a, b) => a - b);
        return v.length === want.length && v.every((x, i) => Math.abs(x - want[i]) < 1e-6 * Math.max(1, Math.abs(want[i])) + 1e-7); }""",
          [C, want.tolist()], timeout=30)
    request = _genes(page)[-1]
    assert request["transform"] == "zscore" and request["clip"] == 10 and request["layer"] == "logged", request
    # back to the mean reads the moments already held: no request, and the colours are the mean's again
    axis_sets.choose_aggregation(page, C, "color", "mean")
    _wait_stat(page, "mean")
    assert len(_genes(page)) == 2 and "transform" not in _genes(page)[0]


@pytest.fixture(scope="module")
def served_csr(tmp_path_factory):
    from annzarro.tests.browser import test_focus_outside_subset as focus
    from annzarro.tests.browser.test_names_dataset_scope import _serve
    from annzarro.tests.core import grouping_store as gstore
    original = focus._make_store
    focus._make_store = lambda path: (gstore.make_store(str(path), "csr", "zarr", data=DATA), str(path))[1]
    try:
        proc, root, store = _serve(tmp_path_factory)
    finally:
        focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


def test_zscore_mean_on_csr_equals_cell_gene_row(page, served_csr):
    """On a CSR store the same z-score mean is offered (G1b): the server sums the layer once into its moments file (the
    first request is asked first when it is long; this layer is tiny, so it runs), and every gene's colour is the number
    the Cell-Gene Plot's gene row shows."""
    from annzarro.tests.core.moments_helpers import settle
    settle(served_csr[1])                                                  # written long ago: its chunks are summed at once
    _open(page, served_csr, {G: _plot(color=_stat()), GA: _grouping()})
    _wait_colours(page, 40)
    axis_sets.until_methods(page, G, "color", "(o) => o.some((e) => e.value === 'zscore_mean' && !e.disabled)")
    with page.expect_request(_computes_genes):
        axis_sets.choose_aggregation(page, C, "color", "zscore_mean")
    want = _zmeans()
    until(page, """([t, want]) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        const v = ((gd && gd.data) || []).flatMap(d => Array.from((d.marker && d.marker.color) || [])).filter(x => typeof x === 'number' && x === x).sort((a, b) => a - b);
        return v.length === want.length && v.every((x, i) => Math.abs(x - want[i]) < 1e-6 * Math.max(1, Math.abs(want[i])) + 1e-7); }""",
          [C, want.tolist()], timeout=30)
    assert _genes(page)[-1]["transform"] == "zscore"


# ------------------------------------------------------------------ G1d: the words of the reference of a z-score mean

@pytest.fixture
def served_csr_ask(tmp_path_factory):
    """A CSR store on a server that asks before every computation (``ask_first_s`` 0), so the question of the reference pass
    is on screen; one server for each test, for the reference file it makes is the test's own."""
    from annzarro.tests.browser import test_focus_outside_subset as focus
    from annzarro.tests.browser.test_names_dataset_scope import _serve
    from annzarro.tests.core import grouping_store as gstore
    from annzarro.tests.core.moments_helpers import settle
    original = focus._make_store
    focus._make_store = lambda path: (gstore.make_store(str(path), "csr", "zarr", data=DATA), str(path))[1]
    try:
        proc, root, store = _serve(tmp_path_factory, config="limits:\n  ask_first_s: 0\n  live_update_s: 0\n")
    finally:
        focus._make_store = original
    settle(store)
    yield root, store
    proc.terminate()
    proc.wait(10)


def _act(page, action):
    page.click(f"{C} .score-notice [data-ps-action='{action}']")


def _until_notice(page, state):
    until(page, """([t, state]) => { const el = document.querySelector(t + ' .score-notice'); return !!el && el.dataset.state === state; }""", [C, state], timeout=60)
    return _notice(page)


def _strip_tag(page, kind="score"):
    return page.evaluate("""([t, kind]) => { const el = document.querySelector(t + ' .ps-tag[data-tag="' + kind + '"]'); return el ? el.textContent.replace(/\\s+/g, ' ').trim() : null; }""", [C, kind])


def _open_z(page, served):
    _open(page, served, {G: _plot(color=_stat(stat="zscore_mean")), GA: _grouping()})


def _question_of_the_reference(page):
    """The grouping asks first too on this server (every computation does): answer it, and return the question of the z-score."""
    until(page, """(t) => { const el = document.querySelector(t + ' .score-notice'); return !!el && el.dataset.state === 'awaiting'; }""", C, timeout=60)
    if "Grouping 1" in _notice(page)["text"]:
        _act(page, "score-compute")
        until(page, """(t) => { const el = document.querySelector(t + ' .score-notice'); return !!el && el.dataset.state === 'awaiting' && !el.textContent.includes("'Grouping 1' will take"); }""", C, timeout=60)
    return _notice(page)


def test_the_first_z_score_asks_first_with_the_pass_over_the_layer_in_words_and_then_draws(page, served_csr_ask):
    _open_z(page, served_csr_ask)
    said = _question_of_the_reference(page)
    assert re.search(r"Z-score mean scales each gene by its mean and SD over all cells\. Computing them for 'logged' takes about \d+ seconds?, once; they are kept for later plots\.", said["text"]), said
    assert not _genes(page), "nothing was computed before the question was answered"
    _act(page, "score-compute")
    _wait_colours(page, 40)
    assert _genes(page)[-1]["transform"] == "zscore"
    assert _notice(page) is None, "the plot is not covered once it is drawn"
    assert _strip_tag(page) is None, "a first build says nothing more: it is what was asked"
    assert _close([c for c in _colours(page) if c == c], _zmeans().tolist()), "the colours are the z-score mean (a gene with no spread has none)"


def _another_group(page):
    """Choose the group after the one the plot has (one request)."""
    members = [m for m in _members(page) if not m[2]]
    other = next(v for v, _, _ in members if v != _config(page).get("column"))
    page.select_option(_member(), other)
    return other


def test_a_chunk_rewritten_in_place_is_asked_first_then_said_in_the_strip_and_the_plot_stays_drawn(page, served_csr_ask):
    from annzarro.tests.core.moments_helpers import age_recent, overwrite_a_chunk
    _open_z(page, served_csr_ask)
    _question_of_the_reference(page)
    _act(page, "score-compute")
    _wait_colours(page, 40)
    k, _, _ = overwrite_a_chunk(served_csr_ask[1], "csr", 1, layer="logged")
    age_recent(served_csr_ask[1], 400)
    _another_group(page)
    said = _until_notice(page, "awaiting")
    assert re.search(r"'logged' has changed on disk\. Each gene's mean and SD over all cells are updated first \(about \d+ seconds?\)\.", said["text"]), said
    assert "chunk" not in said["text"] and "parts" not in said["text"], "the awaiting notice carries no count"
    _act(page, "score-compute")
    until(page, """(t) => { const el = document.querySelector(t + ' .ps-tag[data-tag="score"]'); return !!el && el.textContent.includes('Data changed'); }""", C, timeout=60)
    assert _notice(page) is None, "a status line, not a card over the plot"
    _wait_colours(page, 40)
    tag = page.evaluate("(t) => document.querySelector(t + ' .ps-tag[data-tag=\"score\"]').title", C)
    assert re.search(r"1 of \d+ chunk groups of 'logged' was read again\.", tag), tag


def test_a_layer_being_written_says_so_and_the_plot_draws_by_itself_when_writing_has_stopped(page, served_csr_ask):
    """A5 P0: the sentence promises a redraw, so the page asks again by itself: no Retry button, and no click after the write."""
    from annzarro.tests.core.moments_helpers import age_recent, overwrite_a_chunk
    _open_z(page, served_csr_ask)
    _question_of_the_reference(page)
    _act(page, "score-compute")
    _wait_colours(page, 40)
    overwrite_a_chunk(served_csr_ask[1], "csr", 1, layer="logged")               # written just now: not settled
    _another_group(page)
    _until_notice(page, "awaiting")
    _act(page, "score-compute")
    said = _until_notice(page, "changing")
    assert said["text"].startswith("'logged' is being written to. Z-score mean is drawn when writing has stopped.")
    assert page.locator(f"{C} .score-notice [data-ps-action]").count() == 0, "no button while the page asks again by itself"
    age_recent(served_csr_ask[1], 400)                                            # writing has stopped
    until(page, """(t) => { const el = document.querySelector(t + ' .score-notice'); return !el || el.dataset.state === 'awaiting'; }""", C, timeout=60)
    if _notice(page):
        _act(page, "score-compute")                                               # the update of the changed layer is asked first
    _wait_colours(page, 40)
    assert _notice(page) is None


# ------------------------------------------------------------------ F0: the header Refresh asks for the statistics again

@pytest.fixture
def served_csr_own(tmp_path_factory):
    """A CSR store on a server of its own: a test rewrites its chunks."""
    from annzarro.tests.browser import test_focus_outside_subset as focus
    from annzarro.tests.browser.test_names_dataset_scope import _serve
    from annzarro.tests.core import grouping_store as gstore
    from annzarro.tests.core.moments_helpers import settle
    original = focus._make_store
    focus._make_store = lambda path: (gstore.make_store(str(path), "csr", "zarr", data=DATA), str(path))[1]
    try:
        proc, root, store = _serve(tmp_path_factory)
    finally:
        focus._make_store = original
    settle(store)
    yield root, store
    proc.terminate()
    proc.wait(10)


def _logged_on_disk(store):
    import scipy.sparse as sp
    import zarr
    folder = os.path.join(store, "layers", "logged")
    part = {n: np.asarray(zarr.open_array(os.path.join(folder, n), mode="r")[:]) for n in ("data", "indices", "indptr")}
    return sp.csr_matrix((part["data"], part["indices"], part["indptr"]), shape=DATA.logged.shape).toarray().astype(np.float64)


def _zmeans_from(x):
    sd = x.std(axis=0)
    ok = sd > 0
    return np.sort(np.clip((x[:, ok] - x[:, ok].mean(axis=0)) / sd[ok], -10, 10)[B].mean(axis=0))


def _colours_of(page, tile):
    return page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        return ((gd && gd.data) || []).flatMap(d => Array.from((d.marker && d.marker.color) || []))
            .filter(x => typeof x === 'number' && x === x).sort((a, b) => a - b); }""", tile)


def _until_colours(page, want, tile=C, timeout=60):
    until(page, """([t, want]) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        const v = ((gd && gd.data) || []).flatMap(d => Array.from((d.marker && d.marker.color) || [])).filter(x => typeof x === 'number' && x === x).sort((a, b) => a - b);
        return v.length === want.length && v.every((x, i) => Math.abs(x - want[i]) < 1e-6 * Math.max(1, Math.abs(want[i])) + 1e-7); }""",
          [tile, [float(w) for w in want]], timeout=timeout)


def _rewrite_logged(store):
    from annzarro.tests.core.moments_helpers import age_recent, overwrite_a_chunk
    overwrite_a_chunk(store, "csr", 1, layer="logged")
    age_recent(store, 400)


def _mean_of(x):
    return np.sort(x[B].mean(axis=0))


@pytest.mark.parametrize("stat", ["zscore_mean", "mean"])
def test_the_header_refresh_asks_for_the_group_statistic_again_and_draws_the_new_values(page, served_csr_own, stat):
    """A chunk is rewritten while the plot is open; Refresh dataset reads the disk again, the open plot asks for its group
    statistic again (it used to keep the old moments for ever) and draws what is on disk now."""
    store = served_csr_own[1]
    _open(page, served_csr_own, {G: _plot(color=_stat(stat=stat)), GA: _grouping()})
    reader = _zmeans_from if stat == "zscore_mean" else _mean_of
    _until_colours(page, reader(_logged_on_disk(store)))
    before = _logged_on_disk(store)
    _rewrite_logged(store)
    after = _logged_on_disk(store)
    assert not np.allclose(reader(before), reader(after)), "the rewrite changes the statistic"
    asked = len(_genes(page))
    page.click("#refresh-dataset")
    _until_colours(page, reader(after))
    assert len(_genes(page)) > asked, "the statistic was asked for again"


def test_a_plot_opened_after_a_refresh_draws_the_new_values_too(page, served_csr_own):
    store = served_csr_own[1]
    _open(page, served_csr_own, {G: _plot(color=_stat(stat="mean")), GA: _grouping()})
    _until_colours(page, _mean_of(_logged_on_disk(store)))
    _rewrite_logged(store)
    page.click("#refresh-dataset")
    _until_colours(page, _mean_of(_logged_on_disk(store)))
    other = "gene-plot-H"
    page.evaluate("([id, cfg]) => window.PanelManager.createPanel('gene-plot', cfg)", [other, _plot(id=other, title="Gene Plot 2", color=_stat(stat="mean"))])
    tile = f'.tile[data-tile-id="{other}"]'
    page.wait_for_selector(f"{tile} .js-plotly-plot", timeout=60000)
    _until_colours(page, _mean_of(_logged_on_disk(store)), tile=tile)


# ------------------------------------------------------------------ a grouping picked before its groups are known

def test_a_grouping_picked_before_its_reply_lands_takes_its_first_group_with_one_request_and_no_undo_step(page, served):
    """The grouping's reply is held. The pick leaves the group unset; when the reply lands the row takes the first group (the
    rule of a grouping switch), asks once, and the change is the pick's one undo step, not a second."""
    held = []

    def hold(route):
        request = route.request
        body = json.loads(request.post_data or "{}")
        if request.method == "POST" and body.get("shape") != "genes" and not body.get("estimate_only"):
            held.append(route)
            return
        route.continue_()
    page.route("**/api/v1/data/cell_groups**", hold)
    _open(page, served, {G: _plot(), GA: _grouping()})
    page.select_option(axis_sets.sel(C, "color", "type"), "layer")
    until(page, "([s]) => document.querySelector(s).options.length > 1", [axis_sets.sel(C, "color", "key")])
    page.select_option(axis_sets.sel(C, "color", "key"), "logged")
    until(page, "([s, v]) => [...document.querySelector(s).options].some(o => o.value === v)", [axis_sets.sel(C, "color", "column"), _entry()])
    page.select_option(axis_sets.sel(C, "color", "column"), _entry())
    page.click(f"{C} .plot-controls", position={"x": 3, "y": 3})            # a click of the user's own: the pick is seen as its step
    page.wait_for_selector(f"#plot-undo-{G}:not([disabled])")
    assert held, "the grouping's reply is held"
    assert not _genes(page) and not _config(page).get("column"), "nothing is asked and no group is set while its groups are unknown"
    with page.expect_request(_computes_genes):
        for route in held:
            route.continue_()
        page.unroute("**/api/v1/data/cell_groups**", hold)
    until(page, "(g) => window.PanelManager.getPanel(g).getConfig().color.column", G, timeout=30)
    _wait_colours(page, 40)
    assert len(_genes(page)) == 1, "one request"
    assert page.input_value(_member()) == _config(page)["column"], "the group select shows the group it took"
    before = page.evaluate("(g) => window.PanelManager.getPanel(g).getConfig().color.type", G)
    page.click(f"#plot-undo-{G}")
    until(page, "(g) => window.PanelManager.getPanel(g).getConfig().color.type !== 'group-stat'", G)
    assert _config(page).get("type") != "group-stat", f"one Undo returns to the colour before ({before})"

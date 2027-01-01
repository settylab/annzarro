"""The Cell Count Plot's Level palette menu names its first entry after what choosing no palette draws, like the Cell and
Gene Plots (ui/palette-select.js applyPaletteSource): "Dataset colors" while the coloured column has colours of its own that
fit, whichever palette is chosen, with "Default colors" beside it; "Default colors" alone otherwise. Every row reads the
colours off the figure too: the word and the drawing have to say the same.

The grouping fixture carries no uns colours, so this module serves it on its own server with six for cell_type, one too few
for sample, and none for condition.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser import test_focus_outside_subset as _focus  # noqa: E402
from annzarro.tests.browser.test_names_dataset_scope import _serve  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_cell_count_panel import page  # noqa: E402,F401  (binds to this module's `served`)
from annzarro.tests.core import grouping_store as gstore  # noqa: E402

CC, S = cc.CC, cc.S
CELL_TYPE, CONDITION, SAMPLE = cc.CELL_TYPE, cc.CONDITION, {"source": {"type": "obs", "key": "sample"}}
# one stored colour per cell_type level, so the dataset's colours fit and are drawn
STORED = ["#111188", "#aa2222", "#22aa22", "#aa22aa", "#dd8800", "#008888"]

NAMES = list(cc.DATA.obs["cell_type"].cat.categories)
DATASET = dict(zip(NAMES, STORED))
DEFAULT = dict(zip(NAMES, ["#0072b2", "#e69f00", "#009e73", "#cc79a7", "#56b4e9", "#d55e00"]))  # the first six default colours
# a plot of each kind that colours the levels of cell_type
PLOTS = {"pie": {"x": CELL_TYPE}, "bar": {"x": CONDITION, "split": CELL_TYPE},
         "heatmap": {"x": CONDITION, "y": SAMPLE, "value": {"kind": "top_level", "factor": CELL_TYPE}}}

SELECT = "[data-popover='color'] select.ccnt-color-palette"
PICKER = f"[data-popover='color'] .az-palette-menu:has({'select.ccnt-color-palette'})"
MENU = """(sel) => { const s = document.querySelector(sel); const opts = [...s.options];
  return { head: opts.slice(0, 2).map((o) => [o.value, o.textContent]), dataset: opts.some((o) => o.textContent === 'Dataset colors'),
           value: s.value, disabled: s.disabled, strip: (s._paletteColours || []).map((c) => c.toLowerCase()),
           button: s.closest('.az-palette-menu').querySelector('.az-map-picker__name').textContent }; }"""
# the colour of each level by its name, as drawn
DRAWN = """(s) => { const p = document.querySelector(s + ' .ccnt-plot'); const out = {};
  for (const t of (p && p.data) || []) {
    if (t.meta === 'az-legend' || !t.marker) continue;
    if (t.type === 'pie') t.labels.forEach((l, i) => { out[l] = t.marker.colors[i].toLowerCase(); });
    else if (typeof t.marker.color === 'string') out[t.name] = t.marker.color.toLowerCase();
  }
  return out; }"""
WITH, WITHOUT = [["", "Dataset colors"], ["default", "Default colors"]], ["", "Default colors"]


def _make_store_with_uns(path):
    gstore.make_store(str(path), "csc", "zarr", data=cc.DATA)
    root = gstore.zarr_compat.open_group(str(path), mode="r+")
    uns = root["uns"] if "uns" in root else root.create_group("uns")
    for name, colours in (("cell_type_colors", STORED), ("sample_colors", ["#111188"] * (gstore.N_SAMPLES - 1))):
        gstore._enc(gstore.zarr_compat.write_strings(uns, name, colours), "string-array", "0.2.0")
    gstore.zarr_compat.consolidate(str(path))
    return str(path)


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    original = _focus._make_store
    _focus._make_store = _make_store_with_uns
    try:
        proc, root, store = _serve(tmp_path_factory)
    finally:
        _focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


def _plot(page, served, mode="pie", **config):
    cc._open(page, served, {CC: cc._count(mode=mode, **{**PLOTS[mode], **config})})
    cc._drawn(page, mode)


def _menu(page):
    if not page.is_visible("[data-popover='color']"):
        page.click(f"{S} .ccnt-color-btn")
    page.wait_for_selector(SELECT, state="attached")
    return page.evaluate(MENU, SELECT)


def _choose(page, value):
    page.click(f"{PICKER} .az-map-picker__button")
    page.click(f"{PICKER} [role=listbox] [role=option][data-value='{value}']")


def _is_drawn(page, colours):
    """Wait until every level drawn (a heatmap draws those that are most frequent somewhere) has its colour of `colours`."""
    until(page, """([s, want]) => { const got = (""" + DRAWN + """)(s); const names = Object.keys(got);
        return names.length > 1 && names.every((n) => got[n] === want[n]); }""", [S, colours])


def _set(page, **config):
    page.evaluate("([id, c]) => window.PanelManager.getPanel(id).updateConfig({ version: 1, ...c })", [CC, config])


def test_a_column_with_stored_colours_offers_dataset_colors_then_default(page, served):  # noqa: F811
    _plot(page, served)
    _is_drawn(page, DATASET)
    menu = _menu(page)
    assert menu["head"] == WITH and menu["button"] == "Dataset colors", menu
    assert menu["strip"] == STORED, menu


@pytest.mark.parametrize("column", ["condition", "sample"])
def test_a_column_with_no_colours_or_too_few_offers_default_alone(page, served, column):  # noqa: F811
    _plot(page, served, x=CONDITION if column == "condition" else SAMPLE)
    menu = _menu(page)
    assert menu["head"][0] == WITHOUT and not menu["dataset"], menu
    drawn = page.evaluate(DRAWN, S)
    assert len(drawn) > 1 and "#0072b2" in drawn.values() and "#111188" not in drawn.values(), drawn


def test_the_first_entry_follows_a_change_of_the_coloured_column(page, served):  # noqa: F811
    _plot(page, served)
    assert _menu(page)["head"] == WITH
    # the pop-over open: a column without stored colours
    _set(page, mode="pie", x=CONDITION)
    until(page, "([sel]) => document.querySelector(sel).options[0].textContent === 'Default colors'", [SELECT])
    assert not _menu(page)["dataset"]
    # shut: back to the column with them
    page.keyboard.press("Escape")
    page.wait_for_selector("[data-popover='color']", state="detached")
    _set(page, mode="pie", x=CELL_TYPE)
    _is_drawn(page, DATASET)
    assert _menu(page)["head"] == WITH


@pytest.mark.parametrize("mode", list(PLOTS))
def test_dataset_colors_stay_on_offer_and_draw_them_whatever_was_chosen(page, served, mode):  # noqa: F811
    _plot(page, served, mode)
    _is_drawn(page, DATASET)
    assert _menu(page)["head"] == WITH
    for value, name in (("Set1", "Set1"), ("default", "Default colors")):
        _choose(page, value)
        cc._drawn(page, mode, f"c.color && c.color.palette === '{value}'")
        until(page, "([s, was]) => { const got = (" + DRAWN + ")(s); return Object.keys(got).length > 1 && Object.keys(got).every((n) => got[n] !== was[n]); }", [S, DATASET])
        if value == "default":
            _is_drawn(page, DEFAULT)
        menu = _menu(page)
        assert menu["head"] == WITH and menu["strip"] == STORED, (value, menu)
        assert (menu["value"], menu["button"]) == (value, name), menu
        _choose(page, "")
        cc._drawn(page, mode, "!c.color || !c.color.palette")
        _is_drawn(page, DATASET)
        assert _menu(page)["button"] == "Dataset colors"
    # Undo: the default colours again, and the menu says so
    page.click(f"{S} .ccnt-undo")
    _is_drawn(page, DEFAULT)
    menu = _menu(page)
    assert menu["head"] == WITH and (menu["value"], menu["button"]) == ("default", "Default colors"), menu


@pytest.mark.parametrize("value,name", [("", "Dataset colors"), ("default", "Default colors"), ("Set1", "Set1")])
def test_a_view_opened_with_a_choice_shows_that_choice(page, served, value, name):  # noqa: F811
    _plot(page, served, **({"color": {"palette": value}} if value else {}))
    if value != "Set1":
        _is_drawn(page, DEFAULT if value else DATASET)
    menu = _menu(page)
    assert menu["head"] == WITH and menu["strip"] == STORED, menu
    assert (menu["value"], menu["button"]) == (value, name), menu


def test_fewer_levels_shown_and_a_colour_set_by_hand_keep_dataset_colors(page, served):  # noqa: F811
    _plot(page, served, x={**CELL_TYPE, "unticked": [f"c:{NAMES[0]}"], "rest": "exclude"})
    until(page, "([s, n]) => Object.keys((" + DRAWN + ")(s)).length === n", [S, len(NAMES) - 1])
    _is_drawn(page, DATASET)
    assert _menu(page)["head"] == WITH
    _plot(page, served, x={**CELL_TYPE, "colors": {"overrides": {f"c:{NAMES[1]}": "#123456"}}})
    _is_drawn(page, {**DATASET, NAMES[1]: "#123456"})
    menu = _menu(page)
    assert menu["head"] == WITH and menu["strip"] == STORED, menu


def test_a_grouping_offers_grouping_colors_not_the_datasets(page, served):  # noqa: F811
    grouping = {"id": cc.GA, "title": "Cell types by condition", "version": 1, "partitionings": [CELL_TYPE, CONDITION]}
    cc._open(page, served, {CC: cc._count(mode="pie", x={"source": {"type": "cell-group", "key": cc.GA}}), cc.GA: grouping}, open_ids=(CC, cc.GA))
    cc._drawn(page, "pie")
    until(page, "([s]) => Object.keys((" + DRAWN + ")(s)).length > 6", [S])
    drawn, menu = page.evaluate(DRAWN, S), _menu(page)
    assert menu["head"] == [["", "Grouping colors"], ["default", "Default colors"]] and not menu["dataset"], menu
    own = [c for n, c in drawn.items() if " | " in n]        # the slice of the smallest ones has its gray, which is no group's
    assert len(own) > 4 and set(own) <= set(menu["strip"]), (menu, drawn)
    _choose(page, "Set1")
    cc._drawn(page, "pie", "c.color && c.color.palette === 'Set1'")
    assert _menu(page)["head"][0] == ["", "Grouping colors"]
    _choose(page, "")
    _is_drawn(page, drawn)


def test_rings_grey_the_palette_and_claim_no_dataset_colors(page, served):  # noqa: F811
    grouping = {"id": cc.GA, "title": "Cell types by condition", "version": 1, "partitionings": [CELL_TYPE, CONDITION]}
    count = cc._count(mode="pie", x={"source": {"type": "cell-group", "key": cc.GA}}, rings={"by": "factors"})
    cc._open(page, served, {CC: count, cc.GA: grouping}, open_ids=(CC, cc.GA))
    cc._drawn(page, "pie", "c.rings && c.rings.by === 'factors'")
    menu = _menu(page)
    assert menu["disabled"] and not menu["dataset"], menu
    assert page.inner_text("[data-popover='color'] .ccnt-palette-note") == "Rings take the grouping's colors."

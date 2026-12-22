"""A table factor's two levels, in the table and not, are colourable levels like any other (0.8.2, operator report).

They were reserved and drawn in the theme's grey in every panel, with no colour control. Now: two distinct palette colours
in level order, a swatch on each level's row and a Colors section in the factor's Edit pop-over, and the same colour in the
Cell Plot, the Count Plot and the Cell-Gene Plot; an override sticks across a link.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
from annzarro.tests.browser.table_filter import search  # noqa: E402
from annzarro.tests.browser.test_grouping_palettes import (  # noqa: E402,F401 (the fixtures)
    served, page, _rgb, _config, _strip_colours, _count_colours, _count_ready, _wait_plot, _plot_colours, CC, SC, GP, GT, S1, GENES,
    _gene_plot, _sig, LEVELS, P, C)
from annzarro.tests.browser.test_cell_group_plots import _plot, _traces, by, _wait_legend  # noqa: E402
from annzarro.tests.browser.test_cell_grouping_panel import (  # noqa: E402
    A, GA, TA, T, CONDITION, _grouping, _table, _ready, _captured_url, _recipe, _url)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

TABLE_FACTOR = {"source": {"type": "table", "key": TA}}
EDIT = f"{A} .az-card[data-index='0'] .az-card__edit"
SWATCH = "{pop} .cgrp-level[data-id='{id}'] input.cgrp-level-color"
IN, OUT = "@in", "@out"


def _configs():
    return {
        P: _plot(color=by(GA)),
        GA: _grouping(partitionings=[TABLE_FACTOR]),
        TA: _table(),
        GP: _gene_plot(cellAxis={"type": "cell-group", "key": GA}, sections=[{"source": S1, "rows": "genes"}]),
        S1: _sig(S1, "Markers", GENES[:4]),
        CC: {"id": CC, "title": "Count 1", "version": 1, "mode": "bar", "x": CONDITION, "split": {"source": {"type": "cell-group", "key": GA}}},
    }


def _filtered(page, served):
    page.goto(_url(served, [P, GA, TA, GP, S1, CC], _configs()))
    page.wait_for_selector(f"{T} .dataTables_scrollBody tbody tr", timeout=60000)
    search(page, T, "Monocyte")
    _ready(page, text="2 groups · 1,200 of 1,200 cells in a group")


def _colours_everywhere(page):
    """The colours of the in and out groups in the Cell Plot, the Count Plot and the Cell-Gene strip legend, as rgb()."""
    until(page, f"() => document.querySelector('{GT} .cgene-panel').dataset.state === 'ready'", timeout=60)
    _count_ready(page, SC, "bar")
    # the Cell Plot draws on its own clock: wait until it shows both groups (in and out), not the one a slow redraw left on screen
    until(page, f"() => {{ const gd = document.querySelector('{C} .js-plotly-plot'); return !!gd && !!gd.data && gd.data.filter((d) => d.showlegend !== false).length === 2 && !document.querySelector('{C} .az-wait[data-state=working]'); }}")
    cell = _rgb(page, [c for _, c, _ in _traces(page)])
    count = page.evaluate("""(s) => { const gd = document.querySelector(s + ' .ccnt-plot'); return (gd.data || []).filter(t => t.type === 'bar' && t.name)
        .map(t => [t.name, t.marker.color]); }""", SC)
    gene = _strip_colours(page)["legend"][0]
    return {"cell": cell, "count": {n: _rgb(page, [c])[0] for n, c in count}, "count_in_out": [_rgb(page, [dict(count)["in Table 1"]])[0], _rgb(page, [dict(count)["not in Table 1"]])[0]], "gene": _rgb(page, gene)}


def _swatch(page, level):
    return page.input_value(SWATCH.format(pop=LEVELS, id=level))


def test_in_and_out_have_a_color_each_in_the_editor_and_two_different_defaults_in_every_plot(page, served):
    _filtered(page, served)
    page.click(EDIT)
    page.wait_for_selector(f"{LEVELS} .cgrp-colors")
    assert page.locator(f"{LEVELS} .cgrp-colors select.cgrp-palette").count() == 1, "the factor has a Colors section"
    assert page.locator(SWATCH.format(pop=LEVELS, id=IN)).count() == 1 and page.locator(SWATCH.format(pop=LEVELS, id=OUT)).count() == 1
    assert _swatch(page, IN) != _swatch(page, OUT)
    seen = _colours_everywhere(page)
    assert len(seen["cell"]) == 2 and seen["cell"][0] != seen["cell"][1], seen
    assert len(seen["gene"]) == 2 and seen["gene"][0] != seen["gene"][1], seen
    assert len(seen["count"]) == 2 and len(set(seen["count"].values())) == 2, seen
    # the same two colours, in level order, everywhere
    assert seen["cell"] == seen["gene"] == seen["count_in_out"] == _rgb(page, [_swatch(page, IN), _swatch(page, OUT)]), seen


def test_a_color_set_on_in_reaches_the_cell_plot_the_count_plot_and_the_cell_gene_plot_and_a_link_keeps_it(page, served):
    _filtered(page, served)
    _colours_everywhere(page)
    page.click(EDIT)
    page.fill(SWATCH.format(pop=LEVELS, id=IN), "#fedcba")
    want = _rgb(page, ["#fedcba"])[0]
    until(page, """([s]) => { const gd = document.querySelector(s + ' .cgene-plot'); const l = gd.data.find((t) => t.name === 'strip legend');
        return !!l && Array.from(l.marker.color)[0] === '#fedcba'; }""", [GT])
    seen = _colours_everywhere(page)
    assert seen["cell"][0] == want and seen["gene"][0] == want and seen["count_in_out"][0] == want, seen
    assert seen["cell"][1] != want
    assert _recipe(page)["partitionings"][0]["colors"] == {"overrides": {IN: "#fedcba"}}
    # a link keeps the override
    link = _captured_url(page, served)
    page.goto("about:blank")
    page.goto(link)
    _ready(page)
    assert _recipe(page)["partitionings"][0]["colors"] == {"overrides": {IN: "#fedcba"}}
    page.click(EDIT)
    page.wait_for_selector(SWATCH.format(pop=LEVELS, id=IN))
    assert _swatch(page, IN) == "#fedcba"
    assert _swatch(page, OUT) != "#fedcba"


def test_an_old_link_with_no_colors_opens_with_the_palette_defaults(page, served):
    _filtered(page, served)
    assert "colors" not in _recipe(page)["partitionings"][0]
    seen = _colours_everywhere(page)
    assert seen["cell"] == seen["gene"] == _rgb(page, SET1_DEFAULT(page)), seen


def SET1_DEFAULT(page):
    """The app's two first group colours."""
    return page.evaluate("""async () => { const m = await import('/static/js/panels/plot-utilities/colors.js'); return m.groupColours(2); }""")

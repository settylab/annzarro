"""A saved condition of which it cannot be told what it means: no rows and the reason, at the table, at a plot that takes its filter, at an
image of that plot and in the subset dialog; it stays as it was saved, and choosing it again settles it.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import csv
import json

import numpy as np
import pytest

from annzarro.tests.browser.table_filter import open_filter
from annzarro.tests.browser.test_cell_grouping_panel import _url, playwright
from annzarro.tests.browser.test_condition_names import DATA, DRAWN, LINE, PL, ROWS, TA, _kinds, page, served  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.integration.test_export_gates import cli

PLACED = (DATA.obs["pseudotime"].notna() & DATA.obs["depth"].notna()).to_numpy()      # the cells the plot has a place for
NOTE = f'.tile[data-tile-id="{TA}"] .az-score-held-note'
TILE = f'.tile[data-tile-id="{PL}"]'
HAS = "([s, t]) => ((document.querySelector(s) || {}).textContent || '').includes(t)"
SAVED = "(id) => window.PanelManager.getPanel(id).getConfig().searchBuilderConfig"
FORMS = [("=", [""], "is empty"), ("null", [], "is empty"), ("!=", [""], "is not empty"), ("!null", [], "is not empty")]


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _reason(words):
    return f'It cannot be told which cells "{words}" means: choose the condition again.'


def _crit(key, condition, value, **more):
    return {"condition": condition, "data": key, "origData": f"obs_{key}_main", "type": "html", "value": value, **more}


def _due(cells, keep=True):
    """How many rows the table shows, and how many of these cells the plot draws."""
    cells = cells.to_numpy() == keep
    return int(cells.sum()), int((cells & PLACED).sum())


def _go(page, served, key, *criteria, logic="AND", ids=(TA, PL), hide=True):
    config = criteria[0] if criteria and "criteria" in criteria[0] else {"logic": logic, "criteria": list(criteria)}
    page.goto("about:blank")
    page.goto(_url(served, list(ids), {
        TA: {"id": TA, "title": "Table 1", "columns": [{"type": "obs", "key": key, "column": ""}], "searchBuilderConfig": config},
        PL: {"id": PL, "title": "Plot 1", "z": None, "x": {"type": "obs", "key": "pseudotime", "column": ""},
             "y": {"type": "obs", "key": "depth", "column": ""}, "color": {"type": "none", "key": "", "column": ""},
             "tableFilter": TA, "removeNonTableEntries": hide}}), wait_until="commit")


def _refused(page, words):
    until(page, HAS, [NOTE, _reason(words)])
    assert not page.is_visible(f'.tile[data-tile-id="{TA}"] .dataTables_scrollBody tbody tr')
    until(page, "([s, t]) => document.querySelector(s)?.textContent.endsWith(t)", [LINE, f"{words} (cannot be told: choose the condition again)"])
    until(page, HAS, [f"{TILE} .filter-notice", _reason(words)])
    until(page, DRAWN, 0)


def _pick(page, value):
    select = f"{open_filter(page, TA)} select.dtsb-value"
    page.evaluate("([s, v]) => { const e = document.querySelector(s); e.value = v; $(e).trigger('change'); }", [select, value])


@pytest.mark.parametrize("condition, value, words", FORMS)
def test_an_empty_that_may_be_a_name_is_refused_and_kept_as_it_was_saved(page, served, condition, value, words):
    saved = _crit("partly", condition, value)
    _go(page, served, "partly", saved)
    _refused(page, f"partly {words}")
    entries = page.evaluate("history.length")
    expect_stays(lambda: page.evaluate("history.length") == entries, "an entry of the history is made when the page has settled", page=page, seconds=3)
    assert page.eval_on_selector(f'.tile[data-tile-id="{TA}"] .table-undo', "b => [b.disabled, b.title]") == [True, "Nothing to undo"]
    kept = page.evaluate(SAVED, TA)["criteria"][0]
    assert {k: kept.get(k) for k in ("condition", "value", "chosen")} == {"condition": condition, "value": value, "chosen": None}


@pytest.mark.parametrize("condition, sign", [("=", "="), ("!=", "\u2260")])
def test_a_value_that_fits_several_names_is_refused(page, served, condition, sign):
    _go(page, served, "alike", _crit("alike", condition, ["T "]))
    _refused(page, f"alike {sign} T ")
    assert page.evaluate(SAVED, TA)["criteria"][0]["value"] == ["T "]


@pytest.mark.parametrize("condition, words", [("null", "is empty"), ("!null", "is not empty")])
def test_among_numbers_it_is_refused_too(page, served, condition, words):
    _go(page, served, "measured", {**_crit("measured", condition, []), "type": "html-num"})
    _refused(page, f"measured {words}")


@pytest.mark.parametrize("logic", ["AND", "OR"])
def test_with_one_condition_refused_none_of_the_filter_counts(page, served, logic):
    _go(page, served, "partly", _crit("partly", "=", ["B"]), _crit("partly", "null", []), logic=logic)
    until(page, HAS, [NOTE, _reason("partly is empty")])
    until(page, HAS, [f"{TILE} .filter-notice", _reason("partly is empty")])
    until(page, DRAWN, 0)


OTHER = {"type": "string"}
CLUSTER, WORD = DATA.obs["clusters"].astype(str), DATA.obs["words"].astype(str)
#: what is refused, by its column and condition: the value it was saved with, the one chosen in its place, and the cells that have that one
AGAIN = {f"{key} {condition}": (_crit(key, condition, value, **more), chosen, has) for key, value, chosen, has, conditions, more in [
    ("alike", ["T "], "T <a>", DATA.obs["alike"] == "T <a>", ["=", "!="], {}),
    ("partly", [], "", DATA.obs["partly"].isna(), ["null", "!null"], {}),
    ("partly", [""], "B", DATA.obs["partly"] == "B", ["=", "!="], {}),
    ("clusters", ["1"], "3", CLUSTER == "3", ["contains", "!contains", "starts", "!starts", "ends", "!ends"], OTHER),
    ("words", ["3"], WORD.iloc[0], WORD == WORD.iloc[0], ["<", ">="], {"type": "num"}),
    ("words", ["3", "7"], WORD.iloc[0], WORD == WORD.iloc[0], ["between", "!between"], {"type": "num"})] for condition in conditions}
SIGN = "(s) => document.querySelector(s).selectedOptions[0].value"
AGAIN_ASKED = "choose the condition again"


@pytest.mark.parametrize("which", AGAIN)
def test_a_value_chosen_again_counts_with_the_sign_that_was_asked(page, served, tmp_path, which):
    saved, chosen, has = AGAIN[which]
    sign = "!=" if saved["condition"].startswith("!") else "="
    rows, drawn = _due(has, sign == "=")
    _go(page, served, saved["data"], saved)
    until(page, HAS, [NOTE, AGAIN_ASKED])
    until(page, DRAWN, 0)
    assert page.evaluate("() => jQuery('.dataTables_scrollBody table').DataTable().rows({ search: 'applied' }).count()") == 0, "no row passes what stands there"
    assert page.evaluate(SIGN, f"{open_filter(page, TA)} select.dtsb-condition") == sign, "the sign as it was asked"
    page.keyboard.press("Escape")
    until(page, "() => ![...document.querySelectorAll('select.dtsb-condition')].some((e) => e.getClientRects().length)")
    kept = page.evaluate(SAVED, TA)["criteria"][0]
    assert (kept["condition"], kept["value"]) == (saved["condition"], saved["value"]), "opened and left: nothing is changed"
    until(page, HAS, [NOTE, AGAIN_ASKED])
    open_filter(page, TA)
    _pick(page, chosen)
    for step in ("chosen", "undo", "redo", "opened again"):
        if step in ("undo", "redo"):
            until(page, "(id) => !document.getElementById(id).disabled", f"view-{step}")
            page.click(f"#view-{step}")
        elif step == "opened again":
            _go(page, served, saved["data"], page.evaluate(SAVED, TA))
        if step == "undo":
            until(page, HAS, [NOTE, AGAIN_ASKED])
            until(page, DRAWN, 0)
            continue
        until(page, ROWS, rows)
        until(page, DRAWN, drawn)
        kept = page.evaluate(SAVED, TA)["criteria"][0]
        assert kept["condition"] in ((sign, "null") if sign == "=" else (sign, "!null"))
    until(page, "async () => !(await import('/static/js/utils/load-scope.js')).notFinal()")
    with page.expect_download() as got:
        page.click(f"#export-csv-{TA}")
    got.value.save_as(tmp_path / "t.csv")
    with open(tmp_path / "t.csv", newline="") as f:
        assert sorted(row[0] for row in list(csv.reader(f))[1:]) == sorted(np.asarray(DATA.obs_names)[has.to_numpy() == (sign == "=")])


@pytest.mark.parametrize("which", ["alike =", "alike !=", "partly null", "clusters !contains"])
def test_with_the_sign_chosen_anew_a_value_is_asked_for_and_counts_with_it(page, served, which):
    """Until then it is a condition without a value: it filters nothing, and nothing goes on naming the refused one."""
    saved, chosen, has = AGAIN[which]
    _go(page, served, saved["data"], saved)
    until(page, HAS, [NOTE, AGAIN_ASKED])
    signs = f"{open_filter(page, TA)} select.dtsb-condition"
    sign = "=" if page.evaluate(SIGN, signs) == "!=" else "!="

    def half_made():
        page.select_option(signs, sign)
        until(page, "(s) => !document.querySelector(s)", NOTE)
        until(page, ROWS, len(has))
        until(page, DRAWN, int(PLACED.sum()))
        until(page, "(s) => !document.querySelector(s)?.getClientRects().length", LINE)
        config = page.evaluate(SAVED, TA)
        assert [(c["condition"], c["value"]) for c in config["criteria"]] == [(sign, [])]
        assert page.eval_on_selector(signs.replace("condition", "value"), "e => [e.selectedIndex, [...e.options].some(o => o.text.startsWith('choose'))]") == [0, False], "a value is asked for"
    half_made()
    until(page, "() => !document.getElementById('view-undo').disabled")
    page.click("#view-undo")
    until(page, HAS, [NOTE, AGAIN_ASKED])
    open_filter(page, TA)
    until(page, "([s, was]) => document.querySelector(s)?.value === was", [signs, "!=" if sign == "=" else "="])
    kept = page.evaluate(SAVED, TA)["criteria"][0]
    assert (kept["condition"], kept["value"]) == (saved["condition"], saved["value"])
    half_made()
    rows, drawn = _due(has, sign == "=")
    _pick(page, chosen)
    until(page, ROWS, rows)
    until(page, DRAWN, drawn)


@pytest.mark.parametrize("condition", ["=", "!="])
def test_chosen_again_it_counts_and_stays_through_link_and_undo(page, served, condition):
    rows, drawn = _due(DATA.obs["partly"].isna(), condition == "=")
    words = "is empty" if condition == "=" else "is not empty"
    _go(page, served, "partly", _crit("partly", condition, [""]))
    _refused(page, f"partly {words}")
    _pick(page, "")
    until(page, ROWS, rows)
    until(page, DRAWN, drawn)
    until(page, "(s) => !document.querySelector(s)", NOTE)
    until(page, "([s, t]) => document.querySelector(s)?.textContent.endsWith(t)", [LINE, f"partly {words}"])
    undo = f'.tile[data-tile-id="{TA}"] .table-undo'
    until(page, "(s) => !document.querySelector(s).disabled", undo)
    config = page.evaluate(SAVED, TA)
    assert config["criteria"][0]["chosen"] is True
    page.evaluate("(s) => document.querySelector(s).click()", undo)
    until(page, HAS, [NOTE, _reason(f"partly {words}")])
    # the view's own Undo and Redo, over the same choice
    _pick(page, "")
    until(page, ROWS, rows)
    for step, there in (("undo", True), ("redo", False)):
        until(page, "(id) => !document.getElementById(id).disabled", f"view-{step}")
        page.click(f"#view-{step}")
        until(page, "([s, there]) => !!document.querySelector(s) === there", [NOTE, there])
    until(page, ROWS, rows)
    until(page, DRAWN, drawn)
    _go(page, served, "partly", config)
    until(page, ROWS, rows)
    until(page, DRAWN, drawn)
    assert page.evaluate(SAVED, TA)["criteria"][0]["chosen"] is True
    assert page.locator(NOTE).count() == 0


@pytest.mark.parametrize("condition, value, words", FORMS)
def test_in_a_column_without_such_a_name_empty_stays_what_it_is(page, served, condition, value, words):
    rows, drawn = _due(DATA.obs["gaps"].isna(), words == "is empty")
    _go(page, served, "gaps", _crit("gaps", condition, value))
    until(page, ROWS, rows)
    until(page, DRAWN, drawn)
    until(page, "([s, t]) => document.querySelector(s)?.textContent.endsWith(t)", [LINE, f"gaps {words}"])
    kept = page.evaluate(SAVED, TA)["criteria"][0]
    assert "chosen" not in kept and kept["condition"].replace("!", "") == "null"


def test_the_one_name_it_can_mean_is_taken_where_every_cell_has_a_value(page, served):
    _go(page, served, "level", _crit("level", "null", []))
    rows, drawn = _due(DATA.obs["level"] == "<low>")
    until(page, ROWS, rows)
    until(page, DRAWN, drawn)
    until(page, "([s, t]) => document.querySelector(s)?.textContent.endsWith(t)", [LINE, "level = <low>"])


def test_a_closed_table_refuses_for_the_plot_too(page, served):
    _go(page, served, "partly", _crit("partly", "null", []), ids=(PL,))
    until(page, HAS, [f"{TILE} .filter-notice", _reason("partly is empty")[:-1]])
    until(page, DRAWN, 0)


def test_no_image_is_made_of_a_plot_whose_filter_is_refused(page, served):
    _go(page, served, "partly", _crit("partly", "null", []))
    _refused(page, "partly is empty")
    until(page, "async () => !(await import('/static/js/utils/load-scope.js')).notFinal()")
    menu = "/static/js/panels/plot-utilities/plot-aesthetics-menu.js"
    downloads = []
    page.on("download", lambda d: downloads.append(d))
    tag = f'{TILE} .ps-tag[data-tag="export"]'
    page.evaluate("async ([m, s]) => (await import(m)).exportPlot(document.querySelector(s), 'png', {})", [menu, f"{TILE} .js-plotly-plot"])
    until(page, "(s) => /Not exported/.test((document.querySelector(s) || {}).textContent || '')", tag)
    assert page.evaluate("async ([m, s]) => (await import(m)).copyPlotToClipboard(document.querySelector(s), {})", [menu, f"{TILE} .js-plotly-plot"]) is False
    until(page, "(s) => /Not copied/.test((document.querySelector(s) || {}).textContent || '')", tag)
    assert not downloads


@pytest.mark.parametrize("state", ["closed", "missing_column"])
def test_no_image_is_made_of_a_plot_whose_filter_is_not_applied_for_another_reason(page, served, state):
    key = "not_there" if state == "missing_column" else "partly"
    _go(page, served, key, _crit(key, "=", ["B"]) if state == "missing_column" else _crit(key, "null", []), ids=(PL,) if state == "closed" else (TA, PL))
    until(page, HAS, [f"{TILE} .filter-notice", "Filter not applied"])
    until(page, "(s) => !!document.querySelector(s)", f"{TILE} .js-plotly-plot")
    until(page, "async () => !(await import('/static/js/utils/load-scope.js')).notFinal()")
    said = page.evaluate("""async (s) => { const m = await import('/static/js/panels/plot-utilities/plot-aesthetics-menu.js');
        const gd = document.querySelector(s); return [m.refuseSave(gd, 'exported'), gd.querySelector('.ps-tag[data-tag="export"]')?.title || document.querySelector('.ps-tag[data-tag="export"]')?.title]; }""", f"{TILE} .js-plotly-plot")
    assert said[0] is True and "Filter not applied" in said[1], said


@pytest.mark.parametrize("key, condition, value, words", [("partly", "null", [], "partly is empty"), ("alike", "!=", ["T "], "alike \u2260 T ")])
def test_the_subset_does_not_take_a_refused_condition(page, served, key, condition, value, words):
    _go(page, served, key, _crit(key, condition, value), ids=(TA,))
    until(page, HAS, [NOTE, _reason(words)])
    page.click("#subset-button")
    page.wait_for_selector("#subset-modal", state="visible")
    page.check("#subset-enabled")
    page.check("#subset-n-all")
    page.click("#subset-import")
    until(page, HAS, ["#subset-use-note", _reason(words)])
    assert page.locator("#subset-conditions .subset-condition, #subset-conditions .subset-group").count() == 0


def test_the_subset_takes_the_name_a_condition_was_taken_for(page, served):
    _go(page, served, "level", _crit("level", "null", []), ids=(TA,))
    until(page, ROWS, int((DATA.obs["level"] == "<low>").sum()))
    page.click("#subset-button")
    page.wait_for_selector("#subset-modal", state="visible")
    page.check("#subset-enabled")
    page.check("#subset-n-all")
    page.click("#subset-import")
    until(page, """() => { const box = document.querySelector('#subset-conditions');
        return (box.textContent + [...box.querySelectorAll('input')].map((i) => i.value).join(' ')).includes('<low>'); }""")
    assert not (page.text_content("#subset-use-note") or "").strip()


@pytest.mark.parametrize("key, taken", [("kind", True), ("spare", False), ("plain", False)])
def test_with_a_part_of_the_cells_a_value_is_taken_only_where_all_names_were_read(page, served, key, taken):
    """A name of no cell, or a column stored as plain text: whether the other cells have one more such name is not known."""
    page.goto(_kinds(served, "T ", key=key, subset={"n": 900, "seed": 0, "part": 0}), wait_until="commit")
    ends = f"{key} = T <new>" if taken else f"{key} = T  (cannot be told: choose the condition again)"
    until(page, "([s, t]) => document.querySelector(s)?.textContent.endsWith(t)", [LINE, ends])
    page.goto("about:blank")
    page.goto(_kinds(served, "T ", key=key), wait_until="commit")
    until(page, ROWS, int((DATA.obs["kind"] == "T <new>").sum()))


def test_an_empty_saved_again_over_a_part_without_such_a_name_is_refused_over_all_cells(page, served):
    only = {"n": None, "seed": 0, "where": [{"col": "partly", "op": "in", "values": ["B"]}]}
    page.goto(_kinds(served, "", key="partly", subset=only), wait_until="commit")
    until(page, "(s) => (document.querySelector(s)?.textContent || '').includes('partly is empty')", LINE)
    until(page, "(id) => window.PanelManager.getPanel(id).isReady() || !!document.querySelector('.az-score-held-note')", TA)
    config = page.evaluate(SAVED, TA)
    assert "chosen" not in config["criteria"][0]
    _go(page, served, "partly", config)
    _refused(page, "partly is empty")


REFUSES = """async (s) => (await import('/static/js/panels/plot-utilities/plot-aesthetics-menu.js')).refuseSave(document.querySelector(s), 'exported')"""


@pytest.mark.parametrize("hide", [True, False], ids=["hidden", "gray"])
def test_the_other_cells_hidden_or_gray_only_a_filter_that_is_not_applied_refuses_the_image(page, served, hide):
    plot = f"{TILE} .js-plotly-plot"
    for value, refused in (([""], True), (["B"], False)):
        _go(page, served, "partly", _crit("partly", "=", value), hide=hide)
        until(page, "([s, there]) => !!document.querySelector(s) === there", [NOTE, refused])
        until(page, "([s, there]) => (document.querySelector(s)?.textContent || '').includes('cannot be told') === there", [f"{TILE} .filter-notice", refused])
        until(page, "(s) => !!document.querySelector(s)", plot)
        until(page, "async () => !(await import('/static/js/utils/load-scope.js')).notFinal()")
        assert page.evaluate(REFUSES, plot) is refused, value


@pytest.mark.parametrize("hide", [True, False], ids=["hidden", "gray"])
def test_the_export_command_writes_no_image_of_a_plot_whose_filter_is_refused(served, tmp_path, hide):
    look = {"z": None, "x": {"type": "obs", "key": "pseudotime", "column": ""}, "y": {"type": "obs", "key": "depth", "column": ""}, "color": {"type": "none", "key": "", "column": ""}}
    table = {"id": TA, "title": "Table 1", "columns": [{"type": "obs", "key": "partly", "column": ""}]}
    for value, refused in (([""], True), (["B"], False)):
        configs = {TA: {**table, "searchBuilderConfig": {"logic": "AND", "criteria": [_crit("partly", "=", value)]}},
                   PL: {"id": PL, "title": "Plot 1", **look, "tableFilter": TA, "removeNonTableEntries": hide}}
        path, out = tmp_path / f"{refused}.json", tmp_path / f"out-{refused}"
        path.write_text(json.dumps({"name": "one", "view": {"v": 1, "constants": {}, "layout": {"v": 1, "controlState": {}, "panelConfigs": configs, "hierarchy": [
            {"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}] * 2, "children": [{"type": "tile", "id": i} for i in (TA, PL)]}]}}}))
        done = cli([str(served[1]), "--panel-set", str(path), "--out", str(out), "--allow-other-store"], tmp_path)
        assert (done.returncode != 0) is refused, done.stderr
        assert bool(list(out.glob("*.png"))) is not refused
        assert not refused or 'It cannot be told which cells "partly is empty" means' in done.stderr, done.stderr


def test_the_subset_waits_only_for_a_column_the_table_has_not_read(page, served):
    """Until the table holds a column, what a condition on it means is not known, and the filter is not copied. Numbers have no names to wait
    for, also those stored as text or as a category, and a column without a value has none either."""
    keys = {"level": "category", "depth": "", "is_doublet": "", "day": "", "plain": "string-array", "digits": "string-array", "clusters": "category", "void": "category"}
    page.goto(_url(served, [TA], {TA: {"id": TA, "title": "Table 1", "columns": [{"type": "obs", "key": key, "column": ""} for key in keys],
                                       "searchBuilderConfig": {"logic": "OR", "criteria": [_crit(key, "!null", []) for key in keys]}}}), wait_until="commit")
    until(page, "(id) => !!window.PanelManager?.getPanel(id)?.getConfig", TA)
    unread = """async ([id, types, table, due]) => { const { readFiltered } = await import('/static/js/subset-levels.js');
        const { getColumnKey } = await import('/static/js/utils/column-key.js');
        const columns = Object.entries(types).map(([name, type]) => ({ name, type }));
        return (await readFiltered(window.PanelManager.getPanel(id).getConfig(), columns, getColumnKey, table)).unread.join() === due; }"""
    until(page, unread, [TA, keys, TA, ""])
    until(page, unread, [TA, keys, "cell-table-not-read", ",".join(keys)])

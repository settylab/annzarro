"""A Cell Plot above the large-plot threshold draws every cell, also where a table is named as its filter. It says so openly, and no file is made of it
under that name: "Stop filtering" is one press, and then the file comes, without a filter. With fewer cells the filter counts again by itself.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json

import pytest

from annzarro.tests.browser import test_gene_score_tables as tables
from annzarro.tests.browser import test_table_line_select as lines
from annzarro.tests.browser.test_a_plot_beside_its_settings_is_not_saved import _no_file
from annzarro.tests.browser.test_gene_score_plots import large_page, large_served  # noqa: F401  (fixtures: 60 cells with a signature, large above 10)
from annzarro.tests.browser.test_image_and_its_recipe import _file, _press, page  # noqa: F401  (a fixture: Chromium and WebKit)
from annzarro.tests.browser.test_large_plot_interact import STORE, _link, _subset, server  # noqa: F401  (a fixture: 200 cells, large above 100)
from annzarro.tests.browser.test_memory_guard import SET_FREE, until
from annzarro.tests.browser.test_panel_set_loads_closed import BTN, _choose_file
from annzarro.tests.browser.table_filter import search
from annzarro.tests.browser.test_table_line_select import large_server  # noqa: F401  (a fixture: 200 cells, large above 100)
from annzarro.tests.integration.test_export_headless import cli, split_recipe
from annzarro.tests.ui_helpers import wait_until_settled

PLOT, TABLE = "cell-plot-L", "cell-table-L"
SAID = "Table filter not applied: large plot"
TAG = f".tile[data-tile-id='{PLOT}'] .ps-tag[data-tag='table-large']"
#: how many cells the plot draws, and whether as a large one
DRAWN = """(id) => { const g = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`); if (!g || !g._fullLayout) return null;
    return [!!g.__isLarge, g._fullData.filter((t) => t.name !== 'Focused cell' && t.meta !== 'az-focus').reduce((n, t) => n + (t.x ? t.x.length : 0), 0)]; }"""
ROWS = f"() => PanelManager.getPanel('{TABLE}').getConfig().currentEntries.length"


def _opened(page, server, search="5", normal=False):  # noqa: F811
    page.goto(_link(server, table_filter=True, search=search))
    until(page, DRAWN, PLOT)
    if normal:
        page.locator(f".tile[data-tile-id='{PLOT}'] .ps-tag[data-tag='large']").click()
        page.locator(".ps-pop button").filter(has_text="Draw as normal plot").filter(visible=True).first.click()
        until(page, f"(id) => {{ const d = ({DRAWN})(id); return d && !d[0]; }}", PLOT)
    wait_until_settled(page)


def _stop(page, tag):  # noqa: F811
    page.evaluate(SET_FREE, 8e9)      # "As shown" was offered under a full memory: the plot could not be drawn again
    page.locator(tag).click()
    page.locator(".ps-pop button").filter(has_text="Stop filtering").filter(visible=True).first.click()
    until(page, "(s) => !document.querySelector(s)", tag)


def _recipe(page):  # noqa: F811
    with page.expect_download(timeout=60000) as got:
        _press(page, PLOT, "png", "full")
    page.keyboard.press("Escape")
    return split_recipe(_file(got), "png")[1]["panel_set"]["view"]["layout"]["panelConfigs"][PLOT]


@pytest.mark.parametrize("how", ["full", "shown", "camera", "copy"])
def test_it_is_said_openly_and_no_file_is_made_until_the_filter_is_off(page, server, how):  # noqa: F811
    _opened(page, server)
    assert page.locator(TAG).is_visible() and page.locator(TAG).inner_text().strip().startswith(SAID)
    _no_file(page, "png", how, plot=PLOT, says=SAID)
    _stop(page, TAG)
    wait_until_settled(page)
    assert _recipe(page)["tableFilter"] == "none" and page.evaluate(DRAWN, PLOT)[1] >= 200


def test_with_fewer_cells_the_filter_counts_again_by_itself_and_with_all_it_is_said_again(page, server):  # noqa: F811
    _opened(page, server)
    _subset(page, 100)
    until(page, f"(id) => {{ const d = ({DRAWN})(id); return d && !d[0]; }}", PLOT)
    wait_until_settled(page)
    rows = page.evaluate(ROWS)
    assert 0 < rows < 100 and page.locator(TAG).count() == 0
    until(page, f"([id, n]) => ({DRAWN})(id)[1] === n", [PLOT, rows])
    assert _recipe(page)["tableFilter"] == TABLE
    _subset(page, "all")
    until(page, f"(id) => ({DRAWN})(id)?.[0]", PLOT)
    wait_until_settled(page)
    assert page.locator(TAG).is_visible()
    _no_file(page, plot=PLOT, says=SAID)


def test_a_normal_plot_of_as_many_cells_says_it_too_and_exports_once_the_filter_is_off(page, server):  # noqa: F811
    _opened(page, server, normal=True)
    assert page.locator(TAG).is_visible() and page.evaluate(DRAWN, PLOT) == [False, 200], "every cell, not the rows of a table that cannot list them"
    _no_file(page, plot=PLOT, says=SAID)
    _stop(page, TAG)
    wait_until_settled(page)
    assert _recipe(page)["tableFilter"] == "none" and page.evaluate(DRAWN, PLOT) == [False, 200]


@pytest.mark.parametrize("normal", [False, True], ids=["large", "normal"])
def test_a_filter_given_later_is_said_at_once(page, server, normal):  # noqa: F811
    """The Table control is off at this size; a line drawn on the plot sets it all the same, by the control's own change (line-select-ui.js linkPlot)."""
    _opened(page, server, normal=normal)
    _stop(page, TAG)
    wait_until_settled(page)
    page.evaluate("([p, t]) => { const s = document.querySelector(`.tile[data-tile-id='${p}'] select.table-filter-select`); s.value = t; jQuery(s).trigger('change'); }", [PLOT, TABLE])
    page.locator(TAG).wait_for(state="visible", timeout=30000)
    wait_until_settled(page)
    large, drawn = page.evaluate(DRAWN, PLOT)
    assert large is not normal and drawn >= 200, "every cell (the focused one may be drawn once more)"
    _no_file(page, plot=PLOT, says=SAID)


def test_a_table_that_filters_nothing_is_no_reason(page, server):  # noqa: F811
    """Such a plot shows just what is asked for. With a search in the table it is said, without it no more."""
    _opened(page, server, search=None)
    assert page.locator(TAG).count() == 0 and _recipe(page)["tableFilter"] == TABLE
    for text in ("5", ""):
        _subset(page, 100)
        until(page, f"(id) => {{ const d = ({DRAWN})(id); return d && !d[0]; }}", PLOT)
        wait_until_settled(page)
        search(page, TABLE, text)
        until(page, f"([id, all]) => (({ROWS})() === 100) === all", [PLOT, not text])
        wait_until_settled(page)
        _subset(page, "all")
        until(page, f"(id) => ({DRAWN})(id)?.[0]", PLOT)
        wait_until_settled(page)
        assert page.locator(TAG).count() == (1 if text else 0), text
    assert _recipe(page)["tableFilter"] == TABLE


@pytest.mark.parametrize("named, text", [(True, "5"), (True, None), (False, None)], ids=["with a filter", "a table that filters nothing", "without one"])
def test_the_command_ends_with_the_reason(page, server, tmp_path, named, text):  # noqa: F811
    """The link of such a view: no picture of every cell under the name of a filter."""
    if page.context.browser.browser_type.name != "chromium":
        pytest.skip("the command starts its own browser: once is enough")
    config = tmp_path / "large.yaml"
    config.write_text("ui:\n  defaults:\n    large_plot_points: 100\n    three_d_max_points: 0\n")
    done = cli([STORE, "--panel-set", _link(server, table_filter=named, search=text), "--panel", PLOT, "--out", str(tmp_path / "o"), "--config", str(config), "--json"], tmp_path)
    files = list((tmp_path / "o").glob("*.png")) if (tmp_path / "o").exists() else []
    if named and text:
        assert done.returncode != 0 and not files and SAID in done.stderr + done.stdout and "Stop filtering" in done.stderr + done.stdout, (done.returncode, done.stderr[-600:])
    else:
        assert done.returncode == 0 and files, (done.returncode, done.stderr[-600:], json.dumps([str(f) for f in files]))


def test_a_table_filtered_by_a_gene_score_is_said_as_well(large_page, large_served):  # noqa: F811
    """The table is too large itself: the plot says the one sentence of a large plot, whatever the table waits for."""
    plot, tag = "cell-plot-C", TAG.replace(PLOT, "cell-plot-C")
    tables._open(large_page, large_served, table=tables._table(searchBuilderConfig={"logic": "AND", "criteria": [tables.FILTERED]}), plots=(tables._plot(),), wait=False)      # its table lists nothing at this size
    until(large_page, f"(id) => ({DRAWN})(id)?.[0]", plot)
    wait_until_settled(large_page)
    assert large_page.locator(tag).inner_text().strip().startswith(SAID)
    _no_file(large_page, plot=plot, says=SAID)
    _stop(large_page, tag)
    wait_until_settled(large_page)
    with large_page.expect_download(timeout=60000) as got:
        _press(large_page, plot, "png", "full")
    assert split_recipe(_file(got), "png")[1]["panel_set"]["view"]["layout"]["panelConfigs"][plot]["tableFilter"] == "none"


def test_a_panel_set_opened_from_a_file_says_it(page, server, tmp_path):  # noqa: F811
    link = _link(server, table_filter=True, search="5")
    view = json.loads(base64.urlsafe_b64decode(link.split("#view=")[1] + "=="))
    path = tmp_path / "large.json"
    path.write_text(json.dumps({"annzarro_panel_set": 1, "name": "large", "view": view, "dataset": {"path": STORE}}))
    page.goto(link.split("#")[0])
    wait_until_settled(page)
    _choose_file(page, path).locator(BTN["full"]).click()
    until(page, f"(id) => ({DRAWN})(id)?.[0]", PLOT)
    wait_until_settled(page)
    assert page.locator(TAG).is_visible()
    _no_file(page, plot=PLOT, says=SAID)


def test_a_table_the_user_closed_counts_as_an_open_one(page, server):  # noqa: F811
    """Closed, its filter goes on counting at fewer cells: so at all of them it is said, and once it is open again too."""
    _opened(page, server)
    page.locator(f".tile[data-tile-id='{TABLE}'] .tile-close").click()
    until(page, "(id) => !document.querySelector(`.tile[data-tile-id='${id}']`)", TABLE)
    wait_until_settled(page)
    assert page.locator(TAG).is_visible()
    _no_file(page, plot=PLOT, says=SAID)
    _subset(page, 100)
    until(page, f"(id) => {{ const d = ({DRAWN})(id); return d && !d[0] && d[1] > 0 && d[1] < 100; }}", PLOT)
    wait_until_settled(page)
    assert page.locator(TAG).count() == 0
    _subset(page, "all")
    until(page, f"(id) => ({DRAWN})(id)?.[0]", PLOT)
    wait_until_settled(page)
    assert page.locator(TAG).is_visible()
    _no_file(page, plot=PLOT, says=SAID)


def test_a_line_drawn_by_the_mouse_on_fewer_cells_is_said_with_all_of_them(page, large_server):  # noqa: F811
    """How most come to it: no line can be drawn on a large plot, for its table lists nothing; it is drawn on a part, and then all cells are chosen."""
    tag = TAG.replace(PLOT, lines.PLOT_A)
    page.goto(lines._link(*large_server))
    until(page, DRAWN, lines.PLOT_A)
    _subset(page, 100)
    lines._settle(page, rows=100)
    wait_until_settled(page)
    lines._arm(page)
    lines._drag(page, (0.1, 0.85), (0.9, 0.2))
    until(page, f"() => {lines._ROWS_JS}() < 100")
    wait_until_settled(page)
    assert page.evaluate("(id) => PanelManager.getPanel(id).getConfig().tableFilter", lines.PLOT_A) == lines.TABLE and page.locator(tag).count() == 0
    _subset(page, "all")
    until(page, f"(id) => ({DRAWN})(id)?.[0]", lines.PLOT_A)
    wait_until_settled(page)
    assert page.locator(tag).is_visible()
    _no_file(page, how="camera", plot=lines.PLOT_A, says=SAID)      # its controls are hidden


@pytest.mark.parametrize("written", [False, True], ids=["its column alone", "finished"])
def test_a_condition_counts_once_it_is_written(page, server, written):  # noqa: F811
    """One of which only the column is chosen lets every row pass, as the line above the table has it."""
    root, view = _link(server, table_filter=True).split("#view=")
    view = json.loads(base64.urlsafe_b64decode(view + "=="))
    half = {"data": "cell_type", "origData": "obs_cell_type_main"}
    view["layout"]["panelConfigs"][TABLE]["searchBuilderConfig"] = {"logic": "AND", "criteria": [{**half, "condition": "=", "type": "string", "value": ["T"]} if written else half]}
    page.goto(root + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("="))
    until(page, DRAWN, PLOT)
    wait_until_settled(page)
    if written:
        assert page.locator(TAG).is_visible()
        _no_file(page, plot=PLOT, says=SAID)
    else:
        assert page.locator(TAG).count() == 0 and _recipe(page)["tableFilter"] == TABLE


#: the table's condition changed as the table itself would, and its own word to the plots
CONDITION = """([id, criteria]) => { const table = PanelManager.getPanel(id); table.updateConfig({ searchBuilderConfig: criteria.length ? { logic: 'AND', criteria } : null });
    PanelManager.notifyPanels('tableFiltered', { id }); }"""


def test_a_condition_set_and_taken_away_under_a_large_plot_that_stands_forced(page, server):  # noqa: F811
    """Forced: at this size the table lists nothing and offers no filter to the user, so the page makes the change. The plot is not drawn anew."""
    _opened(page, server, search=None)
    assert page.locator(f".tile[data-tile-id='{TABLE}'] .az-filter-btn").count() == 0, "the user has no filter to press at this size"
    assert page.locator(TAG).count() == 0
    page.evaluate("(id) => { document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`)._stood = true; }", PLOT)
    page.evaluate(CONDITION, [TABLE, [{"data": "cell_type", "origData": "obs_cell_type_main", "condition": "=", "type": "string", "value": ["T"]}]])
    page.locator(TAG).wait_for(state="visible", timeout=30000)
    wait_until_settled(page)
    _no_file(page, plot=PLOT, says=SAID)
    page.evaluate(CONDITION, [TABLE, []])
    until(page, "(s) => !document.querySelector(s)", TAG)
    wait_until_settled(page)
    assert _recipe(page)["tableFilter"] == TABLE
    assert page.evaluate("(id) => document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`)._stood === true", PLOT), "the same plot stands"

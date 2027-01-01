"""Other cells are chosen while a plot below the window waits for its values, which are computed once somebody scrolls there.

The change ends all the same: the plot in the window shows the cells, follows its table and may be saved; the one below is not saved with the
cells of before, is reached by each later change, and shows the last one's cells once it is seen.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json

import pytest

from annzarro.tests.browser.test_a_cancel_once_the_other_cells_are_there import _press_cancel
from annzarro.tests.browser.test_condition_names import DATA, browser, page, served  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_condition_other_cells import OF_KIND
from annzarro.tests.browser.test_gene_score_plots import SIG, _set_subset, _sig, _url
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.test_open_link import _inflate
from annzarro.tests.browser.waits import _wait, expect_stays

P, Q, T, GA, OF = "cell-plot-P", "cell-plot-Q", "cell-table-T", "cell-grouping-A", "cell-grouping-B"
AXES = {"z": None, "x": {"type": "obs", "key": "pseudotime", "column": ""}, "y": {"type": "obs", "key": "depth", "column": ""}}
COLORS = {"a score": {"type": "gene-score", "key": SIG, "column": "mean"}, "a grouping": {"type": "cell-group", "key": GA, "column": ""},
          "a grouping of the table": {"type": "cell-group", "key": OF, "column": ""}}
#: [name, color] of each cell drawn at a place
DRAWN = """(id) => (document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`)?.data || []).filter((t) => !/Focused/.test(t.name || '')).flatMap((t) => {
    const color = t.marker?.color, one = typeof color === 'string' || color === undefined || color === null;
    return Array.from(t.x || [], (x, i) => [String(Array.isArray(t.customdata?.[i]) ? t.customdata[i][0] : t.customdata?.[i]), one ? `${t.name} ${color}` : Number(color[i]).toPrecision(6), x, t.y[i]]).filter(([, , x, y]) => Number.isFinite(x) && Number.isFinite(y)).map((of) => of.slice(0, 2)); })"""
CELLS = "async () => Array.from((await import('/static/js/data-manager.js')).DataManager.getCells())"
MAY_NOT_BE_SAVED = "async (id) => (await import('/static/js/utils/load-scope.js')).notFinal(id && document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`))"
SEEN = "(id) => { const r = document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`)?.getBoundingClientRect(); return !!r && r.top < innerHeight && r.bottom > 0; }"
FILTER = """(low) => { const t = jQuery('.dataTables_scrollBody table').DataTable(); t.searchBuilder.rebuild({ logic: 'AND', criteria: [{ condition: '>', data: 'depth', origData: 'obs_depth_main', type: 'num', value: [low] }] }); t.draw(); }"""
PLACED = DATA.obs["pseudotime"].notna() & DATA.obs["depth"].notna()


def _open(page, served, color, **more):  # noqa: F811
    page.set_viewport_size({"width": 1400, "height": 900})
    page.emulate_media(reduced_motion="reduce")
    panels = {P: {"id": P, "title": "In sight", **AXES, "color": {"type": "none", "key": "", "column": ""}, "tableFilter": T, "removeNonTableEntries": True},
              T: {"id": T, "title": "Cells", "columns": [{"type": "obs", "key": "depth", "column": ""}]},
              Q: {"id": Q, "title": "Below", **AXES, "color": COLORS[color], **more}, SIG: _sig(tuple(DATA.var_names[:2])),
              GA: {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [OF_KIND]},
              OF: {"id": OF, "title": "Of the table", "version": 1, "partitionings": [{"source": {"type": "table", "key": T}}]}}
    front, enc = _url(served, [P, T, Q], panels).split("#view=")
    view = json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)))
    view["layout"]["hierarchy"] = [{"type": "tile", "id": one, "controlsVisible": True} for one in (P, T, Q)]
    page.goto(front + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("="))
    page.wait_for_selector(f'.tile[data-tile-id="{Q}"]', state="attached")
    page.add_style_tag(content=".tile { flex: 0 0 100% !important; width: 100% !important; max-width: 100% !important; grid-column: 1 / -1 !important; height: 700px !important; }")
    _wait(page, lambda: page.locator('.js-plotly-plot').count() == 2, "both plots are made", timeout=30)
    _see(page, Q)
    _is_right(page, Q)          # it has a picture to keep
    _see(page, P)
    _is_right(page, P)


def _see(page, pid):  # noqa: F811
    other = P if pid == Q else Q
    page.locator(f'.tile[data-tile-id="{pid}"]').evaluate("(t) => t.scrollIntoView({ block: 'center', behavior: 'instant' })")
    _wait(page, lambda: page.evaluate(SEEN, pid) and not page.evaluate(SEEN, other), f"{pid} is in the window and {other} is not")


def _due(page, low=None):  # noqa: F811
    of = DATA.obs.loc[page.evaluate(CELLS)]
    return sorted(of.index[PLACED.loc[of.index] & (True if low is None else of["depth"] > low)])


def _is_right(page, pid, low=None, cells=None):  # noqa: F811
    """The plot shows exactly the page's cells (with a place, and that pass) and may be saved."""
    def right():
        return (cells is None or len(page.evaluate(CELLS)) == cells) and sorted(c for c, _ in page.evaluate(DRAWN, pid)) == _due(page, low) and page.evaluate(MAY_NOT_BE_SAVED, pid) == ""
    try:
        _wait(page, right, pid, timeout=20)
    except AssertionError:
        drawn = {c for c, _ in page.evaluate(DRAWN, pid)}
        raise AssertionError(f"{pid} draws {len(drawn)}, {len(drawn & set(_due(page, low)))} of them of the {len(_due(page, low))} due; the page has {len(page.evaluate(CELLS))} cells; "
                             f"not saved, for: {page.evaluate(MAY_NOT_BE_SAVED, pid)!r}") from None


def _rests(page):  # noqa: F811
    """The plot below was not computed, and is not saved with the cells of before."""
    assert not page.evaluate(SEEN, Q)
    assert page.evaluate(MAY_NOT_BE_SAVED, Q), "it does not show the cells of the page, and may not be saved"
    _wait(page, lambda: page.locator(f".tile[data-tile-id='{Q}'] .ps-tag[data-tag='wait']").count(), "and says so itself", timeout=5)


def _in_the_table_are_those_that_pass(page, low):  # noqa: F811
    """By the data: a grouping of the table has the cells that pass its filter in one group, the others in the other."""
    drawn = page.evaluate(DRAWN, Q)
    wrong = [cell for cell, of in drawn if of.startswith("in Cells") != bool(DATA.obs["depth"][cell] > low)]
    assert len(drawn) > 100 and not wrong, (len(drawn), wrong[:5])


def _saved(page):  # noqa: F811
    """(conditions of the table's filter, cells chosen) of the view in the address, or None."""
    if "#view=z1." not in page.url:
        return None
    view = _inflate(page.url)
    return len((view["layout"]["panelConfigs"][T].get("searchBuilderConfig") or {}).get("criteria") or []), (view.get("subset") or {}).get("n")


def _opened_anew_it_is_the_same(page, conditions=0):  # noqa: F811
    """The view is saved in the address, as it is now with the table's filter; opened from there, every plot is seen at once."""
    here = sorted(page.evaluate(DRAWN, Q))
    _wait(page, lambda: _saved(page) == (conditions, len(page.evaluate(CELLS))), "the address has the view as it is")
    link = page.url
    page.goto("about:blank")
    page.set_viewport_size({"width": 1400, "height": 4000})
    page.goto(link)
    page.wait_for_selector(f'.tile[data-tile-id="{Q}"]', state="attached")
    try:
        _wait(page, lambda: sorted(page.evaluate(DRAWN, Q)) == here, "a view opened anew has the same colors")
    except AssertionError:
        new = sorted(page.evaluate(DRAWN, Q))
        raise AssertionError(f"{len(here)} here, {len(new)} in a new view; other in one of them: {[one for one in here if one not in new][:4]} {[one for one in new if one not in here][:4]}") from None


@pytest.mark.parametrize("color", list(COLORS))
def test_the_plot_in_the_window_shows_the_cells_and_follows_its_table(page, served, color):  # noqa: F811
    _open(page, served, color)
    _set_subset(page, True, 400)
    _is_right(page, P, cells=400)
    _rests(page)
    page.evaluate(FILTER, "1")
    _is_right(page, P, low=1, cells=400)
    _rests(page)
    _see(page, Q)
    _is_right(page, Q, cells=400)
    if color == "a grouping of the table":
        _in_the_table_are_those_that_pass(page, 1)
    _opened_anew_it_is_the_same(page, conditions=1)


def test_a_plot_below_that_takes_the_tables_filter_has_it_as_it_is_when_it_is_seen(page, served):  # noqa: F811
    _open(page, served, "a score", tableFilter=T, removeNonTableEntries=True)
    _set_subset(page, True, 400)
    _is_right(page, P, cells=400)
    for low in ("0.5", "1"):
        page.evaluate(FILTER, low)
        _is_right(page, P, low=float(low), cells=400)
    _rests(page)
    _see(page, Q)
    _is_right(page, Q, low=1, cells=400)


@pytest.mark.parametrize("color", ["a score", "a grouping of the table"])
def test_of_two_changes_before_it_is_seen_the_last_ones_cells_are_drawn(page, served, color):  # noqa: F811
    _open(page, served, color)
    for n in (400, 500):
        _set_subset(page, True, n)
        _is_right(page, P, cells=n)
    _rests(page)
    _see(page, Q)
    _is_right(page, Q, cells=500)
    _opened_anew_it_is_the_same(page)


def test_undo_and_the_next_part_reach_the_plot_that_waits(page, served):  # noqa: F811
    _open(page, served, "a score")
    _set_subset(page, True, 400)
    _is_right(page, P, cells=400)
    first = page.evaluate(CELLS)
    page.click("#subset-part-next")
    _wait(page, lambda: page.evaluate(CELLS) != first, "the next part")
    _is_right(page, P, cells=400)
    _rests(page)
    page.go_back()
    _wait(page, lambda: page.evaluate(CELLS) == first, "the part before")
    _is_right(page, P, cells=400)
    _rests(page)
    _see(page, Q)
    _is_right(page, Q, cells=400)


def test_a_change_that_is_canceled_leaves_it_the_cells_that_stand(page, served):  # noqa: F811
    _open(page, served, "a score")
    _set_subset(page, True, 400)
    _is_right(page, P, cells=400)
    held = []
    page.route("**/data/subset*", lambda route: held.append(route))
    _set_subset(page, True, 500)
    _wait(page, lambda: held, "the other cells are asked for")
    _press_cancel(page, f'.tile[data-tile-id="{P}"]')
    page.unroute("**/data/subset*")         # lets go of what it held
    _is_right(page, P, cells=400)
    _see(page, Q)
    _is_right(page, Q, cells=400)


def test_a_refresh_ends_too(page, served):  # noqa: F811
    _open(page, served, "a score")
    _set_subset(page, True, 400)
    _is_right(page, P, cells=400)
    page.click("#refresh-dataset")
    _wait(page, lambda: page.evaluate("() => !document.querySelector('#refresh-dataset').disabled"), "the Refresh is over")
    _is_right(page, P, cells=400)
    expect_stays(lambda: not page.evaluate(SEEN, Q), "nobody scrolled", page=page, seconds=0.5)
    _see(page, Q)
    _is_right(page, Q, cells=400)


def test_seen_while_the_others_still_draw_it_is_drawn_with_them(page, served):  # noqa: F811
    _open(page, served, "a score")
    _set_subset(page, True, 400)
    _see(page, Q)
    _is_right(page, Q, cells=400)
    _see(page, P)
    _is_right(page, P, cells=400)


def test_a_view_saved_while_it_waits_opens_with_the_cells_and_the_filter(page, served):  # noqa: F811
    _open(page, served, "a grouping of the table")
    _set_subset(page, True, 400)
    _is_right(page, P, cells=400)
    page.evaluate(FILTER, "1")
    _is_right(page, P, low=1, cells=400)
    _rests(page)
    _wait(page, lambda: _saved(page) == (1, 400), "the address has both")
    link = page.url
    page.goto("about:blank")
    page.set_viewport_size({"width": 1400, "height": 4000})
    page.goto(link)
    page.wait_for_selector(f'.tile[data-tile-id="{Q}"]', state="attached")
    _is_right(page, Q, cells=400)
    _is_right(page, P, low=1, cells=400)
    _in_the_table_are_those_that_pass(page, 1)


def test_two_filters_of_the_table_that_colors_it_before_it_is_seen(page, served):  # noqa: F811
    _open(page, served, "a grouping of the table")
    for low in ("0.5", "1"):
        page.evaluate(FILTER, low)
        _is_right(page, P, low=float(low))
    _rests(page)
    _see(page, Q)
    _is_right(page, Q)
    _in_the_table_are_those_that_pass(page, 1)


def test_a_step_back_in_another_plot_leaves_it_the_rows_as_they_are(page, served):  # noqa: F811
    """The step stops what loads on the page: the plot below, told of the table's rows before it, is told again."""
    _open(page, served, "a grouping of the table")
    page.evaluate(FILTER, "1")
    _is_right(page, P, low=1)
    _rests(page)
    _wait(page, lambda: (_saved(page) or [0])[0] == 1, "the address has the filter: the next change is a step of its own")
    lit = "(id) => window.PanelManager.getPanel(id).getConfig().highlightFocusedCell"
    before, link = page.evaluate(lit, P), page.url
    page.locator(f'.tile[data-tile-id="{P}"] button[id^="highlight-focused-cell-"]').evaluate("(b) => b.click()")
    _wait(page, lambda: page.evaluate(lit, P) != before and page.url != link, "a step of the history")
    page.go_back()
    _wait(page, lambda: page.evaluate(lit, P) == before, "the step is taken back")
    _is_right(page, P, low=1)
    _see(page, Q)
    _is_right(page, Q)
    _in_the_table_are_those_that_pass(page, 1)

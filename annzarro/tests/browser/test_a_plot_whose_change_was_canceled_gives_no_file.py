"""Other cells are chosen, and while their plot is being finished a second change is made and canceled: the plot shows the first change and its settings, or
the page's cells, are those of the second. No image is saved of it until it is drawn again: its record would name what its picture does not show.

How a user comes there: many points are drawn for a second or more, the next change is made meanwhile, and Cancel ends both. The rows let the first step after
the drawing end late, as it does by itself where the browser changes every point of a large figure, and hold what the second change reads, as a slow store does.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.loading_helpers import press
from annzarro.tests.browser.test_a_cancel_once_the_other_cells_are_there import _held
from annzarro.tests.browser.test_a_plot_beside_its_settings_is_not_saved import ASKED, FOCUS, RANGES, WHY, _cancel, _load, _some_cells
from annzarro.tests.browser.test_a_plot_that_is_drawn_is_finished import LATE, NOW, TAGS, _cancel_the_change, _open_first, _tile
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture: every engine)
from annzarro.tests.browser.test_image_and_its_recipe import A, GENE, GROUP, KINDS, T, _open, _press, _quiet, server  # noqa: F401  (server: a fixture)
from annzarro.tests.browser.test_names_are_of_the_values_drawn import PARTS
from annzarro.tests.browser.test_rapid_changes import large_server  # noqa: F401  (a fixture: large above 100 cells)
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

COLOR = "select.axis-key-select[data-axis='color']"
PLOT = {**KINDS[A], "color": {"type": "obs", "key": "cell_type", "column": ""}}
#: the plot shows the color of its settings, and as many cells as the page has
SHOWS = """async (id) => { const { DataManager } = await import('/static/js/data-manager.js'), gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    return gd.__azDrawnSources.color.key === window.PanelManager.getPanel(id).getConfig().color.key && gd._pointCount === DataManager.getCells().length
        && gd.data.reduce((n, t) => n + (Array.isArray(t.customdata) || t.meta === 'az-points' ? t.x.length : 0), 0) === DataManager.getCells().length; }"""
#: the second load waits before it asks for a value: for what the dataset holds, as after a Refresh
HOLD_THE_STRUCTURE = """async () => { const { DataManager } = await import('/static/js/data-manager.js'), read = DataManager.getDatasetStructure; window.__waits = 0;
    const go = new Promise((done) => { window.__structure = () => { DataManager.getDatasetStructure = read; done(); }; });
    DataManager.getDatasetStructure = async function (...args) { window.__waits += 1; await go; return read.apply(this, args); }; }"""
SECOND = ["another color", "other cells", "other cells, before their values are asked for"]


def _second_change(page, what, cells):  # noqa: F811
    """The change, made and on its way. Returns what lets its answers come."""
    if what == "another color":
        release, asked = _held(page, r"/data/obs\b")
        page.select_option(f"{_tile(A)} {COLOR}", "leiden")
        _wait(page, lambda: asked, "the case: the color is being read")
        return release
    if what == "other cells":
        release, asked = _held(page, r"/data/(obs|obsm|layer)\b")
        _some_cells(page, cells)
        _wait(page, lambda: asked and page.evaluate(NOW) == cells, "the case: the page has the cells, their values are being read")
        return release
    _some_cells(page, cells, HOLD_THE_STRUCTURE)
    _wait(page, lambda: page.evaluate("() => window.__waits") and page.evaluate(NOW) == cells, "the case: the plot's load has begun and asked for nothing")
    return lambda: page.evaluate("() => window.__structure()")


def _refused(page):  # noqa: F811
    """At once, while the plot is being finished: the user's own press, and Copy: no file, and a word at the plot."""
    files = []
    page.on("download", lambda one: files.append(one))
    _press(page, A, "png", "full")
    _wait(page, lambda: files or "export" in page.evaluate(TAGS, A), "a file or a word", timeout=20)
    assert not files, "AT THE QUESTION, at once: a file of a plot that does not show its last change"
    page.locator("[data-popover='plot-options'] .az-pop-copy-btn").first.click()
    _wait(page, lambda: any(said.startswith("Not copied") for said in page.evaluate(TAGS, A).values()), "AT THE QUESTION, at once: Copy is refused as well")
    page.keyboard.press("Escape")


def _refused_at_rest(page):  # noqa: F811
    """What every way of saving asks first gives the reason; and the user's own press gives no file."""
    files = []
    page.on("download", lambda one: files.append(one))
    _press(page, A, "svg", "full")
    page.keyboard.press("Escape")
    expect_stays(lambda: not files, "AT THE QUESTION, at rest: a file would come within the three seconds a small image takes", page=page, seconds=3)
    assert page.evaluate(ASKED, A) == WHY, "AT THE QUESTION, at rest"


def _right(page):  # noqa: F811
    """A large plot that shows its settings. Its file comes; or it is refused with the reason, as where two whole drawings met: nothing wrong is given.
    Which of the two is printed, to be counted beside a run without the change under test."""
    assert page.evaluate(SHOWS, A), "the case: the plot shows its settings and the page's cells"
    given = page.evaluate(ASKED, A) == ""
    print("A RIGHT LARGE PLOT:", "saved" if given else "refused")
    if given:
        assert _quiet(page)
    else:
        _refused_at_rest(page)


@pytest.mark.parametrize("end", ["canceled", "not canceled"])
@pytest.mark.parametrize("size, what", [("regular", "another color"), *(("large", what) for what in SECOND)])
def test_a_second_change_as_the_first_is_being_drawn(page, server, large_server, size, what, end):  # noqa: F811
    """Other cells as the second change: of a large plot alone. A regular one is finished before the page reads the next cells (the row below)."""
    first, then = (50, 30) if size == "regular" else (150, 120)
    _open_first(page, server if size == "regular" else large_server, {A: PLOT})
    page.evaluate(LATE, "the first step" if size == "regular" else "the drawing")
    _some_cells(page, first)
    page.wait_for_function("() => window.__steps > 0", timeout=60000)
    release = _second_change(page, what, then)
    if end == "canceled":
        press(page, _tile(A), "cancel")
        _refused(page)
    page.evaluate("() => window.__goOn()")
    release()
    wait_until_settled(page)
    if size == "large" and (end != "canceled" or page.evaluate(SHOWS, A)):
        _wait(page, lambda: page.evaluate(SHOWS, A), "the plot shows its settings and the page's cells", timeout=20)
        _right(page)
        return
    if end == "canceled":
        assert not page.evaluate(SHOWS, A), "the case: the plot is not that of its last change"
        _refused_at_rest(page)
        _load(page)
        wait_until_settled(page)
    _wait(page, lambda: page.evaluate(SHOWS, A), "the plot shows its settings and the page's cells", timeout=20)
    assert _quiet(page), "a plot that shows its last change is saved"


def test_other_cells_wait_until_a_regular_plot_of_the_first_is_finished(page, server):  # noqa: F811
    """A guard: the second choice is canceled while it waits: the page keeps the first cells, and the plot is theirs and saved."""
    _open_first(page, server, {A: PLOT})
    page.evaluate(LATE, "the first step")
    _some_cells(page, 50)
    page.wait_for_function("() => window.__steps > 0", timeout=60000)
    _some_cells(page, 30)
    _cancel_the_change(page, A)
    page.evaluate("() => window.__goOn()")
    wait_until_settled(page)
    assert page.evaluate(NOW) == 50, "the case: the second cells did not come"
    _wait(page, lambda: page.evaluate(SHOWS, A), "the plot is that of the page's cells", timeout=20)
    assert page.evaluate(ASKED, A) == "" and _quiet(page)


@pytest.mark.parametrize("size", ["regular", "large"])
def test_a_plot_whose_settings_were_filled_in_is_saved(page, server, large_server, size):  # noqa: F811
    """A guard: axes without a column and a color that follows the gene in focus: the load writes them, and that is no change the plot does not show."""
    _open_first(page, server if size == "regular" else large_server, {A: {**PLOT, "x": {"type": "obsm", "key": "X_umap"}, "y": {"type": "obsm", "key": "X_umap"}, "color": {"type": "layer", "key": "X", "column": "GENE004"}}},
                constants={"focusedGene": "GENE002"})
    assert page.evaluate("(id) => { const c = window.PanelManager.getPanel(id).getConfig(); return [!!c.x.column, !!c.y.column, c.color.column]; }", A) == [True, True, "GENE002"], "the case: the load has written them"
    assert _quiet(page)


RANGE = """(id) => { const bar = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`).data.map((t) => t.marker).find((m) => m && m.colorbar), c = window.PanelManager.getPanel(id).getConfig();
    return [bar ? [bar.cmin, bar.cmax] : null, [c.colorMin ?? null, c.colorMax ?? null]]; }"""


@pytest.mark.parametrize("end", ["canceled", "not canceled"])
@pytest.mark.parametrize("size", ["regular", "large"])
def test_another_color_and_the_one_of_before_as_other_cells_are_being_drawn(page, server, large_server, size, end):  # noqa: F811
    """Another color costs the limits the user had typed; the one of before, chosen again and canceled, leaves its name right and the old limits at the bar."""
    counts = {"type": "obs", "key": "total_counts", "column": ""}
    _open_first(page, server if size == "regular" else large_server, {A: {**PLOT, "color": counts, "colorMin": 1500, "colorMax": 4000}})
    assert page.evaluate(RANGE, A) == [[1500, 4000], [1500, 4000]], "the case: limits of the user's own"
    page.evaluate(LATE, "the first step" if size == "regular" else "the drawing")
    _some_cells(page, 50 if size == "regular" else 150)
    page.wait_for_function("() => window.__steps > 0", timeout=60000)
    release, _ = _held(page, r"/data/obs\b")
    for color in ("leiden", "total_counts"):
        page.select_option(f"{_tile(A)} {COLOR}", color)
    _wait(page, lambda: page.evaluate(RANGE, A)[1] == [None, None], "the case: the limits are gone from the settings")
    if end == "canceled":
        press(page, _tile(A), "cancel")
    page.evaluate("() => window.__goOn()")
    release()
    wait_until_settled(page)
    if size == "large" and (end != "canceled" or page.evaluate(RANGE, A)[0] != [1500, 4000]):
        _wait(page, lambda: page.evaluate(RANGE, A)[0] != [1500, 4000], "the bar has the range of its values", timeout=20)
        _right(page)
        return
    if end == "canceled":
        assert page.evaluate(RANGE, A) == [[1500, 4000], [None, None]], "the case: the bar has the limits of before"
        _refused_at_rest(page)
        _load(page)
        wait_until_settled(page)
    _wait(page, lambda: page.evaluate(RANGE, A)[0] != [1500, 4000], "the bar has the range of its values", timeout=20)
    assert _quiet(page), "a plot that shows its last change is saved"


#: how many loads of a part of the plot are under way
READING = "async (id) => (await import('/static/js/utils/load-scope.js')).pendingPartial(document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`))"
STRONG = {**PLOT, "color": {"type": "obs", "key": "total_counts", "column": ""}, "sortByColor": True}


def _shows(page):  # noqa: F811
    """The plot shows its color, the page's cells, and no limits that are not set."""
    (bar, limits) = page.evaluate(RANGE, A)
    return page.evaluate(SHOWS, A) and (limits != [None, None] or bar != [1500, 4000])


@pytest.mark.parametrize("what", ["another color", "another color and the one of before"])
@pytest.mark.parametrize("late", ["the first step", "the last step", "the drawing"], ids=["regular, first step", "regular, last step", "large"])
def test_a_color_that_had_come_before_the_cancel(page, server, large_server, late, what):  # noqa: F811
    """Nothing is held back: the color has been read and waits for the plot to be finished as the user presses Cancel. Nobody draws it then. A large plot is
    drawn whole for it: it is right, and saved, or it is refused."""
    large = late == "the drawing"
    _open_first(page, large_server if large else server, {A: {**STRONG, "colorMin": 1500, "colorMax": 4000}})
    page.evaluate(LATE, late)
    _some_cells(page, 150 if large else 50)
    page.wait_for_function("() => window.__steps > 0", timeout=60000)
    with page.expect_response(lambda one: "/data/obs" in one.url and "leiden" in one.url + (one.request.post_data or "")):
        page.select_option(f"{_tile(A)} {COLOR}", "leiden")
    _wait(page, lambda: page.evaluate(READING, A) == 0, "the color has come")
    if what != "another color":
        page.select_option(f"{_tile(A)} {COLOR}", "total_counts")
        _wait(page, lambda: page.evaluate(RANGE, A)[1] == [None, None] and page.evaluate(READING, A) == 0, "the one of before has come, without the limits")
    press(page, _tile(A), "cancel")
    page.evaluate("() => window.__goOn()")
    wait_until_settled(page)
    if not large:
        assert not _shows(page), "the case: the plot is not that of its settings"
    if _shows(page):
        _right(page)
        return
    _refused_at_rest(page)
    _load(page)
    wait_until_settled(page)
    _wait(page, lambda: _shows(page), "Load: the plot shows its settings", timeout=20)
    assert _quiet(page), "and is saved"


def test_a_load_that_was_canceled_before_leaves_its_word_and_the_limits_are_asked_all_the_same(page, server):  # noqa: F811
    """Other cells are chosen and canceled before their plot is made, and Load is pressed. As that plot is being finished, another color and the one of before
    come, and Cancel: the word that still stands from the first Cancel knows nothing of the limits."""
    _open_first(page, server, {A: {**STRONG, "colorMin": 1500, "colorMax": 4000}})
    release, asked = _held(page, r"/data/(obs|obsm|layer)\b")
    _some_cells(page, 50)
    _wait(page, lambda: asked and page.evaluate(NOW) == 50, "the case: the values of the other cells are being read")
    press(page, _tile(A), "cancel")
    release()
    wait_until_settled(page)
    assert page.evaluate(ASKED, A) == WHY and page.evaluate(RANGE, A) == [[1500, 4000], [1500, 4000]], "the case: a word stands, and the limits are the user's"
    page.evaluate(LATE, "the first step")
    _load(page)
    page.wait_for_function("() => window.__steps > 0", timeout=60000)
    for color, limits in (("leiden", None), ("total_counts", [None, None])):
        page.select_option(f"{_tile(A)} {COLOR}", color)
        _wait(page, lambda: page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().color.key", A) == color
              and (limits is None or page.evaluate(RANGE, A)[1] == limits) and page.evaluate(READING, A) == 0, "the color has come")
    press(page, _tile(A), "cancel")
    page.evaluate("() => window.__goOn()")
    wait_until_settled(page)
    assert page.evaluate(SHOWS, A) and page.evaluate(RANGE, A) == [[1500, 4000], [None, None]], "the case: the right cells and color, and the limits of before"
    _refused_at_rest(page)
    _load(page)
    wait_until_settled(page)
    _wait(page, lambda: _shows(page), "Load: the plot shows its settings", timeout=20)
    assert _quiet(page), "and is saved"


@pytest.mark.parametrize("kind", ["limits that were typed", "no limits", "a gene that follows the focus"])
@pytest.mark.parametrize("size", ["regular", "large"])
def test_a_plot_canceled_with_nothing_else_changed_is_saved(page, server, large_server, size, kind):  # noqa: F811
    """A guard: Cancel as the plot is being finished, and its settings are those it was drawn with."""
    more = {"limits that were typed": {"colorMin": 1500, "colorMax": 4000}, "no limits": {}, "a gene that follows the focus": {"color": {"type": "layer", "key": "X", "column": "GENE004"}}}
    _open_first(page, server if size == "regular" else large_server, {A: {**STRONG, **more[kind]}}, constants={"focusedGene": "GENE002"})
    page.evaluate(LATE, "the first step" if size == "regular" else "the drawing")
    _some_cells(page, 50 if size == "regular" else 150)
    page.wait_for_function("() => window.__steps > 0", timeout=60000)
    press(page, _tile(A), "cancel")
    page.evaluate("() => window.__goOn()")
    wait_until_settled(page)
    assert page.evaluate(SHOWS, A), "the case: the plot shows its settings and the page's cells"
    assert page.evaluate(ASKED, A) == "", "AT THE QUESTION: a right plot is not refused"
    assert _quiet(page)


#: how a right plot comes to the range of its colors: each is asked while the word of a canceled color still stands
KIND = {**RANGES, "no limits": {}, "a gene that follows the focus": {"color": {"type": "layer", "key": "X", "column": "GENE000"}}, "a table's filter": {"tableFilter": T}}


@pytest.mark.parametrize("kind", KIND)
def test_a_right_plot_is_saved_once_it_is_drawn_whole(page, server, kind):  # noqa: F811
    """A guard: another gene is canceled, and Load draws the plot whole with it: nothing the page reckons itself holds its image back."""
    page.goto(server[0])
    link = _open(page, server, {A: {**KINDS[A], **KIND[kind]}, T: {"title": "Table", "columns": [GROUP], "searchText": "NK cell"}}, constants={"focusedGene": "GENE000"})
    page.goto("about:blank")
    page.goto(link)
    page.wait_for_function("(id) => !!document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`)?.calcdata", arg=A, timeout=60000)
    wait_until_settled(page)
    _quiet(page)
    other = {"color": {**GENE, **KIND[kind].get("color", {}), "column": "GENE005", "locked": True}}
    _cancel(page, lambda: page.evaluate(FOCUS, "GENE005") if "follows" in kind else page.evaluate(PARTS, [A, other]))
    assert page.evaluate(ASKED, A) == WHY, "the case: the word of the canceled color stands"
    _load(page)
    wait_until_settled(page)
    assert page.evaluate(ASKED, A) == "", "AT THE QUESTION: a right plot is not refused"
    assert _quiet(page)

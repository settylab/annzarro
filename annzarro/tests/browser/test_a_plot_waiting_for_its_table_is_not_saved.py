"""A Cell-Gene Plot takes its genes from a table, or a Cell Plot its color, and the table's column is still on its way: until the table can be read
Export and Copy say so and make no file, as they do for a plot that waits for new values of a table. A plot that no longer reads the table waits for nothing.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import json
import re

import pytest

from annzarro.tests.browser.table_columns import remove_column
from annzarro.tests.browser.test_a_filter_that_cannot_be_read import browser  # noqa: F401 (fixture)
from annzarro.tests.browser.test_a_plot_beside_its_settings_is_not_saved import _no_file
from annzarro.tests.browser.test_image_and_its_recipe import _file, _press
from annzarro.tests.browser.waits import _wait
from annzarro.tests.integration import present_state as ps
from annzarro.tests.integration import test_page_present_state as state
from annzarro.tests.integration.test_export_headless import split_recipe
from annzarro.tests.ui_helpers import wait_until_settled

PLOT, TABLE, CELLS, BESIDE = ps.DOTS, ps.V, ps.CELLS, "cell-plot-Q"
WAITS = "It waits for new values of Genes 1. Save it again when it is drawn."
WAITS_1 = WAITS.replace("Genes 1", "Table 1")
COLOR = f'.tile[data-tile-id="{CELLS}"] select.axis-key-select[data-axis="color"]'
LOW, EVEN = ps.GENES[:6], ps.GENES[:6:2]
ROWS = """(id) => { const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    return Object.keys(gd?.layout || {}).filter((k) => /axis/.test(k)).flatMap((k) => Array.from(gd.layout[k].ticktext || [])).filter((x) => /^(gene_|Waiting for)/.test(x)); }"""
WHY_NOT = "async (id) => (await import('/static/js/utils/load-scope.js')).notFinal(document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`))"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """The store with a second column of genes, ``kind``: even or odd."""
    work = tmp_path_factory.mktemp("waiting")
    store = ps.write_store(work / "cells.zarr")
    var = ps.zarr_compat.open_group(store, mode="r+")["var"]
    ps._enc(ps.zarr_compat.write_strings(var, "kind", ["odd" if i % 2 else "even" for i in range(ps.N_GENES)]), "string-array", "0.2.0")
    var.attrs["column-order"] = ["set", "kind"]
    ps.zarr_compat.consolidate(store)
    one = state.Server(work, "one", "")
    yield one.root, store
    one.close()


class Genes:
    """A page with ``document``, whose answers about the table's own column are held while ``hold`` is true."""
    plot, column = PLOT, re.compile(r"/data/var(\?|$)")
    names = "gene_|Waiting for|.*(could not be read|is gone|canceled)"            # of the texts in a file, those the test asks about

    def __init__(self, page, server, hold=False, kind=False):
        self.page, self.hold, self.kept = page, hold, []
        page.route(self.column, lambda route: self.kept.append(route) if self.hold else route.continue_())
        document = json.loads(json.dumps(self.document()))
        if kind:
            table = document["view"]["layout"]["panelConfigs"][TABLE]
            table["columns"].append(ps.column("var", "kind"))
            table["searchBuilderConfig"]["criteria"] += ps.rows_where("kind", "var_kind_main", "=", "string", "even")["searchBuilderConfig"]["criteria"]
        page.goto(state.Visit._link(*server, document, self.plot))
        self.opened()

    def document(self):
        return ps.CASES["cellgene-genes-of-table"][0]

    def opened(self):
        self.page.wait_for_function(state.OPENED, arg=self.plot)
        if self.page.is_visible("#open-link-open"):
            self.page.click("#open-link-open")

    def shows(self, *rows):
        _wait(self.page, lambda: self.page.evaluate(ROWS, PLOT) == list(rows), f"the plot shows {rows}")

    def let_go(self, status=None):
        self.hold = False
        for route in self.kept:
            route.fulfill(status=status, json={"error": "refused by the test"}) if status else route.continue_()

    def file(self):
        """The file a press gives: its picture and its settings."""
        if self.plot == CELLS and not self.page.evaluate("() => !!document.createElement('canvas').getContext('webgl')"):
            pytest.skip("NOT ASKED: this browser has no WebGL here, and makes no file of the plot without it")
        with self.page.expect_download(timeout=60000) as got:
            _press(self.page, self.plot, "svg", "full")
        self.page.keyboard.press("Escape")
        return split_recipe(_file(got), "svg")

    def saved(self, rest=True):
        """The words in that file, pressed once the page is at rest, or at once."""
        if rest:
            wait_until_settled(self.page)
        texts = re.findall(r"<text[^>]*>(.*?)</text>", self.file()[0], re.S)
        return sorted({t for t in (re.sub("<[^>]+>", "", x) for x in texts) if re.match(self.names, t)})


@pytest.fixture
def page(browser):  # noqa: F811
    context = browser.new_context(viewport={"width": 1800, "height": 2600}, accept_downloads=True)
    page = context.new_page()
    page.set_default_timeout(45000)
    yield page
    context.close()


@pytest.mark.parametrize("how", ["full", "copy"])
def test_a_plot_just_opened_is_saved_once_its_genes_are_there(page, server, how):
    genes = Genes(page, server, hold=True)
    genes.shows("Waiting for Genes 1.")
    assert genes.kept, "the case: the table's column is on its way"
    _no_file(page, "svg", how, PLOT, WAITS)
    genes.let_go()
    genes.shows(*LOW)
    assert genes.saved() == LOW


@pytest.mark.parametrize("how", ["full", "copy"])
def test_a_filter_brought_back_on_a_column_not_read_yet(page, server, how):
    """The filter on ``kind`` is taken away, the page loaded anew, and Back brings the filter: the plot stands with the genes of before."""
    genes = Genes(page, server, kind=True)
    genes.shows(*EVEN)
    remove_column(page, TABLE, "kind")
    genes.shows(*LOW)
    wait_until_settled(page)
    page.wait_for_function("() => window.history.length > 1 && !location.hash.includes('undefined')")
    page.reload()
    genes.opened()
    genes.shows(*LOW)
    wait_until_settled(page)
    genes.hold = True
    page.evaluate("() => { history.back(); }")
    _wait(page, lambda: genes.kept, "the column is asked for")
    _no_file(page, "svg", how, PLOT, WAITS)
    genes.let_go()
    genes.shows(*EVEN)
    assert genes.saved() == EVEN


def test_redo_while_the_table_is_read_gives_the_picture_at_once(page, server):
    """Undo brings a filter on a column not read yet, Redo takes it away again: nothing is waited for, though the column never came."""
    genes = Genes(page, server, kind=True)
    genes.shows(*EVEN)
    remove_column(page, TABLE, "kind")
    genes.shows(*LOW)
    wait_until_settled(page)
    page.reload()
    genes.opened()
    genes.shows(*LOW)
    wait_until_settled(page)
    genes.hold = True
    page.evaluate("() => { history.back(); }")
    genes.shows("Waiting for Genes 1.")
    assert genes.kept, "the case: the column is on its way"
    page.evaluate("() => { history.forward(); }")
    genes.shows(*LOW)
    assert genes.saved() == LOW


def test_a_table_that_cannot_be_read_keeps_no_plot_waiting(page, server):
    genes = Genes(page, server, hold=True)
    genes.shows("Waiting for Genes 1.")
    assert "Genes 1" in page.evaluate(WHY_NOT, PLOT)
    genes.let_go(status=500)
    _wait(page, lambda: "Genes 1" not in page.evaluate(WHY_NOT, PLOT), "nothing is on its way any more")
    said = genes.saved()
    assert len(said) == 1 and "could not be read" in said[0], f"the image says why it has no genes: {said}"


class Color(Genes):
    """A Cell Plot colored by Table 1 (``population`` is group_b), beside one with no color."""
    plot, column = CELLS, re.compile(r"/data/obs\?.*population")
    names = "(not )?in Table 1$|run_|.*(not available|canceled)"

    def document(self):
        beside = {**ps.cell_plot(color=ps.column("none", "")), "id": BESIDE, "title": "Beside"}
        return ps.panel_set(ps.TABLE, ps.cell_plot(color=ps.column("table", ps.T)), beside)

    def waits(self):
        _wait(self.page, lambda: self.kept, "the table's column is asked for")
        _wait(self.page, lambda: "Table 1" in self.page.evaluate(WHY_NOT, CELLS), "the plot waits for its table")


def test_a_color_changed_while_its_table_is_read_waits_for_nothing(page, server):
    """What the plot read of the table counts only while its color is the table: the picture by a column is saved at once, and after the table is there."""
    color = Color(page, server, hold=True)
    color.waits()
    page.select_option(COLOR.replace("-key-", "-type-"), "obs")          # as a user does: the kind first, then the column
    page.select_option(COLOR, "batch")
    _wait(page, lambda: not page.evaluate(WHY_NOT, CELLS), "nothing speaks against the image")
    assert color.hold and color.kept, "the case: the table's column has not come"
    assert color.file()[1]["panel_set"]["view"]["layout"]["panelConfigs"][CELLS]["color"]["key"] == "batch"
    color.let_go()
    assert [name[:4] for name in color.saved()][:1] == ["run_"]


@pytest.mark.parametrize("how", ["full", "copy"])
def test_a_plot_colored_by_a_table_is_saved_once_the_table_is_there(page, server, how):
    color = Color(page, server, hold=True)
    color.waits()
    _no_file(page, "svg", how, CELLS, WAITS_1)
    assert not page.evaluate(WHY_NOT, BESIDE), "the plot beside it is free"
    color.let_go()
    assert color.saved() == ["in Table 1", "not in Table 1"]


def test_a_color_whose_table_cannot_be_read_waits_for_nothing(page, server):
    color = Color(page, server, hold=True)
    color.waits()
    color.let_go(status=500)
    _wait(page, lambda: "Table 1" not in page.evaluate(WHY_NOT, CELLS), "nothing is on its way any more")


def test_a_table_closed_while_its_column_is_read_holds_no_color_back_for_ever(page, server):
    color = Color(page, server, hold=True)
    color.waits()
    page.evaluate("(id) => window.PanelManager.closePanel(id)", ps.T)
    color.let_go()
    assert color.saved() == ["in Table 1", "not in Table 1"], "built out of sight, and saved"


def test_a_heatmap_whose_table_is_deleted_while_it_is_read_says_so(page, server):
    """A card stands in the plot's place: there is no picture to save, and nothing is waited for."""
    genes = Genes(page, server, hold=True)
    genes.shows("Waiting for Genes 1.")
    assert genes.kept, "the case: the table's column is on its way"
    page.evaluate("(id) => { window.PanelManager.deletePanel(id); }", TABLE)
    _wait(page, lambda: "is gone" in page.inner_text(f'.tile[data-tile-id="{PLOT}"] .coverage-placeholder'), "the card says that its table is gone")
    assert not page.evaluate(WHY_NOT, PLOT)


def test_a_color_whose_table_is_deleted_while_it_is_read_waits_for_nothing(page, server):
    """The plot has no color and says so, and a press gives a file."""
    color = Color(page, server, hold=True)
    color.waits()
    page.evaluate("(id) => { window.PanelManager.deletePanel(id); }", ps.T)
    _wait(page, lambda: not page.evaluate(WHY_NOT, CELLS), "nothing speaks against the image")
    says = " ".join(color.saved(rest=False))          # the test still holds the column: the page is not at rest
    assert color.hold and color.kept, "the case: the column has not come"
    assert re.search("not available|is gone", says) and "Waiting for" not in says, f"the image says why: {says!r}"

"""A part of the cells is shown, then the next, the file is written anew, and the user steps back to the first: no Refresh, no other dataset between.

The names of a part are asked for at each step, its values are kept for a minute: they are of one file, or the page says that the dataset has changed.
Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import re
import numpy as np
import pytest

from annzarro.tests.browser.test_after_a_refresh_the_user_goes_on import FOCUS, PLOT, SHOWN, X
from annzarro.tests.browser import test_gene_score_tables as tables
from annzarro.tests.browser.test_a_grouping_by_a_table_asks_by_its_rows_of_now import NO_GRAPHICS, _press
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.browser.test_gene_score_plots import C as TILE, N_OBS, UMAP_Y, _cell, _choose_score, _sig, _url
from annzarro.tests.browser.test_groups_and_scores_while_a_dataset_opens import GENE, MEAN, STRUCTURE, _drawn, _means, _means_of_the_plot, _opened, _places
from annzarro.tests.browser.test_refresh_reads_the_file_again import LAYER, _cells_turned, scored  # noqa: F401  (scored: a fixture)
from annzarro.tests.browser.test_a_tables_cells_after_a_file_written_anew import _without_marks
from annzarro.tests.browser.waits import _wait
from annzarro.tests.integration.test_export_headless import split_recipe
from annzarro.tests.ui_helpers import wait_until_settled

SAYS = "The dataset has changed. Refresh it."


def _saved_part(page, files):  # noqa: F811
    """The part of the cells that a figure saved now names in its recipe; None where the press is refused with a word."""
    files.clear()
    _press(page, PLOT, "svg", "full")
    _wait(page, lambda: files or "Not exported" in page.inner_text(TILE), "the press for its file is answered")
    page.keyboard.press("Escape")
    if not files:
        return None
    with open(files[0].path(), "rb") as file:
        return split_recipe(file.read(), "svg")[1]["panel_set"]["view"].get("subset")


def _seen(page):  # noqa: F811
    return {name: x for name, x, _y, _z, _c in page.evaluate(SHOWN, TILE)}


@pytest.mark.parametrize("server", ["says its mark", "says no mark"])
@pytest.mark.parametrize("color", ["a gene", "a score"])
def test_a_part_seen_again_has_the_values_of_its_cells_or_the_page_says_that_the_dataset_has_changed(page, scored, color, server):  # noqa: F811
    _root, store = scored
    if server == "says no mark":
        _without_marks(page)
    page.goto(_url(scored, [PLOT], {PLOT: _cell(x={**LAYER, "column": X}, y=UMAP_Y, color=GENE if color == "a gene" else MEAN), tables.SIG: _sig()}, subset={"n": N_OBS // 2, "seed": 0, "where": []}))
    _wait(page, lambda: len(_seen(page)) == N_OBS // 2, "the case: a part is drawn")
    wait_until_settled(page)
    first, before, scores = _seen(page), _places(store), _means(store)
    page.click("#subset-part-next")
    _wait(page, lambda: len(_seen(page)) == N_OBS // 2 and set(_seen(page)) != set(first), "the case: the next part is drawn")
    wait_until_settled(page)
    second = _seen(page)
    files, graphics = [], page.evaluate("() => !!document.createElement('canvas').getContext('webgl')")
    page.on("download", lambda one: files.append(one))
    part = _saved_part(page, files) if graphics else print("NO WEBGL HERE: no file is asked")
    _cells_turned(store)
    now = _places(store)
    page.click("#subset-part-prev")
    said = lambda: SAYS in page.inner_text("body")      # noqa: E731
    _wait(page, lambda: said() or set(_seen(page)) != set(second), "the step is answered")
    wait_until_settled(page)
    seen = _seen(page)
    of = [sum(bool(np.isclose(value, at[name], atol=1e-3)) for name, value in seen.items()) for at in (before, now)]
    print("SAID", said(), "drawn", len(seen), "as in the file before", of[0], "as in the file now", of[1], "the second part", seen == second)
    if color == "a score":
        drawn, due = _drawn(page), _means(store)
        by = [sum(bool(np.isclose(value, at[name], atol=1e-3)) for name, value in drawn.items()) for at in (scores, due)]
        print("SCORES as in the file before", by[0], "as in the file now", by[1])
        assert by[1] == len(drawn) or (said() and by[0] == len(drawn)), "each cell has its own score"
    assert of[1] == len(seen) or (said() and of[0] == len(seen)), "each cell has its own value"
    if graphics:
        named = _saved_part(page, files)
        print("THE FILE", named, "the second part is", part)
        assert named is None or (named == part) == (set(seen) == set(second)), "a saved figure names the part it shows"
    if said():
        page.click("#refresh-dataset")
        _wait(page, lambda: (lambda all_: len(all_) == N_OBS // 2 and all(np.isclose(value, now[name], atol=1e-3) for name, value in all_.items()))(_seen(page)), "after the Refresh each cell has its value of the file as it is now")
        wait_until_settled(page)
        if color == "a score":
            due, drawn = _means(store), _drawn(page)
            assert drawn and all(np.isclose(value, due[name], atol=1e-3) for name, value in drawn.items()), "and its score"


#: each cell the plot shows: its name, its x, and its color where that is a value
STANDS = """(tile) => { const gd = document.querySelector(tile + ' .js-plotly-plot'), out = [];
    for (const t of (gd && gd.data) || []) if (t.customdata && t.x) Array.from(t.customdata, (one, i) => out.push([String(Array.isArray(one) ? one[0] : one), t.x[i], t.marker && typeof t.marker.color === 'object' && t.marker.color ? t.marker.color[i] : null]));
    return out; }"""


def _in_the_figure(svg):
    """What a saved figure shows: its words, whether a color bar is in it, and whether anything stands for a cell."""
    return re.findall(r"<(?:text|tspan)[^>]*>([^<]+)<", svg), bool(re.search(r'class="[^"]*colorbar', svg)), 'class="point"' in svg or "<image" in svg


@pytest.mark.parametrize("refresh", ["the Refresh fails", "no Refresh"])
@pytest.mark.parametrize("chosen", ["a score in the menu", "another gene in focus"])
def test_a_color_chosen_beside_a_file_written_anew_gives_no_value_and_the_page_says_why(page, scored, chosen, refresh):  # noqa: F811
    """The file is written anew, the user presses Refresh and the server does not answer it (or they do not press it), and goes on with the dataset that is open: another color."""
    _root, store = scored
    _opened(page, scored, GENE)
    before, picture = _places(store), sorted(map(tuple, page.evaluate(STANDS, TILE)))
    assert len(picture) == N_OBS and all(color is not None for *_cell, color in picture), "the case: each cell is drawn by its gene"
    files, failures = [], []
    page.on("download", lambda one: files.append(one))
    page.on("console", lambda message: failures.append(message.text) if message.text.startswith("Error exporting plot") else None)
    graphics = page.evaluate("() => !!document.createElement('canvas').getContext('webgl')")

    def answered():
        """The press is answered: a file, a refusal, or the word of a browser that draws no points."""
        words = page.text_content(f"{TILE} .plot-status") if page.locator(f"{TILE} .plot-status").count() else ""
        told = "Not exported" in words or page.locator(".notification", has_text="Not exported").count() > 0      # a notice where no plot is drawn
        return files or told or (not graphics and failures and NO_GRAPHICS in words)
    if graphics:
        _press(page, PLOT, "svg", "full")
        _wait(page, lambda: files, "the case: the figure of before is saved")
        with open(files.pop().path(), encoding="utf-8") as file:
            words, bar, cells = _in_the_figure(file.read())
        assert bar and cells and any("ACTB" in one for one in words), "the case: the figure of before has its cells, its bar and its name"
        page.keyboard.press("Escape")
    else:
        print("NO WEBGL HERE: a file of cells is not asked, the word in its place is")
    _cells_turned(store)
    fail = [1]
    if refresh == "the Refresh fails":
        page.route(STRUCTURE, lambda route: route.fulfill(status=500, body="{}") if fail else route.continue_())
        page.click("#refresh-dataset")
        _wait(page, lambda: "Dataset not opened" in page.inner_text("body"), "the case: the Refresh failed")
        wait_until_settled(page)
        fail.clear()
    if chosen == "a score in the menu":
        _choose_score(page, "color")
    else:
        page.evaluate(FOCUS, "GENE0003")      # what a click on the gene's row in a table does
    _wait(page, lambda: SAYS in page.inner_text("body"), "the page says that the dataset has changed")
    _wait(page, lambda: any(words in page.inner_text(TILE) for words in ("failed to read", "could not be computed")), "and the plot itself that its color is missing")
    wait_until_settled(page)
    seen = sorted(map(tuple, page.evaluate(STANDS, TILE)))
    print("STANDS", len(seen), "cells,", sum(color is not None for *_cell, color in seen), "of them with a value; the picture of before:", seen == picture)
    named = page.evaluate("(tile) => JSON.stringify((document.querySelector(tile + ' .js-plotly-plot').__azDrawnSources || {}).color || null)", TILE)
    assert (seen == picture and GENE["column"] in named) or all(color is None for *_cell, color in seen), "no color of another file's cells, and none of before under the new name"
    assert all(np.isclose(x, before[name], atol=1e-3) for name, x, _color in seen), "a cell that stands is where it was"
    _press(page, PLOT, "svg", "full")
    _wait(page, answered, "the press for its file is answered")
    print("ANSWERED BY", "a file" if files else "a word")
    for one in files:
        with open(one.path(), encoding="utf-8") as file:
            svg = file.read()
        print("FILE", one.suggested_filename, "says why:", SAYS in svg)
        words, bar, cells = _in_the_figure(svg)
        assert seen == picture or not (bar or any("ACTB" in one for one in words)), "neither the bar nor the name of before is in it"
        assert cells == bool(seen), "it shows a cell where the plot does, and none where the plot shows none"
        assert SAYS in svg or not seen, "a file of cells without their color says why"
    page.keyboard.press("Escape")
    page.click("#refresh-dataset")
    due = [_places(store), _means_of_the_plot(store) if chosen == "a score in the menu" else _places(store, "GENE0003")]

    def new():
        """Each cell has its place and its color of the file as it is now."""
        return all(len(drawn) == N_OBS and all(value is not None and np.isclose(value, now[name], atol=1e-3) for name, value in drawn.items())
                   for drawn, now in zip([_seen(page), _drawn(page)], due, strict=True))
    try:
        _wait(page, new, "after a Refresh that came each cell has its place and its color of the file as it is now")
    finally:
        print("AFTER THE REFRESH", [(name, color, due[1].get(name), "its mean", _means(store).get(name)) for name, color in list(_drawn(page).items())[:3]])

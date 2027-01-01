"""A figure's settings carry the fingerprint of the cells' and genes' names, as a link and a panel set do.

How a user comes there: a dataset is opened, a plot is saved at once, and later another program writes the dataset with its cells in another order.
`annzarro export --from FIGURE` then says that the dataset has other cells, where it made another figure without a word.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import shutil

import anndata as ad
import pytest

from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture: every engine)
from annzarro.tests.browser.test_groups_and_scores_while_a_dataset_opens import GENE, _opened
from annzarro.tests.browser.test_image_and_its_recipe import _file, _press, _quiet
from annzarro.tests.browser.test_refresh_reads_the_file_again import _cells_turned, scored  # noqa: F401  (a fixture: a store of its own, served)
from annzarro.tests.browser.waits import _wait
from annzarro.tests.integration.test_export_headless import cli, split_recipe
from annzarro.tests.ui_helpers import wait_until_settled

PLOT = "cell-plot-C"


def _names(figure, kind):
    return split_recipe(figure, kind)[1]["panel_set"]["view"]["store"]["fp"].get("data")


@pytest.mark.parametrize("kind", ["png", "svg"])
def test_a_figure_of_a_file_whose_cells_were_reordered_is_not_made_again_unsaid(page, scored, tmp_path, kind):  # noqa: F811
    _root, store = scored
    _opened(page, scored, GENE)
    figure = _quiet(page, PLOT, kind)
    assert _names(figure, kind), "the figure carries the names' fingerprint"
    (tmp_path / f"fig.{kind}").write_bytes(figure)
    _cells_turned(store)
    done = cli([str(store), "--from", f"fig.{kind}", "--out", str(tmp_path / "again")], cwd=tmp_path)
    assert done.returncode != 0 and "has other cells" in done.stdout + done.stderr, (done.returncode, done.stdout[-600:], done.stderr[-600:])


def test_a_figure_comes_where_the_server_does_not_answer_for_the_names(page, scored):  # noqa: F811
    held = []
    page.route("**/data/fingerprint?**", lambda route: held.append(route) if not route.request.url.endswith("wait=0") else route.continue_())
    _opened(page, scored, GENE)
    figure = _quiet(page, PLOT, "png")
    assert held, "the case: the names were asked for, and no answer came"
    assert not _names(figure, "png")


def _names_held(page):  # noqa: F811
    held = []
    page.route("**/data/fingerprint?**", lambda route: held.append(route) if not route.request.url.endswith("wait=0") else route.continue_())
    return held


def _written_anew(store, what):
    """The dataset written again by another program, as many cells and genes in it: the same, or named or ordered in another way."""
    x = ad.read_zarr(store)
    if what == "genes in another order":
        x = x[:, ::-1].copy()
    elif what != "the same":
        axis = "obs_names" if what == "two cells exchange names" else "var_names"
        names = list(map(str, getattr(x, axis)))
        names[0], names[1] = names[1], names[0]
        setattr(x, axis, names)
    with ad.settings.override(zarr_write_format=2):
        x.write_zarr(f"{store}.anew")
    shutil.rmtree(store)
    os.rename(f"{store}.anew", store)


@pytest.mark.parametrize("what, said", [("the same", ""), ("two cells exchange names", "has other cells"),
                                        ("genes in another order", "has other genes"), ("two genes exchange names", "has other genes")])
def test_a_figure_is_made_again_only_on_the_names_it_was_made_with(page, scored, tmp_path, what, said):  # noqa: F811
    _root, store = scored
    _opened(page, scored, GENE)
    (tmp_path / "fig.svg").write_bytes(_quiet(page, PLOT, "svg"))
    _written_anew(store, what)
    done = cli([str(store), "--from", "fig.svg", "--out", str(tmp_path / "again")], cwd=tmp_path)
    assert (done.returncode != 0) == bool(said) and said in done.stdout + done.stderr, (done.returncode, done.stdout[-600:], done.stderr[-600:])


def test_a_figure_without_names_says_that_only_their_number_was_compared(page, scored, tmp_path):  # noqa: F811
    _root, store = scored
    held = _names_held(page)
    _opened(page, scored, GENE)
    (tmp_path / "fig.svg").write_bytes(_quiet(page, PLOT, "svg"))
    assert held, "the case: the names were asked for, and no answer came"
    _written_anew(store, "two cells exchange names")
    done = cli([str(store), "--from", "fig.svg", "--out", str(tmp_path / "again")], cwd=tmp_path)
    assert done.returncode == 0 and "does not record the names of its cells and genes" in done.stdout + done.stderr, (done.returncode, done.stdout[-600:], done.stderr[-600:])


def test_a_figure_pressed_before_a_refresh_is_not_named_after_the_new_file(page, scored):  # noqa: F811
    """The names take long, the file is written anew and refreshed meanwhile: the picture is of the file before, and carries no names of the new one."""
    _root, store = scored
    held = _names_held(page)
    _opened(page, scored, GENE)
    with page.expect_download(timeout=60000) as got:
        _press(page, PLOT, "png", "full")
        _wait(page, lambda: held, "the case: the names are asked for")
        page.keyboard.press("Escape")
        _cells_turned(store)
        before = page.evaluate("() => window.annzarro.getDataset().path")
        page.click("#refresh-dataset")
        page.wait_for_function("(p) => document.getElementById('cell-count').textContent !== '-' && window.annzarro.getDataset().path === p", arg=before, timeout=30000)
        held[0].continue_()
    figure = _file(got)
    wait_until_settled(page)
    assert not _names(figure, "png"), "AT THE QUESTION: the figure does not carry the new file's names"
    page.unroute("**/data/fingerprint?**")
    assert _names(_quiet(page, PLOT, "png"), "png"), "a figure made after the Refresh carries them"


COPY = """() => { window.__copied = 0; Object.defineProperty(navigator, 'clipboard', { configurable: true,
    value: { write: async (items) => { window.__copied = (await (await items[0].getType('image/png')).arrayBuffer()).byteLength; } } }); }"""


def test_copy_does_not_wait_for_the_names(page, scored):  # noqa: F811
    """The clipboard's picture holds no settings, so nothing is asked for: the browser takes the write as the user's own press."""
    held = _names_held(page)
    _opened(page, scored, GENE)
    page.evaluate(COPY)
    page.locator(f".tile[data-tile-id='{PLOT}'] button:has-text('Plot options')").first.click()
    page.locator("[data-popover='plot-options'] .az-pop-copy-btn").first.click()
    _wait(page, lambda: page.evaluate("() => window.__copied") > 1000, "the picture is in the clipboard")
    assert not held, "the names were not asked for"

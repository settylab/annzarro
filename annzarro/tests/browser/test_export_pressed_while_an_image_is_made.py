"""Export is pressed while an image is still being made: the page says that nothing was saved, the first file comes, and a press after it gives the second.
A double click is one press: one file, and no such word.

How a user comes there: the image of a large plot takes seconds, and the user goes on with another format, another size or the plot beside it.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture: every engine)
from annzarro.tests.browser.test_image_and_its_recipe import A, HOLD, KINDS, PNG, _open, _press, server  # noqa: F401  (server: a fixture)
from annzarro.tests.browser.waits import _wait, expect_stays

B, COUNT, OTHER, DOTS = "gene-plot-A", "cell-count-A", "cell-count-B", "cell-gene-A"      # the last three have no id of a plot, and their buttons do not say "Preparing image"
SIZE = {"look": {"exportWidth": 900, "exportHeight": 600, "export2x": False}}      # one size for the plots without an id: only the plot tells their presses apart
#: the plot of the first press, that of the second, and the second's format; the first is a PNG
SECOND = {"another format": (A, A, "svg"), "the plot beside it": (A, B, "png"), "another size": (A, A, "png"),
          "another Cell Count Plot": (COUNT, OTHER, "png"), "a Cell-Gene Plot beside a Cell Count Plot": (COUNT, DOTS, "png")}


def _files(page):  # noqa: F811
    files = []
    page.on("download", lambda file: files.append(file.suggested_filename.rsplit(".", 1)[-1]))
    page.evaluate(HOLD, "written")
    return files


def _said(page):  # noqa: F811
    return page.locator(".notification", has_text="Not exported")


@pytest.mark.parametrize("second", SECOND)
def test_a_press_while_an_image_is_made_says_that_nothing_was_saved(page, server, second):  # noqa: F811
    first, plot, kind = SECOND[second]
    _open(page, server, {one: {**KINDS[COUNT if one == OTHER else one], **(SIZE if first == COUNT else {})} for one in dict.fromkeys((first, plot))})
    files, said = _files(page), _said(page)
    _press(page, first, "png", "full")
    page.wait_for_function("() => window.__held === 1", timeout=60000)
    assert not files and not said.count(), "the case: the first image is being made, and nothing is said yet"
    if second == "another size":
        page.locator("[data-popover='plot-options'] .az-pop-use-screen-size").first.click()
    if plot != first:
        page.keyboard.press("Escape")
    _press(page, plot, kind, "full")
    _wait(page, said.count, "the second press is answered with a word")
    assert "An image is still being made." in said.first.inner_text()
    page.evaluate("() => window.__letGo()")
    _wait(page, lambda: files, "the first file comes")
    page.evaluate("() => window.__asBefore()")
    _wait(page, lambda: not said.count(), "the word does not stay")
    assert files == ["png"], "the first alone"
    _press(page, plot, kind, "full")
    _wait(page, lambda: len(files) > 1, "pressed again, the second comes")
    assert files == ["png", kind] and not said.count()


@pytest.mark.parametrize("plot", [A, COUNT])
def test_a_double_click_is_one_press(page, server, plot):  # noqa: F811
    _open(page, server, {plot: KINDS[plot]})
    files, said = _files(page), _said(page)
    page.locator(f".tile[data-tile-id='{plot}'] button:has-text('Plot options')").first.click()
    page.locator(PNG).first.dblclick()
    page.wait_for_function("() => window.__held === 1", timeout=60000)
    expect_stays(lambda: not said.count(), "a word that is wrong here would come at once, and no event says that none comes", page=page, seconds=1)
    page.evaluate("() => window.__letGo()")
    _wait(page, lambda: files, "its file comes")
    expect_stays(lambda: files == ["png"], "a second file would come right after the first, and no event says that none comes", page=page, seconds=2)

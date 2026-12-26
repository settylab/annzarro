"""The badge that a tile and the plot in it share: a press on its Cancel runs for the wait it was pressed on, also when the tile's own wait ends
under the press.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import pytest

from annzarro.tests.browser import test_gene_score_plots as gs
from annzarro.tests.browser.test_gene_score_plots import C, page, served  # noqa: F401
from annzarro.tests.browser.test_memory_guard import until

TAG = f"{C} .ps-tag[data-tag='wait']"
POP = f"{C} .ps-pop[data-pop='wait']"
SAY = """async ([tile, who, key, text]) => { const { wait } = await import('/static/js/utils/wait.js');
    const t = document.querySelector(tile), host = who === 'tile' ? t : t.querySelector('.js-plotly-plot');
    window.__ran = window.__ran || [];
    wait(host, text ? { text, cancel: () => { window.__ran.push(who); wait(host, null, key); } } : null, key); }"""


@pytest.mark.parametrize("again", [False, True], ids=["said once", "said again"])
@pytest.mark.parametrize("how", ["mouse", "key"])
def test_a_press_in_a_shared_badge_runs_when_the_tile_s_wait_ends_under_it(page, served, how, again):  # noqa: F811
    gs._open(page, served, plots=(("cell-plot-C", gs._cell("cell-plot-C", color={"type": "none", "key": "", "column": ""})),))
    until(page, "(t) => { const g = document.querySelector(t + ' .js-plotly-plot'); return !!(g && g.data && g.data.length); }", C)
    until(page, "(t) => !document.querySelector(t)", TAG)
    page.evaluate(SAY, [C, "tile", "subset", "Loading part 2"])
    page.evaluate(SAY, [C, "plot", "own", "Reading 60 cells"])
    until(page, "(p) => /Reading/.test((document.querySelector(p) || {textContent: ''}).textContent)", POP)
    page.click(TAG)
    button = f"{POP} [data-ps-action='cancel']"
    box = page.locator(button).bounding_box()
    if how == "mouse":
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.down()
    else:
        page.focus(button)
        page.keyboard.down("Space")
    page.evaluate(SAY, [C, "tile", "subset", None])
    assert page.locator(TAG).count() == 1, "the plot still waits, and its badge went with the tile's wait"
    if again:
        page.evaluate(SAY, [C, "plot", "own", "Reading 60 cells, half"])
    if how == "mouse":
        page.mouse.up()
    else:
        page.keyboard.up("Space")
    until(page, "(t) => !document.querySelector(t)", TAG, timeout=10)
    assert page.evaluate("() => window.__ran") == ["plot"]

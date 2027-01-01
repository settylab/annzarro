"""An image of one plot while the shades of another, off screen, still wait: it shows one view or AnnZarro says why there is none, and once both plots are
drawn nothing is left under way.

The first plot is colored by a grouping in "Shades of <first factor>" and waits for the answer over all cells; the user has scrolled to the second one,
presses Export and chooses another gene before its image is taken. By itself this comes about while a large dataset is still counted.

Real server and real browser. Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json

import pytest

from annzarro.tests.browser import waits
from annzarro.tests.browser.test_cell_group_plots import C, GA, P, _plot, _url, page, served  # noqa: F401
from annzarro.tests.browser.test_grouping_shades import SHADES, _colors, _configs, _wait_names, _with_subset, full, thin  # noqa: F401
from annzarro.tests.browser.test_image_and_its_recipe import split_recipe
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.core.grouping_store import gene

V = "cell-plot-V"
TILE = f'.tile[data-tile-id="{V}"]'
FREE = "async (s) => !(await import('/static/js/utils/load-scope.js')).notFinal(document.querySelector(s + ' .js-plotly-plot'))"
SAVE = f"() => [...document.querySelectorAll('{TILE} .modebar-btn')].find((e) => e.dataset.title === 'Download plot as a png').click()"
#: the fonts are let go once the plot may be saved ("drawn"), or in the same breath as the gene is chosen ("at once")
CHOOSE = """async ([s, chosen, when]) => { const { notFinal } = await import('/static/js/utils/load-scope.js'), { DataManager } = await import('/static/js/data-manager.js');
    const gd = document.querySelector(s + ' .js-plotly-plot'), task = () => new Promise((go) => { const c = new MessageChannel(); c.port1.onmessage = go; c.port2.postMessage(0); });
    DataManager.setFocusedGene(chosen);
    const first = notFinal(gd), until = performance.now() + 20000;
    while (when === 'drawn' && notFinal(gd) && performance.now() < until) await task();
    window.__fonts(); return first; }"""


@pytest.mark.parametrize("when", ["drawn", "at once"])
def test_another_gene_is_chosen_while_the_image_waits_and_the_shades_of_a_plot_off_screen_do_too(page, served, full, thin, when):  # noqa: F811
    spec, shown, lone = thin
    held, go, files = [], [], []

    def route(r):
        body = json.loads(r.request.post_data or "{}")
        if body.get("subset") or body.get("estimate_only") or go:
            r.continue_()
        else:
            held.append(r)
    page.route("**/api/v1/data/cell_groups*", route)
    page.on("download", lambda one: files.append(one))
    page.set_viewport_size({"width": 1500, "height": 700})
    old, new = gene(1), gene(2)
    colored = _plot(id=V, title="Cell Plot 4", color={"type": "layer", "key": "X", "column": old}, exportWidth=800, exportHeight=600, scaleExport=False)
    page.goto(_with_subset(_url(served, [P, GA], {**_configs(**SHADES), V: colored}), spec))
    _wait_names(page, shown)
    waits._wait(page, lambda: len(held) == 1, "the shades' request is out")
    page.evaluate("(id) => { window.PanelManager.reopenClosedPanel(id); }", V)
    page.wait_for_selector(f"{TILE} .js-plotly-plot")
    page.evaluate("(s) => document.querySelector(s).scrollIntoView({ block: 'center' })", f"{TILE} .js-plotly-plot")
    until(page, "(s) => document.querySelector(s + ' .js-plotly-plot').getBoundingClientRect().bottom <= 0", C)
    until(page, FREE, TILE)
    assert _colors(page)[lone] != full[lone] and not page.evaluate(FREE, C), "the case: the plot off screen still waits"
    page.evaluate("""() => { const own = document.fonts.load.bind(document.fonts); window.__asked = 0;
        const go = new Promise((done) => { window.__fonts = done; }); document.fonts.load = async (...a) => { window.__asked += 1; await go; return own(...a); }; }""")
    page.evaluate(SAVE)
    page.wait_for_function("() => window.__asked > 0", timeout=20000)
    assert page.evaluate(CHOOSE, [TILE, new, when]), "the case: the plot changes"
    said = f"""() => (document.querySelector('{TILE} .plot-status') || {{}}).textContent.includes('Save it again when it is drawn.')"""
    if when == "drawn":
        waits._wait(page, lambda: len(files) == 1, "the image is made")
        with open(files[0].path(), "rb") as file:
            picture, says = split_recipe(file.read(), "png")
        assert says["panel_set"]["view"]["layout"]["panelConfigs"][V]["color"]["column"] == new
        with page.expect_download() as got:
            page.evaluate(SAVE)
        with open(got.value.path(), "rb") as file:
            assert split_recipe(file.read(), "png")[0] == picture, "the picture is of the gene that the file names"
    else:
        page.wait_for_function(said, timeout=20000)
        waits.expect_stays(lambda: not files, "a sentence, and no file with it", page=page)
    assert not page.evaluate(FREE, C), "the other plot still waits"
    go.append(True)
    for one in held:
        one.continue_()
    page.evaluate("(s) => document.querySelector(s).scrollIntoView({ block: 'center' })", C)
    until(page, "async () => { const { workUnderWay } = await import('/static/js/utils/settle-bus.js'); return !workUnderWay(null).length && [...document.querySelectorAll('.js-plotly-plot')].every((gd) => !workUnderWay(gd).length); }")
    assert _colors(page) == {name: full[name] for name in shown}, "both are drawn, and nothing is left under way"

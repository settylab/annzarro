"""A large plot is drawn in two steps, the legend and then the points. A draw that another color replaced between them must not paint its points over the
newer one. This moment comes about by itself when the legend step of one color is still going and another color is chosen."""
import pytest

from annzarro.tests.browser import test_large_refusal_clears as clears
from annzarro.tests.browser.figure_reads import DATA_OF
from annzarro.tests.browser.test_large_obsp_color import server  # noqa: F401
from annzarro.tests.browser.test_large_plot_mode import _wait
from annzarro.tests.browser.waits import expect_stays

playwright = pytest.importorskip("playwright.sync_api")

ID = "cell-plot-L"
HOLD = """() => { const plotly = window.Plotly, made = plotly.react; window.__held = 0; const go = new Promise((r) => { window.__go = r; });
    plotly.react = async function (...args) { const out = await made.apply(this, args); if (!window.__held) { window.__held = 1; await go; } return out; }; }"""
SET = "([id, color]) => { const p = window.PanelManager.getPanel(id); p.updateConfig({ color }); p.refreshPlot(); }"
NAMES = "(id) => [...new Set(document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`).data.map((t) => t.name).filter(Boolean))].sort()"

#: opens the waiting badge and presses its Cancel, in one task
CANCEL = """() => { const seen = (e) => e.offsetParent !== null, button = () => [...document.querySelectorAll(".ps-pop[data-pop='wait'] [data-ps-action='cancel']")].find(seen);
    if (!button()) [...document.querySelectorAll(".ps-tag[data-tag='wait']")].find(seen)?.click();
    const found = button(); if (found) found.click(); return !!found; }"""

#: waits, read as tests/static/test_figure_reads.py asks: the names drawn are these; the points drawn are all of them
ARE = "([sel, names]) => { const data = (" + DATA_OF + ")(sel); return !!data && JSON.stringify([...new Set(data.map((t) => t.name).filter(Boolean))].sort()) === JSON.stringify(names); }"
POINTS = "(sel) => { const data = (" + DATA_OF + ")(sel); return !!data && data.reduce((n, t) => n + (t.x || []).length, 0) >= 200; }"
GD = f".tile[data-tile-id='{ID}'] .js-plotly-plot"

@pytest.fixture
def page():
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        yield browser.new_page(viewport={"width": 1300, "height": 900})
        browser.close()


def _color(key):
    return {"type": "obs", "key": key, "column": ""}


def _held_in_its_legend_step(page, server, monkeypatch):
    """The plot drawn, then another color chosen and its drawing held after the legend. Returns the names first drawn."""
    monkeypatch.setattr(clears, "Z_AXIS", None)
    page.goto(clears._link(server, {"type": "obs", "key": "cell_type"}, None))
    _wait(page, lambda s: s["points"] == 200 and not s["busy"])
    first = page.evaluate(NAMES, ID)
    page.evaluate(HOLD)
    page.evaluate(SET, [ID, _color("leiden")])
    page.wait_for_function("() => window.__held === 1", timeout=30000)
    return first


def _stands(page, names):
    def check():
        assert page.evaluate(NAMES, ID) == names
        return True
    expect_stays(check, "an older drawing that goes on paints at no moment one can wait for", page=page, seconds=3)


def test_the_newer_color_stands(page, server, monkeypatch):  # noqa: F811
    first = _held_in_its_legend_step(page, server, monkeypatch)
    page.evaluate(SET, [ID, _color("cell_type")])
    page.wait_for_function(ARE, arg=[GD, first], timeout=60000)
    page.evaluate("() => window.__go()")
    _stands(page, first)


def test_a_cancel_between_the_two_steps_leaves_no_legend_without_its_points(page, server, monkeypatch):  # noqa: F811
    _held_in_its_legend_step(page, server, monkeypatch)
    page.wait_for_function(CANCEL, timeout=30000)
    expect_stays(lambda: True, "a canceled draw is told to stop only after the time in which a new caller may take it up (large-plot.js JOIN_GRACE_MS), and nothing on the page says when",
                 page=page, seconds=1)
    page.evaluate("() => window.__go()")
    _wait(page, lambda s: not s["busy"])
    page.wait_for_function(POINTS, arg=GD, timeout=30000)


#: Export as SVG by the function of the menu: how many figure files it gave
FILES = """async (sel) => { const menu = await import('/static/js/panels/plot-utilities/plot-aesthetics-menu.js');
    const files = [], create = URL.createObjectURL, click = HTMLAnchorElement.prototype.click;
    URL.createObjectURL = (blob) => { files.push(blob); return create.call(URL, blob); }; HTMLAnchorElement.prototype.click = function () { if (!this.download) click.call(this); };
    try { await menu.exportPlot(document.querySelector(sel), 'svg', {}); } finally { URL.createObjectURL = create; HTMLAnchorElement.prototype.click = click; }
    return files.filter((blob) => /svg/.test(blob.type)).length; }"""
#: the traces and the legend's entries that the plot holds
HOLDS = "(sel) => { const gd = document.querySelector(sel); return [(gd.data || []).length, gd.querySelectorAll('.legendtext').length]; }"


def test_a_newer_drawing_that_fails_leaves_no_legend_without_its_points(page, server, monkeypatch):  # noqa: F811
    """This moment comes about by itself when the newer drawing fails, as it does when the graphics run out of memory."""
    _held_in_its_legend_step(page, server, monkeypatch)
    page.evaluate("""() => { const held = window.Plotly.react; window.Plotly.react = async function () { window.Plotly.react = held; throw new Error('no memory for the graphics'); }; }""")
    page.evaluate(SET, [ID, _color("cell_type")])
    said = page.locator(f".tile[data-tile-id='{ID}']").get_by_text("Some data could not be read")
    said.first.wait_for(timeout=60000)
    page.evaluate("() => window.__go()")

    def nothing_and_said():
        assert page.evaluate(HOLDS, GD) == [0, 0] and said.first.is_visible()
        return True
    expect_stays(nothing_and_said, "the older drawing that goes on paints at no moment one can wait for", page=page, seconds=3)
    assert page.evaluate(FILES, GD) == 0


def test_a_newer_color_canceled_before_its_figure_leaves_the_older_one_whole(page, server, monkeypatch):  # noqa: F811
    """This moment comes about by itself when Cancel is pressed while the values of the newer color are still on their way."""
    _held_in_its_legend_step(page, server, monkeypatch)
    held = []
    page.route("**/data/obs?*total_counts*", lambda route: held.append(route))
    page.evaluate(SET, [ID, _color("total_counts")])
    _wait(page, lambda s: held)
    page.wait_for_function(CANCEL, timeout=30000)
    page.get_by_text("Loading canceled").first.wait_for(timeout=30000)
    page.evaluate("() => window.__go()")
    page.wait_for_function(POINTS, arg=GD, timeout=30000)
    traces, entries = page.evaluate(HOLDS, GD)
    assert traces and entries, (traces, entries)
    assert page.evaluate(FILES, GD) == 0

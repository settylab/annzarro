"""Cluster in a Cell-Gene Plot: the rows are ordered in Chromium, WebKit and Firefox alike, and what is saved has that order.

A clustering that fails is said in the plot's place, with no figure, copy or CSV of the order before; the next change draws again.

Real server and real browsers. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import csv
import io
import os
import re

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_render_drift as drift  # noqa: E402
from annzarro.tests.browser.test_computed_from_the_present_state import SAVE  # noqa: E402
from annzarro.tests.browser.test_image_and_its_recipe import _file, _press  # noqa: E402
from annzarro.tests.browser.waits import _wait, expect_stays  # noqa: E402
from annzarro.tests.integration.test_export_headless import split_recipe  # noqa: E402

served = drift.served
CG, TILE = drift.CG, drift.G_TILE
GROUPS = ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet small"]
#: the genes and the groups as they stand, and as Cluster orders them (Chromium's answer; hclust.test.mjs holds the method against scipy)
BEFORE = (drift.GENES[0:5], GROUPS)
ORDERED = (["GENE001", "GENE004", "GENE000", "GENE002", "GENE003"], ["Platelet small", "Dendritic", "B cell", "NK cell", "T cell", "Monocyte"])
TICKS = """(s) => [...document.querySelectorAll(s + ' .js-plotly-plot :is(.xtick, .ytick)')].map((e) => e.textContent.trim()).filter(Boolean)"""
CSV = "[data-popover='plot-options'] .cgene-export .cgene-csv-btn"


@pytest.fixture(params=["chromium", "webkit", "firefox"])
def opened(served, request):
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        h = drift._cell_gene(browser, served)
        try:
            _wait(h.page, lambda: _order(h.page) == BEFORE, "the case: the plot stands in the order of its genes and groups", 60)
            yield h.page
        finally:
            browser.close()


def _order(page):
    shown = page.evaluate(TICKS, TILE)
    return [t for t in shown if t in drift.GENES], [t for t in shown if t in GROUPS]


def _group(name):
    """A group's name as text: one of them is written with an italic word."""
    name = re.sub(r"<[^>]*>", "", name).strip()
    return "Platelet small" if name == "Platelet" else name


def _scopes(cluster):
    """What is clustered; the setting names the method as well."""
    return (cluster or {}).get("genes", "off"), (cluster or {}).get("groups", "off")


def _cluster(page, genes, groups):
    page.click(f"{TILE} .cgene-cluster-btn")
    for scope, value in (("genes", genes), ("groups", groups)):
        page.check(f"[data-popover='cluster'] [data-scope='{scope}'] input[value='{value}']")
    page.keyboard.press("Escape")
    assert _scopes(page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().cluster", CG)) == (genes, groups)


def _csv(page):
    page.click(f"{TILE} .cgene-options-btn")
    try:
        with page.expect_download(timeout=15000) as got:
            page.click(CSV)
        rows = list(csv.reader(io.StringIO(_file(got).decode("utf-8"))))[1:]
        return list(dict.fromkeys(r[1] for r in rows)), list(dict.fromkeys(_group(r[2]) for r in rows))
    finally:
        page.keyboard.press("Escape")


def _figure(page):
    with page.expect_download(timeout=60000) as got:
        _press(page, CG, "svg", "full")
    page.keyboard.press("Escape")
    raw = _file(got)
    drawing = re.sub(r"<metadata.*?</metadata>", "", raw.decode("utf-8"), flags=re.S)
    texts = [_group(t) for t in re.findall(r"<(?:text|tspan)[^>]*>([^<]+)<", drawing)]
    # the axis comes before the legend of the groups' colors, which keeps their own order
    return ([t for t in texts if t in drift.GENES], [t for t in texts if t in GROUPS][:len(GROUPS)]), _scopes(split_recipe(raw, "svg")[1]["panel_set"]["view"]["layout"]["panelConfigs"][CG].get("cluster"))


def test_cluster_orders_the_rows_and_what_is_saved(opened):
    page = opened
    _cluster(page, "sections", "all")
    try:
        _wait(page, lambda: _order(page) == ORDERED, "the genes and groups stand in the order of their clusters", 30)
    finally:
        print("STANDS", _order(page), page.evaluate(SAVE, CG))
    out = page.evaluate(SAVE, CG)
    assert (out["saved"], out["copied"]) == (1, 1), out
    assert _figure(page) == (ORDERED, ("sections", "all"))
    assert _csv(page) == ORDERED


def test_a_clustering_that_fails_is_said_and_nothing_of_before_is_saved(opened):
    page, broken = opened, [True]
    page.context.route("**/hclust-worker.js", lambda route: route.abort() if broken else route.continue_())
    _cluster(page, "sections", "all")
    note = page.locator(f"{TILE} .ps-tag[data-tag='cgene-notdrawn']")
    try:
        note.wait_for(timeout=30000)
    finally:
        print("FAILED", _order(page))
    assert "clustering worker failed" in note.get_attribute("title")
    assert _order(page) == ([], []), "the order of before is gone"
    tile = page.locator(f"{TILE} .cgene-panel")
    _wait(page, lambda: tile.get_attribute("data-state") == "failed" and page.evaluate("async () => (await import('/static/js/utils/load-scope.js')).notFinal()") == "", "the plot is at rest", 30)
    says = tile.inner_text()
    print("AT REST", says[-300:].replace("\n", " | "))
    assert "1,200 cells" not in says and "groups ×" not in says, "a count of the drawing that is gone"
    # the user's own buttons: the images, the copy and the CSV
    page.click(f"{TILE} .cgene-options-btn")
    buttons = page.locator("[data-popover='plot-options'] .cgene-export button")
    names = {b.inner_text().strip(): b.is_enabled() for b in buttons.all() if b.is_visible()}
    print("BUTTONS", names)
    assert {"SVG", "PNG", "Download CSV"} <= set(names) and any(n.startswith("Copy") for n in names), names
    made = []
    page.on("download", lambda d: made.append(d.suggested_filename))
    page.evaluate("() => { window.__copied = 0; navigator.clipboard.write = async () => { window.__copied++; }; }")
    for name in [n for n, on in names.items() if on]:
        buttons.filter(has_text=name).first.click()
    expect_stays(lambda: not made and page.evaluate("() => window.__copied") == 0, "a press on what is not drawn gives nothing, not later either", page=page, seconds=4, interval=0.5)
    page.keyboard.press("Escape")
    # past the buttons, as a program may ask: no file, and the word is said
    page.evaluate("async (s) => { const m = await import('/static/js/panels/plot-utilities/plot-aesthetics-menu.js'); await m.exportPlot(document.querySelector(s + ' .cgene-plot'), 'svg', {}); }", TILE)
    page.locator(".notification", has_text="Not exported").first.wait_for(timeout=10000)
    expect_stays(lambda: not made, "no file of a plot that is not drawn, not later either", page=page, seconds=2, interval=0.5)
    command = page.evaluate("(id) => window.annzarroHeadless.exportPanel(id, { formats: ['svg'] })", CG)
    print("THE COMMAND ASKED FOR IT", command)
    assert (command.get("refused") or command.get("error")) and "svg" not in command, "`annzarro export` makes no file of it and says so"

    _cluster(page, "off", "off")
    _wait(page, lambda: _order(page) == BEFORE and note.count() == 0, "with Cluster off the plot is drawn again", 30)
    assert _figure(page)[0] == BEFORE
    broken.clear()
    _cluster(page, "sections", "all")
    _wait(page, lambda: _order(page) == ORDERED, "asked again, it is clustered", 30)
    assert _figure(page)[0] == ORDERED

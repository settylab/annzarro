"""From the press on Refresh until the values of the file stand on the page, no file goes out: what is on screen may be of the file as it was.

A second Refresh within the server's interval waits for its end (about 10 s), and the page says that it does.
Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import os

import numpy as np
import pytest
import zarr

from annzarro.tests.browser.loading_helpers import make_link, start_server
from annzarro.tests.browser.test_plot_options import _menu
from annzarro.tests.browser.waits import _wait
from annzarro.tests.ui_helpers import wait_for_open, wait_until_settled

playwright = pytest.importorskip("playwright.sync_api", reason="playwright not installed")

PLOT, TABLE = "cell-plot-A", "cell-table-C"
TILE = f".tile[data-tile-id='{PLOT}']"
EXPORT = "[data-popover='plot-options'] .az-pop-export-btn[data-format='svg'][data-how='full']"
COPY = "[data-popover='plot-options'] .az-pop-copy-btn >> text=/^Copy at export size$/"
SAYS = "It waits for the Refresh."
NO_GRAPHICS = "graphics (WebGL) are off for this page"
LARGEST = "() => { const gd = document.querySelector('.js-plotly-plot'); return gd && gd.data ? Math.max(...gd.data.filter((t) => t.customdata).flatMap((t) => Array.from(t.x))) : null; }"
WHY = """([tile]) => [...document.querySelectorAll(`${tile} .ps-tag[data-tag="export"]`)].map((tag) => `${tag.textContent.trim()}: ${tag.title}`).join(' | ')"""
NOTICES = "() => [...document.querySelectorAll('.notification')].map((one) => one.innerText.replace(/\\s+/g, ' ')).join(' | ')"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    yield root, str(data / "fixture_small.zarr")
    proc.terminate()
    proc.wait(10)


@pytest.fixture(params=os.environ.get("ANNZARRO_BROWSERS", "chromium").split(","))
def page(request, server):
    root, store = server
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        page = browser.new_context(viewport={"width": 1400, "height": 900}, accept_downloads=True).new_page()
        page.files = []
        page.on("download", lambda one: page.files.append(one.suggested_filename))
        page.goto(make_link(root, store, ids=(PLOT, TABLE)))
        wait_for_open(page, store)
        _wait(page, lambda: page.evaluate(LARGEST) is not None, "the case: the plot is drawn")
        wait_until_settled(page)
        yield page
        page.unroute_all(behavior="ignoreErrors")
        browser.close()


#: at every frame: a moment in which the points of before are on screen and nothing holds a file of them back
WATCH = """async (old) => { const { notFinal } = await import('/static/js/utils/load-scope.js'); window.openDoors = []; window.framesSeen = 0;
    const look = () => { const gd = document.querySelector('.js-plotly-plot'), xs = gd && gd.data ? gd.data.filter((t) => t.customdata).flatMap((t) => Array.from(t.x)) : [];
        if (xs.length && Math.max(...xs) === old) { window.framesSeen += 1; if (!notFinal(gd)) window.openDoors.push(Math.round(performance.now() - window.pressedAt)); }
        requestAnimationFrame(look); };
    document.getElementById('refresh-dataset').addEventListener('click', () => { if (!window.pressedAt) { window.pressedAt = performance.now(); requestAnimationFrame(look); } }); }"""


def _write(store, value):
    group = zarr.open_group(store, mode="r+", use_consolidated=False)["obsm/X_umap"]
    group[...] = np.full(group.shape, value, dtype=group.dtype)


def _no_file(page):
    """Export, Copy and the table's CSV, each pressed once: each says what it waits for, and no file comes."""
    _menu(page, PLOT, "export")
    page.click(EXPORT)
    _wait(page, lambda: "Not exported" in page.evaluate(WHY, [TILE]) or page.files, "Export is answered")
    assert not page.files and SAYS in page.evaluate(WHY, [TILE]), (page.files, page.evaluate(WHY, [TILE]))
    page.click(COPY)
    _wait(page, lambda: "Not copied" in page.evaluate(WHY, [TILE]), "Copy is answered")
    assert SAYS in page.evaluate(WHY, [TILE])
    page.evaluate("(id) => document.dispatchEvent(new CustomEvent('exportTableToCsv', { detail: { id } }))", TABLE)      # as its button does
    _wait(page, lambda: page.files or f"Not downloaded {SAYS}" in page.evaluate(NOTICES), "the CSV is answered")
    assert not page.files, page.files
    page.keyboard.press("Escape")


def _a_file(page):
    """Export is pressed and gives a file; without graphics it says so."""
    wait_until_settled(page)
    _menu(page, PLOT, "export")
    page.click(EXPORT)
    _wait(page, lambda: page.files or NO_GRAPHICS in page.inner_text(TILE) or NO_GRAPHICS in page.evaluate(WHY, [TILE]), "Export gives its file again")


def test_no_file_goes_out_while_a_second_refresh_waits(page, server):
    """The user writes the file and presses Refresh, writes it again and presses Refresh again, and saves what is on screen."""
    _root, store = server
    _write(store, 111.0)
    page.click("#refresh-dataset")
    _wait(page, lambda: page.evaluate(LARGEST) == 111.0, "the case: the first Refresh shows its file", timeout=60)
    wait_until_settled(page)
    _write(store, 222.0)
    page.evaluate(WATCH, 111.0)
    page.click("#refresh-dataset")
    _wait(page, lambda: page.evaluate("() => document.getElementById('cell-count').textContent.trim()") == "-", "the case: the second is under way")
    _wait(page, lambda: "Refresh scheduled" in page.evaluate(NOTICES), "the page says that the Refresh waits", timeout=5)
    assert page.evaluate(LARGEST) == 111.0, "the case: the points of the file as it was"
    _no_file(page)
    assert page.evaluate(LARGEST) == 111.0, "the case: all of it was asked in the wait"
    _wait(page, lambda: page.evaluate(LARGEST) == 222.0, "the second Refresh shows its file", timeout=60)
    seen, open_doors = page.evaluate("() => [window.framesSeen, window.openDoors]")
    assert seen > 10 and not open_doors, f"of {seen} frames with the points of before, {len(open_doors)} let a file of them go out, the first and last {open_doors[:1] + open_doors[-1:]} ms after the press"
    _a_file(page)


def test_a_refresh_that_fails_lets_files_go_out_again(page, server):
    """The server does not answer for a while and then says that it cannot; the page reads the dataset all the same."""
    asked = []
    page.route("**/api/v1/data/refresh?*", lambda one: asked.append(one))
    page.click("#refresh-dataset")
    _wait(page, lambda: asked, "the case: the Refresh is asked for")
    _no_file(page)
    asked.pop().fulfill(status=500, json={"error": "the disk"})
    _wait(page, lambda: page.evaluate("() => document.getElementById('cell-count').textContent.trim()") != "-", "the dataset is there again", timeout=60)
    _a_file(page)


def test_a_dataset_that_does_not_open_again_waits_for_no_refresh(page, server):
    """The Refresh is answered, and then the dataset cannot be read: what holds files back has ended with it."""
    page.route("**/api/v1/data/dataset_structure?*", lambda asked: asked.fulfill(status=500, json={"error": "the disk"}))
    page.click("#refresh-dataset")
    page.wait_for_selector(".notification", timeout=60000)
    _wait(page, lambda: SAYS not in page.evaluate("async () => (await import('/static/js/utils/load-scope.js')).notFinal()"), "no file waits for the Refresh", timeout=20)


def test_a_link_made_while_a_refresh_waits_opens_with_the_values_of_now(page, server):
    """A link holds what the user chose and no values: it may be copied in the wait."""
    _root, store = server
    asked, held = [], [True]
    page.route("**/api/v1/data/refresh?*", lambda one: asked.append(one) if held[0] else one.continue_())
    _write(store, 333.0)
    page.click("#refresh-dataset")
    _wait(page, lambda: asked, "the case: the Refresh is asked for")
    assert page.evaluate(LARGEST) != 333.0, "the case: the points of the file as it was"
    link = page.evaluate("() => window.location.href")
    held[0] = False      # one more within the server's interval is asked for a second time
    asked.pop().continue_()
    _wait(page, lambda: page.evaluate(LARGEST) == 333.0, "the Refresh shows its file", timeout=60)
    other = page.context.new_page()
    other.goto(link)
    wait_for_open(other, store)
    _wait(other, lambda: other.evaluate(LARGEST) == 333.0, "the link shows the values of now", timeout=60)
    wait_until_settled(other)
    print("SAID of the file:", other.evaluate(NOTICES) or "nothing", "| changed" if "changed" in other.inner_text("body") else "| no word of a change")

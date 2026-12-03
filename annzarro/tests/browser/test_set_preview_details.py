"""The strip of icons on a saved set's card lists the set's panels on a click (panels-groups-083.md 1, slice P1).

A set with a grouping, a plot coloured by it and a table: a click on the plot's icon opens a pop-over with three rows, the plot's open, read
from the saved settings alone (no request, no panel made, the card does not restore). Keyboard: Tab to the strip, Enter, focus on the first
row. A set of nine panels lists nine from the "+2". Titles that are markup are text.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import pytest

from annzarro.tests.browser import waits
from annzarro.tests.browser.test_escape_titles import (  # noqa: F401  (fixture: browser; helpers)
    PAY1, REPO, _open, _quiet, _store, browser)

# own server and own paths: the fixture of test_escape_titles writes one module-wide dict that two modules in a worker would share
DATA = {}


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    data = tmp_path_factory.mktemp("data")
    _store(data / "markup.zarr")
    home = tmp_path_factory.mktemp("home")
    DATA["store"] = str(data / "markup.zarr")
    DATA["sets"] = home / "panel-sets"
    with socket.socket() as probe:           # a port the system picks: two workers cannot choose the same
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1", PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1", "--port", str(port), "--data-dir", str(data),
                             "--no-browser", "--auth-disabled"], env=env, cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 120
    ready = False
    while not ready and proc.poll() is None and time.monotonic() < deadline:
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            ready = True
        except OSError:
            pass
    if not ready:
        proc.kill()
        pytest.fail("server did not start")
    yield root
    proc.terminate()
    proc.wait(10)


GA = "cell-grouping-A"
STRIP = ".session-item .session-card-preview[data-session-name='{name}']"
POP = "[data-popover='set-panels']"


def _write(name, panels):
    DATA["sets"].mkdir(exist_ok=True)
    configs = {p["id"]: p for p in panels}
    (DATA["sets"] / f"{name}.json").write_text(json.dumps({"name": name, "dataset": DATA["store"], "panelConfigs": configs}))


def _three(name):
    _write(name, [
        {"id": GA, "type": "cell-grouping", "title": "Cell types", "config": {"id": GA, "title": "Cell types", "version": 1,
                                                                             "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}]}},
        {"id": "cell-plot-P", "type": "cell-plot", "title": "UMAP", "config": {
            "id": "cell-plot-P", "title": "UMAP", "x": {"type": "obsm", "key": "X_umap", "column": "0"},
            "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None, "color": {"type": "cell-group", "key": GA, "column": ""}}},
        {"id": "cell-table-T", "type": "cell-table", "title": "Table 1", "config": {"id": "cell-table-T", "title": "Table 1", "active": False}},
    ])


def _page(server, browser, name):
    base = f"{server}/?dataset_path={urllib.parse.quote(DATA['store'], safe='/')}"
    page, seen = _open(browser, base, ".panel-type-option[data-type='cell-plot']")
    strip = f"{STRIP.format(name=name)}[data-set-panels]"
    page.wait_for_selector(strip, timeout=30000)
    return page, seen


def _panels(page):
    return page.evaluate("() => window.PanelManager.getAllPanels().map((p) => p.getId()).sort().join(',')")


def test_a_click_on_an_icon_lists_the_panels_with_that_one_open_and_asks_for_nothing(server, browser):
    _three("p1-three")
    page, seen = _page(server, browser, "p1-three")
    try:
        page.wait_for_load_state("networkidle")      # the page's own startup requests are over: what follows is the click's
        calls = []
        # the page's own dataset-info read is not the click's: any other call to the API is
        page.on("request", lambda r: calls.append(r.url) if "/api/v1/" in r.url and "/datasets/info" not in r.url else None)
        before = _panels(page)
        strip = STRIP.format(name="p1-three")
        assert page.get_attribute(strip, "aria-label") == 'Panels of "p1-three": 3 panels. Show what they are.'
        page.click(f"{strip} > i[data-panel-index='1']")
        page.wait_for_selector(POP)
        rows = page.locator(f"{POP} .pe-saved-row")
        assert rows.count() == 3
        assert [rows.nth(i).get_attribute("aria-expanded") for i in range(3)] == ["false", "true", "false"]
        text = page.inner_text(POP)
        assert 'Panels of "p1-three"' in text and "3 panels, as saved on" in text
        assert "Color by" in text and "Cell types" in text, text
        assert "Open in the set" in text
        assert text.rstrip().endswith("On another dataset a source may be missing.")
        try:
            waits.expect_stays(lambda: not calls and _panels(page) == before, "no request, no panel made", page=page, seconds=0.8)
        except AssertionError:
            raise AssertionError(f"requests after the click: {calls}")
        _quiet(page, seen)
    finally:
        page.close()


def test_a_list_opened_at_once_after_load_stays_open_while_the_page_settles(server, browser):
    """The opener asks for its saved sets again whenever panels change; a card that is not different is not drawn again."""
    _three("p1-at-once")
    page, seen = _page(server, browser, "p1-at-once")
    try:
        page.click(f"{STRIP.format(name='p1-at-once')} > i[data-panel-index='1']")
        page.wait_for_selector(POP)
        # the page goes on settling (the dataset's panels, the chooser): asking again for the sets must not close the list
        page.evaluate("() => window.PanelManager.updateSourcePanelSelection()")
        waits.expect_stays(lambda: page.locator(POP).count() == 1 and page.locator(f"{POP} .pe-saved-row").count() == 3,
                           "the list stays open", page=page, seconds=2.0)
    finally:
        page.close()


def test_a_table_closed_in_the_set_says_so_and_the_keyboard_walks_it(server, browser):
    _three("p1-keys")
    page, seen = _page(server, browser, "p1-keys")
    try:
        page.focus(STRIP.format(name="p1-keys"))
        page.keyboard.press("Enter")
        page.wait_for_selector(POP)
        assert page.evaluate("() => document.activeElement.classList.contains('pe-saved-row') && document.activeElement.dataset.panelIndex === '0'")
        page.keyboard.press("Tab")
        page.keyboard.press("Tab")
        assert page.evaluate("() => document.activeElement.dataset.panelIndex") == "2"
        page.keyboard.press("Enter")
        assert page.get_attribute(f"{POP} .pe-saved-row[data-panel-index='2']", "aria-expanded") == "true"
        assert "Closed in the set" in page.inner_text(POP)
        page.keyboard.press("Escape")
        page.wait_for_selector(POP, state="detached")
        assert page.evaluate("(s) => document.activeElement === document.querySelector(s)", STRIP.format(name="p1-keys"))
    finally:
        page.close()


def test_nine_panels_are_listed_from_the_plus_two(server, browser):
    _write("p1-nine", [{"id": f"cell-table-{i}", "type": "cell-table", "title": f"Table {i}", "config": {"id": f"cell-table-{i}"}} for i in range(9)])
    page, seen = _page(server, browser, "p1-nine")
    try:
        page.click(f"{STRIP.format(name='p1-nine')} .panel-preview-more")
        page.wait_for_selector(POP)
        assert page.locator(f"{POP} .pe-saved-row").count() == 9
        assert page.locator(f"{POP} .pe-saved-row[aria-expanded='true']").count() == 0
    finally:
        page.close()


def test_titles_that_are_markup_are_text_in_the_list(server, browser):
    _write("p1-markup", [{"id": "cell-table-m", "type": "cell-table", "title": PAY1, "config": {"id": "cell-table-m", "title": PAY1}}])
    page, seen = _page(server, browser, "p1-markup")
    try:
        page.click(f"{STRIP.format(name='p1-markup')} > i")
        page.wait_for_selector(POP)
        assert PAY1 in page.inner_text(f"{POP} .pe-saved-row__title")
        _quiet(page, seen)
        assert not seen["errors"], seen["errors"]
    finally:
        page.close()


def _dialog(server, browser, name):
    _three(name)
    base = f"{server}/?dataset_path={urllib.parse.quote(DATA['store'], safe='/')}"
    page, seen = _open(browser, base, ".panel-type-option[data-type='cell-plot']")
    page.click("#btn-load-session")
    card = f"#session-grid .session-card[data-session-name='{name}']"
    page.wait_for_selector(f"{card} .session-card-preview[data-set-panels]", timeout=30000)
    return page, seen, card


def test_in_the_load_dialog_the_list_is_above_the_dialog_keeps_the_tab_inside_and_escape_closes_only_it(server, browser):
    page, seen, card = _dialog(server, browser, "p2-dialog")
    try:
        page.click(f"{card} .session-card-preview > i[data-panel-index='1']")
        page.wait_for_selector(POP)
        assert page.evaluate("""() => { const p = document.querySelector("[data-popover='set-panels']"); const r = p.getBoundingClientRect();
            const hit = document.elementFromPoint(r.left + r.width / 2, r.top + 24); return !!hit && p.contains(hit) && !!p.closest('#session-modal'); }"""), "above the dialog, and in its focus trap"
        assert page.locator(".session-card.selected").count() == 0, "looking at the panels selects nothing (a card is selected from the search box)"
        assert page.locator(f"{POP} .pe-saved-row").count() == 3
        for _ in range(6):
            page.keyboard.press("Tab")
            assert page.evaluate("() => !!document.activeElement.closest(\"[data-popover='set-panels']\")"), "Tab stays in the list"
        page.keyboard.press("Escape")
        page.wait_for_selector(POP, state="detached")
        assert page.evaluate("() => document.getElementById('session-modal').classList.contains('show')"), "Escape closed the list, not the dialog"
        assert page.evaluate("(s) => document.activeElement === document.querySelector(s)", f"{card} .session-card-preview")
        page.keyboard.press("Escape")
        page.wait_for_selector("#session-modal.show", state="detached", timeout=10000)
    finally:
        page.close()


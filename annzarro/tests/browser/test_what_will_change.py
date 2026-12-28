"""What opening a view would change, and the words of a panel set, on the cards (design 0.10.0: view-diff, "Words for the story").

The Open link… card, the Load card of a pasted or uploaded set, and the panel list of a saved set's card say, before anything opens,
what changes against the view on screen: the dataset on a line of its own, then focus and cells shown, then each panel as New, Changed
(old and new value), Unchanged or Closed by this. A set's `description` is shown on the same cards, and as a notice after opening, always
as text: markup in it is characters, not elements.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import pytest

from annzarro.tests.browser.waits import _wait
from annzarro.tests.browser.test_escape_titles import (  # noqa: F401  (fixture: browser; helpers)
    REPO, _port, _quiet, _store, browser)

DATA = {}
HTML = '<img src=x onerror="window.__pwned=1"><script>window.__pwned=1</script>\nSecond line: **not bold**'
GENE = '"><svg onload=window.__pwned=1>'
P1, P2, T1 = "cell-plot-P1", "cell-plot-P2", "cell-table-T1"
UMAP = lambda c: {"type": "obsm", "key": "X_umap", "column": str(c)}   # noqa: E731
CARD = "#open-link-card"
SETS_STRIP = ".session-item .session-card-preview[data-session-name='{name}'][data-set-panels]"
POP = "[data-popover='set-panels']"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    data = tmp_path_factory.mktemp("data")
    _store(data / "markup.zarr")
    _store(data / "other.zarr")
    home = tmp_path_factory.mktemp("home")
    DATA.update(store=str(data / "markup.zarr"), other=str(data / "other.zarr"), sets=home / "panel-sets")
    port = _port()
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


def plot(pid, **extra):
    return {"id": pid, "title": pid, "x": UMAP(0), "y": UMAP(1), "z": None, "color": {"type": "none", "key": "", "column": ""}, **extra}


def table(tid):
    return {"id": tid, "title": tid, "columns": [{"type": "obs", "key": "grp", "column": ""}]}


def view_of(panels, **extra):
    tiles = [{"type": "tile", "id": i, "controlsVisible": True} for i in panels]
    return {"v": 1, "layout": {"v": 1, "hierarchy": tiles, "controlState": {i: True for i in panels}, "panelConfigs": panels}, **extra}


def link(root, store, panels, **extra):
    enc = base64.urlsafe_b64encode(json.dumps(view_of(panels, **extra)).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


def open_page(browser, url, ready=f".tile[data-tile-id='{P1}']"):
    page = browser.new_page(viewport={"width": 1500, "height": 1000})
    seen = {"errors": [], "dialogs": []}
    page.on("pageerror", lambda e: seen["errors"].append(str(e)))
    page.on("dialog", lambda d: (seen["dialogs"].append(d.message), d.dismiss()))
    page.goto(url)
    page.wait_for_selector(ready, timeout=60000)
    if ready.startswith(".tile"):
        page.wait_for_function("() => /\\d/.test(document.getElementById('cell-count').textContent)", timeout=60000)
    return page, seen


def paste(page, text):
    page.click("#btn-open-link")
    page.wait_for_selector("#open-link-field", state="visible", timeout=10000)
    page.fill("#open-link-field", text)
    page.wait_for_function("() => !document.getElementById('open-link-open').disabled", timeout=60000)
    page.wait_for_selector(f"{CARD} .change-card, {CARD} .session-card-header", timeout=30000)


def toast(page, title):
    page.wait_for_function("(t) => [...document.querySelectorAll('.notification .notification-title')].some((e) => e.textContent.trim() === t)",
                           arg=title, timeout=30000)
    return page.evaluate("(t) => [...document.querySelectorAll('.notification')].find((n) => n.querySelector('.notification-title').textContent.trim() === t)"
                         ".querySelector('.notification-message').textContent", title)


def nothing_ran(page, seen):
    _quiet(page, seen)
    assert not seen["errors"], seen["errors"]


# --- Open link… -----------------------------------------------------------------------------

def test_the_link_card_says_what_changes_on_the_open_dataset(server, browser):
    page, seen = open_page(browser, link(server, DATA["store"], {P1: plot(P1, pointSize=3, autoPointSize=False)}))
    try:
        paste(page, link(server, DATA["store"], {P1: plot(P1, pointSize=9, autoPointSize=False), T1: table(T1)}))
        block = page.locator(f"{CARD} .change-card")
        assert block.count() == 1
        assert "What will change" in block.text_content(), "(the heading is drawn in capitals by the style sheet)"
        assert page.locator(f"{CARD} .change-card__dataset").count() == 0, "the dataset is the same one"
        changed = page.locator(f"{CARD} .change-card li[data-status='changed']")
        assert changed.count() == 1 and changed.get_attribute("data-panel-id") == P1
        said = changed.inner_text()
        assert "Changed" in said and "Point size" in said and "3" in said and "9" in said and "→" in said, said
        new = page.locator(f"{CARD} .change-card li[data-status='new']")
        assert new.count() == 1 and new.get_attribute("data-panel-id") == T1 and "New" in new.inner_text()
        assert page.locator(f"{CARD} .set-description").count() == 0, "a link with no description shows none"
        nothing_ran(page, seen)
    finally:
        page.close()


def test_the_panels_are_grouped_by_what_happens_to_them_each_with_its_type(server, browser):
    page, seen = open_page(browser, link(server, DATA["store"], {P1: plot(P1, pointSize=3, autoPointSize=False), P2: plot(P2, title="Twin"), "cell-plot-P3": plot("cell-plot-P3")}))
    try:
        paste(page, link(server, DATA["store"], {P1: plot(P1, pointSize=9, autoPointSize=False), "cell-plot-P4": plot("cell-plot-P4", title="Twin"),
                                                 "cell-plot-P5": plot("cell-plot-P5"), T1: table(T1)}))
        page.wait_for_function("() => !document.querySelector('#open-link-card .change-card').textContent.includes('chosen when it opens')", timeout=60000)
        assert page.eval_on_selector_all(f"{CARD} .change-card__status", "(all) => all.map((e) => [e.textContent, e.getAttribute('aria-hidden'), e.nextElementSibling.children.length])") == [
            ["New", "true", 2], ["Changed", "true", 1], ["Closed by this, and opened again with the same settings", "true", 1], ["Closed by this", "true", 1]]
        # what a screen reader hears of each: state, type, title
        said = page.eval_on_selector_all(f"{CARD} .change-card__panel", "(all) => all.map((e) => e.querySelector('.visually-hidden').textContent + e.querySelector('.change-card__name').textContent)")
        assert said == ["New, Cell Plot: cell-plot-P5", f"New, Cell Table: {T1}", f"Changed, Cell Plot: {P1}",
                        "Closed by this, and opened again with the same settings, Cell Plot: Twin", "Closed by this, Cell Plot: cell-plot-P3"]
        assert page.eval_on_selector_all(f"{CARD} .change-card__panel > i", "(all) => all.map((e) => e.title)") == ["Cell Plot", "Cell Table", "Cell Plot", "Cell Plot", "Cell Plot"]
        nothing_ran(page, seen)
    finally:
        page.close()


def test_the_link_card_lists_a_closed_panel_that_would_get_other_settings(server, browser):
    ours = {P1: plot(P1, pointSize=3, autoPointSize=False), P2: plot(P2, pointSize=5, autoPointSize=False)}
    page, seen = open_page(browser, link(server, DATA["store"], ours))
    try:
        page.click(f".tile[data-tile-id='{P2}'] .tile-close")
        page.wait_for_selector(f".tile[data-tile-id='{P2}']", state="detached", timeout=15000)
        for size, rows in ((5, []), (2, [P2])):
            view = view_of({**ours, P2: plot(P2, pointSize=size, autoPointSize=False, _closed=True)})
            view["layout"]["hierarchy"] = view["layout"]["hierarchy"][:1]
            enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
            paste(page, f"{server}/?dataset_path={urllib.parse.quote(DATA['store'], safe='/')}#view={enc}")
            changed = page.locator(f"{CARD} .change-card li[data-status='changed']")
            assert [li.get_attribute("data-panel-id") for li in changed.all()] == rows, size
            if size == 5:
                page.keyboard.press("Escape")
                page.wait_for_selector("#open-link-field", state="hidden", timeout=10000)
        said = changed.inner_text()
        assert f"{P2} (closed)" in said and "Point size" in said and "5" in said and "2" in said, said
        assert page.locator(f"{CARD} .change-card__closed").count() == 0, "it is listed, so it is not one of the 'more'"
        nothing_ran(page, seen)
    finally:
        page.close()


def test_a_link_to_another_dataset_states_it_first_and_closes_what_is_open(server, browser):
    page, seen = open_page(browser, link(server, DATA["store"], {P1: plot(P1)}))
    try:
        paste(page, link(server, DATA["other"], {P2: plot(P2)}, constants={"focusedGene": GENE}))
        parts = page.evaluate("() => [...document.querySelector('#open-link-card .change-card').children].map((e) => e.className.split(' ')[0])")
        assert parts[:2] == ["change-card__title", "change-card__dataset"], parts
        assert page.inner_text(f"{CARD} .change-card__dataset") == "Dataset: markup.zarr → other.zarr"
        said = page.locator(f"{CARD} .change-card__view").text_content()
        assert said.startswith("Focused gene: ") and said.endswith(f" \u2192 {GENE}"), said
        assert page.locator(f"{CARD} .change-card svg").count() == 0, "a gene name that is markup is text"
        assert page.locator(f"{CARD} li[data-status='new']").get_attribute("data-panel-id") == P2
        closed = page.locator(f"{CARD} li[data-status='closed']")
        assert closed.get_attribute("data-panel-id") == P1 and "Closed by this" in closed.inner_text()
        nothing_ran(page, seen)
    finally:
        page.close()


def test_the_same_view_says_nothing_on_screen_changes(server, browser):
    same = {P1: plot(P1)}
    page, seen = open_page(browser, link(server, DATA["store"], same))
    try:
        paste(page, link(server, DATA["store"], same))
        assert "Nothing on screen changes." in page.locator(f"{CARD} .change-card").text_content()
        nothing_ran(page, seen)
    finally:
        page.close()


def test_a_view_opened_from_its_own_capture_changes_nothing(server, browser):
    """Review M1-fim1 H1: the live panels write state of their own (the point size the window gives, the filled axes, the strips and sizes of the
    layout); a link to the very view on screen says nothing changes, and names no layout change, whatever the panels are."""
    same = {P1: plot(P1, color={"type": "obs", "key": "grp", "column": ""}), T1: table(T1)}
    page, seen = open_page(browser, link(server, DATA["store"], same))
    try:
        page.wait_for_selector(f".tile[data-tile-id='{T1}']", timeout=60000)
        paste(page, link(server, DATA["store"], same))
        said = page.locator(f"{CARD} .change-card").text_content()
        assert "Nothing on screen changes." in said and "Layout" not in said and "Other settings" not in said, said
        nothing_ran(page, seen)
    finally:
        page.close()


def test_a_setting_the_incoming_view_omits_is_reset_and_the_card_says_so(server, browser):
    """Review M1-fim1-2 H1: opening a view builds the panel again from the defaults, so a setting the link leaves out is reset; the card says Changed."""
    page, seen = open_page(browser, link(server, DATA["store"], {P1: plot(P1, hideNaN=True)}))
    try:
        paste(page, link(server, DATA["store"], {P1: plot(P1)}))
        changed = page.locator(f"{CARD} .change-card li[data-status='changed']")
        assert changed.count() == 1 and changed.get_attribute("data-panel-id") == P1
        assert "Hide NaN: on → off" in changed.inner_text(), changed.inner_text()
        nothing_ran(page, seen)
    finally:
        page.close()


def test_the_card_says_when_a_links_filter_replaces_what_the_user_keeps_for_other_datasets(server, browser):
    """Review M1-fim1 M2 (design F3, Q-FI-1): the user's kept filter has a condition on a column this dataset lacks; a link that sets a filter of its
    own drops it, and the card says so before the link is opened."""
    page, seen = open_page(browser, link(server, DATA["store"], {P1: plot(P1)}))
    try:
        page.evaluate("""async () => {
            const c = await import('/static/js/utils/subset-carry.js');
            c.saveSubsetIntent(window.sessionStorage, window.location.origin, 'local',
                { where: [{ col: 'batch_elsewhere', op: 'in', values: ['x'] }] });
        }""")
        paste(page, link(server, DATA["store"], {P1: plot(P1)}, subset={"n": 50, "where": [{"col": "grp", "op": "in", "values": ["a"]}]}))
        row = page.locator(f"{CARD} .change-card li", has_text="Kept for other datasets")
        row.wait_for(timeout=20000)
        assert "replaced by this view" in row.inner_text(), row.inner_text()
        nothing_ran(page, seen)
    finally:
        page.close()


def test_a_links_description_is_text_on_the_card_and_in_the_notice(server, browser):
    page, seen = open_page(browser, link(server, DATA["store"], {P1: plot(P1)}))
    try:
        paste(page, link(server, DATA["store"], {P1: plot(P1, pointSize=8, autoPointSize=False)}, description=HTML))
        shown = page.locator(f"{CARD} .set-description")
        assert shown.count() == 1 and shown.inner_text().replace("\r", "") == HTML, shown.inner_text()
        assert page.locator(f"{CARD} img, {CARD} script").count() == 0, "markup in a description is characters, not elements"
        page.click("#open-link-open")
        said = toast(page, "Link opened")
        assert "About it: " in said and '<img src=x onerror="window.__pwned=1">' in said, said
        assert page.locator(".notification img, .notification script").count() == 0
        nothing_ran(page, seen)
    finally:
        page.close()


# --- Load ----------------------------------------------------------------------------------------

def _set(name, panels, **extra):
    doc = {"name": name, "dataset": DATA["store"], "datasetName": "markup.zarr", "view": view_of(panels),
           "panelConfigs": {i: {"id": i, "type": i.rsplit("-", 1)[0], "title": i, "config": c} for i, c in panels.items()}, **extra}
    return doc


def test_a_pasted_sets_load_card_has_the_words_and_what_will_change(server, browser):
    page, seen = open_page(browser, link(server, DATA["store"], {P1: plot(P1)}))
    try:
        document = _set("pasted", {P1: plot(P1, pointSize=8, autoPointSize=False), P2: plot(P2)}, description=HTML)
        page.click("#btn-open-link")
        page.wait_for_selector("#open-link-field", state="visible", timeout=10000)
        page.fill("#open-link-field", json.dumps(document))
        page.wait_for_function("() => !document.getElementById('open-link-open').disabled", timeout=60000)
        page.click("#open-link-open")
        page.wait_for_selector("#upload-card .session-load", state="visible", timeout=30000)
        page.wait_for_selector("#upload-card .change-card", timeout=30000)
        shown = page.locator("#upload-card .set-description")
        assert shown.count() == 1 and shown.inner_text().replace("\r", "") == HTML
        assert page.locator("#upload-card img, #upload-card script").count() == 0
        assert page.locator("#upload-card li[data-status='changed']").get_attribute("data-panel-id") == P1
        assert page.locator("#upload-card li[data-status='new']").get_attribute("data-panel-id") == P2
        page.click("#upload-card .session-load")
        said = toast(page, "About this panel set")
        assert 'Second line: **not bold**' in said and '<img src=x onerror="window.__pwned=1">' in said, said
        assert page.locator(".notification img, .notification script").count() == 0
        nothing_ran(page, seen)
    finally:
        page.close()


def test_a_saved_sets_panel_list_has_the_words_and_what_will_change(server, browser):
    """The saved sets are listed where nothing is open yet (the welcome state), on the dataset: its panels are all New."""
    DATA["sets"].mkdir(exist_ok=True)
    (DATA["sets"] / "story.json").write_text(json.dumps(_set("story", {P1: plot(P1, pointSize=8, autoPointSize=False)}, description=HTML)))
    (DATA["sets"] / "plain.json").write_text(json.dumps(_set("plain", {P1: plot(P1, pointSize=8, autoPointSize=False)})))
    page, seen = open_page(browser, f"{server}/?dataset_path={urllib.parse.quote(DATA['store'], safe='/')}", ".panel-type-option[data-type='cell-plot']")
    try:
        for name, words in (("story", True), ("plain", False)):
            strip = SETS_STRIP.format(name=name)
            page.wait_for_selector(strip, timeout=30000)
            page.click(f"{strip} > i[data-panel-index='0']")
            page.wait_for_selector(POP)
            page.wait_for_selector(f"{POP} .change-card", timeout=10000)
            assert page.locator(f"{POP} .change-card li[data-status='new']").count() == 1, name
            shown = page.locator(f"{POP} .set-description")
            if words:
                assert shown.count() == 1 and shown.inner_text().replace("\r", "") == HTML
            else:
                assert shown.count() == 0
            assert page.locator(f"{POP} img, {POP} script").count() == 0
            page.keyboard.press("Escape")
            page.wait_for_selector(POP, state="detached", timeout=10000)
        nothing_ran(page, seen)
    finally:
        page.close()


def test_a_saved_sets_panel_list_says_what_its_filter_replaces_of_the_kept_one(server, browser):
    """Review M1-fim1 M2: the saved-set strip's pop-over says it too, as the Open link… and Load cards do."""
    DATA["sets"].mkdir(exist_ok=True)
    (DATA["sets"] / "filtered.json").write_text(json.dumps(_set("filtered", {P1: plot(P1)}) | {"view": view_of({P1: plot(P1)}, subset={"n": 50, "where": [{"col": "grp", "op": "in", "values": ["a"]}]})}))
    page, seen = open_page(browser, f"{server}/?dataset_path={urllib.parse.quote(DATA['store'], safe='/')}", ".panel-type-option[data-type='cell-plot']")
    try:
        page.evaluate("""async () => {
            const c = await import('/static/js/utils/subset-carry.js');
            c.saveSubsetIntent(window.sessionStorage, window.location.origin, 'local',
                { where: [{ col: 'batch_elsewhere', op: 'in', values: ['x'] }] });
        }""")
        strip = SETS_STRIP.format(name="filtered")
        page.wait_for_selector(strip, timeout=30000)
        _wait(page, lambda: page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.getCurrentDataset()"),
              "the dataset is open", timeout=60)      # compared once, as the list opens
        page.click(f"{strip} > i[data-panel-index='0']")
        page.wait_for_selector(POP)
        row = page.locator(f"{POP} .change-card li", has_text="Kept for other datasets")
        row.wait_for(timeout=20000)
        assert "replaced by this view" in row.inner_text(), row.inner_text()
        nothing_ran(page, seen)
    finally:
        page.close()

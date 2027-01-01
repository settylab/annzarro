"""A panel set or a share link made with every cell shown opens with every cell, also over a part; it asks before many more cells load, and "every cell" is of its own dataset."""
import base64
import json

import pytest

from annzarro.tests.browser.test_an_entry_names_the_cells_shown import (  # noqa: F401  (page, served, opens_on_a_part: fixtures)
    PART, _link, _press_link, _stands, _start, _told, _view, opens_on_a_part, page, served)
from annzarro.tests.browser.test_image_and_its_recipe import _press
from annzarro.tests.browser.test_panel_set_loads_closed import _choose_file
from annzarro.tests.browser.test_the_bar_without_data import BAR, NONE, _differs
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import start_open_dataset
from annzarro.tests.integration.test_export_headless import split_recipe

LOAD = "([set, options]) => { window.loaded = window.sessionManager.loadSessionDocument(set, { mode: 'full', name: 'a set', ...options }); }"


def _set(served, color, store=None, **cells):  # noqa: F811
    return {"name": "a set", "dataset": store or served[1], "view": _view(color, **cells)}


def _made(page):  # noqa: F811
    """The panel set the user downloads."""
    with page.expect_download(timeout=30000) as got:
        page.evaluate("() => { window.sessionManager.downloadCurrentPanelSet('a set'); }")
    with open(got.value.path(), encoding="utf-8") as file:
        return json.load(file)


def test_a_set_made_with_every_cell_opens_with_every_cell_over_a_part(page, served):  # noqa: F811
    _start(page, served, 200)
    made = _made(page)
    assert "subset" in made["view"] and made["view"]["subset"] is None, "the set says every cell"
    page.goto("about:blank")
    _start(page, served, subset=PART)
    page.evaluate(LOAD, [made, {}])
    _stands(page, 200, "one")
    assert "names no cells" not in _told(page)


def test_a_link_shared_with_every_cell_opens_with_every_cell_over_a_part(page, served):  # noqa: F811
    page.add_init_script("""Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async (text) => { window.copied = text; } } });""")
    _start(page, served, 200)
    page.click("#btn-share-link")
    page.wait_for_function("() => !!window.copied", timeout=20000)
    link = page.evaluate("() => window.copied")
    page.goto("about:blank")
    _start(page, served, subset=PART)
    _press_link(page, link)
    _stands(page, 200, "one")
    page.locator(".notification", has_text="Link opened").wait_for(timeout=20000)
    assert "names no cells" not in _told(page)


def test_a_link_that_names_no_cells_offers_every_cell(page, served):  # noqa: F811
    _start(page, served, subset=PART)
    _press_link(page, _link(served, "two"))
    _stands(page, 50, "two")
    page.locator(".notification", has_text="names no cells").get_by_role("button", name="Show every cell").click(timeout=20000)
    _stands(page, 200, "two")


def test_a_set_that_names_no_cells_says_so_over_a_part(page, served):  # noqa: F811
    """A set of before: it changes no cells by itself; every cell is one press away."""
    _start(page, served, subset=PART)
    page.evaluate(LOAD, [_set(served, "two"), {}])
    _stands(page, 50, "two")
    note = page.locator(".notification", has_text="names no cells: the cells you had shown stay")
    note.wait_for(timeout=20000)
    note.get_by_role("button", name="Show every cell").click()
    _stands(page, 200, "two")


@pytest.mark.parametrize("cells", [{}, {"subset": PART}], ids=["every cell on screen", "the set names a part"])
def test_where_no_cells_are_kept_nothing_is_said(page, served, cells):  # noqa: F811
    _start(page, served, 200)
    page.evaluate(LOAD, [_set(served, "two", **cells), {}])
    _stands(page, 50 if cells else 200, "two")
    expect_stays(lambda: "names no cells" not in _told(page), "a notice comes within the second", page=page, seconds=2)


@pytest.mark.parametrize("door", ["a link", "a panel set"])
def test_a_view_kept_without_data_says_nothing_of_cells(page, served, door):  # noqa: F811
    """Its dataset has changed since it was saved, and the user keeps it without data: no cells are shown."""
    _start(page, served, subset=PART)
    link = _differs(page, served)
    if door == "a link":
        _press_link(page, link)
    else:
        code = link.split("#view=")[1]
        page.evaluate(LOAD, [{"name": "a set", "dataset": served[1], "view": json.loads(base64.urlsafe_b64decode(code + "=" * (-len(code) % 4)))}, {}])
    page.locator(".notification-ask button", has_text="Keep without data").click(timeout=30000)
    if door == "a link":
        page.locator(".notification", has_text="Link opened").wait_for(timeout=20000)
    else:
        assert page.evaluate("async () => (await window.loaded).status") == "no-data", "the case: it is loaded without data"
    assert page.evaluate(BAR) == NONE, "the case: the bar names no cells"
    expect_stays(lambda: "names no cells" not in _told(page), "a notice comes within the second", page=page, seconds=2)


@pytest.mark.parametrize("answer, points, color", [("Load all 200 cells", 200, "two"), ("Stay", 50, "one")])
def test_a_set_of_every_cell_asks_before_many_more_load(page, opens_on_a_part, answer, points, color):  # noqa: F811
    """Above the size that opens whole, as the dialog of the cells asks."""
    _start(page, opens_on_a_part, subset=PART)
    page.evaluate(LOAD, [_set(opens_on_a_part, "two", subset=None), {}])
    asked = page.locator(".notification-ask", has_text="Load 200 cells?")
    asked.wait_for(timeout=20000)
    _stands(page, 50, "one")
    asked.get_by_role("button", name=answer).click()
    _stands(page, points, color)


def test_the_question_stands_over_no_dialog(page, opens_on_a_part, tmp_path):  # noqa: F811
    """By the user's own way: the set's file, chosen in Load panel set."""
    file = tmp_path / "a set.json"
    file.write_text(json.dumps(_set(opens_on_a_part, "two", subset=None)), encoding="utf-8")
    _start(page, opens_on_a_part, subset=PART)
    _choose_file(page, file)
    page.click("#upload-card .session-load", timeout=30000)
    asked = page.locator(".notification-ask", has_text="Load 200 cells?")
    asked.wait_for(timeout=20000)
    page.locator("#session-modal").wait_for(state="hidden", timeout=5000)
    asked.get_by_role("button", name="Load all 200 cells").click(timeout=5000)
    _stands(page, 200, "two")


def test_every_cell_of_another_dataset_is_not_asked_for(page, opens_on_a_part):  # noqa: F811
    """The set of one dataset, loaded onto the one that is open: every cell of the first says nothing of the second."""
    other = opens_on_a_part[1].replace("a.zarr", "b.zarr")
    page.goto(_link(opens_on_a_part, "one", store=other, subset=PART))
    _stands(page, 50, "one")
    page.wait_for_function("() => !!(history.state && history.state.azPage)", timeout=20000)
    page.evaluate(LOAD, [_set(opens_on_a_part, "two", subset=None), {"mode": "current"}])
    _stands(page, 50, "two")
    expect_stays(lambda: page.evaluate("() => window.PanelManager.getPanel('cell-plot-A').getConfig().color.key") == "two", "the plot stands", page=page, seconds=1)


def test_a_set_that_names_no_dataset_is_of_the_one_it_opens_on(page, opens_on_a_part):  # noqa: F811
    """As a set stored in a dataset, saved as a file: it says every cell and not of what. Loaded onto the open dataset it asks, and shows every cell."""
    _start(page, opens_on_a_part, subset=PART)
    page.evaluate(LOAD, [{"name": "a set", "view": _view("two", subset=None)}, {"mode": "current"}])
    page.locator(".notification-ask", has_text="Load 200 cells?").get_by_role("button", name="Load all 200 cells").click(timeout=20000)
    _stands(page, 200, "two")


def test_after_it_opened_one_undo_leads_back(page, served):  # noqa: F811
    _start(page, served, subset=PART)
    page.evaluate(LOAD, [_set(served, "two", subset=None), {}])
    _stands(page, 200, "two")
    expect_stays(lambda: page.evaluate("() => (history.state || {}).azIdx") == 1, "what no hand changed gets no entry", page=page, seconds=4)
    page.click("#view-undo")
    _stands(page, 50, "one")
    _wait(page, lambda: page.evaluate("() => (history.state || {}).azIdx || 0") == 0, "at the first entry")


def test_the_last_session_with_every_cell_opens_with_every_cell_over_a_part(page, served):  # noqa: F811
    _start(page, served, 200)
    page.evaluate("() => window.sessionManager.saveToLocalStorage()")
    _press_link(page, _link(served, "two", subset=PART))
    _stands(page, 50, "two")
    page.click("#btn-load-session")
    page.wait_for_function("() => { const b = document.querySelector('#session-modal .last-session .session-load'); return b && !b.disabled; }", timeout=30000)
    page.locator("#session-modal .last-session .session-load").first.click()
    _stands(page, 200, "one")
    assert "names no cells" not in _told(page)


def test_a_figure_of_every_cell_says_so(page, served, tmp_path):  # noqa: F811
    """What `annzarro export --from` makes again: on a server that would open the dataset on a part, too."""
    _start(page, served, 200)
    if not page.evaluate("() => !!document.createElement('canvas').getContext('webgl')"):
        pytest.skip("NOT ASKED: this browser has no WebGL here, and makes no file of the plot without it")
    with page.expect_download(timeout=60000) as got:
        _press(page, "cell-plot-A", "svg", "full")
    with open(got.value.path(), "rb") as file:
        view = split_recipe(file.read(), "svg")[1]["panel_set"]["view"]
    assert "subset" in view and view["subset"] is None, "the figure says every cell"


def test_a_last_session_saved_as_a_file_says_so(page, served):  # noqa: F811
    _start(page, served, 200)
    page.evaluate("() => window.sessionManager.saveToLocalStorage()")
    _press_link(page, _link(served, "two", subset=PART))
    _stands(page, 50, "two")
    with page.expect_download(timeout=30000) as got:
        page.evaluate("() => { const s = window.sessionManager; s.downloadLastSession(s.lastSessions()[0].key); }")
    with open(got.value.path(), encoding="utf-8") as file:
        made = json.load(file)
    assert "subset" in made["view"] and made["view"]["subset"] is None, "the file says every cell"
    page.evaluate(LOAD, [made, {}])
    _stands(page, 200, "one")
    assert "names no cells" not in _told(page)


#: the last session as this browser keeps it: one for each window
KEPT = """() => Object.keys(localStorage).filter((key) => /^annzarro_autosave(:|$)/.test(key)).map((key) => JSON.parse(localStorage.getItem(key)))
    .filter((kept) => kept && kept.view).sort((a, b) => (a.timestamp < b.timestamp ? 1 : -1))[0] || null"""
#: the view that the address names: its cells and its color
NAMED = """async () => { const deep = await import('/static/js/utils/deeplink.js'), view = await deep.decodeViewPayload(deep.parseDeepLinkLocation(new URL(location.href)).payload);
    return ['subset' in view ? view.subset : 'none named', view.layout.panelConfigs['cell-plot-A'].color.key]; }"""
STEP = "() => [(history.state || {}).azIdx || 0, document.getElementById('view-undo').disabled, document.getElementById('view-redo').disabled]"


def _cells_read(page):
    """The requests for cells or values from now on, but for those of the part on screen: what a view loads, and not what its question asks of the dataset."""
    read = []
    page.on("request", lambda r: read.append(r.url) if "/api/v1/data/" in r.url and not any(k in r.url for k in ("/structure", "/fingerprint", "%22n%22%3A50%2C")) else None)
    return read


def _last_session(page, served, kept=None):  # noqa: F811
    """A last session as an earlier page of this browser wrote it; without `kept` one that names no cells."""
    view = _view("one")
    page.goto(served[0] + "/static/css/styles.css")
    page.evaluate("(kept) => { localStorage.clear(); localStorage.setItem('annzarro_autosave', JSON.stringify(kept)); }", {**(kept or {
        "name": "Autosave", "isAutosave": True, "dataset": served[1], "timestamp": "2026-12-01T10:00:00.000Z", "view": view,
        "panelConfigs": {"cell-plot-A": {"id": "cell-plot-A", "type": "cell-plot", "title": "A", "config": view["layout"]["panelConfigs"]["cell-plot-A"]}}}), "page": "an-earlier-page"})


def _load_last_session(page):  # noqa: F811
    page.click("#btn-load-session")
    page.wait_for_function("() => { const b = document.querySelector('#session-modal .last-session .session-load'); return b && !b.disabled; }", timeout=30000)
    page.locator("#session-modal .last-session .session-load").first.click()


def test_a_last_session_on_the_part_the_server_chose_names_that_part(page, opens_on_a_part):  # noqa: F811
    _start(page, opens_on_a_part, 100)
    page.evaluate("() => window.sessionManager.saveToLocalStorage()")
    kept = page.evaluate(KEPT)
    assert kept["view"]["subset"]["n"] == 100, "the autosave names the part"
    _last_session(page, opens_on_a_part, kept)
    page.goto(_link(opens_on_a_part, "two", subset=PART))
    _stands(page, 50, "two")
    _load_last_session(page)
    _stands(page, 100, "one")


@pytest.mark.parametrize("door", ["the page opens the dataset", "another dataset is opened", "Refresh"])
def test_no_last_session_is_written_that_leaves_open_which_cells_it_shows(page, opens_on_a_part, door):  # noqa: F811
    """The moment before the server has said which part it opens."""
    other, held, open_ = opens_on_a_part[1].replace("a.zarr", "b.zarr"), [], []

    def keep(route):
        held.append(route) if not open_ else route.continue_()
    if door != "the page opens the dataset":
        _start(page, opens_on_a_part, 100)
        page.evaluate("() => localStorage.clear()")
    page.route("**/data/subset*", keep)
    if door == "the page opens the dataset":
        page.goto(_link(opens_on_a_part, "one"), wait_until="commit")
    elif door == "Refresh":
        page.click("#refresh-dataset")
    else:
        start_open_dataset(page, other)
    _wait(page, lambda: len(held) > 0, "the case: the part is asked for")
    said = page.evaluate("async () => window.sessionManager ? (await window.sessionManager.saveToLocalStorage()).status : 'no page yet'")
    kept = page.evaluate(KEPT)
    open_.append(True)
    for route in held:
        route.continue_()
    assert not kept or "subset" in kept["view"], f"{said}: {kept and kept['dataset']}"


def test_a_last_session_that_names_no_cells_loads_no_grown_dataset_whole(page, opens_on_a_part):  # noqa: F811
    """Written when the dataset was below the size that opens whole; opened from the start page: as many cells as the server shows."""
    _last_session(page, opens_on_a_part)
    page.goto(opens_on_a_part[0] + "/")
    page.locator(".welcome-restore-last .welcome-restore-btn").click(timeout=30000)
    _stands(page, 100, "one")


@pytest.mark.parametrize("answer, points, color", [("Load all 200 cells", 200, "one"), ("Stay", 50, "two")])
def test_a_last_session_of_a_grown_dataset_asks_over_a_part(page, opens_on_a_part, answer, points, color):  # noqa: F811
    _last_session(page, opens_on_a_part)
    page.goto(_link(opens_on_a_part, "two", subset=PART))
    _stands(page, 50, "two")
    page.wait_for_function("() => !!(history.state && history.state.azPage)", timeout=20000)
    before, read = (page.evaluate(NAMED), page.evaluate(STEP)), _cells_read(page)
    _load_last_session(page)
    asked = page.locator(".notification-ask", has_text="Load 200 cells?")
    asked.wait_for(timeout=20000)
    assert not read, "nothing is loaded before the answer"
    asked.get_by_role("button", name=answer).click()
    _stands(page, points, color)
    if answer == "Stay":
        assert (page.evaluate(NAMED), page.evaluate(STEP)) == before and not read


@pytest.mark.parametrize("door", ["a link", "a panel set"])
def test_every_cell_declined_leaves_view_address_and_undo(page, opens_on_a_part, door):  # noqa: F811
    """A link or a set of every cell, opened over a part by somebody who then stays."""
    _start(page, opens_on_a_part, subset=PART)
    before, read = (page.evaluate(NAMED), page.evaluate(STEP)), _cells_read(page)
    if door == "a link":
        page.evaluate("() => document.getElementById('btn-open-link').click()")
        page.wait_for_selector("#open-link-field", state="visible", timeout=20000)
        page.fill("#open-link-field", _link(opens_on_a_part, "two", subset=None))
        page.wait_for_function("() => !document.getElementById('open-link-open').disabled", timeout=60000)
        said = page.inner_text("#open-link-card")
        assert "200" in said, said
        page.click("#open-link-cancel")
        page.wait_for_selector("#open-link-field", state="hidden", timeout=20000)
    else:
        page.evaluate(LOAD, [_set(opens_on_a_part, "two", subset=None), {}])
        asked = page.locator(".notification-ask", has_text="Load 200 cells?")
        asked.wait_for(timeout=20000)
        asked.get_by_role("button", name="Stay").click()
    _stands(page, 50, "one")
    expect_stays(lambda: (page.evaluate(NAMED), page.evaluate(STEP)) == before, "nothing was opened, nothing is written", page=page, seconds=4)
    assert not read, read

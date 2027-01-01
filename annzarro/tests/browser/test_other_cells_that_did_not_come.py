"""Other cells are chosen, their panels still load, and other cells are chosen once more: that second choice does not come (canceled, refused, or dropped
while it waits for its turn). The first one stands: the header names its cells, and each panel comes to show them with nothing else pressed.
By itself: a user who thinks better of the second choice and presses Cancel, on a dataset whose values take longer than its names.

Every value is held against the file by its cell's name: in the plots, the table, the CSV. The Cancel of the panels' own load, with nothing newer asked, is
in test_a_cancel_once_the_other_cells_are_there.py. Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import base64
import csv
import json
import re
import shutil

import anndata as ad
import numpy as np
import pytest
import zarr

from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.browser.test_a_cancel_once_the_other_cells_are_there import AS_THEY_LAND, SAY, WAITS, _held, _open, _press, _view
from annzarro.tests.browser.test_a_plot_follows_its_settings_after_other_cells_were_given_up import C, CELLS, KINDS, STORE, TABLE, _table, _until, _wait, page  # noqa: F401  (page: a fixture)
from annzarro.tests.browser.test_after_a_refresh_the_user_goes_on import SHOWN as POINTS
from annzarro.tests.browser.test_computed_from_the_present_state import SAVE
from annzarro.tests.browser.test_a_link_without_its_dataset import _close_notices
from annzarro.tests.browser.test_panel_set_loads_closed import BTN, _choose_file
from annzarro.tests.browser.test_render_drift import _menu_control
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import start_open_dataset, wait_for_open, wait_until_settled

B, T, COUNTS = "cell-plot-B", TABLE[C], "total_counts"
VALUES = r"/data/(layer|obs\?|obsm|var\?)"
ASKS = r"/data/cells"
NAMES = "async () => (await import('/static/js/data-manager.js')).DataManager.getCells().map(String)"
HEAD = "() => document.getElementById('cell-count').textContent"
ROWS = """(id) => { const tile = document.querySelector(`.tile[data-tile-id='${id}']`);
    if (!tile) return { rows: [], info: 'no table' };
    return { rows: [...tile.querySelectorAll('tbody tr')].map((tr) => [...tr.cells].map((c) => c.textContent.trim())).filter((r) => r.length > 1), info: tile.querySelector('.dataTables_info')?.textContent || '' }; }"""
WORDS = "() => [...document.querySelectorAll('.tile')].map((t) => t.innerText.replace(/\\s+/g, ' ').slice(0, 420))"
PLOT = {**KINDS[C], "color": {**KINDS[C]["color"], "locked": True}}
LIST = {"title": "Cells", **_table(C)}
PLAIN = {k: v for k, v in LIST.items() if k != "searchBuilderConfig"}
VIEWS = {"a plot alone": {C: PLOT}, "a table alone": {T: PLAIN}, "a plot under a table's filter": {C: {**PLOT, "tableFilter": T, "removeNonTableEntries": True}, B: PLOT, T: LIST}}
#: the change's Cancel, in the very task in which the page has stopped its panels for the newer choice, which then still waits for its turn
WHILE_IT_WAITS = """() => { const manager = window.PanelManager, stop = manager.abortUpdates; window.__pressed = null;
    manager.abortUpdates = function () { manager.abortUpdates = stop; const out = stop.apply(this, arguments);
        queueMicrotask(() => { const tag = [...document.querySelectorAll(".ps-tag[data-tag='wait']")].find((e) => e.offsetParent); if (tag) tag.click();
            const over = [...document.querySelectorAll(".ps-pop[data-pop='wait']")].find((e) => e.offsetParent), button = over && [...over.querySelectorAll('button')].find((e) => e.textContent.trim() === 'Cancel');
            window.__pressed = button ? over.innerText : 'no Cancel'; if (button) button.click(); });
        return out; }; }"""
#: window.__told: each round in which the panels are told of cells or of a dataset, with the number of cells that the page had then
TOLD = """async () => { const { DataManager } = await import('/static/js/data-manager.js'), manager = window.PanelManager, tell = manager.notifyPanels; window.__told = [];
    manager.notifyPanels = function (what) { if (/subset|dataset/.test(what)) window.__told.push(`${what} ${DataManager.getCells().length}`); return tell.apply(this, arguments); }; }"""


def _another(data):
    """The two datasets have the same cells with other values."""
    x = zarr.open(str(data / STORE), mode="r+")
    for key in ("obsm/X_umap", f"obs/{COUNTS}"):
        x[key][:] = x[key][:] * 2 + 1


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=_another)
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def own(tmp_path_factory):
    """A server and its datasets for one test, which writes a file anew."""
    root, proc, data = start_server(tmp_path_factory, prepare=_another)
    yield root, data
    proc.terminate()
    proc.wait(10)


def _written_anew(server):  # noqa: F811
    """The same cells, each with the values that the cell at the other end had."""
    store = server[1] / STORE
    x = ad.read_zarr(store)
    x.obsm["X_umap"], x.obs[COUNTS] = np.asarray(x.obsm["X_umap"])[::-1].copy(), np.asarray(x.obs[COUNTS])[::-1].copy()
    shutil.rmtree(store)
    x.write_zarr(store)


def _file(server, store=STORE):  # noqa: F811
    """Of every cell by its name: x, y and color as the plots draw them, and the table's value."""
    x = ad.read_zarr(server[1] / store)
    gene = np.asarray(x[:, ["GENE004"]].X.todense()).ravel()
    return {str(name): row for name, *row in zip(x.obs_names, np.asarray(x.obsm["X_umap"])[:, 0], np.asarray(x.obsm["X_umap"])[:, 1], gene, x.obs[COUNTS])}


def _near(a, b):
    """False for a cell of the table that has no number yet."""
    try:
        return bool(np.isclose(float(a), float(b), rtol=1e-3, atol=1e-3))
    except ValueError:
        return False


def _wrong(page, file, panels, n=None):  # noqa: F811
    """What does not show just the cells that the page has, each with its values of the file; empty where all is right."""
    names, out = page.evaluate(NAMES), []
    if n is not None and (len(names) != n or not page.evaluate(HEAD).strip().startswith(str(n))):
        out.append(f"the page has {len(names)} cells, its header says {page.evaluate(HEAD)!r}")
    for id, config in panels.items():
        kept = {c for c in names if (config.get("tableFilter") is None and "searchBuilderConfig" not in config) or file[c][3] > 5578}
        if id == T:
            seen = page.evaluate(ROWS, id)
            total = re.search(r"of ([0-9,]+)", seen["info"])
            if not total or int(total[1].replace(",", "")) != len(kept):
                out.append(f"{id}: {seen['info']!r}, due {len(kept)}")
            out += [f"{id}: {row}" for row in seen["rows"] if row[0] not in kept or not _near(row[1].replace(",", ""), file[row[0]][3])][:2]
        else:
            points = page.evaluate(POINTS, f".tile[data-tile-id='{id}']")
            if sorted(p[0] for p in points) != sorted(kept):
                out.append(f"{id}: {len(points)} points, due {len(kept)}")
            out += [f"{id}: {p}" for p in points if p[0] in file and not all(_near(a, b) for a, b in zip((p[1], p[2], p[4]), file[p[0]]))][:2]
    return out


def _csv(page, file, config):  # noqa: F811
    try:
        with page.expect_download(timeout=20000) as got:
            page.click(f"#export-csv-{T}")
    except BaseException:
        print("NO CSV", page.evaluate("() => [...document.querySelectorAll('.notification')].map((e) => e.innerText)"), page.evaluate(ROWS, T)["info"])
        raise
    with open(got.value.path(), encoding="utf-8-sig") as text:
        rows = list(csv.reader(line for line in text if not line.startswith("#")))[1:]
    due = [c for c in page.evaluate(NAMES) if "searchBuilderConfig" not in config or file[c][3] > 5578]
    assert sorted(r[0] for r in rows) == sorted(due) and all(_near(r[1], file[r[0]][3]) for r in rows), "the CSV has the cells shown, each with its own value"


def _comes(page, file, panels, n=None):  # noqa: F811
    """Nothing pressed: every panel shows the cells of the header, no word stands that something loads or was canceled, and each gives its file."""
    try:
        _wait(page, lambda: not _wrong(page, file, panels, n), "every panel shows the cells that the header names", timeout=20)
    except BaseException:
        print("TOLD", page.evaluate("() => window.__told"))
        print("STANDS", _wrong(page, file, panels, n), "| canceled at", page.evaluate(SAY), "| says", page.evaluate(WORDS))
        raise
    wait_until_settled(page)
    assert not _wrong(page, file, panels, n) and page.evaluate(SAY) == [] and not page.locator(WAITS).filter(visible=True).count(), page.evaluate(WORDS)
    print("TOLD", page.evaluate("() => window.__told"))
    graphics = page.evaluate("() => !!document.createElement('canvas').getContext('webgl')")
    for id, config in sorted(panels.items(), key=lambda one: one[0] != T):
        if id == T:
            _csv(page, file, config)
        else:
            given = page.evaluate(SAVE, id)
            print("FILE", id, given)
            assert (given["saved"], given["copied"]) == ((1, 1) if graphics else (0, 0)), given


def _dialog(page, n):  # noqa: F811
    """The user's own choice of `n` cells, ready to be applied: a number that is offered, or typed."""
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible")
    offered = page.locator(f'#subset-presets button[data-n="{n}"]')
    (offered if offered.count() else page.locator("#subset-presets button[data-n]")).first.click()
    if page.input_value("#subset-n") != str(n):
        page.fill("#subset-n", str(n))
        page.press("#subset-n", "Tab")
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")


def _choose(page, n):  # noqa: F811
    _dialog(page, n)
    page.click("#subset-apply")
    page.wait_for_selector(".modal-backdrop", state="detached")


#: opens the waiting badges until one names the change of cells, and presses its Cancel in the same task: a panel's own load may take a badge over; what they said
CANCEL = """() => { const open = () => [...document.querySelectorAll(".ps-pop[data-pop='wait']")].find((e) => e.offsetParent), said = [];
    for (const tag of [...document.querySelectorAll(".ps-tag[data-tag='wait']")].filter((e) => e.offsetParent)) {
        if (!open()) tag.click(); const over = open(); said.push(over ? over.innerText : 'no words');
        const button = over && /Loading (cells|part)/.test(over.innerText) && [...over.querySelectorAll('button')].find((e) => e.textContent.trim() === 'Cancel');
        if (button) { button.click(); return ['PRESSED', ...said]; }
        if (over) tag.click(); }
    return said; }"""



def _press_cancel(page):  # noqa: F811
    said = []
    _wait(page, lambda: said.append(page.evaluate(CANCEL)) or said[-1][:1] == ["PRESSED"], "a tile says that cells are loaded, with a Cancel", timeout=10)
    print("BADGES", said[-1])


def _first(page, server, view, n=100):  # noqa: F811
    """Every panel shows all cells; `n` of them are chosen, and are there, and their values are held. Returns the panels, the file and what lets the values go."""
    panels = VIEWS[view]
    _view(page, server, panels)
    file = _file(server)
    assert not _wrong(page, file, panels, 200), "the case: all cells are shown"
    release, asked = _held(page, VALUES)
    page.evaluate(TOLD)
    _choose(page, n)
    _until(page, CELLS, n, "the case: the first choice is there")
    _wait(page, lambda: len(asked) > 0, "the case: its panels load")
    return panels, file, release, asked


def _step_back(page, by):  # noqa: F811
    title = lambda: page.get_attribute("#view-undo", "title")  # noqa: E731
    before = title()
    print("UNDO SAYS", before)
    page.click("#view-undo") if by == "Undo" else page.go_back()
    _wait(page, lambda: title() != before, "the case: a step was taken back")


def _none_of_before(page, panels):  # noqa: F811
    for id in panels:
        if id != T:
            given = page.evaluate(SAVE, id)
            assert not given["saved"] and not given["copied"], f"a file of the cells of before: {given}"


def _does_not_come(page, panels, how, n=50, press="#subset-apply"):  # noqa: F811
    """The dialog stands ready before anything is refused: it asks the server for its numbers itself."""
    if press == "#subset-apply":
        _dialog(page, n)
    if how == "refused":
        page.route(re.compile(r"/data/(cells|subset)"), lambda route: route.fulfill(status=500, content_type="application/json", body='{"detail": "made to fail"}'))
        page.click(press)
        page.wait_for_function("() => document.body.innerText.includes('Cell subset not changed')", timeout=30000)
        page.unroute(re.compile(r"/data/(cells|subset)"))
    elif how == "canceled":
        _, asked = _held(page, ASKS)
        page.click(press)
        _wait(page, lambda: len(asked) > 0, "the case: the second choice is asked for")
        _press_cancel(page)
        page.unroute(re.compile(ASKS))
    else:
        page.evaluate(WHILE_IT_WAITS)
        page.click(press)
        page.wait_for_function("() => window.__pressed !== null", timeout=30000)
        assert "Loading cells" in page.evaluate("() => window.__pressed"), page.evaluate("() => window.__pressed")
    # the choice is over: the header and the part's box name what the page has, also while its panels still load that
    _wait(page, lambda: page.get_attribute("#cell-count", "data-pending") != "true", "the header names no number that is only asked for", timeout=5)
    names = len(page.evaluate(NAMES))
    assert page.evaluate(HEAD).strip().startswith(str(names)), f"the page has {names} cells, its header says {page.evaluate(HEAD)!r}"
    if press != "#subset-apply":
        assert page.get_attribute("#subset-parts", "aria-busy") == "false", "the part's box names the part that is shown, none that is only asked for"


#: "dropped as it waits" at a table alone: a plot's badge still names its own load in that moment, so that nobody can press the change's Cancel there
@pytest.mark.parametrize("view, how", [(view, how) for view in VIEWS for how in ("canceled", "refused", "dropped as it waits") if how != "dropped as it waits" or view == "a table alone"])
def test_the_first_choice_is_shown_when_the_second_does_not_come(page, server, view, how):  # noqa: F811
    panels, file, release, asked = _first(page, server, view)
    _does_not_come(page, panels, how)
    _none_of_before(page, panels)
    before = len(asked)
    release()
    _comes(page, file, panels, 100)
    print("ASKED ANEW", len(asked) - before)


@pytest.mark.parametrize("how", ["canceled", "refused"])
def test_a_step_to_the_next_part_that_does_not_come(page, server, how):  # noqa: F811
    panels, file, release, _ = _first(page, server, "a plot under a table's filter", 50)
    _does_not_come(page, panels, how, press="#subset-part-next")
    release()
    _comes(page, file, panels, 50)


@pytest.mark.parametrize("when", ["as it is asked for", "at once"])
def test_two_steps_of_the_part_in_a_row_the_last_canceled(page, server, when):  # noqa: F811
    """The box shows the part that is asked for, the newest of them; after the Cancel the one that is shown."""
    panels, file, release, _ = _first(page, server, "a plot under a table's filter", 50)
    box = "() => [...document.querySelectorAll('#subset-parts input')].map((e) => e.value)"
    shown = page.evaluate(box)
    _, asked = _held(page, ASKS)
    page.click("#subset-part-next")
    _wait(page, lambda: len(asked) > 0, "the case: the next part is asked for")
    first, stands = len(asked), lambda: page.evaluate(box) == shown and page.get_attribute("#subset-parts", "aria-busy") == "false"
    if when == "at once":      # the badge still names the first step, and its Cancel ends that one; the second has a Cancel of its own
        said = page.evaluate("() => { document.getElementById('subset-part-next').click(); return (" + CANCEL + ")(); }")
        assert said[0] == "PRESSED" and "Loading part 2" in said[-1], f"the case: the badge names the first step {said}"
        _wait(page, lambda: len(asked) > first, "the second step goes on")
        said = page.evaluate(CANCEL)
        assert said[0] == "PRESSED" and "Loading part 3" in said[-1], f"the badge names what its Cancel ends {said}"
    else:
        page.click("#subset-part-next")
        assert page.evaluate(box) != shown and page.get_attribute("#subset-parts", "aria-busy") == "true", "the box follows the part that is asked for"
        _wait(page, lambda: len(asked) > first, "the case: the part after it is asked for")
        _press_cancel(page)
    _wait(page, stands, "the box names the part that is shown", timeout=5)
    page.unroute(re.compile(ASKS))
    release()
    _comes(page, file, panels, 50)


@pytest.mark.parametrize("third", ["canceled", "refused", "comes"])
def test_three_choices_in_a_row(page, server, third):  # noqa: F811
    """The second is still asked for as the third is made: none, or the third alone, is what the panels are told of."""
    panels, file, release, _ = _first(page, server, "a plot under a table's filter")
    land, asked = _held(page, ASKS)
    _choose(page, 50)
    _wait(page, lambda: len(asked) > 0, "the case: the second choice is asked for")
    if third == "comes":
        _choose(page, 150)
        land()
        _until(page, CELLS, 150, "the third choice is there, its panels still load")
        # the end of the second leaves the header to the third, which is still under way
        assert page.evaluate(HEAD).strip().startswith("150") and page.get_attribute("#cell-count", "data-pending") == "true", page.evaluate(HEAD)
    else:
        page.unroute(re.compile(ASKS))
        _does_not_come(page, panels, third, 150)
    release()
    _comes(page, file, panels, 150 if third == "comes" else 100)


def test_a_second_choice_that_comes_is_the_one_shown(page, server):  # noqa: F811
    """A guard: it is so without a cure too."""
    panels, file, release, _ = _first(page, server, "a plot under a table's filter")
    _choose(page, 50)
    _until(page, CELLS, 50, "the second choice is there")
    release()
    _comes(page, file, panels, 50)


def test_cancel_once_more_while_the_first_choice_loads_again(page, server):  # noqa: F811
    """Now it is the panels' own load that is canceled: they say so, and Load brings the cells of the header."""
    panels, file, release, asked = _first(page, server, "a plot alone")
    _does_not_come(page, panels, "canceled")
    _wait(page, lambda: page.evaluate("() => window.__told.length") == 2 and page.locator(WAITS).filter(visible=True).count(), "the panels load the first choice again")
    page.locator(WAITS).filter(visible=True).first.click()
    _press(page, page.locator(".ps-pop[data-pop='wait'] button").filter(has_text="Cancel").filter(visible=True).first)
    _wait(page, lambda: page.evaluate(SAY) == [C], "the plot says that its load was canceled")
    release()
    page.locator(".ps-tag[data-tag='cancelled']").filter(visible=True).first.click()
    _press(page, page.locator(".ps-pop button").filter(has_text=re.compile("^Load$")).filter(visible=True).first)
    _comes(page, file, panels, 100)


@pytest.mark.parametrize("when", ["the second still asked for", "the second canceled"])
@pytest.mark.parametrize("then", ["Refresh", "another dataset"])
def test_the_dataset_is_opened_in_between(page, server, then, when):  # noqa: F811
    """Whatever cells the opening shows: every panel shows those, and each value is of the dataset that is open."""
    panels, file, release, _ = _first(page, server, "a plot under a table's filter")
    if when == "the second canceled":
        _does_not_come(page, panels, "canceled")
    else:
        land, asked = _held(page, ASKS)
        _choose(page, 50)
        _wait(page, lambda: len(asked) > 0, "the case: the second choice is asked for")
        page.unroute(re.compile(ASKS))
    if then == "Refresh":
        page.click("#refresh-dataset")
    else:
        file = _file(server, "fixture_small.zarr")
        start_open_dataset(page, str(server[1] / "fixture_small.zarr"))
    release()
    if then != "Refresh":
        wait_for_open(page, "fixture_small.zarr")
    if when != "the second canceled":
        land()
    wait_until_settled(page)
    print("CELLS", len(page.evaluate(NAMES)), page.evaluate(HEAD), "| panels", page.evaluate("() => [...document.querySelectorAll('.tile[data-tile-id]')].map((t) => t.dataset.tileId)"))
    _comes(page, file, panels)


def test_another_dataset_that_does_not_open_in_between(page, server):  # noqa: F811
    """The second choice waits for the opening and is asked for once more: the dataset that stays open comes to show it."""
    panels, file, release, _ = _first(page, server, "a plot under a table's filter")
    land, asked = _held(page, ASKS)
    _choose(page, 50)
    _wait(page, lambda: len(asked) > 0, "the case: the second choice is asked for")
    page.route(re.compile(r"/data/(cells|genes)\?.*fixture_small"), lambda route: route.fulfill(status=500, content_type="application/json", body='{"detail": "made to fail"}'))
    start_open_dataset(page, str(server[1] / "fixture_small.zarr"))
    page.wait_for_function("() => document.body.innerText.includes('Dataset not opened')", timeout=30000)
    assert page.get_attribute("#cell-count", "data-pending") == "true", "the header marks the number as asked for, not yet shown"
    page.locator(".notification button").first.click()      # the notice lies over the table's buttons
    land()
    release()
    _comes(page, file, panels, 50)


@pytest.mark.parametrize("by", ["Undo", "Back"])
def test_undo_of_a_choice_whose_panels_load_and_of_a_setting_changed_meanwhile(page, server, by):  # noqa: F811
    """One choice alone. A setting changed while its panels load is no step of its own: one step takes both back, and the plot shows the cells it leads to."""
    panels, file, release, _ = _first(page, server, "a plot alone")
    assert _menu_control(C, "reverse-colormap", "toggle")(page) is not False, "the case: a setting is changed"
    page.keyboard.press("Escape")
    page.wait_for_function("() => !document.getElementById('view-undo').disabled")
    _step_back(page, by)
    release()
    _comes(page, file, panels)
    print("UNDO LED TO", len(page.evaluate(NAMES)), "cells")


@pytest.mark.parametrize("by", ["Undo", "Back"])
def test_two_steps_back_in_a_row_while_the_first_choice_loads(page, server, by):  # noqa: F811
    """A setting, then other cells. The first step leads to all cells and is still loading them as the second one, of the same cells, takes the setting back."""
    panels = VIEWS["a plot under a table's filter"]
    _view(page, server, panels)
    file, settings = _file(server), "(id) => !!window.PanelManager.getPanel(id).getConfig().colorReversed"
    before = page.evaluate(settings, C)
    assert _menu_control(C, "reverse-colormap", "toggle")(page) is not False, "the case: a setting is changed"
    _wait(page, lambda: page.evaluate(settings, C) != before, "the case: the plot has the setting")
    page.keyboard.press("Escape")
    page.wait_for_function("() => !document.getElementById('view-undo').disabled")
    _wait(page, lambda: "color map" in page.get_attribute("#view-undo", "title"), "the case: the setting is a step of its own")
    release, asked = _held(page, VALUES)
    page.evaluate(TOLD)
    _choose(page, 100)
    _until(page, CELLS, 100, "the case: the choice is there")
    _wait(page, lambda: len(asked) > 0, "the case: its panels load")
    _step_back(page, by)
    _step_back(page, by)
    release()
    _comes(page, file, panels, 200)
    assert page.evaluate(settings, C) == before, "the second step took the setting back"


def test_where_undo_leads_after_the_second_choice_was_canceled(page, server):  # noqa: F811
    panels, file, release, _ = _first(page, server, "a plot under a table's filter")
    _does_not_come(page, panels, "canceled")
    release()
    _comes(page, file, panels, 100)
    for step in ("first", "second"):
        if page.is_disabled("#view-undo"):
            print("UNDO, the", step, "press: nothing to undo")
            break
        print("UNDO, the", step, "press says", page.get_attribute("#view-undo", "title"))
        page.click("#view-undo")
        wait_until_settled(page)
        print("  and leads to", len(page.evaluate(NAMES)), "cells")
        _comes(page, file, panels)


@pytest.mark.parametrize("view", ["a plot alone", "a plot under a table's filter"])
def test_cancel_in_the_moment_the_second_choice_is_there(page, server, view):  # noqa: F811
    """The page has its cells by then, or keeps the first ones: each panel shows those of the header, or says that its load was canceled and Load brings them."""
    panels, file, release, _ = _first(page, server, view)
    land, asked = _held(page, ASKS)
    _choose(page, 50)
    _wait(page, lambda: len(asked) > 0, "the case: the second choice is asked for")
    page.locator(WAITS).filter(visible=True).first.click()
    page.locator(".ps-pop[data-pop='wait'] button").filter(has_text="Cancel").filter(visible=True).first.wait_for()
    page.evaluate(AS_THEY_LAND, 50)
    land()
    _wait(page, lambda: page.evaluate("() => window.__pressed"), "Cancel is pressed as the cells land")
    assert "Loading cells" in page.evaluate("() => window.__pressed"), "the case: it is the change's own Cancel"
    release()
    wait_until_settled(page)
    said = page.evaluate(SAY)
    print("CELLS", len(page.evaluate(NAMES)), "| canceled at", said, "| not right", _wrong(page, file, panels))
    stopped = page.locator(".ps-tag[data-tag='cancelled']").filter(visible=True)      # a plot under a table's filter may wait for the table's, and have no Load of its own
    for _ in said:
        if not stopped.count():
            break
        stopped.first.click()
        _press(page, page.locator(".ps-pop button").filter(has_text=re.compile("^Load$")).filter(visible=True).first)
        wait_until_settled(page)
    _comes(page, file, panels)


@pytest.mark.parametrize("by", ["Undo", "Back"])
def test_undo_while_the_first_choice_loads_again(page, server, by):  # noqa: F811
    """The second choice is canceled, the panels load the first one again, and a step is taken back: whichever cells it leads to, every panel shows those of the header."""
    panels, file, release, asked = _first(page, server, "a plot under a table's filter")
    _does_not_come(page, panels, "canceled")
    print("UNDO SAYS", page.get_attribute("#view-undo", "title"))      # the canceled choice may still be a step of its own while the panels load: the step takes back the canceled choice itself, and the first one stays
    before = len(page.evaluate(NAMES))
    page.click("#view-undo") if by == "Undo" else page.go_back()
    release()
    wait_until_settled(page)
    print("CELLS before the step", before, "| after it", len(page.evaluate(NAMES)))
    _comes(page, file, panels)


SETTING = "(id) => !!window.PanelManager.getPanel(id).getConfig().colorReversed"


def _set(page):  # noqa: F811
    before = page.evaluate(SETTING, C)
    assert _menu_control(C, "reverse-colormap", "toggle")(page) is not False, "the case: a setting is changed"
    page.keyboard.press("Escape")
    _wait(page, lambda: page.evaluate(SETTING, C) != before, "the case: the plot has the setting")
    return before


@pytest.mark.parametrize("by", ["Undo", "Back"])
@pytest.mark.parametrize("changed", ["before the Refresh", "never"])
def test_undo_of_a_setting_while_a_refresh_loads(page, own, changed, by):  # noqa: F811
    """Another program has written the file anew. The step leads to the same dataset and the same cells: each has its value of the file as it is now."""
    panels = VIEWS["a plot under a table's filter"]
    _view(page, own, panels)
    old, loads = _file(own), []
    page.on("console", lambda message: loads.append(message.text) if re.match("Loading dataset:|Skipping duplicate dataset load", message.text) else None)
    before = page.evaluate(SETTING, C)
    if changed == "never":      # two entries of one view: no panel differs between them
        page.evaluate("() => history.pushState(history.state, '', location.href)")
    if changed == "before the Refresh":
        before = _set(page)
        _wait(page, lambda: "color map" in (page.get_attribute("#view-undo", "title") or ""), "the case: the setting is a step of its own")
    _written_anew(own)
    file = _file(own)
    assert any(not _near(old[c][0], file[c][0]) for c in file), "the case: the file has other values"
    release, asked = _held(page, VALUES)
    page.evaluate(TOLD)
    page.click("#refresh-dataset")
    _wait(page, lambda: len(asked) > 0, "the case: the panels load")
    print("UNDO SAYS", page.get_attribute("#view-undo", "title"), "| told", page.evaluate("() => window.__told"), "| asked", len(asked))
    loads.clear()
    page.click("#view-undo") if by == "Undo" and changed != "never" else page.go_back()
    release()
    wait_until_settled(page)
    print("THE STEP", "opened the dataset anew" if loads else "found it open", loads, "| told", page.evaluate("() => window.__told"))
    print("THE SETTING before", before, "| after the step", page.evaluate(SETTING, C), "| wrong", _wrong(page, file, panels), "| of the file of before", _wrong(page, old, panels) == [])
    print("NOTICES", page.evaluate("() => [...document.querySelectorAll('.notification')].map((e) => e.innerText)"))
    _close_notices(page)      # "Same size, other fields" is true, and lies over the table's buttons
    _comes(page, file, panels, 200)
    assert page.evaluate(SETTING, C) == before, "the step took the setting back"
    page.click("#refresh-dataset")
    wait_until_settled(page)
    _close_notices(page)
    _comes(page, file, panels, 200)


def _open_over(page, by, link, view, before, tmp_path):  # noqa: F811
    """The view of `link`, whose setting is not `before`, is opened over the one on screen from the page itself, and its panels' values are held. Returns what lets them go."""
    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache()")      # as a minute later
    if by == "a panel set":
        path = tmp_path / "set.json"
        path.write_text(json.dumps({"annzarro_panel_set": 1, "name": "set", "view": view, "dataset": {"path": STORE}}))
        load = _choose_file(page, path).locator(BTN["full"])
    elif by == "the last session":
        page.click("#btn-load-session")
        load = page.locator("#session-modal .last-session .session-load").first
    else:
        page.click("#btn-open-link")
        page.fill("#open-link-field", link)
        page.wait_for_function("() => !document.getElementById('open-link-open').disabled", timeout=60000)
        load = page.locator("#open-link-open")
    load.wait_for(timeout=20000)
    release, asked = _held(page, VALUES)
    load.click()
    _wait(page, lambda: len(asked) > 0, "the case: the panels load")
    _wait(page, lambda: page.evaluate(SETTING, C) != before, "the case: the second view is there")
    return release


def _back_over_it(page):  # noqa: F811
    page.go_back() if page.locator(".modal.show").count() else page.click("#view-undo")      # where the dialog stands over the page while the view loads, the browser's Back is the way


@pytest.mark.parametrize("by", ["a link", "a panel set", "the last session"])
def test_undo_while_a_view_just_opened_loads(page, server, by, tmp_path):  # noqa: F811
    """Two views of one dataset with the same cells, a setting apart. The second is opened over the first from the page itself, and while its panels load the user takes that back."""
    panels, file = VIEWS["a plot under a table's filter"], _file(server)
    _view(page, server, panels)
    before = _set(page)
    _wait(page, lambda: "color map" in (page.get_attribute("#view-undo", "title") or ""), "the case: the setting is a step of its own")
    wait_until_settled(page)
    link, view = page.url, page.evaluate("() => window.sessionManager.captureView()")
    page.wait_for_function("() => [localStorage, sessionStorage].some((s) => Object.keys(s).some((k) => /\"colorReversed\":true/.test(s.getItem(k) || '')))", timeout=60000)      # autosaved: the last session of the page left
    _view(page, server, panels)
    release = _open_over(page, by, link, view, before, tmp_path)
    _back_over_it(page)
    release()
    _wait(page, lambda: page.evaluate(SETTING, C) == before, "the case: the step is there")
    wait_until_settled(page)
    if page.locator("#session-modal").is_visible():
        print("THE DIALOG stands after the step")
        page.locator("#session-modal .btn-close").click()
        page.locator("#session-modal").wait_for(state="hidden")
    _comes(page, file, panels, 200)


def test_a_choice_canceled_after_undo_over_a_view(page, server, tmp_path):  # noqa: F811
    """The step over the view leaves nothing behind: a later choice of cells that is canceled over panels at rest tells them nothing."""
    panels, file = VIEWS["a plot under a table's filter"], _file(server)
    _view(page, server, panels)
    before = _set(page)
    _wait(page, lambda: "color map" in (page.get_attribute("#view-undo", "title") or ""), "the case: the setting is a step of its own")
    wait_until_settled(page)
    link, view = page.url, page.evaluate("() => window.sessionManager.captureView()")
    _view(page, server, panels)
    release = _open_over(page, "a panel set", link, view, before, tmp_path)
    _back_over_it(page)
    release()
    _wait(page, lambda: page.evaluate(SETTING, C) == before, "the case: the step is there")
    _comes(page, file, panels, 200)
    page.evaluate(TOLD)
    _does_not_come(page, panels, "canceled")
    _comes(page, file, panels, 200)
    assert page.evaluate("() => window.__told") == [], "nothing was stopped, so nothing is told"


def test_a_second_undo_while_the_view_of_the_first_is_built(page, server, tmp_path):  # noqa: F811
    """A setting, then a panel set. The first step leads back over the set and is still loading its panels as the second one takes the setting back."""
    panels, file = VIEWS["a plot under a table's filter"], _file(server)
    _view(page, server, panels)
    link, view, before = page.url, page.evaluate("() => window.sessionManager.captureView()"), _set(page)
    _wait(page, lambda: "color map" in (page.get_attribute("#view-undo", "title") or ""), "the case: the setting is a step of its own")
    wait_until_settled(page)
    release = _open_over(page, "a panel set", link, view, not before, tmp_path)
    _back_over_it(page)
    _wait(page, lambda: page.evaluate(SETTING, C) != before, "the case: the first step's view is there")
    page.wait_for_function("() => !document.getElementById('view-undo').disabled")
    page.click("#view-undo")
    release()
    _wait(page, lambda: page.evaluate(SETTING, C) == before, "the second step is there")
    _comes(page, file, panels, 200)


@pytest.mark.parametrize("answer", ["Keep without data", "Open anyway"])
def test_a_step_back_to_a_question_while_a_choice_loads_again(page, server, answer):  # noqa: F811
    """A link whose dataset is another one than it was saved on, left without data; a good link over it; a choice of cells, a second one canceled, and back over all of it while the panels load."""
    panels, file, ask = VIEWS["a plot under a table's filter"], _file(server), page.locator(".notification-ask button")
    _view(page, server, panels)
    page.wait_for_function("() => !!((window.sessionManager.captureView().store || {}).fp || {}).n_obs", timeout=30000)
    view, (head, good) = page.evaluate("() => window.sessionManager.captureView()"), page.url.split("#", 1)
    view["store"]["fp"]["n_obs"] += 1
    page.goto("about:blank")
    page.goto(f"{head}#view={base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip('=')}")
    ask.filter(has_text="Keep without data").click(timeout=30000)
    with page.expect_event("load"):      # the page loads itself anew for a link
        page.evaluate("(hash) => { location.hash = hash; }", good)
    _wait(page, lambda: page.evaluate("() => !!(window.annzarro && window.annzarro.getDataset() && window.annzarro.getDataset().status === 'open')"), "the good link's dataset is open")
    wait_until_settled(page)
    assert not _wrong(page, file, panels, 200), "the case: the good view is shown"
    release, asked = _held(page, VALUES)
    page.evaluate(TOLD)
    _choose(page, 100)
    _until(page, CELLS, 100, "the case: the first choice is there")
    _wait(page, lambda: len(asked) > 0, "the case: its panels load")
    _does_not_come(page, panels, "canceled")
    # the entries this page wrote and the link itself; history.length would count the canceled choice too, which lies ahead
    page.evaluate("() => history.go(-(history.state.azIdx + 1))")
    ask.filter(has_text=answer).wait_for(timeout=30000)
    release()
    without = lambda: page.evaluate("() => [...document.querySelectorAll('.tile')].every((t) => /: no data/.test(t.innerText) && !t.querySelector('.js-plotly-plot'))")  # noqa: E731
    expect_stays(without, "no value of before comes while the question stands", page=page, seconds=2)
    ask.filter(has_text=answer).click()
    if answer == "Keep without data":
        expect_stays(without, "every panel goes on saying that it has no data", page=page, seconds=2)
    else:
        _comes(page, file, panels, 200)


@pytest.mark.parametrize("fails", ["at once", "after half a second"])
def test_a_step_during_a_refresh_whose_dataset_cannot_be_read_again(page, own, fails):  # noqa: F811
    """The Refresh has read the file written anew and its panels load; the step opens the dataset once more, and the server fails. The dataset stays open: every panel shows it as it is."""
    panels = VIEWS["a plot under a table's filter"]
    _view(page, own, panels)
    before = _set(page)
    _wait(page, lambda: "color map" in (page.get_attribute("#view-undo", "title") or ""), "the case: the setting is a step of its own")
    _written_anew(own)
    file = _file(own)
    release, asked = _held(page, VALUES)
    page.evaluate(TOLD)
    page.click("#refresh-dataset")
    _wait(page, lambda: len(asked) > 0, "the case: the panels load")
    failed, kept, late = [], [], [fails != "at once"]

    def answer(route):
        route.fulfill(status=500, content_type="application/json", body='{"detail": "made to fail"}')

    def fail(route):
        failed.append(route.request.url)
        kept.append(route) if late[0] else answer(route)
    page.route(re.compile(r"/data/(cells|genes|structure)"), fail)
    page.click("#view-undo")
    if late[0]:
        _wait(page, lambda: kept, "the case: the step asks for the dataset once more")
        page.evaluate("() => new Promise((done) => setTimeout(done, 500))")      # the length of the failure is the case, no wait for anything
        late[0] = False
        while kept:
            answer(kept.pop(0))
    _wait(page, lambda: page.evaluate("() => !window.annzarro.getDataset() || window.annzarro.getDataset().status === 'open'"), "the dataset is open again or still")
    release()
    wait_until_settled(page)
    page.unroute(re.compile(r"/data/(cells|genes|structure)"))
    print("FAILED", failed, "| told", page.evaluate("() => window.__told"), "| the setting before", before, "now", page.evaluate(SETTING, C), "| wrong", _wrong(page, file, panels))
    said = page.locator(".notification-error", has_text="is still open")
    assert said.count() == 1, "the page says that the dataset was not opened again"
    said.locator(".notification-close").click()      # it lies over the table's buttons
    _comes(page, file, panels, 200)

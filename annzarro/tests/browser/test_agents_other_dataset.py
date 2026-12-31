"""What an agent proposed or drew for one dataset while another one is open: "Open X and accept" and "Accept on this dataset", for a drawn plot
"... and add" and "Add to this dataset". Both are the user's press, each is one step of the history, and of the second the agent hears nothing.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

from annzarro.tests.browser.agents_mock import grant
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401 (server and browser are fixtures)
    CHANGED, ONE, P1, P3, _card, _doc, _mock, _open, _tiles, browser, server)
from annzarro.tests.browser.test_what_will_change import plot

IDX = "() => (history.state || {}).azIdx || 0"
OPEN = "() => document.getElementById('notification-container').textContent"
PANELS = "() => window.PanelManager.getAllPanels().length"
SIZE = f"() => window.PanelManager.getPanel('{P1}').getConfig().pointSize"


def _dataset(page, path):
    page.wait_for_function("(name) => window.annzarro.getDataset().path.endsWith(name) && !document.querySelector('.tile[aria-busy=true]')", arg=os.path.basename(path), timeout=60000)


def _says(page, text):
    page.wait_for_function("(t) => document.getElementById('notification-container').textContent.includes(t)", arg=text, timeout=60000)


def _settled(page):
    """The address holds the view on screen."""
    page.wait_for_function("() => window.annzarroHeadless !== undefined")
    page.evaluate("async () => { await window.annzarroHeadless.settled(window.PanelManager.getActivePanels().map((p) => p.getId()), { timeoutMs: 30000 }); await new Promise((r) => setTimeout(r, 1500)); }")


def _elsewhere(browser, server, doc=None, mode="replace", **more):  # noqa: F811
    """A page with dataset a open, and a proposal for b."""
    _, a, b = server
    mock = _mock(a)
    mock.grants = [grant(datasets=[a, b])]
    ctx, page = _open(browser, server, mock)
    _settled(page)
    row = mock.propose(doc or _doc(CHANGED), dataset=b, mode=mode, **more)
    return ctx, page, mock, row, _card(page, row, ready=False)


def _back_at(page, at, size=3):
    """The user's own view is on screen again, as the entry it was: its one plot with its own point size."""
    page.wait_for_function("""([at, id, size]) => { const p = window.PanelManager.getPanel(id); const tiles = [...document.querySelectorAll('.tile-container .tile[data-tile-id]')];
        return ((history.state || {}).azIdx || 0) === at && tiles.length === 1 && tiles[0].dataset.tileId === id && p && p.getConfig().pointSize === size; }""", arg=[at, P1, size], timeout=30000)


def _undo(page):
    page.wait_for_function("() => document.getElementById('view-undo').getAttribute('aria-disabled') !== 'true'", timeout=15000)
    page.keyboard.press("Escape")
    page.evaluate("() => document.getElementById('view-undo').click()")


def test_open_and_accept_is_one_step_there_and_back(server, browser):  # noqa: F811
    _, a, b = server
    ctx, page, mock, row, card = _elsewhere(browser, server)
    assert page.eval_on_selector_all(f"{card} button", "(e) => e.map((b) => b.textContent)") == ["Open b.zarr and accept", "Accept on this dataset", "Decline"]
    at = page.evaluate(IDX)
    page.click(f"{card} button:has-text('Open b.zarr and accept')")
    _says(page, "accepted. Undo returns to the view you had.")
    _dataset(page, b)
    [sent] = mock.count("POST", "accept")
    assert (row["status"], sent["body"]["dataset"], sent["body"].get("here", False)) == ("accepted", b, False)
    _settled(page)
    assert sorted(_tiles(page)) == [P1, P3] and page.evaluate(SIZE) == 9
    assert page.evaluate(IDX) == at + 1, "the switch and the proposal are one step"
    _undo(page)
    _dataset(page, a)
    _back_at(page, at)
    page.wait_for_function("() => document.getElementById('view-redo').getAttribute('aria-disabled') !== 'true'", timeout=15000)
    page.evaluate("() => document.getElementById('view-redo').click()")
    _dataset(page, b)
    page.wait_for_selector(f".tile[data-tile-id='{P3}']", timeout=30000)
    ctx.close()


def test_accept_on_this_dataset_says_which_one_it_shows_and_sends_no_result(server, browser):  # noqa: F811
    _, a, _ = server
    ctx, page, mock, row, card = _elsewhere(browser, server)
    at = page.evaluate(IDX)
    page.click(f"{card} button:has-text('Accept on this dataset')")
    _says(page, "It shows a.zarr now, not b.zarr.")
    assert "Undo returns to the view you had." in page.evaluate(OPEN)
    _settled(page)
    [sent] = mock.count("POST", "accept")
    assert (sent["body"]["dataset"], sent["body"]["here"], row["status"], row["applied"]) == (a, True, "closed", None)
    assert not mock.count("POST", "result") and page.evaluate("() => window.annzarro.getDataset().path").endswith("a.zarr")
    assert sorted(_tiles(page)) == [P1, P3] and page.evaluate(IDX) == at + 1
    _undo(page)
    _back_at(page, at)
    ctx.close()


def test_a_no_after_the_switch_leaves_the_dataset_with_the_users_own_panels(server, browser):  # noqa: F811
    _, a, b = server
    ctx, page, mock, row, card = _elsewhere(browser, server)
    at = page.evaluate(IDX)
    mock.hold = True
    with page.expect_request(lambda request: request.url.endswith("/accept"), timeout=45000):
        page.click(f"{card} button:has-text('Open b.zarr and accept')")
    page.wait_for_function("() => window.annzarro.getDataset().status === 'open'")          # and the route has been handled: the mock holds it
    assert mock.held
    mock.end(row["id"], "withdrawn")
    mock.release()
    _says(page, "Not accepted: the proposal was withdrawn.")
    _dataset(page, b)
    _settled(page)
    assert _tiles(page) == [P1] and page.evaluate(SIZE) == 3 and page.evaluate(PANELS) == 1, "nothing of the proposal"
    assert page.evaluate(IDX) == at + 1
    _undo(page)
    _dataset(page, a)
    ctx.close()


@pytest.mark.parametrize("ends", ["it ended", "the agent was paused or lost it"])
def test_what_ended_during_the_switch_is_not_accepted(server, browser, ends):  # noqa: F811
    _, _, b = server
    ctx, page, mock, row, card = _elsewhere(browser, server)
    page.evaluate("() => { document.addEventListener('datasetChanged', () => { window.__switched = true; }); }")
    real = mock.state

    def state(token=None, opened=None):
        if opened and opened.endswith("b.zarr"):
            if ends == "it ended":
                row["status"] = "withdrawn"
            else:
                mock.proposals[:] = []
        return real(token, opened)

    mock.state = state
    page.click(f"{card} button:has-text('Open b.zarr and accept')")
    _says(page, "This proposal has ended, so only the dataset was opened.")
    _dataset(page, b)
    assert _tiles(page) == [P1] and not mock.count("POST", "accept")
    ctx.close()


@pytest.mark.parametrize("mode", ["replace", "add"])
def test_a_dataset_that_does_not_open_adds_nothing(server, browser, mode):  # noqa: F811
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    _settled(page)
    row = mock.propose(_doc(CHANGED), dataset=os.path.join(os.path.dirname(a), "gone.zarr"), mode=mode)
    page.click(f"{_card(page, row, ready=False)} button:has-text('Open gone.zarr and')")
    _says(page, "gone.zarr was not opened, so nothing was added.")
    assert _tiles(page) == [P1] and page.evaluate(PANELS) == 1 and row["status"] == "pending" and not mock.count("POST", "accept")
    assert page.evaluate(SIZE) == 3
    assert page.evaluate("() => window.annzarro.getDataset().path").endswith("a.zarr")
    ctx.close()


@pytest.mark.parametrize("way", ["open", "here"])
def test_a_proposal_that_adds_panels_has_both_ways_too(server, browser, way):  # noqa: F811
    _, a, b = server
    ctx, page, mock, row, card = _elsewhere(browser, server, mode="add")
    label = {"open": "Open b.zarr and add", "here": "Add to this dataset"}[way]
    page.click(f"{card} button:has-text('{label}')")
    page.wait_for_function("() => window.PanelManager.getAllPanels().length === 3", timeout=60000)
    if way == "here":
        _says(page, "It shows a.zarr now, not b.zarr.")
    _dataset(page, b if way == "open" else a)
    assert _tiles(page) == [P1] and row["status"] == ("accepted" if way == "open" else "closed")
    assert len(mock.count("POST", "result")) == (1 if way == "open" else 0)
    ctx.close()


def test_neither_way_is_taken_without_the_users_press(server, browser):  # noqa: F811
    ctx, page, mock, row, card = _elsewhere(browser, server)
    for way in ("open", "here"):
        out = page.evaluate("async ([row, way]) => (await import('/static/js/agents/proposal-apply.js')).acceptProposal(row, { auto: true, way })",
                            [{k: row[k] for k in ("id", "sha256", "mode", "agent", "dataset", "panels")}, way])
        assert out == {"status": "other_dataset"}
    assert row["status"] == "pending" and not mock.count("POST", "accept") and _tiles(page) == [P1]
    ctx.close()


def test_a_zoom_is_kept_and_named_and_one_that_would_show_nothing_is_reset(server, browser):  # noqa: F811
    umap = {axis: {"type": "obsm", "key": "X_umap", "column": n} for axis, n in (("x", "0"), ("y", "1"))}
    near, far = ({"axes": "elsewhere", "xrange": list(r), "yrange": list(r)} for r in ((-0.5, 0.5), (90, 91)))
    doc = _doc({pid: {**plot(pid), **umap, "z": None, "viewport2D": zoom} for pid, zoom in ((P1, near), (P3, far))})
    ctx, page, _, _, card = _elsewhere(browser, server, doc)
    page.click(f"{card} button:has-text('Accept on this dataset')")
    _says(page, "It shows a.zarr now, not b.zarr. Zoom is as set for b.zarr. A zoom that would show nothing is reset.")
    page.wait_for_function("""([near, far]) => { const zoom = (id) => window.PanelManager.getPanel(id).getConfig().viewport2D;
        return !zoom(far) && zoom(near) && zoom(near).xrange[0] === -0.5 && zoom(near).axes !== 'elsewhere'; }""", arg=[P1, P3], timeout=30000)
    ctx.close()


def _with_drawing(browser, server, dataset, configs=None, drawn="cell-plot-D"):  # noqa: F811
    _, a, _ = server
    mock = _mock(a)
    configs = configs or {drawn: {**plot(drawn), "title": "Drawn"}}
    mock.drawn = [{"id": "d1", "agent": "Claude Code", "at": "2026-12-11T14:00:00Z", "description": "x", "dataset": dataset, "thumb_url": "/x.png", "status": "done",
                   "panels": [{"id": drawn, "type": drawn.rsplit("-", 1)[0], "title": "Drawn", "urls": {"png": "/x.png"}, "python": "pass"}]}]
    mock.details["d1"] = [{"panel": drawn, "panel_set": {"document": {"view": {"layout": {"panelConfigs": configs}}}}}]
    ctx, page = _open(browser, server, mock)
    _settled(page)
    page.click("#btn-agents")
    page.wait_for_selector(".agents-drawn-plot")
    return ctx, page, mock


@pytest.mark.parametrize("way", ["open", "here"])
def test_a_drawn_plot_of_another_dataset_is_added_in_one_step(server, browser, way):  # noqa: F811
    _, a, b = server
    ctx, page, _ = _with_drawing(browser, server, b)
    at = page.evaluate(IDX)
    page.click(f".agents-drawn-plot button:has-text('{'Open b.zarr and add' if way == 'open' else 'Add to this dataset'}')")
    _says(page, "Added to b.zarr. Undo returns to the view you had." if way == "open" else "Added to your view. It shows a.zarr now, not b.zarr.")
    _dataset(page, b if way == "open" else a)
    _settled(page)
    assert len(_tiles(page)) == 2 and page.evaluate(IDX) == at + 1
    _undo(page)
    _dataset(page, a)
    page.wait_for_function("() => window.PanelManager.getAllPanels().length === 1", timeout=30000)
    assert _tiles(page) == [P1] and page.evaluate(IDX) == at
    ctx.close()


def test_a_drawn_plot_of_one_bin_says_that_its_group_is_another_here(server, browser):  # noqa: F811
    """As a panel set of another dataset does: the bins are cut anew, and the plot names what its group was."""
    _, _, b = server
    grouping = {"id": "cell-grouping-G", "version": 1, "title": "Grouping 1", "partitionings": [{"source": {"type": "obs", "key": "grp"}, "binning": {"method": "equal_count", "bins": 4}}]}
    sets = [{"source": {"type": "obs", "key": "A"}, "member": {"levels": ["c:x"]}},
            {"source": {"type": "cell-group", "key": "cell-grouping-G"}, "member": {"group": ["bin:1"], "groupWas": ["grp 3 to 4"]}}]
    venn = {"id": "cell-count-D", "version": 1, "title": "Drawn", "mode": "venn", "sets": sets}
    ctx, page, _ = _with_drawing(browser, server, b, {"cell-count-D": venn, "cell-grouping-G": grouping}, "cell-count-D")
    page.click(".agents-drawn-plot button:has-text('Add to this dataset')")
    _says(page, "It shows a.zarr now, not b.zarr. Groups are matched by name.")
    page.wait_for_function("() => [...document.querySelectorAll('.ccnt-set__note p')].some((p) => p.textContent.startsWith(\"This group has changed: was 'grp 3 to 4', now '\"))", timeout=60000)
    ctx.close()


GROUPING = {"id": "cell-grouping-G", "version": 1, "title": "Types", "partitionings": [{"source": {"type": "obs", "key": "A"}, "labels": {"c:x": "B cells"}}]}
LEGEND = """([id, named]) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    return !!(g && g._fullData) && g._fullData.some((t) => t.x && t.x.length && t.name === 'x') === !named && g._fullData.some((t) => t.name === 'B cells') === named; }"""


@pytest.mark.parametrize("way", ["drawn", "replace", "add"])
def test_names_given_to_groups_come_along_unused_and_one_press_uses_them(server, browser, way):  # noqa: F811
    """As after a switch: cluster 1 of another dataset is another cluster, so the plot shows this dataset's own names until the user says so."""
    _, a, b = server
    drawn = "cell-plot-D"
    of_groups = {**plot(drawn, color={"type": "cell-group", "key": "cell-grouping-G", "column": ""}), "title": "Drawn"}
    configs = {drawn: of_groups, "cell-grouping-G": GROUPING}
    if way == "drawn":
        ctx, page, _ = _with_drawing(browser, server, b, configs)
        page.click(".agents-drawn-plot button:has-text('Add to this dataset')")
    else:
        doc = _doc({drawn: of_groups})
        doc["view"]["layout"]["panelConfigs"]["cell-grouping-G"] = GROUPING
        ctx, page, _, _, card = _elsewhere(browser, server, doc, mode=way)
        page.click(f"{card} button:has-text('{'Add to' if way == 'add' else 'Accept on'} this dataset')")
    _says(page, "It shows a.zarr now, not b.zarr.")
    if way == "add":
        page.wait_for_function("() => window.PanelManager.getAllPanels().length === 3", timeout=60000)
        page.evaluate("() => { for (const p of window.PanelManager.getAllPanels()) if (p.getConfig().title === 'Drawn') window.PanelManager.reopenClosedPanel(p.getId()); }")
    shown = page.evaluate("() => window.PanelManager.getAllPanels().find((p) => p.getConfig().title === 'Drawn').getId()")
    page.wait_for_function(LEGEND, arg=[shown, False], timeout=60000)
    notice = page.locator(".notification", has_text="Names and colors of groups came along from \"b.zarr\"")
    notice.wait_for(timeout=30000)
    assert '"x" was called "B cells"' in notice.inner_text()
    notice.get_by_role("button", name="Use them here too").click()
    page.wait_for_function(LEGEND, arg=[shown, True], timeout=60000)
    ctx.close()


def test_a_drawing_that_is_gone_after_the_switch_adds_nothing(server, browser):  # noqa: F811
    _, _, b = server
    ctx, page, mock = _with_drawing(browser, server, b)
    real = mock.state

    def state(token=None, opened=None):
        if opened and opened.endswith("b.zarr"):
            mock.drawn = []
        return real(token, opened)

    mock.state = state
    page.click(".agents-drawn-plot button:has-text('Open b.zarr and add')")
    _says(page, "This drawing is no longer kept, so only the dataset was opened.")
    assert _tiles(page) == [P1] and page.evaluate(PANELS) == 1
    ctx.close()

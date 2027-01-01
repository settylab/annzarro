"""Deleting a closed panel can be taken back for 10 seconds (0.8.3, panels-groups-083.md 2, slice X1).

Every delete goes through PanelManager.deletePanel: the opener's trash button on a closed panel, a second press on one that is in use, and
Clear closed panels (one notice and one Undo for the whole clear). The notice has an Undo that registers the panels again under their own
ids and titles, so what names them finds them: an open plot filtered by a deleted table is filtered again, with no reload. When the
notice has gone the panel stays gone, and what is saved afterwards does not hold it.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_clear_closed_in_use import (  # noqa: E402,F401
    CLOSED, NONE, _clear, _open, page, server)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_restore_closed_panels import B, _panels  # noqa: E402
from annzarro.tests.ui_helpers import wait_until_settled  # noqa: E402

NOTICE = ".notification"
UNDO = ".notification .notification-action"


def _delete_button(id_):
    return f".tile-selector .delete-panel-btn[data-id='{id_}']"


def _restored(page):
    """The Restored notice (it comes once the Undo has finished) and its text."""
    until(page, "() => [...document.querySelectorAll('.notification .notification-message')].some((e) => e.textContent.startsWith('Restored'))")
    return _notice_text(page)


def _notice_text(page):
    return page.evaluate("() => [...document.querySelectorAll('.notification .notification-message')].map((e) => e.textContent)")


def test_a_closed_panel_deleted_in_the_opener_comes_back_with_undo_under_its_own_id_and_title(page, server):  # noqa: F811
    _open(page, server, NONE)
    title = _panels(page)["gene-plot-D"]["title"]
    page.click(_delete_button("gene-plot-D"))
    until(page, "() => !window.PanelManager.getPanel('gene-plot-D')")
    page.wait_for_selector(UNDO)
    assert _notice_text(page) == [f"'{title}' was deleted."]
    page.wait_for_selector(_delete_button("gene-plot-D"), state="detached")
    page.click(UNDO)
    until(page, "() => !!window.PanelManager.getPanel('gene-plot-D')")
    back = _panels(page)["gene-plot-D"]
    assert back["open"] is False and back["title"] == title
    page.wait_for_selector(_delete_button("gene-plot-D"))
    assert _restored(page) == [f"Restored '{title}'."], "the notice that offered Undo has gone, and Undo said what it did"


@pytest.mark.parametrize("way", ["the notice", "the bar"])
def test_three_deleted_one_after_the_other_in_the_same_words(page, server, way):  # noqa: F811
    """Three panels of one title: one notice stands, its Undo is for the one deleted last; Undo in the bar brings one after the other, the last one first."""
    twins = ("gene-plot-D", "gene-plot-F", "gene-plot-G")
    _open(page, server, {one: {**CLOSED["gene-plot-D"], "id": one, "title": "Twin"} for one in twins})
    there = "(id) => !!window.PanelManager.getPanel(id)"
    for step, one in enumerate(twins, 1):
        page.click(_delete_button(one))
        page.wait_for_function(f"(id) => !({there})(id)", arg=one, timeout=30000)
        page.wait_for_selector(UNDO)
        page.wait_for_function("(n) => (history.state || {}).azIdx === n", arg=step, timeout=30000)      # each deletion is a step of its own once it is written
    assert _notice_text(page) == ["'Twin' was deleted."], "the case: all in the same words"
    if way == "the notice":
        page.click(UNDO)
        assert _restored(page) == ["Restored 'Twin'."]
        assert [page.evaluate(there, one) for one in twins] == [False, False, True], "AT THE QUESTION: Undo brought back another than the one deleted last"
    else:
        for one in reversed(twins):
            page.click("#view-undo")
            page.wait_for_function(there, arg=one, timeout=30000)


FILTER = "() => { const s = document.querySelector('%s select.table-filter-select'); return [s ? s.value : null, window.PanelManager.getPanel('cell-plot-B').getConfig().tableFilter]; }" % B


def _delete_table_in_use(page):
    button = _delete_button("cell-table-A")
    page.click(button)
    until(page, "(b) => !!document.querySelector(b + '[data-armed=\"1\"]')", button)
    assert page.evaluate("() => !!window.PanelManager.getPanel('cell-table-A')"), "the first press only asks"
    page.click(button)
    until(page, "() => !window.PanelManager.getPanel('cell-table-A')")
    page.wait_for_selector(UNDO)
    until(page, "(f) => window.eval('(' + f + ')')()[1] === 'none'", FILTER)


def test_a_plot_filtered_by_a_table_is_filtered_again_after_undo_with_no_reload(page, server):  # noqa: F811
    _open(page, server, {"cell-table-A": CLOSED["cell-table-A"], "gene-signature-S": CLOSED["gene-signature-S"]})
    assert page.evaluate(FILTER) == ["cell-table-A", "cell-table-A"]
    page.evaluate("() => { window.__noReload = 1; }")
    _delete_table_in_use(page)
    assert page.evaluate(FILTER) == ["none", "none"], "the delete reset the plot's filter"
    page.click(UNDO)
    until(page, "() => !!window.PanelManager.getPanel('cell-table-A')")
    until(page, "(f) => window.eval('(' + f + ')')().join() === 'cell-table-A,cell-table-A'", FILTER)
    back = _panels(page)["cell-table-A"]
    assert back["open"] is False and back["config"]["searchText"] == "cell_01" and back["config"]["columns"] == CLOSED["cell-table-A"]["columns"]
    assert page.evaluate("() => window.__noReload") == 1, "no reload"
    page.wait_for_selector(f'{B} .filter-notice[data-state="unresolved"]', timeout=20000)
    text = _restored(page)[0]
    assert text.startswith("Restored 'Table 1'.") and text.endswith("uses it again."), text


def test_a_plot_changed_since_the_delete_keeps_its_settings_and_the_notice_says_so(page, server):  # noqa: F811
    _open(page, server, {"cell-table-A": CLOSED["cell-table-A"], "cell-table-E": CLOSED["cell-table-E"], "gene-signature-S": CLOSED["gene-signature-S"]})
    _delete_table_in_use(page)
    page.evaluate("() => window.PanelManager.getPanel('cell-plot-B').setConfig({ tableFilter: 'cell-table-E' })")
    page.click(UNDO)
    until(page, "() => !!window.PanelManager.getPanel('cell-table-A')")
    text = _restored(page)[0]
    assert page.evaluate("() => window.PanelManager.getPanel('cell-plot-B').getConfig().tableFilter") == "cell-table-E"
    assert text.startswith("Restored 'Table 1'.") and "was changed since and keeps its settings." in text, text


def test_clear_closed_panels_is_one_notice_and_one_undo_for_the_whole_clear(page, server):  # noqa: F811
    _open(page, server, CLOSED)
    before = set(_panels(page))
    _clear(page)
    until(page, "() => !window.PanelManager.getPanel('gene-plot-D')")
    page.wait_for_selector(UNDO)
    assert page.locator(NOTICE).count() == 1
    assert _notice_text(page)[0].startswith("3 closed panels were deleted.")
    assert set(_panels(page)) == {"cell-plot-B", "cell-table-A", "gene-signature-S"}
    page.click(UNDO)
    until(page, "() => !!window.PanelManager.getPanel('gene-plot-D')")
    assert set(_panels(page)) == before
    assert _restored(page) == ["Restored 3 panels."]


@pytest.mark.parametrize("first", ["the plot", "its table"])
def test_undo_of_clear_closed_panels_brings_every_closed_panel_back_with_its_settings(page, server, first):  # noqa: F811
    """A closed plot filtered by a closed table too, whichever of the two is deleted, and comes back, first."""
    plot = {"cell-plot-C": {**CLOSED["cell-plot-C"], "x": CLOSED["cell-plot-C"]["y"], "y": CLOSED["cell-plot-C"]["x"]}}
    table = {"cell-table-E": {**CLOSED["cell-table-E"], "searchText": "cell_02"}}
    closed = {**plot, **table} if first == "the plot" else {**table, **plot}
    _open(page, server, {**closed, "gene-plot-D": CLOSED["gene-plot-D"]})
    stored = "() => window.sessionManager.captureView().layout.panelConfigs"
    before, saved = _panels(page), page.evaluate(stored)
    assert before["cell-plot-C"]["config"]["tableFilter"] == "cell-table-E" and before["cell-table-E"]["config"]["searchText"] == "cell_02"
    _clear(page)
    page.wait_for_selector(UNDO)
    assert set(_panels(page)) == {"cell-plot-B"}
    page.click(UNDO)
    assert _restored(page) == ["Restored 3 panels."]
    assert _panels(page) == before, "every panel, closed or open, as it was"
    assert page.evaluate(stored) == saved, "and so in what is saved"


def test_when_the_notice_has_gone_the_panel_stays_gone_and_what_is_saved_does_not_hold_it(page, server):  # noqa: F811
    _open(page, server, NONE)
    page.click(_delete_button("gene-plot-D"))
    page.wait_for_selector(UNDO)
    page.wait_for_selector(NOTICE, state="detached", timeout=20000)
    assert "gene-plot-D" not in _panels(page)
    saved = page.evaluate("() => Object.keys(window.sessionManager.captureView().layout.panelConfigs || {})")
    assert "gene-plot-D" not in saved


def test_a_slow_page_still_restores_the_filter_because_nothing_waits_for_a_time(page, server):  # noqa: F811
    """The plots reset their filter in work that finishes later on a slow page; Undo waits for that work, not for a clock."""
    _open(page, server, {"cell-table-A": CLOSED["cell-table-A"], "gene-signature-S": CLOSED["gene-signature-S"]})
    client = page.context.new_cdp_session(page)
    client.send("Emulation.setCPUThrottlingRate", {"rate": 8})
    try:
        _delete_table_in_use(page)
        page.click(UNDO)
        until(page, "(f) => window.eval('(' + f + ')')().join() === 'cell-table-A,cell-table-A'", FILTER, timeout=60)
        assert "uses it again." in _restored(page)[0]
    finally:
        client.send("Emulation.setCPUThrottlingRate", {"rate": 1})


def test_undo_at_once_after_the_delete_leaves_the_filter_as_it_was(page, server):  # noqa: F811
    """No settling time is needed: Undo in the same task as the delete leaves the plot filtered (the table is back before the plots look)."""
    _open(page, server, {"cell-table-A": CLOSED["cell-table-A"], "gene-signature-S": CLOSED["gene-signature-S"]})
    done = page.evaluate("""async () => {
        const snap = window.PanelManager.deletePanel('cell-table-A');
        const result = await window.PanelManager.restorePanel(snap);
        const s = document.querySelector('.tile[data-tile-id="cell-plot-B"] select.table-filter-select');
        return [result.refs, s ? s.value : null, window.PanelManager.getPanel('cell-plot-B').getConfig().tableFilter];
    }""")
    # the table was back before the plots read the panels again, so nothing was reset and nothing needed putting back
    assert done[1:] == ["cell-table-A", "cell-table-A"], done

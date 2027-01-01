"""A setting changed while a link or a panel set of another dataset is on its way, which then cannot be opened: the address holds the change, and it is a step.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.subset_menu_helpers import PLOT
from annzarro.tests.browser.test_other_cells_while_a_view_opens import AT, IN_ADDRESS, SIZE, _open, page, server  # noqa: F401
from annzarro.tests.browser.waits import _wait
from annzarro.tests.ui_helpers import wait_until_settled

#: what the page asks of b.zarr once the new view has its entry waits, and is then refused
GATE = """(first) => { const real = window.fetch; let go; const gate = new Promise((open) => { go = open; }); window.askedB = 0; window.refuseB = () => go();
    window.fetch = async (...how) => { const url = decodeURIComponent(String(how[0] && how[0].url || how[0]));
        if (!url.includes('b.zarr') || ((history.state || {}).azIdx || 0) <= first) return real(...how);
        window.askedB += 1; await gate; return new Response('{"error": "the disk"}', { status: 500, headers: { 'Content-Type': 'application/json' } }); }; }"""
CHANGE = "([id, value]) => { document.dispatchEvent(new Event('change', { bubbles: true })); window.PanelManager.getPanel(id).updateConfig({ pointSize: value, autoPointSize: false }); }"      # as a control does it: its event first


def _rest(page):  # noqa: F811
    wait_until_settled(page)
    page.evaluate("() => new Promise((r) => setTimeout(r, 4000))")      # what the page writes by itself comes within 3 s
    held = page.evaluate(IN_ADDRESS, PLOT) or {}
    return {"at": page.evaluate(AT), "screen": page.evaluate(SIZE, PLOT), "address": held.get("size"), "dataset": "b" if "b.zarr" in page.url else "a"}


@pytest.mark.parametrize("changed", [True, False], ids=["changed", "nothing changed"])
@pytest.mark.parametrize("how", ["link", "panel set"])
def test_a_change_made_while_a_view_that_fails_is_on_its_way_is_kept(page, server, how, changed):  # noqa: F811
    """The user opens a link (or a panel set), changes a point size while it loads, and it cannot be opened. With nothing changed no step is left."""
    before = _rest(page)
    first = before["at"]
    page.evaluate(GATE, first)
    _open(page, server, how, store=server[2])
    _wait(page, lambda: page.evaluate(AT) == first + 1 and page.evaluate("() => window.askedB") > 0, "the case: the view has its entry and is asked for")
    assert page.evaluate(SIZE, PLOT) == before["screen"], "the case: the view of before is still on screen"
    if changed:
        page.evaluate(CHANGE, [PLOT, 6])
        _wait(page, lambda: page.evaluate(SIZE, PLOT) == 6, "the case: the change is on screen")
    page.evaluate("() => window.refuseB()")
    page.wait_for_selector(".notification", timeout=60000)
    after = _rest(page)
    if not changed:
        assert after == before, f"nothing was changed, and nothing is: {before} {after}"
        return
    assert after == {"at": first + 1, "screen": 6, "address": 6, "dataset": "a"}, f"the address holds the change that is on screen, as a step: {after}"
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(SIZE, PLOT) == before["screen"], "Undo takes the change back")
    page.click("#view-redo")
    _wait(page, lambda: page.evaluate(SIZE, PLOT) == 6, "Redo has it again")

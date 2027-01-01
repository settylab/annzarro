"""Every plot closed, then a reload, or the address in another tab: the closed plots are still offered, each with its settings.

The user opens the page by a link and closes the plots by their own button.
"""
import pytest

from annzarro.tests.browser.test_plot_options import A, B, DRAWN, _cfgs, _link, page, server  # noqa: F401  (fixtures)
from annzarro.tests.browser.waits import _wait
from annzarro.tests.ui_helpers import wait_until_settled

CLOSED = "() => Object.fromEntries([...window.PanelManager.panelStates()].filter(([, state]) => !state.open).map(([id]) => [id, window.PanelManager.getPanel(id)?.getConfig().fontSize]))"
REOPEN = "button:has-text('Reopen')"


@pytest.mark.parametrize("then", ["a reload", "another tab"])
def test_closed_plots_are_offered_after(page, server, then):  # noqa: F811
    page.goto(_link(server, _cfgs({"fontSize": 13}, {"fontSize": 17})))
    for pid in (A, B):
        page.wait_for_function(DRAWN, arg=pid, timeout=60000)
    wait_until_settled(page)
    for pid in (A, B):
        page.click(f".tile[data-tile-id='{pid}'] .tile-close")
        _wait(page, lambda pid=pid: page.locator(f".tile[data-tile-id='{pid}']").count() == 0, f"{pid} is closed")
    _wait(page, lambda: page.evaluate("() => (history.state || {}).azIdx") == 2, "both have their entry")
    assert page.locator(REOPEN).count() >= 1, "the case: the page offers them"
    if then == "another tab":
        address, page = page.url, page.context.browser.new_page()
        page.goto(address)
    else:
        page.reload()
    page.locator(REOPEN).first.wait_for(state="attached", timeout=30000)
    _wait(page, lambda: page.evaluate(CLOSED) == {A: 13, B: 17}, "both are closed, each with its settings")
    assert page.locator(".tile[data-tile-id] .js-plotly-plot").count() == 0, "and none opens by itself"

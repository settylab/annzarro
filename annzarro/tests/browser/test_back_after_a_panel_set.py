"""Back after a panel set that opened a panel the user had closed: the panel is closed again, with the user's settings and not the set's.

Chromium and WebKit. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_back_ends_the_load import page  # noqa: F401  (a fixture)
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.test_restore_closed_panels import CLOSED, _link, _panels, _plot_cfg, _url, _view, _wait_plot, server  # noqa: F401  (server: a fixture)

C = "cell-plot-C"
SIZE = f"() => window.PanelManager.getPanel('{C}').getConfig().pointSize"
SETTLED = "() => { const m = window.sessionManager.restoreMarker(); return !(m && m.hold > 0); }"


@pytest.mark.parametrize("way", ["Back", "Undo"])
def test_a_closed_panel_keeps_the_users_settings_after_a_set_that_opened_it(page, server, way):  # noqa: F811
    plot = _plot_cfg(tableFilter="none", removeNonTableEntries=False)
    mine = {**CLOSED[C], "pointSize": 3, "autoPointSize": False}
    page.goto(_url(server, _view(["cell-plot-B", C], {"cell-plot-B": plot, C: {**mine, "pointSize": 9}})))
    page.wait_for_selector(f".tile[data-tile-id='{C}'] .js-plotly-plot", timeout=30000)
    until(page, SETTLED)
    name = f"opens-the-closed-{page.context.browser.browser_type.name}-{way}"      # one of its own: a stored set is not replaced unasked
    saved = page.evaluate("(n) => window.sessionManager.saveSession(n)", name)
    assert saved["status"] == "success", saved

    page.goto("about:blank")      # the two views differ in the address's hash alone: without this the page would not load anew
    page.goto(_link(server, closed={C: mine}, plot=plot))
    _wait_plot(page, notice=False)
    page.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30000)
    assert page.evaluate(SIZE) == 3 and _panels(page)[C]["open"] is False
    loaded = page.evaluate("(n) => window.sessionManager.loadSession(n)", name)
    assert loaded["status"] == "success", loaded
    page.wait_for_selector(f".tile[data-tile-id='{C}'] .js-plotly-plot", timeout=30000)
    until(page, SETTLED)
    assert page.evaluate(SIZE) == 9, "the case: the set opens the panel with its own settings"

    page.evaluate("() => history.back()") if way == "Back" else page.click("#view-undo")
    until(page, f"() => !document.querySelector(\".tile[data-tile-id='{C}']\")")
    until(page, SETTLED)
    assert _panels(page)[C]["open"] is False
    assert page.evaluate(SIZE) == 3

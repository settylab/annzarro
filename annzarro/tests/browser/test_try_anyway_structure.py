"""Where "Try anyway" lives: a refused plot with nothing drawn yet says so in a panel INSIDE the tile (the coverage placeholder), with a real
button (data-ps-action="try-anyway", accessible name "Try anyway") that draws the plot. It is not an alertdialog, not a dialog, not a popover
and not a notification question. One test per refusal path that puts the button in the placeholder:

  1. a 3D plot above the 3D ceiling (plot-make.js refuseAboveThreeD),
  2. a Cell Plot the memory estimate rules out (memory-guard-ui.js refusalPanel),
  3. a tab that ended on a try (plot-make.js, crashed and tried),
  4. the probe's own refusal (large-plot.js showProbeFailure).

(The same refusals on a plot already drawn are a strip tag with a pop-over by design: test_try_anyway_draw.py.)

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import time

from annzarro.tests.browser.test_large_3d import CELL_TYPE, DRAWN, GD, PID, TILE, link, page  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_try_anyway_draw import server, store, tight_server  # noqa: E402,F401

BOX = f"{TILE} .coverage-placeholder"
BUTTON = f"{BOX} button[data-ps-action='try-anyway']"


def _pinned_in_the_tile(page):
    """The refusal is a panel in the tile with one Try anyway button, and nothing that is a dialog or a pop-over is on the page."""
    page.wait_for_selector(BUTTON, timeout=60000)
    facts = page.evaluate("""([box, tile]) => {
        const b = document.querySelector(box);
        const t = document.querySelector(tile);
        const visible = e => !!(e.offsetParent || e.getClientRects().length);
        return { inTile: !!b && !!t && t.contains(b), role: b.getAttribute('role'),
                 buttons: [...b.querySelectorAll('[data-ps-action="try-anyway"]')].map(e => e.tagName),
                 dialogs: [...document.querySelectorAll('[role=alertdialog], [role=dialog], dialog, .modal.show, .notification-ask, .ps-pop')].filter(visible).length };
    }""", [BOX, TILE])
    assert facts["inTile"] and facts["role"] == "status", facts
    assert facts["buttons"] == ["BUTTON"], facts
    assert facts["dialogs"] == 0, facts
    assert page.locator(f"{TILE} [role=alertdialog]").count() == 0
    named = page.locator(BOX).get_by_role("button", name="Try anyway")
    assert named.count() == 1, "the button has the accessible name Try anyway"


def _click_draws(page):
    page.click(BUTTON)
    until(page, DRAWN, GD, timeout=60)
    assert page.locator(BOX).count() == 0
    assert page.locator(".notification-ask").count() == 0


def test_above_the_3d_ceiling_the_refusal_is_a_panel_in_the_tile_and_its_try_draws(page, server):
    page.goto(link(server, CELL_TYPE))
    _pinned_in_the_tile(page)
    assert "3D plots above 150 cells" in page.inner_text(BOX)
    _click_draws(page)


def test_a_plot_the_memory_estimate_rules_out_is_a_panel_in_the_tile_and_its_try_draws(page, tight_server):
    page.goto(link(tight_server, CELL_TYPE, z=None))
    _pinned_in_the_tile(page)
    _click_draws(page)


def test_a_tab_that_ended_on_a_try_is_a_panel_in_the_tile_and_its_try_draws(page, server):
    store(page, "annzarro_memory_pending", {"panel": PID, "n": 200, "action": "draw", "tried": True, "threeD": False,
                                            "at": int(time.time() * 1000), "page": "an-earlier-page"})
    page.goto(link(server, CELL_TYPE, z=None))
    _pinned_in_the_tile(page)
    assert "Not drawn: the tab ended last time" in page.inner_text(BOX)
    _click_draws(page)


def test_a_refused_probe_is_a_panel_in_the_tile_and_its_try_draws(page, tight_server):
    """The probe's own refusal (plot-make.js catches the AllocationProbeError, large-plot.js showProbeFailure) is reached only by a step of
    256 MB or more, which no fixture holds; so the panel that is refused on the tight page is handed the probe's error, as the draw would."""
    page.goto(link(tight_server, CELL_TYPE, z=None))
    page.wait_for_selector(BUTTON, timeout=60000)
    page.evaluate("""async (box) => {
        const { showProbeFailure } = await import('/static/js/panels/plot-utilities/large-plot.js');
        const host = document.querySelector(box).parentElement;
        showProbeFailure(host, { name: 'AllocationProbeError', message: 'This browser cannot hold 200 points.', n: 200 });
    }""", BOX)
    _pinned_in_the_tile(page)
    assert "This browser cannot hold 200 points." in page.inner_text(BOX)
    _click_draws(page)

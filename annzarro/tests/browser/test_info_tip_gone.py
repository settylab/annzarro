"""The color map list in the Cell-Gene Plot's Values pop-over, with a real mouse (static/js/ui/strip-picker.js, info-tip.js).

The list stands in a `<label>`, and its flyout belongs to an element that the pop-over can take away under a resting
pointer. Pinned here: a click on a map chooses it and the list stays closed; a flyout goes with its row when the
pop-over closes, although the pointer never leaves it.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401
    GENES, P, S1, TP, _drawn, _open, _plot, _sig, page, served,
)

POP = "[data-popover='color']"
MAP = POP + ' .az-map-picker button[aria-haspopup="listbox"]'
LIST = POP + " [role=listbox]"


def _press(page, selector):
    """Move the pointer to the element and press there, as a hand does (no scripted click on the element)."""
    box = page.locator(selector).first.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=5)
    page.mouse.down()
    page.mouse.up()


def _open_list(page, served):
    configs = {P: _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}], mode="heatmap"),
               S1: _sig(S1, "Markers", GENES[0:4])}
    _open(page, served, configs, open_ids=(P, S1))
    _drawn(page)
    _press(page, f"{TP} .cgene-color-btn")
    page.wait_for_selector(MAP)
    _press(page, MAP)
    page.wait_for_selector(LIST)


def test_a_map_chosen_with_the_mouse_leaves_the_list_closed(page, served):
    _open_list(page, served)
    chosen = page.evaluate("() => document.activeElement.dataset.value")      # the list starts on the current map, in view
    other = page.evaluate("""(list) => { const l = document.querySelector(list).getBoundingClientRect();
        const rows = [...document.querySelectorAll(list + ' [role=option]')];
        return rows.find((o) => { const r = o.getBoundingClientRect(); return r.top >= l.top && r.bottom <= l.bottom
            && o.getAttribute('aria-selected') !== 'true'; }).dataset.value; }""", LIST)
    _press(page, f'{LIST} [role=option][data-value="{other}"]')
    page.wait_for_function("([pop, v]) => document.querySelector(pop + ' select.az-map-picker__value').value === v", arg=[POP, other])
    assert other != chosen
    assert page.locator(LIST).count() == 0, "the list opened again after the choice"


def test_the_flyout_goes_with_its_row_when_the_pop_over_closes(page, served):
    _open_list(page, served)
    _press(page, POP + " .az-popover-title")          # focus out of the list, so Escape closes the pop-over at once
    box = page.locator(LIST).bounding_box()
    page.mouse.move(box["x"] + 40, box["y"] + 75, steps=8)
    page.wait_for_selector(".az-info-tip")
    page.keyboard.press("Escape")
    page.wait_for_selector(POP, state="detached")
    page.wait_for_selector(".az-info-tip", state="detached", timeout=5000)

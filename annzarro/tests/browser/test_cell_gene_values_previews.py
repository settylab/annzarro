"""The Cell-Gene Plot's Values pop-over previews what the plot draws (A5 V1): the strip under Map is the gradient of the map the figure
resolved (`styleOf`: Reds, or RdBu for a signed color), in the direction it draws it, and Reverse says that direction.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_options import (  # noqa: E402,F401
    GENES, P, S1, TP, _drawn, _open, _plot, _sig, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

POP = "[data-popover='color']"
STRIP = f"{POP} .az-pop-strip"
SAME = """async ([strip, select, reverse]) => {
    const { scaleStops, scaleGradient } = await import('/static/js/utils/color-scales.js');
    const probe = document.createElement('div');
    probe.style.background = scaleGradient(scaleStops(document.querySelector(select).value), reverse);
    const el = document.querySelector(strip);
    return el.style.background !== '' && probe.style.background === el.style.background;
}"""


def _opened(page, served, **extra):
    _open(page, served, {P: _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}], **extra),
                         S1: _sig(S1, "Markers", GENES[:4])}, open_ids=(P, S1))
    _drawn(page)
    page.click(f"{TP} .cgene-color-btn")
    page.wait_for_selector(POP)


def _config(page):
    return page.evaluate(f"() => window.PanelManager.getPanel('{P}').getConfig()")


def test_the_strip_is_the_map_selected_in_both_directions_and_follows_every_map(page, served):
    _opened(page, served)
    select = f"{POP} [data-option='colorScale']"
    maps = page.evaluate("async () => (await import('/static/js/config.js')).Config.DEFAULTS.COLOR_SCALES")
    for name in maps:
        page.select_option(select, name)
        until(page, "([n]) => window.PanelManager.getPanel('%s').getConfig().colorScale === n || (n === 'Reds')" % P, [name])
        for reverse in (False, True):
            page.evaluate(f"() => window.PanelManager.getPanel('{P}').updateConfig({{ reverse: {str(reverse).lower()} }})")
            until(page, "([sel, r]) => document.querySelector(sel).checked === r", [f"{POP} [data-option='reverse']", reverse])
            assert page.evaluate(SAME, [STRIP, select, reverse]), (name, reverse)


def test_reverse_says_the_direction_and_the_strip_flips_with_it(page, served):
    _opened(page, served)
    label = f"{POP} label:has([data-option='reverse'])"
    assert page.evaluate("(s) => document.querySelector(s).value", f"{POP} [data-option='colorScale']") == "Reds"
    assert page.inner_text(label).strip() == "Reverse (now light → dark)"
    before = page.evaluate("(s) => document.querySelector(s).style.background", STRIP)
    page.check(f"{POP} [data-option='reverse']")
    until(page, "(s) => document.querySelector(s).textContent.includes('dark → light')", label)
    after = page.evaluate("(s) => document.querySelector(s).style.background", STRIP)
    assert before != after
    assert _config(page)["reverse"] is True
    assert page.evaluate(SAME, [STRIP, f"{POP} [data-option='colorScale']", True])
    # the strip is described by a sentence a screen reader reads, so direction is not carried by color alone
    said = page.evaluate("() => { const id = document.querySelector(\"[data-popover='color'] [data-option='colorScale']\").getAttribute('aria-describedby'); return document.getElementById(id).textContent; }")
    assert said == "Reds, reversed: low values left, high right."

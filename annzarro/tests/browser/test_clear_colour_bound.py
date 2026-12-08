"""Clearing a typed colour Min or Max puts the drawn limit back to the data's.

The box and the saved link went back to automatic when a typed bound was cleared, but the plot kept drawing the typed value
(plot-update.js ignored a colour range alone). One session per case opens the 200-cell fixture coloured by ``total_counts``
(103 .. 9950), types a bound, checks it is drawn, clears the box and checks the drawn limit is the data's again: regular and
large-plot mode, linear and Log (the boxes then take data values, the plot holds log10).
"""
import math

import pytest
from annzarro.tests.browser.test_colour_controls import (  # noqa: F401  (the fixtures too)
    HI, LINEAR, LO, LOG, PID, _link, _open, large_server, playwright, server)
from annzarro.tests.browser.test_memory_guard import until

# `([pid, which, want]) => {v}|null`: the drawn limit once it is `want` (null while there is no figure or it is another number)
DRAWN_IS = """([pid, which, want]) => {
    const gd = document.querySelector('.tile[data-tile-id="' + pid + '"] .js-plotly-plot');
    const t = gd && gd.data && gd.data.find(t => t.marker && t.marker.colorbar && Array.isArray(t.marker.color));
    if (!t) return null;
    const v = t.marker['c' + which];
    return typeof v === 'number' && Math.abs(v - want) <= 1e-6 * Math.max(1, Math.abs(want)) ? { v } : null;
}"""


def _change(page, box, text):
    page.fill(box, text)
    page.locator(box).dispatch_event("change")


@pytest.mark.parametrize("log", [False, True], ids=["linear", "log"])
@pytest.mark.parametrize("which,typed", [("max", 5000), ("min", 300)])
@pytest.mark.parametrize("mode", ["regular", "large"])
def test_clearing_a_typed_bound_redraws_the_data_limit(request, mode, which, typed, log):
    root = request.getfixturevalue("server" if mode == "regular" else "large_server")
    units = math.log10 if log else (lambda v: v)
    data_end = units(HI if which == "max" else LO)
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(root, color=LOG if log else LINEAR))
            box = f"#color-{which}-{PID}"
            until(page, DRAWN_IS, [PID, which, data_end], timeout=15)
            _change(page, box, str(typed))
            until(page, DRAWN_IS, [PID, which, units(typed)], timeout=15)
            _change(page, box, "")
            until(page, DRAWN_IS, [PID, which, data_end], timeout=15)
            assert page.input_value(box) == ("9950" if which == "max" else "103"), page.input_value(box)       # the box says automatic too
            assert not errors, errors
            page.close()
        finally:
            browser.close()

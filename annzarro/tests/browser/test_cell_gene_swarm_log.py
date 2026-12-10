"""The log scale of Values ▾ in a Swarm (0.9.1 bug: the checkbox did nothing in Swarm because only Box was handed the scale): the value axis
is logarithmic, the points are laid out in log space (not only relabelled), a link that carries it restores, a Swarm of single cells
says why it cannot be log while a value is 0 and keeps the choice for when the data allows.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_box_options import (  # noqa: E402,F401
    LOG, LOG_WHY, POSITIVE, _open_values, _redrawn,
)
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401
    GENES, P, S1, TP, _config, _drawn, _open, _plot, _sig, page, served,
)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402


def _open_swarm(page, served, genes=POSITIVE, **extra):
    configs = {P: _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}], **{"mode": "swarm", **extra}),
               S1: _sig(S1, "Markers", GENES[0:genes])}
    _open(page, served, configs, open_ids=(P, S1))
    _drawn(page)
    until(page, "(s) => { const p = document.querySelector(s + ' .cgene-plot'); return !!p && !!p.data && p.data.some((t) => t.name === 'swarm points'); }", TP)


def _points(page):
    return page.evaluate("(s) => { const t = document.querySelector(s + ' .cgene-plot').data.find((d) => d.name === 'swarm points'); return { x: [...t.x], y: [...t.y] }; }", TP)


def test_the_log_scale_checkbox_draws_a_swarm_on_a_log_axis_and_a_link_restores_it(page, served):
    _open_swarm(page, served)
    _open_values(page)
    assert not page.is_disabled(LOG), page.inner_text(LOG_WHY)
    linear = _points(page)
    page.check(LOG)
    _redrawn(page, "(p) => p.layout.yaxis.type === 'log'")
    assert _config(page)["valueScale"] == "log"
    log = _points(page)
    assert log["y"] == linear["y"], "the points keep their values: the axis is the log, not the data"
    page.uncheck(LOG)
    _redrawn(page, "(p) => p.layout.yaxis.type !== 'log'")
    assert _config(page).get("valueScale") is None
    _open_swarm(page, served, valueScale="log")
    _redrawn(page, "(p) => p.layout.yaxis.type === 'log'")
    _open_values(page)
    assert page.is_checked(LOG)


def test_a_swarm_on_a_log_axis_is_laid_out_in_log_space_and_Swap_turns_it(page, served):
    _open_swarm(page, served, valueScale="log", box={"swarm": "jitter"})
    _redrawn(page, "(p) => p.layout.yaxis.type === 'log'")
    first = _points(page)
    _open_swarm(page, served, valueScale="log", box={"swarm": "jitter"}, swap=True)
    _redrawn(page, "(p) => p.layout.xaxis.type === 'log'")
    swapped = _points(page)
    assert swapped["x"] == first["y"] and swapped["y"] == first["x"]


def test_a_swarm_of_single_cells_says_why_it_is_not_log_while_a_value_is_zero(page, served):
    for boxes in ("gene_cells", "group_cells"):
        _open_swarm(page, served, genes=4, boxes=boxes, **({"cells": "groups"} if boxes == "gene_cells" else {}), valueScale="log")
        _redrawn(page, "(p) => p.layout.yaxis.type !== 'log'")
        _open_values(page)
        assert page.is_disabled(LOG)
        assert "Log scale needs values above 0" in page.inner_text(LOG_WHY)
        assert _config(page)["valueScale"] == "log", "kept, for when the data allows"

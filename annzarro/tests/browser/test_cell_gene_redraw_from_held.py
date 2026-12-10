"""A change of a section's form that needs nothing fetched still redraws from what is held. (Until 0.9.1 this file held the cases
of ⋯ Duplicate, which was dropped for Split; the one case that never used it stays.)

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    served, page, _open, _plot, _sig, _drawn, _config, _state, P, TP, S1, GENES)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

# the drawn figure: the gene axis's positions that carry a value, and the section brackets' titles
FIGURE = """(s) => { const p = document.querySelector(s + ' .cgene-plot');
  const main = (p.data || []).filter(t => !t.name && ['scatter', 'scattergl', 'heatmap'].includes(t.type));
  const columns = new Set(main.flatMap(t => t.type !== 'heatmap' ? Array.from(t.x || [])
    : Array.from(t.x || []).filter((_, j) => (t.z || []).some(row => Number.isFinite(row[j])))));
  const titles = (p.layout.annotations || []).map(a => a.text || '').filter(Boolean);
  return { state: document.querySelector(s + ' .cgene-panel').dataset.state, columns: columns.size, titles }; }"""


def _figure(page):
    return page.evaluate(FIGURE, TP)


def test_a_change_that_needs_nothing_fetched_still_redraws(page, served):
    """Under Size cell count a one-row section asks for the statistics [mean]; the same genes as rows ask for [mean, count].
    Switching the copy to genes changes the request's key but every feature is held: the plot must redraw from what is held,
    not stay as it was (a request key that changes with nothing to fetch used to leave the old drawing)."""
    _open(page, served, {P: _plot(cellAxis={"type": "obs", "key": "cell_type"}, size={"stat": "count"},
                                   sections=[{"source": S1, "rows": "set"}, {"source": S1, "rows": "set"}]),
                         S1: _sig(S1, "Pathway", GENES[:4])}, open_ids=(P, S1))
    _drawn(page)
    assert _figure(page)["columns"] == 2
    n = len(page.calls)
    page.locator(f"{TP} .cgene-section").nth(1).locator(".cgene-section__rows [data-rows='genes']").click()
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections[1].rows === 'genes'", P)
    until(page, f"(s) => {{ const f = ({FIGURE})(s); return f.state === 'ready' && f.columns === 5; }}", TP, timeout=30)
    assert len(page.calls) == n, "nothing was fetched: every feature was held"

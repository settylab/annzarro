"""A signature shown as One row has no bracket repeating its name (operator, 2026-12-09): the row label already names it. A section shown as
its genes keeps its bracket, the Genes half of a Split included.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_single_gene import go  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    served, page, P, TP, S1, S2, GENES)

TITLES = """(s) => { const p = document.querySelector(s + ' .cgene-plot');
  return (p.layout.annotations || []).filter(a => a.name === 'section title').map(a => a.text); }"""


def _go(page, served, entries, **fields):
    from annzarro.tests.browser.test_cell_gene_panel import _open, _plot, _sig, _drawn
    _open(page, served, {P: _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=entries, **fields),
                         S1: _sig(S1, "Pathway", GENES[:3]), S2: _sig(S2, "Markers", GENES[3:6])}, open_ids=(P, S1, S2))
    return _drawn(page)


@pytest.mark.parametrize("mode", ["dots", "heatmap"])
def test_a_one_row_signature_has_no_bracket_and_a_genes_section_keeps_its_own(page, served, mode):
    _go(page, served, [{"source": S1, "rows": "set"}, {"source": S2, "rows": "genes"}], mode=mode)
    assert page.evaluate(TITLES, TP) == ["Markers"]


def test_the_genes_half_of_a_split_keeps_its_bracket_and_the_row_half_has_none(page, served):
    _go(page, served, [{"source": S1, "rows": "both"}])
    assert page.evaluate(TITLES, TP) == ["Pathway"]


def test_a_box_of_a_one_row_signature_has_no_title_above_it(page, served):
    _go(page, served, [{"source": S1, "rows": "set"}, {"source": S2, "rows": "genes"}], mode="box")
    assert [t.replace("<b>", "").replace("</b>", "") for t in page.evaluate(TITLES, TP)] == ["Markers"]

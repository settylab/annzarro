"""Choose levels on the Cell-Gene Plot's Groups row (design-091-cgene-levels): the groups a plot leaves out, `cellAxis.unticked`.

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

# the groups the main trace draws: the distinct values of its other axis
GROUPS = """(s) => { const p = document.querySelector(s + ' .cgene-plot');
  const main = (p.data || []).filter((t) => !t.name && ['scatter', 'scattergl'].includes(t.type));
  return new Set(main.flatMap((t) => Array.from(t.y || []))).size; }"""


def _open_with(page, served, axis, **fields):
    _open(page, served, {P: _plot(cellAxis=axis, sections=[{"source": S1, "rows": "genes"}], **fields), S1: _sig(S1, "Markers", GENES[:3])}, open_ids=(P, S1))
    return _drawn(page)


def test_a_link_with_unticked_groups_draws_the_rest_and_a_group_not_in_the_list_is_drawn(page, served):
    _open_with(page, served, {"type": "obs", "key": "cell_type"})
    all_groups = page.evaluate(GROUPS, TP)
    assert all_groups >= 3
    _open_with(page, served, {"type": "obs", "key": "cell_type", "unticked": ["c:Monocyte"]})
    assert page.evaluate(GROUPS, TP) == all_groups - 1
    # an id that no group has unticks nothing
    _open_with(page, served, {"type": "obs", "key": "cell_type", "unticked": ["c:nobody"]})
    assert page.evaluate(GROUPS, TP) == all_groups
    assert _config(page)["cellAxis"]["unticked"] == ["c:nobody"], "a stored id the data lacks is kept, for when it returns"


def test_a_stored_levels_of_the_count_plot_is_not_read(page, served):
    _open_with(page, served, {"type": "obs", "key": "cell_type", "levels": ["c:Monocyte"]})
    assert page.evaluate(GROUPS, TP) >= 3

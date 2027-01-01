"""What a plot says of itself on the page stands in its image too: which cells a Gene Plot's statistic is of, and the sections of a Cell-Gene Plot that
are too large to be clustered.

The user opens a view on a part of the cells, or one with a long section, and saves the plot by the button of Plot options.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json

import pytest

from annzarro.tests.browser.test_a_cell_gene_image_says_what_it_leaves_out import _text
from annzarro.tests.browser.test_image_and_its_recipe import _open, _quiet, page, server  # noqa: F401  (fixtures: Chromium and WebKit)
from annzarro.tests.browser.test_status_strip import SUBSET
from annzarro.tests.integration.test_export_headless import split_recipe

G, A, P, S = "gene-plot-G", "cell-grouping-A", "cell-gene-A", "gene-signature-S"
GROUPS = {"type": "obs", "key": "cell_type"}
OF_THE_CELLS = "Statistics over cells use only cells that are shown (50 of 200 cells are shown)"      # not the number of cells of the statistic, which is a group's
NOT_CLUSTERED = "Not clustered: Section 1 has 3 rows; clustering stops at 2."
#: the lines the plot keeps for its image
KEPT = """() => (document.querySelector('.tile .js-plotly-plot').layout.annotations || []).filter((one) => one.name === 'coverage-notice').map((one) => one.text).join('<br>')"""


def _stat(stat):
    return {"type": "group-stat", "key": A, "column": json.dumps(["c:Kupffer"], separators=(",", ":")), "stat": stat, "layer": "X", "groupWas": ["Kupffer"]}


def _gene_plot(**channels):
    x, y = ({"type": "layer", "key": "X", "column": cell} for cell in ("cell_0000", "cell_0001"))
    return {"title": "Gene Plot 1", "x": x, "y": y, "z": None, "color": {"type": "none", "key": "", "column": ""}, **channels}


CHANNELS = {"both axes": {"x": _stat("mean"), "y": _stat("sd")}, "the color": {"color": _stat("mean")}}


@pytest.mark.parametrize("cells", ["a part of the cells", "every cell"])
@pytest.mark.parametrize("where", CHANNELS)
def test_a_gene_plot_says_which_cells_its_statistic_is_of(page, server, where, cells):  # noqa: F811
    part = cells != "every cell"
    _open(page, server, {G: _gene_plot(**CHANNELS[where]), A: {"title": "Grouping 1", "version": 1, "partitionings": [{"source": GROUPS}]}}, **({"subset": SUBSET} if part else {}))
    said, words = page.evaluate(KEPT), _text(split_recipe(_quiet(page, G, "svg"), "svg")[0])
    for what, text in (("the plot", _text(said)), ("its image", words)):
        assert text.count(_text(OF_THE_CELLS)) == part, f"{what}, once where a part is shown and else not: {said!r}"


@pytest.mark.parametrize("limit", [2, 3])
def test_a_section_too_large_to_cluster_is_named_in_the_image(page, server, limit):  # noqa: F811
    def answer(route):
        reply = route.fetch()
        policy = reply.json()
        policy["values"]["limits.dendrogram_rows"] = limit
        route.fulfill(response=reply, json=policy)
    page.route("**/api/v1/policy/effective*", answer)
    _open(page, server, {P: {"version": 1, "mode": "dots", "cellAxis": GROUPS, "cluster": {"genes": "sections"},
                             "sections": [{"source": S, "rows": "genes", "title": "Section 1"}]},
                         S: {"title": "Three genes", "genes": ["GENE004", "GENE005", "GENE006"]}})
    said, words = page.evaluate(KEPT), _text(split_recipe(_quiet(page, P, "svg"), "svg")[0])
    assert words.count(_text(NOT_CLUSTERED)) == (limit == 2), f"the image, where the section is above the limit alone: {said!r}"

"""Review round 3 (norm): the port ``evaluators/_normalize.py`` against the page's normalisers on 103 adversarial RAW stored configurations, FULL output.

``annzarro/tests/data/review3_norm_cases.json`` is written by ``annzarro/tests/js/review3-norm-cases.test.mjs`` from the page's own
``normalizeGrouping`` / ``ruleOf`` / ``normalizeCellGene`` / ``barSettings``; each case carries the raw JSON text, so both sides parse the same bytes.
Nothing in the file comes from the port.
"""
import json
from pathlib import Path

import pytest

from annzarro.agent.plotspec import evaluate as ev
from annzarro.agent.plotspec.evaluators import _normalize as nz
from annzarro.agent.plotspec.evaluators import cellgene

CASES = json.loads((Path(__file__).resolve().parents[2] / "data" / "review3_norm_cases.json").read_text(encoding="utf-8"))["cases"]
GROUPING = [c for c in CASES if c["kind"] == "grouping"]
CELL_GENE = [c for c in CASES if c["kind"] == "cell-gene"]

#: Divergences found, none of which reaches a number: a small-group threshold past 2^53 (the page reads the double), an own ``__proto__`` field
#: (the page's ``into[key] =`` sets the prototype, so it is lost)
GROUPING_NOTES = {"small threshold above 2^53", "a __proto__ own field"}
#: Fields of a Cell-Gene configuration the port leaves as stored and the page cleans; ``box`` is read by the evaluator only as ``whiskers == 'range'``,
#: which the page keeps exactly
DISPLAY = {"dotSmallest", "valueRefOff", "cellScore", "box", "camera", "labels3d"}


@pytest.mark.parametrize("case", GROUPING, ids=[c["name"] for c in GROUPING])
def test_the_port_of_normalize_grouping_is_the_pages_on_a_raw_stored_grouping(case):
    raw = json.loads(case["text"])
    if case["newer"]:
        with pytest.raises(ev.Refused) as e:
            nz.normalize_grouping(raw)
        assert e.value.reason == "newer_version"
        return
    got = nz.normalize_grouping(raw)
    if case["name"] in GROUPING_NOTES:
        assert got != case["recipe"]
        return
    assert got == case["recipe"]
    rule, reverse, known = nz.rule_of(got.get("order"))
    assert (rule, reverse, known) == (case["rule"]["rule"], case["rule"]["reverse"], case["rule"]["known"])
    read = nz.page_reading(got).get("order") or {}
    assert (read.get("by"), read.get("reverse") is True) == (case["rule"]["rule"], case["rule"]["reverse"])


@pytest.mark.parametrize("case", CELL_GENE, ids=[c["name"] for c in CELL_GENE])
def test_the_port_of_normalize_cell_gene_is_the_pages_on_a_raw_stored_plot(case):
    raw = json.loads(case["text"])
    got = nz.normalize_cell_gene(raw)
    want = case["config"]
    differ = sorted(k for k in set(got) | set(want) if got.get(k, "<absent>") != want.get(k, "<absent>"))
    assert set(differ) <= DISPLAY, differ
    whisker = lambda config: "range" if isinstance(config.get("box"), dict) and config["box"].get("whiskers") == "range" else 1.5   # noqa: E731
    assert whisker(got) == whisker(want)
    scaling = cellgene._scaling_of(got)
    assert scaling == case["scale"]
    assert cellgene._centre_of(got, got["color"], scaling) == case["center"]


def test_context_config_of_an_empty_cell_gene_configuration_is_not_the_pages_defaults():
    """NOTE: ``config_of`` returns ``{}`` for an empty stored configuration; the page reads it as mean / fraction of cells on X, dots, no sections."""
    assert nz.config_of("cell-gene-x", {}) == {}
    assert nz.normalize_cell_gene({}) == {"version": 1, "mode": "dots", "color": {"stat": "mean", "layer": "X"},
                                          "size": {"stat": "fraction_of_cells", "layer": "X"}, "sections": []}

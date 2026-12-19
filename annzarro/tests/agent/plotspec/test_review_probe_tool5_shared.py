"""Review probes (tool r5, shared code): build's subset `n`/`seed` against what the server applies, and cell names without Values.

1, 2: the evaluator (evaluators/subset.py ``_body``) and the export read the subset from build's ``view.subset``, not from the document. The
server's ``core.subset.parse_spec`` (what the page's request reaches; JS has no int/float split, so a page sends 3000.0 as 3000) takes a
whole float and refuses a fraction, a bool or a string. Build must hand the evaluator the same cells, or a refusal that makes it fall back.
3: without Values, a table criterion's ``origData``/``data`` that names a column for a cell still carries the cell's name.
"""
import json
import re

import pytest

from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.evaluators.subset import _body
from annzarro.core import subset as cs
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec.test_spec_reads_every_key import corpus

DATASET = {"name": "x", "n_obs": 500_000, "n_var": 5}


def _evaluator_spec(sub):
    doc = json.loads(json.dumps(cm.CASES[0]["document"]))
    doc["view"]["subset"] = sub
    vs = build(doc, dataset=DATASET)["view"]["subset"]
    return json.dumps(_body({"rule": vs["rule"], **{k: vs.get(k) for k in ("n", "seed", "where", "balance", "part")}}))


@pytest.mark.parametrize("sub", [{"n": 3000.0, "seed": 7.0}, {"n": 3000.0}, {"n": 3000, "seed": 7.0}])
def test_a_whole_float_n_or_seed_reaches_the_evaluator_as_the_server_applies_it(sub):
    server = cs.parse_spec(json.dumps(sub))
    evaluator = cs.parse_spec(_evaluator_spec(sub))
    assert (evaluator.n, evaluator.seed) == (server.n, server.seed)


@pytest.mark.parametrize("sub", [{"n": 3000.5}, {"n": True}, {"n": "3000"}, {"n": 3000, "seed": 1.5}])
def test_a_subset_the_server_refuses_is_refused_for_the_evaluator_too(sub):
    with pytest.raises(cs.SubsetError):
        cs.parse_spec(json.dumps(sub))
    with pytest.raises(cs.SubsetError):                 # else the evaluator computes on every cell, the page shows the default
        cs.parse_spec(_evaluator_spec(sub))


def test_without_values_no_criterion_carries_a_cell_name(tmp_path_factory, monkeypatch):
    """Replaces the round-5 probe, which called ``build(values=False)``: the cell names are kept out at the answer's boundary now
    (``plotspec/redact.py``), so the probe asks for the answer. Same document, same assertion. The barcodes of the document are not names of
    the test store, so the names are taken as unreadable: the answer then holds no free text of the document."""
    from annzarro.agent.check import DatasetFacts
    monkeypatch.setattr(DatasetFacts, "names", lambda self, entity: None)
    from annzarro.agent.plotspec.answer import plot_spec
    from annzarro.tests.agent.plotspec import store as store_module
    docs = dict(corpus())
    path = store_module.make_store(tmp_path_factory.mktemp("tool5shared") / "plot.zarr")
    spec = plot_spec(path, store_module.store_set(path, docs["cells-and-genes-d.json"]), values=False)
    found = sorted(set(re.findall(r"[ACGT]{16}-1", json.dumps(spec))))
    assert found == [], found

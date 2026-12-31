"""A set nested past ``setDepth`` (64) gets the finding ``document_too_deep`` (``not_json`` when it is too deep for the encoder, about 500 groups)
and a bounded answer, not a RecursionError: the check's walk over the
any/all groups of ``view.subset.where`` is the recursion, and a set past the bound is not walked. A set at the bound exactly is read as ever."""
import json
import logging

import pytest

from annzarro.agent import check as check_module
from annzarro.agent.plotspec.answer import MAX_ANSWER_BYTES, plot_spec
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module

LIMIT = 64                              # ``setDepth`` of the panel schema (static/js/panels/panel-schema.json)
VERY_DEEP = 5000                        # chosen: more than three times the depth where the walk raised RecursionError (about 1,500)
TOO_DEEP = 300                          # chosen: past the bound (about 32 groups) and writable as JSON: the finding is ``document_too_deep``
MISSING = "no_such_column_zq"           # a column the store lacks: tier 2 says so only when its walk reaches the condition


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("depthcap") / "plot.zarr")


def document(groups):
    where = [{"col": MISSING, "op": "in", "values": ["a"]}]
    for i in range(groups):
        where = [{("any", "all")[i % 2]: where}]
    return case_module.panel_set("s", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap()}}, subset={"where": where})


def groups_at_limit():
    """The number of groups at which the set's depth is exactly the limit (the search, so the test does not hard-code how depth counts)."""
    n = 0
    while check_module._depth(document(n + 1)) <= LIMIT:
        n += 1
    assert check_module._depth(document(n)) == LIMIT
    return n


def codes(findings):
    return [f["code"] for f in findings]


def test_the_limit_is_the_schemas():
    assert check_module.panel_schema()["document"]["limits"]["setDepth"] == LIMIT


@pytest.mark.parametrize("groups", [TOO_DEEP, VERY_DEEP])
@pytest.mark.parametrize("values", [True, False])
def test_very_deep_where_gives_the_finding_and_no_exception(store, values, groups):
    doc = document(groups)
    result = check_module.check_panel_set(store, doc, values=values)
    expected = "document_too_deep" if groups == TOO_DEEP else "not_json"
    assert [f["code"] for f in result.findings if f["level"] == "error"] == [expected] and result.exit_code() == 1
    assert result.tiers == [0, 1]
    for numbers in (False, True):
        answer = plot_spec(store, doc, numbers=numbers, values=values)
        assert expected in codes(answer["findings"])
        assert answer["nodes"] == {} and answer["numbers"]["status"] in ("off", "unavailable")
        assert len(json.dumps(answer)) <= MAX_ANSWER_BYTES


def test_at_the_limit_the_set_is_read_untouched(store):
    n = groups_at_limit()
    answer = plot_spec(store, document(n), numbers=False, values=True)
    found = codes(answer["findings"])
    assert "document_too_deep" not in found and "not_specified" not in found
    assert "subset_not_in_dataset" in found, "tier 2 did not walk to the condition at the bound"
    assert answer["nodes"]
    over = plot_spec(store, document(n + 1), numbers=False, values=True)
    assert "document_too_deep" in codes(over["findings"]) and "subset_not_in_dataset" not in codes(over["findings"])



"""The cells a set shows are chosen by ``view.subset`` alone: the check names a subset or a filter put where nothing reads it, and a
subset of which a part is not read."""
import copy

import pytest

from annzarro.agent.check import check_document, refusing
from annzarro.tests.agent.plotspec import cases as cm

WHERE = {"where": [{"col": "donor", "op": "in", "values": ["7"]}]}


def _set():
    return cm.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap()}})


PLACES = [(where, key) for where in ((), ("view",), ("view", "layout"), ("view", "constants")) for key in ("subset", "filter", "where")
          if (where, key) != (("view",), "subset")]


@pytest.mark.parametrize("where,key", PLACES, ids=["/".join((*where, key)) for where, key in PLACES])
def test_a_choice_of_cells_put_where_nothing_reads_it_is_said_once(where, key):
    document = copy.deepcopy(_set())
    at = document
    for part in where:
        at = at.setdefault(part, {})
    at[key] = WHERE
    path = "/" + "/".join((*where, key))
    [said] = [f for f in check_document(document).findings if f.get("path") == path]
    assert (said["level"], said["code"]) == ("warning", "key_ignored") and "view.subset" in said["message"], said


def test_a_subset_in_its_place_is_not_named():
    document = _set()
    document["view"]["subset"] = WHERE
    assert "key_ignored" not in [f["code"] for f in check_document(document).findings]


IS = WHERE["where"][0]


def _refused(subset):
    document = _set()
    document["view"]["subset"] = subset
    return [(f["level"], f["code"], f["path"]) for f in refusing(check_document(document).findings)]


@pytest.mark.parametrize("subset,path", [
    ({"where": IS}, "/where"), ({"where": "donor == 7"}, "/where"), ({"wher": [IS]}, "/wher"), ({"filter": [IS]}, "/filter"), ({"n": 10, "balanced": "donor"}, "/balanced"),
    ({"where": [IS, {**IS, "negate": True}]}, "/where/1/negate"), ({"where": [{"any": [IS], "all": [IS]}]}, "/where/0/all"),
    ({"where": [{"any": [{**IS, "not": True}]}]}, "/where/0/any/0/not"), ({"where": [{**IS, "value": 5}]}, "/where/0/value"),
    ({"where": [{"col": "score", "op": ">", "value": 5, "values": ["7"]}]}, "/where/0/values")])
def test_a_subset_is_never_read_in_part(subset, path):
    assert _refused(subset) == [("error", "bad_subset", "/view/subset" + path)]


@pytest.mark.parametrize("subset", [
    None, "all", {}, {"n": 100, "seed": 3, "balance": "donor", "where": [], "part": 1}, {"n": None, "where": None, "balance": None}, {"where": [{**IS, "value": None}]},
    {"where": [{"any": [IS, {"col": "score", "op": "between", "value": [1, 2], "as": "number"}]}, {"col": "score", "op": "not_empty"}]}])
def test_a_subset_the_page_reads_whole_is_not_refused(subset):
    assert _refused(subset) == []


def test_the_subset_get_view_tells_can_be_sent_back():
    from annzarro.server.agent.view_form import subset_of
    told = subset_of({"n": 50, "seed": 1, "balance": "donor", "part": 1, "where": [IS, {"all": [{"col": "score", "op": ">", "value": 2, "as": "number"}, {"col": "score", "op": "not_empty"}]}]})
    assert told["part"] == 1 and len(told["where"]) == 2 and _refused(told) == []

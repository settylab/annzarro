"""The cells a set shows are chosen by ``view.subset`` alone: the check names a subset or a filter put where nothing reads it."""
import copy

import pytest

from annzarro.agent.check import check_document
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

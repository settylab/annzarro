"""Settings the app stores for a pie of rings and for a grouping's factors are declared in the panel schema: the check says
nothing about them, and the view an agent reads keeps them, also where one object (``rings``) holds both a panel key and a
Plot Option."""
from __future__ import annotations

import copy

from annzarro.agent import check, panel_schema
from annzarro.server.agent import view_form

SOURCE = {"type": "obs", "key": "a"}
RINGS = {"by": "factors", "groups": True, "factors": [SOURCE], "ratio": 1.5, "gap": 2, "legend": False}
COUNT = {"mode": "pie", "x": {"source": {"type": "cell-group", "key": "cell-grouping-1"}}, "rings": RINGS, "ring": True,
         "hole": 40, "sliceMin": 1, "slicesMax": 5}
GROUPING = {"partitionings": [{"source": SOURCE},
                              {"source": {"type": "obs", "key": "score"}, "colors": {"start": 3},
                               "binning": {"method": "equal_count", "edges_within": "kept", "edges_from": "shown"}}]}


def unknown(count):
    document = {"view": {"layout": {"panelConfigs": {"cell-count-1": count, "cell-grouping-1": copy.deepcopy(GROUPING)}}}}
    return [f["path"] for f in check.check_document(document).as_dict()["findings"] if f["code"] == "unknown_key"]


def test_the_stored_settings_are_not_unknown_keys():
    assert unknown(copy.deepcopy(COUNT)) == []


def test_a_misspelt_key_of_rings_is_still_found():
    assert unknown({**COUNT, "rings": {**RINGS, "grups": True}}) == ["/view/layout/panelConfigs/cell-count-1/rings/grups"]


def test_the_view_an_agent_reads_keeps_both_parts_of_rings():
    seen = view_form._Form().config("cell-count", copy.deepcopy(COUNT))
    assert seen["rings"] == RINGS
    assert (seen["hole"], seen["sliceMin"], seen["slicesMax"]) == (40, 1, 5)


def test_a_groupings_bins_take_their_edges_from_all_cells_by_default():
    factor = panel_schema("cell-grouping")["panelTypes"]["cell-grouping"]["keys"]["partitionings"]["items"]["keys"]
    assert factor["binning"]["keys"]["edges_from"]["default"] == "all"

"""`annzarro export` reads a link as the page does: with no focus named, the first one that a plot's unlocked column names."""
import pytest

from annzarro.export import encode_view_payload
from annzarro.headless import sources


def _gene(column, **more):
    return {"type": "layer", "key": "X", "column": column, **more}


def _read(panels, **constants):
    view = {"v": 1, "layout": {"panelConfigs": panels}, **({"constants": constants} if constants else {})}
    return sources._from_link("#view=" + encode_view_payload(view)).document["view"]["constants"]


@pytest.mark.parametrize("panels, constants, want", [
    ({"cell-plot-A": {"color": _gene("G4")}, "cell-plot-B": {"color": _gene("G5")}}, {}, {"focusedGene": "G4"}),
    ({"cell-plot-A": {"color": _gene("G4")}}, {"focusedGene": "G2"}, {"focusedGene": "G2"}),
    ({"cell-plot-A": {"color": _gene("G4", locked=True)}}, {}, {}),
    ({"gene-plot-A": {"x": _gene("c1"), "y": _gene("c2")}}, {}, {"focusedCell": "c1"}),
])
def test_the_focus_of_a_link(panels, constants, want):
    assert _read(panels, **constants) == want


@pytest.mark.parametrize("view, want", [
    ({"layout": ["x"]}, {}),
    ({"layout": {"panelConfigs": "x"}}, {}),
    ({"layout": {"panelConfigs": {"cell-plot-A": None}}}, {}),
    ({"layout": {"panelConfigs": {"cell-plot-A": {"color": _gene("G4")}}}, "constants": "x"}, {"focusedGene": "G4"}),
])
def test_what_is_no_object_is_passed_by(view, want):
    got = sources._from_link("#view=" + encode_view_payload({"v": 1, **view})).document["view"]
    assert got["layout"] == view["layout"] and got["constants"] == want

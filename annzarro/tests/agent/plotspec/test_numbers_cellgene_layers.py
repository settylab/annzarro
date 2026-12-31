"""A Cell-Gene Plot's numbers and the layers they are read from: none is given that the page would not draw."""
import pytest

from annzarro.agent.plotspec.answer import plot_spec
from annzarro.core import gene_score
from annzarro.tests.core import grouping_store as gs

P = "cell-gene-a"


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("layers") / "layers.zarr")
    gs.make_store(path, data=gs.make_data())          # X scaled (negative values), ``logged``, ``counts``
    return path


def _answer(store, channels, **kwargs):
    configs = {"cell-grouping-a": {"id": "cell-grouping-a", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}]},
               "gene-signature-s": {"id": "gene-signature-s", "title": "Markers", "genes": [gs.gene(i) for i in range(4)]},
               P: {"id": P, "cellAxis": {"type": "cell-group", "key": "cell-grouping-a"},
                   "sections": [{"source": "gene-signature-s", "rows": "genes"}], **channels}}
    tiles = [{"type": "tile", "id": i} for i in configs]
    document = {"name": "s", "view": {"v": 1, "layout": {"v": 1, "hierarchy": tiles, "panelConfigs": configs}}}
    return plot_spec(store, document, panel=P, **kwargs)


def _statistics(answer):
    """``{statistic: (layer, the values or the reason there are none)}`` of the plot's matrix."""
    node = answer["nodes"].get(f"{P}#matrix")
    out = {}
    for step in (node or {}).get("steps", []):
        given = node["numbers"][step["rule"]]["values"]
        out[step["rule"].split(".")[1].split("@")[0]] = (step.get("layer"), given["value"] if given["value"] is not None else given["reason"])
    return out


def _codes(answer):
    return [f["code"] for f in answer["findings"]]


def test_the_layers_that_can_are_read_and_named(store):
    got = _statistics(_answer(store, {"color": {"stat": "mean", "layer": "logged"}, "size": {"stat": "fraction_of_cells", "layer": "counts"}}))
    assert [got["mean"][0], got["fraction_of_cells"][0]] == ["logged", "counts"]
    assert isinstance(got["mean"][1], list) and isinstance(got["fraction_of_cells"][1], list)
    got = _statistics(_answer(store, {"color": {"stat": "mean", "layer": "X"}, "size": {"stat": "count"}}))
    assert got["mean"][0] == "X" and isinstance(got["mean"][1], list), "a mean of scaled values is a number the page draws"
    # the size that is not named is the fraction of cells on X, on the page too: it draws nothing, so nothing is given
    assert _statistics(_answer(store, {"color": {"stat": "mean", "layer": "X"}})) == {"mean": ("X", "negative_values")}


@pytest.mark.parametrize("channels", [
    {"color": {"stat": "mean", "layer": "X"}, "size": {"stat": "fraction_of_cells", "layer": "X"}},
    {"color": {"stat": "mean"}, "size": {"stat": "fraction_of_cells"}},          # no layer: X, as the page fills it
    {"color": {"stat": "mean_expressing", "layer": "X"}},
], ids=["X named", "no layer", "mean of expressing"])
def test_nothing_is_counted_over_a_layer_with_negative_values(store, channels):
    got = _statistics(_answer(store, channels))
    assert got and all(value == "negative_values" for _, value in got.values()), got     # the whole plot, as on the page
    assert all(layer == "X" for layer, _ in got.values()), got


def test_a_layer_whose_kind_cannot_be_read_gives_no_count(store, monkeypatch):
    def unreadable(*args, **kwargs):
        raise OSError("not read")
    monkeypatch.setattr(gene_score, "kind_of", unreadable)
    got = _statistics(_answer(store, {"color": {"stat": "fraction_of_cells", "layer": "counts"}}))
    assert got == {"fraction_of_cells": ("counts", "kind_unknown")}


@pytest.mark.parametrize("numbers", [True, False])
def test_a_panel_that_names_no_layer_is_told_to_name_one(store, numbers):
    answer = _answer(store, {}, numbers=numbers)
    assert _codes(answer).count("no_layer_named") == 1 and _statistics(answer) == {}
    said = next(f for f in answer["findings"] if f["code"] == "no_layer_named")
    assert said["level"] == "warning" and "name one" in said["message"] and said["panel"]
    for channels in ({"color": {"stat": "mean", "layer": "logged"}}, {"size": {"stat": "count"}}):
        assert "no_layer_named" not in _codes(_answer(store, channels, numbers=numbers)), channels

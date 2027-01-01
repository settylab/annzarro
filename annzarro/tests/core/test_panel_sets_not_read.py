"""A change of the panel sets where those in the dataset cannot be read: it is refused, and nothing in the dataset is another."""
import json
import os
import shutil

import pytest

from annzarro.core import dataset_panel_sets as ps
from annzarro.tests.core.panel_sets_store import KINDS, make_store, sample_set

OLD, NEW = "of the set that is there", "of the set that is saved"
CHANGES = {
    "save": lambda path: ps.save_set(path, "A", sample_set("A", constants={"focusedGene": NEW})),
    "delete": lambda path: ps.delete_set(path, "A"),
    "default": lambda path: ps.set_default(path, "A"),
}


def _gene(path):
    return ps.read_set(path, "A")["set"]["constants"]["focusedGene"]


@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("kind", KINDS)
def test_a_change_beside_sets_that_are_not_read(kind, tmp_path, change, monkeypatch):
    path = make_store(kind, tmp_path, {"A": sample_set("A", constants={"focusedGene": OLD})})

    def fails(sets):
        raise OSError(5, "Input/output error")
    with monkeypatch.context() as patch:
        patch.setattr(ps, "_key_names", fails)
        assert ps.read_listing(path)["unreadable"] is True
        try:
            said = CHANGES[change](path)
        except ps.PanelSetError as exc:
            said = exc.reason
    assert _gene(path) == OLD
    assert said == "unreadable"
    ps.save_set(path, "B", sample_set("B"))                # read again: as before
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["A", "B"]


@pytest.mark.parametrize("kind", ["v2", KINDS[1]])
def test_a_member_beside_the_sets_that_does_not_read_leaves_them_readable(kind, tmp_path):
    path = make_store(kind, tmp_path, {"A": sample_set("A")})
    other = os.path.join(path, "uns", "annzarro", "more")
    os.makedirs(other)
    for name in (".zgroup", ".zattrs") if kind == "v2" else ("zarr.json",):
        with open(os.path.join(other, name), "w", encoding="utf-8") as fh:
            fh.write("{" if name != ".zgroup" else json.dumps({"zarr_format": 2}))
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["A"]
    with pytest.raises(ps.PanelSetError) as refused:
        CHANGES["save"](path)
    assert refused.value.reason == "exists"
    assert ps.save_set(path, "B", sample_set("B"))["created"] is True
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["A", "B"]


@pytest.mark.parametrize("name", ["A", "B"])
@pytest.mark.parametrize("without", ["sets", "sets/A", "", "..", "../.."])
@pytest.mark.parametrize("kind", ["v2", KINDS[1]])
def test_a_set_whose_own_file_or_that_of_a_group_above_is_gone_is_not_replaced(kind, tmp_path, without, name):
    path = make_store(kind, tmp_path, {"A": sample_set("A", constants={"focusedGene": OLD})})
    folder = os.path.normpath(os.path.join(path, "uns", "annzarro", "panel_sets", without))
    files = [os.path.join(folder, f) for f in ("zarr.json", ".zgroup", ".zarray") if os.path.exists(os.path.join(folder, f))]
    assert len(files) == 1
    os.rename(files[0], tmp_path / "kept")
    said = None
    try:
        ps.save_set(path, name, sample_set(name, constants={"focusedGene": NEW}))
    except ps.PanelSetError as refused:
        said = refused.reason
    os.rename(tmp_path / "kept", files[0])
    assert _gene(path) == OLD
    assert said == (None if (without, name) == ("sets/A", "B") else "unreadable")


@pytest.mark.parametrize("left", ["annzarro/panel_sets/sets", "annzarro/panel_sets", "annzarro"])
@pytest.mark.parametrize("kind", ["v2", KINDS[1]])
def test_an_empty_folder_left_there_holds_no_sets_and_a_save_goes_through(kind, tmp_path, left):
    path = make_store(kind, tmp_path, {"A": sample_set("A")})
    folder = os.path.join(path, "uns", left)
    shutil.rmtree(folder)
    os.mkdir(folder)
    listing = ps.read_listing(path)
    assert listing["sets"] == [] and "unreadable" not in listing
    assert ps.save_set(path, "B", sample_set("B"))["created"] is True
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["B"]


@pytest.mark.parametrize("group", ["annzarro/panel_sets", "annzarro", ""])
@pytest.mark.parametrize("kind", ["v2", KINDS[1]])
def test_nothing_is_said_to_be_saved_below_a_folder_that_is_no_group(kind, tmp_path, group):
    path = make_store(kind, tmp_path, {"A": sample_set("A")})
    ps.delete_set(path, "A")
    folder = os.path.normpath(os.path.join(path, "uns", group))
    shutil.rmtree(os.path.join(path, "uns", "annzarro", "panel_sets", "sets"))
    os.remove(os.path.join(folder, ".zgroup" if kind == "v2" else "zarr.json"))
    with open(os.path.join(folder, "notes"), "w", encoding="utf-8") as fh:
        fh.write("something")
    with pytest.raises(ps.PanelSetError) as refused:
        ps.save_set(path, "B", sample_set("B"))
    assert refused.value.reason == "unreadable"

"""The writer and the repair of an .h5ad file check the file they opened by the same rule as every read."""
import os

import pytest

from annzarro.core import dataset_panel_sets as ps, h5ad_panel_sets as hp, store_confine
from annzarro.core.store_confine import StoreEscapeError
from annzarro.tests.core.test_dataset_panel_sets_h5ad import damage, make_store, reads, sample_set
from annzarro.tests.core.test_dataset_panel_sets_h5ad_clone import fake_clone, strays
from annzarro.tests.core.test_store_confine_whole_file import _make, _reset, folders  # noqa: F401  (fixtures)

h5py = pytest.importorskip("h5py")

SETS = "uns/annzarro/panel_sets/sets"


def _outcome(call):
    try:
        return call()
    except StoreEscapeError as exc:
        return str(exc)


@pytest.mark.parametrize("follow", [True, False])
def test_the_repair_follows_the_setting(folders, follow):
    data, other = folders
    path = _make(data / "a.h5ad", "raw", other, "one")
    store_confine.configure(follow, lambda: [str(data)], follow_h5ad_external_files=True)
    before = open(path, "rb").read()
    out = _outcome(lambda: hp.repair(path)["message"])
    assert out.startswith("Nothing to repair") if follow else out == store_confine.REFUSAL
    assert follow or open(path, "rb").read() == before


@pytest.mark.parametrize("clones", [True, False])
@pytest.mark.parametrize("follow", [True, False])
def test_the_writer_follows_the_setting(folders, monkeypatch, follow, clones):
    data, other = folders
    path = _make(data / "a.h5ad", "raw", other, "one")
    monkeypatch.setattr(hp, "CLONE_ENABLED", clones)
    monkeypatch.setattr(hp, "_clone_file", fake_clone())
    store_confine.configure(follow, lambda: [str(data)], follow_h5ad_external_files=True)
    writer = hp.H5Backend(path, "free")
    out = _outcome(lambda: type(writer._file()).__name__)
    assert out == ("File" if follow else store_confine.REFUSAL)
    writer.finish(False)
    assert strays(path) == [] and writer.file is None


@pytest.mark.parametrize("follow", [True, False])
def test_an_ordinary_file_is_saved_into_and_repaired_whatever_the_setting(tmp_path, follow):
    path = make_store("h5ad", tmp_path, {"A": sample_set("A")}, default="A")
    store_confine.configure(follow, lambda: [str(tmp_path)], follow_h5ad_external_files=True)
    ps.save_set(path, "B", sample_set("B"))
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["A", "B"]
    assert hp.repair(path)["message"].startswith("Nothing to repair")
    damage(path, SETS, "links")
    out = str(tmp_path / "fixed.h5ad")
    assert hp.repair(path, copy_to=out)["lost"] == "sets" and reads(out, SETS)


def test_a_damaged_file_is_repaired_within_itself(tmp_path):
    path = make_store("h5ad", tmp_path, {"A": sample_set("A")}, default="A")
    elsewhere = str(tmp_path / "b.h5ad")
    os.rename(make_store("h5ad", _made(tmp_path / "second"), {"A": sample_set("A")}, default="A"), elsewhere)
    damage(elsewhere, SETS, "links")
    with h5py.File(path, "r+") as f:
        del f["uns/annzarro"]
        f["uns/annzarro"] = h5py.ExternalLink(elsewhere, "/uns/annzarro")
    damage(path, "var")
    store_confine.configure(False, lambda: [str(tmp_path)], follow_h5ad_external_files=True)
    before = open(elsewhere, "rb").read()
    assert _outcome(lambda: hp.repair(path)["message"]) == store_confine.REFUSAL
    assert open(elsewhere, "rb").read() == before


def _made(folder):
    os.mkdir(folder)
    return folder

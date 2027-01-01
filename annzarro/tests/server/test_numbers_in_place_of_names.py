"""A dataset whose cells or genes have no names: numbers stand in their place, the same on every way to them, and it is said."""
import functools
import http.server
import os
import shutil
import sys
import threading

import anndata as ad
import h5py
import numpy as np
import pandas as pd
import pytest
import zarr

from annzarro.core import axis_length, axis_marks
from annzarro.core.zarr_reader import ZarrFormatError
from annzarro.server.core import create_app

CELLS, GENES = 12, 5
FORMS = ["zarr", "h5ad"]
LISTED = int(zarr.__version__.split(".")[0]) >= 3        # zarr 2 reads no listing
WAYS = ["named and not there", "none named"]


def table(n, prefix):
    frame = pd.DataFrame({"num": np.arange(n, dtype="float64")}, index=[f"{prefix}{i}" for i in range(n)])
    frame.index.name = "my_id"
    return frame


def write(path, order=None):
    data = ad.AnnData(X=np.arange(CELLS * GENES, dtype="float32").reshape(CELLS, GENES), obs=table(CELLS, "cell"), var=table(GENES, "gene"))
    data = data[order].copy() if order is not None else data
    (data.write_zarr if path.suffix == ".zarr" else data.write_h5ad)(path)
    return path


def without_names(path, tables=("obs", "var"), way=WAYS[0], order=None):
    write(path, order)
    root = zarr.open_group(str(path), mode="r+") if path.suffix == ".zarr" else h5py.File(path, "r+")
    for name in tables:
        del root[name]["my_id"]
        if way == "none named":
            del root[name].attrs["_index"]
    if path.suffix == ".zarr":
        zarr.consolidate_metadata(str(path))
    else:
        root.close()
    return path


@pytest.fixture()
def ask(tmp_path):
    client = create_app({"TESTING": True, "DEBUG": False, "auth_enabled": False, "data_dir": str(tmp_path)}).test_client()

    def get(path, url, **query):
        reply = client.get(f"/api/v1/data/{url}", query_string={"dataset_path": str(path), **query})
        return reply.status_code, reply.get_json()
    get.client = client
    return get


def numbers(n):
    return [str(i) for i in range(n)]


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("form", FORMS)
def test_every_way_to_the_names_gives_the_same_numbers(tmp_path, ask, form, way):
    path = without_names(tmp_path / f"a.{form}", way=way)
    for entity, url, slot, n in (("cells", "cells", "obs", CELLS), ("genes", "genes", "var", GENES)):
        assert ask(path, url)[1][entity] == numbers(n)
        assert ask(path, slot, columns="_index")[1]["data"]["_index"] == numbers(n)
        code, found = ask(path, "names", entity=entity, q="3", mode="exact", limit=1)
        assert (code, found["total"], [(m["name"], m["row"]) for m in found["matches"]]) == (200, n, [("3", 3)])
    assert ask(path, "obs", columns="_index", rows="2,7")[1]["data"]["_index"] == ["2", "7"]
    assert ask(path, "names/duplicates")[1]["n"] == CELLS
    print_ = ask(path, "fingerprint", wait=5)[1]["fingerprint"]
    assert (print_["n_obs"], print_["n_var"]) == (CELLS, GENES)


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("tables, words, one", [(("obs",), "cells", "cell"), (("var",), "genes", "gene"), (("obs", "var"), "cells and genes", "cell or gene")])
def test_it_is_said_and_the_other_side_keeps_its_names(tmp_path, ask, form, tables, words, one):
    path = without_names(tmp_path / f"a.{form}", tables)
    said = ask(path, "dataset_structure")[1]["numbered"]
    assert said["message"] == (f"This dataset does not hold the names of its {words}: numbers stand in their place, "
                               "counted from 0 in the order of the file. "
                               f"A {one} chosen earlier, in a link, a panel set or "
                               "another dataset, is found by its number alone and can be another one now.")
    assert ask(path, "cells")[1]["cells"] == (numbers(CELLS) if "obs" in tables else [f"cell{i}" for i in range(CELLS)])
    assert ask(path, "genes")[1]["genes"] == (numbers(GENES) if "var" in tables else [f"gene{i}" for i in range(GENES)])


@pytest.mark.parametrize("form", FORMS)
def test_a_dataset_with_its_names_says_nothing(tmp_path, ask, form):
    path = write(tmp_path / f"a.{form}")
    assert ask(path, "dataset_structure")[1]["numbered"] is None


@pytest.mark.parametrize("form", FORMS)
def test_without_x_the_tables_say_how_many(tmp_path, ask, form):
    path = without_names(tmp_path / f"a.{form}")
    root = zarr.open_group(str(path), mode="r+") if form == "zarr" else h5py.File(path, "r+")
    del root["X"]
    if form == "zarr":
        zarr.consolidate_metadata(str(path))
    else:
        root.close()
    assert ask(path, "dataset_structure")[1]["shape"] == [CELLS, GENES]
    assert ask(path, "names", entity="cells", q="", limit=2)[1]["total"] == CELLS


@pytest.mark.parametrize("form", FORMS)
def test_names_by_row_whatever_their_column_is_called(tmp_path, ask, form):
    path = write(tmp_path / f"a.{form}")
    assert ask(path, "obs", columns="_index", rows="2,7")[1]["data"]["_index"] == ["cell2", "cell7"]


def test_names_that_are_there_and_not_listed_are_no_numbers(tmp_path, ask):
    path = write(tmp_path / "a.zarr")
    shutil.move(path / "obs" / "my_id", tmp_path / "kept")
    zarr.consolidate_metadata(str(path))
    shutil.move(tmp_path / "kept", path / "obs" / "my_id")
    code, said = ask(path, "cells")
    if not LISTED:
        assert (code, said["cells"]) == (200, [f"cell{i}" for i in range(CELLS)])
        return
    assert (code, said["cells"]) == (400, []) and "names of the cells are not there" in said["message"]


@pytest.mark.skipif(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs a folder that may not be read")
def test_a_folder_that_does_not_say_gives_no_numbers(tmp_path, ask):
    path = without_names(tmp_path / "a.zarr", ("obs",))
    os.chmod(path / "obs", 0)
    try:
        code, said = ask(path, "cells")
    finally:
        os.chmod(path / "obs", 0o700)
    assert not said.get("cells") and (code >= 400 or not LISTED)        # zarr 2 says of such a table that it is not there: no cells
    assert ask(path, "cells")[1]["cells"] == numbers(CELLS), "nothing of the read that failed is kept"
    assert ask(path, "dataset_structure")[1]["numbered"]["axes"] == ["cells"]


@pytest.mark.parametrize("form", FORMS)
def test_a_list_of_genes_finds_none(tmp_path, ask, form):
    path = without_names(tmp_path / f"a.{form}", ("var",))
    reply = ask.client.post("/api/v1/data/gene_score", query_string={"dataset_path": str(path)},
                            json={"recipe": {"genes": ["1", "3"], "input": "X", "method": "mean"}})
    assert reply.status_code == 400
    assert reply.get_json()["error"] == "This dataset has no gene names, so a list of genes finds none."


@pytest.mark.parametrize("form", FORMS)
def test_numbers_of_a_file_written_anew_are_not_the_same_cells(tmp_path, form):
    path = without_names(tmp_path / f"a.{form}")
    before = axis_marks.names(path, float("inf"))
    axis_marks.reckon(path, before).result(timeout=30)
    shutil.rmtree(path) if form == "zarr" else path.unlink()
    without_names(path, order=np.arange(CELLS)[::-1])
    now = axis_marks.names(path, float("inf"))
    axis_marks.reckon(path, now).result(timeout=30)
    assert before != now and not axis_marks.same_names(path, before, now)


def test_a_folder_that_goes_after_the_opening_gives_no_numbers(tmp_path):
    path = write(tmp_path / "a.zarr")
    table_ = zarr.open_group(str(path), mode="r", **({"use_consolidated": False} if LISTED else {}))["obs"]
    assert axis_length.numbered(table_, "obs") is False
    os.rename(path, tmp_path / "away")
    with pytest.raises(OSError):
        axis_length.numbered(table_, "obs")


@pytest.fixture()
def disk_errs_once(monkeypatch):
    real, left = axis_length.numbered, []

    def numbered(*args):
        if left:
            raise left.pop()
        return real(*args)
    monkeypatch.setattr(axis_length, "numbered", numbered)
    return lambda: left.append(OSError(5, "Input/output error"))


@pytest.mark.parametrize("form", FORMS)
def test_a_disk_that_errs_once_is_asked_again(tmp_path, ask, disk_errs_once, form):
    """What it did not say is no answer, neither then nor later."""
    path = without_names(tmp_path / f"a.{form}")

    def score():
        return ask.client.post("/api/v1/data/gene_score", query_string={"dataset_path": str(path)},
                               json={"recipe": {"genes": ["1", "3"], "input": "X", "method": "mean"}})
    disk_errs_once()
    assert score().status_code >= 400
    assert score().get_json()["error"] == axis_length.NO_LIST
    disk_errs_once()
    assert ask(path, "dataset_structure")[0] >= 400
    code, said = ask(path, "dataset_structure")
    assert (code, said["shape"], said["numbered"]["axes"]) == (200, [CELLS, GENES], ["cells", "genes"])


@pytest.mark.parametrize("form", FORMS)
def test_a_disk_that_errs_once_does_not_say_that_the_cells_are_the_same(tmp_path, disk_errs_once, form):
    path = without_names(tmp_path / f"a.{form}")
    before = axis_marks.names(path, float("inf"))
    axis_marks.reckon(path, before).result(timeout=30)
    shutil.rmtree(path) if form == "zarr" else path.unlink()
    without_names(path, order=np.arange(CELLS)[::-1])
    now = axis_marks.names(path, float("inf"))
    axis_marks.reckon(path, now).result(timeout=30)
    disk_errs_once()
    with pytest.raises(axis_marks.Comparing):
        axis_marks.same_names(path, before, now)
    assert axis_marks.same_names(path, before, now) is False


@pytest.mark.skipif(not LISTED, reason="zarr 2 reads no listing")
def test_where_no_column_is_named_the_dataset_opens_with_numbers(tmp_path, ask):
    """Also where a column called _index lies there that no listing has; so it was before."""
    path = write(tmp_path / "a.zarr")
    del zarr.open_group(str(path), mode="r+")["obs"].attrs["_index"]
    shutil.move(path / "obs" / "my_id", tmp_path / "kept")
    zarr.consolidate_metadata(str(path))
    shutil.move(tmp_path / "kept", path / "obs" / "_index")
    assert ask(path, "cells")[1]["cells"] == numbers(CELLS)
    assert ask(path, "dataset_structure")[1]["numbered"]["axes"] == ["cells"]


@pytest.mark.parametrize("form", FORMS)
def test_the_structure_is_kept_and_whether_there_are_names_is_asked(tmp_path, monkeypatch, form):
    from annzarro.core import get_reader
    path = str(without_names(tmp_path / f"a.{form}"))
    reader, opened = get_reader(path), []
    if form == "h5ad":
        from annzarro.core import h5ad_reader
        real = h5ad_reader._open
        monkeypatch.setattr(h5ad_reader, "_open", lambda *args: opened.append(args) or real(*args))
    else:
        real, extract = reader._get_root, sys.modules["annzarro.core.zarr_reader"].extract_metadata
        monkeypatch.setattr(reader, "_get_root", lambda *args, **more: opened.append(args) or real(*args, **more))
        monkeypatch.setattr(sys.modules["annzarro.core.zarr_reader"], "extract_metadata", lambda *args, **more: opened.append(args) or extract(*args, **more))
    first = reader.get_metadata(path)
    assert opened, "the case: the first question opens the file"
    opened.clear()
    assert reader.get_metadata(path) == first and not opened
    for _ in range(2):
        opened.clear()
        assert reader.numbered(path) == ["cells", "genes"] and opened


def test_names_not_known_now_are_not_the_same_names(tmp_path, monkeypatch):
    path = without_names(tmp_path / "a.zarr")
    now = axis_marks.names(path, float("inf"))
    monkeypatch.setattr("annzarro.core.get_reader", lambda *_: (_ for _ in ()).throw(OSError("late")))
    with pytest.raises(axis_marks.Comparing):
        axis_marks.same_names(path, "another", now)


@pytest.mark.skipif(not LISTED, reason="zarr 2 reads no listing")
@pytest.mark.parametrize("column", ["not there", "not listed", "not to be read"])
def test_a_store_elsewhere_is_asked_past_its_listing(tmp_path, column):
    pytest.importorskip("aiohttp")
    path = write(tmp_path / "a.zarr")
    shutil.move(path / "obs" / "my_id", tmp_path / "kept")
    zarr.consolidate_metadata(str(path))
    if column == "not listed":
        shutil.move(tmp_path / "kept", path / "obs" / "my_id")

    class Files(http.server.SimpleHTTPRequestHandler):
        def do_GET(self):
            if column == "not to be read" and "/obs/my_id" in self.path:
                return self.send_error(403)
            return super().do_GET()

        def log_message(self, *_):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Files, directory=str(tmp_path)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        obs = zarr.open_group(f"http://127.0.0.1:{server.server_port}/a.zarr", mode="r")["obs"]
        if column == "not there":
            assert axis_length.numbered(obs, "obs") is True
            return
        with pytest.raises(ZarrFormatError if column == "not listed" else Exception) as said:
            axis_length.numbered(obs, "obs")
        assert column == "not listed" or "403" in str(said.value)
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("form", FORMS)
def test_a_condition_on_the_names_finds_no_number(tmp_path, ask, form):
    path = without_names(tmp_path / f"a.{form}")
    for column in ("_index", "my_id"):
        code, said = ask(path, "cells", subset='{"n": null, "seed": 0, "where": [{"col": "%s", "op": "in", "values": ["3"]}]}' % column)
        assert code == 404 and not said.get("cells")


@pytest.mark.parametrize("kind", ["memory", "zip"])
@pytest.mark.parametrize("listed", ["not there", "not listed"])
def test_a_store_that_is_no_folder_is_asked_itself(tmp_path, kind, listed):
    """Its path says no scheme, as in an s3 or gs store: it is not taken for a folder of this machine."""
    path = write(tmp_path / "a.zarr")
    shutil.move(path / "obs" / "my_id", tmp_path / "kept")
    zarr.consolidate_metadata(str(path))
    if listed == "not listed":
        shutil.move(tmp_path / "kept", path / "obs" / "my_id")
    if kind == "zip":
        shutil.make_archive(str(tmp_path / "a"), "zip", path)
        store = zarr.storage.ZipStore(str(tmp_path / "a.zip"), mode="r")
    else:
        fsspec = pytest.importorskip("fsspec")
        memory = fsspec.filesystem("memory")
        memory.put(str(path), "/bucket/a.zarr", recursive=True)
        store = zarr.storage.FsspecStore.from_url("memory://bucket/a.zarr", read_only=True) if LISTED else zarr.storage.FSStore("memory://bucket/a.zarr")
        assert "://" not in store.path
    try:
        obs = (zarr.open_group(store, mode="r") if LISTED else zarr.open_consolidated(store, mode="r"))["obs"]
        if "my_id" in obs:                  # opened without its listing
            assert listed == "not listed"
        elif listed == "not there":
            assert axis_length.numbered(obs, "obs") is True
        else:
            with pytest.raises(ZarrFormatError):
                axis_length.numbered(obs, "obs")
    finally:
        if kind == "memory":
            memory.rm("/bucket", recursive=True)
        store.close()

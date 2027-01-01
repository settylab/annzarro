"""The mark a page sends with what it asks by place (core/axis_marks.py): what goes on, and what is refused.

First what may never be refused, for a dataset is written to several times a day: another column or panel set, a new root
with the same cells, the same file written once more. Then what must be: a file whose cells or genes are others, or stand
in another order, and a part whose filter lets other cells through.
"""
import json
import os
import shutil
import threading
import time

import anndata as ad
import numpy as np
import pandas as pd
import pytest
import zarr

from annzarro.core import axis_marks, freshness, subset as cell_subset, zarr_reader
from annzarro.server.core import create_app

PAST_THE_LISTING = {"use_consolidated": False} if int(zarr.__version__.split(".")[0]) >= 3 else {}     # zarr 2 opens so as it is

CELLS, GENES = 60, 12
PART = json.dumps({"n": None, "seed": 0, "where": [{"col": "kind", "op": "in", "values": ["b"]}]})
ALL_ROUTES = ("cells", "genes", "obs?columns=kind", "obsm/X_umap", "layer/X?cols=1", "layer/X?rows=1", "X?cols=1", "var?columns=weight")


def _data():
    rng = np.random.default_rng(0)
    obs = pd.DataFrame({"kind": pd.Categorical(np.repeat(["a", "b", "c"], CELLS // 3))}, index=[f"cell{i:03d}" for i in range(CELLS)])
    var = pd.DataFrame({"weight": np.arange(GENES, dtype=float)}, index=[f"gene{i:02d}" for i in range(GENES)])
    return ad.AnnData(rng.random((CELLS, GENES), dtype=np.float32), obs=obs, var=var, obsm={"X_umap": rng.random((CELLS, 2), dtype=np.float32)})


def _write(x, path, zarr_format=2):
    """The file written anew by another program: gone, and there again."""
    if str(path).endswith(".h5ad"):
        x.write_h5ad(f"{path}.anew")
        os.replace(f"{path}.anew", path)
        return
    with ad.settings.override(zarr_write_format=zarr_format):
        x.write_zarr(f"{path}.anew")
    shutil.rmtree(path, ignore_errors=True)
    os.rename(f"{path}.anew", path)


def _set_kind(path, kinds):
    ad.io.write_elem(zarr.open_group(path, mode="r+", **PAST_THE_LISTING)["obs"], "kind", pd.Categorical(kinds, categories=["a", "b", "c"]))


@pytest.fixture(params=["zarr 2", "zarr 3", "h5ad"])
def path(request, tmp_path):
    kind = request.param
    if kind == "zarr 3" and int(zarr.__version__.split(".")[0]) < 3:
        pytest.skip("needs zarr >= 3")
    path = str(tmp_path / ("d.h5ad" if kind == "h5ad" else "d.zarr"))
    _write(_data(), path, 3 if kind == "zarr 3" else 2)
    return path


@pytest.fixture
def zarr_path(tmp_path):
    path = str(tmp_path / "d.zarr")
    _write(_data(), path)
    return path


@pytest.fixture
def ask(tmp_path, monkeypatch):
    """One request; the looks at the files are not shared between two of them, for a test writes faster than anybody."""
    monkeypatch.setattr(axis_marks, "KEEP_S", 0.0)
    monkeypatch.setattr(axis_marks, "RECKON_AFTER_S", 3600.0)      # each test says itself whether the digest was reckoned
    zarr_reader.clear_cache()
    cell_subset.clear()
    client = create_app({"TESTING": True, "data_dir": str(tmp_path), "log_file": str(tmp_path / "l.log")}).test_client()

    def ask(route, path, body=None, **query):
        url, _, more = route.partition("?")
        query = {"dataset_path": path, **dict(one.split("=") for one in more.split("&") if one), **{k: v for k, v in query.items() if v is not None}}
        call = client.get if body is None else client.post
        return call(f"/api/v1/data/{url}", query_string=query, **({} if body is None else {"json": body}))
    ask.app = client.application
    yield ask
    zarr_reader.clear_cache()
    cell_subset.clear()


def _mark(ask, path, subset=None):
    reply = ask("subset", path, subset=subset)
    assert reply.status_code == 200, reply.get_data(as_text=True)
    return reply.get_json()["mark"]


def _reckoned(path, mark):
    assert axis_marks.reckon(path, mark.partition(".")[0]).result(timeout=30)


def _goes_on(ask, path, mark, routes=ALL_ROUTES, subset=None):
    for route in routes:
        reply = ask(route, path, mark=mark, subset=subset)
        assert reply.status_code == 200, (route, reply.get_data(as_text=True))


def _is_refused(ask, path, mark, routes=ALL_ROUTES, subset=None):
    for route in routes:
        reply = ask(route, path, mark=mark, subset=subset)
        assert (reply.status_code, (reply.get_json() or {}).get("reason")) == (409, "cells_changed"), (route, reply.get_data(as_text=True)[:200])
        assert reply.get_json()["error"] == "The dataset has changed. Refresh it."


# --- what may never be refused ------------------------------------------------

def test_nothing_written(ask, path):
    _goes_on(ask, path, _mark(ask, path))
    _goes_on(ask, path, _mark(ask, path, PART), ("cells", "obs?columns=kind", "layer/X?cols=1"), PART)


def test_a_request_without_a_mark_is_answered_as_ever(ask, path):
    _write(_data()[::-1].copy(), path)
    _goes_on(ask, path, None)


def _a_column_added(path):
    ad.io.write_elem(zarr.open_group(path, mode="r+", **PAST_THE_LISTING)["obs"], "added", np.arange(CELLS))


def _a_panel_set_saved(path):
    ad.io.write_elem(zarr.open_group(path, mode="r+", **PAST_THE_LISTING)["uns"], "sets", np.arange(3))


def _a_layer_written(path):
    ad.io.write_elem(zarr.open_group(path, mode="r+", **PAST_THE_LISTING)["layers"], "more", np.ones((CELLS, GENES)))


def _a_root_of_hard_links(path):
    shutil.copytree(path, f"{path}.next", copy_function=os.link)
    os.rename(path, f"{path}.old")
    os.rename(f"{path}.next", path)


@pytest.mark.parametrize("write", [_a_column_added, _a_panel_set_saved, _a_layer_written, _a_root_of_hard_links])
def test_a_harmless_write_is_no_change_and_reckons_nothing(ask, zarr_path, write, monkeypatch):
    whole, part = _mark(ask, zarr_path), _mark(ask, zarr_path, PART)
    monkeypatch.setattr(axis_marks, "reckon", lambda *_: pytest.fail("the names' files are the same: nothing is read"))
    write(zarr_path)
    _goes_on(ask, zarr_path, whole)
    _goes_on(ask, zarr_path, part, ("cells", "obs?columns=kind", "layer/X?cols=1"), PART)
    assert _mark(ask, zarr_path) == whole and _mark(ask, zarr_path, PART) == part


def test_the_same_cells_written_anew_go_on_under_the_mark_the_page_has(ask, path):
    mark = _mark(ask, path)
    _reckoned(path, mark)
    x = _data()
    x.obs["added"] = np.arange(CELLS)
    _write(x, path)
    assert axis_marks.names(path) != mark.partition(".")[0], "the case: the files are others"
    _goes_on(ask, path, mark)
    assert ask("subset", path, mark=mark).get_json()["mark"] == mark


def test_somebody_elses_refresh_is_no_change(ask, path):
    mark = _mark(ask, path)
    freshness.bump(path)
    _goes_on(ask, path, mark)


def test_a_part_is_resolved_once_while_others_write_beside_it(ask, zarr_path, monkeypatch):
    mark, resolved, real = _mark(ask, zarr_path, PART), [], cell_subset._compute_subset
    monkeypatch.setattr(cell_subset, "_compute_subset", lambda *args: resolved.append(1) or real(*args))
    for i in range(5):
        ad.io.write_elem(zarr.open_group(zarr_path, mode="r+", **PAST_THE_LISTING)["obs"], f"more{i}", np.arange(CELLS))
        _goes_on(ask, zarr_path, mark, ("obs?columns=kind",), PART)
    assert not resolved


def test_the_same_kinds_written_once_more_let_the_same_cells_through(ask, zarr_path):
    mark = _mark(ask, zarr_path, PART)
    _set_kind(zarr_path, np.repeat(["a", "b", "c"], CELLS // 3))
    _goes_on(ask, zarr_path, mark, ("cells", "layer/X?cols=1"), PART)


# --- what is refused ----------------------------------------------------------

OTHERS = {"the cells turned": lambda x: x[::-1], "fewer cells": lambda x: x[10:], "more cells": lambda x: ad.concat([x[:5], x], index_unique="-"),
          "the genes turned": lambda x: x[:, ::-1], "a cell renamed": lambda x: _renamed(x)}


def _renamed(x):
    x.obs_names = ["another", *x.obs_names[1:]]
    return x


@pytest.mark.parametrize("known", [True, False], ids=["the names of before are known", "they are not"])
@pytest.mark.parametrize("change", OTHERS)
def test_other_names_are_refused_everywhere(ask, path, change, known):
    mark = _mark(ask, path)
    if known:
        _reckoned(path, mark)
    x = OTHERS[change](_data())
    x = x if x.is_view is False else x.copy()
    x.obs["kind"] = x.obs["kind"] if "kind" in x.obs else pd.Categorical(["a"] * x.n_obs)
    if "weight" not in x.var:
        x.var["weight"] = np.arange(x.n_vars, dtype=float)
    _write(x, path)
    _is_refused(ask, path, mark)
    _is_refused(ask, path, mark, ("subset",))
    _goes_on(ask, path, _mark(ask, path))


def test_a_computed_score_is_refused_too(ask, path):
    mark, body = _mark(ask, path), {"recipe": {"genes": ["gene01", "gene02"], "method": "mean", "input": "X"}}
    assert b'"type":"result"' in ask("gene_score", path, body, mark=mark).get_data()
    _write(_data()[::-1].copy(), path)
    assert ask("gene_score", path, body, mark=mark).get_json()["reason"] == "cells_changed"


def test_other_cells_under_the_same_filter_are_refused(ask, zarr_path):
    whole, mark = _mark(ask, zarr_path), _mark(ask, zarr_path, PART)
    _set_kind(zarr_path, np.repeat(["b", "a", "c"], CELLS // 3))
    routes = ("cells", "obs?columns=kind", "obsm/X_umap", "layer/X?cols=1")
    _is_refused(ask, zarr_path, mark, routes, PART)
    _goes_on(ask, zarr_path, whole)                        # all cells are the same ones
    _goes_on(ask, zarr_path, _mark(ask, zarr_path, PART), routes, PART)
    body = {"recipe": {"genes": ["gene01"], "method": "mean", "input": "X"}, "subset": PART}
    assert ask("gene_score", zarr_path, body, mark=mark, subset=PART).get_json()["reason"] == "cells_changed"


def test_the_order_of_the_categories_alone_is_seen(ask, zarr_path):
    """The codes stay as they are, and the words they stand for change places."""
    mark = _mark(ask, zarr_path, PART)
    codes = np.repeat([0, 1, 2], CELLS // 3)
    ad.io.write_elem(zarr.open_group(zarr_path, mode="r+", **PAST_THE_LISTING)["obs"], "kind", pd.Categorical.from_codes(codes, categories=["b", "a", "c"]))
    _is_refused(ask, zarr_path, mark, ("cells", "layer/X?cols=1"), PART)


def test_a_balance_whose_groups_change_is_seen(ask, zarr_path):
    balanced = json.dumps({"n": 15, "seed": 1, "balance": "kind"})
    mark = _mark(ask, zarr_path, balanced)
    _set_kind(zarr_path, np.tile(["a", "b", "c"], CELLS // 3))
    _is_refused(ask, zarr_path, mark, ("cells",), balanced)


def test_names_overwritten_in_place_are_seen_and_the_new_ones_given(ask, zarr_path):
    """No document of the store moves then, and no folder: the file of the names alone."""
    mark = _mark(ask, zarr_path)
    _goes_on(ask, zarr_path, mark, ("cells",))
    names = zarr.open_group(zarr_path, mode="r+", **PAST_THE_LISTING)["obs/_index"]
    names = names["values"] if isinstance(names, zarr.Group) else names
    names[:] = np.asarray(names[:])[::-1]
    _is_refused(ask, zarr_path, mark, ("cells", "obs?columns=kind"))
    reply = ask("cells", zarr_path, mark=_mark(ask, zarr_path))
    assert reply.status_code == 200 and f"cell{CELLS - 1:03d}" in reply.get_data(as_text=True)[:60]


# --- the file changes while it is read --------------------------------------------

def _while_it_is_read(ask, write):
    """``write`` happens behind the look before the read, and before the look after it."""
    ask.app.before_request_funcs[None].append(lambda: write())


def _copied(path):
    """The root exchanged for a copy: every file is another one, every cell the same."""
    shutil.copytree(path, f"{path}.next")
    shutil.rmtree(path)
    os.rename(f"{path}.next", path)


@pytest.mark.parametrize("subset", [None, PART], ids=["all cells", "a part"])
def test_a_root_exchanged_for_the_same_cells_as_it_is_read_is_no_change(ask, zarr_path, subset):
    mark = _mark(ask, zarr_path, subset)
    _reckoned(zarr_path, mark)
    _while_it_is_read(ask, lambda: _copied(zarr_path))
    _goes_on(ask, zarr_path, mark, subset=subset)


def test_a_stream_across_the_exchange_for_the_same_cells_comes_whole(ask, zarr_path):
    from annzarro.server import axis_guard
    mark = _mark(ask, zarr_path)
    _reckoned(zarr_path, mark)
    asked = axis_marks.Asked(zarr_path, mark)

    def pieces():
        yield b"[1,"
        _copied(zarr_path)
        yield b"2]"
    assert list(axis_guard._held(pieces(), asked)) == [b"[1,", b"2]"]


def test_an_opening_across_an_exchange_is_asked_again_and_then_has_the_new_mark(ask, zarr_path, monkeypatch):
    from annzarro.server import axis_guard
    before, real, done = _mark(ask, zarr_path), axis_guard.begin, []

    def begin(dataset_path):
        asked = real(dataset_path)
        if not done:
            done.append(_copied(zarr_path))
        return asked
    monkeypatch.setattr(axis_guard, "begin", begin)
    first = ask("subset", zarr_path)
    assert first.status_code == 503 and first.get_json()["reason"] == "cells_compared" and first.headers["Retry-After"]
    assert _mark(ask, zarr_path) != before


def test_a_digest_that_cannot_be_kept_on_the_disk_is_kept_in_memory(ask, zarr_path, monkeypatch):
    from annzarro.core import fingerprint
    from annzarro.utils import private_files

    def no(*_args, **_kwargs):
        raise PermissionError("read-only")
    monkeypatch.setattr(private_files, "private_dir", no)
    mark, read, real = _mark(ask, zarr_path), [], fingerprint.data_part
    monkeypatch.setattr(fingerprint, "data_part", lambda *args: read.append(1) or real(*args))
    for _ in range(3):
        _reckoned(zarr_path, mark)
    assert len(read) == 1
    _write(_data(), zarr_path)
    _goes_on(ask, zarr_path, mark)


def test_a_whole_answer_read_across_the_change_is_not_given(ask, zarr_path):
    mark = _mark(ask, zarr_path)
    _while_it_is_read(ask, lambda: _write(_data()[::-1].copy(), zarr_path))
    _is_refused(ask, zarr_path, mark, ("obs?columns=kind",))


def test_a_part_whose_column_changes_as_it_is_read_is_not_given(ask, zarr_path):
    mark = _mark(ask, zarr_path, PART)
    _while_it_is_read(ask, lambda: _set_kind(zarr_path, np.repeat(["b", "a", "c"], CELLS // 3)))
    _is_refused(ask, zarr_path, mark, ("obs?columns=kind",), PART)


def test_a_stream_across_the_change_has_no_end(ask, zarr_path):
    """The names go out piece by piece: the last one is held until the files were looked at once more."""
    asked = axis_marks.Asked(zarr_path, _mark(ask, zarr_path))
    from annzarro.server import axis_guard

    def pieces():
        yield b"[1,"
        yield b"2,"
        _write(_data()[::-1].copy(), zarr_path)
        yield b"3]"
    given = []
    with pytest.raises(axis_marks.CellsChanged):
        for piece in axis_guard._held(pieces(), asked):
            given.append(piece)
    assert given == [b"[1,", b"2,"]


def test_a_score_computed_across_the_change_gives_no_result(ask, zarr_path):
    from annzarro.server.routes.compute_stream import frame
    token = axis_marks.asked.set(axis_marks.Asked(zarr_path, _mark(ask, zarr_path)))

    def pieces():
        yield frame({"type": "progress"})
        _write(_data()[::-1].copy(), zarr_path)
        yield frame({"type": "result"})
        yield b"values"
    try:
        given = [json.loads(one) for one in axis_marks.held_frames(pieces(), frame)]
    finally:
        axis_marks.asked.reset(token)
    assert [one["type"] for one in given] == ["progress", "error"] and given[1]["reason"] == "cells_changed"


# --- the mark itself --------------------------------------------------------------

def test_a_mark_is_looked_up_anew_as_it_is_given_out(ask, zarr_path, monkeypatch):
    monkeypatch.setattr(axis_marks, "KEEP_S", 3600.0)
    before = _mark(ask, zarr_path)
    _write(_data()[::-1].copy(), zarr_path)
    assert _mark(ask, zarr_path) != before


def test_those_who_ask_at_once_share_one_look_and_none_after_a_read(ask, zarr_path, monkeypatch):
    mark = _mark(ask, zarr_path)
    monkeypatch.setattr(axis_marks, "KEEP_S", 3600.0)
    looked, real = [], axis_marks._see
    monkeypatch.setattr(axis_marks, "_see", lambda *args: looked.append(args) or real(*args))
    _goes_on(ask, zarr_path, mark, ("obs?columns=kind",) * 8)
    assert len(looked) == 8, "none before a read, one after each"


def test_a_digest_is_not_kept_for_files_that_are_gone(ask, zarr_path):
    mark = _mark(ask, zarr_path).partition(".")[0]
    _write(_data()[::-1].copy(), zarr_path)
    assert axis_marks.reckon(zarr_path, mark).result(timeout=30) is None and axis_marks.digest(zarr_path, mark) is None


def test_only_the_last_digests_are_kept(ask, zarr_path, monkeypatch):
    monkeypatch.setattr(axis_marks, "KEPT", 3)
    for i in range(5):
        x = _data()
        x.obs_names = [f"{i}-{name}" for name in x.obs_names]
        _write(x, zarr_path)
        _reckoned(zarr_path, _mark(ask, zarr_path))
    assert len(list(axis_marks._digests(zarr_path).iterdir())) == 3


@pytest.mark.parametrize("mark", ["", ".", "x", "../../x.a", "é.a", "a" * 5000])
def test_a_mark_that_is_none_opens_nothing(ask, zarr_path, mark):
    assert ask("cells", zarr_path, mark=mark).status_code in (200, 409)


def test_one_request_waits_for_a_digest_and_nobody_else_does(ask, zarr_path, monkeypatch):
    """A page asks for many at once: the others are told to come again, and what is not of this dataset is not held up."""
    mark = _mark(ask, zarr_path)
    _reckoned(zarr_path, mark)
    x = _data()
    x.obs["added"] = np.arange(CELLS)
    _write(x, zarr_path)
    go, real = threading.Event(), axis_marks._reckon
    monkeypatch.setattr(axis_marks, "_reckon", lambda *args: go.wait(30) and real(*args))
    given = []

    def one():
        given.append((ask("obs?columns=kind", zarr_path, mark=mark), time.monotonic()))
    waiting = [threading.Thread(target=one) for _ in range(8)]
    began = time.monotonic()
    for thread in waiting:
        thread.start()
    while len(given) < 7 and time.monotonic() - began < 4:
        time.sleep(0.01)
    assert len(given) == 7 and max(at for _, at in given) - began < 2, "seven of eight are answered at once"
    assert ask.app.test_client().get("/api/v1/config").status_code == 200 and ask("obs?columns=kind", zarr_path).status_code == 200
    go.set()
    for thread in waiting:
        thread.join(30)
    assert sorted(reply.status_code for reply, _ in given) == [200] + [503] * 7
    busy = next(reply for reply, _ in given if reply.status_code == 503)
    assert busy.get_json()["reason"] == "cells_compared" and int(busy.headers["Retry-After"]) >= 1
    _goes_on(ask, zarr_path, mark)


def test_the_same_cells_exchanged_twice_the_second_time_as_the_first_is_compared(ask, zarr_path, monkeypatch):
    mark = _mark(ask, zarr_path)
    _reckoned(zarr_path, mark)
    _copied(zarr_path)
    real, left = axis_marks._reckon, [1]

    def reckon(*args):
        if left:
            left.pop()
            _copied(zarr_path)
        return real(*args)
    monkeypatch.setattr(axis_marks, "_reckon", reckon)
    first = ask("obs?columns=kind", zarr_path, mark=mark)
    assert first.status_code == 503 and first.get_json()["reason"] == "cells_compared", "nobody knows yet: no refusal"
    _goes_on(ask, zarr_path, mark)


def _not_whole(path):
    """The file as it lies there while another program writes it over: a store without its names, a short .h5ad."""
    if path.endswith(".h5ad"):
        with open(path, "r+b") as file:
            file.truncate(os.path.getsize(path) // 2)
    else:
        for axis in ("obs", "var"):
            shutil.rmtree(os.path.join(path, axis))


@pytest.mark.parametrize("anew", ["the same cells", "others"])
def test_a_file_written_over_in_its_place_is_compared_once_it_is_whole(ask, path, anew):
    mark = _mark(ask, path)
    _reckoned(path, mark)
    _not_whole(path)
    for route in ALL_ROUTES:
        reply = ask(route, path, mark=mark)
        print("NOT WHOLE", os.path.basename(path), route, reply.status_code, reply.get_data(as_text=True)[:160])
        assert reply.status_code not in (200, 409), "nobody knows yet: no value, and no refusal"
    assert ask("layer/X?cols=1", path, mark=mark).get_json()["reason"] == "cells_compared", "a read that needs no name says so"
    _write(_data() if anew == "the same cells" else _data()[::-1].copy(), path)
    (_goes_on if anew == "the same cells" else _is_refused)(ask, path, mark)


def test_a_file_that_is_written_over_as_it_is_read(ask, path):
    mark = _mark(ask, path)
    _reckoned(path, mark)
    asked = axis_marks.Asked(path, mark)
    _not_whole(path)
    with pytest.raises(axis_marks.Comparing):
        asked.still()
    assert not axis_marks._ends_the_same(asked), "an answer that ends then is not given"
    _write(_data(), path)
    assert asked.still()


def test_a_store_on_the_network_and_the_switch_off_are_not_asked_again(ask, zarr_path):
    assert axis_marks.Asked("s3://bucket/d.zarr", ".", None).still()
    mark = _mark(ask, zarr_path)
    axis_marks.configure(False)
    try:
        assert axis_marks.Asked(zarr_path, mark).still()
    finally:
        axis_marks.configure(True)


def test_what_a_request_waits_for_is_reckoned_first(monkeypatch):
    begun, go, order = threading.Event(), threading.Event(), []
    monkeypatch.setattr(axis_marks, "_reckon", lambda path, mark: begun.set() or (go.wait(30) and order.append(path)))
    futures = [axis_marks.reckon("begun", "m")]
    assert begun.wait(30)
    futures += [axis_marks.reckon(path, "m") for path in ("second", "third")]
    futures.append(axis_marks.reckon("asked for", "m", first=True))
    futures.append(axis_marks.reckon("third", "m", first=True))
    go.set()
    for future in futures:
        future.result(timeout=30)
    assert order[:1] == ["begun"] and order[1:] == ["third", "asked for", "second"]


def test_the_switch_of_the_server_turns_all_of_it_off(tmp_path, zarr_path):
    client = create_app({"TESTING": True, "data_dir": str(tmp_path), "log_file": str(tmp_path / "l.log"), "watch_names": False}).test_client()
    try:
        assert "mark" not in client.get("/api/v1/data/subset", query_string={"dataset_path": zarr_path}).get_json()
        assert client.get("/api/v1/data/cells", query_string={"dataset_path": zarr_path, "mark": "of.a"}).status_code == 200
    finally:
        axis_marks.configure(True)


def test_who_may_not_read_the_dataset_hears_nothing_of_it(ask, zarr_path):
    """Outside the data folders: the same answer with a mark, right or wrong, as without."""
    mark = _mark(ask, zarr_path)
    outside = f"{zarr_path}/../../elsewhere.zarr"
    for route in ALL_ROUTES:
        without = ask(route, outside)
        assert without.status_code in (403, 404)
        for one in (mark, "other.a"):
            reply = ask(route, outside, mark=one)
            assert (reply.status_code, reply.get_data()) == (without.status_code, without.get_data()), route


def test_a_restricted_user_gets_the_answer_of_a_dataset_that_is_not_theirs_and_no_name_is_read(tmp_path, monkeypatch):
    from annzarro.tests.server.admin_helpers import ADMIN, USER, login, make_app, unsafe_headers
    app = make_app(tmp_path)
    path = str(tmp_path / "data" / "d.zarr")
    _write(_data(), path)
    admin, user, get = login(app, ADMIN), login(app, USER), {"dataset_path": path}
    mark = user.get("/api/v1/data/subset", query_string=get).get_json()["mark"]
    _reckoned(path, mark)
    restricted = admin.put(f"/api/v1/admin/users/{USER}/access", data=json.dumps({"restricted": True}), headers=unsafe_headers(admin))
    assert restricted.status_code == 200
    _write(_data()[::-1].copy(), path)
    monkeypatch.setattr(axis_marks, "KEEP_S", 0.0)
    monkeypatch.setattr(axis_marks, "_look", lambda *_args: pytest.fail("the files are not looked at for them"))
    monkeypatch.setattr(axis_marks, "reckon", lambda *_args, **_kwargs: pytest.fail("no digest for them"))
    for route in (*ALL_ROUTES, "subset"):
        url, _, more = route.partition("?")
        query = {**get, **dict(pair.split("=") for pair in more.split("&") if pair)}
        without = user.get(f"/api/v1/data/{url}", query_string=query)
        assert without.status_code in (403, 404), route
        for one in (mark, "other.a"):
            reply = user.get(f"/api/v1/data/{url}", query_string={**query, "mark": one})
            assert (reply.status_code, reply.get_data()) == (without.status_code, without.get_data()), route


def test_an_opening_that_meets_a_file_being_written_waits_for_it(ask, zarr_path):
    whole = _mark(ask, zarr_path)
    os.rename(f"{zarr_path}/var", f"{zarr_path}.var")
    timer = threading.Timer(0.5, os.rename, (f"{zarr_path}.var", f"{zarr_path}/var"))
    timer.start()
    try:
        assert _mark(ask, zarr_path) == whole
    finally:
        timer.join()


def test_a_digest_another_process_keeps_meanwhile_is_not_reckoned_again(ask, zarr_path, monkeypatch):
    """The other worker holds the lock and leaves its digest: this one takes it and reads no names."""
    from annzarro.core import fingerprint
    from annzarro.server import atomic_store
    mark = _mark(ask, zarr_path).partition(".")[0]
    folder = axis_marks._digests(zarr_path)
    folder.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(fingerprint, "data_part", lambda *_: pytest.fail("the names are read by one process"))
    with atomic_store.locked(str(folder)):
        future = axis_marks.reckon(zarr_path, mark)
        (folder / mark).write_text("theirs", encoding="utf-8")
    assert future.result(timeout=30) == "theirs"


def test_a_store_on_the_network_has_no_mark():
    assert axis_marks.names("https://example.org/d.zarr") is None

"""A dataset on network storage that is written anew while it is open: its numbers never stand beside other cells."""

import collections
import dataclasses
import functools
import hashlib
import http.server
import itertools
import json
import os
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait

import numpy as np
import pytest
import zarr

from annzarro.core import axis_marks, fingerprint, freshness, name_repeats, remote
from annzarro.server.core import create_app

pytest.importorskip("fsspec")
pytest.importorskip("aiohttp")

V3 = int(zarr.__version__.split(".")[0]) >= 3
N = 40


def _array(group, name, values):
    values = np.asarray(values)
    text = values.dtype.kind == "U"
    if V3:
        array = group.create_array(name, shape=values.shape, chunks=(7,) * values.ndim, dtype=str if text else values.dtype)
        array[...] = values.astype(object) if text else values
        return
    import numcodecs
    extra = {"dtype": object, "object_codec": numcodecs.VLenUTF8()} if text else {}
    group.create_dataset(name, data=values.astype(object) if text else values, chunks=(7,) * values.ndim, **extra)


def write(path, cells, depth, fmt, consolidated, at):
    """A small dataset at ``path``; every file of it has the time ``at``."""
    shutil.rmtree(path, ignore_errors=True)
    root = zarr.open_group(str(path), mode="w", **({"zarr_format": fmt} if V3 else {}))
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    for table, names, columns in (("obs", cells, ["depth"]), ("var", ["g0", "g1", "g2"], [])):
        group = root.create_group(table)
        group.attrs.update({"encoding-type": "dataframe", "encoding-version": "0.2.0", "_index": "_index", "column-order": columns})
        _array(group, "_index", names)
    _array(root["obs"], "depth", np.asarray(depth, dtype="f8"))
    _array(root, "X", np.arange(N * 3, dtype="f4").reshape(N, 3))
    if consolidated:
        zarr.consolidate_metadata(str(path))
    for folder, _, files in os.walk(path):
        for name in files:
            os.utime(os.path.join(folder, name), (at, at))


CELLS = [f"cell-{i:02d}" for i in range(N)]
OTHERS = CELLS[::-1]
DEPTH = {name: 100.0 + i for i, name in enumerate(CELLS)}
DEPTH_NEW = {name: 500.0 + i for i, name in enumerate(CELLS)}


class _Handler(http.server.SimpleHTTPRequestHandler):
    """Files, with a tag for each when ``tags`` is on, and no HEAD when ``head`` is off."""
    tags, head, asked, turn = False, True, [], None
    documents = []
    slow, meta, silent, line = 0.0, 0.0, None, None     # seconds before a HEAD is answered, or a document; nothing is, until this is set; (lock, bytes a second)

    def end_headers(self):
        path = self.translate_path(self.path)
        if self.tags and os.path.isfile(path):
            st = os.stat(path)
            if self.tags == "of what is in it":
                with open(path, "rb") as fh:
                    self.send_header("ETag", f'"{hashlib.md5(fh.read()).hexdigest()}"')
                return super().end_headers()
            # two servers behind one address, each with a tag of its own, asked in turn for each file: by one count for all the requests
            # it hung on their order whether a file ever had its other tag
            of = "" if self.turn is None else f"-{next(self.turn[self.command, path]) % 2}"
            self.send_header("ETag", f'"{st.st_mtime_ns:x}-{st.st_size:x}{of}"')
        super().end_headers()

    def hold(self, seconds=0.0):
        if self.silent:
            self.silent.wait(30)
        time.sleep(seconds)

    def do_GET(self):
        document = ("/.z" in self.path or self.path.endswith("zarr.json")) and os.path.isfile(self.translate_path(self.path))
        if document:
            type(self).documents.append(self.path)
        self.hold(self.meta if document else 0.0)
        super().do_GET()

    def copyfile(self, source, outputfile):
        if not self.line:
            return super().copyfile(source, outputfile)
        lock, speed = self.line
        while piece := source.read(4096):
            with lock:
                time.sleep(len(piece) / speed)
            outputfile.write(piece)

    def do_HEAD(self):
        type(self).asked.append(self.path)
        self.hold(self.slow)
        super().do_HEAD() if self.head else self.send_error(405)

    def log_message(self, *args):
        pass


@pytest.fixture
def served(tmp_path, monkeypatch):
    for var in (remote.ENV_MODE, remote.ENV_ALLOWLIST, remote.ENV_CREDENTIALS):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(axis_marks, "KEEP_REMOTE_S", 0.0, raising=False)
    for known in ("_looks", "_looking", "_silent", "_listed", "_same", "_digest_kept"):       # of an earlier test that was given the same port
        monkeypatch.setattr(axis_marks, known, {}, raising=False)
    saved = remote.get_remote_policy()
    handler = type("Handler", (_Handler,), {"asked": [], "documents": []})
    folder = tmp_path / "served"
    folder.mkdir()
    # as many may wait for it as at an ordinary web server: with Python's own 5 a busy machine drops connections until the program gives them up
    many = type("Server", (http.server.ThreadingHTTPServer,), {"request_queue_size": 512})
    server = many(("127.0.0.1", 0), functools.partial(handler, directory=str(folder)))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app = create_app({"TESTING": True, "host": "127.0.0.1", "log_file": str(tmp_path / "server.log")})
    yield folder / "d.zarr", f"http://127.0.0.1:{server.server_port}/d.zarr", app.test_client(), handler
    server.shutdown()
    server.server_close()
    remote._policy = saved


def opened(client, url):
    """What a page keeps of an opening: the mark, and the names of the cells."""
    for again in range(5):
        said = client.get("/api/v1/data/subset", query_string={"dataset_path": url})
        if said.status_code != 503 or (said.get_json() or {}).get("reason") != "cells_compared":     # that one the page asks again by itself (cells-mark.js)
            break
    print("ASKED AGAIN", again)
    assert said.status_code == 200, said.get_json()
    names = client.get("/api/v1/data/obs", query_string={"dataset_path": url, "columns": "_index"})
    assert names.status_code == 200, names.get_json()
    return said.get_json().get("mark"), list(names.get_json()["data"]["_index"])


def depth(client, url, mark):
    return client.get("/api/v1/data/obs", query_string={"dataset_path": url, "columns": "depth", **({"mark": mark} if mark else {})})


def right(names, reply, by_name):
    assert reply.status_code == 200, reply.get_json()
    return dict(zip(names, reply.get_json()["data"]["depth"])) == by_name


FORMS = [(2, True), (2, False)] + ([(3, True), (3, False)] if V3 else [])


@pytest.mark.parametrize("says", ["times", "tags", "no HEAD"])
@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_the_page_is_told_of_other_cells(served, fmt, consolidated, says):
    path, url, client, handler = served
    handler.tags, handler.head = says == "tags", says != "no HEAD"
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    mark, names = opened(client, url)
    assert right(names, depth(client, url, mark), DEPTH)
    write(path, OTHERS, [DEPTH_NEW[c] for c in OTHERS], fmt, consolidated, 1_700_000_100)
    reply = depth(client, url, mark)
    assert reply.status_code == 409 and reply.get_json()["error"] == "The dataset has changed. Refresh it."
    gene = client.get("/api/v1/data/X", query_string={"dataset_path": url, "cols": "1", **({"mark": mark} if mark else {})})
    assert gene.status_code == 409


@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_a_page_loaded_again_shows_the_new_file(served, fmt, consolidated):
    path, url, client, _ = served
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    mark, names = opened(client, url)
    assert right(names, depth(client, url, mark), DEPTH)
    write(path, OTHERS, [DEPTH_NEW[c] for c in OTHERS], fmt, consolidated, 1_700_000_100)
    mark, names = opened(client, url)
    assert names == OTHERS
    assert right(names, depth(client, url, mark), DEPTH_NEW)


@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_one_opened_long_before_the_first_look_is_opened_anew(served, fmt, consolidated):
    """A command or a listing opened it, nobody read it since; then it was written anew, and a page opens it."""
    from annzarro.core import get_reader
    path, url, client, _ = served
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    get_reader(url)._get_remote_root(url)["obs/_index"][:]
    write(path, OTHERS, [DEPTH_NEW[c] for c in OTHERS], fmt, consolidated, 1_700_000_100)
    mark, names = opened(client, url)
    assert names == OTHERS and right(names, depth(client, url, mark), DEPTH_NEW)


@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_a_dataset_that_stays_as_it_is_goes_on(served, fmt, consolidated):
    path, url, client, _ = served
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    mark, names = opened(client, url)
    for _ in range(3):
        assert right(names, depth(client, url, mark), DEPTH)
    assert opened(client, url) == (mark, names)


def test_a_store_that_cannot_be_asked_for_a_moment_is_asked_again(served, monkeypatch):
    path, url, client, _ = served
    write(path, CELLS, [DEPTH[c] for c in CELLS], 2, True, 1_700_000_000)
    mark, names = opened(client, url)

    def silent(*_):
        raise TimeoutError("no answer")
    with monkeypatch.context() as patch:
        patch.setattr(remote, "file_marks", silent)
        assert right(names, depth(client, url, mark), DEPTH), "what it holds is read as ever"
    assert right(names, depth(client, url, mark), DEPTH)


def test_with_the_watch_off_nothing_more_is_asked(served, monkeypatch):
    path, url, client, handler = served
    write(path, CELLS, [DEPTH[c] for c in CELLS], 2, True, 1_700_000_000)
    monkeypatch.setattr(axis_marks, "_enabled", False)
    _, names = opened(client, url)
    assert right(names, depth(client, url, None), DEPTH)
    assert handler.asked == []


@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_a_server_that_gives_two_tags_in_turn_stops_nobody_for_good(served, fmt, consolidated):
    """The file is never written: a page is told of a change once at most, and after its Refresh never again."""
    path, url, client, handler = served
    handler.tags, handler.turn = True, collections.defaultdict(itertools.count)
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    asked = []

    def ask_as_the_page_does(ask):
        """"Being compared" is asked again by itself (static/js/utils/cells-mark.js); nobody is told of it."""
        while (reply := ask()).status_code == 503 and reply.get_json()["reason"] == "cells_compared" and len(asked) < 5:
            asked.append(reply)
        return reply

    told = 0
    ask_as_the_page_does(lambda: client.get("/api/v1/data/subset", query_string={"dataset_path": url}))
    mark, names = opened(client, url)
    for _ in range(12):
        reply = depth(client, url, mark)
        if reply.status_code == 409:
            told += 1
            mark, names = opened(client, url)
        else:
            assert right(names, reply, DEPTH)
    assert told <= 1
    kept = freshness.generation(url)
    assert right(names, depth(client, url, mark), DEPTH) and freshness.generation(url) == kept, "nothing kept of it is dropped any more"


@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_a_refresh_reads_the_new_file_where_no_change_is_seen_any_more(served, fmt, consolidated):
    """Behind an address whose tags say nothing the page is not told; the user who presses Refresh has the new file, each time."""
    path, url, client, handler = served
    client.application.config["refresh_min_interval_s"] = 0       # two in a row: a server reads again for a Refresh every ten seconds at most
    handler.tags, handler.turn = True, collections.defaultdict(itertools.count)
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    for _ in range(6):
        client.get("/api/v1/data/subset", query_string={"dataset_path": url})
    mark, names = opened(client, url)
    assert axis_marks._listed[url] is None, "the case: it is watched no more"
    for n, (cells, by_name) in enumerate([(OTHERS, DEPTH_NEW), (CELLS, DEPTH)]):
        write(path, cells, [by_name[c] for c in cells], fmt, consolidated, 1_700_000_100 + n)
        assert depth(client, url, mark).status_code == 200, "the case: nobody is told"
        csrf = client.get("/api/v1/auth/me").get_json().get("csrf")
        said = client.post("/api/v1/data/refresh", query_string={"dataset_path": url}, headers={"X-AnnZarro-CSRF": csrf or ""})
        assert said.status_code == 200, said.get_json()
        mark, names = opened(client, url)
        assert names == cells and right(names, depth(client, url, mark), by_name)


@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_a_file_put_back_as_it_was_is_watched_as_before(served, fmt, consolidated):
    """From a backup: where a tag is made of what is in a file, the one of before comes back."""
    path, url, client, handler = served
    handler.tags = "of what is in it"
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    mark, names = opened(client, url)
    third = CELLS[5:] + CELLS[:5]
    for turn, cells in enumerate((OTHERS, CELLS, third, CELLS, OTHERS)):
        assert right(names, depth(client, url, mark), DEPTH)
        write(path, cells, [DEPTH[c] for c in cells], fmt, consolidated, 1_700_000_100 + turn)
        assert depth(client, url, mark).status_code == 409, f"write {turn + 1} is told"
        mark, names = opened(client, url)


@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_a_look_that_is_refused_once_is_no_change(served, monkeypatch, fmt, consolidated):
    path, url, client, _ = served
    look, refused = remote.file_marks, []
    monkeypatch.setattr(remote, "file_marks", lambda url, keys: [None if any(part in key for part in refused) else mark for key, mark in zip(keys, look(url, keys))])
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    mark, names = opened(client, url)
    kept = freshness.generation(url)
    for refuses in ((".z", "zarr.json"), (), ("_index",), ()):
        refused[:] = refuses
        assert right(names, depth(client, url, mark), DEPTH) and freshness.generation(url) == kept
    write(path, OTHERS, [DEPTH_NEW[c] for c in OTHERS], fmt, consolidated, 1_700_000_100)
    assert depth(client, url, mark).status_code == 409, "a real change is told as before"


@pytest.fixture
def looks(monkeypatch):
    """The seconds of each question what the files are known by."""
    look, took = getattr(remote, "file_marks", None), []

    def counted(*asked):
        began = time.monotonic()
        try:
            return look(*asked)
        finally:
            took.append(round(time.monotonic() - began, 1))
    monkeypatch.setattr(remote, "file_marks", counted, raising=False)
    return took


def _bounds(monkeypatch, wait, keep=5.0):
    monkeypatch.setattr(remote, "MARKS_WAIT_S", wait, raising=False)
    monkeypatch.setattr(axis_marks, "KEEP_REMOTE_S", keep, raising=False)


@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_an_opening_asks_for_the_files_of_its_format_and_once_for_each_read(served, monkeypatch, fmt, consolidated):
    """Every question is a way there and back: one for a file that the store does not have is two."""
    path, url, client, handler = served
    _bounds(monkeypatch, 3.0)
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    real, asked = remote.file_marks, []
    monkeypatch.setattr(remote, "file_marks", lambda at, keys: asked.append(list(keys)) or real(at, keys))
    assert client.get("/api/v1/data/fingerprint", query_string={"dataset_path": url, "wait": "0"}).status_code in (200, 202)
    mark, names = opened(client, url)
    assert right(names, depth(client, url, mark), DEPTH)
    print("ASKED", len(asked), asked[0])
    assert {key for keys in asked for key in keys if key.startswith((".z", "zarr"))} == ({"zarr.json"} if fmt == 3 else {".zmetadata", ".zattrs"})
    assert len(asked) == 3, "before anything is read, at the end of the opening, and behind the column"


@pytest.mark.parametrize("fmt,consolidated", FORMS)
@pytest.mark.parametrize("when", ["before the opening", "after the names of the cells"])
def test_one_written_anew_within_the_time_a_look_is_kept_is_told(served, monkeypatch, fmt, consolidated, when):
    """The look behind the read is never the kept one, and is held against the mark that the opening began with."""
    path, url, client, handler = served
    _bounds(monkeypatch, 3.0)
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    assert client.get("/api/v1/data/fingerprint", query_string={"dataset_path": url, "wait": "0"}).status_code in (200, 202)
    if when.startswith("after"):
        mark, names = opened(client, url)
    write(path, CELLS[::-1], [DEPTH_NEW[c] for c in CELLS[::-1]], fmt, consolidated, 1_700_000_500)
    if when.startswith("after"):
        with pytest.raises(axis_marks.CellsChanged):        # a stream: it ends before its last piece, and no page takes it
            client.get("/api/v1/data/genes", query_string={"dataset_path": url, "mark": mark}).get_data()
        assert client.get("/api/v1/data/genes", query_string={"dataset_path": url, "mark": mark}).status_code == 409, "and from then on it is said"
        return
    said = client.get("/api/v1/data/subset", query_string={"dataset_path": url})
    assert said.status_code == 503 and said.get_json()["reason"] == "cells_compared", "asked again by the page itself"
    mark, names = opened(client, url)
    assert names == CELLS[::-1] and right(names, depth(client, url, mark), DEPTH_NEW)


def _choice(n):
    return json.dumps({"n": n, "seed": 0, "where": None})


@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_only_a_reply_that_something_was_read_for_asks_once_more_at_its_end(served, monkeypatch, fmt, consolidated):
    """Other cells of a dataset whose values are in memory: no question goes to the network, but for the look that is kept."""
    path, url, client, handler = served
    _bounds(monkeypatch, 3.0, keep=600.0)
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    asked, read, file_marks, do_get = [], [], remote.file_marks, handler.do_GET
    monkeypatch.setattr(remote, "file_marks", lambda at, keys: asked.append(at) or file_marks(at, keys))
    monkeypatch.setattr(handler, "do_GET", lambda self: read.append(self.path) or do_get(self))
    mark, names = opened(client, url)
    assert right(names, depth(client, url, mark), DEPTH)
    counts = []
    for n in (30, 20, 10):
        for where, more in (("subset", {}), ("cells", {}), ("obs", {"columns": "depth"})):
            asked.clear(), read.clear()
            reply = client.get(f"/api/v1/data/{where}", query_string={"dataset_path": url, "subset": _choice(n), "mark": mark.split(".")[0] + ".", **more})
            assert reply.status_code == 200 and reply.get_data()
            counts.append((where, len(read), len(asked)))
    print("COUNTS", counts)
    assert all(looks == bool(reads) for _, reads, looks in counts)
    if consolidated and V3:     # without a listing its descriptions are read for each request; zarr 2 reads the pieces of a column each time
        assert not any(looks for _, _, looks in counts[-3:]), "by then everything is in memory"


@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_what_another_request_has_just_read_from_a_new_file_is_not_handed_on(served, monkeypatch, fmt, consolidated):
    path, url, client, handler = served
    _bounds(monkeypatch, 3.0, keep=600.0)
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    mark, names = opened(client, url)
    axis_marks.names(url, float("inf"))         # a look with nothing read behind it
    write(path, CELLS[::-1], [DEPTH_NEW[c] for c in CELLS[::-1]], fmt, consolidated, 1_700_000_500)
    at_its_end, go, real = threading.Event(), threading.Event(), remote.file_marks
    monkeypatch.setattr(remote, "file_marks", lambda at, keys: at_its_end.set() or go.wait(20) and real(at, keys))
    ask = lambda: client.application.test_client().get("/api/v1/data/obs", query_string={"dataset_path": url, "columns": "depth", "mark": mark}).status_code       # noqa: E731
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(ask)
        assert at_its_end.wait(20), "the first has read, and looks once more"
        second = pool.submit(ask)
        done, _ = wait([second], timeout=1.5)
        go.set()
        assert not done and [first.result(30), second.result(30)] == [409, 409]


@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_a_read_that_was_out_as_the_look_began_counts(served, monkeypatch, fmt, consolidated):
    path, url, client, handler = served
    _bounds(monkeypatch, 3.0, keep=600.0)
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    mark, names = opened(client, url)
    out, go, do_get = threading.Event(), threading.Event(), handler.do_GET

    def held(self):
        if "/obs/depth/" in self.path:
            out.set(), go.wait(20)
        do_get(self)
    monkeypatch.setattr(handler, "do_GET", held)
    with ThreadPoolExecutor(1) as pool:
        reply = pool.submit(lambda: client.get("/api/v1/data/obs", query_string={"dataset_path": url, "columns": "depth", "mark": mark}).status_code)
        assert out.wait(20)
        axis_marks.names(url, float("inf"))     # the files are still the old ones
        write(path, CELLS[::-1], [DEPTH_NEW[c] for c in CELLS[::-1]], fmt, consolidated, 1_700_000_500)
        go.set()
        assert reply.result(30) == 409


def test_every_read_counts_also_one_that_is_out_or_failed():
    began = time.monotonic()
    with remote.counted():
        assert remote.read_since(time.monotonic() + 1), "still out"
    assert remote.read_since(began) and not remote.read_since(time.monotonic() + 1)
    began = time.monotonic()
    with pytest.raises(OSError), remote.counted():
        raise OSError
    assert remote.read_since(began), "failed"
    for left in (lambda: name_repeats._kept("nothing.json", ""), lambda: fingerprint._load_persisted("https://count.example/d.zarr", "")):
        began = time.monotonic()
        assert left() is None and remote.read_since(began), "what another process left on the disk may be of a new file"


@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_what_a_request_read_whose_caller_went_away_is_not_handed_on(served, monkeypatch, fmt, consolidated):
    """Read from the new file, kept in memory, and never held against the files."""
    path, url, client, handler = served
    _bounds(monkeypatch, 3.0, keep=600.0)
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    mark, names = opened(client, url)
    axis_marks.names(url, float("inf"))
    write(path, CELLS[::-1], [DEPTH_NEW[c] for c in CELLS[::-1]], fmt, consolidated, 1_700_000_500)
    ask = lambda: client.get("/api/v1/data/obs", query_string={"dataset_path": url, "columns": "depth", "mark": mark}).status_code       # noqa: E731
    with monkeypatch.context() as gone:
        gone.setattr(axis_marks.Asked, "still", lambda self, ending=False: True)
        gone.setattr(axis_marks.Asked, "unmoved", lambda self: True)
        assert ask() == 200
    assert ask() == 409


def _spent(ask, times):
    began = time.monotonic()
    replies = [ask() for _ in range(times)]
    return replies, round(time.monotonic() - began, 1)


def test_an_address_slow_to_say_what_its_files_are_is_read_as_ever(served, monkeypatch, looks):
    path, url, client, handler = served
    write(path, CELLS, [DEPTH[c] for c in CELLS], 2, True, 1_700_000_000)
    mark, names = opened(client, url)
    _bounds(monkeypatch, 0.5)
    handler.slow = 1.5
    looks.clear()
    replies, took = _spent(lambda: depth(client, url, mark), 4)
    print("LOOKS", looks, "TOOK", took, [r.status_code for r in replies])
    assert all(right(names, reply, DEPTH) for reply in replies)
    assert len(looks) == 1 and took < 3, "waited for once, and no longer than its bound"


def test_an_address_that_goes_silent_is_waited_for_once(served, monkeypatch, looks):
    path, url, client, handler = served
    write(path, CELLS, [DEPTH[c] for c in CELLS], 2, True, 1_700_000_000)
    remote._policy = dataclasses.replace(remote.get_remote_policy(), read_timeout=1.0, request_timeout=20.0)
    mark, names = opened(client, url)
    assert right(names, depth(client, url, mark), DEPTH)
    _bounds(monkeypatch, 0.5)
    axis_marks._looks[url, None] = (time.monotonic() - 10, axis_marks._looks[url, None][1])        # the last look is no longer good
    looks.clear()
    handler.silent = threading.Event()
    try:
        replies, took = _spent(lambda: depth(client, url, mark), 3)
        there = [reply.status_code for reply in replies]
        gene = client.get("/api/v1/data/X", query_string={"dataset_path": url, "cols": "1", "mark": mark})
    finally:
        handler.silent.set()
    print("LOOKS", looks, "TOOK", took, there, gene.status_code, gene.get_json())
    assert all(right(names, reply, DEPTH) for reply in replies), "what the server has is given"
    assert len(looks) == 1 and took < 3
    assert gene.status_code >= 500 and "changed" not in str(gene.get_json()) and "anew" not in str(gene.get_json()), "the read's own words"


@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_an_address_far_away_tells_a_change_at_the_next_question(served, monkeypatch, looks, fmt, consolidated):
    """Every answer takes a third of the time it may: the several questions about a file that is another are bounded each, not together."""
    path, url, client, handler = served
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    mark, names = opened(client, url)
    _bounds(monkeypatch, 3.0, keep=0.0)
    handler.slow = 1.0
    assert right(names, depth(client, url, mark), DEPTH)
    write(path, OTHERS, [DEPTH_NEW[c] for c in OTHERS], fmt, consolidated, 1_700_000_100)
    looks.clear()
    reply = depth(client, url, mark)
    print("LOOKS", looks, reply.status_code)
    assert reply.status_code == 409


@pytest.mark.parametrize("by", ["a refresh", "a new generation"])
@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_a_store_whose_documents_come_slowly_is_opened_in_the_reads_own_time(served, monkeypatch, looks, fmt, consolidated, by):
    """The question is broken off as it opens the store the server has let go; the read behind it opens it, once and whole."""
    path, url, client, handler = served
    client.application.config["refresh_min_interval_s"] = 0
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    mark, names = opened(client, url)
    _bounds(monkeypatch, 0.2, keep=0.0)
    handler.meta = 0.4
    if by == "a refresh":
        csrf = client.get("/api/v1/auth/me").get_json().get("csrf")
        assert client.post("/api/v1/data/refresh", query_string={"dataset_path": url}, headers={"X-AnnZarro-CSRF": csrf or ""}).status_code == 200
    else:
        freshness.bump(url, reason="refresh")
    looks.clear()
    handler.documents.clear()
    replies, first = _spent(lambda: depth(client, url, mark), 1)
    opening = len(handler.documents)
    more, took = _spent(lambda: depth(client, url, mark), 3)
    print("LOOKS", looks, "FIRST", first, "THEN", took, "DOCUMENTS", opening, len(handler.documents))
    assert all(right(names, reply, DEPTH) for reply in replies + more)
    later = handler.documents[opening:]
    assert opening and (not later if V3 or consolidated else {name.split("d.zarr/")[1] for name in later} <= {"obs/.zgroup"}), f"it is open from then on: {later}"      # zarr 2 asks for the group again
    handler.meta = 0.0
    _bounds(monkeypatch, 3.0, keep=0.0)             # a busy machine answers nothing within the short one
    write(path, OTHERS, [DEPTH_NEW[c] for c in OTHERS], fmt, consolidated, 1_700_000_100)
    assert depth(client, url, mark).status_code == 409, "and watched again"


@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_a_store_written_anew_while_it_did_not_say_so_is_told_at_its_next_answer(served, monkeypatch, fmt, consolidated):
    path, url, client, handler = served
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    mark, names = opened(client, url)
    kept = freshness.generation(url)
    _bounds(monkeypatch, 0.3, keep=0.0)
    handler.slow = 1.0
    write(path, OTHERS, [DEPTH_NEW[c] for c in OTHERS], fmt, consolidated, 1_700_000_100)
    assert depth(client, url, mark).status_code == 200 and freshness.generation(url) == kept, "the case: nobody can tell yet"
    again, _ = opened(client, url)
    assert again == mark, "a page opened meanwhile has the last mark there was"
    handler.slow = 0.0
    monkeypatch.setattr(remote, "MARKS_WAIT_S", 3.0, raising=False)
    assert [depth(client, url, one).status_code for one in (mark, again)] == [409, 409]
    mark, names = opened(client, url)
    assert names == OTHERS and right(names, depth(client, url, mark), DEPTH_NEW)


def test_a_store_that_never_says_what_its_files_are_is_not_asked_each_time(served, monkeypatch, looks):
    path, url, client, _ = served
    look = remote.file_marks
    monkeypatch.setattr(remote, "file_marks", lambda url, keys: [None for _ in look(url, keys)])
    write(path, CELLS, [DEPTH[c] for c in CELLS], 2, True, 1_700_000_000)
    mark, names = opened(client, url)
    _bounds(monkeypatch, 3.0)
    looks.clear()
    assert all(right(names, depth(client, url, mark), DEPTH) for _ in range(5))
    assert len(looks) <= 1


def test_a_narrow_line_brings_everything_that_is_asked_for_at_once(served, monkeypatch, looks):
    """Three large reads take all of it: the questions between them wait too, and stop none."""
    path, url, client, handler = served
    write(path, CELLS, [DEPTH[c] for c in CELLS], 2, True, 1_700_000_000)
    large = zarr.open_group(str(path), mode="r+").create_group("obsm")
    large.attrs.update({"encoding-type": "dict", "encoding-version": "0.1.0"})
    for name in "abc":
        _array(large, name, np.random.default_rng(1).random((N, 400)))
    zarr.consolidate_metadata(str(path))
    mark, names = opened(client, url)
    _bounds(monkeypatch, 0.5)
    looks.clear()
    handler.slow, handler.line = 0.2, (threading.Lock(), 150_000)
    replies = {}

    def read(name):
        with client.application.test_client() as own:
            replies[name] = own.get(f"/api/v1/data/obsm/{name}", query_string={"dataset_path": url, "mark": mark})
    began, readers = time.monotonic(), [threading.Thread(target=read, args=(name,)) for name in "abc"]
    for reader in readers:
        reader.start()
    for reader in readers:
        reader.join()
    print("LOOKS", looks, "TOOK", round(time.monotonic() - began, 1), {name: reply.status_code for name, reply in replies.items()})
    assert [replies[name].status_code for name in "abc"] == [200] * 3
    assert sum(looks) < 2, "no wait that adds up from plot to plot"


@pytest.mark.parametrize("fmt,consolidated", FORMS)
def test_a_refresh_reads_values_written_under_the_same_names(served, fmt, consolidated):
    """Nothing shows such a write, and what was read of the store is kept: until a Refresh."""
    path, url, client, _ = served
    client.application.config["refresh_min_interval_s"] = 0
    write(path, CELLS, [DEPTH[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    mark, names = opened(client, url)
    assert right(names, depth(client, url, mark), DEPTH)
    write(path, CELLS, [DEPTH_NEW[c] for c in CELLS], fmt, consolidated, 1_700_000_000)
    assert right(names, depth(client, url, mark), DEPTH), "the case: what was read before is kept"
    csrf = client.get("/api/v1/auth/me").get_json().get("csrf")
    said = client.post("/api/v1/data/refresh", query_string={"dataset_path": url}, headers={"X-AnnZarro-CSRF": csrf or ""})
    assert said.status_code == 200, said.get_json()
    mark, names = opened(client, url)
    assert right(names, depth(client, url, mark), DEPTH_NEW)

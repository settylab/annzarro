"""A data read stops when its client has gone, and never when it is still there.

No timing: the reader is gated by events. The request blocks while it reads block ``HOLD`` of the
stored indices, the client closes its socket, the test waits until the server has seen the close
(a state, not a delay), and releases the block. The read must stop at the next checkpoint: block
``HOLD`` was its last. ``cancel.PROBE_INTERVAL_S`` is 0 so that the rate limit of the probe does
not decide how many blocks run on.

Servers: waitress (``annzarro start``) is run for real, with the request lookahead server.py gives
it; gunicorn's gthread worker and werkzeug hand the app their client socket in the WSGI
environment, which is given here through a socket pair.
"""
import http.client
import os
import shutil
import socket
import threading

import numpy as np
import pytest
import scipy.sparse as sp
import zarr

from annzarro.core import cancel, read_guard, zarr_reader
from annzarro.core.zarr_reader import ZarrReader
from annzarro.server import client_gone, server as server_module
from annzarro.server.core import create_app
from annzarro.tests import zarr_compat

HOLD = 3          # the block of indices the request is held in
WAIT = 30         # seconds a test waits for a state before it fails; never a measured delay


@pytest.fixture(autouse=True)
def _every_checkpoint_asks(monkeypatch):
    monkeypatch.setattr(cancel, "PROBE_INTERVAL_S", 0)
    monkeypatch.setattr(ZarrReader, "_SCAN_BLOCK", 7, raising=False)    # one chunk (7 entries) a block


def _write_group(parent, name, mat, encoding):
    g = parent.create_group(name)
    g.attrs["encoding-type"] = encoding
    g.attrs["encoding-version"] = "0.1.0"
    g.attrs["shape"] = list(mat.shape)
    for comp in ("data", "indices", "indptr"):
        arr = getattr(mat, comp)
        zarr_compat.write_array(g, comp, arr, chunks=(7,))


@pytest.fixture
def store(tmp_path):
    """A CSC X of 60 cells x 20 genes: one cell's row is a scan of every stored entry, block by block."""
    rng = np.random.default_rng(1)
    dense = rng.random((60, 20)).astype(np.float32)
    dense[dense < 0.5] = 0.0
    (tmp_path / "data").mkdir()
    path = str(tmp_path / "data" / "t.zarr")
    _write_group(zarr_compat.open_group(path), "X", sp.csc_matrix(dense), "csc_matrix")
    n_blocks = -(-int(np.count_nonzero(dense)) // 7)
    assert n_blocks > HOLD + 5
    zarr_reader.clear_cache()
    yield path, dense, n_blocks
    zarr_reader.clear_cache()


class Gate:
    """Counts the reads of the stored indices; the HOLD-th blocks until released."""

    def __init__(self, monkeypatch):
        self.reads = 0
        self.reached = threading.Event()
        self.release = threading.Event()
        real = zarr.Array.__getitem__
        gate = self

        def gated(array, sel):
            if array.basename == "indices":
                gate.reads += 1
                if gate.reads == HOLD:
                    gate.reached.set()
                    assert gate.release.wait(WAIT), "the test never released the read"
            return real(array, sel)
        monkeypatch.setattr(zarr.Array, "__getitem__", gated)

    def wait_reached(self):
        assert self.reached.wait(WAIT), "the request never reached the held block"


def _app(tmp_path, **config):
    return create_app({"TESTING": True, "data_dir": str(tmp_path / "data"), "log_file": str(tmp_path / "a.log"),
                       "user_file": str(tmp_path / "u.json"), **config})


def _url(path, row=3):
    return f"/api/v1/data/X?dataset_path={path}&rows={row}"


def _finished_event(app):
    done = threading.Event()
    app.teardown_request(lambda exc: done.set())
    return done


# -- waitress, for real ---------------------------------------------------------------------------------------------

class Waitress:
    def __init__(self, app, lookahead=1):
        waitress = pytest.importorskip("waitress")
        self.server = waitress.create_server(app, host="127.0.0.1", port=0, threads=4,
                                             channel_request_lookahead=lookahead)
        threading.Thread(target=self.server.run, daemon=True).start()
        self.port = self.server.effective_port

    def connect(self):
        return socket.create_connection(("127.0.0.1", self.port), timeout=WAIT)

    def channel(self):
        """The one open connection, as waitress sees it."""
        for _ in range(int(WAIT * 1000)):
            channels = list(self.server.active_channels.values())
            if channels:
                return channels[0]
            threading.Event().wait(0.001)
        raise AssertionError("waitress has no connection")

    def close(self):
        self.server.close()


def _until(condition, what):
    for _ in range(int(WAIT * 1000)):
        if condition():
            return
        threading.Event().wait(0.001)
    raise AssertionError(f"never became true: {what}")


def _request(path, row=3):
    return (f"GET {_url(path, row)} HTTP/1.1\r\nHost: localhost\r\n\r\n").encode()


@pytest.fixture
def waitress_server(request):
    servers = []

    def start(app, lookahead=1):
        servers.append(Waitress(app, lookahead))
        return servers[-1]
    yield start
    for s in servers:
        s.close()


# pytest's thread-exception hook reports waitress' own noise when a test closes the server under its loop
pytestmark = pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")


def test_waitress_a_read_whose_client_closed_stops_at_the_next_checkpoint(tmp_path, store, monkeypatch, waitress_server):
    path, dense, n_blocks = store
    gate = Gate(monkeypatch)
    app = _app(tmp_path)
    done = _finished_event(app)
    server = waitress_server(app)
    client = server.connect()
    client.sendall(_request(path))
    gate.wait_reached()
    channel = server.channel()
    client.close()
    _until(lambda: not channel.connected, "waitress has seen the close")
    gate.release.set()
    assert done.wait(WAIT)
    assert gate.reads == HOLD < n_blocks
    assert read_guard.in_flight_bytes() == 0


def test_an_abandoned_read_leaves_nothing_behind_and_the_next_read_is_whole(tmp_path, store, monkeypatch, waitress_server):
    path, dense, n_blocks = store
    gate = Gate(monkeypatch)
    app = _app(tmp_path)
    done = _finished_event(app)
    server = waitress_server(app)
    client = server.connect()
    client.sendall(_request(path))
    gate.wait_reached()
    channel = server.channel()
    client.close()
    _until(lambda: not channel.connected, "waitress has seen the close")
    gate.release.set()
    assert done.wait(WAIT)
    reads_of_the_abandoned = gate.reads
    done.clear()
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=WAIT)
    conn.request("GET", _url(path))
    reply = conn.getresponse()
    body = reply.read()
    conn.close()
    assert reply.status == 200, body
    assert gate.reads - reads_of_the_abandoned == n_blocks     # every block, nothing served from a half-made entry
    assert np.allclose(np.asarray(__import__("json").loads(body)["data"])[0], dense[3])


def test_waitress_a_live_client_is_never_cancelled(tmp_path, store, monkeypatch, waitress_server):
    path, dense, n_blocks = store
    gate = Gate(monkeypatch)
    app = _app(tmp_path)
    server = waitress_server(app)
    client = server.connect()
    client.sendall(_request(path))
    gate.wait_reached()
    gate.release.set()
    reply = client.makefile("rb").read(12)
    client.close()
    assert reply.startswith(b"HTTP/1.1 200")
    assert gate.reads == n_blocks


def test_waitress_keep_alive_with_a_pipelined_next_request_is_not_a_departure(tmp_path, store, monkeypatch,
                                                                              waitress_server):
    """The browser sends its next request on the same connection while the first is read: both are answered."""
    path, dense, n_blocks = store
    gate = Gate(monkeypatch)
    app = _app(tmp_path)
    server = waitress_server(app)
    client = server.connect()
    client.sendall(_request(path, 3) + _request(path, 4))
    gate.wait_reached()
    channel = server.channel()
    _until(lambda: len(channel.requests) == 2, "the second request is queued behind the first")
    assert channel.connected
    gate.release.set()
    reader = client.makefile("rb")
    statuses = []
    for _ in range(2):
        statuses.append(reader.readline().split()[1])
        length = 0
        while True:
            line = reader.readline()
            if line.lower().startswith(b"content-length"):
                length = int(line.split(b":")[1])
            if line in (b"\r\n", b""):
                break
        reader.read(length)
    client.close()
    assert statuses == [b"200", b"200"]
    assert gate.reads == 2 * n_blocks


def test_waitress_the_kill_switch_restores_the_old_behaviour(tmp_path, store, monkeypatch, waitress_server):
    path, dense, n_blocks = store
    gate = Gate(monkeypatch)
    app = _app(tmp_path, abandon_on_disconnect=False)
    done = _finished_event(app)
    server = waitress_server(app)       # the lookahead is on, so the server does know that the client left
    client = server.connect()
    client.sendall(_request(path))
    gate.wait_reached()
    channel = server.channel()
    client.close()
    _until(lambda: not channel.connected, "waitress has seen the close")
    gate.release.set()
    assert done.wait(WAIT)
    assert gate.reads == n_blocks      # read to the end


@pytest.mark.parametrize("on, expected", [(True, {"channel_request_lookahead": 1}), (False, {})])
def test_waitress_is_served_with_a_lookahead_only_while_the_switch_is_on(on, expected):
    from unittest.mock import patch
    with patch("waitress.serve") as serve:
        server_module._serve_with_waitress(object(), "127.0.0.1", 0, detect_disconnect=on)
    got = {k: v for k, v in serve.call_args.kwargs.items() if k == "channel_request_lookahead"}
    assert got == expected


# -- gunicorn gthread and werkzeug: the client socket in the environment ------------------------------------------------

@pytest.fixture
def pair():
    server_side, client_side = socket.socketpair()
    yield server_side, client_side
    for s in (server_side, client_side):
        s.close()


def _get_in_thread(client, url, environ, out):
    def run():
        out["resp"] = client.get(url, environ_overrides=environ)
    thread = threading.Thread(target=run)
    thread.start()
    return thread


@pytest.mark.parametrize("key", ["gunicorn.socket", "werkzeug.socket"])
def test_socket_a_read_whose_client_closed_stops_at_the_next_checkpoint(tmp_path, store, monkeypatch, pair, key):
    path, dense, n_blocks = store
    gate = Gate(monkeypatch)
    server_side, client_side = pair
    out = {}
    thread = _get_in_thread(_app(tmp_path).test_client(), _url(path), {key: server_side}, out)
    gate.wait_reached()
    client_side.close()
    gate.release.set()
    thread.join(WAIT)
    assert gate.reads == HOLD < n_blocks
    assert out["resp"].status_code == 499 and out["resp"].get_data() == b""
    assert read_guard.in_flight_bytes() == 0


def test_socket_a_request_whose_client_left_while_it_queued_never_opens_the_store(tmp_path, store, monkeypatch, pair):
    path, dense, n_blocks = store
    gate = Gate(monkeypatch)
    opened = []
    real = ZarrReader._get_root
    monkeypatch.setattr(ZarrReader, "_get_root", lambda self, *a, **k: opened.append(1) or real(self, *a, **k))
    server_side, client_side = pair
    client_side.close()
    resp = _app(tmp_path).test_client().get(_url(path), environ_overrides={"gunicorn.socket": server_side})
    assert resp.status_code == 499
    assert opened == [] and gate.reads == 0


@pytest.mark.parametrize("pipelined", [False, True])
def test_socket_a_live_client_is_never_cancelled(tmp_path, store, monkeypatch, pair, pipelined):
    path, dense, n_blocks = store
    gate = Gate(monkeypatch)
    gate.release.set()
    server_side, client_side = pair
    if pipelined:
        client_side.sendall(_request(path, 4))         # the next request of a keep-alive connection, already there
    resp = _app(tmp_path).test_client().get(_url(path), environ_overrides={"gunicorn.socket": server_side})
    assert resp.status_code == 200
    assert gate.reads == n_blocks


def test_socket_the_kill_switch_restores_the_old_behaviour(tmp_path, store, monkeypatch, pair):
    path, dense, n_blocks = store
    gate = Gate(monkeypatch)
    gate.release.set()
    server_side, client_side = pair
    client_side.close()
    resp = _app(tmp_path, abandon_on_disconnect=False).test_client().get(
        _url(path), environ_overrides={"gunicorn.socket": server_side})
    assert resp.status_code == 200 and gate.reads == n_blocks


# -- the probes themselves ------------------------------------------------------------------------------------------

def test_the_peek_probe_on_a_real_socket_pair(pair):
    server_side, client_side = pair
    ask = client_gone.socket_probe(server_side)
    assert ask() is False                       # open, nothing sent
    client_side.sendall(b"GET /next HTTP/1.1\r\n")
    assert ask() is False                       # a pipelined request is a client that is there
    assert server_side.recv(100)               # (and the peek consumed nothing)
    client_side.close()
    assert ask() is True                        # an orderly close


def test_the_peek_probe_sees_a_reset():
    a, b = socket.socketpair()
    try:
        ask = client_gone.socket_probe(a)
        import struct
        b.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        b.close()
        assert ask() is True
    finally:
        a.close()


def test_a_socket_that_cannot_peek_is_never_taken_for_gone():
    class Tls:                                 # an SSLSocket refuses flags on recv with ValueError
        def fileno(self):
            return 0

        def recv(self, *a):
            raise ValueError("non-zero flags not allowed in calls to recv() on SSLSocket")
    import select
    real = select.select
    try:
        select.select = lambda r, w, x, t=None: (r, [], [])
        assert client_gone.socket_probe(Tls())() is False
    finally:
        select.select = real


def test_only_data_reads_are_probed(tmp_path, store, pair):
    from flask import jsonify
    from annzarro.server import access
    app = _app(tmp_path)

    @app.route("/api/v1/_elsewhere", methods=["GET", "POST"])
    @access.gate("public")
    def _elsewhere():
        return jsonify({"gone": cancel.gone()})

    @app.route("/api/v1/data/_here", methods=["GET", "POST"])
    @access.gate("public")
    def _here():
        return jsonify({"gone": cancel.gone()})
    server_side, client_side = pair
    client_side.close()
    env = {"environ_overrides": {"gunicorn.socket": server_side}}
    client = app.test_client()
    # outside /api/<v>/data/ and for a POST nothing is probed: shared work cannot be abandoned under a waiter
    assert client.get("/api/v1/_elsewhere", **env).get_json() == {"gone": False}
    assert client.post("/api/v1/data/_here", **env).get_json() == {"gone": False}
    assert client.get("/api/v1/data/_here", **env).status_code == 499


# -- the per-request reads beside the data routes: a dataset's info and its uns -------------------------------------------

@pytest.fixture
def rich(tmp_path):
    from annzarro.tests.server.rich_store import make_rich_store
    (tmp_path / "data").mkdir(exist_ok=True)
    path = make_rich_store(tmp_path / "data" / "rich.zarr")
    zarr_reader.clear_cache()
    yield path
    zarr_reader.clear_cache()


URLS = ["/api/v1/datasets/rich.zarr/info",
        "/api/v1/datasets/rich.zarr/uns/structure",
        "/api/v1/datasets/rich.zarr/uns/title",
        "/api/v1/datasets/uns/title?dataset_path=rich.zarr"]


@pytest.mark.parametrize("url", URLS)
def test_info_and_uns_a_request_whose_client_left_never_opens_the_store(tmp_path, rich, monkeypatch, pair, url):
    opened = []
    real = ZarrReader._get_root
    monkeypatch.setattr(ZarrReader, "_get_root", lambda self, *a, **k: opened.append(1) or real(self, *a, **k))
    server_side, client_side = pair
    client_side.close()
    resp = _app(tmp_path).test_client().get(url, environ_overrides={"gunicorn.socket": server_side})
    assert resp.status_code == 499 and opened == []


@pytest.mark.parametrize("url", URLS)
def test_info_and_uns_a_live_client_is_answered_and_the_kill_switch_changes_nothing_for_it(tmp_path, rich, pair, url):
    server_side, client_side = pair
    client_side.sendall(b"GET /next HTTP/1.1\r\n\r\n")     # keep-alive, the next request already sent
    for config in ({}, {"abandon_on_disconnect": False}):
        resp = _app(tmp_path, **config).test_client().get(url, environ_overrides={"gunicorn.socket": server_side})
        assert resp.status_code == 200, resp.get_data(as_text=True)


@pytest.mark.parametrize("url", URLS)
def test_info_and_uns_the_kill_switch_restores_the_old_behaviour(tmp_path, rich, pair, url):
    server_side, client_side = pair
    client_side.close()
    resp = _app(tmp_path, abandon_on_disconnect=False).test_client().get(
        url, environ_overrides={"gunicorn.socket": server_side})
    assert resp.status_code == 200


@pytest.mark.parametrize("url", ["/api/v1/datasets/info", "/api/v1/datasets/details", "/api/v1/datasets/rich.zarr",
                                 "/api/v1/datasets/lookup", "/api/v1/health"])
def test_other_routes_are_not_probed(url):
    assert not client_gone._DATA_PATH.search(url)


# -- the dataset browser's reads (listing, lookup, details, panel sets) ----------------------------------------------

class Leaver:
    """A client that can be told to have gone: what the server's probe says, set by the test."""

    def __init__(self, monkeypatch, gone=False):
        self.gone = gone
        monkeypatch.setattr(client_gone, "probe_of", lambda environ: (lambda: self.gone))


FIXTURE_STORE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "fixture_small.zarr")


def _listing_app(tmp_path, n=3):
    data = tmp_path / "data"
    data.mkdir()
    for i in range(n):
        shutil.copytree(FIXTURE_STORE, data / f"s{i}.zarr")
    return _app(tmp_path), [str(data / f"s{i}.zarr") for i in range(n)]


def _hold_probes(monkeypatch):
    """Every store open waits for the test (and fails after WAIT s so a test cannot hang)."""
    entered, release = threading.Event(), threading.Event()
    real = zarr_reader.get_basic_counts

    def held(path):
        entered.set()
        assert release.wait(WAIT), "the test never released the probe"
        return real(path)

    monkeypatch.setattr(zarr_reader, "get_basic_counts", held)
    return entered, release


def _call_in_thread(fn):
    out = {}
    worker = threading.Thread(target=lambda: out.update(reply=fn()))
    worker.start()
    return worker, out


@pytest.mark.parametrize("route", ["folder", "lookup", "datasets"])
def test_a_listing_stops_waiting_when_its_client_goes_and_the_probe_still_fills_the_cache(tmp_path, monkeypatch, route):
    from annzarro.server import listing_probes
    app, paths = _listing_app(tmp_path)
    leaver = Leaver(monkeypatch)
    entered, release = _hold_probes(monkeypatch)
    listing_probes.CACHE.clear()
    client = app.test_client()
    calls = {"folder": lambda: client.get("/api/v1/datasets/folder"),
             "datasets": lambda: client.get("/api/v1/datasets"),
             "lookup": lambda: client.post("/api/v1/datasets/lookup", json={"paths": paths})}
    worker, out = _call_in_thread(calls[route])
    try:
        assert entered.wait(WAIT)
        leaver.gone = True
        worker.join(WAIT)                 # answered while every probe is still held
        assert not worker.is_alive() and out["reply"].status_code == 499
    finally:
        release.set()
    # the probes that had started went on, and what they learned is there for the next request
    _until(lambda: all(p in listing_probes.CACHE for p in paths), "the abandoned probes filled the cache")
    listing_probes.CACHE.clear()


def test_a_queued_listing_of_a_gone_client_is_not_started(tmp_path, monkeypatch):
    app, paths = _listing_app(tmp_path)
    Leaver(monkeypatch, gone=True)
    opened = []
    monkeypatch.setattr(zarr_reader, "get_basic_counts", lambda p: opened.append(p))
    client = app.test_client()
    for reply in (client.get("/api/v1/datasets/folder"), client.get("/api/v1/datasets"),
                  client.get("/api/v1/datasets/details", query_string={"path": paths[0]}),
                  client.get("/api/v1/datasets/search", query_string={"q": "s"}),
                  client.post("/api/v1/datasets/lookup", json={"paths": paths}),
                  client.get("/api/v1/dataset/panel-sets", query_string={"dataset_path": paths[0]})):
        assert reply.status_code == 499
    assert opened == []


def test_writes_are_never_probed(tmp_path):
    app = _app(tmp_path)
    for rule in app.url_map.iter_rules():
        for method in (rule.methods or set()) & {"POST", "PUT", "PATCH", "DELETE"}:
            if rule.rule.endswith("/datasets/lookup") and method == "POST":
                continue                     # the one POST that only reads
            assert not client_gone.probed(method, rule.rule), (method, rule.rule)
    assert client_gone.probed("POST", "/api/v1/datasets/lookup")
    assert not client_gone.probed("GET", "/api/v1/datasets/text-search")      # the text search stays unprobed


def test_a_gone_client_releases_the_dataset_lock(tmp_path, monkeypatch):
    import contextlib
    from annzarro.core import dataset_panel_sets as ps
    app, paths = _listing_app(tmp_path, 1)
    leaver = Leaver(monkeypatch)
    real = ps.read_lock

    @contextlib.contextmanager
    def client_leaves_with_the_lock_held(path, state_dir=None):
        with real(path, state_dir):
            leaver.gone = True               # the wait for the lock was long: the client has gone
            yield

    monkeypatch.setattr(ps, "read_lock", client_leaves_with_the_lock_held)
    reply = app.test_client().get("/api/v1/dataset/panel-sets", query_string={"dataset_path": paths[0]})
    assert reply.status_code == 499
    leaver.gone = False
    with real(paths[0], None):               # taken again at once (the lock times out when it is still held)
        pass

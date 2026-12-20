"""A heavy job whose client has gone ends at its next batch, even when no other job waits and no frame is due.

``Job.wanted()`` is what the engines ask before each read batch (compute_stream.py). It also asks the client's probe
(core/cancel.py, server/client_gone.py). Deterministic: the probe is a flag the test flips.
"""
import socket

import pytest

from annzarro.core import cancel
from annzarro.core.gene_score import ScoreCancelled
from annzarro.server.core import create_app
from annzarro.server.routes import compute_stream as cs


@pytest.fixture(autouse=True)
def _every_ask_reaches_the_probe(monkeypatch):
    monkeypatch.setattr(cancel, "PROBE_INTERVAL_S", 0)


def _running_heavy_job():
    job = cs.Lanes().enter("heavy")
    assert job.running
    return job


def test_a_job_whose_client_has_gone_stops_at_the_next_batch_with_nobody_waiting():
    job = _running_heavy_job()
    left = [False]
    job.watch = cancel.Watch(lambda: left[0])
    assert job.wanted() is False and job.wanted() is False     # alone in the lane, client there: reads on
    left[0] = True
    with pytest.raises(ScoreCancelled):
        job.wanted()


def test_a_live_client_never_ends_a_job_and_a_job_without_a_probe_is_as_before():
    job = _running_heavy_job()
    job.watch = cancel.Watch(lambda: False)
    assert [job.wanted() for _ in range(20)] == [False] * 20
    other = _running_heavy_job()
    assert other.watch is None and other.wanted() is False


def test_the_light_lane_ends_for_a_gone_client_too():
    job = cs.Lanes().enter("light")
    job.watch = cancel.Watch(lambda: True)
    with pytest.raises(ScoreCancelled):
        job.wanted()


def _stream(app, environ):
    """respond() inside a request, as a route calls it; returns the reply and the job its work ran as."""
    seen = {}

    def work(job):
        seen["job"] = job
        yield b""

    with app.test_request_context("/api/v1/data/gene_score", method="POST", environ_overrides=environ):
        reply = cs.respond("heavy", nbytes=0, keep_bytes=0, what="a test", wait_s=1.0, admit=lambda: (lambda: None),
                           work=work, queued_frame=lambda job: {}, mimetype="application/x-ndjson",
                           lanes=cs.Lanes(), ledger=cs.Ledger())
        b"".join(reply.response)
    return seen["job"]


def test_respond_gives_the_job_the_probe_of_the_requests_server(tmp_path):
    app = create_app({"TESTING": True, "data_dir": str(tmp_path), "log_file": str(tmp_path / "a.log"),
                      "user_file": str(tmp_path / "u.json")})
    server_side, client_side = socket.socketpair()
    try:
        job = _stream(app, {"gunicorn.socket": server_side})
        assert job.wanted() is False                        # the client is there
        client_side.close()
        with pytest.raises(ScoreCancelled):
            job.wanted()                                    # the probe was kept for the stream, after the view returned
    finally:
        server_side.close()
    assert _stream(app, {}).watch is None                   # a server that cannot tell: unprobed


def test_the_kill_switch_gives_the_job_no_probe(tmp_path):
    app = create_app({"TESTING": True, "data_dir": str(tmp_path), "log_file": str(tmp_path / "a.log"),
                      "user_file": str(tmp_path / "u.json"), "abandon_on_disconnect": False})
    server_side, client_side = socket.socketpair()
    try:
        client_side.close()
        job = _stream(app, {"gunicorn.socket": server_side})
        assert job.watch is None and job.wanted() is False
    finally:
        server_side.close()


# -- a claim that connected requests wait for is not abandoned under them -----------------------------------------------

def _claim():
    from annzarro.core import group_cache as gc
    cache = gc.GroupCache(budget=lambda: 1 << 30)
    key = gc.Key("d", "fp", "k", 10)
    claim = cache.begin(key, prompt=True)
    assert isinstance(claim, gc.Claim)
    return cache, key, claim


def test_a_claim_is_awaited_while_a_connected_or_unprobed_request_waits_for_it():
    cache, key, claim = _claim()
    assert claim.awaited() is False                           # nobody waits
    gone, there = [True], [False]
    detach_gone = cache.begin(key, prompt=True).attach(cancel.Watch(lambda: gone[0]))
    assert claim.awaited() is False                           # the only waiter has left
    detach_there = cache.begin(key, prompt=True).attach(cancel.Watch(lambda: there[0]))
    assert claim.awaited() is True
    detach_there()
    detach_unprobed = cache.begin(key, prompt=True).attach(None)
    assert claim.awaited() is True                            # a waiter that cannot be probed counts as connected
    detach_unprobed()
    detach_gone()
    assert claim.awaited() is False
    detach_there()                                            # detaching twice is harmless


def test_a_filled_claim_is_awaited_by_nobody():
    cache, key, claim = _claim()
    cache.begin(key, prompt=True).attach(cancel.Watch(lambda: False))
    assert claim.awaited() is True
    claim.abandon()
    assert claim.awaited() is False


def test_a_job_whose_client_left_goes_on_for_a_connected_waiter_and_ends_once_none_remains():
    cache, key, claim = _claim()
    job = _running_heavy_job()
    job.watch = cancel.Watch(lambda: True)                    # this job's client has gone
    job.depended_on = claim.awaited
    waiter_there = [True]
    cache.begin(key, prompt=True).attach(cancel.Watch(lambda: not waiter_there[0]))
    assert job.wanted() is False                              # a connected request waits for its grouping: read on
    waiter_there[0] = False
    with pytest.raises(ScoreCancelled):
        job.wanted()                                          # the last waiter left too


def test_a_waiter_whose_own_client_left_stops_waiting():
    cache, key, claim = _claim()
    waiter = _running_heavy_job()
    waiter.watch = cancel.Watch(lambda: True)                 # nothing depends on a waiter
    with pytest.raises(ScoreCancelled):
        waiter.wanted()


# -- a scan of a matrix stored by cell stops within one block when the client has gone ----------------------------------

class _Counted:
    """The indices of a CSR group, counting the blocks the scan reads."""

    def __init__(self, array):
        self.array, self.reads = array, 0

    def __getitem__(self, key):
        self.reads += 1
        return self.array[key]


def test_a_scan_stored_by_cell_stops_within_one_block_after_the_client_has_gone(tmp_path, monkeypatch):
    """A few genes of a matrix stored by cell are one scan of every stored value, read after the view has returned. The scan
    asks the probe between its blocks: a client that has gone ends it at the next block, not at the end of the matrix."""
    import numpy as np
    from annzarro.core import h5ad_reader as h5
    monkeypatch.setattr(h5, "_SCAN_BLOCK", 10)
    nnz = 1000                                                # 100 blocks
    indptr = np.arange(0, nnz + 1, 10, dtype=np.int64)
    group = {"data": np.ones(nnz, dtype=np.float32), "indices": _Counted(np.arange(nnz, dtype=np.int64) % 50)}
    app = create_app({"TESTING": True, "data_dir": str(tmp_path), "log_file": str(tmp_path / "a.log"),
                      "user_file": str(tmp_path / "u.json")})

    def blocks_read(client_there):
        group["indices"].reads = 0
        server_side, client_side = socket.socketpair()
        try:
            def work(job):
                h5._minor_scan(group, indptr, [3, 7], 100, 50)
                yield b"done"
            with app.test_request_context("/api/v1/data/gene_score", method="POST", environ_overrides={"gunicorn.socket": server_side}):
                reply = cs.respond("heavy", nbytes=0, keep_bytes=0, what="a test", wait_s=1.0, admit=lambda: (lambda: None),
                                   work=work, queued_frame=lambda job: {}, mimetype="application/x-ndjson",
                                   lanes=cs.Lanes(), ledger=cs.Ledger())
            if not client_there:
                client_side.close()
            out = b"".join(reply.response)
        finally:
            server_side.close()
            client_side.close()
        return group["indices"].reads, out

    assert blocks_read(True) == (100, b"done")                # a client that stays: the whole scan, and its answer
    reads, out = blocks_read(False)
    assert reads <= 1 and out == b"", f"the scan read {reads} of 100 blocks after its client had gone"

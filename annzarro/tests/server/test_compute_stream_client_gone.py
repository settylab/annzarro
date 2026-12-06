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

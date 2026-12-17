"""Limits are counted once for the whole server (M2-CONTRACT 3c, 2). A second "worker" is the module's memory emptied between two calls on
one state directory: what stops the second call is the file, never the memory.

Mutant (shown in the lane report): a ``take`` that counts in memory only fails the first test.
"""
import json
import os
import stat
import threading

import pytest

from annzarro.server import atomic_store
from annzarro.server.agent import limits, owner, store
from annzarro.tests.server.agent_helpers import Page, make_agent_app, make_world
from annzarro.tests.server.test_agent_mcp import allowed, call



@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    limits.reset()
    monkeypatch.setattr(owner, "under_gunicorn", lambda: True)       # the room tests below give workers x threads as gunicorn runs them
    yield
    limits.reset()


def _worker():
    """The next call is made by another worker: its own memory is empty."""
    limits.reset()


def _file(app):
    return owner.run_dir(app.config) / limits.FILE


def test_the_calls_of_a_budget_in_one_worker_and_the_next_in_another_is_refused(tmp_path):
    app = make_world(tmp_path)
    page = Page(app)
    client = app.test_client()
    token, gid = allowed(page)
    for _ in range(limits.BUDGETS["read"].per_minute):
        assert call(client, token, "panel_schema")[1] is False
    _worker()
    refused = call(client, token, "panel_schema")
    assert refused.status_code == 429 and refused.get_json()["result"]["structuredContent"]["error"] == "rate_limited"


def test_the_tries_of_one_code_are_a_sliding_window_of_a_minute_and_write_nothing(tmp_path, monkeypatch):
    """A refused try writes nothing. Counted tries are in the server's file (operator, 2026-12-13, item 4)."""
    app = make_world(tmp_path)
    atomic_store.write_json(store.path(app.config), {"codes": {u: {"finder": u} for u in ("f", "g")}})      # two live codes
    real = limits.clock()
    monkeypatch.setattr(limits, "clock", lambda: real)

    def tried(finder):
        _worker()                                                        # every try in a worker of its own
        return limits.code_try(app.config, finder)

    assert [tried("f") for _ in range(limits.CODE_TRIES)] == [None] * limits.CODE_TRIES
    before = _file(app).read_bytes()
    assert tried("f") == 60 and _file(app).read_bytes() == before
    assert tried("g") is None, "a count is one code's"
    monkeypatch.setattr(limits, "clock", lambda: real + 59)
    assert tried("f") == 1
    monkeypatch.setattr(limits, "clock", lambda: real + 60)
    assert tried("f") is None and list(json.loads(_file(app).read_text())["codes"]) == ["f"], \
        "a code with no try left in its minute is forgotten"


def _marks(app):
    data = json.loads(_file(app).read_text()) if _file(app).exists() else {}
    return data.get("waiting", {})


def test_the_servers_room_for_waits_is_a_quarter_of_its_threads_and_at_least_one():
    assert [limits.wait_room(c) for c in ({"workers": 4, "threads": 4}, {"workers": 2, "threads": 4}, {"workers": 1, "threads": 1},
                                           {"workers": 1, "threads": 3}, {"workers": 3, "threads": 5})] == [4, 2, 1, 1, 3]


def test_room_counts_the_workers_and_threads_that_really_serve_not_the_settings_alone(monkeypatch):
    """Review L-B. Gunicorn with workers unset runs min(2 x CPUs + 1, 4); with threads unset 4. ``annzarro start`` is one waitress process
    with ``server.threads`` or the waitress default, whatever ``workers`` a site file sets for ``serve``."""
    import os as os_module
    from annzarro.server.server import WAITRESS_THREADS
    monkeypatch.setattr(os_module, "cpu_count", lambda: 64)
    assert limits.wait_room({"threads": 1}) == 1, "4 workers x 1 thread: a quarter of 4 is 1, not 4"
    assert limits.wait_room({}) == 4 and limits.wait_room({"workers": "x", "threads": None}) == 4, "4 x 4 threads"
    monkeypatch.setattr(os_module, "cpu_count", lambda: 1)
    assert limits.wait_room({}) == 3 * 4 // 4, "one CPU: 3 workers x 4 threads"
    monkeypatch.setattr(owner, "under_gunicorn", lambda: False)
    assert limits.wait_room({"workers": 4, "threads": 4}) == max(1, 4 // 4), "waitress is one process: 1 x 4 threads"
    assert limits.wait_room({}) == max(1, WAITRESS_THREADS // 4)


def test_a_wait_that_overran_its_mark_does_not_remove_the_mark_of_the_newer_wait_of_the_grant(tmp_path, monkeypatch):
    """Review L-D."""
    app = make_world(tmp_path, workers=4, threads=4)
    first = limits.begin_wait(app.config, "g1", "u1")
    real = limits.clock
    monkeypatch.setattr(limits, "clock", lambda: real() + 31)
    second = limits.begin_wait(app.config, "g1", "u1")
    assert first == "given" and second == "given" and first.mark != second.mark
    limits.end_wait(app.config, "g1", first)              # the old wait ends late
    assert "g1" in _marks(app), "the newer wait still holds its mark"
    assert limits.begin_wait(app.config, "g1", "u1") == "own"
    limits.end_wait(app.config, "g1", second)
    assert "g1" not in _marks(app)


def test_clearing_the_per_start_files_leaves_the_lock_file_alone(tmp_path):
    app = make_world(tmp_path)
    limits.take(app.config, "g", "read")
    lock = _file(app).parent / (limits.FILE + ".lock")
    assert lock.exists()
    limits.clear(app.config)
    assert lock.exists() and not _file(app).exists()


def test_a_wait_in_one_worker_makes_a_second_wait_of_the_grant_in_another_own_and_a_dead_workers_mark_frees_itself(tmp_path, monkeypatch):
    app = make_world(tmp_path)
    assert limits.begin_wait(app.config, "g1", "u1") == "given"
    _worker()
    assert limits.begin_wait(app.config, "g1", "u1") == "own", "a second wait of one grant, in any worker"
    assert limits.begin_wait(app.config, "g2", "u2") == "given", "per grant"
    assert _marks(app)["g1"]["user"] == "u1" and set(_marks(app)["g1"]) == {"until", "user", "id"}
    real = limits.clock
    monkeypatch.setattr(limits, "clock", lambda: real() + 31)
    assert limits.begin_wait(app.config, "g1", "u1") == "given", "the mark of a worker that died ends after 30 seconds"
    limits.end_wait(app.config, "g1")
    assert limits.begin_wait(app.config, "g1", "u1") == "given", "a wait that ended frees its mark at once"


def test_with_room_for_two_two_users_wait_and_a_third_users_wait_is_busy_and_leaves_no_mark(tmp_path):
    app = make_world(tmp_path, workers=2, threads=4)
    assert [limits.begin_wait(app.config, g, u) for g, u in (("g1", "u1"), ("g2", "u2"))] == ["given", "given"]
    _worker()
    assert limits.begin_wait(app.config, "g3", "u3") == "busy" and set(_marks(app)) == {"g1", "g2"}


def test_one_user_with_three_grants_waits_twice_and_another_user_is_still_given_room(tmp_path):
    app = make_world(tmp_path, workers=4, threads=4)
    assert [limits.begin_wait(app.config, g, "u1") for g in ("g1", "g2", "g3")] == ["given", "given", "busy"]
    assert limits.begin_wait(app.config, "g4", "u2") == "given"


def test_twelve_racing_waits_at_room_for_four_leave_exactly_four_marks(tmp_path):
    app = make_world(tmp_path, workers=4, threads=4)
    results, gate = [], threading.Barrier(12)

    def caller(n):
        gate.wait()
        results.append(limits.begin_wait(app.config, f"g{n}", f"u{n}"))
    threads = [threading.Thread(target=caller, args=(n,)) for n in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["busy"] * 8 + ["given"] * 4 and len(_marks(app)) == 4


def test_a_mark_31_seconds_old_gives_its_room_back_and_a_wait_that_ends_removes_its_mark(tmp_path, monkeypatch):
    app = make_world(tmp_path, workers=1, threads=1)
    assert limits.begin_wait(app.config, "g1", "u1") == "given" and limits.begin_wait(app.config, "g2", "u2") == "busy"
    real = limits.clock
    monkeypatch.setattr(limits, "clock", lambda: real() + 31)
    assert limits.begin_wait(app.config, "g2", "u2") == "given"
    monkeypatch.undo()
    for _ in range(20):                 # a leak of marks fails here
        limits.end_wait(app.config, "g2")
        assert limits.begin_wait(app.config, "g2", "u2") == "given"
    limits.end_wait(app.config, "g2")
    assert [g for g in _marks(app) if g != "g1"] == []


def test_one_worker_with_one_thread_still_gives_one_wait(tmp_path):
    app = make_world(tmp_path, workers=1, threads=1)
    assert limits.begin_wait(app.config, "g1", "u1") == "given" and limits.begin_wait(app.config, "g2", "u2") == "busy"


def test_twelve_racing_callers_at_a_limit_of_six_pass_exactly_six(tmp_path):
    app = make_world(tmp_path)
    results, gate = [], threading.Barrier(12)

    def caller():
        gate.wait()
        results.append(limits._spend(app.config, "draw", "g", limits.clock()) is None)      # the file alone: no memory in front
    threads = [threading.Thread(target=caller) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [False] * 6 + [True] * 6


def test_a_thousand_proves_of_one_address_write_nothing(tmp_path, monkeypatch):
    """Only the writes of the thread that answers the request are counted. The server's metrics snapshots write from a thread of their own
    and on their own clock, so a count of every thread failed by chance. A ``prove`` that handed a write to another thread would pass here."""
    app = make_world(tmp_path)
    client = app.test_client()
    writes = []
    real = atomic_store.write_json
    mine = threading.current_thread()      # the test client answers in this thread

    def counted(path, *a, **k):
        if threading.current_thread() is mine:
            writes.append(os.path.basename(path))
        return real(path, *a, **k)
    monkeypatch.setattr(atomic_store, "write_json", counted)
    answers = {client.post("/api/v1/agent/prove", json={"grant": "x" * 8, "nonce": "ab" * 16}).status_code for _ in range(1000)}
    assert answers == {200}, "every one reached the proof"
    assert writes == [], (len(writes), sorted(set(writes)))
    assert limits.take(app.config, "g", "read") is None, "granted"
    assert writes == [limits.FILE], "negative control: the count sees a write of the limits file"


def test_a_stamp_from_the_future_does_not_refuse(tmp_path):
    app = make_world(tmp_path)
    future = limits.clock() + 10 * 3600
    atomic_store.write_json(str(_file(app)), {"read": {"g": [future] * 60}, "waiting": {"g": future}})
    assert limits.take(app.config, "g", "read") is None, "a clock set back locks nobody out"
    assert limits.begin_wait(app.config, "g", "u") == "given"


def test_sixty_out_of_scope_calls_of_one_name_leave_one_record_and_the_sixty_first_is_rate_limited(tmp_path):
    from annzarro.server.agent import activity, grants
    app = make_world(tmp_path)
    page, client = Page(app), app.test_client()
    token, gid = allowed(page)
    user = grants.user_key(None)
    answers = [call(client, token, "describe_dataset", {"dataset": "other.zarr"}) for _ in range(61)]
    codes = [a[0]["error"] if isinstance(a, tuple) else a.status_code for a in answers]
    assert codes[:60] == ["not_in_scope"] * 60 and codes[60:] == [429]
    assert len([r for r in activity.of(app.config, user, limit=1000)[0] if "was not given" in r["text"]]) == 1


def test_the_decoy_is_the_same_in_every_worker_and_changes_at_a_restart(tmp_path):
    app = make_world(tmp_path)
    client = app.test_client()
    ask = lambda: client.post("/api/v1/agent/prove", json={"grant": "unknown0", "nonce": "cd" * 16}).get_json()["proof"]
    first = ask()
    _worker()
    assert ask() == first
    assert stat.S_IMODE((owner.run_dir(app.config) / "prove-decoy.key").stat().st_mode) == 0o600
    owner.stop_views(app.config)                       # a clean stop and the next start make a new run directory's state
    assert ask() != first


def test_the_limits_file_is_0600_gone_after_a_clean_stop_and_absent_with_agents_off(tmp_path):
    app = make_world(tmp_path)
    assert not _file(app).exists(), "nothing is written until something is counted"
    limits.take(app.config, "g", "read")
    assert stat.S_IMODE(_file(app).stat().st_mode) == 0o600
    owner.stop_views(app.config)
    assert not _file(app).exists()
    off = make_world(tmp_path / "off", agent={"connections": False})
    assert not list((tmp_path / "off").rglob("limits.json*"))


def test_a_count_that_cannot_be_written_refuses_the_request(tmp_path, monkeypatch):
    app = make_world(tmp_path)
    page, client = Page(app), app.test_client()
    token, gid = allowed(page)
    token_prove, pgid = Page(app).pair()

    real = atomic_store.write_json

    def broken(path, *a, **k):
        if os.path.basename(path) == limits.FILE:
            raise OSError("read-only")
        return real(path, *a, **k)
    monkeypatch.setattr(atomic_store, "write_json", broken)
    assert call(client, token, "panel_schema").status_code == 429, "a tool call that cannot be counted does not pass"
    assert client.post("/api/v1/agent/prove", json={"grant": pgid, "nonce": "ab" * 16}).status_code == 200, "prove counts nothing"
    with pytest.raises(limits.Unavailable):
        limits.take(app.config, "x", "read")

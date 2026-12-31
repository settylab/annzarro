"""An owner token ends (M3 contract section 11): 7 days from the unlock, 24 hours unused, fixed. The finding it answers: a token whose
``created`` was 400 days old was accepted (red-team ``p10_core`` C). The clock is ``owner._now``; two apps over one state directory stand
for two workers."""
import json
import threading

import pytest

from annzarro.server.agent import grants, owner
from annzarro.tests.server.agent_helpers import Page, make_agent_app, make_world, state_dir_of
from annzarro.tests.server.route_reach import agent_rules, concrete, guard_kind

DAY = 86400


@pytest.fixture
def clock(monkeypatch):
    now = [1_700_000_000.0]
    monkeypatch.setattr(owner, "_now", lambda: now[0])
    return now


@pytest.fixture(autouse=True)
def _fresh_limits():
    from annzarro.server.agent import limits
    limits.reset()
    yield
    limits.reset()


def rows_of(app):
    path = state_dir_of(_dir(app)) / "run" / owner.TOKENS_FILE
    return json.loads(path.read_text(encoding="utf-8"))["tokens"]


def _dir(app):
    from pathlib import Path
    return Path(app.config["state_dir"]).parent


def write_rows(app, rows):
    (state_dir_of(_dir(app)) / "run" / owner.TOKENS_FILE).write_text(json.dumps({"tokens": rows}), encoding="utf-8")


def locked(reply):
    return reply.status_code == 403 and reply.get_json() == {"error": "locked"}


def test_a_token_past_seven_days_is_locked_on_every_page_route_though_it_polled_a_minute_ago(tmp_path, clock):
    app = make_world(tmp_path)
    page = Page(app)
    for _ in range(7):                       # in use the whole time: never idle
        clock[0] += DAY - 60
        assert page.get("state").status_code == 200
    clock[0] += 7 * 60 + 1                   # 7 days and 1 second after the unlock
    walked = 0
    for rule in agent_rules(app):
        if guard_kind(app, rule) != "page":
            continue
        method = sorted(rule.methods - {"HEAD", "OPTIONS"})[0].lower()
        reply = getattr(page.client, method)(concrete(rule), headers=page.headers, json=None if method == "get" else {})
        assert locked(reply), rule.rule
        walked += 1
    assert walked > 10


def test_a_token_unused_for_a_day_is_locked_and_one_used_an_hour_earlier_is_not(tmp_path, clock):
    app = make_world(tmp_path)
    used, idle = Page(app), Page(app)
    clock[0] += 5 * DAY
    for page in (used, idle):
        write = rows_of(app)
        for row in write:
            row["used"] = clock[0]           # both used just now, six days old at the end of the test
        write_rows(app, write)
    clock[0] += 23 * 3600
    assert used.get("state").status_code == 200
    clock[0] += 2 * 3600
    assert locked(idle.get("state"))
    assert used.get("state").status_code == 200


def test_the_lifetimes_are_one_rule_for_every_worker(tmp_path, clock, monkeypatch):
    monkeypatch.setattr(owner, "under_gunicorn", lambda *a, **k: True)     # a second app is then a worker, not a restart
    app = make_world(tmp_path)
    page = Page(app)
    other = make_agent_app(tmp_path, auth=False, state_dir=app.config["state_dir"])
    token = page.headers[owner.HEADER]
    assert owner.token_valid(other.config, token)
    clock[0] += DAY + 1
    assert not owner.token_valid(other.config, token) and not owner.token_valid(app.config, token)


def test_a_poll_is_not_a_write(tmp_path, clock, monkeypatch):
    app = make_world(tmp_path)
    page = Page(app)
    from annzarro.server import atomic_store
    writes = []
    real = atomic_store.write_json

    def counted(path, *a, **kw):
        if str(path).endswith(owner.TOKENS_FILE):
            writes.append(path)
        return real(path, *a, **kw)
    monkeypatch.setattr(atomic_store, "write_json", counted)
    token = page.headers[owner.HEADER]
    for _ in range(1000):
        clock[0] += 0.3                      # 1,000 polls in 5 minutes
        assert owner.token_valid(app.config, token)
    assert len(writes) <= 2
    clock[0] += 301
    assert owner.token_valid(app.config, token)
    assert len(writes) >= 1, "negative control: the use is written after the interval"
    del writes[:]
    for _ in range(4000):
        clock[0] += 0.5                      # 4,000 polls in 2,000 s, past several intervals
        assert owner.token_valid(app.config, token)
    assert 6 <= len(writes) <= 7, len(writes)


def test_a_token_seen_past_its_end_is_removed_and_a_clock_set_back_does_not_revive_it(tmp_path, clock):
    app = make_world(tmp_path)
    page = Page(app)
    clock[0] += DAY + 1
    assert locked(page.get("state"))
    assert rows_of(app) == []
    clock[0] -= DAY
    assert locked(page.get("state"))


def test_a_refused_request_is_not_a_use(tmp_path, clock):
    app = make_world(tmp_path)
    page = Page(app)
    before = rows_of(app)[0]["used"]
    clock[0] += 3600
    reply = page.client.get("/api/v1/agent/state", headers={**page.headers, "Authorization": "Bearer azagt_" + "A" * 43})
    assert reply.status_code == 403 and rows_of(app)[0]["used"] == before
    assert page.get("state").status_code == 200 and rows_of(app)[0]["used"] == clock[0]


def test_an_expired_row_is_dropped_before_the_cap_drops_a_live_one(tmp_path, clock):
    app = make_world(tmp_path)
    Page(app)
    live = [{"hash": "%064x" % i, "created": clock[0] - 60, "used": clock[0] - 60} for i in range(19)]
    old = [{"hash": "e%063x" % i, "created": clock[0] - 8 * DAY, "used": clock[0] - 60} for i in range(5)]
    write_rows(app, live + [{"hash": "f" * 64, "created": clock[0] - 60, "used": clock[0] - 60}] + old)
    owner.issue_token(app.config)            # the 21st live one
    hashes = {r["hash"] for r in rows_of(app)}
    assert len(hashes) == owner.MAX_TOKENS
    assert not hashes & {r["hash"] for r in old}       # by the rows themselves: the new token's hash may start with any letter
    assert "f" * 64 in hashes


def test_the_exchange_answers_the_end_and_the_idle_time(tmp_path, clock):
    app = make_world(tmp_path)
    assert owner.prepare_run_dir(app.config) is None
    key, _ = owner.make_unlock_key(app.config)
    reply = app.test_client().post("/api/v1/agent/owner", json={"key": key}, headers={"Origin": "http://localhost"})
    body = reply.get_json()
    assert set(body) == {"token", "instance", "expires", "idle_s"} and body["idle_s"] == DAY
    assert body["expires"] == grants.iso(clock[0] + 7 * DAY)


def test_state_carries_the_end_of_this_page_without_sign_in_only(tmp_path, clock):
    app = make_world(tmp_path)
    page = Page(app)
    clock[0] += 3600
    assert page.get("state").get_json()["owner"] == {"expires": grants.iso(clock[0] - 3600 + 7 * DAY), "idle_s": DAY}
    later = Page(app)
    assert later.get("state").get_json()["owner"]["expires"] == grants.iso(clock[0] + 7 * DAY)
    signed = make_world(tmp_path / "login", auth=True)
    assert "owner" not in Page(signed, "alice").get("state").get_json()


def test_a_new_token_is_a_new_answer_to_an_old_tag(tmp_path, clock):
    app = make_world(tmp_path)
    first = Page(app)
    tag = first.get("state").headers["ETag"]
    clock[0] += 60
    second = Page(app)
    assert second.get("state", headers={"If-None-Match": tag}).status_code == 200
    assert first.get("state", headers={"If-None-Match": tag}).status_code == 304


def test_concurrent_polls_of_an_expiring_token_leave_one_truth(tmp_path, clock):
    app = make_world(tmp_path)
    token = Page(app).headers[owner.HEADER]
    clock[0] += 8 * DAY
    answers = []
    threads = [threading.Thread(target=lambda: answers.append(owner.token_valid(app.config, token))) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert answers == [False] * 12 and rows_of(app) == []

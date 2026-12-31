"""How often a share link is used and how much is sent, for the owner's list: sums for each day, never what was looked at, and no right hangs on them."""
import json
import os
import stat

import pytest
from flask.testing import FlaskClient

from annzarro.server import share_links, share_usage
from annzarro.server.admin import audit, state_dir
from annzarro.tests.server.share_browser import Browser
from annzarro.tests.server.test_share_rights import site     # noqa: F401
from annzarro.tests.server.test_share_routes import API, made
from annzarro.tests.server.test_share_switch import listed, read

OBS = "/api/v1/data/obs"
MB = 1024 * 1024


@pytest.fixture(autouse=True)
def as_a_server(monkeypatch):
    """Every answer is read to its end and closed, as a server does: that is when it is counted."""
    ask = FlaskClient.open
    monkeypatch.setattr(FlaskClient, "open", lambda self, *a, **k: ask(self, *a, **{"buffered": True, **k}))


def _file(site):     # noqa: F811
    return share_usage._path(site.config)


def _kept(site):     # noqa: F811
    share_usage.write(site.app)
    with open(_file(site), encoding="utf-8") as handle:
        return json.load(handle)["links"]


def _today(site):     # noqa: F811
    return share_usage.today()


def test_the_page_and_the_bytes_of_the_answers_are_counted_for_the_guest_alone(site):     # noqa: F811
    used, jane, fresh = site.links()
    before = _kept(site)[used["id"]][_today(site)]
    assert before[0] == 0 and before[1] > 0
    assert jane.get("/", query_string={"dataset_path": "a.zarr"}).status_code == 200
    sent = 0
    for encoding in ("gzip", "identity"):
        reply = jane.get(OBS, query_string={"dataset_path": site.own}, headers={"Accept-Encoding": encoding})
        sent += len(reply.data)
    site.alice.get(OBS, query_string={"dataset_path": site.own})                  # nobody else's use of the dataset counts
    jane.client.head(OBS, query_string={"dataset_path": site.own})                 # nothing was sent
    assert jane.get("/api/v1/data/obs", query_string={"dataset_path": "b.zarr"}).status_code == 404
    now = _kept(site)
    assert now[used["id"]][_today(site)] == [before[0] + 1, before[1] + sent] and fresh["id"] not in now


def test_an_answer_in_blocks_counts_what_was_sent_of_it(site):     # noqa: F811
    from flask import Response

    from annzarro.server import share_limits
    used, _, _ = site.links()
    before = _kept(site)[used["id"]][_today(site)][1]
    with site.app.test_request_context():
        response = Response(iter([b"x" * 1000, b"y" * 500, b"z" * 9000]))
        share_limits.follow(response, share_links.PREFIX + used["id"])
        blocks = iter(response.response)
        assert len(next(blocks)) + len(next(blocks)) == 1500
        response.response.close()
    assert _kept(site)[used["id"]][_today(site)][1] == before + 1500


def test_the_list_has_the_sums_and_the_days_and_nothing_of_what_was_looked_at(site):     # noqa: F811
    used, jane, fresh = site.links()
    jane.get("/", query_string={"dataset_path": "a.zarr"})
    jane.get(OBS, query_string={"dataset_path": site.own, "columns": "leiden"})
    kept = _kept(site)
    with open(_file(site), encoding="utf-8") as handle:
        text = handle.read()
    assert [word for word in ("leiden", "obs", "a.zarr", "api", "127.0", "alice") if word in text] == []
    assert stat.S_IMODE(os.stat(_file(site)).st_mode) == 0o600
    row = listed(site.alice, used["id"])["usage"]
    (day, (pages, sent)), = kept[used["id"]].items()
    assert 0 < sent < MB and row == {"pages": 1, "bytes": 0, "days": [[day, pages, 0]]}
    assert listed(site.alice, fresh["id"])["usage"] == {"pages": 0, "bytes": 0, "days": []}


def test_the_list_has_whole_megabytes_only(site):     # noqa: F811
    """The length of an answer could tell which column it was."""
    used, _, _ = site.links()
    share_usage.write(site.app)
    with open(_file(site), "w", encoding="utf-8") as handle:
        json.dump({"version": 1, "links": {used["id"]: {"2026-12-24": [2, 3 * MB + 9485], "2026-12-25": [1, 2 * MB - 1]}}}, handle)
    assert listed(site.alice, used["id"])["usage"] == {"pages": 3, "bytes": 4 * MB, "days": [["2026-12-25", 1, MB], ["2026-12-24", 2, 3 * MB]]}


def test_a_link_on_hold_or_ended_is_not_counted_as_opened(site):     # noqa: F811
    used, jane, _ = site.links()
    pages = lambda: _kept(site)[used["id"]][_today(site)][0]     # noqa: E731
    ask = lambda: jane.get("/", query_string={"dataset_path": "a.zarr"})     # noqa: E731
    ask()
    assert pages() == 1
    site.tick(False)
    ask()
    site.tick(True)
    assert listed(site.alice, used["id"])["state"] == "waits"
    ask()
    assert pages() == 1
    assert site.alice.post(f"{API}/links/{used['id']}/end", {}).status_code == 200
    ask()
    assert pages() == 1


def test_two_workers_add_to_the_same_sums_and_a_worker_writes_once_a_while(site, monkeypatch):     # noqa: F811
    used, jane, _ = site.links()
    share_usage.write(site.app)
    writes, real = [], share_usage.atomic_store.update_json
    monkeypatch.setattr(share_usage.atomic_store, "update_json", lambda *a, **k: (writes.append(1), real(*a, **k))[1])
    for _ in range(5):
        jane.get("/", query_string={"dataset_path": "a.zarr"})
    assert writes == [], "summed in memory"
    share_usage.write(site.app)
    share_usage.write(site.app)
    assert writes == [1], "nothing new, nothing written"
    other = {"links": {used["id"]: {_today(site): [2, 0]}}}                       # what another worker wrote
    with open(_file(site), encoding="utf-8") as handle:
        data = json.load(handle)
    data["links"][used["id"]][_today(site)][0] += other["links"][used["id"]][_today(site)][0]
    with open(_file(site), "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    jane.get("/", query_string={"dataset_path": "a.zarr"})
    assert _kept(site)[used["id"]][_today(site)][0] == 8


def test_the_sums_are_written_without_another_request(site, monkeypatch):     # noqa: F811
    monkeypatch.setattr(share_usage, "EVERY_S", 0.05)
    used, _, _ = site.links()
    share_usage.waiting(site.app).join(10)
    with open(_file(site), encoding="utf-8") as handle:
        assert used["id"] in json.load(handle)["links"]


@pytest.mark.parametrize("text", ['{"links": {', "[]", '{"links": {"x": {"2026-12-26": ["a", 1]}}}', None])
def test_a_file_that_cannot_be_read_is_said_and_keeps_nobody_out(site, text):     # noqa: F811
    used, jane, _ = site.links()
    share_usage.write(site.app)
    if text is None:
        os.unlink(_file(site))
        os.mkdir(_file(site))
    else:
        with open(_file(site), "w", encoding="utf-8") as handle:
            handle.write(text)
    assert read(jane, site.own) == (200, None)
    share_usage.write(site.app)
    assert listed(site.alice, used["id"])["usage"] is None
    if text is not None:
        with open(_file(site), encoding="utf-8") as handle:
            assert handle.read() == text, "left as it is"


def test_the_usage_goes_when_its_link_goes_from_the_list(site, monkeypatch):     # noqa: F811
    used, _, fresh = site.links()
    assert used["id"] in _kept(site)
    assert site.alice.post(f"{API}/links/{used['id']}/end", {}).status_code == 200
    assert used["id"] in _kept(site), "an ended link is still in the list"
    now = share_links.clock()
    monkeypatch.setattr(share_links, "clock", lambda: now + share_links.KEEP_OVER_S + 60)
    made(site.alice, site.own)
    with open(_file(site), encoding="utf-8") as handle:
        assert used["id"] not in json.load(handle)["links"]
    with site.app.app_context():
        assert used["id"] not in share_links.read(site.config)


def test_end_all_ends_what_is_open_or_waits_and_the_audit_log_says_whose(site):     # noqa: F811
    site.links()
    made(site.root, site.own)
    over = made(site.alice, site.own)
    assert site.alice.post(f"{API}/links/{over['id']}/end", {}).status_code == 200
    reply = site.root.post(f"{API}/end-all", {})
    assert reply.get_json() == {"ended": 3, "owners": {"alice": 2, "root": 1}}
    with site.app.app_context():
        with open(os.path.join(state_dir(site.config), audit.FILE_NAME), encoding="utf-8") as handle:
            last = [json.loads(line) for line in handle if "share.ended_all" in line][-1]
    assert last["actor"] == "root" and last["detail"] == {"links": 3, "owners": {"alice": 2, "root": 1}}
    assert site.root.post(f"{API}/end-all", {}).get_json() == {"ended": 0, "owners": {}}


def test_a_link_whose_time_is_over_is_not_counted_as_ended_by_end_all(site, monkeypatch):     # noqa: F811
    site.links()
    now = share_links.clock()
    monkeypatch.setattr(share_links, "clock", lambda: now + 8 * share_links.DAY_S)
    with site.app.app_context():
        assert share_links.end_all(site.config) == {}


def test_who_may_no_longer_share_still_sees_and_ends_their_own(site):     # noqa: F811
    me = lambda: site.alice.get("/api/v1/auth/me").get_json()     # noqa: E731
    assert (me()["may_share"], me()["has_shared"]) == (True, False)
    used, _, fresh = site.links()
    site.tick(False)
    assert (me()["may_share"], me()["has_shared"]) == (False, True)
    assert Browser(site.app, "bob").get("/api/v1/auth/me").get_json()["has_shared"] is False
    assert {link["id"] for link in site.alice.get(f"{API}/links").get_json()["links"]} == {used["id"], fresh["id"]}
    for link in (used, fresh):
        assert site.alice.post(f"{API}/links/{link['id']}/end", {}).status_code == 200
    assert me()["has_shared"] is False


def test_the_page_of_a_link_tells_the_guest_what_is_counted(site):     # noqa: F811
    assert "AnnZarro counts how often this link is used and how much is sent, not what you look at." in Browser(site.app).get("/share").get_data(as_text=True)

"""The life of a share link: who may make one, the one browser that opens it, and what ends it."""
import json
import os
import stat
import threading

import pytest

from annzarro.server import access, share_links
from annzarro.server.auth import AuthManager
from annzarro.tests.server import agent_keys

DAY = share_links.DAY_S


@pytest.fixture
def site(tmp_path, monkeypatch):
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent={"connections": False})
    now = [1_800_000_000.0]
    monkeypatch.setattr(share_links, "clock", lambda: now[0])
    monkeypatch.setattr("annzarro.server.share_policy.mode", lambda config: app.config.get("test_mode", "users"))
    monkeypatch.setattr("annzarro.server.share_policy.ticked", lambda config, user: user in app.config.get("test_ticked", ("alice",)))
    monkeypatch.setattr("annzarro.server.share_policy.plain_http", lambda config: False)
    data = os.path.realpath(app.config["data_dir"])
    with app.app_context():
        yield app, now, os.path.join(data, "a.zarr")


def opened(app, token):
    return share_links.open_with(app.config, token)


def refused(call):
    with pytest.raises(share_links.ShareError) as error:
        call()
    return error.value.code


def test_the_file_opens_nothing_and_is_the_owners_alone(site):
    app, _, path = site
    lid, token = share_links.make(app.config, "alice", path)
    _, cookie = opened(app, token)
    kept = share_links._path(app.config)
    text = open(kept, encoding="utf-8").read()
    assert token not in text and cookie not in text and lid in text
    if os.name == "posix":
        assert stat.S_IMODE(os.stat(kept).st_mode) == 0o600


def test_only_the_first_browser_opens_it_and_every_other_word_is_the_same(site):
    app, now, path = site
    lid, token = share_links.make(app.config, "alice", path)
    assert opened(app, token)[0] == lid
    gone = share_links.make(app.config, "alice", path)
    share_links.end(app.config, gone[0])
    assert {refused(lambda: opened(app, t)) for t in (token, gone[1], "x" * 43, "", None, "é" * 43, token + "x")} == {"not_open"}


def test_of_two_at_once_one_gets_it(site):
    app, _, path = site
    _, token = share_links.make(app.config, "alice", path)
    got, start = [], threading.Barrier(6)

    def press():
        with app.app_context():
            start.wait()
            try:
                got.append(opened(app, token)[1])
            except share_links.ShareError:
                pass
    threads = [threading.Thread(target=press) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(got) == 1


def test_a_link_for_several_browsers(site):
    app, _, path = site
    _, token = share_links.make(app.config, "alice", path, first_only=False)
    assert len({opened(app, token)[1] for _ in range(3)}) == 3


@pytest.mark.parametrize("days", [0, -1, 31, 1.5, "7", True, None])
def test_the_days_of_a_link(site, days):
    app, _, path = site
    assert refused(lambda: share_links.make(app.config, "alice", path, days=days)) == "bad_days"


ENDS = {
    "its time": lambda app, now, lid: now.__setitem__(0, now[0] + 7 * DAY),
    "End now": lambda app, now, lid: share_links.end(app.config, lid, "alice"),
    "links are off": lambda app, now, lid: app.config.update(test_mode="off"),
    "administrators only": lambda app, now, lid: app.config.update(test_mode="admins"),
    "the tick is taken": lambda app, now, lid: app.config.update(test_ticked=()),
    "a new password": lambda app, now, lid: AuthManager(user_file=app.config["user_file"]).set_password("alice", "another-password-1"),
    "the account is gone": lambda app, now, lid: AuthManager(user_file=app.config["user_file"]).remove_user("alice"),
    "the owner is restricted": lambda app, now, lid: access.set_restricted(app.config, "alice", True),
    "the rights cannot be read": lambda app, now, lid: _spoil(app),
    "the links cannot be read": lambda app, now, lid: _cut(share_links._path(app.config)),
}


def _cut(path):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write('{"links": {"')


def _spoil(app):
    access.set_restricted(app.config, "somebody", True)
    from annzarro.server.admin import settings
    _cut(settings._access_watcher(app.config).path)


@pytest.mark.parametrize("what", ENDS)
def test_what_ends_a_link_ends_it_for_the_browser_that_has_it(site, what):
    app, now, path = site
    lid, token = share_links.make(app.config, "alice", path)
    _, cookie = opened(app, token)
    guest = share_links.PREFIX + lid
    sent = {"HTTP_COOKIE": f"{share_links.cookie_name(app.config)}={cookie}"}
    with app.test_request_context("/", environ_base=dict(sent, REMOTE_ADDR="127.0.0.1")):
        assert share_links.requester(app.config) == guest and share_links.dataset_of(guest) == path
    ENDS[what](app, now, lid)
    with app.test_request_context("/", environ_base=dict(sent, REMOTE_ADDR="127.0.0.1")):
        assert share_links.requester(app.config) is None and share_links.dataset_of(guest) is None


def test_another_user_cannot_end_it(site):
    app, _, path = site
    lid, _ = share_links.make(app.config, "alice", path)
    assert share_links.end(app.config, lid, "bob") is False and share_links.read(app.config)[lid]["state"] == "open"
    assert share_links.end(app.config, lid) is True


def test_who_may_share(site):
    app, _, path = site
    assert refused(lambda: share_links.make(app.config, "bob", path)) == "may_not_share"
    assert refused(lambda: share_links.make(app.config, None, path)) == "may_not_share"
    assert refused(lambda: share_links.make(app.config, "guest:0011223344556677", path)) == "may_not_share"
    app.config["auth_enabled"] = False
    assert refused(lambda: share_links.make(app.config, "alice", path)) == "may_not_share"


def test_one_user_has_a_limited_number_and_ended_ones_do_not_count(site, monkeypatch):
    app, _, path = site
    monkeypatch.setattr(share_links, "MAX_LINKS", 2)
    first, _ = share_links.make(app.config, "alice", path)
    share_links.make(app.config, "alice", path)
    assert refused(lambda: share_links.make(app.config, "alice", path)) == "too_many_links"
    share_links.end(app.config, first)
    share_links.make(app.config, "alice", path)


WAYS = [
    # scheme, peer, headers, declared proxies, opened over https, counts
    ("http", "127.0.0.1", {}, 0, False, True), ("http", "10.1.2.3", {}, 0, False, False), ("https", "10.1.2.3", {}, 0, False, True),
    ("https", "10.1.2.3", {}, 0, True, True), ("http", "127.0.0.1", {}, 0, True, False),
    ("http", "127.0.0.1", {"X-Forwarded-For": "10.1.2.3"}, 0, False, False), ("https", "127.0.0.1", {"X-Forwarded-Proto": "https"}, 0, False, False),
    ("https", "10.1.2.3", {"X-Forwarded-Proto": "https", "X-Forwarded-For": "10.1.2.3"}, 1, True, True), ("http", "127.0.0.1", {}, 1, False, False),
]


@pytest.mark.parametrize("scheme, peer, headers, proxies, https, counts", WAYS)
def test_a_guests_cookie_counts_only_where_it_is_protected(site, scheme, peer, headers, proxies, https, counts):
    app, _, path = site
    app.config["proxy_count"] = proxies
    lid, token = share_links.make(app.config, "alice", path)
    _, cookie = share_links.open_with(app.config, token, https=https)
    with app.test_request_context("/", base_url=f"{scheme}://site.example/", headers=dict(headers, Cookie=f"{share_links.cookie_name(app.config)}={cookie}"),
                                  environ_base={"REMOTE_ADDR": peer}):
        assert share_links.requester(app.config) == (share_links.PREFIX + lid if counts else None)


def test_a_token_that_was_seen_on_the_way_ends_its_link(site):
    app, _, path = site
    lid, token = share_links.make(app.config, "alice", path)
    assert share_links.spend(app.config, "x" * 43) is False and share_links.spend(app.config, token) is True
    assert refused(lambda: opened(app, token)) == "not_open" and json.load(open(share_links._path(app.config)))["links"][lid]["state"] == "ended"

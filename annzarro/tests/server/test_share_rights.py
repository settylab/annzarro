"""A share link whose owner lost the right to share waits until somebody lets it go on: the right that comes back opens nothing by itself.
With the real settings, users and files, whichever way the right went and whether or not anybody used the link meanwhile."""
import json
import os
import shutil
import threading

import pytest

from annzarro import cli
from annzarro.server import access, share_links, share_policy, share_routes
from annzarro.server.admin import overlay, settings
from annzarro.server.auth import AuthManager
from annzarro.tests.server import agent_keys
from annzarro.tests.server.share_browser import Browser
from annzarro.tests.server.test_share_routes import API, made
from annzarro.tests.server.test_share_switch import listed, put, read

PASSWORD = "correct horse battery"


class Site:
    """An administrator ``root``, and ``alice``, who may share by the setting of her account."""

    def __init__(self, app):
        self.app, self.config = app, app.config
        self.data = os.path.realpath(app.config["data_dir"])
        self.own = os.path.join(self.data, "a.zarr")
        self.root = Browser(app, "root")
        assert put(self.root, "users").status_code == 200
        self.tick(True)
        self.alice = Browser(app, "alice")

    def tick(self, on):
        reply = self.root.client.put("/api/v1/admin/users/alice/policy", json={share_policy.TICK: on}, headers=self._headers())
        assert reply.status_code == 200, reply.get_data()

    def _headers(self):
        from annzarro.tests.server.admin_helpers import unsafe_headers
        return unsafe_headers(self.root.client)

    def mode(self, value):
        assert put(self.root, value).status_code == 200

    def restrict(self, on):
        with self.app.app_context():
            access.set_restricted(self.config, "alice", on)

    def admin(self, on):
        """By another process, as the command line does."""
        assert self.other().set_admin("alice", on, force=True) is not False

    def other(self):
        manager = AuthManager(user_file=self.app.auth_manager.user_file)
        manager.agent_config = self.config
        return manager

    def links(self):
        """``(the link somebody opened, its guest, one nobody opened yet)``."""
        used, fresh, jane = made(self.alice, self.own), made(self.alice, self.own), Browser(self.app)
        assert jane.post(f"{API}/open", {"token": used["token"]}).status_code == 200 and read(jane, self.own) == (200, None)
        return used, jane, fresh


@pytest.fixture
def site(tmp_path, monkeypatch):
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent={"connections": True})
    return Site(app)


def by_hand(path, change):
    """The file changed with an editor."""
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    change(data)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)


def _role(site, on):
    if on is None:
        site.tick(False)
        site.admin(True)
    else:
        site.admin(on)


WAYS = {
    "the setting of the account": (None, lambda s: s.tick(False), lambda s: s.tick(True)),
    "the setting of the site": (None, lambda s: s.mode("admins"), lambda s: s.mode("users")),
    "restricted": (None, lambda s: s.restrict(True), lambda s: s.restrict(False)),
    "the role": (lambda s: _role(s, None), lambda s: _role(s, False), lambda s: _role(s, True)),
}


@pytest.mark.parametrize("asked_meanwhile", [True, False], ids=["asked meanwhile", "nobody asked"])
@pytest.mark.parametrize("way", WAYS)
def test_a_right_that_was_lost_and_comes_back_opens_no_link(site, way, asked_meanwhile):
    first, lose, regain = WAYS[way]
    if first:
        first(site)
    used, jane, fresh = site.links()
    lose(site)
    if asked_meanwhile:
        assert read(jane, site.own) == (401, "share_waits") and listed(site.root, used["id"])["state"] == "waits"
    regain(site)
    assert read(jane, site.own) == (401, "share_waits")
    assert Browser(site.app).post(f"{API}/open", {"token": fresh["token"]}).status_code == 404
    for link in (used, fresh):
        row = listed(site.root, link["id"])
        assert (row["state"], row["why"]) == ("waits", "right_lost")
    assert site.alice.post(f"{API}/links/{used['id']}/go-on", {}).status_code == 200
    assert read(jane, site.own) == (200, None)
    assert listed(site.root, fresh["id"])["state"] == "waits", "each link by its own press"


BY_HAND = {
    "users": (lambda s: s.app.auth_manager.user_file, lambda d, on: d["alice"].update(is_admin=on)),
    "access": (lambda s: settings.access_path(s.config), lambda d, on: d["principals"]["user:alice"]["policy"].update({share_policy.TICK: on})),
    "overlay": (lambda s: overlay.path(s.config), lambda d, on: d["policy"].update({share_policy.LINKS: "users" if on else "admins"})),
}


def _refused(site, jane, links):
    assert read(jane, site.own) == (401, "share_waits")
    assert {listed(site.root, link["id"])["state"] for link in links} == {"waits"}


@pytest.mark.parametrize("back", ["by hand, after anybody's request", "by the program"])
@pytest.mark.parametrize("which", BY_HAND)
def test_a_right_taken_by_hand_and_given_back_opens_no_link(site, which, back):
    if which == "users":
        _role(site, None)
    used, jane, fresh = site.links()
    path, change = BY_HAND[which][0](site), BY_HAND[which][1]
    by_hand(path, lambda d: change(d, False))
    if back.startswith("by hand"):
        assert Browser(site.app).get("/login").status_code == 200
        by_hand(path, lambda d: change(d, True))
    elif which == "users":
        site.admin(True)
    else:                       # not over HTTP: the request itself would look
        layer = {"access": lambda m: settings.update_user_policy(site.config, "alice", m), "overlay": lambda m: overlay.update(site.config, m)}[which]
        layer((lambda stored: (None, {**stored, share_policy.TICK: True})) if which == "access" else (lambda d: d["policy"].update({share_policy.LINKS: "users"})))
    _refused(site, jane, (used, fresh))


@pytest.mark.parametrize("which", BY_HAND)
def test_a_file_that_cannot_be_read_for_a_moment_opens_nothing_and_holds_nothing(site, which):
    used, jane, _ = site.links()
    path = BY_HAND[which][0](site)
    with open(path, encoding="utf-8") as handle:
        whole = handle.read()
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(whole[:len(whole) // 2])
    assert Browser(site.app).get("/login").status_code == 200
    if which != "users":        # of the users the last table that was read holds
        assert read(jane, site.own)[0] == 401
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(whole)
    assert read(jane, site.own) == (200, None) and listed(site.root, used["id"])["state"] == "open"


class Disk:
    """The links file, which cannot be written while ``full``."""

    def __init__(self, monkeypatch):
        self.full, real = False, share_links._update

        def update(config, mutate):
            if self.full:
                raise OSError(28, "No space left on device")
            return real(config, mutate)
        monkeypatch.setattr(share_links, "_update", update)


@pytest.fixture
def disk(monkeypatch):
    return Disk(monkeypatch)


def test_a_hold_that_could_not_be_written_is_written_before_the_right_is_given_back(site, disk):
    used, jane, fresh = site.links()
    disk.full = True
    site.tick(False)
    disk.full = False
    settings.update_user_policy(site.config, "alice", lambda stored: (None, {**stored, share_policy.TICK: True}))
    _refused(site, jane, (used, fresh))


def test_a_right_is_not_given_back_while_the_hold_cannot_be_written_and_everything_else_goes_on(site, disk):
    from annzarro.server import share_rights
    used, jane, fresh = site.links()
    disk.full = True
    site.tick(False)
    reply = site.root.client.put("/api/v1/admin/users/alice/policy", json={share_policy.TICK: True}, headers=site._headers())
    assert reply.status_code == 503 and "nothing was changed" in reply.get_json()["error"]
    assert read(jane, site.own)[0] == 401
    with site.app.app_context():
        assert not share_policy.ticked(site.config, "alice")
        access.set_restricted(site.config, "alice", True)       # takes more
        with pytest.raises(share_rights.HoldOwed):              # by another way than it was lost
            site.other().set_admin("alice", True)
    assert Browser(site.app).sign_in("bob").status_code == 302
    assert site.other().set_password("bob", "another " + PASSWORD) and site.other().remove_user("bob")
    disk.full = False
    site.restrict(False)
    site.tick(True)
    _refused(site, jane, (used, fresh))


def test_a_data_folder_that_is_named_no_more_counts_as_lost_and_one_that_is_away_does_not(site, tmp_path):
    from annzarro.server import share_rights
    used, jane, _ = site.links()
    folder, elsewhere = site.config["data_dir"], tmp_path / "elsewhere"
    elsewhere.mkdir()
    away = {**site.config, "data_dir": str(elsewhere), "admin_data_roots": [str(tmp_path)]}
    with site.app.app_context():
        overlay.update(site.config, lambda d: d.update(data_roots=[{"path": site.data}]))
    os.rename(site.data, site.data + "-unmounted")
    share_rights.look(away, always=True)
    os.rename(site.data + "-unmounted", site.data)
    assert listed(site.root, used["id"])["state"] == "open"
    with site.app.app_context():
        overlay.update(site.config, lambda d: d.pop("data_roots"))
    site.config["data_dir"] = str(elsewhere)
    share_routes.at_start(site.app)
    site.config["data_dir"] = folder
    share_routes.at_start(site.app)
    assert read(jane, site.own) == (401, "share_waits") and listed(site.root, used["id"])["why"] == "right_lost"


def test_a_data_folder_taken_from_the_running_site_and_given_back_opens_no_link(site, tmp_path):
    more = tmp_path / "more"
    shutil.copytree(site.own, more / "b.zarr")
    own, given = os.path.realpath(more / "b.zarr"), [{"path": str(more)}]
    site.config["admin_data_roots"] = [str(tmp_path)]
    with site.app.app_context():
        overlay.update(site.config, lambda d: d.update(data_roots=given))
    link, jane = made(site.alice, own), Browser(site.app)
    assert jane.post(f"{API}/open", {"token": link["token"]}).status_code == 200 and read(jane, own) == (200, None)
    with site.app.app_context():
        overlay.update(site.config, lambda d: d.pop("data_roots"))
        overlay.update(site.config, lambda d: d.update(data_roots=given))
    assert read(jane, own) == (401, "share_waits") and listed(site.root, link["id"])["why"] == "right_lost"


def test_a_start_without_sign_in_lets_the_links_wait(site):
    from annzarro.server import share_rights
    used, jane, _ = site.links()
    share_rights.look({**site.config, "auth_enabled": False}, always=True)
    assert read(jane, site.own) == (401, "share_waits") and listed(site.root, used["id"])["why"] == "turned_off"


def test_a_right_lost_while_the_dataset_is_read_lets_no_link_go_on(site, monkeypatch):
    used, jane, _ = site.links()
    site.tick(False)
    site.tick(True)
    real = share_links._stamp

    def slow(path):
        stamp = real(path)
        site.tick(False)
        return stamp
    monkeypatch.setattr(share_links, "_stamp", slow)
    assert site.root.post(f"{API}/links/{used['id']}/go-on", {}).get_json()["reason"] == "may_not_share"
    monkeypatch.undo()
    site.tick(True)
    _refused(site, jane, (used,))


@pytest.mark.parametrize("again", ["another password", "removed", "removed and made anew"])
def test_a_new_password_and_an_account_that_goes_end_the_links_and_the_list_says_so(site, again):
    used, jane, fresh = site.links()
    manager = site.other()
    if again == "another password":
        assert manager.set_password("alice", "another " + PASSWORD) and manager.set_password("alice", PASSWORD)
    else:
        assert manager.remove_user("alice")
        if again.endswith("anew"):
            assert manager.create_user("alice", PASSWORD)
            site.tick(True)
    assert read(jane, site.own) == (401, "share_ended")
    assert Browser(site.app).post(f"{API}/open", {"token": fresh["token"]}).status_code == 404
    for link in (used, fresh):
        row = listed(site.root, link["id"])
        assert (row["state"], row["why"]) == ("ended", "new_password" if again == "another password" else "account_gone")
        assert site.root.post(f"{API}/links/{link['id']}/go-on", {}).status_code == 404


def test_who_asks_for_a_user_while_a_hold_is_written_does_not_wait_for_it(site, monkeypatch):
    """Whoever opens a link has the links' lock and asks for its owner; a change of the users has the users' lock and wants the links'."""
    site.links()
    manager, real, answered = site.app.auth_manager, share_links.put, []

    def put(config, said):
        if said:
            asks = threading.Thread(target=lambda: answered.append(manager.get_user("alice")), daemon=True)
            asks.start()
            asks.join(3)
            answered.append("written")
        return real(config, said)
    monkeypatch.setattr(share_links, "put", put)
    assert manager.set_password("alice", "another " + PASSWORD)
    assert answered.index("written") == 1, "the user was told before the hold was written"


def test_while_nothing_can_be_said_not_every_request_asks_again(site, monkeypatch):
    from annzarro.server import share_rights
    used, jane, _ = site.links()
    asked, real, now = [], share_rights._answers, [1000.0]
    monkeypatch.setattr(share_rights, "_answers", lambda config, links, *halves: asked.append(1) or real(config, links, *halves))
    monkeypatch.setattr(share_rights, "monotonic", lambda: now[0], raising=False)
    path, stranger = settings.access_path(site.config), Browser(site.app)
    with open(path, encoding="utf-8") as handle:
        whole = handle.read()
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(whole[:20])
    for _ in range(5):
        stranger.get("/login")
    assert len(asked) == 1
    now[0] += share_rights.AGAIN_S + 1
    stranger.get("/login")
    assert len(asked) == 2
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(whole)
    assert read(jane, site.own) == (200, None) and len(asked) == 3, "another file is asked at once"


def test_the_command_line_holds_what_it_takes_and_nothing_else(site, tmp_path, monkeypatch):
    monkeypatch.setenv("ANNZARRO_HOME", str(site.config["state_dir"]))
    used, jane, fresh = site.links()
    cfg = tmp_path / "site.yaml"
    cfg.write_text(json.dumps({"auth": {"enabled": True, "user_file": site.app.auth_manager.user_file},
                               "server": {"data_dir": site.data, "state_dir": str(site.config["state_dir"]), "log_file": str(tmp_path / "cli.log")}}))

    def run(*argv):
        assert cli.main(["--config", str(cfg), "user", *argv]) == 0
    run("add", "--username", "carol", "--password", PASSWORD)
    run("access", "bob", "--restrict")
    assert read(jane, site.own) == (200, None)
    run("access", "alice", "--restrict")
    run("access", "alice", "--unrestrict")
    _refused(site, jane, (used, fresh))


def test_what_takes_nothing_from_the_owner_leaves_the_links_open(site):
    used, jane, _ = site.links()
    manager = site.other()
    assert manager.create_user("carol", PASSWORD)
    assert manager.set_password("bob", "another " + PASSWORD)
    assert Browser(site.app).sign_in("alice").status_code == 302
    with site.app.app_context():
        access.set_restricted(site.config, "bob", True)
    assert put(site.root, False, "panel.gene-set.links").status_code == 200
    site.admin(True)
    assert read(jane, site.own) == (200, None) and listed(site.root, used["id"])["state"] == "open"

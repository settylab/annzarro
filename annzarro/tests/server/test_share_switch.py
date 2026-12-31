"""Share links switched off stop at once; on again, each waits until its owner lets it go on. With the real settings, not the tests' stand-in."""
import json
import os

import pytest

from annzarro.server import share_links
from annzarro.server.core import create_app
from annzarro.tests.server import agent_keys
from annzarro.tests.server.admin_helpers import unsafe_headers
from annzarro.tests.server.share_browser import Browser
from annzarro.tests.server.test_share_routes import API, made

POLICY, KEY = "/api/v1/admin/policy", "share.links"


@pytest.fixture
def open_link(tmp_path, monkeypatch):
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent={"connections": True})
    own = os.path.join(os.path.realpath(app.config["data_dir"]), "a.zarr")
    root, jane = Browser(app, "root"), Browser(app)
    link = made(root, own)
    assert jane.post(f"{API}/open", {"token": link["token"]}).status_code == 200
    assert read(jane, own) == (200, None)
    return app, own, root, jane, link["id"]


def read(jane, own):
    reply = jane.get("/api/v1/data/obs", query_string={"dataset_path": own})
    return reply.status_code, (reply.get_json() or {}).get("reason") if reply.status_code != 200 else None


def put(root, value, key=KEY):
    return root.client.put(POLICY, data=json.dumps({key: value}), headers=unsafe_headers(root.client))


def listed(root, lid):
    return next(link for link in root.get(f"{API}/links").get_json()["links"] if link["id"] == lid)


@pytest.mark.parametrize("back", ["admins", "users", None])
def test_off_stops_a_link_and_on_again_it_waits_for_its_owner(open_link, back):
    app, own, root, jane, lid = open_link
    assert put(root, "off").status_code == 200
    assert read(jane, own)[0] == 401
    assert put(root, back).status_code == 200
    assert read(jane, own) == (401, "share_waits") and (listed(root, lid)["state"], listed(root, lid)["why"]) == ("waits", "turned_off")
    assert root.post(f"{API}/links/{lid}/go-on", {}).status_code == 200
    assert read(jane, own) == (200, None)


def test_the_links_wait_before_sharing_is_on_again_and_else_it_stays_off(open_link, monkeypatch):
    app, own, root, jane, lid = open_link

    def broken(config, mutate):
        raise OSError("no room")
    monkeypatch.setattr(share_links, "_update", broken)
    put(root, "off")
    assert put(root, "admins").status_code >= 500
    with app.app_context():
        assert share_links.mode(app.config) == "off"


def test_no_link_goes_on_while_sharing_is_off(open_link):
    app, own, root, jane, lid = open_link
    put(root, "off")
    reply = root.post(f"{API}/links/{lid}/go-on", {})
    assert (reply.status_code, reply.get_json()["reason"]) == (403, "may_not_share")
    assert listed(root, lid)["state"] == "waits"


def test_another_setting_and_the_step_between_the_two_ways_leave_links_open(open_link):
    app, own, root, jane, lid = open_link
    assert put(root, False, "panel.gene-set.links").status_code == 200 and put(root, "users").status_code == 200
    assert read(jane, own) == (200, None)


def test_a_start_with_sharing_off_lets_every_link_wait(open_link, monkeypatch):
    from annzarro.server import share_routes
    app, own, root, jane, lid = open_link
    share_routes.at_start(app)
    assert read(jane, own) == (200, None)
    monkeypatch.setitem(app.config, "share_links", "off")
    share_routes.at_start(app)
    monkeypatch.undo()
    assert listed(root, lid)["state"] == "waits" and read(jane, own) == (401, "share_waits")


@pytest.mark.parametrize("setting,held", [("admins", ("open", None)), ("off", ("waits", "turned_off"))])
def test_a_start_reads_the_setting_itself(open_link, setting, held):
    app, own, root, jane, lid = open_link
    given = {k: app.config[k] for k in ("user_file", "data_dir", "state_dir", "auth_enabled")}
    create_app({**given, "share_links": setting})
    link = share_links.read(app.config)[lid]
    assert (link["state"], link.get("why")) == held

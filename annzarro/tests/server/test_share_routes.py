"""Making, opening, listing and ending a share link over HTTP."""
import json
import os
import time

import pytest

from annzarro.server import share_links
from annzarro.tests.server.test_share_guest import site     # noqa: F401
from annzarro.tests.server.share_browser import Browser

API = "/api/v1/share"
PASSWORD = "correct horse battery"
CLOSED = "This link cannot be opened over an unprotected connection. Ask the person who sent it."


@pytest.fixture
def world(site):     # noqa: F811
    app, data = site
    return app, os.path.join(data, "a.zarr"), Browser(app, "alice"), Browser(app)


def made(alice, own, **body):
    for _ in range(10):         # "The dataset is still being read. Try again in a moment.": on a slow machine, as whoever makes one does
        reply = alice.post(f"{API}/links", body, query_string={"dataset_path": own})
        if (reply.status_code, (reply.get_json(silent=True) or {}).get("reason")) != (503, "busy"):
            break
        time.sleep(0.5)
    assert reply.status_code == 200, reply.get_data()
    return reply.get_json()


def test_a_link_is_made_and_opens_the_dataset_for_a_browser_without_an_account(world):
    app, own, alice, jane = world
    link = made(alice, own, **{"for": "Jane", "days": 3})
    assert set(link) == {"id", "token", "ends", "only_here"} and link["only_here"] is True      # the tests ask this computer by its own name
    reply = jane.post(f"{API}/open", {"token": link["token"]})
    assert reply.status_code == 200 and link["token"] not in reply.get_data(as_text=True)
    cookie = next(c for c in reply.headers.getlist("Set-Cookie") if c.startswith(share_links.COOKIE))
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie and "Path=/" in cookie
    assert jane.get("/api/v1/data/obs", query_string={"dataset_path": reply.get_json()["dataset"]}).status_code == 200


def test_only_the_first_browser_and_nothing_tells_a_wrong_token_from_a_used_one(world):
    app, own, alice, jane = world
    token = made(alice, own)["token"]
    assert jane.post(f"{API}/open", {"token": token}).status_code == 200
    second, wrong = Browser(app).post(f"{API}/open", {"token": token}), Browser(app).post(f"{API}/open", {"token": "x" * 43})
    assert second.status_code == wrong.status_code == 404 and second.get_json() == wrong.get_json()


def test_the_page_of_a_link_holds_a_button_and_nothing_of_the_dataset(world):
    app, own, alice, jane = world
    made(alice, own)
    page = jane.get("/share")
    text = page.get_data(as_text=True)
    assert page.status_code == 200 and "Open the dataset" in text and "a.zarr" not in text
    assert "no-store" in page.headers["Cache-Control"] and page.headers["Referrer-Policy"] in ("no-referrer", "same-origin")


def test_over_plain_http_from_elsewhere_there_is_no_button_and_a_token_that_came_ends_its_link(world, monkeypatch):
    app, own, alice, _ = world
    link = made(alice, own)
    far = Browser(app, address="192.0.2.7")
    text = far.get("/share").get_data(as_text=True)
    assert CLOSED in text and "Open the dataset" not in text
    reply = far.post(f"{API}/open", {"token": link["token"]})
    assert (reply.status_code, reply.get_json()["error"]) == (403, CLOSED)
    assert Browser(app).post(f"{API}/open", {"token": link["token"]}).status_code == 404         # it crossed the network: used up
    monkeypatch.setattr("annzarro.server.share_policy.plain_http", lambda config: True)
    assert "Open the dataset" in far.get("/share").get_data(as_text=True)
    assert far.post(f"{API}/open", {"token": made(alice, own)["token"]}).status_code == 200


def test_no_link_is_made_whose_address_would_be_plain_http(world):
    app, own, alice, _ = world
    name = app.config.get("SESSION_COOKIE_NAME", "session")
    alice.client.set_cookie(name, alice.client.get_cookie(name).value, domain="lab.example")
    reply = alice.post(f"{API}/links", {}, query_string={"dataset_path": own}, headers={"Host": "lab.example"})
    assert (reply.status_code, reply.get_json()["reason"]) == (403, "unprotected")
    assert "server.share_links_http" in reply.get_json()["error"]


@pytest.mark.parametrize("name", ["bob", None])
def test_who_may_not_share_makes_none(world, name):
    app, own, alice, _ = world
    reply = Browser(app, name).post(f"{API}/links", {}, query_string={"dataset_path": own})
    assert reply.status_code == (403 if name else 401)
    assert share_links_of(app) == {}


def share_links_of(app):
    with app.app_context():
        return share_links.read(app.config)


def test_a_guest_makes_and_sees_no_links(world):
    app, own, alice, jane = world
    jane.post(f"{API}/open", {"token": made(alice, own)["token"]})
    assert jane.get(f"{API}/links").status_code == 404
    assert jane.post(f"{API}/links", {}, query_string={"dataset_path": own}).status_code == 404


def test_no_link_to_a_dataset_outside_the_data_folders_or_on_the_web(world, tmp_path):
    app, own, alice, _ = world
    outside = tmp_path / "outside.zarr"
    outside.mkdir()
    for path in (str(outside), "https://example.org/a.zarr", os.path.dirname(own)):
        assert alice.post(f"{API}/links", {}, query_string={"dataset_path": path}).status_code in (400, 403, 404), path
    assert share_links_of(app) == {}


def test_the_list_tells_the_owner_and_never_the_token(world):
    app, own, alice, jane = world
    link = made(alice, own, **{"for": "Jane"})
    jane.post(f"{API}/open", {"token": link["token"]})
    reply = alice.get(f"{API}/links")
    row, = reply.get_json()["links"]
    assert (row["id"], row["for"], row["state"], row["opened"], row["first_only"]) == (link["id"], "Jane", "open", 1, True)
    assert row["dataset"] == "a.zarr" and row["ends"] > row["made"]
    stored = json.dumps(share_links_of(app))
    for text in (reply.get_data(as_text=True), stored):
        assert link["token"] not in text
    assert Browser(app, "bob").get(f"{API}/links").get_json()["links"] == []


def test_an_administrators_list_tells_their_own_links_from_those_of_others(world):
    app, own, alice, _ = world
    root = Browser(app, "root")
    hers, theirs = made(alice, own)["id"], made(root, own)["id"]
    rows = lambda who: {link["id"]: (link["owner"], link["mine"]) for link in who.get(f"{API}/links").get_json()["links"]}     # noqa: E731
    assert rows(root) == {hers: ("alice", False), theirs: ("root", True)} and rows(alice) == {hers: ("alice", True)}


def test_a_new_account_with_a_removed_ones_name_does_not_see_its_links(world):
    app, own, alice, _ = world
    old, manager = made(alice, own)["id"], app.auth_manager
    listed = lambda who: [(link["id"], link.get("mine")) for link in who.get(f"{API}/links").get_json()["links"]]     # noqa: E731
    assert manager.set_password("alice", "another " + PASSWORD) and manager.set_password("alice", PASSWORD)
    assert [lid for lid, _ in listed(Browser(app, "alice"))] == [old], "a new password makes nobody another"
    assert manager.remove_user("alice") and manager.create_user("alice", PASSWORD)
    assert listed(Browser(app, "alice")) == []
    assert listed(Browser(app, "root")) == [(old, False)]


def test_the_end_holds_at_once_and_is_the_owners_or_an_administrators(world):
    app, own, alice, jane = world
    link = made(alice, own)
    jane.post(f"{API}/open", {"token": link["token"]})
    assert Browser(app, "bob").post(f"{API}/links/{link['id']}/end", {}).status_code == 404
    assert jane.get("/api/v1/data/obs", query_string={"dataset_path": own}).status_code == 200
    assert alice.post(f"{API}/links/{link['id']}/end", {}).status_code == 200
    assert jane.get("/api/v1/data/obs", query_string={"dataset_path": own}).get_json()["reason"] == "share_ended"


def test_an_administrator_ends_all_links_and_nobody_else_does(world):
    app, own, alice, jane = world
    made(alice, own), made(alice, own)
    assert alice.post(f"{API}/end-all", {}).status_code == 403
    reply = Browser(app, "root").post(f"{API}/end-all", {})
    assert (reply.status_code, reply.get_json()) == (200, {"ended": 2, "owners": {"alice": 2}})
    assert {link["state"] for link in share_links_of(app).values()} == {share_links.ENDED}


def test_somebody_signed_in_stays_so_and_does_not_use_the_link_up(world):
    app, own, alice, jane = world
    token = made(alice, own)["token"]
    reply = Browser(app, "bob").post(f"{API}/open", {"token": token})
    assert (reply.status_code, reply.get_json()["reason"]) == (409, "signed_in") and "Set-Cookie" not in reply.headers
    assert jane.post(f"{API}/open", {"token": token}).status_code == 200


def test_a_second_link_in_a_browser_is_opened_only_when_the_first_is_given_up(world):
    app, own, alice, jane = world
    first, second = made(alice, own), made(alice, own)
    assert jane.post(f"{API}/open", {"token": first["token"]}).status_code == 200
    reply = jane.post(f"{API}/open", {"token": second["token"]})
    assert (reply.status_code, reply.get_json()["reason"]) == (409, "another_open") and not reply.headers.getlist("Set-Cookie")
    assert jane.get("/api/v1/data/obs", query_string={"dataset_path": own}).status_code == 200
    opened = {link["id"]: link["opened"] for link in alice.get(f"{API}/links").get_json()["links"]}
    assert opened == {first["id"]: 1, second["id"]: 0}, "nothing is used up"
    assert jane.post(f"{API}/open", {"token": second["token"], "instead": True}).status_code == 200
    alice.post(f"{API}/links/{second['id']}/end", {})
    assert jane.post(f"{API}/open", {"token": made(alice, own)["token"]}).status_code == 200, "one that is over is nothing to give up"


@pytest.mark.parametrize("first_only", [True, False])
def test_the_same_link_again_in_the_browser_that_has_it_opens_and_uses_nothing_up(world, first_only):
    app, own, alice, jane = world
    link = made(alice, own, first_only=first_only)
    first = jane.post(f"{API}/open", {"token": link["token"]})
    again = [jane.post(f"{API}/open", {"token": link["token"]}) for _ in range(2)]
    assert [reply.status_code for reply in again] == [200, 200]
    assert all(reply.get_json() == first.get_json() and not reply.headers.getlist("Set-Cookie") for reply in again)
    listed = lambda: next(one for one in alice.get(f"{API}/links").get_json()["links"] if one["id"] == link["id"])     # noqa: E731
    assert listed()["opened"] == 1
    with app.app_context():
        assert share_links.hold(app.config, link["id"], "replaced")
    held = jane.post(f"{API}/open", {"token": link["token"]})
    assert held.status_code == 409 and held.get_json() == {"error": "This link is on hold. Ask the person who sent it.", "reason": "share_waits"}


@pytest.mark.parametrize("over", ["used", "ended", "wrong"])
def test_a_link_that_opens_nothing_does_not_ask_for_the_one_that_is_open(world, over):
    app, own, alice, jane = world
    assert jane.post(f"{API}/open", {"token": made(alice, own)["token"]}).status_code == 200
    other = made(alice, own)
    if over == "used":
        assert Browser(app).post(f"{API}/open", {"token": other["token"]}).status_code == 200
    elif over == "ended":
        alice.post(f"{API}/links/{other['id']}/end", {})
    for more in ({}, {"instead": True}):
        reply = jane.post(f"{API}/open", {"token": "x" * 43 if over == "wrong" else other["token"], **more})
        assert (reply.status_code, reply.get_json()["reason"]) == (404, "not_open") and not reply.headers.getlist("Set-Cookie")
    assert jane.get("/api/v1/data/obs", query_string={"dataset_path": own}).status_code == 200


def test_a_sign_in_takes_the_guests_cookie_away(world):
    app, own, alice, jane = world
    jane.post(f"{API}/open", {"token": made(alice, own)["token"]})
    reply = jane.sign_in("bob")
    assert any(c.startswith(share_links.COOKIE) and "Max-Age=0" in c for c in reply.headers.getlist("Set-Cookie"))


@pytest.mark.parametrize("body", [{}, {"token": None}, {"token": "x" * 43}])
def test_without_a_links_token_nothing_opens_and_no_cookie_is_given(world, body):
    reply = Browser(world[0]).post(f"{API}/open", body)
    assert (reply.status_code, reply.get_json()["reason"]) == (404, "not_open") and not reply.headers.getlist("Set-Cookie")


def test_tries_are_counted_for_each_address(world):
    app, *_ = world
    tries = [Browser(app).post(f"{API}/open", {"token": "x" * 43}).status_code for _ in range(40)]
    assert tries[0] == 404 and tries[-1] == 429


@pytest.mark.parametrize("body", [{"days": 0}, {"days": 31}, {"days": "7"}, {"for": 5}, {"for": "x" * 300}, {"first_only": "yes"}, {"more": 1}])
def test_a_request_that_is_not_understood_makes_no_link(world, body):
    app, own, alice, _ = world
    assert alice.post(f"{API}/links", body, query_string={"dataset_path": own}).status_code == 400
    assert share_links_of(app) == {}


@pytest.mark.parametrize("who", ["bob", None])
@pytest.mark.parametrize("sent", [{"Origin": "https://elsewhere.example"}, {"Origin": "null"}, {"Sec-Fetch-Site": "cross-site"},
                                  {"Referer": "https://elsewhere.example/"}, {"Referer": "http://localhost/share"}, {}],
                         ids=["another site", "null", "fetched from another site", "a page of another site", "no origin", "nothing"])
def test_a_press_that_does_not_come_from_the_links_page_is_refused_signed_in_or_not(world, who, sent):
    app, own, alice, jane = world
    token = made(alice, own)["token"]
    browser = Browser(app, who)
    reply = browser.client.post(f"{API}/open", json={"token": token}, headers={"X-AnnZarro-CSRF": "", **sent})
    assert (reply.status_code, reply.get_json()["reason"]) == (403, "csrf_failed") and "Set-Cookie" not in reply.headers
    assert jane.post(f"{API}/open", {"token": token}).status_code == 200, "it was not used up"


def test_the_links_page_does_not_know_that_somebody_is_signed_in_and_they_are_told(world):
    app, own, alice, _ = world
    reply = Browser(app, "alice").post(f"{API}/open", {"token": made(alice, own)["token"]}, headers={"X-AnnZarro-CSRF": ""})
    assert (reply.status_code, reply.get_json()["reason"]) == (409, "signed_in")


def test_another_site_opens_no_link(world):
    app, own, alice, jane = world
    token = made(alice, own)["token"]
    assert jane.post(f"{API}/open", {"token": token}, headers={"Origin": "https://elsewhere.example"}).status_code == 403
    assert jane.post(f"{API}/open", {"token": token}).status_code == 200

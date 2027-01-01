"""A yes to replace or to delete a panel set of a dataset is for the one the user was asked about. How they came there: two pages show the same list,
one of them saves, and the other one answers its question afterwards."""
import pytest

from annzarro.core import dataset_panel_sets as ps
from annzarro.tests.core.panel_sets_store import sample_set
from annzarro.tests.server.test_dataset_panel_sets_routes import BASE, KINDS, make_client, no_clone, post, q, write_on  # noqa: F401


def listed(client, store, key="A"):
    return next((s for s in client.get(BASE, query_string=q(store)).get_json()["sets"] if s["key"] == key), None)


def save(client, store, stamp, overwrite=False, name="A", **more):
    return post(client, "save", store, {"name": name, "set": sample_set(name, timestamp=stamp), "overwrite": overwrite, **more})


@pytest.fixture(params=KINDS)
def two_pages(request, tmp_path):
    app, client, store = make_client(tmp_path, request.param, {"A": sample_set("A", timestamp="2026-01-01T00:00:00Z")}, **write_on())
    return client, app.test_client(), store


def test_a_yes_to_replace_is_for_the_set_that_was_asked_about(two_pages):
    one, other, store = two_pages
    asked = listed(one, store)["version"]
    assert save(other, store, "2026-01-02T00:00:00Z", listed(other, store)["version"]).status_code == 200
    now = listed(other, store)["version"]
    refused = save(one, store, "2026-01-03T00:00:00Z", asked)
    assert (refused.status_code, refused.get_json().get("reason"), refused.get_json().get("version")) == (409, "exists", now)
    assert listed(one, store)["timestamp"].startswith("2026-01-02")
    assert save(one, store, "2026-01-03T00:00:00Z", now).status_code == 200, "asked about the one that stands there: replaced"
    assert listed(one, store)["timestamp"].startswith("2026-01-03")


def test_a_yes_to_delete_is_for_the_set_that_was_asked_about(two_pages):
    one, other, store = two_pages
    asked = listed(one, store)["version"]
    assert save(other, store, "2026-01-02T00:00:00Z", True).status_code == 200
    refused = post(one, "delete", store, {"key": "A", "version": asked})
    now = listed(one, store)
    assert (refused.status_code, refused.get_json().get("reason"), refused.get_json().get("version")) == (409, "exists", now["version"])
    assert now["timestamp"].startswith("2026-01-02")
    assert post(one, "delete", store, {"key": "A", "version": now["version"]}).status_code == 200 and listed(one, store) is None


def test_a_set_that_could_not_be_read_is_replaced_and_deleted_as_that_alone(two_pages, monkeypatch):
    one, other, store = two_pages
    real = ps._text_of

    def broken(node, limit):
        return ("unreadable", None, 10) if limit == ps.MAX_SET_BYTES else real(node, limit)
    monkeypatch.setattr(ps, "_text_of", broken)
    assert listed(one, store)["version"] == "unreadable"
    monkeypatch.setattr(ps, "_text_of", real)
    for answer in (post(one, "delete", store, {"key": "A", "version": "unreadable"}), save(one, store, "2026-01-03T00:00:00Z", "unreadable")):
        assert (answer.status_code, answer.get_json().get("reason")) == (409, "exists"), "one that can be read stands there now"
    monkeypatch.setattr(ps, "_text_of", broken)
    assert post(one, "delete", store, {"key": "A", "version": "unreadable"}).status_code == 200


def test_two_sets_that_are_no_panel_sets_are_told_apart_by_their_text(two_pages, monkeypatch):
    """How they come there: two sets of a newer AnnZarro, one after the other; this one can read their text and not use it."""
    one, other, store = two_pages

    def of_a_newer_one(text, key):
        raise ps.PanelSetError("newer", "no")
    monkeypatch.setattr(ps, "_parse", of_a_newer_one)
    asked = listed(one, store)
    assert asked["problem"] == "newer" and asked["version"] != "unreadable"
    assert save(other, store, "2026-01-02T00:00:00Z", True).status_code == 200
    now = listed(one, store)["version"]
    refused = post(one, "delete", store, {"key": "A", "version": asked["version"]})
    assert (refused.status_code, refused.get_json().get("version")) == (409, now)
    assert post(one, "delete", store, {"key": "A", "version": now}).status_code == 200


def test_a_set_that_is_gone_is_saved_as_a_new_one_and_a_delete_says_so(two_pages):
    one, other, store = two_pages
    asked = listed(one, store)["version"]
    assert post(other, "delete", store, {"key": "A"}).status_code == 200
    gone = post(one, "delete", store, {"key": "A", "version": asked})
    assert (gone.status_code, gone.get_json().get("reason")) == (404, "not_found")
    saved = save(one, store, "2026-01-03T00:00:00Z", asked)
    assert saved.status_code == 200 and saved.get_json()["created"] is True


def test_a_name_in_another_form_is_compared_with_the_set_it_would_replace(two_pages):
    one, other, store = two_pages
    asked = listed(one, store)["version"]
    assert save(other, store, "2026-01-02T00:00:00Z", True).status_code == 200
    assert save(one, store, "2026-01-03T00:00:00Z", asked, name=" a ").status_code == 409
    assert save(one, store, "2026-01-03T00:00:00Z", listed(one, store)["version"], name=" a ").get_json()["key"] == "A"


def test_the_same_content_saved_again_is_the_same_set(two_pages):
    """To the last byte: what was asked about is what stands there."""
    one, other, store = two_pages
    assert save(one, store, "2026-01-02T00:00:00Z", True).status_code == 200
    asked = listed(one, store)["version"]
    assert save(other, store, "2026-01-02T00:00:00Z", True).status_code == 200
    assert listed(one, store)["version"] == asked and save(one, store, "2026-01-03T00:00:00Z", asked).status_code == 200


def test_without_a_version_it_is_as_before(two_pages):
    one, other, store = two_pages
    taken = save(one, store, "2026-01-02T00:00:00Z")
    assert (taken.status_code, taken.get_json().get("reason"), taken.get_json().get("version")) == (409, "exists", listed(one, store)["version"])
    assert save(one, store, "2026-01-02T00:00:00Z", True).status_code == 200
    assert post(one, "delete", store, {"key": "A"}).status_code == 200


@pytest.mark.parametrize("route, body", [("save", {"name": "A", "set": sample_set("A"), "overwrite": 1}), ("save", {"name": "A", "set": sample_set("A"), "overwrite": ""}),
                                         ("save", {"name": "New", "set": sample_set("New"), "overwrite": "yes"}), ("delete", {"key": "A", "version": 1}), ("delete", {"key": "A", "version": "x"})])
def test_what_is_no_version_is_refused_and_nothing_is_written(two_pages, route, body):
    one, _, store = two_pages
    before = listed(one, store)
    assert post(one, route, store, body).status_code == 400 and listed(one, store) == before


def test_the_question_about_a_file_without_locks_keeps_the_version(tmp_path, monkeypatch):
    from annzarro.core import h5ad_panel_sets
    _, client, store = make_client(tmp_path, "h5ad", {"A": sample_set("A")}, **write_on())
    monkeypatch.setattr(h5ad_panel_sets, "lock_state", lambda *a, **k: "undetectable")
    assert save(client, store, "2026-01-02T00:00:00Z", "0" * 32).get_json().get("reason") == "confirm_needed"
    assert save(client, store, "2026-01-02T00:00:00Z", "0" * 32, confirm_unlocked=True).get_json().get("reason") == "exists"
    assert save(client, store, "2026-01-02T00:00:00Z", listed(client, store)["version"], confirm_unlocked=True).status_code == 200

"""What every body-bearing page route of the agent interface answers to each kind of body, pinned on the code as it stands.

A later refactor (a declared shape in place of the hand checks) must not change a status code, an error code or a response key. So
each case here names the exact HTTP status and the exact ``{"error": code}``. Where today's behaviour is odd it is pinned as it is and
the test says so: "SURPRISE" marks a body that is taken, or a failure that is not a 4xx, which a refactor may only change on purpose.

Routes: ``page_routes`` (allow, level, scope in its three forms, pause-all, PUT view), ``proposal_routes`` (accept, decline, result),
``render_routes`` (consent, claim, heartbeat, put_panel). Pure validators are called directly too: ``page_routes.view_upload`` and
``proposal_form.accept_body | decline_body | result_body``.

The app runs without sign-in (the owner token path): the sign-in path hashes a password with scrypt, which does not fit the 4 GiB
address-space limit these tests are run under, and the bodies are read the same way on both paths.
"""
import hashlib

import pytest

from annzarro.tests.server.agent_helpers import PAGE_ID, Page, kept, make_world, upload
from annzarro.server.agent import grants, limits, proposal_form as form, renders
from annzarro.server.agent import page_routes
from annzarro.tests.server.test_agent_proposals import World
from annzarro.tests.server.test_agent_renders import CLAIM, Env, png, uri

SHA = hashlib.sha256(b"SAMPLE_A").hexdigest()
PAGE = PAGE_ID
GRANT_KEYS = {"every", "marks", "agent_calls", "created", "datasets", "expires", "id", "last_address", "last_used", "level", "level_page", "max_level", "name", "paused",
              "scopes", "see_view", "status", "version"}


@pytest.fixture(autouse=True)
def _unmetered(monkeypatch):
    limits.reset()
    monkeypatch.setattr(limits, "take", lambda *a, **k: None)
    yield
    limits.reset()


@pytest.fixture
def app_page(tmp_path):
    app = make_world(tmp_path, auth=False)
    return app, Page(app)


def refused(reply, http, code, **more):
    assert (reply.status_code, reply.get_json()) == (http, {"error": code, **more}), reply.get_data(as_text=True)


def pending(page):
    return page.pair()[1]


def allowed(page, **extra):
    gid = pending(page)
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": False, **extra}).status_code == 200
    return gid


# ---- allow ------------------------------------------------------------------------------------------------------------------------

def test_allow_valid_body_answers_the_public_grant(app_page):
    _, page = app_page
    gid = pending(page)
    reply = page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr", "b.zarr"], "see_view": True})
    body = reply.get_json()
    assert reply.status_code == 200 and set(body) == GRANT_KEYS | {"dataset_names"}
    assert (body["id"], body["status"], body["datasets"], body["see_view"]) == (gid, "allowed", [kept(page, "a.zarr"), kept(page, "b.zarr")], True)


def test_allow_see_view_is_optional_and_defaults_to_false(app_page):
    _, page = app_page
    reply = page.post(f"grants/{pending(page)}/allow", {"datasets": ["a.zarr"]})
    assert reply.status_code == 200 and reply.get_json()["see_view"] is False


def test_allow_takes_unknown_keys_silently(app_page):
    """SURPRISE: no unknown-key check on allow; the extra key is dropped and the grant is allowed."""
    _, page = app_page
    reply = page.post(f"grants/{pending(page)}/allow", {"datasets": ["a.zarr"], "zzz": 1})
    assert reply.status_code == 200 and set(reply.get_json()) == GRANT_KEYS | {"dataset_names"}


def test_allow_dedupes_the_datasets_it_is_given(app_page):
    _, page = app_page
    reply = page.post(f"grants/{pending(page)}/allow", {"datasets": ["a.zarr", "a.zarr", "b.zarr"]})
    assert reply.status_code == 200 and reply.get_json()["datasets"] == [kept(page, "a.zarr"), kept(page, "b.zarr")]


@pytest.mark.parametrize("datasets", [None, [], "a.zarr", 1, {"a.zarr": 1}, [1], ["a.zarr", None], ["a.zarr", ["b.zarr"]], ["nope.zarr"],
                                      ["a.zarr", "nope.zarr"], ["../a.zarr"], [""]])
def test_allow_refuses_a_datasets_list_that_is_not_acceptable(app_page, datasets):
    _, page = app_page
    body = {} if datasets is None else {"datasets": datasets}
    refused(page.post(f"grants/{pending(page)}/allow", body), 400, "bad_datasets", **({"refused": ["nope.zarr"]} if datasets == ["a.zarr", "nope.zarr"] else {}))


def test_allow_at_the_limit_of_50_datasets(app_page):
    _, page = app_page
    assert page_routes.MAX_DATASETS == 50
    refused(page.post(f"grants/{pending(page)}/allow", {"datasets": ["a.zarr"] * 51}), 400, "bad_datasets")
    ok = page.post(f"grants/{pending(page)}/allow", {"datasets": ["a.zarr"] * 50})
    assert ok.status_code == 200 and ok.get_json()["datasets"] == [kept(page, "a.zarr")]
    refused(page.post(f"grants/{pending(page)}/allow", {"datasets": ["a.zarr"] * 49 + ["nope.zarr"]}), 400, "bad_datasets", refused=["nope.zarr"])


@pytest.mark.parametrize("see_view", ["yes", 1, 0, None, [], {}, "true"])
def test_allow_refuses_a_see_view_that_is_not_a_bool(app_page, see_view):
    _, page = app_page
    refused(page.post(f"grants/{pending(page)}/allow", {"datasets": ["a.zarr"], "see_view": see_view}), 400, "bad_see_view")


def test_allow_checks_the_datasets_before_see_view_and_the_body_before_the_grant(app_page):
    _, page = app_page
    refused(page.post(f"grants/{pending(page)}/allow", {"datasets": [], "see_view": "yes"}), 400, "bad_datasets")
    refused(page.post("grants/0123456789abcdef/allow", {"datasets": []}), 400, "bad_datasets")
    refused(page.post("grants/0123456789abcdef/allow", {"datasets": ["a.zarr"]}), 404, "not_found")


@pytest.mark.parametrize("body", [[], "text", 5, None])
def test_allow_reads_a_body_that_is_not_an_object_as_empty(app_page, body):
    """SURPRISE: ``guard.body`` turns a non-object (or no body) into ``{}``, so these are 'no datasets', not 'bad_request'."""
    _, page = app_page
    gid = pending(page)
    reply = page.client.post(f"/api/v1/agent/grants/{gid}/allow", headers=page.headers, json=body) if body is not None else \
        page.client.post(f"/api/v1/agent/grants/{gid}/allow", headers=page.headers)
    refused(reply, 400, "bad_datasets")


def test_allow_an_unparsable_body_is_read_as_empty_too(app_page):
    _, page = app_page
    reply = page.client.post(f"/api/v1/agent/grants/{pending(page)}/allow", headers=page.headers, data="{not json", content_type="application/json")
    refused(reply, 400, "bad_datasets")


def test_a_json_nested_too_deep_is_bad_request(app_page):
    _, page = app_page
    deep = "[" * 5000 + "]" * 5000
    reply = page.client.post(f"/api/v1/agent/grants/{pending(page)}/allow", headers=page.headers, data=deep, content_type="application/json")
    refused(reply, 400, "bad_request")


# ---- the trailing newline: a pattern ends where the text ends ----------------------------------------------------------------------

def test_a_page_id_or_hash_with_a_trailing_newline_is_refused_by_every_pattern():
    """``$`` is the end of the text, as the page's regexes and JSON Schema read it: ``PAGE + "\\n"`` and ``SHA + "\\n"`` are no ids (deviation 3:
    the server used to take them and store 17 and 65 characters)."""
    assert page_routes.view_upload(_view(page=PAGE + "\n")) is None
    assert form.accept_body({"sha256": SHA + "\n", "page": PAGE}) is None
    assert form.accept_body({"sha256": SHA, "page": PAGE + "\n"}) is None
    assert form.result_body({"sha256": SHA, "page": PAGE + "\n", "phase": "preview"}) is None
    assert form.accept_body({"sha256": SHA + "\n\n", "page": PAGE}) is None


def test_level_page_with_a_trailing_newline_is_bad_level(app_page):
    _, page = app_page
    reply = _level(page, allowed(page), {"level": "add", "page": PAGE + "\n"})
    refused(reply, 400, "bad_level")


# ---- level ------------------------------------------------------------------------------------------------------------------------

def _level(page, gid, body):
    return page.post(f"grants/{gid}/level", body)


def test_level_valid_body_answers_the_public_grant(app_page):
    _, page = app_page
    gid = allowed(page)
    reply = _level(page, gid, {"level": "add", "page": PAGE})
    body = reply.get_json()
    assert reply.status_code == 200 and set(body) == GRANT_KEYS | {"dataset_names"} and body["level"] == "add" and body["level_page"] == PAGE


@pytest.mark.parametrize("level", ["ask", "add", "change"])
def test_level_takes_every_level_of_the_ladder(app_page, level):
    _, page = app_page
    reply = _level(page, allowed(page), {"level": level, "page": PAGE})
    assert reply.status_code == 200 and reply.get_json()["level"] == level


def test_level_renew_true_and_false_are_both_bools(app_page):
    _, page = app_page
    gid = allowed(page)
    assert _level(page, gid, {"level": "add", "page": PAGE, "renew": True}).status_code == 200
    assert _level(page, gid, {"level": "add", "page": PAGE, "renew": False}).status_code == 200


@pytest.mark.parametrize("body", [
    {}, [], {"level": "add"}, {"page": PAGE},
    {"level": "none", "page": PAGE}, {"level": "ADD", "page": PAGE}, {"level": "", "page": PAGE}, {"level": None, "page": PAGE},
    {"level": 1, "page": PAGE}, {"level": ["add"], "page": PAGE}, {"level": {"a": 1}, "page": PAGE},
    {"level": "add", "page": PAGE[:15]}, {"level": "add", "page": PAGE + "0"}, {"level": "add", "page": PAGE.upper()},
    {"level": "add", "page": "g" * 16}, {"level": "add", "page": ""}, {"level": "add", "page": None}, {"level": "add", "page": 1234567},
    {"level": "add", "page": [PAGE]},     {"level": "add", "page": PAGE, "renew": "yes"}, {"level": "add", "page": PAGE, "renew": 1}, {"level": "add", "page": PAGE, "renew": None},
    {"level": "add", "page": PAGE, "renew": 0}, {"level": "add", "page": PAGE, "extra": 1},
])
def test_level_refuses_every_malformed_body_with_one_code(app_page, body):
    """Every failure of the body is the one answer ``bad_level`` 400, whichever field or kind of fault."""
    _, page = app_page
    refused(_level(page, allowed(page), body), 400, "bad_level")


def test_level_page_id_is_exactly_16_lowercase_hex(app_page):
    _, page = app_page
    gid = allowed(page)
    assert _level(page, gid, {"level": "ask", "page": "0123456789abcdef"}).status_code == 200
    assert _level(page, gid, {"level": "ask", "page": "ffffffffffffffff"}).status_code == 200
    refused(_level(page, gid, {"level": "ask", "page": "0123456789abcde"}), 400, "bad_level")
    refused(_level(page, gid, {"level": "ask", "page": "0123456789abcdeff"}), 400, "bad_level")
    refused(_level(page, gid, {"level": "ask", "page": "0123456789abcdeF"}), 400, "bad_level")


def test_level_body_is_checked_before_the_grant(app_page):
    _, page = app_page
    refused(_level(page, "0123456789abcdef", {"level": "x", "page": PAGE}), 400, "bad_level")
    refused(_level(page, "0123456789abcdef", {"level": "add", "page": PAGE}), 404, "not_found")


def test_level_of_a_grant_not_yet_allowed_is_refused_after_the_body_passes(app_page):
    _, page = app_page
    reply = _level(page, pending(page), {"level": "add", "page": PAGE})
    assert reply.status_code != 200 and "error" in reply.get_json()


# ---- scope: add -------------------------------------------------------------------------------------------------------------------

def _scope(page, gid, body):
    return page.post(f"grants/{gid}/scope", body)


def test_scope_add_valid_body_gives_the_dataset(app_page):
    _, page = app_page
    gid = allowed(page)
    reply = _scope(page, gid, {"dataset": "b.zarr", "add": True})
    assert reply.status_code == 200 and set(reply.get_json()) == GRANT_KEYS | {"dataset_names"} and reply.get_json()["datasets"] == [kept(page, "a.zarr"), kept(page, "b.zarr")]


def test_scope_add_of_a_dataset_it_has_is_a_200_no_op(app_page):
    _, page = app_page
    gid = allowed(page)
    reply = _scope(page, gid, {"dataset": "a.zarr", "add": True})
    assert reply.status_code == 200 and reply.get_json()["datasets"] == [kept(page, "a.zarr")]


@pytest.mark.parametrize("add", [False, 1, 0, "true", "yes", None, [], [True], {}])
def test_scope_add_only_true_adds(app_page, add):
    _, page = app_page
    refused(_scope(page, allowed(page), {"dataset": "b.zarr", "add": add}), 400, "bad_scope")


@pytest.mark.parametrize("body", [
    {"add": True}, {"dataset": 1, "add": True}, {"dataset": None, "add": True}, {"dataset": ["b.zarr"], "add": True},
    {"dataset": "b.zarr", "add": True, "images": "on"}, {"dataset": "b.zarr", "add": True, "values": True},
    {"dataset": "b.zarr", "add": True, "see_view": True}, {"dataset": "b.zarr", "add": True, "zzz": 1},
])
def test_scope_add_takes_exactly_dataset_and_add(app_page, body):
    _, page = app_page
    refused(_scope(page, allowed(page), body), 400, "bad_scope")


def test_scope_add_of_a_dataset_the_user_cannot_open_is_not_found(app_page):
    _, page = app_page
    refused(_scope(page, allowed(page), {"dataset": "nope.zarr", "add": True}), 404, "not_found")
    refused(_scope(page, allowed(page), {"dataset": "", "add": True}), 404, "not_found")


def test_scope_add_checks_the_body_before_the_grant(app_page):
    _, page = app_page
    refused(_scope(page, "0123456789abcdef", {"dataset": "b.zarr", "add": True, "x": 1}), 400, "bad_scope")
    refused(_scope(page, "0123456789abcdef", {"dataset": "b.zarr", "add": True}), 404, "not_found")


# ---- scope: see_view alone --------------------------------------------------------------------------------------------------------

def test_scope_see_view_alone_sets_and_clears_the_tick(app_page):
    _, page = app_page
    gid = allowed(page)
    on = _scope(page, gid, {"see_view": True})
    assert on.status_code == 200 and set(on.get_json()) == GRANT_KEYS | {"dataset_names"} and on.get_json()["see_view"] is True
    off = _scope(page, gid, {"see_view": False})
    assert off.status_code == 200 and off.get_json()["see_view"] is False


@pytest.mark.parametrize("see_view", ["yes", 1, 0, None, [], "true"])
def test_scope_see_view_must_be_a_bool(app_page, see_view):
    """The bool check is made by the grants layer here, not by the route: its answer is a 400 with its own code."""
    _, page = app_page
    refused(_scope(page, allowed(page), {"see_view": see_view}), 400, "bad_see_view")


@pytest.mark.parametrize("body", [{"see_view": True, "zzz": 1}, {"see_view": False, "images": "ask"}, {"see_view": True, "values": True},
                                  {"see_view": True, "page": PAGE}])
def test_scope_see_view_alone_takes_nothing_else(app_page, body):
    _, page = app_page
    refused(_scope(page, allowed(page), body), 400, "bad_scope")


def test_scope_with_a_dataset_and_see_view_is_the_images_form_and_sets_nothing_to_set(app_page):
    """SURPRISE: with ``dataset`` present the see_view key is not read at all; with no images or values it is ``nothing_to_set``."""
    _, page = app_page
    gid = allowed(page)
    refused(_scope(page, gid, {"dataset": "a.zarr", "see_view": True}), 400, "nothing_to_set")
    ok = _scope(page, gid, {"dataset": "a.zarr", "see_view": True, "images": "ask"})
    assert ok.status_code == 200 and ok.get_json()["see_view"] is False, "see_view was ignored"


# ---- scope: images and values -----------------------------------------------------------------------------------------------------

def test_scope_images_valid_body_answers_the_public_grant(app_page):
    _, page = app_page
    gid = allowed(page)
    reply = _scope(page, gid, {"dataset": "a.zarr", "images": "on"})
    assert reply.status_code == 200 and set(reply.get_json()) == GRANT_KEYS | {"dataset_names"} and reply.get_json()["scopes"][kept(page, "a.zarr")]["images"] == "on"
    assert _scope(page, gid, {"dataset": "a.zarr", "images": "off"}).get_json()["scopes"][kept(page, "a.zarr")]["images"] == "off"
    assert _scope(page, gid, {"dataset": "a.zarr", "images": "ask"}).get_json()["scopes"][kept(page, "a.zarr")]["images"] == "ask"


def test_scope_takes_unknown_keys_beside_images_silently(app_page):
    """SURPRISE: the images/values form has no unknown-key check (the add and see_view forms have one)."""
    _, page = app_page
    reply = _scope(page, allowed(page), {"dataset": "a.zarr", "images": "ask", "zzz": 1, "page": PAGE})
    assert reply.status_code == 200


@pytest.mark.parametrize("images", ["yes", "ON", "", 1, True, False, ["on"], {}])
def test_scope_images_outside_on_ask_off_is_bad_images(app_page, images):
    _, page = app_page
    refused(_scope(page, allowed(page), {"dataset": "a.zarr", "images": images}), 400, "bad_images")


def test_scope_images_null_with_nothing_else_is_nothing_to_set(app_page):
    _, page = app_page
    refused(_scope(page, allowed(page), {"dataset": "a.zarr", "images": None}), 400, "nothing_to_set")


@pytest.mark.parametrize("body", [{}, {"images": "on"}, {"dataset": None}, {"dataset": 1, "images": "on"}, {"dataset": ["a.zarr"], "images": "on"},
                                  {"values": True}, {"dataset": {"a": 1}, "values": True}])
def test_scope_without_a_string_dataset_is_bad_dataset(app_page, body):
    _, page = app_page
    refused(_scope(page, allowed(page), body), 400, "bad_dataset")


def test_scope_a_dataset_the_grant_does_not_hold_is_dataset_not_in_grant(app_page):
    _, page = app_page
    refused(_scope(page, allowed(page), {"dataset": "b.zarr", "images": "ask"}), 404, "dataset_not_in_grant")
    refused(_scope(page, allowed(page), {"dataset": "", "images": "ask"}), 404, "dataset_not_in_grant")


def test_scope_values_while_the_site_has_them_off_is_values_not_offered(tmp_path):
    # the site's switch set off explicitly: without sign-in agent.values defaults to on (Q33 (a))
    page = Page(make_world(tmp_path, auth=False, agent={"connections": True, "values": False}))
    refused(_scope(page, allowed(page), {"dataset": "a.zarr", "values": True}), 403, "values_not_offered")


def test_scope_values_with_the_site_switch_on(tmp_path):
    app = make_world(tmp_path, auth=False, agent={"connections": True, "values": True})
    page = Page(app)
    gid = allowed(page)
    on = _scope(page, gid, {"dataset": "a.zarr", "values": True})
    assert on.status_code == 200 and on.get_json()["scopes"][kept(page, "a.zarr")]["values"] is True
    assert _scope(page, gid, {"dataset": "a.zarr", "values": False}).get_json()["scopes"][kept(page, "a.zarr")]["values"] is False
    for bad in ("yes", 1, 0, "true", [], {}):
        refused(_scope(page, gid, {"dataset": "a.zarr", "values": bad}), 400, "bad_values")


@pytest.mark.parametrize("values", ["q", 1, "true", []])
def test_scope_values_not_a_bool_is_bad_values_even_while_the_switch_is_off(app_page, values):
    _, page = app_page
    refused(_scope(page, allowed(page), {"dataset": "a.zarr", "values": values}), 400, "bad_values")


# ---- pause-all --------------------------------------------------------------------------------------------------------------------

def all_agents(page, paused):
    """The whole answer of ``pause-all``: what ``GET state`` says of all agents and calls their datasets, and ``paused`` as asked."""
    state = page.get("state").get_json()
    return {"paused": paused, "version": state["version"], "grants": state["grants"], "dataset_names": state["dataset_names"]}


def test_pause_all_default_is_paused_true_and_false_resumes(app_page):
    _, page = app_page
    for body, expected in (({}, True), ({"paused": False}, False), ({"paused": True}, True), ({"paused": False}, False)):
        reply = page.post("pause-all", body)
        assert (reply.status_code, reply.get_json()) == (200, all_agents(page, expected))


@pytest.mark.parametrize("paused", ["x", "false", 1, 0, None, [], {}])
def test_pause_all_paused_must_be_a_bool(app_page, paused):
    _, page = app_page
    refused(page.post("pause-all", {"paused": paused}), 400, "bad_paused")


@pytest.mark.parametrize("body", [{"zzz": 1}, [], "text", 5])
def test_pause_all_reads_unknown_keys_and_non_objects_as_the_default(app_page, body):
    """SURPRISE: any body that is not an object, and any extra key, pauses (the default is ``paused: true``)."""
    _, page = app_page
    reply = page.client.post("/api/v1/agent/pause-all", headers=page.headers, json=body)
    assert (reply.status_code, reply.get_json()) == (200, all_agents(page, True))


def test_pause_all_with_no_body_pauses(app_page):
    _, page = app_page
    reply = page.client.post("/api/v1/agent/pause-all", headers=page.headers)
    assert (reply.status_code, reply.get_json()) == (200, all_agents(page, True))


# ---- PUT view: the pure validator and the route ------------------------------------------------------------------------------------

def _view(**kw):
    return {"page": PAGE, "dataset": "SAMPLE_A", "view": {"v": 1}, "panels": None, "dormant": 0, **kw}


def test_view_upload_returns_the_normal_form_with_defaults():
    assert page_routes.view_upload({"page": PAGE, "dataset": "SAMPLE_A", "view": {"v": 1}}) == \
        {"page": PAGE, "dataset": "SAMPLE_A", "view": {"v": 1}, "panels": None, "dormant": 0, "drawn": None}
    assert page_routes.view_upload({"page": PAGE, "dataset": "SAMPLE_A", "view": {}, "panels": {"p": 1}, "dormant": 7}) == \
        {"page": PAGE, "dataset": "SAMPLE_A", "view": {}, "panels": {"p": 1}, "dormant": 7, "drawn": None}


VIEW_REFUSED = [
    None, [], "text", 5, True, {},
    _view(extra=1), _view(filter={"a": 1}), _view(sha256=SHA),
    {k: v for k, v in _view().items() if k != "page"}, {k: v for k, v in _view().items() if k != "dataset"},
    {k: v for k, v in _view().items() if k != "view"},
    _view(page=None), _view(page=1234567), _view(page=PAGE[:15]), _view(page=PAGE + "0"), _view(page=PAGE.upper()), _view(page="g" * 16),
    _view(page=[PAGE]),
    _view(dataset=None), _view(dataset=1234567), _view(dataset=""), _view(dataset="x" * 1001), _view(dataset=["a"]),
    _view(view=None), _view(view=[]), _view(view="v"), _view(view=1),
    _view(panels=[]), _view(panels="p"), _view(panels=1), _view(panels=True),
    _view(dormant=-1), _view(dormant=10001), _view(dormant=True), _view(dormant=False), _view(dormant=1.0), _view(dormant="0"), _view(dormant=None),
    _view(dormant=[0]),
]


@pytest.mark.parametrize("body", VIEW_REFUSED, ids=lambda b: repr(b)[:60])
def test_view_upload_refuses_with_none(body):
    assert page_routes.view_upload(body) is None


def test_view_upload_bounds():
    assert page_routes.MAX_DORMANT == 10000
    assert page_routes.view_upload(_view(dormant=0))["dormant"] == 0
    assert page_routes.view_upload(_view(dormant=10000))["dormant"] == 10000
    assert page_routes.view_upload(_view(dormant=10001)) is None and page_routes.view_upload(_view(dormant=-1)) is None
    assert page_routes.view_upload(_view(dataset="x"))["dataset"] == "x"
    assert page_routes.view_upload(_view(dataset="x" * 1000))["dataset"] == "x" * 1000
    assert page_routes.view_upload(_view(dataset="x" * 1001)) is None and page_routes.view_upload(_view(dataset="")) is None
    assert page_routes.view_upload(_view(page="0123456789abcdef"))["page"] == "0123456789abcdef"


def test_view_upload_none_panels_and_an_explicit_null_dormant():
    assert page_routes.view_upload(_view(panels=None))["panels"] is None
    assert page_routes.view_upload(_view(dormant=None)) is None, "an explicit null is not the default 0"


def _seeing(page):
    return allowed(page, see_view=True)


def test_put_view_valid_body_is_kept(app_page):
    _, page = app_page
    _seeing(page)
    reply = page.put("view", upload(dataset="a.zarr"))
    assert (reply.status_code, reply.get_json()) == (200, {"kept": True})
    assert page.put("view", upload(dataset="a.zarr", panels={"p": 1}, dormant=10000)).get_json() == {"kept": True}


@pytest.mark.parametrize("body", [b for b in VIEW_REFUSED if b is not None and not isinstance(b, (list, str, int))
                                  and b != {}] + [{}], ids=lambda b: repr(b)[:60])
def test_put_view_refuses_what_view_upload_refuses_as_bad_view(app_page, body):
    _, page = app_page
    _seeing(page)
    refused(page.put("view", body), 400, "bad_view")


@pytest.mark.parametrize("body", [None, [], [1], "text", 5])
def test_put_view_a_body_that_is_not_an_object_is_bad_view(app_page, body):
    _, page = app_page
    _seeing(page)
    reply = page.client.put("/api/v1/agent/view", headers=page.headers, json=body) if body is not None else \
        page.client.put("/api/v1/agent/view", headers=page.headers)
    refused(reply, 400, "bad_view")


def test_put_view_a_good_body_for_a_dataset_no_grant_with_the_tick_holds_is_409(app_page):
    _, page = app_page
    allowed(page, see_view=False)
    refused(page.put("view", upload(dataset="a.zarr")), 409, "no_view_grant")
    _seeing(page)
    refused(page.put("view", upload(dataset="b.zarr")), 409, "no_view_grant")
    refused(page.put("view", upload(dataset="x" * 1000)), 409, "no_view_grant")


def test_put_view_checks_the_body_before_the_grants(app_page):
    _, page = app_page
    refused(page.put("view", upload(dataset="")), 400, "bad_view")
    refused(page.put("view", upload(dataset="a.zarr")), 409, "no_view_grant")


# ---- proposals: the validators ------------------------------------------------------------------------------------------------------

def test_accept_body_returns_its_six_keys_with_its_marks_defaulting_to_false():
    base = {"sha256": SHA, "page": PAGE}
    assert form.accept_body(base) == {**base, "auto": False, "filters": None, "names_compared": False, "dataset": None, "here": False}
    for given in ({"auto": True}, {"auto": True, "names_compared": True}, {"auto": False}, {"filters": {}}, {"auto": True, "filters": {"cell-table-t": {}}}, {"dataset": "a.zarr"}):
        assert form.accept_body({**base, **given}) == {**base, "auto": False, "filters": None, "names_compared": False, "dataset": None, "here": False, **given}


ACCEPT_REFUSED = [
    None, [], "text", 5, {}, {"sha256": SHA}, {"page": PAGE},
    {"sha256": SHA, "page": PAGE, "zzz": 1}, {"sha256": SHA, "page": PAGE, "phase": "preview"}, {"sha256": SHA, "page": PAGE, "filters": 1},
    {"sha256": SHA.upper(), "page": PAGE}, {"sha256": SHA[:63], "page": PAGE}, {"sha256": SHA + "0", "page": PAGE},
    {"sha256": "g" * 64, "page": PAGE}, {"sha256": 1234567, "page": PAGE}, {"sha256": None, "page": PAGE}, {"sha256": [SHA], "page": PAGE},
    {"sha256": SHA, "page": PAGE[:15]}, {"sha256": SHA, "page": PAGE + "0"}, {"sha256": SHA, "page": PAGE.upper()},
    {"sha256": SHA, "page": 1234567}, {"sha256": SHA, "page": None},
    {"sha256": SHA, "page": PAGE, "auto": "yes"}, {"sha256": SHA, "page": PAGE, "auto": 1}, {"sha256": SHA, "page": PAGE, "auto": 0},
    {"sha256": SHA, "page": PAGE, "auto": None}, {"sha256": SHA, "page": PAGE, "here": 1}, {"sha256": SHA, "page": PAGE, "here": True, "auto": True},
]


@pytest.mark.parametrize("body", ACCEPT_REFUSED, ids=lambda b: repr(b)[:70])
def test_accept_body_refuses_with_none(body):
    assert form.accept_body(body) is None


def test_decline_body_is_the_open_dataset_and_nothing_else():
    assert form.decline_body({}) == {"dataset": None} and form.decline_body({"dataset": "a.zarr"}) == {"dataset": "a.zarr"}
    for body in (None, [], "text", 5, False, {"x": 1}, {"sha256": SHA}, {"page": PAGE}, {"auto": True}):
        assert form.decline_body(body) is None


def test_decline_body_takes_a_dataset_as_accept_does():
    for wrong in (5, [], {}, True, "x" * 1001):
        assert form.decline_body({"dataset": wrong}) is None and form.accept_body({"sha256": SHA, "page": PAGE, "dataset": wrong}) is None


def test_result_body_normal_form_for_the_smallest_body():
    assert form.result_body({"sha256": SHA, "page": PAGE, "phase": "preview"}) == \
        {"sha256": SHA, "page": PAGE, "phase": "preview", "panels": None, "subset": None, "dataset": None}


@pytest.mark.parametrize("phase", list(form.PHASES))
def test_result_body_takes_each_phase(phase):
    assert form.result_body({"sha256": SHA, "page": PAGE, "phase": phase})["phase"] == phase


def test_result_body_drops_unknown_keys_at_every_depth_and_normalises_subset():
    """What the page wrote of a panel is cleaned when it is kept (``own_result``), after it is told with a stored set's pairs."""
    got = form.result_body({"sha256": SHA, "page": PAGE, "phase": "accepted", "zzz": 1,
                            "panels": {"cell-plot-a": {"ok": True, "zzz": 1}, "not-a-panel": {"ok": True}},
                            "subset": {"n": 3, "n_total": 4, "requested": {"where": []}, "applied": None, "zzz": 1}})
    assert got == {"sha256": SHA, "page": PAGE, "phase": "accepted", "panels": {"cell-plot-a": {"ok": True, "zzz": 1}},
                   "subset": {"requested": {"where": []}, "applied": None, "n": 3, "n_total": 4}, "dataset": None}
    kept = form.own_result({"panels": [{"id": "cell-plot-a"}], "has_subset": False, "subset": None}, got)
    assert kept == {"panels": {"cell-plot-a": {}}, "subset": None}


def test_result_body_counts_are_integers_from_0_below_2_to_the_53():
    def n(value):
        return form.result_body({"sha256": SHA, "page": PAGE, "phase": "discarded", "subset": {"n": value, "n_total": 0}})["subset"]["n"]
    assert n(0) == 0 and n(2 ** 53 - 1) == 2 ** 53 - 1
    for bad in (-1, 2 ** 53, True, False, 1.0, "3", None, [3]):
        assert n(bad) is None
    assert form.result_body({"sha256": SHA, "page": PAGE, "phase": "discarded", "subset": {}})["subset"] == \
        {"requested": None, "applied": None, "n": None, "n_total": None}


RESULT_REFUSED = [
    None, [], "text", 5, {}, {"sha256": SHA, "page": PAGE}, {"sha256": SHA, "page": PAGE, "phase": None},
    {"sha256": SHA, "page": PAGE, "phase": "zz"}, {"sha256": SHA, "page": PAGE, "phase": "PREVIEW"}, {"sha256": SHA, "page": PAGE, "phase": 1},
    {"sha256": SHA, "page": PAGE, "phase": ["preview"]},
    {"page": PAGE, "phase": "preview"}, {"sha256": SHA, "phase": "preview"},
    {"sha256": SHA[:63], "page": PAGE, "phase": "preview"}, {"sha256": SHA, "page": PAGE[:15], "phase": "preview"},
    {"sha256": SHA, "page": PAGE, "phase": "preview", "panels": []}, {"sha256": SHA, "page": PAGE, "phase": "preview", "panels": "p"},
    {"sha256": SHA, "page": PAGE, "phase": "preview", "panels": 1},
    {"sha256": SHA, "page": PAGE, "phase": "preview", "subset": []}, {"sha256": SHA, "page": PAGE, "phase": "preview", "subset": "s"},
    {"sha256": SHA, "page": PAGE, "phase": "preview", "subset": 1},
]


@pytest.mark.parametrize("body", RESULT_REFUSED, ids=lambda b: repr(b)[:70])
def test_result_body_refuses_with_none(body):
    assert form.result_body(body) is None


def test_result_body_takes_unknown_top_level_keys_and_null_panels_and_subset():
    """SURPRISE: unlike accept_body, result_body ignores unknown top-level keys (they are dropped)."""
    got = form.result_body({"sha256": SHA, "page": PAGE, "phase": "preview", "zzz": 1, "panels": None, "subset": None})
    assert got == {"sha256": SHA, "page": PAGE, "phase": "preview", "panels": None, "subset": None, "dataset": None}


# ---- proposals: the routes --------------------------------------------------------------------------------------------------------

@pytest.fixture
def prop(tmp_path):
    world = World(tmp_path)
    return world, world.page, world.ok()["proposal"]


def _sha(world, pid):
    return world.page.get(f"proposals/{pid}").get_json()["sha256"]


def test_accept_valid_body_answers_the_status(prop):
    world, page, pid = prop
    reply = page.post(f"proposals/{pid}/accept", {"sha256": _sha(world, pid), "page": PAGE, "dataset": "a.zarr"})
    assert (reply.status_code, reply.get_json()) == (200, {"status": "accepted"})


def test_accept_auto_true_at_level_ask_is_refused_by_the_level(prop):
    world, page, pid = prop
    reply = page.post(f"proposals/{pid}/accept", {"sha256": _sha(world, pid), "page": PAGE, "auto": True, "dataset": "a.zarr"})
    assert reply.status_code == 403 and reply.get_json() == {"error": "level", "why": "level_ask"}


@pytest.mark.parametrize("extra", [{"zzz": 1}, {"phase": "preview"}, {"auto": "yes"}, {"auto": 1}, {"auto": None}, {"sha256": "0" * 63},
                                   {"sha256": "0" * 65}, {"sha256": "A" * 64}, {"page": "0123456789abcde"}, {"page": "0123456789ABCDEF"},
                                   {"page": 1234567}, {"sha256": 1234567}])
def test_accept_refuses_a_malformed_body_as_bad_body(prop, extra):
    world, page, pid = prop
    refused(page.post(f"proposals/{pid}/accept", {"sha256": _sha(world, pid), "page": PAGE, **extra}), 400, "bad_body")


@pytest.mark.parametrize("body", [{}, {"sha256": SHA}, {"page": PAGE}])
def test_accept_refuses_a_missing_field_as_bad_body(prop, body):
    _, page, pid = prop
    refused(page.post(f"proposals/{pid}/accept", body), 400, "bad_body")


@pytest.mark.parametrize("body", [[], "text", 5, None])
def test_accept_a_body_that_is_not_an_object_is_bad_body(prop, body):
    _, page, pid = prop
    reply = page.client.post(f"/api/v1/agent/proposals/{pid}/accept", headers=page.headers, json=body) if body is not None else \
        page.client.post(f"/api/v1/agent/proposals/{pid}/accept", headers=page.headers)
    refused(reply, 400, "bad_body")


def test_accept_a_well_formed_hash_that_is_not_the_proposals_is_hash_mismatch(prop):
    _, page, pid = prop
    refused(page.post(f"proposals/{pid}/accept", {"sha256": "0" * 64, "page": PAGE}), 409, "hash_mismatch")


def test_accept_checks_the_body_before_the_state_of_the_proposal(prop):
    world, page, pid = prop
    assert page.post(f"proposals/{pid}/decline", {"dataset": "a.zarr"}).status_code == 200
    refused(page.post(f"proposals/{pid}/accept", {}), 400, "bad_body")
    refused(page.post(f"proposals/{pid}/accept", {"sha256": SHA, "page": PAGE}), 409, "not_pending", status="declined")


def test_accept_body_over_256_kib_is_too_large_and_the_filters_of_the_pages_tables_fit(prop):
    world, page, pid = prop
    body = {"sha256": _sha(world, pid), "page": PAGE, "dataset": "a.zarr"}
    refused(page.post(f"proposals/{pid}/accept", {**body, "pad": "x" * (256 * 1024)}), 413, "too_large")
    assert page.post(f"proposals/{pid}/accept", {**body, "filters": {"cell-table-t": {"config": {"searchText": "x" * 5000}}}}).status_code == 200


def test_accept_of_an_unknown_proposal_after_a_good_body_is_not_found(prop):
    _, page, _ = prop
    reply = page.post("proposals/0123456789abcdef0123456789abcdef/accept", {"sha256": SHA, "page": PAGE})
    assert reply.status_code == 404 and reply.get_json()["error"] == "not_found"


def test_decline_valid_empty_body_answers_the_status(prop):
    _, page, pid = prop
    reply = page.post(f"proposals/{pid}/decline", {"dataset": "a.zarr"})
    assert (reply.status_code, reply.get_json()) == (200, {"status": "declined"})


@pytest.mark.parametrize("body", [[], "text", 5, None])
def test_decline_reads_a_body_that_is_not_an_object_as_the_empty_object(prop, body):
    """SURPRISE: ``guard.body`` makes these ``{}``, which ``decline_body`` accepts, so they decline: no dataset is named."""
    _, page, pid = prop
    reply = page.client.post(f"/api/v1/agent/proposals/{pid}/decline", headers=page.headers, json=body) if body is not None else \
        page.client.post(f"/api/v1/agent/proposals/{pid}/decline", headers=page.headers)
    assert (reply.status_code, reply.get_json()) == (200, {"status": "closed"})


@pytest.mark.parametrize("body", [{"zzz": 1}, {"sha256": SHA}, {"page": PAGE}, {"auto": False}, {"sha256": SHA, "page": PAGE}])
def test_decline_refuses_any_key_as_bad_body(prop, body):
    _, page, pid = prop
    refused(page.post(f"proposals/{pid}/decline", body), 400, "bad_body")


def test_decline_twice_names_the_state_it_lost_to(prop):
    _, page, pid = prop
    assert page.post(f"proposals/{pid}/decline", {"dataset": "a.zarr"}).status_code == 200
    refused(page.post(f"proposals/{pid}/decline", {"dataset": "a.zarr"}), 409, "not_pending", status="declined")


def test_decline_body_over_4_kib_is_too_large(prop):
    _, page, pid = prop
    refused(page.post(f"proposals/{pid}/decline", {"pad": "x" * 5000}), 413, "too_large")


def test_result_valid_body_on_a_pending_proposal_is_kept_and_on_a_declined_one_is_not(prop):
    world, page, pid = prop
    body = {"sha256": _sha(world, pid), "page": PAGE, "phase": "preview", "dataset": "a.zarr"}
    reply = page.post(f"proposals/{pid}/result", body)
    assert (reply.status_code, reply.get_json()) == (200, {"kept": True})
    assert page.post(f"proposals/{pid}/decline", {"dataset": "a.zarr"}).status_code == 200
    reply = page.post(f"proposals/{pid}/result", body)
    assert (reply.status_code, reply.get_json()) == (200, {"kept": False})


def test_result_valid_body_on_an_accepted_proposal_is_kept(prop):
    world, page, pid = prop
    assert world.accept(pid).status_code == 200
    body = world.body(pid, phase="accepted", panels={"cell-plot-a": {"ok": True}}, subset={"n": 3, "n_total": 4})
    reply = page.post(f"proposals/{pid}/result", body)
    assert (reply.status_code, reply.get_json()) == (200, {"kept": True})


def test_result_takes_unknown_top_level_keys(prop):
    world, page, pid = prop
    reply = page.post(f"proposals/{pid}/result", world.body(pid, phase="preview", zzz=1))
    assert (reply.status_code, reply.get_json()) == (200, {"kept": True})


@pytest.mark.parametrize("extra", [{"phase": "zz"}, {"phase": None}, {"phase": 1}, {"phase": "PREVIEW"}, {"phase": "preview", "panels": []},
                                   {"phase": "preview", "panels": "p"}, {"phase": "preview", "subset": []}, {"phase": "preview", "subset": 1},
                                   {"phase": "preview", "sha256": "0" * 63}, {"phase": "preview", "page": "0123456789abcde"},
                                   {"phase": "preview", "page": 1234567}, {"phase": "preview", "sha256": 1234567}])
def test_result_refuses_a_malformed_body_as_bad_body(prop, extra):
    world, page, pid = prop
    body = {"sha256": _sha(world, pid), "page": PAGE, **extra}
    refused(page.post(f"proposals/{pid}/result", body), 400, "bad_body")


@pytest.mark.parametrize("body", [{}, {"sha256": SHA, "page": PAGE}, {"phase": "preview"}, [], "text", 5])
def test_result_refuses_a_missing_field_or_a_non_object_as_bad_body(prop, body):
    _, page, pid = prop
    reply = page.client.post(f"/api/v1/agent/proposals/{pid}/result", headers=page.headers, json=body)
    refused(reply, 400, "bad_body")


def test_result_a_hash_that_is_not_the_proposals_is_hash_mismatch(prop):
    _, page, pid = prop
    refused(page.post(f"proposals/{pid}/result", {"sha256": "0" * 64, "page": PAGE, "phase": "preview"}), 409, "hash_mismatch")


def test_result_body_over_512_kib_is_too_large_and_the_decision_bodies_over_4_kib(prop):
    world, page, pid = prop
    big = {"sha256": _sha(world, pid), "page": PAGE, "phase": "preview", "pad": "x" * (512 * 1024)}
    refused(page.post(f"proposals/{pid}/result", big), 413, "too_large")
    ok = {"sha256": _sha(world, pid), "page": PAGE, "phase": "preview", "pad": "x" * 5000}
    assert page.post(f"proposals/{pid}/result", ok).status_code == 200, "the 4 KiB limit is the decision's, not the result's"


# ---- renders: consent, claim, heartbeat, put_panel -----------------------------------------------------------------------------------

@pytest.fixture
def env(tmp_path, monkeypatch):
    app = make_world(tmp_path, auth=False)
    made = Env(app, Page(app))
    monkeypatch.setattr(renders, "clock", lambda: made.now)
    monkeypatch.setattr(grants, "clock", lambda: made.now)
    with app.app_context():
        yield made


def _raw(page, method, path, body, **kw):
    """A request whose body is sent as given: ``None`` sends no body at all."""
    kwargs = {"headers": {**page.headers, **kw.get("headers", {})}}
    if body is not None:
        kwargs["json"] = body
    return getattr(page.client, method)(f"/api/v1/agent/{path}", **kwargs)


SHOWN_KEYS = {"agent", "created", "current", "dataset", "done", "formats", "grant", "id", "ok", "panels"}


def test_consent_valid_bodies_answer_the_request_and_the_applied_always(env):
    rid = env.make(env.agent())["id"]
    reply = env.page.post(f"renders/{rid}/consent", {"always": False})
    body = reply.get_json()
    assert reply.status_code == 200 and set(body) == {"request", "always"} and body["always"] is False
    assert SHOWN_KEYS <= set(body["request"]) and body["request"]["id"] == rid


@pytest.mark.parametrize("body", [{}, {"zzz": 1}, [], "text", 5, None])
def test_consent_reads_an_absent_unknown_or_non_object_body_as_always_false(env, body):
    """SURPRISE: unknown keys and non-objects are not refused; ``always`` defaults to false."""
    rid = env.make(env.agent())["id"]
    reply = _raw(env.page, "post", f"renders/{rid}/consent", body)
    assert reply.status_code == 200 and reply.get_json()["always"] is False


@pytest.mark.parametrize("always", ["yes", "true", 1, 0, None, [], {}])
def test_consent_always_must_be_a_bool(env, always):
    rid = env.make(env.agent())["id"]
    refused(env.page.post(f"renders/{rid}/consent", {"always": always}), 400, "bad_always")


def test_consent_always_true_is_applied_where_the_site_setting_is_on(env):
    gid = env.agent()
    rid = env.make(gid)["id"]
    reply = env.page.post(f"renders/{rid}/consent", {"always": True})
    assert reply.status_code == 200 and reply.get_json()["always"] is True
    assert env.grant(gid)["scopes"][kept(env.app, "a.zarr")]["images"] == "on"


def test_consent_after_the_claim_is_not_waiting_and_the_body_is_read_first(env):
    rid = env.make(env.agent())["id"]
    assert env.page.post(f"renders/{rid}/consent", {}).status_code == 200
    assert env.page.post(f"renders/{rid}/consent", {}).status_code == 200, "a second consent while still queued is taken"
    assert env.page.post(f"renders/{rid}/claim", {"kind": "same"}).status_code == 200
    refused(env.page.post(f"renders/{rid}/consent", {}), 409, "not_waiting")
    refused(env.page.post(f"renders/{rid}/consent", {"always": "x"}), 400, "bad_always")


def test_consent_body_over_64_kib_is_body_too_large(env):
    rid = env.make(env.agent())["id"]
    refused(env.page.post(f"renders/{rid}/consent", {"pad": "x" * (65 * 1024)}), 413, "body_too_large")


@pytest.mark.parametrize("kind", [None, "", "zz", "SAME", "Same", 1, 0, True, False])
def test_claim_kind_outside_same_visible_hidden_is_bad_kind(env, kind):
    rid = env.make(env.agent())["id"]
    refused(env.page.post(f"renders/{rid}/claim", {} if kind is None else {"kind": kind}), 400, "bad_kind")
    assert env.record(rid)["status"] == "queued"


@pytest.mark.parametrize("body", [[], "text", 5, None])
def test_claim_a_body_that_is_not_an_object_is_bad_kind(env, body):
    rid = env.make(env.agent())["id"]
    refused(_raw(env.page, "post", f"renders/{rid}/claim", body), 400, "bad_kind")


@pytest.mark.parametrize("kind", [["same"], {"a": 1}])
def test_claim_kind_that_is_a_list_or_object_is_bad_kind(env, kind):
    """The declared shape types ``kind`` as a string, so an unhashable one is refused as ``bad_kind`` (it was an unhandled TypeError)."""
    rid = env.make(env.agent())["id"]
    refused(env.page.post(f"renders/{rid}/claim", {"kind": kind}), 400, "bad_kind")


def test_claim_finds_the_request_first_then_checks_the_kind_then_the_consent(env):
    refused(env.page.post("renders/0123456789abcdef/claim", {"kind": "zz"}), 404, "not_found")
    refused(env.page.post("renders/0123456789abcdef/claim", {"kind": "same"}), 404, "not_found")
    rid = env.make(env.agent())["id"]
    refused(env.page.post(f"renders/{rid}/claim", {"kind": "zz"}), 400, "bad_kind")
    refused(env.page.post(f"renders/{rid}/claim", {"kind": "same"}), 409, "needs_consent")


def test_claim_valid_body_answers_the_claim_token_and_the_work(env):
    rid = env.make(env.agent())["id"]
    env.page.post(f"renders/{rid}/consent", {})
    reply = env.page.post(f"renders/{rid}/claim", {"kind": "same", "zzz": 1})
    body = reply.get_json()
    assert reply.status_code == 200 and body["claim"]
    assert set(body) == {"claim", "request", "dataset", "document", "purpose", "formats", "width", "height", "scale", "panels", "limits", "name_cells", "for", "pressed"}


def test_claim_the_kinds_visible_and_hidden_wait_their_turn(env):
    rid = env.make(env.agent())["id"]
    env.page.post(f"renders/{rid}/consent", {})
    refused(env.page.post(f"renders/{rid}/claim", {"kind": "visible"}), 409, "too_early")
    refused(env.page.post(f"renders/{rid}/claim", {"kind": "hidden"}), 409, "too_early")
    assert env.page.post(f"renders/{rid}/claim", {"kind": "same"}).status_code == 200


def test_claim_body_over_64_kib_is_body_too_large(env):
    rid = env.make(env.agent())["id"]
    refused(env.page.post(f"renders/{rid}/claim", {"kind": "same", "pad": "x" * (65 * 1024)}), 413, "body_too_large")


@pytest.fixture
def claimed(env):
    rid = env.make(env.agent())["id"]
    env.page.post(f"renders/{rid}/consent", {})
    token = env.page.post(f"renders/{rid}/claim", {"kind": "same"}).get_json()["claim"]
    return env, rid, {CLAIM: token}


BEAT = [{}, {"phase": "drawing"}, {"phase": "waiting_idle"}, {"phase": "zz"}, {"phase": 1}, {"phase": None}, {"phase": ["drawing"]},
        {"zzz": 1}, {"current": "s"}, {"current": 5}, {"current": []}, {"current": {}}, {"current": {"panel": "nope"}},
        {"phase": "drawing", "current": {"panel": "cell-plot-a", "index": "x"}}]


@pytest.mark.parametrize("body", BEAT + [[], "text", 5, None], ids=lambda b: repr(b)[:60])
def test_heartbeat_never_refuses_a_body_it_only_ignores_what_it_cannot_read(claimed, body):
    """SURPRISE: heartbeat has no body check at all: a bad phase, a wrong-typed current or an unknown key is dropped and the answer is 200."""
    env, rid, headers = claimed
    reply = _raw(env.page, "post", f"renders/{rid}/heartbeat", body, headers=headers)
    out = reply.get_json()
    assert reply.status_code == 200 and set(out) == {"request", "stop"} and out["stop"] is False and out["request"]["id"] == rid


def test_heartbeat_current_panel_that_is_a_list_or_object_is_an_unhandled_error(claimed):
    """SURPRISE: ``current.get("panel") in {ids}`` hashes the value: an unhashable one raises TypeError (a 500 outside testing)."""
    env, rid, headers = claimed
    for panel in (["cell-plot-a"], {"a": 1}):
        with pytest.raises(TypeError):
            env.page.post(f"renders/{rid}/heartbeat", {"current": {"panel": panel}}, headers=headers)


def test_heartbeat_what_it_reads_of_a_good_body(claimed):
    env, rid, headers = claimed
    good = {"phase": "drawing", "current": {"panel": "cell-plot-a", "index": 3}}
    shown = env.page.post(f"renders/{rid}/heartbeat", good, headers=headers).get_json()["request"]
    assert shown["current"] == {"panel": "cell-plot-a", "title": "Title of cell-plot-a", "type": "cell-plot", "index": 3}
    shown = env.page.post(f"renders/{rid}/heartbeat", {"current": {"panel": "cell-plot-a", "index": "x"}}, headers=headers).get_json()["request"]
    assert shown["current"]["index"] == 0, "an index that is not a number is read as 0"
    shown = env.page.post(f"renders/{rid}/heartbeat", {"phase": "waiting_idle"}, headers=headers).get_json()["request"]
    assert shown["current"] is None, "waiting_idle with no current clears it"


def test_heartbeat_phase_not_in_the_two_phases_changes_nothing(claimed):
    env, rid, headers = claimed
    before = env.record(rid)["claim"]["phase"]
    env.page.post(f"renders/{rid}/heartbeat", {"phase": "zz"}, headers=headers)
    assert env.record(rid)["claim"]["phase"] == before == "waiting_idle"
    env.page.post(f"renders/{rid}/heartbeat", {"phase": "drawing"}, headers=headers)
    assert env.record(rid)["claim"]["phase"] == "drawing"


def test_heartbeat_the_claim_header_decides_not_the_body(claimed):
    env, rid, headers = claimed
    refused(env.page.post(f"renders/{rid}/heartbeat", {}), 409, "not_claimed")
    refused(env.page.post(f"renders/{rid}/heartbeat", {}, headers={CLAIM: "SAMPLE_A"}), 403, "not_claim_holder")
    refused(env.page.post(f"renders/{rid}/heartbeat", {"claim": headers[CLAIM]}, headers={CLAIM: "SAMPLE_A"}), 403, "not_claim_holder")


def _panel_upload(env, rid, headers, panel, body):
    return _raw(env.page, "put", f"renders/{rid}/panels/{panel}", body, headers=headers)


PANEL_REFUSED = [
    ({"ok": True}, 400, "no_images"), ({"ok": True, "images": {}}, 400, "no_images"), ({"ok": True, "images": []}, 400, "no_images"),
    ({"ok": True, "images": "png"}, 400, "no_images"), ({"ok": True, "images": None}, 400, "no_images"),
    ({"ok": True, "images": {"gif": uri(png())}}, 400, "bad_image"), ({"ok": True, "images": {"png": 1234567}}, 400, "bad_image"),
    ({"ok": True, "images": {"png": None}}, 400, "bad_image"), ({"ok": True, "images": {"png": "!!!"}}, 400, "bad_image"),
    ({"ok": True, "images": {"png": uri(b"SAMPLE_A")}}, 400, "not_that_image"),
]


@pytest.mark.parametrize("body, status, code", PANEL_REFUSED, ids=lambda x: repr(x)[:50])
def test_put_panel_refuses_a_bad_upload_and_keeps_the_panel_open(claimed, body, status, code):
    env, rid, headers = claimed
    refused(_panel_upload(env, rid, headers, "cell-plot-a", body), status, code)
    again = _panel_upload(env, rid, headers, "cell-plot-a", {"ok": True, "images": {"png": uri(png())}})
    assert again.status_code == 200, "a refused upload must not use up the panel"


def test_put_panel_valid_success_body_answers_the_request(claimed):
    env, rid, headers = claimed
    reply = _panel_upload(env, rid, headers, "cell-plot-a", {"ok": True, "state": "ready", "images": {"png": uri(png())}, "seconds": 1.2, "zzz": 1})
    body = reply.get_json()
    assert reply.status_code == 200 and set(body) == {"request"} and body["request"]["done"] == 1


def test_put_panel_ok_that_is_not_exactly_true_is_a_failed_panel_without_images(claimed):
    """SURPRISE: ``ok`` is read as ``is True``: 'yes', 1 and a missing key are all a failure record, accepted, and ignore the images."""
    env, rid, headers = claimed
    for panel, body in (("cell-plot-a", {"ok": "yes", "images": {"png": uri(png())}}), ("cell-plot-b", {"ok": 1})):
        reply = _panel_upload(env, rid, headers, panel, body)
        assert reply.status_code == 200 and reply.get_json()["request"]["done"] in (1, 2)
    record = env.record(rid)["results"]
    assert record["cell-plot-a"]["ok"] is False and record["cell-plot-b"]["ok"] is False


@pytest.mark.parametrize("body", [{}, {"ok": False}, [], "text", 5, None])
def test_put_panel_an_empty_or_non_object_body_is_a_failed_panel(claimed, body):
    """SURPRISE: ``guard.body`` makes a non-object ``{}``, so ``put_panel``'s own ``bad_body`` check is never reached by a route."""
    env, rid, headers = claimed
    reply = _panel_upload(env, rid, headers, "cell-plot-a", body)
    assert reply.status_code == 200 and env.record(rid)["results"]["cell-plot-a"]["ok"] is False


def test_put_panel_a_panel_twice_unknown_panel_and_no_claim(claimed):
    env, rid, headers = claimed
    assert _panel_upload(env, rid, headers, "cell-plot-a", {"ok": False}).status_code == 200
    refused(_panel_upload(env, rid, headers, "cell-plot-a", {"ok": False}), 409, "already_uploaded")
    refused(_panel_upload(env, rid, headers, "SAMPLE_A", {"ok": False}), 404, "unknown_panel")
    refused(_panel_upload(env, rid, {}, "cell-plot-b", {"ok": False}), 409, "not_claimed")
    refused(_panel_upload(env, rid, {CLAIM: "SAMPLE_A"}, "cell-plot-b", {"ok": False}), 403, "not_claim_holder")


def test_put_panel_body_over_the_request_bytes_limit_is_body_too_large(claimed, monkeypatch):
    env, rid, headers = claimed
    real = renders.limits
    monkeypatch.setattr(renders, "limits", lambda config: {**real(config), "request_bytes": 1000})
    limit = 1000 * 4 // 3 + 65536
    refused(_panel_upload(env, rid, headers, "cell-plot-a", {"ok": False, "pad": "x" * (limit + 10)}), 413, "body_too_large")
    assert _panel_upload(env, rid, headers, "cell-plot-a", {"ok": False, "pad": "x" * 1000}).status_code == 200


def test_put_panel_decoded_image_over_the_image_limit_is_image_too_large(claimed, monkeypatch):
    env, rid, headers = claimed
    real = renders.limits
    monkeypatch.setattr(renders, "limits", lambda config: {**real(config), "image_bytes": 100})
    refused(_panel_upload(env, rid, headers, "cell-plot-a", {"ok": True, "images": {"png": uri(png(pad=500))}}), 413, "image_too_large")
    assert _panel_upload(env, rid, headers, "cell-plot-a", {"ok": True, "images": {"png": uri(png(pad=10))}}).status_code == 200

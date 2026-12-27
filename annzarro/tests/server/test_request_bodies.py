"""A route that wants a JSON object says so (400) when the request carries anything else; it does not fail with a 500."""
import io
import json
import re

import pytest

from annzarro.tests.server import admin_helpers
from annzarro.tests.server.test_no_server_paths import hosted, login  # noqa: F401  (hosted is a fixture)

BODIES = {
    "a form": {"data": {"name": "x", "old_name": "x", "new_name": "y", "source_name": "x", "owner": "bob"}},
    "nothing": {},
    "a list": {"json": ["name", "old_name", "new_name", "source_name", "owner"]},
    "a text": {"json": "name old_name new_name source_name owner"},
    "a number": {"json": 5},
    "broken JSON": {"data": '{"name": ', "content_type": "application/json"},
    "bytes that are no text": {"data": b"\xff\xfe{", "content_type": "application/json"},
}
#: Deeper than Python reads JSON, inside an object that has the fields the routes ask for.
DEEP = b'{"name": "x", "path": "/x", "paths": ["x"], "password": "x", "confirm": true, "x": ' + b"[" * 100_000 + b"]" * 100_000 + b"}"
BODIES["nested too deeply"] = {"data": DEEP, "content_type": "application/json"}
#: Every route that reads JSON (but the two of the "open for writing" mark, which want an .h5ad file first).
READS_JSON = [("POST", f"sessions/{name}") for name in ("save", "rename", "duplicate", "owner")] + [
    ("POST", f"dataset/panel-sets/{name}") for name in ("save", "delete", "default")] + [
    ("POST", "datasets/lookup"), ("POST", "data/gene_score"), ("POST", "data/cell_groups"), ("POST", "account/password"),
    ("POST", "admin/reauth"), ("PUT", "admin/policy"), ("POST", "admin/cache/clear"), ("POST", "admin/data-roots"),
    ("DELETE", "admin/data-roots"), ("POST", "admin/panel-sets/reassign"), ("DELETE", "admin/panel-sets"), ("POST", "admin/users"), ("POST", "admin/users/bob/admin"),
    ("PUT", "admin/users/bob/access"), ("POST", "admin/users/bob/grants"), ("DELETE", "admin/users/bob/grants"),
    ("POST", "admin/users/bob/unlock"), ("DELETE", "admin/users/bob")]
SETS = {"save": "POST", "rename": "POST", "duplicate": "POST", "import": "POST", "delete": "DELETE", "owner": "POST"}
#: What fills a route's own arguments, so that the request gets as far as its body.
FILL = {"username": "carol", "dataset_path": "in.zarr", "lid": "0" * 16}

one_folder = pytest.mark.parametrize("hosted", ["above"], indirect=True)


@one_folder
@pytest.mark.parametrize("body", BODIES.values(), ids=BODIES)
def test_the_panel_set_routes_say_what_they_want(hosted, body):  # noqa: F811
    alice = login(hosted, "alice")
    for route, verb in SETS.items():
        reply = alice.open(f"/api/v1/sessions/{route}", method=verb, **body)
        said = (reply.get_json() or {}).get("error", "")
        assert reply.status_code == 400 and len(said.split()) > 2 and "Failed" not in said, (route, reply.status_code, said)


#: A body with a name that is no text, for each route that takes one.
NO_TEXT = {"save": ("name",), "rename": ("old_name", "new_name"), "duplicate": ("source_name", "new_name"), "owner": ("name", "owner")}


def deep(levels):
    return b'{"name": "deep", "view": ' + b"[" * levels + b"]" * levels + b"}"


@one_folder
@pytest.mark.parametrize("name", [5, ["a"], {"a": 1}, True], ids=["number", "list", "object", "true"])
def test_a_name_that_is_no_text_is_refused_with_the_reason(hosted, name):  # noqa: F811
    alice = login(hosted, "alice")
    body = {"name": "kept", "old_name": "kept", "new_name": "other", "source_name": "kept", "owner": "bob"}
    assert alice.post("/api/v1/sessions/save", json={"name": "kept"}).status_code == 200
    for route, fields in NO_TEXT.items():
        for field in fields:
            reply = alice.post(f"/api/v1/sessions/{route}", json={**body, field: name})
            assert (reply.status_code, reply.get_json()["error"]) == (400, f"{field} must be text"), (route, field, reply.get_json())
    held = json.dumps({"name": name}).encode()
    reply = alice.post("/api/v1/sessions/import", data={"file": (io.BytesIO(held), "set.json")})
    assert (reply.status_code, reply.get_json()["error"]) == (400, "Invalid session file: name must be text"), reply.get_json()


@one_folder
@pytest.mark.parametrize("levels", [900, 5000, 100_000])
def test_a_deeply_nested_set_is_saved_or_refused_and_never_fails(hosted, levels):  # noqa: F811
    alice = login(hosted, "alice")
    for route in ("save", "rename", "duplicate", "owner"):
        reply = alice.post(f"/api/v1/sessions/{route}", data=deep(levels), content_type="application/json")
        assert reply.status_code in (200, 400), (route, reply.status_code, reply.get_json())
    reply = alice.post("/api/v1/sessions/import", data={"file": (io.BytesIO(deep(levels)), "set.json"), "name": "imported"})
    assert reply.status_code in (200, 400), (reply.status_code, reply.get_json())


@one_folder
@pytest.mark.parametrize("held", [b'["name"]', b'"name"', b"5", b"null", b'{"name": ', b"\xff\xfe{"])
def test_an_imported_file_that_holds_no_panel_set_is_refused(hosted, held):  # noqa: F811
    reply = login(hosted, "bob").post("/api/v1/sessions/import", data={"file": (io.BytesIO(held), "set.json")})
    assert reply.status_code == 400 and reply.get_json()["error"].startswith("Invalid session file"), reply.get_json()


@one_folder
@pytest.mark.parametrize("body", BODIES.values(), ids=BODIES)
def test_no_route_that_writes_fails_on_such_a_body(hosted, body):  # noqa: F811
    failed, asked = [], set()
    for who in ("alice", "bob"):
        client = login(hosted, who)
        # the test client leaves the admin API's token to the test; without it every such route refuses before it reads the body
        # and it does not say where it comes from, as a browser does
        token = {"X-AnnZarro-CSRF": admin_helpers.csrf_of(client), "Origin": "http://localhost"}
        if who == "alice":
            assert client.put("/api/v1/admin/policy", json={"dataset.panel_sets.write": "all"}, headers=token).status_code == 200
        for rule in sorted(hosted.url_map.iter_rules(), key=lambda rule: (str(rule).endswith("<username>"), str(rule))):      # carol goes last
            for verb in sorted(rule.methods & {"POST", "PUT", "PATCH", "DELETE"}):
                if rule.endpoint in ("login", "logout"):
                    continue
                url = re.sub(r"<(?:[a-z]+:)?(\w+)>", lambda arg: FILL[arg.group(1)], str(rule))
                hosted.extensions["annzarro_admin"].pop("limiter", None)
                reply = client.open(url, method=verb, query_string={"dataset_path": "in.zarr"}, headers=token, **body)
                status, reason = reply.status_code, (reply.get_json(silent=True) or {})
                reason = reason.get("reason") if isinstance(reason, dict) else None
                assert reason not in ("csrf_failed", "disabled_by_policy", "rate_limited", "unknown_user"), (who, verb, str(rule), reason)
                asked.add((verb, str(rule)))
                if status >= 500:
                    failed.append((who, verb, str(rule), status))
    assert len(asked) > 25 and not failed, failed


@one_folder
def test_every_route_that_reads_json_gives_one_answer_to_a_body_nested_too_deeply(hosted):  # noqa: F811
    client = login(hosted, "alice")
    token = {"X-AnnZarro-CSRF": admin_helpers.csrf_of(client)}
    assert client.put("/api/v1/admin/policy", json={"dataset.panel_sets.write": "all"}, headers=token).status_code == 200
    other = {}
    for verb, url in READS_JSON:
        hosted.extensions["annzarro_admin"].pop("limiter", None)
        reply = client.open(f"/api/v1/{url}", method=verb, query_string={"dataset_path": "in.zarr"}, headers=token,
                            data=DEEP, content_type="application/json")
        if (reply.status_code, reply.get_json()) != (400, {"error": "The request is nested too deeply.", "reason": "bad_request"}):
            other[verb, url] = (reply.status_code, reply.get_json())
    assert not other, other


@one_folder
@pytest.mark.parametrize("levels", [200, 900, 2000, 3000, 5000, 9000, 20_000])
def test_a_deeply_nested_set_for_a_dataset_is_saved_or_refused_and_never_fails(hosted, levels):  # noqa: F811
    client = login(hosted, "alice")
    token = {"X-AnnZarro-CSRF": admin_helpers.csrf_of(client)}
    assert client.put("/api/v1/admin/policy", json={"dataset.panel_sets.write": "all"}, headers=token).status_code == 200
    nested = b"[" * levels + b"]" * levels
    for document in (b'{"name": "deep", "view": {"layout": {"hierarchy": ' + nested + b"}}}", json.dumps('{"name": "deep", "view": {"layout": {"hierarchy": ' + nested.decode() + "}}}").encode()):
        reply = client.post("/api/v1/dataset/panel-sets/save", query_string={"dataset_path": "in.zarr"}, headers=token,
                            data=b'{"name": "deep", "overwrite": true, "set": ' + document + b"}", content_type="application/json")
        assert reply.status_code in (200, 400, 413, 422), (reply.status_code, reply.get_json())

"""A route that wants a JSON object says so (400) when the request carries anything else; it does not fail with a 500."""
import io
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
SETS = {"save": "POST", "rename": "POST", "duplicate": "POST", "import": "POST", "delete": "DELETE", "owner": "POST"}
#: What fills a route's own arguments, so that the request gets as far as its body.
FILL = {"username": "carol", "dataset_path": "in.zarr"}

one_folder = pytest.mark.parametrize("hosted", ["above"], indirect=True)


@one_folder
@pytest.mark.parametrize("body", BODIES.values(), ids=BODIES)
def test_the_panel_set_routes_say_what_they_want(hosted, body):  # noqa: F811
    alice = login(hosted, "alice")
    for route, verb in SETS.items():
        reply = alice.open(f"/api/v1/sessions/{route}", method=verb, **body)
        said = (reply.get_json() or {}).get("error", "")
        assert reply.status_code == 400 and len(said.split()) > 2 and "Failed" not in said, (route, reply.status_code, said)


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
        token = {"X-AnnZarro-CSRF": admin_helpers.csrf_of(client)}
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

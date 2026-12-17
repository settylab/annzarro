"""
No reply to a restricted user names where the server keeps its data (A1b of the 0.9.7 design).

A hosted server (login on) with a restricted non-admin who holds one store grant. The test crawls every GET route
of the app's url_map and the POST reads, provokes the refusals, and reads panel sets saved by another user, with
the real data directory, the folders above the grant and the server account's home as needles. Every body and every
header of every reply is searched. Routes that need a parameter this test cannot supply are listed in SKIPPED.
"""
import json
import os
import re

import pytest

from annzarro.server import access
from annzarro.server.auth import AuthManager
from annzarro.server.core import create_app
from annzarro.tests.server.rich_store import make_rich_store

PASSWORD = "pw-for-tests"
#: URL parameters the crawl can fill; anything else makes a route skipped (named in the failure message of
#: test_the_skipped_routes_are_the_known_ones, so a new parameterised route is a decision, not an accident).
SUPPLIED = {"dataset_path": "in.zarr", "kind": "imprint"}
QUERY = {"path": "in.zarr", "dataset_path": "in.zarr", "dataset": "in.zarr", "q": "x", "query": "x", "folder": ""}
#: Routes with no GET the crawl can answer meaningfully; the admin routes answer 404 to a non-admin, which is searched too.
SKIPPED = {
    "/api/v1/admin/users/<username>", "/api/v1/admin/users/<username>/access", "/api/v1/admin/users/<username>/admin",
    "/api/v1/admin/users/<username>/grants", "/api/v1/admin/users/<username>/password",
    "/api/v1/admin/users/<username>/policy", "/api/v1/admin/users/<username>/unlock",
    "/api/v1/data/layer/<path:layer_name>", "/api/v1/data/obsm/<path:obsm_key>", "/api/v1/data/obsp/<path:obsp_key>",
    "/api/v1/data/uns/<path:uns_key>", "/api/v1/data/varm/<path:varm_key>", "/api/v1/data/varp/<path:varp_key>",
    "/api/v1/datasets/<path:dataset_path>/uns/<path:uns_key>", "/api/v1/datasets/uns/<path:uns_key>",
    "/api/v1/datasets/<path:dataset_path>/uns/structure", "/static/<path:filename>", "/<path:path>", "/",
}


#: the folder above the data directory: plain, and with a space and non-ASCII letters (JSON may write those as \\uXXXX)
@pytest.fixture(params=["above", "ünï côde/with space"])
def hosted(tmp_path, monkeypatch, request):
    home = tmp_path / "server-account-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    data = tmp_path / request.param / "data"
    for name in ("in.zarr", "out.zarr"):
        make_rich_store(data / name)
    manager = AuthManager(user_file=str(tmp_path / "users.json"))
    for name, admin in {"alice": True, "bob": False, "carol": False}.items():
        manager.add_user(name, PASSWORD, is_admin=admin)
    app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(data), "log_file": str(tmp_path / "t.log"),
                      "auth_enabled": True, "user_file": str(tmp_path / "users.json"), "secret_key": "test-only-secret"})
    access.add_grant(app.config, "bob", "store", str(data / "in.zarr"), actor="alice")
    access.set_restricted(app.config, "bob", True)
    app.needles = sorted({str(data), os.path.realpath(data), str(data.parent), os.path.realpath(data.parent),
                          str(home), os.path.realpath(home), str(tmp_path), os.path.realpath(tmp_path)})
    app.data = str(data)
    return app


def login(app, name):
    c = app.test_client()
    assert c.post("/login", data={"username": name, "password": PASSWORD}).status_code == 302
    return c


def leaks(app, label, response):
    """The needles found in the status line's body and in every header of ``response``."""
    text = response.get_data(as_text=True) + "\n" + "\n".join(f"{k}: {v}" for k, v in response.headers.items())
    text = text.replace("\\/", "/")
    # a path is searched as written and as JSON writes it (\\uXXXX for non-ASCII letters, doubled backslashes)
    hit = [needle for needle in app.needles if needle in text or json.dumps(needle)[1:-1] in text]
    if not hit:
        return []
    at = text.index(hit[0])
    return [f"{label} -> {response.status_code}: {hit[0]!r} in ...{text[max(0, at - 60):at + len(hit[0]) + 40]!r}"]


def get_rules(app):
    for rule in app.url_map.iter_rules():
        if "GET" in rule.methods:
            yield rule


def fill(rule):
    url, missing = str(rule), []
    for arg in rule.arguments:
        if arg in SUPPLIED:
            url = re.sub(r"<(?:[a-z]+:)?%s>" % arg, SUPPLIED[arg], url)
        else:
            missing.append(arg)
    return url, missing


def test_every_get_route_answers_a_restricted_user_without_a_server_path(hosted):
    bob, found, skipped, crawled = login(hosted, "bob"), [], [], 0
    for rule in get_rules(hosted):
        url, missing = fill(rule)
        if missing:
            skipped.append(str(rule))
            continue
        for query in (QUERY, {}):
            found += leaks(hosted, f"GET {url} {query}", bob.get(url, query_string=query))
        crawled += 1
    assert crawled > 40
    assert set(skipped) <= SKIPPED, f"new routes with parameters the crawl cannot fill: {sorted(set(skipped) - SKIPPED)}"
    assert not found, "\n".join(found)


def test_the_post_reads_and_the_refusals_name_no_server_path(hosted):
    bob, found = login(hosted, "bob"), []
    # only spellings bob can know: the replies echo what is sent, so an absolute path he made up proves nothing
    for path in ("in.zarr", "../out.zarr", "/etc/passwd", "~", "nope.zarr", "out.zarr", "sub/in.zarr", ".."):
        args = {"dataset_path": path, "path": path, "dataset": path}
        for url in ("/api/v1/data/info", "/api/v1/data/obs", "/api/v1/data/var", "/api/v1/data/cells",
                    "/api/v1/datasets/details", "/api/v1/datasets/info", "/api/v1/datasets/folder",
                    "/api/v1/directories/list", "/api/v1/data/fingerprint", "/api/v1/data/dataset_structure",
                    "/api/v1/data/by_path", "/api/v1/data/names", "/api/v1/dataset/panel-sets",
                    "/api/v1/data/matrix_kind", "/api/v1/data/genes", "/api/v1/zarr/url"):
            found += leaks(hosted, f"GET {url} {path}", bob.get(url, query_string=args))
        for name in ("/api/v1/datasets/" + path.lstrip("/"), "/api/v1/datasets/" + path.lstrip("/") + "/info"):
            found += leaks(hosted, f"GET {name}", bob.get(name))
        found += leaks(hosted, f"POST cell_groups {path}", bob.post("/api/v1/data/cell_groups", query_string=args, json={"groups": []}))
        found += leaks(hosted, f"POST gene_score {path}", bob.post("/api/v1/data/gene_score", query_string=args,
                                                                      json={"recipe": {}, "estimate_only": True}))
        found += leaks(hosted, f"POST locate {path}", bob.post("/api/v1/data/subset/locate", query_string=args, json={}))
    found += leaks(hosted, "POST lookup", bob.post("/api/v1/datasets/lookup",
                   json={"paths": ["in.zarr", "out.zarr", "nope.zarr", "../out.zarr", "/etc/passwd", "~"]}))
    assert not found, "\n".join(found)


def test_a_panel_set_saved_by_another_user_reaches_bob_without_a_server_path(hosted):
    carol, bob, found = login(hosted, "carol"), login(hosted, "bob"), []
    abs_in = os.path.join(hosted.data, "in.zarr")
    body = {"name": "carols", "dataset": abs_in, "datasetAbs": abs_in, "datasetName": "in",
            "view": {"store": {"path": "in.zarr", "abs": abs_in, "name": "in"}, "layout": {}},
            "panelConfigs": {"note": {"dataset_path": abs_in}}}
    assert carol.post("/api/v1/sessions/save", json=body).status_code == 200
    for who, c in (("bob", bob), ("carol", carol)):
        for call in (lambda: c.get("/api/v1/sessions/list"),
                     lambda: c.get("/api/v1/sessions/export", query_string={"name": "carols"}),
                     lambda: c.post("/api/v1/sessions/load", json={"name": "carols"}),
                     lambda: c.get("/api/v1/sessions/load", query_string={"name": "carols"}),
                     lambda: c.get("/api/v1/sessions/exists", query_string={"name": "carols"})):
            r = call()
            found += [f"{who} {f}" for f in leaks(hosted, "sets", r)] if who == "bob" else []
    assert not found, "\n".join(found)


# ---- what the page is shown instead, and what stays as it was ------------------------------------------------

def test_a_restricted_user_is_shown_the_name_they_can_send_back(hosted):
    bob = login(hosted, "bob")
    listing = bob.get("/api/v1/datasets").get_json()
    assert [(d["path"], d["rel_path"]) for d in listing] == [("in.zarr", "in.zarr")]
    info = bob.get("/api/v1/data/info", query_string={"dataset_path": "in.zarr"})
    assert info.status_code == 200 and info.get_json()["path"] == "in.zarr"
    # the name works as the path of the next request, as the absolute one did
    assert bob.get("/api/v1/data/genes", query_string={"dataset_path": listing[0]["path"]}).status_code == 200
    # a store the grants do not cover answers as a missing one, whichever way it is spelled
    for spelling in ("out.zarr", os.path.join(hosted.data, "out.zarr")):
        assert bob.get("/api/v1/data/info", query_string={"dataset_path": spelling}).status_code == 404


def test_other_users_are_shown_server_paths_as_before(hosted):
    for name in ("carol", "alice"):
        listing = login(hosted, name).get("/api/v1/datasets").get_json()
        assert {d["path"] for d in listing} >= {os.path.join(hosted.data, "in.zarr")}


def test_a_set_a_restricted_user_writes_carries_no_hint(hosted):
    bob, carol = login(hosted, "bob"), login(hosted, "carol")
    body = {"name": "bobs", "dataset": "in.zarr", "datasetAbs": os.path.join(hosted.data, "in.zarr"),
            "view": {"store": {"path": "in.zarr", "abs": os.path.join(hosted.data, "in.zarr")}}}
    assert bob.post("/api/v1/sessions/save", json=body).status_code == 200
    stored = carol.get("/api/v1/sessions/load", query_string={"name": "bobs"}).get_json()
    assert "datasetAbs" not in stored and "abs" not in stored["view"]["store"]


def test_a_set_read_by_a_restricted_user_comes_without_the_hints(hosted):
    abs_in = os.path.join(hosted.data, "in.zarr")
    carol, bob = login(hosted, "carol"), login(hosted, "bob")
    assert carol.post("/api/v1/sessions/save", json={
        "name": "carols", "dataset": abs_in, "datasetAbs": abs_in,
        "view": {"store": {"path": "in.zarr", "abs": abs_in}}}).status_code == 200
    for reply in (bob.get("/api/v1/sessions/load", query_string={"name": "carols"}),
                  bob.get("/api/v1/sessions/export", query_string={"name": "carols"})):
        doc = json.loads(reply.get_data(as_text=True))
        assert "datasetAbs" not in doc and "abs" not in doc["view"]["store"]
        assert doc["dataset"] == "in.zarr" and doc["view"]["store"]["path"] == "in.zarr"
    # the owner's own copy on disk is untouched: carol still gets what she saved
    assert carol.get("/api/v1/sessions/load", query_string={"name": "carols"}).get_json()["datasetAbs"] == abs_in


def test_a_granted_folder_outside_the_data_directory_resolves_by_its_own_name(hosted, tmp_path):
    from annzarro.server import path_display
    elsewhere = tmp_path / "other-root"
    make_rich_store(elsewhere / "pub" / "x.zarr")
    hosted.config["allowed_dirs"] = [str(elsewhere)]
    access.add_grant(hosted.config, "bob", "dir", str(elsewhere / "pub"), actor="alice")
    bob = login(hosted, "bob")
    with hosted.test_request_context():
        assert path_display.resolve("bob", "pub/x.zarr") == os.path.realpath(elsewhere / "pub" / "x.zarr")
        assert path_display.resolve("bob", "../x.zarr") is None and path_display.resolve("bob", "nope/x.zarr") is None
    shown = {d["path"] for d in bob.get("/api/v1/datasets").get_json()}
    assert "pub/x.zarr" in shown
    assert bob.get("/api/v1/data/info", query_string={"dataset_path": "pub/x.zarr"}).status_code == 200


def test_a_restricted_user_opens_a_folder_by_the_name_the_listing_gave(hosted, tmp_path):
    elsewhere = tmp_path / "other-root" / "pub"
    make_rich_store(elsewhere / "x.zarr")
    hosted.config["allowed_dirs"] = [str(elsewhere.parent)]
    access.add_grant(hosted.config, "bob", "dir", str(elsewhere), actor="alice")
    bob = login(hosted, "bob")
    root = bob.get("/api/v1/datasets/folder", query_string={"folder": ""}).get_json()
    folder = next(e for e in root["entries"] if e["name"] == "pub")
    assert folder["path"] == "pub"
    inside = bob.get("/api/v1/datasets/folder", query_string={"folder": folder["path"]})
    assert inside.status_code == 200
    assert [e["path"] for e in inside.get_json()["entries"]] == ["pub/x.zarr"]
    assert not leaks(hosted, "folder", inside)


def test_hide_knows_every_spelling_of_a_path_in_a_reply(monkeypatch):
    """String level, so no Windows is needed: JSON-escaped backslashes, forward slashes, \\uXXXX."""
    from annzarro.server import path_display
    roots = ["C:\\srv\\data", "/srv/ünï/data"]
    monkeypatch.setattr(path_display, "_grant_rules", lambda user: [])
    monkeypatch.setattr(path_display, "_roots", lambda: sorted(roots, key=len, reverse=True))
    samples = {
        '{"path":"C:\\\\srv\\\\data\\\\in.zarr"}': '{"path":"in.zarr"}',
        '{"path":"C:/srv/data/in.zarr"}': '{"path":"in.zarr"}',
        '{"path":"C:\\srv\\data\\in.zarr"}': '{"path":"in.zarr"}',
        '{"path":"/srv/\\u00fcn\\u00ef/data/in.zarr"}': '{"path":"in.zarr"}',
        '{"path":"/srv/ünï/data/in.zarr"}': '{"path":"in.zarr"}',
        '{"name":"my-srv-data"}': '{"name":"my-srv-data"}',
        '{"name":"C:\\\\srv\\\\database"}': '{"name":"C:\\\\srv\\\\database"}',
    }
    for text, want in samples.items():
        assert path_display.hide(text, "bob") == want, text


def test_two_grants_with_one_name_are_told_apart_and_both_open(hosted, tmp_path):
    from annzarro.server import path_display
    one, two = tmp_path / "root-a" / "pub", tmp_path / "root-b" / "pub"
    make_rich_store(one / "x.zarr")
    make_rich_store(two / "y.zarr")
    hosted.config["allowed_dirs"] = [str(one.parent), str(two.parent)]
    for folder in (one, two):
        access.add_grant(hosted.config, "bob", "dir", str(folder), actor="alice")
    bob = login(hosted, "bob")
    shown = sorted(d["path"] for d in bob.get("/api/v1/datasets").get_json())
    assert shown == ["in.zarr", "root-a/pub/x.zarr", "root-b/pub/y.zarr"]
    for name in shown:
        assert bob.get("/api/v1/data/info", query_string={"dataset_path": name}).status_code == 200, name
    assert bob.get("/api/v1/data/info", query_string={"dataset_path": "pub/x.zarr"}).status_code == 404
    with hosted.test_request_context():
        assert path_display.resolve("bob", "root-b/pub/y.zarr") == os.path.realpath(two / "y.zarr")
        assert path_display.resolve("bob", "root-a/pub") == os.path.realpath(one)


def test_hide_knows_the_servers_own_places_and_the_percent_encoded_spelling(hosted, tmp_path):
    """The state, panel-set and cache folders, the log's folder and the Python prefix are cut from a reply, and so is a
    percent-encoded data path (R1 review, L2)."""
    import sys
    from urllib.parse import quote
    from annzarro.server import path_display
    state = tmp_path / "var lib" / "state"
    hosted.config.update(state_dir=str(state), panel_sets_dir=str(tmp_path / "ps dir"), cache_dir=str(tmp_path / "cache dir"),
                         log_file=str(tmp_path / "logs" / "t.log"))
    data = hosted.data
    with hosted.test_request_context():
        reply = json.dumps({"state": f"{state}/users.json", "sets": f"{tmp_path}/ps dir/a.json", "cache": f"{tmp_path}/cache dir/x",
                            "log": f"{tmp_path}/logs/t.log", "py": f"{sys.prefix}/lib/x.py",
                            "enc": quote(f"{data}/in.zarr", safe="/"), "plain": f"{data}/in.zarr"})
        shown = path_display.hide(reply, "bob")
    for needle in (str(state), str(tmp_path / "ps dir"), str(tmp_path / "cache dir"), str(tmp_path / "logs"), sys.prefix,
                   quote(data, safe="/"), data):
        assert needle not in shown, (needle, shown)

"""
A reply to a restricted user does not tell a folder of the server from the one beside it, in three forms of asking.

The test asks every route of the app twice, once with a folder of the server and once with the folder beside it (same length, the
last letter differs), and compares status, headers and body: a full path below the data directory, a name that leads up out of the
data directory to a dataset of the user's own, and a file in the folder of the panel sets. The text as it was sent is first replaced
by one mark in both, so what is left must be equal. Other forms are not asked here. The full path is put in every place of a request
one at a time; the other two, for the time it takes, in each argument that names a place, in each text of a body, and in all other
arguments at once. The names of the arguments and of the headers are read from the source, so a
new route or a new argument is asked too. A route that needs a body to answer gets one from ``BODIES``.
"""
import copy
import glob
import html
import inspect
import io
import json
import os
import re
import time
from urllib.parse import quote

import pytest
from werkzeug.security import generate_password_hash

import annzarro
from annzarro.server import access, core, panel_sets, session_store
from annzarro.server.auth import AuthManager
from annzarro.server.core import create_app
from annzarro.tests.server.rich_store import make_rich_store

PASSWORD = "pw-for-tests"
IN = {"dataset_path": "in.zarr"}
MARK = "<P>"
#: Fewer rules with a reply below 400 than this, and the test no longer looks at what it is meant to (66 on 2026-12-19).
REACHED_AT_LEAST = 64
#: Differences that are meant, ``(rule with its method, label)`` to the reason. Nothing else is left out.
MEANT = {}

SOURCE = ""
for name in sorted(glob.glob(os.path.join(os.path.dirname(annzarro.__file__), "server", "**", "*.py"), recursive=True)):
    with open(name, encoding="utf-8") as handle:
        SOURCE += handle.read()
#: What a request may name: every argument and every field of a body that the server reads, and one it does not.
READ = re.compile(r"""args\.(?:get|getlist)\(\s*["']([^"']+)["']""")
ARGS = set(READ.findall(SOURCE)) | {"unknown_arg"}
#: Those that are looked at before the route is, whichever it is.
ANYWHERE = {"dataset_id", "dataset_path", "dir", "folder", "path", "subset", "dataset_rows"}
#: Those that name a dataset, a folder or a file: the two shorter forms are put in these one at a time.
PLACES = ANYWHERE - {"subset", "dataset_rows"} | {"file", "url", "name"}
FIELDS = sorted(set(re.findall(r"""(?:body|data|rename_data|duplicate_data|session_data)(?:\.get\(|\[)\s*["']([^"']+)["']""", SOURCE)))
HEADERS = sorted((set(re.findall(r"""request\.headers\.get\(\s*["']([^"']+)["']""", SOURCE)) | {"Referer", "User-Agent"}) - {"Accept-Encoding"})
#: The headers by which a request that writes is taken as the page's own; with another value nothing else of it is read.
OWN_PAGE = {"Origin", "Sec-Fetch-Site", "X-AnnZarro-CSRF"}

#: Arguments with which a route answers, by endpoint (``#`` begins a second set for the same one).
EXTRA = {
    "get_data_by_path": {"path": "obsm/X_umap"}, "get_paginated_data": {"matrix_type": "X", "rows": "1,2"},
    "get_obsp": {"rows": "1,2"}, "get_varp": {"rows": "1"}, "locate_subset_rows": {"rows": "1,2"},
    "search_names": {"q": "GENE", "path": ""}, "list_dataset_folder": {"folder": "", "path": ""},
    "list_dataset_search": {"q": "in", "folder": "", "path": ""}, "text_search": {"q": "hello", "folder": "", "path": ""},
    "get_obs": {"column_name": "cell_type"}, "get_obs#all": {}, "get_var": {"column_name": "gene_name"},
    "check_session_exists": {"name": "s1"}, "load_session": {"name": "s1"}, "export_session": {"name": "s1"},
    "get_statistics": {"path": "obs/total_counts", "column_name": "total_counts"},
    "get_obsm_dataframe_columns": {"key": "X_umap"}, "get_varm_dataframe_columns": {"key": "loadings"},
    "list_legacy_datasets": {"dir": ""}, "list_directory": {"path": "in.zarr/uns"}, "validate_zarr_url": {"url": "https://example.org/x.zarr"},
    "matrix_kind_route": {"input": "X", "path": ""}}
SEGMENTS = {
    "dataset_path": "in.zarr", "kind": "imprint", "layer_name": "counts", "obsm_key": "X_umap", "obsp_key": "conn", "varp_key": "corr",
    "uns_key": "title", "varm_key": "loadings", "filename": "js/panels/panel-types.json", "path": "nothing/here", "username": "bob", "lid": "0" * 16}

CELL_TYPE = {"type": "obs", "key": "cell_type"}
GENE = {"id": "g", "kind": "gene", "name": "GENE000"}
#: Bodies with which a route answers, by endpoint; each text, list and object in one is then changed in turn.
BODIES = {
    "cell_groups_route": [
        {"shape": "grouping", "partitionings": [{"source": CELL_TYPE, "levels": ["c:B cell"]}], "features": [GENE],
         "measures": [{"id": "m", "source": {"type": "obs", "key": "total_counts"}}], "estimate_only": True},
        {"shape": "grouping", "partitionings": [{"source": CELL_TYPE}], "estimate_only": True,
         "features": [{"id": "s", "kind": "score", "recipe": {"genes": ["GENE000", "NOPE"], "down": ["NO2"]}}]},
        {"shape": "grouping", "partitionings": [{"source": CELL_TYPE}], "features": [GENE]},
        {"shape": "grid", "mode": "1d", "partitionings": [{"source": CELL_TYPE}]},
        {"shape": "genes", "partitionings": [{"source": CELL_TYPE}], "group": ["c:B cell"]},
        {"shape": "boxes", "features": [GENE], "over": "cells", "estimate_only": True}],
    "gene_score_route": [
        {"recipe": {"genes": ["GENE000", "NOPE"], "down": ["GENE001", "NO2"], "input": "X"}, "estimate_only": True},
        {"recipe": {"genes": ["GENE000", "NOPE"]}}],
    "lookup_datasets": [{"paths": ["in.zarr", "nope.zarr"]}],
    "save_session": [{"name": "s3", "dataset": "in.zarr", "datasetName": "n", "datasetAbs": "x", "timestamp": "t",
                      "view": {"store": {"path": "in.zarr", "abs": "x"}}, "panels": [{"title": "t"}]}],
    "rename_session": [{"old_name": "s1", "new_name": "s9"}],
    "duplicate_session": [{"source_name": "s1", "new_name": "s9"}, {"source_name": "s2", "new_name": "s9"}],
    "set_session_owner": [{"name": "s1", "owner": "bob"}],
    "dataset_panel_sets_save": [{"name": "k", "set": {"name": "k", "panelConfigs": {"umap-1": {"title": "t"}}}}],
    "account_password_change": [{"current": PASSWORD, "new": "another-Long-pw-1"}]}
FILE = {"name": "s4", "dataset": "in.zarr", "datasetName": "n", "note": "t", "panels": [{"title": "t"}], "datasetAbs": "x"}

#: What differs between any two replies: the clock, the keys made for one page, how often a long answer reports
#: its progress, and whether an answer was remembered.
VOLATILE = [(re.compile(pattern), mark) for pattern, mark in (
    (r'\{"type":"progress"[^\n]*\n', ""), (r"\d{4}-\d\d-\d\dT[\d:.]+(?:[+-]\d\d:?\d\d|Z)?", "<time>"), (r"nonce-[\w+/=-]+", "<nonce>"), (r'nonce="[^"]*"', "<nonce>"),
    (r'(value|content)="[\w.\-]{30,}"', "<key>"), (r'("csrf":\s*)"[^"]*"', r"\1<key>"),
    (r'("(?:running_s|elapsed\w*|seconds|age_s|waited_s|uptime\w*|checked_at|\w*_at|modified|mtime|built)":\s*)[\d.e-]+', r"\1<number>"),
    (r"(session|\w*csrf\w*|\w*login\w*)=[^;]+", r"\1=<key>"), (r"Expires=[^;]+", "<time>"), (r'"codes":"(?:hit|miss)"', "<codes>"))]


class LoginClock:
    """``time`` as ``core`` sees it, where the clock stands still from one login to the next: a login is renewed once a minute, and the cookie
    of that would be in one reply of a pair only. It moves at a login because one from before a password change no longer counts."""

    def __init__(self):
        self.now = time.time()

    def time(self):
        return self.now

    def __getattr__(self, name):
        return getattr(time, name)


@pytest.fixture
def app(tmp_path, monkeypatch):
    home = tmp_path / "server-account-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    (tmp_path / "logs").mkdir()         # a folder of its own: the log's folder is left out of a reply too
    data = tmp_path / "above" / "data"
    for store in ("in.zarr", "out.zarr"):
        make_rich_store(data / store)
    # bob signs in again for every request that ends a session: a hash that is quick to check
    monkeypatch.setattr(AuthManager, "_new_hash", lambda self, password: generate_password_hash(password, method="pbkdf2:sha256:1"))
    manager = AuthManager(user_file=str(tmp_path / "users.json"))
    for user, admin in {"alice": True, "bob": False}.items():
        manager.add_user(user, PASSWORD, is_admin=admin)
    # no wait between two refreshes: the second of a pair is then answered as the first is
    made = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(data), "log_file": str(tmp_path / "logs" / "t.log"),
                       "auth_enabled": True, "user_file": str(tmp_path / "users.json"), "secret_key": "test-only-secret",
                       "refresh_min_interval_s": 0})
    access.add_grant(made.config, "bob", "store", str(data / "in.zarr"), actor="alice")
    access.set_restricted(made.config, "bob", True)
    made.folder, made.clock = str(data), LoginClock()
    monkeypatch.setattr(core, "time", made.clock)
    monkeypatch.setattr("annzarro.server.share_routes.TRIES", 10 ** 6)       # as the refreshes: no pair is split by the limit on tries
    return made


def login(app):
    app.clock.now = time.time()
    client = app.test_client()
    assert client.post("/login", data={"username": "bob", "password": PASSWORD}).status_code == 302
    return client


def spellings(path):
    """``path`` in every form a reply may carry it, the longest first."""
    quoted = quote(path, safe="/")
    return sorted({path, path.lstrip("/"), json.dumps(path)[1:-1], html.escape(path), quoted, quote(path, safe=""), quote(quoted, safe=""),
                   quote(quoted.lstrip("/"), safe=""), quote(quote(path, safe=""), safe=""), session_store.sanitize_name(path)}, key=len, reverse=True)


def reduced(status, headers, body, sent):
    """The whole reply as one text, with the folder it was asked for, and what differs in every reply, replaced."""
    kept = sorted(f"{name}: {value}" for name, value in headers if name not in ("Content-Length", "Date", "ETag"))
    text = "\n".join([str(status), *kept, body])
    for form in spellings(sent):
        text = text.replace(form, MARK)
    for pattern, mark in VOLATILE:
        text = pattern.sub(mark, text)
    return text


def difference(one, other):
    """The first place where two reduced replies differ, as a short text, or None where they are equal."""
    if one == other:
        return None
    at = next((i for i, (a, b) in enumerate(zip(one, other)) if a != b), min(len(one), len(other)))
    return f"{one[max(0, at - 50):at + 50]!r} / {other[max(0, at - 50):at + 50]!r}"


def changed(node):
    """``(where, make)`` for each place of a body: ``make(path)`` is the body with ``path`` as that text, as one more item or as a key."""
    def places(part, at):
        if isinstance(part, dict):
            for key, value in part.items():
                yield from places(value, at + [key])
            yield at, "key"
        elif isinstance(part, list):
            for index, value in enumerate(part):
                yield from places(value, at + [index])
            yield at, "item"
        elif isinstance(part, str):
            yield at, "text"

    def make(path, at, how):
        made = copy.deepcopy(node)
        steps = at[:-1] if how == "text" else at
        part = made
        for step in steps:
            part = part[step]
        if how == "text":
            part[at[-1]] = path
        elif how == "item":
            part.append(path)
        else:
            part[path] = "v"
        return made

    for at, how in places(node, []):
        yield ".".join(map(str, at + ([] if how == "text" else [f"+{how}"]))), lambda path, at=at, how=how: make(path, at, how)


def with_fields(body, path):
    """``body`` with ``path`` in every field the server reads from some body and this one does not have."""
    return {**{field: path for field in FIELDS}, **body}


def subset(path):
    return json.dumps({"where": [{"col": "cell_type", "op": "in", "values": ["B cell", path]}]})


class Pairs:
    """Asks for the folder and for the one beside it, and keeps what differed."""

    def __init__(self, app, form):
        self.app, self.client, self.everywhere = app, login(app), form == "a full path"
        with app.app_context():
            sets = panel_sets.ensure(app.config)
        self.paths = {"a full path": (app.folder + "/q", app.folder[:-1] + "b/q"),
                      "a name that leads up": ("../data/in.zarr", "../datb/in.zarr"),
                      "a file of the panel sets": (f"{sets}/q.json", f"{sets[:-1]}b/q.json")}[form]
        self.best, self.found, self.requests = {}, {}, 0

    def ask(self, name, label, send, prepare=lambda path: None):
        replies = []
        for path in self.paths:
            prepare(path)
            reply = send(path)
            self.requests += 1
            replies.append((reply.status_code, reduced(reply.status_code, reply.headers, reply.get_data().decode("utf-8", "replace"), path)))
            reply.close()
        (one, first), (other, second) = replies
        self.best[name] = min(self.best.get(name, 999), one, other)
        # two refusals may say it in their own words, but with one status
        what = difference(first, second) if min(one, other) < 400 else (None if one == other else f"{one} / {other}")
        if what and (name, label) not in MEANT:
            self.found.setdefault(name, []).append(f"{label}: {what}")

    def store(self, path):
        """bob's sets before a request: s1 with the folder in its texts, s2 from a file, and one named by the folder."""
        with self.app.app_context():
            folder = panel_sets.ensure(self.app.config)
        for file in glob.glob(os.path.join(folder, "*.json")):
            os.unlink(file)
        sets = "/api/v1/sessions/"
        document = {"dataset": "in.zarr", "datasetName": "see " + path, "timestamp": path, "note": "ü " + path, path: "v",
                    "panels": [{"title": path, "json": json.dumps({"a": path})}]}
        for set_name in ("s1", path):
            assert self.client.post(sets + "save", json={"name": set_name, **document}).status_code == 200
        assert self.send_file({"name": "s2", "dataset": "in.zarr", "datasetAbs": path, "view": {"store": {"path": "in.zarr", "abs": path}}}).status_code == 200

    def send_file(self, document, **form):
        file = (io.BytesIO(json.dumps(document).encode()), "a.json")
        return self.client.post("/api/v1/sessions/import", data={"file": file, **form}, content_type="multipart/form-data")

    def sign_in_again(self, path=None):
        self.app.auth_manager.set_password("bob", PASSWORD)
        self.client = login(self.app)


def address(rule, **other):
    made = str(rule)
    for argument in rule.arguments:
        value = quote({**SEGMENTS, **other}[argument], safe="/")
        made = re.sub(r"<(?:[a-z]+:)?%s>" % argument, lambda found: value, made)
    return made


def ask_each_argument(pairs, name, rule, send, prepare):
    """Each argument that the route's own file reads, one at a time, then all the others at once."""
    file = inspect.getsourcefile(inspect.unwrap(pairs.app.view_functions[rule.endpoint]))
    with open(file, encoding="utf-8") as handle:
        alone = ANYWHERE | set(READ.findall(handle.read()))
    if not pairs.everywhere:
        alone &= PLACES
    for argument in sorted(alone):
        pairs.ask(name, f"?{argument}", lambda path: send({argument: path}), prepare)
    pairs.ask(name, "every other argument", lambda path: send(dict.fromkeys(sorted(ARGS - alone), path)), prepare)


def ask_with_arguments(pairs, name, rule, verb, prepare):
    """The arguments, the headers and the parts of the address of a route that takes no body."""
    url = address(rule)
    for endpoint, extra in {rule.endpoint: {}, **EXTRA}.items():
        if endpoint.split("#")[0] != rule.endpoint:
            continue
        base = {**IN, "path": "in.zarr", **extra}

        def send(query, **more):
            return getattr(pairs.client, verb)(url, query_string=query, **more)
        pairs.ask(name, "as it is", lambda path: send(base), prepare)
        ask_each_argument(pairs, name, rule, lambda query: send({**base, **query}), prepare)
        pairs.ask(name, "?subset as a filter", lambda path: send({**base, "subset": subset(path)}), prepare)
        pairs.ask(name, "headers", lambda path: send(base, headers=dict.fromkeys(HEADERS, path)), prepare)
    for argument in rule.arguments:
        pairs.ask(name, f"<{argument}>", lambda path: getattr(pairs.client, verb)(address(rule, **{argument: path.lstrip("/")}), query_string=IN), prepare)


def asked_of(pairs, body):
    """The places of ``body`` that are asked: all of them, or only its texts."""
    return [(where, make) for where, make in changed(body) if pairs.everywhere or not where.endswith(("+item", "+key"))]


def ask_with_bodies(pairs, name, rule, verb, prepare):
    url = address(rule)
    for number, body in enumerate(BODIES.get(rule.endpoint, [{}])):
        def send(made, query=IN, **more):
            return getattr(pairs.client, verb)(url, query_string=query, json=made, **more)
        send(body)                  # what the server remembers of this body it then knows for both
        pairs.ask(name, f"body {number}", lambda path: send(body), prepare)
        for where, make in asked_of(pairs, body):
            pairs.ask(name, f"body {number} {where}", lambda path: send(make(path)), prepare)
        pairs.ask(name, f"body {number} every other field", lambda path: send(with_fields(body, path)), prepare)
        if number == 0:
            ask_each_argument(pairs, name, rule, lambda query: send(body, {**IN, **query}), prepare)
            pairs.ask(name, "headers", lambda path: send(body, headers={header: path for header in HEADERS if header not in OWN_PAGE}), prepare)


@pytest.mark.parametrize("form", ["a full path", "a name that leads up", "a file of the panel sets"])
def test_no_route_tells_one_folder_from_another(app, form):
    pairs = Pairs(app, form)
    for rule in sorted(app.url_map.iter_rules(), key=str):
        for method in sorted(rule.methods - {"OPTIONS", "HEAD"}):
            name, verb = f"{method} {rule}", method.lower()
            prepare = lambda path: None
            if "/sessions/" in str(rule):
                prepare = pairs.store
            elif rule.endpoint in ("account_password_change", "logout", "login"):
                prepare = pairs.sign_in_again
            if rule.endpoint == "import_session":
                for where, make in asked_of(pairs, FILE):
                    pairs.ask(name, f"file {where}", lambda path: pairs.send_file(make(path)), prepare)
                pairs.ask(name, "form name", lambda path: pairs.send_file(FILE, name=path), prepare)
            elif method in ("GET", "DELETE"):
                ask_with_arguments(pairs, name, rule, verb, prepare)
            else:
                ask_with_bodies(pairs, name, rule, verb, prepare)
            if prepare == pairs.sign_in_again:
                pairs.sign_in_again()
    reached = sorted(name for name, status in pairs.best.items() if status < 400)
    print("\n".join(f"{status} {name}" for name, status in sorted(pairs.best.items()) if status >= 400 and "/admin" not in name))
    print(f"{pairs.requests} requests, {len(reached)} of {len(pairs.best)} routes answer below 400")
    assert len(reached) >= REACHED_AT_LEAST, f"only {len(reached)} routes answer below 400: {reached}"
    told = [f"{name} [{len(found)}]\n    " + "\n    ".join(found[:8]) for name, found in pairs.found.items()]
    assert not told, f"{len(told)} routes answer differently for two folders (folder / the one beside it):\n" + "\n".join(told)


def test_a_minute_that_ends_between_two_replies_is_no_difference_and_a_cookie_in_one_of_them_is(app, monkeypatch):
    pairs, real, later = Pairs(app, "a full path"), time.time, [0]
    monkeypatch.setattr(time, "time", lambda: real() + later[0])

    def after_a_minute(path):
        later[0] += 61 * (path == pairs.paths[1])
        return pairs.client.get("/api/v1/directories/list", query_string={"path": "in.zarr/uns"})

    def renewed_for_one(path):
        app.clock.now += 61 * (path == pairs.paths[1])
        return pairs.client.get("/api/v1/directories/list", query_string={"path": "in.zarr/uns"})
    pairs.ask("a minute", "", after_a_minute)
    assert pairs.best["a minute"] == 200
    assert pairs.found == {}
    pairs.ask("a cookie", "", renewed_for_one)
    assert "Set-Cookie: session=" in pairs.found["a cookie"][0]


def test_the_comparison_sees_a_folder_that_was_left_out():
    """What the test above would say of a reply that lost the folder, of another status and of another header."""
    folder, beside = "/srv/data/q", "/srv/datb/q"
    headers = [("Content-Type", "application/json")]
    as_sent = reduced(200, headers, json.dumps({"note": "see " + beside, "modified_at": "2026-12-19T10:00:00"}), beside)
    assert difference(reduced(200, headers, json.dumps({"note": "see " + folder, "modified_at": "2026-12-19T11:30:00"}), folder), as_sent) is None
    assert difference(reduced(200, headers, json.dumps({"note": "see q", "modified_at": "2026-12-19T10:00:00"}), folder), as_sent)
    assert difference(reduced(404, headers, "{}", folder), reduced(200, headers, "{}", beside))
    assert difference(reduced(200, headers + [("X-Name", "q")], "{}", folder), reduced(200, headers + [("X-Name", beside)], "{}", beside))

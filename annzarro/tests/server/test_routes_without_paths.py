"""
A route declared ``public`` or ``panelset`` reads no path argument of the request: nothing checks one before the view runs.

Every such route is asked with every path argument, in the address, as JSON and as a form. From the moment the view starts, the
query, the form and the JSON body note who reads which argument, so a read in a helper counts like one in the view, also where
the view then does nothing with it. One kind of read is right: a panel-set view hands the body to ``access.unreadable_dataset``,
which judges the paths a set names. What that call reads does not count, and a value it has judged and allowed may be read from
then on. ``path_display.scrub_panel_set`` takes the places a set remembers out of it and uses none, so it reads none either. Any
other path of a body, or one read before the call, counts.

Not seen: a read of the raw body or address (``request.get_data``), a path inside an uploaded file, and a read behind a
condition that none of these requests meets.
"""
import functools
import re

import pytest
from flask import jsonify, request
from werkzeug.datastructures import ImmutableMultiDict

from annzarro.server import access, confinement, path_display, permissions
from annzarro.tests.server.test_no_server_paths import SUPPLIED, hosted, login  # noqa: F401  (hosted is a fixture)

NAMES = ("dataset_path", "dataset_id", "dataset", "datasetPath", "datasetAbs", "dir", "directory", "path", "abs", "folder", "file",
         "filename", "url", "store", "root")
#: These views take the file of a stored set by ``file`` in the address and hold it to the folder of the sets.
STORED_SET_FILE = {"load_session", "delete_session", "export_session", "session_exists"}
KINDS = ("public", "panelset")


class _Noted(ImmutableMultiDict):
    """A query or a form that notes which of its path arguments is read."""
    note = None

    def __getitem__(self, key):
        self.note(key, None)
        return super().__getitem__(key)

    def getlist(self, key, *args, **kwargs):
        self.note(key, None)
        return super().getlist(key, *args, **kwargs)

    def _read_whole(way):  # noqa: N805
        def read(self, *args, **kwargs):
            for key in dict.keys(self):
                self.note(key, None)
            return getattr(super(_Noted, self), way)(*args, **kwargs)
        return read
    items, lists, values, listvalues, to_dict, copy = map(_read_whole, ("items", "lists", "values", "listvalues", "to_dict", "copy"))


class _NotedBody(dict):
    """The same for an object of a JSON body, at any depth. Every argument is sent, so one that is not there is no read of a path."""
    note = None

    def _read(self, key):
        if key in self:
            self.note(key, dict.get(self, key))

    def __getitem__(self, key):
        self._read(key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        self._read(key)
        return super().get(key, default)

    def pop(self, key, *default):
        self._read(key)
        return super().pop(key, *default)


def _noted_body(value, kind):
    if isinstance(value, dict):
        return kind({key: _noted_body(item, kind) for key, item in value.items()})
    return [_noted_body(item, kind) for item in value] if isinstance(value, list) else value


@pytest.fixture
def unjudged(hosted, monkeypatch):  # noqa: F811
    """``unjudged()``: ask every public and panel-set route (or the ``only`` one) as bob; ``{(route, argument)}`` read unjudged."""
    found, judged, judging, asked = set(), set(), [], set()
    judge = access.unreadable_datasets

    def judge_and_remember(user, data, *how, **more):
        judging.append(1)
        try:
            refused = list(judge(user, data, *how, **more))
            if not refused:
                named, hints, _ = permissions.panelset_walk(data)
                judged.update(named + hints)
            return refused
        finally:
            judging.pop()
    monkeypatch.setattr(access, "unreadable_datasets", judge_and_remember)
    drop = path_display.scrub_panel_set

    def drop_unread(doc):
        judging.append(1)
        try:
            return drop(doc)
        finally:
            judging.pop()
    monkeypatch.setattr(path_display, "scrub_panel_set", drop_unread)

    def noting(view):
        @functools.wraps(view)
        def run(**values):
            rule, endpoint = str(request.url_rule), request.endpoint
            judged.clear()
            asked.add(rule)

            def note(in_address, key, value):
                if key not in NAMES or judging or (in_address and key == "file" and endpoint in STORED_SET_FILE):
                    return
                if isinstance(value, (dict, list)) or (isinstance(value, str) and value in judged):
                    return                                  # an object is no path itself: what is read from it is noted
                found.add((rule, key))

            def kind(base, in_address=False):
                return type(base.__name__, (base,), {"note": staticmethod(functools.partial(note, in_address))})
            request.__dict__.pop("values", None)
            if request.is_json:
                body = _noted_body(request.get_json(silent=True), kind(_NotedBody))
                request._cached_json = (body, body)
            request.form = kind(_Noted)(request.form)
            request.args = kind(_Noted, in_address=True)(request.args)
            return view(**values)
        return run

    def ask(only=None):
        app = hosted
        for endpoint, view in list(app.view_functions.items()):
            if access.gate_of(app, endpoint) in KINDS:
                app.view_functions[endpoint] = noting(view)
        bob = login(app, "bob")
        # every value is its own, and one bob may read, so that no route stops at a refusal
        paths = {name: f"in.zarr/{name}" for name in NAMES if name != "store"}
        paths["store"] = {"path": "in.zarr/p", "abs": "in.zarr/a"}
        sets = {"name": "set", "old_name": "set", "source_name": "set", "new_name": "other"}
        body = {**paths, **sets, "view": {"store": dict(paths["store"])}, "session": dict(paths), "paths": ["in.zarr/listed"], "overwrite": True}
        address = {**sets, **paths, "store": "in.zarr/store"}
        rules = [rule for rule in app.url_map.iter_rules() if access.gate_of(app, rule.endpoint) in KINDS and only in (None, str(rule))]
        assert rules
        # a path in the address itself; the app's two such routes take the name of a file of the page
        found.update((str(rule), name) for rule in rules for name in rule.arguments & set(NAMES) if name not in ("filename", "path"))
        for rule in sorted(rules, key=lambda rule: (rule.endpoint == "logout", str(rule))):
            url = re.sub(r"<(?:[a-z]+:)?(\w+)>", lambda arg: SUPPLIED.get(arg.group(1), "x"), str(rule))
            for verb in sorted(rule.methods - {"HEAD", "OPTIONS"}):
                for sent in ({}, {"json": body}, {"data": address}):
                    for left_out in (None, "file"):         # a set is found by its file where one is given, else by its name
                        if "/sessions/" in url:
                            for name in ("set", "other"):
                                bob.delete("/api/v1/sessions/delete", query_string={"name": name})
                            assert bob.post("/api/v1/sessions/save", json={"name": "set", "dataset": "in.zarr"}).status_code == 200
                        query = {name: value for name, value in address.items() if name != left_out}
                        bob.open(url, method=verb, query_string=query, **sent).get_data()
        assert {str(rule) for rule in rules} - {"/logout"} <= asked, "a route whose view did not run"
        return found
    return ask


one_folder = pytest.mark.parametrize("hosted", ["above"], indirect=True)


@one_folder
def test_no_public_or_panel_set_route_reads_a_path_argument(unjudged):
    found = unjudged()
    assert not found, (f"{sorted(found)}: declare the route `dataset`, `listing` or `remote`, so that its paths are checked, or hand the body "
                       "to access.unreadable_dataset before a path of it is read")


def _asks_a_helper():
    return confinement.request_paths()


def _body():
    return request.get_json(silent=True) or {}


def _judges_then(read):
    def view():
        body = _body()
        if access.unreadable_dataset("bob", body) is None:
            read(body)
    return view


PLANTED = {
    "the address": (lambda: request.args.get("dataset_id"), "dataset_id"),
    "a list in the address": (lambda: request.args.getlist("folder"), "folder"),
    "the whole address": (lambda: request.args.to_dict().get("dir"), "dir"),
    "a helper": (_asks_a_helper, "dataset_path"),
    "the address or the form": (lambda: request.values.get("dir"), "dir"),
    "the form": (lambda: request.form.get("file"), "file"),
    "the body": (lambda: _body().get("path"), "path"),
    "deep in the body": (lambda: (_body().get("session") or {}).get("folder"), "folder"),
    "the body before it is judged": (lambda: (_body().get("dataset"), access.unreadable_dataset("bob", _body())), "dataset"),
    "what the judge does not look at": (_judges_then(lambda body: body.get("folder")), "folder"),
}


@one_folder
@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("read, name", PLANTED.values(), ids=PLANTED)
def test_a_route_that_does_is_found(hosted, unjudged, kind, read, name):  # noqa: F811
    @hosted.route("/api/v1/planted", methods=["GET", "POST"])
    @access.gate(kind)
    def planted():
        read()
        return jsonify({})
    assert unjudged("/api/v1/planted") >= {("/api/v1/planted", name)}


@one_folder
def test_a_judged_path_of_a_body_may_be_read(hosted, unjudged):  # noqa: F811
    @hosted.route("/api/v1/planted", methods=["GET", "POST"])
    @access.gate("panelset")
    def planted():
        _judges_then(lambda body: (body.get("dataset"), body.get("dataset_path"), (body.get("view") or {}).get("store", {}).get("path")))()
        return jsonify({})
    assert not unjudged("/api/v1/planted")


@one_folder
def test_a_path_in_the_address_itself_is_found(hosted, unjudged):  # noqa: F811
    @hosted.route("/api/v1/planted/<path:dataset_path>")
    @access.gate("public")
    def planted(dataset_path):
        return jsonify({})
    assert ("/api/v1/planted/<path:dataset_path>", "dataset_path") in unjudged("/api/v1/planted/<path:dataset_path>")

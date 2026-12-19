"""
A panel set may remember where the server that saved it keeps the dataset (``datasetAbs``, ``view.store.abs``). A restricted
user is never given that, and what they send in its place is dropped: no answer depends on it.
"""
import io
import json
import os
import re

import pytest

from annzarro.server import panel_sets, path_display, session_store
from annzarro.tests.server.test_no_server_paths import hosted, login  # noqa: F401  (hosted is a fixture)

S = "/api/v1/sessions/"


def beside(path):
    return path[:-1] + ("b" if path[-1] != "b" else "c")


def folders(app):
    """The server's folders that are cut from a reply, and one that is not there beside each of them."""
    with app.test_request_context():
        assert app.data in path_display._roots()
    return [(root + "/q", beside(root) + "/q") for root in (app.data, os.environ["HOME"])]


def upload(client, doc, **form):
    return client.post(S + "import", data={"file": (io.BytesIO(json.dumps(doc).encode()), "a.json"), **form},
                       content_type="multipart/form-data")


def same_but_for(path, reply):
    """``reply`` as (status, body, headers) with ``path`` and the times taken out."""
    body = reply.get_data(as_text=True)
    for text in (path, session_store.sanitize_name(path)):
        for form in (json.dumps(json.dumps(text)[1:-1])[1:-1], json.dumps(text)[1:-1], text):
            body = body.replace(form, "<the text>")
    body = re.sub(r"\d{4}-\d\d-\d\dT[\d:.]+", "<time>", body)
    return reply.status_code, body, sorted((k, v) for k, v in reply.headers if k not in ("Content-Length", "Date", "ETag"))


def get(route, **query):
    return lambda client: client.get(S + route, query_string=query)


def post(route, **body):
    return lambda client: client.post(S + route, json=body)


def holding(hint, path, name="mine"):
    """A set with ``path`` as the place its dataset was at."""
    store = {"path": "in.zarr", **({"abs": path} if hint == "abs" else {})}
    return {"name": name, "dataset": "in.zarr", "view": {"store": store}, **({"datasetAbs": path} if hint == "datasetAbs" else {})}


def stored(app, doc):
    with app.app_context():
        folder = panel_sets.ensure(app.config)
    for name in os.listdir(folder):
        if name.endswith(".json"):
            os.unlink(os.path.join(folder, name))
    if doc is not None:
        with open(os.path.join(folder, f"{doc['name']}.json"), "w") as f:
            json.dump(doc, f)


STEPS = {"list": get("list"), "load": get("load", name="mine"), "export": get("export", name="mine"),
         "duplicate": post("duplicate", source_name="mine", new_name="copy"), "rename": post("rename", old_name="mine", new_name="other")}


@pytest.mark.parametrize("hint", ["datasetAbs", "abs"])
def test_a_set_is_saved_and_imported_alike_whatever_place_it_remembers(hosted, hint):  # noqa: F811
    bob = login(hosted, "bob")
    for paths in folders(hosted):
        for send in (lambda doc: bob.post(S + "save", json=doc), lambda doc: upload(bob, doc)):
            replies = []
            for path in paths:
                stored(hosted, None)
                replies.append(same_but_for(path, send(holding(hint, path))))
                replies[-1] += (same_but_for(path, bob.get(S + "list")), same_but_for(path, bob.get(S + "load", query_string={"name": "mine"})))
            assert replies[0] == replies[1] and replies[0][0] == 200
            assert '"dataset_available":true' in replies[0][3][1]


@pytest.mark.parametrize("hint", ["datasetAbs", "abs"])
@pytest.mark.parametrize("step", STEPS)
def test_an_own_set_from_before_answers_alike_whatever_place_it_remembers(hosted, step, hint):  # noqa: F811
    bob = login(hosted, "bob")
    for paths in folders(hosted):
        replies = []
        for path in paths:
            stored(hosted, {**holding(hint, path), "owner": "bob"})
            replies.append(same_but_for(path, STEPS[step](bob)))
        assert replies[0] == replies[1] and replies[0][0] == 200
        assert "datasetAbs" not in replies[0][1] and '"abs"' not in replies[0][1]


def test_a_set_of_another_user_that_remembers_a_dataset_out_of_reach_stays_hidden(hosted):  # noqa: F811
    bob = login(hosted, "bob")
    for hint in ("datasetAbs", "abs"):
        stored(hosted, {**holding(hint, os.path.join(hosted.data, "out.zarr")), "owner": "carol"})
        assert bob.get(S + "list").get_json() == []
        assert {STEPS[step](bob).status_code for step in ("load", "export", "duplicate", "rename")} == {404}

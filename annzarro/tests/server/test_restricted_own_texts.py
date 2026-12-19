"""
What a restricted user wrote in a request comes back as they wrote it; every text the server makes is cut
(server/path_display.py, ``own``).

Each reply is read twice, with a folder of the server in the text and with a folder beside it that is not there: the two
replies must be the same but for that text.
"""
import io
import json
import os
import re

import pytest

from annzarro.server import access, panel_sets, path_display, session_store
from annzarro.tests.server.test_no_server_paths import hosted, login  # noqa: F401  (hosted is a fixture)

S = "/api/v1/sessions/"
IN = {"dataset_path": "in.zarr"}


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


PLAIN = {"name": "mine", "dataset": "in.zarr"}


def score(recipe):
    return {"recipe": recipe, "estimate_only": True}


GROUPS = {"shape": "grouping", "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}], "estimate_only": True}

#: the reply to a request that holds the text
ASKED = {
    "save under the text": lambda c, p: c.post(S + "save", json={**PLAIN, "name": p}),
    "import under the text": lambda c, p: upload(c, {"name": p, "dataset": "in.zarr"}),
    "rename to the text": lambda c, p: [c.post(S + "save", json=PLAIN), c.post(S + "rename", json={"old_name": "mine", "new_name": p})][1],
    "duplicate to the text": lambda c, p: [c.post(S + "save", json=PLAIN), c.post(S + "duplicate", json={"source_name": "mine", "new_name": p})][1],
    "delete by the text": lambda c, p: [c.post(S + "save", json={"name": p, "dataset": "in.zarr"}),
                                        c.delete(S + "delete", query_string={"name": p})][1],
    "lookup": lambda c, p: c.post("/api/v1/datasets/lookup", json={"paths": [p, "in.zarr", "nope.zarr"]}),
    "statistics": lambda c, p: c.get("/api/v1/data/statistics", query_string={**IN, "data_path": p}),
    "subset": lambda c, p: c.get("/api/v1/data/subset", query_string={**IN, "subset": json.dumps(
        {"where": [{"col": "cell_type", "op": "not_in", "values": [p]}]})}),
    "subset carried over": lambda c, p: c.get("/api/v1/data/subset", query_string={**IN, "carry": "1", "subset": json.dumps(
        {"where": [{"col": "cell_type", "op": "in", "values": ["B cell", p]}, {"col": p, "op": "in", "values": ["x"]}]})}),
    "score": lambda c, p: c.post("/api/v1/data/gene_score", query_string=IN, json=score({"genes": ["GENE000", p], "down": ["GENE001", p + "2"]})),
    "groups": lambda c, p: c.post("/api/v1/data/cell_groups", query_string=IN, json={
        **GROUPS, "features": [{"id": "g", "kind": "gene", "name": p}]}),
    "boxes": lambda c, p: c.post("/api/v1/data/cell_groups", query_string=IN, json={
        "shape": "boxes", "over": "cells", "features": [{"id": "g", "kind": "gene", "name": p}], "estimate_only": True}),
}


def clear(app):
    with app.app_context():
        folder = panel_sets.ensure(app.config)
    for name in os.listdir(folder):
        if name.endswith(".json"):
            os.unlink(os.path.join(folder, name))
    return folder


@pytest.mark.parametrize("asked", ASKED)
def test_a_text_of_the_readers_own_comes_back_alike_whatever_folder_it_names(hosted, asked):  # noqa: F811
    bob = login(hosted, "bob")
    for own, other in folders(hosted):
        replies = []
        for path in (own, other):
            clear(hosted)
            replies.append(same_but_for(path, ASKED[asked](bob, path)))
        assert replies[0] == replies[1]
        assert replies[0][0] == 200, replies[0]


def test_a_path_that_names_a_dataset_of_the_reader_is_still_answered_by_its_name(hosted):  # noqa: F811
    sent = [f"{hosted.data}/in.zarr", f"{hosted.data}/out.zarr"]
    found, missing = login(hosted, "bob").post("/api/v1/datasets/lookup", json={"paths": sent}).get_json()["results"]
    assert found["path"] == "in.zarr" and missing == {"path": sent[1], "status": "unavailable"}


def test_a_text_the_server_makes_is_cut_beside_the_same_text_of_the_reader(hosted):  # noqa: F811
    from flask import jsonify
    text = hosted.data + "/q"

    @hosted.route("/one/reply", methods=["POST"])
    @access.gate("panelset")
    def one_reply():
        return jsonify({"sent": path_display.own(text), "made": text, "both": f"{path_display.own(text)} in {text}",
                        path_display.own(text): [text]})
    bob, carol = login(hosted, "bob"), login(hosted, "carol")
    assert bob.post("/one/reply", json={}).get_json() == {"sent": text, "made": "q", "both": f"{text} in q", text: ["q"]}
    assert carol.post("/one/reply", json={}).get_json() == {"sent": text, "made": text, "both": f"{text} in {text}", text: [text]}


def test_an_error_gives_no_full_path_back_also_not_one_marked_as_the_readers(hosted):  # noqa: F811
    from flask import jsonify

    @hosted.route("/one/error", methods=["POST"])
    @access.gate("panelset")
    def one_error():
        return jsonify({"error": f"no {path_display.own(hosted.data + '/q')}", "reason": "r"}), 400
    reply = login(hosted, "bob").post("/one/error", json={})
    assert reply.get_json() == {"error": path_display.FULL_PATH_TEXT, "reason": "r"}


def test_a_text_that_looks_like_a_mark_stays_a_text(hosted):  # noqa: F811
    text = f"own-{'0' * 32}-0- {hosted.data}/q \\1 \\g<0> \" %2F"
    got = login(hosted, "bob").post("/api/v1/datasets/lookup", json={"paths": [text, text[:40]]}).get_json()["results"]
    assert [entry["path"] for entry in got] == [text, text[:40]]


def test_an_unrestricted_user_gets_the_text_they_sent(hosted):  # noqa: F811
    text = hosted.data + "/q"
    got = login(hosted, "carol").post("/api/v1/datasets/lookup", json={"paths": [text]}).get_json()["results"]
    assert got == [{"path": text, "status": "unavailable"}]

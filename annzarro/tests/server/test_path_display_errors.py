"""
A full path in an error reply to a restricted user (path_display._error_shown): the text that holds it is one sentence, whatever
path it is and wherever it came from. A path the server has and any other path then read alike.
"""
import html
import json
import os
import random
import re
from urllib.parse import quote

import pytest
from flask import Flask, Response

from annzarro.server import access, path_display
from annzarro.tests.server.test_no_server_paths import hosted, login  # noqa: F401  (hosted is a fixture)
from annzarro.tests.server.admin_helpers import grants_at

ROOT, OTHER = "/srv/with space/data", "/srv/with space/datb"
TEXT = path_display.FULL_PATH_TEXT


@pytest.fixture
def replied(monkeypatch):
    """``replied(body)``: what the hook makes of that reply to bob, who has the folder ``pub``."""
    grants = grants_at(f"{ROOT}/lab/pub")
    monkeypatch.setattr(access, "grants_of", lambda user, config=None: grants)
    monkeypatch.setattr(path_display, "_roots", lambda: [ROOT])

    def reply(body, status=404, user="bob", kind="application/json"):
        monkeypatch.setattr(access, "restricted_user", lambda: user)
        with Flask(__name__).test_request_context("/api/x"):
            text = body if isinstance(body, str) else json.dumps(body)
            return path_display._hide_reply(Response(text, status=status, mimetype=kind)).get_data(as_text=True)
    return reply


HELD = {
    "alone": "{}", "in a sentence": "not found: {}/x.", "in quotes": 'no "{}"', "after a line break": "one\n{}", "after a tab": "one\t{}",
    "after a control character": "one\x01{}", "a file address": "file://{}", "after a name": "a/{}", "after a percent sign": "a%{}", "after a dash": "a —{}",
    "JSON in the text": '{{"a": "{}"}}', "JSON in JSON": '{{"a": "{{\\"b\\": \\"{}\\"}}"}}',
}


@pytest.mark.parametrize("text", HELD.values(), ids=HELD)
@pytest.mark.parametrize("spell", [str, lambda path: path.replace("/", "%2F"), lambda path: path.replace("/", "\\u002f")],
                         ids=["plain", "percent-encoded", "escaped"])
def test_the_servers_folder_and_any_other_path_read_alike(replied, text, spell):
    said = {replied({"error": text.format(spell(path)), "reason": "not_found", "seen": [{text.format(spell(path)): 1}]}) for path in (ROOT, OTHER)}
    assert [json.loads(reply) for reply in said] == [{"error": TEXT, "reason": "not_found", "seen": [{TEXT: 1}]}]


def test_the_other_fields_stay(replied):
    body = {"error": f"no {OTHER}", "reason": "too_large", "exception": "FileNotFoundError", "estimate": {"bytes": 5, "cells": None}, "ok": False}
    assert json.loads(replied(body)) == {**body, "error": TEXT}


@pytest.mark.parametrize("text", ["not found: pub/a.zarr", "n/a, and/or, a / b, ../a, ./a, /", "KO (+/-), Cre+/-", "https://host/a.zarr s3://bucket/a gs://bucket/a gcs://bucket/a", f"http:/{ROOT}", f"http:/{OTHER}"])
def test_a_text_without_a_full_path_stays_byte_for_byte(replied, text):
    body = f'{{"error":  "{text}",\n "n": 1.50}}'
    assert replied(body) == body


def test_the_path_of_an_own_dataset_is_its_name(replied):
    assert json.loads(replied({"error": f"no cells in {ROOT}/lab/pub/a.zarr."})) == {"error": "no cells in pub/a.zarr."}
    assert json.loads(replied({"error": f"no cells in {ROOT}/lab/pub/a.zarr, see {OTHER}"})) == {"error": TEXT}
    assert json.loads(replied({"error": f"not found: {ROOT}/lab/pub/a.zarr", "reason": "not_found"})) == {"error": TEXT, "reason": "not_found"}


def test_text_and_pages(replied):
    assert replied(f"no {OTHER}", kind="text/plain") == TEXT and replied("no a.zarr", kind="text/plain") == "no a.zarr"
    page = '<link href="/static/a.css"><p>Signed <b>out</b></p>'
    assert replied(page, 405, kind="text/html") == page
    assert replied(f"{page}<p>{OTHER}</p>", kind="text/html") == TEXT


@pytest.mark.parametrize("path", ["/-a/b", "/.a", "/é", "/%41"])
def test_any_first_letter_of_a_name_counts(replied, path):
    assert json.loads(replied({"error": f"no {path}"})) == {"error": TEXT}


@pytest.mark.parametrize("levels", [2_000, 100_000])
def test_a_reply_too_deep_to_walk_is_the_sentence(replied, levels):
    """2,000 levels are read as JSON (by Python 3.12 and later) and are too deep to walk; 100,000 are too deep to read."""
    deep = '{"error": ' + "[" * levels + f'"{ROOT}"' + "]" * levels + "}"
    assert replied(deep) in (TEXT, json.dumps({"error": TEXT}))


def test_no_error_and_no_restriction_leave_other_paths(replied):
    assert json.loads(replied({"said": OTHER}, 200)) == {"said": OTHER}
    assert json.loads(replied({"error": f"{ROOT} {OTHER}"}, user=None)) == {"error": f"{ROOT} {OTHER}"}


def test_whatever_is_cut_from_a_reply_counts_as_a_full_path(replied, monkeypatch):
    """hide() and _FULL_PATH share their idea of where a path starts. A text one of them misses would tell the folder."""
    monkeypatch.setattr(path_display, "_grant_rules", lambda user: [])
    pieces = ["\u00a0", '{"a": "\\u00a0', '"}', ROOT, ROOT.replace("/", "%2F"), "/", "\\", "\\n", "\\u002f", "%", "%41", ".", "-", "~", " ", '"', ":", "a", "é", "//", "http:/", "file:", "\n", "\x01", "x/y"]
    chosen, missed, cut = random.Random(1), [], 0
    for _ in range(20_000):
        text = "".join(chosen.choices(pieces, k=chosen.randint(1, 6)))
        with_json = json.dumps([text])
        if path_display.hide(text, "bob") != text or path_display.hide(with_json, "bob") != with_json:
            cut += 1
            missed += [] if path_display._holds_a_path(text) else [text]
    assert cut > 1000 and not missed, missed[:5]


WINDOWS = {"drive": ("C:\\srv\\new data", "D:\\other\\x"), "share": ("\\\\host\\tab\\data", "\\\\other\\x\\y"),
           "long share": ("\\\\?\\UNC\\host\\tab", "\\\\?\\UNC\\other\\x")}


@pytest.mark.parametrize("text", HELD.values(), ids=HELD)
@pytest.mark.parametrize("root, other", WINDOWS.values(), ids=WINDOWS)
def test_a_windows_folder_and_any_other_windows_path_read_alike(replied, monkeypatch, root, other, text):
    if text == HELD["after a name"]:
        text = "a {}"                                  # a drive letter that goes on from a name is not one
    monkeypatch.setattr(path_display, "_roots", lambda: [root])
    for spell in (str, lambda path: path.replace("\\", "/"), lambda path: json.dumps(path)[1:-1], lambda path: quote(path, safe="")):
        said = {replied({"error": text.format(spell(path)), "reason": "not_found"}) for path in (root, other)}
        assert [json.loads(reply) for reply in said] == [{"error": TEXT, "reason": "not_found"}]


@pytest.mark.parametrize("text", ["one\\ntwo", "file:\\n", "a\\b", "ratio 1:2", "gene:CD4"])
def test_a_backslash_alone_is_no_windows_path(replied, text):
    assert json.loads(replied({"error": text})) == {"error": text}


@pytest.mark.parametrize("root", [root for root, _ in WINDOWS.values()], ids=WINDOWS)
def test_whatever_is_cut_of_a_windows_folder_counts_as_a_full_path(replied, monkeypatch, root):
    monkeypatch.setattr(path_display, "_grant_rules", lambda user: [])
    monkeypatch.setattr(path_display, "_roots", lambda: [root])
    pieces = [root, root.replace("\\", "/"), quote(root, safe=""), json.dumps(root)[1:-1], "/", "\\", "\\n", "%41", ".", "-", " ", '"', ":", "a", "é", "\n", "x\\y"]
    chosen, missed, cut = random.Random(2), [], 0
    for _ in range(5_000):
        text = "".join(chosen.choices(pieces, k=chosen.randint(1, 5)))
        if path_display.hide(text, "bob") != text:
            cut += 1
            missed += [] if path_display._holds_a_path(text) else [text]
    assert cut > 500 and not missed, missed[:5]


def test_a_request_a_route_refuses(hosted):  # noqa: F811
    """Through the app: the server's data folder, a folder beside it, and one that is nowhere."""
    bob, data = login(hosted, "bob"), hosted.data
    for send in (lambda path: bob.post("/api/v1/data/cell_groups", query_string={"dataset_path": "in.zarr"}, json={path + "/q": 1}),
                 lambda path: bob.get("/api/v1/data/info", query_string={"dataset_path": path + "/q.zarr"}),
                 lambda path: bob.get("/api/v1/directories/list", query_string={"path": path + "/q"})):
        replies = {(reply.status_code, reply.get_data()) for reply in map(send, (data, data[:-1] + "b", "/zz/none"))}
        assert len(replies) == 1 and next(iter(replies))[0] >= 400, replies
    assert bob.get("/logout").status_code == 405 and b"<form" in bob.get("/logout").data


SIGN_IN = {
    "opened": lambda client, field, sent: client.get("/login", query_string={field: sent}),
    "a form that expired": lambda client, field, sent: client.post("/login", data={field: sent, "username": "bob", "login_csrf": "wrong"}),
    "a wrong password": lambda client, field, sent: client.post("/login", data={field: sent, "username": "bob", "password": "wrong"}),
}


@pytest.mark.parametrize("ask", SIGN_IN.values(), ids=SIGN_IN)
@pytest.mark.parametrize("field, lead", [("next", ""), ("fragment", "#")])
def test_the_sign_in_page_gives_back_what_was_sent(hosted, field, lead, ask):  # noqa: F811
    """It repeats two fields in its form: as they came, whatever path they hold."""
    bob, data = login(hosted, "bob"), hosted.data
    paths = (data, data[:-1] + "b", "/zz/none")
    pages = [ask(bob, field, f"{lead}{path}/q") for path in paths]
    assert len({page.status_code for page in pages}) == 1 and pages[0].status_code in (200, 400)
    shown = [page.get_data(as_text=True).replace(html.escape(f"{lead}{path}/q"), "<P>") for page, path in zip(pages, paths)]
    assert len({re.sub(r'name="[a-z_]*csrf[a-z_]*" value="[^"]*"', "", page) for page in shown}) == 1
    if not (ask is SIGN_IN["opened"] and field == "fragment"):         # a browser never sends a fragment with the address
        assert all("<P>" in page for page in shown)


@pytest.mark.parametrize("ask", ["get", "post"])
def test_the_sign_in_page_names_no_folder_whatever_else_the_request_holds(hosted, tmp_path, ask):  # noqa: F811
    pub = os.path.join(hosted.data, "sub", "pub")
    os.makedirs(pub)
    (tmp_path / "elsewhere").mkdir()
    os.symlink(tmp_path / "elsewhere", os.path.join(pub, "link"))
    access.add_grant(hosted.config, "bob", "dir", pub, actor="alice")
    reply = getattr(login(hosted, "bob"), ask)("/login", query_string={"dir": "pub/link"})
    assert reply.status_code == {"get": 200, "post": 400}[ask] and hosted.data not in reply.get_data(as_text=True)


def test_a_route_that_reads_no_path_answers_alike_for_every_path(hosted):  # noqa: F811
    """Its status must not tell a folder of the server's from another. What another route refuses, it still refuses."""
    bob, data, asked = login(hosted, "bob"), hosted.data, 0
    for rule in hosted.url_map.iter_rules():
        if "GET" not in rule.methods or rule.arguments or access.gate_of(hosted, rule.endpoint) not in ("public", "panelset"):
            continue
        for name in ("dataset_path", "dataset_id", "dir"):
            replies = {bob.get(str(rule), query_string={name: path}).status_code for path in (data + "/q", data[:-1] + "b/q", "/zz/q")}
            assert len(replies) == 1, (str(rule), name, replies)
            asked += 1
    assert asked > 20
    for path in (f"{data}/out.zarr", "/etc"):
        assert bob.get("/api/v1/data/info", query_string={"dataset_path": path}).status_code == 404

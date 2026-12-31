"""What a guest is told beside the data: no folder, no account, no name of the computer, in answers and in errors of every open address."""
import os
import socket

import pytest

from annzarro.server import csrf, share_links, share_stamp
from annzarro.tests.server.admin_helpers import login, unsafe_headers
from annzarro.tests.server.test_share_guest import READS, addresses, guest, site     # noqa: F401

QUERIES = [{}, {"key": "nothing"}, {"key": "obs/A", "slice": "x"}, {"column": "nothing", "columns": "nothing", "names": "nothing"}, {"rows": "a:b", "cols": "-1"},
           {"axis": "nothing", "q": "c", "query": "c", "entity": "cells"}]


def told(reply):
    return reply.get_data(as_text=True) + "\n" + "\n".join(f"{k}: {v}" for k, v in reply.headers if k != "Set-Cookie")


def every_answer(app, client, own, token):
    """``(what was asked, the answer)`` for each open data address: by the name a guest is shown and by the whole path, with sense and without."""
    for rule, method in addresses(app):
        if rule.endpoint not in READS:
            continue
        for name in ("a.zarr", own):
            for query in QUERIES:
                parts = {a: name if a == "dataset_path" else query.get("key", "obs") for a in rule.arguments}
                with app.test_request_context():
                    url = rule.build(parts, append_unknown=False)[1]
                more = {} if method == "GET" else {"json": {**query, "dataset_path": name}, "headers": {csrf.CSRF_HEADER: token, "Origin": "http://localhost"}}
                yield (rule.endpoint, method, query), client.open(url, method=method, query_string={"dataset_path": name, **query}, **more)


def tellings(app, client, own, token, words):
    """``(the status codes, [(what was asked, code, word told)])``."""
    found, codes = [], set()
    for asked, reply in every_answer(app, client, own, token):
        codes.add(reply.status_code)
        text = told(reply)
        found += [(asked, reply.status_code, word) for word in words if word in text]
    return codes, found


@pytest.mark.parametrize("state", ["whole", "damaged", "names damaged"])
def test_no_answer_tells_a_folder_an_account_or_the_computer(site, state, monkeypatch):     # noqa: F811
    app, data = site
    own = os.path.join(data, "a.zarr")
    app.config["PROPAGATE_EXCEPTIONS"] = False
    _, client = guest(app, own)
    if state != "whole":
        if state == "damaged":
            look = share_stamp.cheap(own)
            monkeypatch.setattr(share_stamp, "cheap", lambda path: look)     # else the link waits, and no reading is reached
        for name in ("A", "_index") if state == "damaged" else ("_index",):
            for folder, _, files in os.walk(os.path.join(own, "obs", name)):
                for file in files:
                    if not file.startswith(".z") and file != "zarr.json":
                        with open(os.path.join(folder, file), "wb") as f:
                            f.write(b"\\x00nothing")
    words = {os.path.dirname(data), data, "alice", "root", socket.gethostname(), str(app.config["user_file"])} - {""}
    cookie = share_links.cookie_name(app.config)
    with app.test_request_context(headers={"Cookie": f"{cookie}={client.get_cookie(cookie).value}"}):
        token = share_links.csrf_token()
    codes, found = tellings(app, client, own, token, words)
    assert 429 not in codes and not found, found[:10]
    if state == "names damaged":
        assert codes & {401, 503} and 200 not in codes, codes
        return
    assert {200, 400, 404} <= codes and (state == "whole" or max(codes) >= 500), codes
    owner = login(app, "root")
    assert tellings(app, owner, own, unsafe_headers(owner)[csrf.CSRF_HEADER], {data})[1]          # the same questions do tell a folder to somebody who may read it

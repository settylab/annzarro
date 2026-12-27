"""What somebody who came by a share link reaches: ONE dataset, on the addresses that are open to them by name, and nothing else."""
import html
import os
import re
from urllib.parse import quote

import pytest

from annzarro.server import access, share_links
from annzarro.tests import zarr_compat
from annzarro.tests.server import agent_keys

#: Every address a guest is answered on. A new one is closed until it is marked with ``gate(kind, guest=True)`` and written here.
READS = {
    "get_data_X", "get_data_by_path", "cell_groups_route", "get_cells", "get_dataset_structure", "get_fingerprint", "gene_score_route", "get_genes",
    "get_data_info", "get_layer", "matrix_kind_route", "search_names", "names_duplicates", "names_index_status", "get_obs", "get_obsm",
    "get_obsm_dataframe_columns", "get_obsp", "get_paginated_data", "get_statistics", "get_subset_info", "locate_subset_rows", "get_uns", "get_var",
    "get_varm", "get_varm_dataframe_columns", "get_varp", "get_dataset_info", "get_dataset_metadata", "get_uns_data_alt", "get_uns_structure",
    "dataset_details", "dataset_info", "get_uns_data", "export_python_file", "get_anndata_structure"}
PAGE = {"get_config", "get_current_user", "policy_effective", "serve_static", "static", "login_page", "login", "logout", "site_security_txt", "site_robots", "site_page", "share_page", "share_open", "share_view"}


@pytest.fixture
def site(tmp_path, monkeypatch):
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent={"connections": True})
    monkeypatch.setattr("annzarro.server.share_policy.mode", lambda config: app.config.get("test_mode", "users"))
    monkeypatch.setattr("annzarro.server.share_policy.ticked", lambda config, user: user == "alice")
    monkeypatch.setattr("annzarro.server.share_policy.plain_http", lambda config: False)
    return app, os.path.realpath(app.config["data_dir"])


def guest(app, path):
    """``(id, a browser that opened a link of alice's)``."""
    with app.app_context():
        lid, token = share_links.make(app.config, "alice", path)
        _, cookie = share_links.open_with(app.config, token)
        name = share_links.cookie_name(app.config)
    client = app.test_client()
    client.set_cookie(name, cookie)
    return lid, client


def addresses(app):
    for rule in app.url_map.iter_rules():
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            yield rule, method


def ask(client, rule, method, dataset=None, twice=None):
    """``rule`` as a page asks it: the dataset in the address, the query and the body, wherever the route looks."""
    parts = {a: ("obs" if a != "dataset_path" else (dataset or "nothing.zarr")) for a in rule.arguments}
    with client.application.test_request_context():
        url = rule.build(parts, append_unknown=False)[1]
    query = [("dataset_path", d) for d in (dataset, twice) if d]
    more = {} if method == "GET" else {"json": {"dataset_path": dataset} if dataset else {}}
    return client.open(url, method=method, query_string=query, **more)


def test_the_open_addresses_are_these_and_no_others(site):
    app, _ = site
    assert {rule.endpoint for rule in app.url_map.iter_rules() if access.open_to_guests(app, rule.endpoint)} == READS | PAGE


def test_every_other_address_is_not_there(site):
    app, data = site
    own = os.path.join(data, "a.zarr")
    _, client = guest(app, own)
    closed = [(rule, method) for rule, method in addresses(app) if rule.endpoint not in READS | PAGE]
    assert len(closed) > 60
    for rule, method in closed:
        if rule.endpoint == "agent.collect":       # a program's: its cookies are left out before AnnZarro sees the request
            assert ask(client, rule, method, own).get_json() == ask(app.test_client(), rule, method, own).get_json()
            continue
        reply = ask(client, rule, method, own)
        assert (reply.status_code, reply.get_json()) == (404, {"error": "Not found", "reason": "not_found"}), (method, rule.rule)


def test_the_own_dataset_is_read_and_no_other_word_opens_one(site):
    app, data = site
    own, other = os.path.join(data, "a.zarr"), os.path.join(data, "b.zarr")
    _, client = guest(app, own)
    assert client.get("/api/v1/data/obs", query_string={"dataset_path": own}).status_code == 200
    assert client.get("/api/v1/data/obs", query_string={"dataset_path": "a.zarr"}).status_code == 200
    for rule, method in addresses(app):
        if rule.endpoint not in READS:
            continue
        for named in ({"dataset": other}, {"dataset": None}, {"dataset": own, "twice": other}, {"dataset": data}, {"dataset": os.path.join(own, "obs")},
                      {"dataset": own + "/../b.zarr"}, {"dataset": "https://example.org/a.zarr"}):
            if rule.arguments & {"dataset_path"} and named["dataset"] is None:
                continue
            reply = ask(client, rule, method, **named)
            assert reply.status_code in (403, 404), (method, rule.rule, named, reply.status_code, reply.get_data()[:200])
            assert data not in reply.get_data(as_text=True).replace(str(named["dataset"]), ""), (rule.rule, named)


def test_a_link_to_another_dataset_inside_the_folder_is_not_the_own_one(site):
    app, data = site
    _, client = guest(app, os.path.join(data, "a.zarr"))
    os.symlink(os.path.join(data, "b.zarr"), os.path.join(data, "c.zarr"))
    os.symlink(os.path.join(data, "a.zarr"), os.path.join(data, "same.zarr"))
    ask_obs = lambda name: client.get("/api/v1/data/obs", query_string={"dataset_path": os.path.join(data, name)}).status_code     # noqa: E731
    assert (ask_obs("c.zarr"), ask_obs("same.zarr")) == (404, 200)


def test_the_browser_that_had_the_link_reads_that_it_ended_and_a_stranger_does_not(site):
    app, data = site
    own = os.path.join(data, "a.zarr")
    lid, client = guest(app, own)
    read = lambda c: c.get("/api/v1/data/obs", query_string={"dataset_path": own})     # noqa: E731
    assert read(client).status_code == 200
    with app.app_context():
        share_links.end(app.config, lid)
    ended, stranger = read(client), read(app.test_client())
    assert (ended.status_code, ended.get_json()["reason"]) == (401, "share_ended")
    assert (stranger.status_code, stranger.get_json()["reason"]) == (401, "login_required")


def test_a_sign_in_wins_over_the_guests_cookie(site):
    app, data = site
    _, client = guest(app, os.path.join(data, "a.zarr"))
    agent_keys.Tab(app, "a", "bob")          # bob is there
    with client.session_transaction() as session:
        session["user_id"], session["login_at"], session["last_activity"] = "bob", 4_000_000_000, 4_000_000_000
    assert client.get("/api/v1/data/obs", query_string={"dataset_path": os.path.join(data, "b.zarr")}).status_code == 200


def test_a_guests_change_of_nothing_still_needs_the_page_it_came_from(site):
    app, data = site
    own = os.path.join(data, "a.zarr")
    _, client = guest(app, own)
    post = lambda **headers: client.post("/api/v1/data/cell_groups", query_string={"dataset_path": own}, json={}, headers=headers)     # noqa: E731
    assert post().status_code == 403 and post(**{"X-AnnZarro-CSRF": "x" * 64}).status_code == 403
    with app.test_request_context(headers={"Cookie": f"{share_links.cookie_name(app.config)}={client.get_cookie(share_links.cookie_name(app.config)).value}"}):
        token = share_links.csrf_token()
    assert post(**{"X-AnnZarro-CSRF": token}).status_code != 403
    assert post(**{"X-AnnZarro-CSRF": token, "Origin": "https://elsewhere.example"}).status_code == 403


def test_a_guests_answers_are_kept_nowhere(site):
    app, data = site
    own = os.path.join(data, "a.zarr")
    _, client = guest(app, own)
    assert "no-store" in client.get("/api/v1/data/obs", query_string={"dataset_path": own}).headers["Cache-Control"]


def test_a_link_opens_nothing_where_nobody_signs_in(site):
    app, data = site
    own = os.path.join(data, "a.zarr")
    _, client = guest(app, own)
    app.config["test_mode"] = "off"
    assert client.get("/api/v1/data/obs", query_string={"dataset_path": own}).status_code == 401


KEYS = ("annzarro", "annzarro/panel_sets", "annzarro%2Fpanel_sets", "annzarro%252Fpanel_sets", "AnnZarro/panel_sets", "palette/../annzarro", "palette/%2e%2e/annzarro",
        ".%2Fannzarro", "palette%5C..%5Cannzarro", "%2Fannzarro")


def test_panel_sets_kept_in_the_dataset_are_not_the_guests(site):
    import zarr
    app, data = site
    own = os.path.join(data, "a.zarr")
    uns = zarr.open_group(own, mode="a", **({"use_consolidated": False} if zarr_compat.ZARR_V3 else {}))["uns"]
    uns.require_group("annzarro").require_group("panel_sets").require_group("a-set-of-bobs")
    uns.require_group("palette").require_group("inner")
    zarr.consolidate_metadata(own)
    _, client = guest(app, own)
    own_query = {"dataset_path": own}
    for address in ("/api/v1/data/uns/", "/api/v1/datasets/uns/", "/api/v1/datasets/a.zarr/uns/"):
        for key in KEYS:
            reply = client.get(address + key, query_string=own_query)
            assert (reply.status_code, "a-set-of-bobs" in reply.get_data(as_text=True)) == (404, False), (address, key, reply.get_data()[:200])
        assert client.get(address + "palette/inner", query_string=own_query).status_code == 200
    for name in ("path", "data_path", "key", "column_name", "cols", "columns"):
        for key in ("uns/annzarro/panel_sets", "../uns/annzarro/panel_sets", "obs/../uns/annzarro/panel_sets"):
            for where in ("by_path", "obs", "obsm/X_umap", "paginated", "obsm_dataframe_columns"):
                assert "a-set-of-bobs" not in client.get("/api/v1/data/" + where, query_string={**own_query, name: key}).get_data(as_text=True)
    assert "annzarro" not in client.get("/api/v1/datasets/a.zarr/uns/structure").get_json()["uns_structure"]
    ask_for = lambda address: client.get(address, query_string={"dataset_path": "a.zarr"}).get_json()     # noqa: E731
    details = client.get("/api/v1/datasets/details", query_string={"path": "a.zarr", "check": "0"}).get_json()
    top = {path.split("/")[0] for path in details["uns_paths"]}
    assert "palette" in top and "annzarro" not in top and details["uns_count"] == len(top), "the number is of what is told"
    keys, whole = ask_for("/api/v1/data/dataset_structure")["uns"]["keys"], ask_for("/api/v1/zarr/to_anndata")
    assert "palette" in keys and "annzarro" not in keys
    assert "palette" in whole["uns"] and "annzarro" not in whole["uns"] and "annzarro" not in whole["uns_structure"]


def test_the_page_of_a_guest_is_told_nothing_of_the_server_or_its_users(site):
    app, data = site
    _, client = guest(app, os.path.join(data, "a.zarr"))
    told = {path: client.get(path) for path in ("/", "/api/v1/config", "/api/v1/auth/me", "/api/v1/policy/effective")}
    assert {path: reply.status_code for path, reply in told.items()} == dict.fromkeys(told, 200)
    for path, reply in told.items():
        text = reply.get_data(as_text=True)
        assert data not in text and "alice" not in text and "b.zarr" not in text, path
    assert set(told["/api/v1/config"].get_json()) <= {
        "annzarro_version", "app_name", "project_description", "site", "ui", "electron_mode", "local_mode", "single_user", "integrations"}
    me = told["/api/v1/auth/me"].get_json()
    assert {key for key, value in me.items() if value is True} == {"auth_enabled", "restricted", "guest"} and me["username"] is None


def test_the_address_of_a_link_that_ended_says_so_in_place_of_the_sign_in(site):
    app, data = site
    lid, client = guest(app, os.path.join(data, "a.zarr"))
    pages = ("/", "/?dataset_path=a.zarr", "/?dataset_path=" + os.path.join(data, "a.zarr"))
    there = ["/login", "/login?next=/%3Fdataset_path%3Da.zarr", "/login?next=" + quote("/?dataset_path=" + os.path.join(data, "a.zarr"), safe="/")]

    def ways(page):
        """Where somebody with an account here is sent to sign in."""
        return html.unescape(re.search(r'Have an account here\? <a href="([^"]+)">Sign in</a>', client.get(page).get_data(as_text=True)).group(1))
    with app.app_context():
        share_links.hold(app.config, lid, "replaced")
    assert [ways(page) for page in pages] == there
    assert ["This link is on hold" in client.get(page).get_data(as_text=True) for page in pages] == [True] * 3
    with app.app_context():
        share_links.end(app.config, lid)
    assert ["This link has ended." in client.get(page).get_data(as_text=True) for page in pages] == [True] * 3
    assert [ways(page) for page in pages] == there
    assert "This link has ended." not in app.test_client().get("/", follow_redirects=True).get_data(as_text=True)

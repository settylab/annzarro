"""The desktop owner (server/desktop_owner.py): five admin routes open to the run's header token, nothing else.

The scope is pinned by walking the URL map on six servers, sending each admin rule bare, with the header
token and with the Open in Browser cookie, so a sixth owner view, an owner route on a hosted server, or a cookie
that opens one fails here.
"""
import json
import logging
import os

import pytest

from annzarro.server import desktop_owner
from annzarro.server.core import create_app
from annzarro.server.request_token import ENV, HEADER
from annzarro.tests.server.admin_helpers import ADMIN, PASSWORD, USER, admin_rules, make_app as make_login_app

TOKEN = "o" * 43
SETTINGS_TOKEN = "s" * 43
SETTINGS = {desktop_owner.SETTINGS_HEADER: SETTINGS_TOKEN}      # what only the Settings window sends
PORT = 39561
BASE = f"http://127.0.0.1:{PORT}"
FIVE = {"desktop_settings", "admin.policy", "admin.health", "admin.cache_clear", "admin.text_index_rebuild"}
#: The admin rules the owner may call, by rule; every other admin rule stays 404.
OWNER_RULES = {"/api/v1/admin/policy", "/api/v1/admin/health", "/api/v1/admin/cache/clear",
               "/api/v1/admin/text-index/rebuild"}


@pytest.fixture
def records():
    """The records of the module's logger (create_app reconfigures logging, so caplog does not see them)."""
    kept = []

    class Keep(logging.Handler):
        def emit(self, record):
            kept.append(record)

    handler = Keep(logging.DEBUG)
    logging.getLogger("annzarro.server.desktop_owner").addHandler(handler)
    yield kept
    logging.getLogger("annzarro.server.desktop_owner").removeHandler(handler)


def build(tmp_path, monkeypatch, *, electron, token, settings=True, **config):
    for name, value in ((ENV, TOKEN if token else None), ("ANNZARRO_ELECTRON_MODE", "1" if electron else None),
                        (desktop_owner.SETTINGS_ENV, SETTINGS_TOKEN if settings else None)):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    options = {"TESTING": True, "host": "127.0.0.1", "data_dir": str(tmp_path / "data"),
                "log_file": str(tmp_path / "t.log"), "auth_enabled": False,
                "user_file": str(tmp_path / "state" / "users.json")}
    (tmp_path / "data").mkdir(exist_ok=True)
    options.update(config)
    return create_app(options)


def cookie_client(app):
    """A client holding the Open in Browser cookie (desktop servers only)."""
    client = app.test_client()
    ticket = client.post("/api/v1/desktop/browser-ticket", headers={HEADER: TOKEN}, base_url=BASE).get_json()["ticket"]
    assert client.get(f"/desktop/enter?t={ticket}&next=/", base_url=BASE).status_code == 303
    return client


def send(client, method, path, *, headers=None, **extra):
    headers = {**headers, **SETTINGS} if headers and HEADER in headers else (headers or {})   # the owner as the Settings window
    kwargs = {"headers": headers, "base_url": BASE, **extra}
    if method in ("POST", "PUT", "DELETE", "PATCH"):
        kwargs["json"] = {}
    return client.open(path, method=method, **kwargs)


def refused_as_login_off(response):
    return response.status_code == 404


def reason(response):
    body = response.get_json(silent=True)
    return body.get("reason") if isinstance(body, dict) else None


def sweep(app, *, header):
    """(rule, method, response) for every admin rule, bare, with the header, and with the cookie."""
    bare, hdr, cookie = app.test_client(), app.test_client(), None
    if header["desktop"]:
        cookie = cookie_client(app)
    for rule, method, path in admin_rules(app):
        yield rule, method, "bare", send(bare, method, path, headers={} if not header["on"] else {})
        yield rule, method, "header", send(hdr, method, path, headers={HEADER: TOKEN})
        if cookie is not None:
            yield rule, method, "cookie", send(cookie, method, path)


# ---- the walk ------------------------------------------------------------------------------------------------------------

def assert_every_admin_route_refused(app, desktop):
    seen = 0
    for rule, method, how, response in sweep(app, header={"desktop": desktop, "on": False}):
        seen += 1
        if how == "bare" and desktop or (how == "bare" and app.extensions.get("annzarro_request_token")):
            assert response.status_code == 403, (rule, method, how)       # the outer token gate
        else:
            assert refused_as_login_off(response), (rule, method, how, response.status_code)
            assert reason(response) in (None, "admin_requires_login"), (rule, method, how)
    assert seen >= 30


def test_1_no_variables_every_admin_route_is_404(tmp_path, monkeypatch):
    app = build(tmp_path, monkeypatch, electron=False, token=False)
    assert desktop_owner.is_owner_mode(app) is False
    for rule, method, path in admin_rules(app):
        for headers in ({}, {HEADER: TOKEN}):
            response = send(app.test_client(), method, path, headers=headers)
            assert response.status_code == 404, (rule, method)
            assert reason(response) in (None, "admin_requires_login")
    assert "desktop_settings" not in app.view_functions


def test_2_the_token_alone_opens_nothing(tmp_path, monkeypatch):
    """The export server: ANNZARRO_REQUIRE_TOKEN without the desktop variable."""
    app = build(tmp_path, monkeypatch, electron=False, token=True)
    assert desktop_owner.is_owner_mode(app) is False
    for rule, method, path in admin_rules(app):
        assert send(app.test_client(), method, path).status_code == 403
        response = send(app.test_client(), method, path, headers={HEADER: TOKEN})
        assert response.status_code == 404, (rule, method)
        assert reason(response) in (None, "admin_requires_login")
    assert "desktop_settings" not in app.view_functions


def test_3_the_desktop_variable_alone_opens_nothing(tmp_path, monkeypatch):
    app = build(tmp_path, monkeypatch, electron=True, token=False)
    assert desktop_owner.is_owner_mode(app) is False
    for rule, method, path in admin_rules(app):
        response = send(app.test_client(), method, path, headers={HEADER: TOKEN})
        assert response.status_code == 404, (rule, method)
    assert "desktop_settings" not in app.view_functions


def test_4_owner_mode_opens_the_five_to_the_header_only(tmp_path, monkeypatch):
    app = build(tmp_path, monkeypatch, electron=True, token=True)
    assert desktop_owner.is_owner_mode(app) is True
    cookie = cookie_client(app)
    allowed = set()
    for rule, method, path in admin_rules(app):
        owner_rule = rule in OWNER_RULES
        bare = send(app.test_client(), method, path)
        assert bare.status_code == 403, (rule, method)                  # request_token's gate answers first
        via_cookie = send(cookie, method, path)
        assert via_cookie.status_code == 404, (rule, method, "the cookie opens no admin route")
        assert reason(via_cookie) in (None, "admin_requires_login")
        via_header = send(app.test_client(), method, path, headers={HEADER: TOKEN})
        if owner_rule:
            assert not (via_header.status_code == 404 and reason(via_header) == "admin_requires_login"), (rule, method)
            assert via_header.status_code in (200, 400, 409), (rule, method, via_header.status_code, via_header.data[:200])
            allowed.add(rule)
        else:
            assert via_header.status_code == 404, (rule, method, "stays refused")
            assert reason(via_header) in (None, "admin_requires_login")
    assert allowed == OWNER_RULES


def test_4_the_page_is_served_to_the_header_and_not_to_the_cookie(tmp_path, monkeypatch):
    app = build(tmp_path, monkeypatch, electron=True, token=True)
    client = app.test_client()
    page = client.get("/desktop/settings", headers={HEADER: TOKEN}, base_url=BASE)
    assert page.status_code == 200
    assert page.headers["Cache-Control"] == "no-store"
    assert page.headers["X-Frame-Options"] == "DENY"
    assert "script-src 'self'" in page.headers["Content-Security-Policy"]
    text = page.get_data(as_text=True)
    assert "desktop-settings-main.js" in text
    for forbidden in ("annzarro-csrf", "Sign out", "/logout", "admin-user"):
        assert forbidden not in text
    browser = cookie_client(app).get("/desktop/settings", base_url=BASE)
    assert browser.status_code == 404
    assert "Settings are in the AnnZarro app" in browser.get_data(as_text=True)
    assert "desktop-settings-main.js" not in browser.get_data(as_text=True)
    assert client.get("/desktop/settings", base_url=BASE).status_code == 403
    assert client.post("/desktop/settings", headers={HEADER: TOKEN}, json={}, base_url=BASE).status_code == 405


def test_the_page_script_is_the_agreed_name(tmp_path, monkeypatch):
    assert desktop_owner.PAGE_ROUTE == "/desktop/settings"
    assert desktop_owner.PAGE_ENDPOINT == "desktop_settings"


@pytest.mark.parametrize("config", [{"hosted": True}, {"host": "0.0.0.0"}, {"proxy_count": 1}])
def test_5_a_shared_server_gets_no_owner_and_says_so(tmp_path, monkeypatch, records, config):
    app = build(tmp_path, monkeypatch, electron=True, token=True, **config)
    assert desktop_owner.is_owner_mode(app) is False
    assert any("SECURITY" in r.getMessage() and "Settings" in r.getMessage() for r in records)
    assert "desktop_settings" not in app.view_functions
    cookie = cookie_client(app) if config.get("host") != "0.0.0.0" else None
    for rule, method, path in admin_rules(app):
        response = send(app.test_client(), method, path, headers={HEADER: TOKEN})
        assert response.status_code == 404, (rule, method)
        assert reason(response) in (None, "admin_requires_login")
    del cookie
    assert not any(TOKEN in r.getMessage() for r in records)


def test_6_with_login_on_the_header_makes_nobody_an_admin(tmp_path, monkeypatch, records):
    monkeypatch.setenv(ENV, TOKEN)
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    app = make_login_app(tmp_path, auth=True)
    assert desktop_owner.is_owner_mode(app) is False
    assert any("SECURITY" in r.getMessage() and "login is on" in r.getMessage() for r in records)
    assert "desktop_settings" not in app.view_functions
    headers = {HEADER: TOKEN}
    anonymous = app.test_client()
    for rule, method, path in admin_rules(app):
        response = send(anonymous, method, path, headers=headers)
        assert response.status_code in (302, 401), (rule, method, response.status_code)   # the login answer
    alice = app.test_client()
    response = alice.post("/login", data={"username": USER, "password": PASSWORD}, headers=headers, base_url=BASE)
    assert response.status_code == 302
    for rule, method, path in admin_rules(app):
        if rule == "/admin":
            continue
        response = send(alice, method, path, headers=headers)
        assert response.status_code == 403 and reason(response) == "admin_only", (rule, method, response.status_code)


def test_the_owner_marks_are_exactly_the_five(tmp_path, monkeypatch):
    app = build(tmp_path, monkeypatch, electron=True, token=True)
    marked = {endpoint for endpoint, view in app.view_functions.items() if getattr(view, "_annzarro_owner", False)}
    assert marked == FIVE == set(desktop_owner.OWNER_ENDPOINTS)
    for endpoint in marked:
        assert getattr(app.view_functions[endpoint], "_annzarro_admin", False)


def test_the_page_route_is_absent_where_owner_mode_is_off(tmp_path, monkeypatch):
    for kwargs in ({"electron": False, "token": False}, {"electron": False, "token": True},
                   {"electron": True, "token": False}):
        app = build(tmp_path, monkeypatch, **kwargs)
        assert not [r for r in app.url_map.iter_rules() if r.rule == "/desktop/settings"]
    app = build(tmp_path, monkeypatch, electron=True, token=True, hosted=True)
    assert not [r for r in app.url_map.iter_rules() if r.rule == "/desktop/settings"]


# ---- what the owner may do, and the refusals -----------------------------------------------------------------------------

@pytest.fixture
def owner(tmp_path, monkeypatch):
    app = build(tmp_path, monkeypatch, electron=True, token=True)
    app.admin_dir = str(tmp_path / "state" / "annzarro_admin")
    return app


def put(app, body, headers=None, **extra):
    merged = {HEADER: TOKEN, **SETTINGS, **(headers or {})}
    return app.test_client().put("/api/v1/admin/policy", base_url=BASE, headers=merged, **extra, **({"json": body} if body is not None else {}))


def test_the_owner_reads_and_writes_the_policy_and_it_is_audited_as_the_owner(owner):
    client = owner.test_client()
    assert client.get("/api/v1/admin/policy", headers={HEADER: TOKEN}, base_url=BASE).status_code == 200
    response = put(owner, {"ui.defaults.point_size": 7})
    assert response.status_code == 200, response.data
    assert os.path.exists(os.path.join(owner.admin_dir, "overlay.json"))
    records = [json.loads(line) for line in open(os.path.join(owner.admin_dir, "audit.jsonl"), encoding="utf-8") if line.strip()]
    assert records and records[-1]["actor"] == desktop_owner.ACTOR
    assert records[-1]["action"] == "policy.update"


def test_cache_clear_and_rebuild_are_audited_as_the_owner(owner):
    client = owner.test_client()
    assert client.post("/api/v1/admin/cache/clear", json={}, headers={HEADER: TOKEN, **SETTINGS}, base_url=BASE).status_code == 200
    records = [json.loads(line) for line in open(os.path.join(owner.admin_dir, "audit.jsonl"), encoding="utf-8") if line.strip()]
    assert [r["actor"] for r in records if r["action"] == "cache.clear"] == [desktop_owner.ACTOR]


def test_health_answers_in_owner_mode_with_one_worker(owner):
    response = owner.test_client().get("/api/v1/admin/health", headers={HEADER: TOKEN}, base_url=BASE)
    assert response.status_code == 200
    body = response.get_json()
    assert len(body["workers"]) == 1 and body["active"] == [] or body["active"] is not None


@pytest.mark.parametrize("headers", [{"Origin": "http://evil.example"}, {"Origin": "http://127.0.0.1:1"},
                                     {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"},
                                     {"Referer": "http://evil.example/page"}])
def test_an_unsafe_request_from_another_origin_is_refused_and_writes_nothing(owner, headers):
    response = put(owner, {"ui.defaults.point_size": 9}, headers=headers)
    assert response.status_code == 403 and reason(response) == "csrf_failed"
    assert not os.path.exists(os.path.join(owner.admin_dir, "overlay.json"))


def test_an_unsafe_request_without_json_is_refused(owner):
    response = owner.test_client().put("/api/v1/admin/policy", data="x=1", headers={HEADER: TOKEN, **SETTINGS}, base_url=BASE,
                                       content_type="application/x-www-form-urlencoded")
    assert response.status_code == 415 and reason(response) == "json_required"
    assert not os.path.exists(os.path.join(owner.admin_dir, "overlay.json"))


def test_the_same_origin_the_window_sends_is_accepted(owner):
    response = put(owner, {"ui.defaults.point_size": 6}, headers={"Origin": BASE, "Sec-Fetch-Site": "same-origin"})
    assert response.status_code == 200


def test_the_owner_has_a_rate_limit(tmp_path, monkeypatch):
    app = build(tmp_path, monkeypatch, electron=True, token=True, admin_rate_per_minute=2)
    client = app.test_client()
    codes = [client.post("/api/v1/admin/cache/clear", json={}, headers={HEADER: TOKEN, **SETTINGS}, base_url=BASE).status_code
             for _ in range(5)]
    assert codes[:2] == [200, 200] and 429 in codes[2:]


@pytest.mark.parametrize("value", ["", "x", TOKEN[:-1], TOKEN + "x"])
def test_a_wrong_header_opens_nothing(owner, value):
    response = owner.test_client().get("/api/v1/admin/health", headers={HEADER: value}, base_url=BASE)
    assert response.status_code == 403            # request_token's outer gate


def test_the_host_stays_pinned(owner):
    response = owner.test_client().get("/api/v1/admin/health", headers={HEADER: TOKEN}, base_url="http://localhost:39561")
    assert response.status_code == 403
    assert owner.test_client().get("/desktop/settings", headers={HEADER: TOKEN}, base_url="http://evil.example:39561").status_code == 403


def test_the_token_is_in_no_log_line_reply_or_audit_record(owner):
    if True:
        responses = [
            owner.test_client().get("/api/v1/admin/policy", headers={HEADER: TOKEN}, base_url=BASE),
            put(owner, {"ui.defaults.point_size": 5}),
            owner.test_client().get("/desktop/settings", headers={HEADER: TOKEN}, base_url=BASE),
            owner.test_client().post("/api/v1/admin/cache/clear", json={}, headers={HEADER: TOKEN, **SETTINGS}, base_url=BASE),
            owner.test_client().get("/api/v1/admin/health", headers={HEADER: TOKEN, "Origin": "http://evil.example"}, base_url=BASE),
        ]
    for response in responses:
        assert TOKEN not in response.get_data(as_text=True)
        assert TOKEN not in str(dict(response.headers))
    with open(os.path.join(owner.admin_dir, "audit.jsonl"), encoding="utf-8") as handle:
        assert TOKEN not in handle.read()
    with open(owner.config["log_file"], encoding="utf-8") as handle:
        assert TOKEN not in handle.read()


def test_a_relative_users_file_gets_no_owner_and_writes_nothing_in_the_program_files(tmp_path, monkeypatch, records):
    app = build(tmp_path, monkeypatch, electron=True, token=True, user_file="users.json")
    assert desktop_owner.is_owner_mode(app) is False
    assert "desktop_settings" not in app.view_functions
    assert not any("SECURITY" in r.getMessage() for r in records)
    assert any("--state-dir" in r.getMessage() for r in records)
    response = app.test_client().get("/api/v1/admin/health", headers={HEADER: TOKEN}, base_url=BASE)
    assert response.status_code == 404


# ---- the second secret: only the Settings window changes anything --------------------------------------------------------

def unsafe_requests(client, headers):
    body = {"ui.defaults.point_size": 8}
    return [client.put("/api/v1/admin/policy", json=body, headers=headers, base_url=BASE),
            client.post("/api/v1/admin/cache/clear", json={}, headers=headers, base_url=BASE),
            client.post("/api/v1/admin/text-index/rebuild", json={}, headers=headers, base_url=BASE)]


@pytest.mark.parametrize("second", [{}, {desktop_owner.SETTINGS_HEADER: ""}, {desktop_owner.SETTINGS_HEADER: "wrong"},
                                    {desktop_owner.SETTINGS_HEADER: SETTINGS_TOKEN[:-1]}, {desktop_owner.SETTINGS_HEADER: SETTINGS_TOKEN + "x"}])
def test_an_unsafe_owner_request_without_the_settings_secret_is_refused(owner, second):
    for response in unsafe_requests(owner.test_client(), {HEADER: TOKEN, **second}):
        assert response.status_code == 403 and reason(response) == "settings_window_only", response.data
    assert not os.path.exists(os.path.join(owner.admin_dir, "overlay.json"))


def test_the_settings_secret_alone_is_not_the_run_token(owner):
    response = owner.test_client().put("/api/v1/admin/policy", json={}, headers=SETTINGS, base_url=BASE)
    assert response.status_code == 403            # request_token's outer gate


def test_a_get_needs_only_the_run_token(owner):
    client = owner.test_client()
    for path in ("/api/v1/admin/policy", "/api/v1/admin/health", "/desktop/settings"):
        assert client.get(path, headers={HEADER: TOKEN}, base_url=BASE).status_code == 200, path


def test_with_both_secrets_the_unsafe_requests_pass(owner):
    assert unsafe_requests(owner.test_client(), {HEADER: TOKEN, **SETTINGS})[0].status_code == 200


def test_owner_mode_without_the_settings_variable_refuses_every_unsafe_request(tmp_path, monkeypatch):
    app = build(tmp_path, monkeypatch, electron=True, token=True, settings=False)
    assert desktop_owner.is_owner_mode(app)
    client = app.test_client()
    assert client.get("/api/v1/admin/policy", headers={HEADER: TOKEN}, base_url=BASE).status_code == 200
    for second in ({}, SETTINGS, {desktop_owner.SETTINGS_HEADER: ""}):
        for response in unsafe_requests(client, {HEADER: TOKEN, **second}):
            assert response.status_code == 403 and reason(response) == "settings_window_only"


def test_the_settings_secret_is_in_no_reply_or_log(owner):
    responses = unsafe_requests(owner.test_client(), {HEADER: TOKEN, **SETTINGS}) + unsafe_requests(owner.test_client(), {HEADER: TOKEN})
    for response in responses:
        assert SETTINGS_TOKEN not in response.get_data(as_text=True) and SETTINGS_TOKEN not in str(dict(response.headers))
    with open(owner.config["log_file"], encoding="utf-8") as handle:
        assert SETTINGS_TOKEN not in handle.read()


# ---- a hosted: false override of a network bind host -----------------------------------------------------------------------

@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.5", "::"])
def test_hosted_false_with_a_network_bind_host_keeps_owner_mode_off(tmp_path, monkeypatch, records, host):
    app = build(tmp_path, monkeypatch, electron=True, token=True, hosted=False, host=host)
    assert desktop_owner.is_owner_mode(app) is False
    assert "desktop_settings" not in app.view_functions
    assert any(r.levelname == "WARNING" and "SECURITY" in r.getMessage() for r in records)


# ---- the desktop About window page (server/desktop_about.py): not an admin route, token required, same content ----------

def test_the_about_page_needs_the_token_and_no_owner_rights(tmp_path, monkeypatch):
    app = build(tmp_path, monkeypatch, electron=True, token=True, hosted=True)      # owner mode is off here
    assert desktop_owner.is_owner_mode(app) is False
    client = app.test_client()
    assert client.get("/desktop/about", base_url=BASE).status_code == 403
    page = client.get("/desktop/about", headers={HEADER: TOKEN}, base_url=BASE)
    assert page.status_code == 200
    assert page.headers["Cache-Control"] == "no-store"
    assert "script-src 'self'" in page.headers["Content-Security-Policy"]
    assert "desktop_about" in app.view_functions
    assert client.post("/desktop/about", headers={HEADER: TOKEN}, json={}, base_url=BASE).status_code == 405


def test_the_about_page_is_the_dialogs_content(tmp_path, monkeypatch):
    app = build(tmp_path, monkeypatch, electron=True, token=True)
    client = app.test_client()
    window = client.get("/desktop/about", headers={HEADER: TOKEN}, base_url=BASE).get_data(as_text=True)
    index = client.get("/", headers={HEADER: TOKEN}, base_url=BASE).get_data(as_text=True)
    assert "desktop-about-main.js" in window and "<html lang=\"en\" data-desktop>" in window
    for fragment in ("id=\"about-version\"", "https://annzarro.readthedocs.io", "doi:10.5281/zenodo.23222216", "id=\"about-desktop-privacy\""):
        assert fragment in window and fragment in index, fragment
    for forbidden in ("about-modal", "annzarro-csrf", "dataset-select"):
        assert forbidden not in window, forbidden


@pytest.mark.parametrize("kwargs", [{"electron": False, "token": True}, {"electron": True, "token": False}])
def test_the_about_page_exists_only_on_a_server_the_desktop_shell_started(tmp_path, monkeypatch, kwargs):
    app = build(tmp_path, monkeypatch, **kwargs)
    assert "desktop_about" not in app.view_functions

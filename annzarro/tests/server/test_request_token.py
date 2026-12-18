"""``ANNZARRO_REQUIRE_TOKEN``: the server of an export run answers only requests that carry its token."""
import pytest

from annzarro.server.core import create_app
from annzarro.server.request_token import ENV, HEADER

TOKEN = "t" * 43


def make_app(tmp_path):
    return create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(tmp_path), "log_file": str(tmp_path / "t.log"),
                       "auth_enabled": False})


@pytest.fixture
def guarded(tmp_path, monkeypatch):
    monkeypatch.setenv(ENV, TOKEN)
    return make_app(tmp_path).test_client()


@pytest.mark.parametrize("path", ["/", "/api/v1/config", "/static/js/main.js", "/api/v1/nothing-here"])
def test_every_route_refuses_a_request_without_the_token(guarded, path):
    response = guarded.get(path)
    assert response.status_code == 403
    assert b"forbidden" in response.data


@pytest.mark.parametrize("value", ["", "x", TOKEN[:-1], TOKEN + "x", TOKEN.upper()])
def test_a_wrong_token_is_refused(guarded, value):
    assert guarded.get("/api/v1/config", headers={HEADER: value}).status_code == 403


def test_the_right_token_is_served_pages_scripts_and_data(guarded):
    headers = {HEADER: TOKEN}
    assert guarded.get("/api/v1/config", headers=headers).status_code == 200
    assert guarded.get("/", headers=headers).status_code == 200
    assert guarded.get("/static/js/main.js", headers=headers).status_code == 200


def test_unsafe_methods_are_refused_without_the_token_before_anything_else_runs(guarded):
    assert guarded.post("/api/v1/config", json={}).status_code == 403
    assert guarded.delete("/api/v1/config").status_code == 403


def test_without_the_variable_nothing_changes(tmp_path, monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    client = make_app(tmp_path).test_client()
    assert client.get("/api/v1/config").status_code == 200
    assert client.get("/api/v1/config", headers={HEADER: "anything"}).status_code == 200


def test_an_empty_variable_means_no_token(tmp_path, monkeypatch):
    monkeypatch.setenv(ENV, "")
    assert make_app(tmp_path).test_client().get("/api/v1/config").status_code == 200


# ---- the desktop app's own server (ANNZARRO_ELECTRON_MODE=1) ---------------------------------------------------------------------

import logging
import re
import time

from annzarro.server import request_token

PORT = 39555
BASE = f"http://127.0.0.1:{PORT}"
ENTER = "/desktop/enter"
TICKET = "/api/v1/desktop/browser-ticket"


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    monkeypatch.setenv(ENV, TOKEN)
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    return make_app(tmp_path).test_client()


def ticket(client):
    response = client.post(TICKET, headers={HEADER: TOKEN}, base_url=BASE)
    assert response.status_code == 200
    return response.get_json()["ticket"]


@pytest.mark.parametrize("path", ["/", "/api/v1/config", "/static/js/main.js", "/api/v1/nothing-here", "/api/v1/datasets"])
def test_desktop_every_route_is_403_without_the_token(desktop, path):
    assert desktop.get(path, base_url=BASE).status_code == 403
    assert desktop.post(path, json={}, base_url=BASE).status_code == 403


def test_desktop_the_header_opens_pages_scripts_and_data(desktop):
    for path in ("/", "/api/v1/config", "/static/js/main.js"):
        assert desktop.get(path, headers={HEADER: TOKEN}, base_url=BASE).status_code == 200


@pytest.mark.parametrize("host", ["localhost:%d" % PORT, "127.0.0.1", "127.0.0.1:1", "evil.example:%d" % PORT, "127.0.0.1:%d.evil.example" % PORT,
                                  "[::1]:%d" % PORT, ""])
def test_desktop_a_wrong_host_is_403_even_with_the_token(desktop, host):
    response = desktop.get("/api/v1/config", headers={HEADER: TOKEN, "Host": host}, base_url=BASE)
    assert response.status_code == 403


def test_desktop_a_forwarded_host_does_not_pass_for_the_host(desktop):
    headers = {HEADER: TOKEN, "Host": "evil.example", "X-Forwarded-Host": f"127.0.0.1:{PORT}"}
    assert desktop.get("/api/v1/config", headers=headers, base_url=BASE).status_code == 403


def test_desktop_a_page_request_gets_the_use_open_in_browser_page(desktop):
    response = desktop.get("/", headers={"Accept": "text/html,application/xhtml+xml"}, base_url=BASE)
    assert response.status_code == 403 and response.mimetype == "text/html"
    assert b"Open in Browser" in response.data
    api = desktop.get("/api/v1/config", headers={"Accept": "application/json"}, base_url=BASE)
    assert api.status_code == 403 and api.mimetype == "text/plain"


def test_desktop_a_ticket_trades_once_for_a_strict_httponly_cookie(desktop):
    t = ticket(desktop)
    response = desktop.get(f"{ENTER}?t={t}&next=/%3Fa%3D1", base_url=BASE)
    assert response.status_code == 303
    assert response.headers["Location"] == "/?a=1"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    cookie = response.headers["Set-Cookie"]
    assert cookie.startswith(f"annzarro_desktop_{PORT}=")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie and "Path=/" in cookie
    assert TOKEN not in cookie
    # the cookie, not the header, now opens the server; a second use of the ticket does not
    assert desktop.get("/api/v1/config", base_url=BASE).status_code == 200
    assert desktop.get(f"{ENTER}?t={t}&next=/", base_url=BASE).status_code == 403


def test_desktop_the_cookie_cannot_mint_tickets(desktop):
    desktop.get(f"{ENTER}?t={ticket(desktop)}&next=/", base_url=BASE)
    assert desktop.post(TICKET, base_url=BASE).status_code == 403


def test_desktop_minting_needs_the_header_and_the_right_host(desktop):
    assert desktop.post(TICKET, base_url=BASE).status_code == 403
    assert desktop.post(TICKET, headers={HEADER: "wrong"}, base_url=BASE).status_code == 403
    assert desktop.post(TICKET, headers={HEADER: TOKEN}, base_url="http://localhost:%d" % PORT).status_code == 403


def test_desktop_an_expired_ticket_fails(desktop, monkeypatch):
    t = ticket(desktop)
    real = time.monotonic
    monkeypatch.setattr(request_token.time, "monotonic", lambda: real() + request_token.TICKET_TTL + 1)
    assert desktop.get(f"{ENTER}?t={t}&next=/", base_url=BASE).status_code == 403
    assert desktop.get("/api/v1/config", base_url=BASE).status_code == 403          # and no cookie was set


@pytest.mark.parametrize("bad", ["", "x", "t" * 43])
def test_desktop_a_wrong_ticket_fails(desktop, bad):
    ticket(desktop)
    assert desktop.get(f"{ENTER}?t={bad}&next=/", base_url=BASE).status_code == 403


@pytest.mark.parametrize("nxt", ["//evil.example", "https://evil.example/", "evil", "/\\evil.example", "/a\\b", "/a\r\nb", "javascript:1", ""])
def test_desktop_next_must_be_a_path_on_this_server(desktop, nxt):
    from urllib.parse import quote
    t = ticket(desktop)
    response = desktop.get(f"{ENTER}?t={t}&next={quote(nxt, safe='')}", base_url=BASE)
    assert response.status_code == 403 and "Set-Cookie" not in response.headers


def test_desktop_too_many_waiting_tickets_are_refused(desktop):
    for _ in range(request_token.MAX_TICKETS):
        ticket(desktop)
    assert desktop.post(TICKET, headers={HEADER: TOKEN}, base_url=BASE).status_code == 429


def test_desktop_neither_secret_reaches_a_log(desktop, caplog):
    caplog.set_level(logging.DEBUG)
    t = ticket(desktop)
    response = desktop.get(f"{ENTER}?t={t}&next=/", base_url=BASE)
    secret = re.search(r"=([^;]+);", response.headers["Set-Cookie"]).group(1)
    desktop.get("/api/v1/config", headers={HEADER: "wrong-" + TOKEN}, base_url=BASE)
    desktop.get("/api/v1/config", headers={HEADER: TOKEN}, base_url="http://evil.example")
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert TOKEN not in text and secret not in text


def test_desktop_routes_and_rules_are_absent_without_the_mode(tmp_path, monkeypatch):
    monkeypatch.setenv(ENV, TOKEN)
    monkeypatch.delenv("ANNZARRO_ELECTRON_MODE", raising=False)
    client = make_app(tmp_path).test_client()
    # an export run's server: header only, no ticket routes, no Host rule, no cookie
    assert client.get("/api/v1/config", headers={HEADER: TOKEN}, base_url="http://localhost:1234").status_code == 200
    entered = client.get(f"{ENTER}?t=x&next=/", headers={HEADER: TOKEN})
    assert entered.status_code != 303 and "Set-Cookie" not in entered.headers
    assert client.post(TICKET, headers={HEADER: TOKEN}).status_code in (404, 405)
    assert client.get("/", headers={"Accept": "text/html"}).data == b"forbidden\n"


def test_desktop_mode_without_a_token_is_unchanged(tmp_path, monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    client = make_app(tmp_path).test_client()
    assert client.get("/api/v1/config", base_url="http://localhost:1234").status_code == 200
    entered = client.get(f"{ENTER}?t=x")
    assert entered.status_code != 303 and "Set-Cookie" not in entered.headers


def test_desktop_the_ticket_is_redacted_in_request_lines_of_every_logger(tmp_path, monkeypatch):
    monkeypatch.setenv(ENV, TOKEN)
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    make_app(tmp_path)                          # sets up the root logger, replacing its handlers
    kept = []

    class Keep(logging.Handler):
        def emit(self, record):
            kept.append(record.getMessage())

    keep = Keep()
    logging.getLogger().addHandler(keep)
    secret = "SECRETticket_0123456789abcdef"
    for name in ("werkzeug", "gunicorn.access", "gunicorn.error", "waitress", "waitress.queue"):
        logging.getLogger(name).warning('127.0.0.1 - - "GET /desktop/enter?t=%s&next=/%%3Fa%%3D1 HTTP/1.1" 303 -' % secret)
        logging.getLogger(name).warning('%s - "GET %s HTTP/1.1" 303 -', "127.0.0.1", f"/desktop/enter?next=/&t={secret}")
    logging.getLogger().removeHandler(keep)
    seen = kept
    assert len(seen) == 10 and not any(secret in m for m in seen)
    assert "/desktop/enter?t=[redacted]&next=/%3Fa%3D1" in seen[0] and "/desktop/enter?next=/&t=[redacted]" in seen[1]

    # a line from any other logger goes through the root handlers (the log file and the console), which hold the filter too
    handlers = logging.getLogger().handlers
    assert handlers
    for handler in handlers:
        record = logging.LogRecord("annzarro.other", logging.WARNING, __file__, 1, "GET /desktop/enter?t=%s", (secret,), None)
        assert handler.filter(record) and secret not in record.getMessage()
        other = logging.LogRecord("annzarro.other", logging.WARNING, __file__, 1, "GET /api/v1/config?t=%s", (secret,), None)
        assert handler.filter(other) and secret in other.getMessage()          # only the ticket route is touched

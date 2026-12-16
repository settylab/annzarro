"""The app page says where its code may come from, and is not framed; every reply says what type it is.

``script-src 'self'`` is what makes a script injected through a name in a link or a dataset do nothing, so the page
may carry no inline script (they are files under static/js), and the policy may not grow 'unsafe-inline' or
'unsafe-eval' (the bundled Plotly is the strict build, with precompiled regl shaders). The login page keeps its connect-only policy (tests/server/test_page_headers.py).
"""
import re

import pytest

from annzarro.server.policy import csp
from annzarro.tests.server.admin_helpers import make_app
from annzarro.tests.server.test_page_headers import plain, signed_in


@pytest.fixture
def app(tmp_path):
    return make_app(tmp_path)


def directives(policy):
    return {d.split()[0]: d.split()[1:] for d in policy.split(";") if d.strip()}


def test_the_app_page_allows_scripts_only_from_this_server_and_is_not_framed(app):
    response = signed_in(app).get("/")
    found = directives(response.headers["Content-Security-Policy"])
    # 'self' and the hash of the import map (static_versions.py), nothing else
    assert found["script-src"][0] == "'self'" and len(found["script-src"]) == 2
    assert re.fullmatch(r"'sha256-[A-Za-z0-9+/=]+'", found["script-src"][1])
    assert found["object-src"] == ["'none'"]
    assert found["frame-ancestors"] == ["'none'"]
    assert found["base-uri"] == ["'self'"]
    assert "connect-src" in found, "the outbound-host policy is still there"
    assert [v for values in found.values() for v in values if "unsafe" in v] == [], "no unsafe-inline, no unsafe-eval"


def test_the_app_page_has_no_inline_script_and_no_handler_attribute(app):
    html = signed_in(app).get("/").get_data(as_text=True)
    inline = [m.group(0) for m in re.finditer(r"<script\b(?![^>]*\bsrc=)[^>]*>", html)]
    assert inline == ['<script type="importmap">'], "an inline script is blocked by script-src 'self'; make it a file under static/js"
    assert not re.search(r"\son(click|load|error|change|submit|mouse\w+|key\w+)\s*=", html, re.I)
    assert "javascript:" not in html


def test_every_script_the_page_names_is_a_file_of_this_server(app):
    html = signed_in(app).get("/").get_data(as_text=True)
    sources = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', html)
    assert sources
    assert [s for s in sources if re.match(r"^(https?:)?//", s)] == []


def test_the_login_page_keeps_its_connect_only_policy(app):
    assert plain(app).get("/login").headers["Content-Security-Policy"] == "connect-src 'self' data: blob:"


def test_the_policy_for_the_app_page_is_the_connect_policy_plus_the_fixed_part():
    class R:
        headers = {}
    r = csp.apply(R(), None, None, external=False, app_page=True)
    assert r.headers["Content-Security-Policy"] == "connect-src 'self' data: blob:; " + csp.APP_PAGE_SOURCES


@pytest.mark.parametrize("path", ["/", "/login", "/api/v1/config", "/static/js/main.js"])
def test_every_reply_says_what_type_it_is(app, path):
    response = signed_in(app).get(path)
    assert response.headers["X-Content-Type-Options"] == "nosniff"

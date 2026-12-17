"""Static files are named by a build token in the path, and cached by it.

Every static URL a page names is ``/static/v-<version>-<hash10>/<file>`` (static_versions.py): modules, classic
scripts, styles, fonts and images alike. A file under the current token is ``immutable`` for a year, so a
repeat load asks for no file at all; an upgrade, or an edit in a source checkout, moves the token. A token that is
not the current one is refused with 410, so a tab never mixes two releases. A URL with no token keeps answering
``no-cache`` with an ETag. Text files are compressed once per process and kept (static_files.py).

``static_cache: revalidate`` is the way back: the old URLs (``?v=`` on classic assets, plain module URLs) and no
immutable reply. The server names its build on every reply except a file under the current token
(``X-AnnZarro-Build``), and the page names its own in a meta tag, so an open page can tell the server was updated.
"""
import base64
import gzip
import hashlib
import os
import re
from pathlib import Path

import pytest
from flask import Response, render_template

import annzarro
from annzarro.server import access, static_files, static_versions
from annzarro.tests.server.admin_helpers import make_app

TEMPLATES = Path(__file__).resolve().parents[3] / "templates"
STATIC = Path(__file__).resolve().parents[3] / "static"
STATIC_REF = re.compile(r"""(?:src|href)="([^"]*?/static/[^"]*)\"|url\("([^"]*?/static/[^"]*)"\)""")
TOKENED = re.compile(r"/static/v-[A-Za-z0-9._]+-[0-9a-f]{10}/")
IMPORT_MAP = re.compile(r'<script type="importmap">(.*?)</script>', re.S)
GZIP = {"Accept-Encoding": "gzip"}


@pytest.fixture
def app(tmp_path):
    return make_app(tmp_path, auth=False)


@pytest.fixture
def client(app):
    return app.test_client()


def build(app):
    with app.app_context():
        return static_versions.build_id()


def refs(html):
    found = []
    for line in html.splitlines():
        for m in STATIC_REF.finditer(line):
            found.append((m.group(1) or m.group(2), 'type="module"' in line))
    return found


def page(app, name):
    with app.test_request_context("/"):
        return render_template(name, app_name="AnnZarro", csrf_token="", import_map=static_versions.import_map_text(),
                               username="x")


# ---- 1: the URLs a page names ---------------------------------------------------------------------------------------

def test_the_index_page_names_static_files(client):
    assert len(refs(client.get("/").get_data(as_text=True))) > 30


@pytest.mark.parametrize("name", ["index.html", "admin.html", "account.html"])
def test_every_static_reference_of_every_page_carries_the_token_in_the_path(app, name):
    found = refs(page(app, name))
    assert found
    assert [u for u, _ in found if not TOKENED.search(u) or "?" in u] == []
    assert any(module for _, module in found), "modules go through the token too"


def test_no_template_names_a_static_file_without_the_helper():
    """Every static reference goes through static_url (modules too), so the token is always in the path."""
    offenders = []
    for path in sorted(TEMPLATES.glob("*.html")):
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if "url_for('static'" in line or 'url_for("static"' in line:
                offenders.append(f"{path.name}:{n}")
    assert offenders == []


# ---- 2: immutable, no Cookie ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("auth", [False, True])
def test_a_file_under_the_current_token_is_immutable_and_independent_of_the_requester(tmp_path, auth):
    app = make_app(tmp_path, auth=auth)
    resp = app.test_client().get(f"/static/v-{build(app)}/js/main.js")
    assert resp.status_code == 200
    assert resp.headers["Cache-Control"] == "public, max-age=31536000, immutable"
    assert resp.headers.get("ETag")
    assert "cookie" not in resp.headers.get("Vary", "").lower()
    assert "Set-Cookie" not in resp.headers


def test_a_file_of_every_kind_is_immutable_under_the_token(client, app):
    for name in ("css/theme.css", "vendor/js/jquery-3.6.4.min.js", "fonts/open-sans/OpenSans-latin-greek.woff2",
                 "favicon.png", "js/utils/app-url.js"):
        resp = client.get(f"/static/v-{build(app)}/{name}")
        assert resp.status_code == 200 and "immutable" in resp.headers["Cache-Control"], name


# ---- 3: plain URL, another token ------------------------------------------------------------------------------------

@pytest.mark.parametrize("path", ["/static/js/main.js", "/static/css/theme.css", "/static/js/main.js?v=0.8.0"])
def test_a_plain_url_is_revalidated_on_every_load(client, path):
    resp = client.get(path)
    assert resp.status_code == 200
    assert "no-cache" in resp.headers["Cache-Control"] and "immutable" not in resp.headers["Cache-Control"]
    assert resp.headers.get("ETag")
    again = client.get(path.split("?")[0], headers={"If-None-Match": resp.headers["ETag"]})
    assert again.status_code == 304


@pytest.mark.parametrize("file", ["js/main.js", "js/no-such-module.js"])
@pytest.mark.parametrize("token", ["0.0.1-aaaaaaaaaa", "99.0.0-0123456789"])
def test_another_builds_token_is_refused_whether_the_file_exists_or_not(client, token, file):
    resp = client.get(f"/static/v-{token}/{file}")
    assert resp.status_code == 410
    assert resp.headers["Cache-Control"] == "no-store"
    assert resp.headers["X-AnnZarro-Build"]
    assert b"import" not in resp.data and len(resp.data) < 200


# ---- 4, 5: upgrade and edit move the token --------------------------------------------------------------------------

def test_the_version_moves_the_token_and_the_old_one_is_refused(client, app, monkeypatch):
    old = build(app)
    monkeypatch.setattr(annzarro, "__version__", "9.9.9")
    new = build(app)
    assert new.startswith("9.9.9-") and new != old
    assert client.get(f"/static/v-{old}/js/main.js").status_code == 410
    assert client.get(f"/static/v-{new}/js/main.js").status_code == 200


def test_an_installed_copy_hashes_the_bytes_so_two_builds_of_one_version_differ(tmp_path):
    (tmp_path / "js").mkdir()
    (tmp_path / "js" / "a.js").write_text("one")
    first = static_versions.tree_hash(str(tmp_path), with_contents=True)
    os.utime(tmp_path / "js" / "a.js", (1, 1))   # the edit time is not part of an installed copy's token
    assert static_versions.tree_hash(str(tmp_path), with_contents=True) == first
    (tmp_path / "js" / "a.js").write_text("two")
    assert static_versions.tree_hash(str(tmp_path), with_contents=True) != first
    (tmp_path / "js" / "a.js").write_text("one")   # the same bytes under another name are another tree
    (tmp_path / "js" / "a.js").rename(tmp_path / "js" / "b.js")
    assert static_versions.tree_hash(str(tmp_path), with_contents=True) != first


def test_an_installed_copy_computes_its_token_once(tmp_path, monkeypatch):
    monkeypatch.setattr(static_versions, "in_source_checkout", lambda: False)
    static_versions._memo.clear()
    (tmp_path / "a.js").write_text("one")
    first = static_versions.build_id(str(tmp_path))
    (tmp_path / "a.js").write_text("two")
    assert static_versions.build_id(str(tmp_path)) == first


def test_in_a_checkout_an_edit_moves_the_token_in_the_next_render(tmp_path, monkeypatch):
    monkeypatch.setattr(static_versions, "in_source_checkout", lambda: True)
    monkeypatch.setattr(static_versions, "CHECKOUT_REUSE_S", 0)
    static_versions._memo.clear()
    f = tmp_path / "a.js"
    f.write_text("x")
    os.utime(f, (1_000_000, 1_000_000))
    one = static_versions.build_id(str(tmp_path))
    os.utime(f, (2_000_000, 2_000_000))
    assert static_versions.build_id(str(tmp_path)) != one


def test_in_a_checkout_the_token_is_reused_for_a_second(tmp_path, monkeypatch):
    monkeypatch.setattr(static_versions, "in_source_checkout", lambda: True)
    static_versions._memo.clear()
    f = tmp_path / "a.js"
    f.write_text("x")
    one = static_versions.build_id(str(tmp_path))
    os.utime(f, (5, 5))
    assert static_versions.build_id(str(tmp_path)) == one


# ---- 6, 7: compression ----------------------------------------------------------------------------------------------

@pytest.fixture
def squeezing(tmp_path, monkeypatch):
    monkeypatch.setattr(static_files, "_brotli_compress", None)   # one encoding, whatever is installed
    static_files._cache.clear()
    app = make_app(tmp_path, auth=False, compress_responses=True)
    return app, app.test_client()


def test_a_large_script_is_sent_gzipped_with_its_own_etag_and_a_304(squeezing):
    app, client = squeezing
    path = f"/static/v-{build(app)}/js/main.js"
    source = (STATIC / "js" / "main.js").read_bytes()
    resp = client.get(path, headers=GZIP)
    assert resp.status_code == 200
    assert resp.headers["Content-Encoding"] == "gzip"
    assert resp.headers["Vary"] == "Accept-Encoding"
    assert resp.headers["ETag"].strip('"').endswith("-gz")
    assert "immutable" in resp.headers["Cache-Control"]
    assert gzip.decompress(resp.data) == source
    assert len(resp.data) < 0.9 * len(source)
    again = client.get(path, headers={**GZIP, "If-None-Match": resp.headers["ETag"]})
    assert again.status_code == 304


def test_the_identity_reply_has_its_own_etag_and_still_says_vary(squeezing):
    app, client = squeezing
    path = f"/static/v-{build(app)}/js/main.js"
    plain = client.get(path)
    assert "Content-Encoding" not in plain.headers
    assert plain.headers["Vary"] == "Accept-Encoding"
    assert not plain.headers["ETag"].strip('"').endswith("-gz")
    assert plain.data == (STATIC / "js" / "main.js").read_bytes()
    assert client.get(path, headers=GZIP).headers["ETag"] != plain.headers["ETag"]


def test_the_compressed_reply_says_the_same_type_and_modification_time_as_the_plain_one(squeezing):
    app, client = squeezing
    for name in ("js/main.js", "css/theme.css"):
        path = f"/static/v-{build(app)}/{name}"
        plain, gz = client.get(path), client.get(path, headers=GZIP)
        assert gz.headers["Content-Encoding"] == "gzip"
        assert gz.headers["Content-Type"] == plain.headers["Content-Type"], name
        assert gz.headers["Last-Modified"] == plain.headers["Last-Modified"], name


def test_a_path_that_leaves_the_static_folder_is_not_served(squeezing):
    app, client = squeezing
    assert client.get(f"/static/v-{build(app)}/../../pyproject.toml", headers=GZIP).status_code == 404
    assert client.get("/static/js/%2e%2e/%2e%2e/pyproject.toml", headers=GZIP).status_code == 404


def test_a_font_an_image_and_a_small_file_are_not_compressed(squeezing):
    app, client = squeezing
    token = build(app)
    for name in ("fonts/open-sans/OpenSans-latin-greek.woff2", "favicon.png"):
        resp = client.get(f"/static/v-{token}/{name}", headers=GZIP)
        assert resp.status_code == 200 and "Content-Encoding" not in resp.headers and "Vary" not in resp.headers, name
    assert (STATIC / "js" / "vendor-watch.js").stat().st_size < 1024
    assert "Content-Encoding" not in client.get(f"/static/v-{token}/js/vendor-watch.js", headers=GZIP).headers


def test_compress_responses_false_sends_every_file_as_it_is(tmp_path):
    app = make_app(tmp_path, auth=False, compress_responses=False)
    resp = app.test_client().get(f"/static/v-{build(app)}/js/main.js", headers=GZIP)
    assert resp.status_code == 200 and "Content-Encoding" not in resp.headers


def test_a_range_request_for_a_compressed_file_is_answered_whole(squeezing):
    app, client = squeezing
    path = f"/static/v-{build(app)}/js/main.js"
    resp = client.get(path, headers={**GZIP, "Range": "bytes=0-99"})
    assert resp.status_code == 200
    assert resp.headers["Content-Encoding"] == "gzip" and "Content-Range" not in resp.headers
    assert "Accept-Ranges" not in resp.headers
    assert gzip.decompress(resp.data) == (STATIC / "js" / "main.js").read_bytes()
    whole = client.get(path, headers={"Range": "bytes=0-99"})
    assert whole.status_code == 206 and len(whole.data) == 100


def test_a_file_is_compressed_once_per_process(squeezing):
    app, client = squeezing
    before = static_files.stats["compressed"]
    for path in (f"/static/v-{build(app)}/js/utils/app-url.js",) * 3 + ("/static/js/utils/app-url.js",):
        assert client.get(path, headers=GZIP).headers["Content-Encoding"] == "gzip"
    assert static_files.stats["compressed"] == before + 1


def test_the_compressed_bytes_do_not_depend_on_when_they_were_made(squeezing):
    app, client = squeezing
    path = f"/static/v-{build(app)}/css/theme.css"
    one = client.get(path, headers=GZIP).data
    static_files._cache.clear()
    assert client.get(path, headers=GZIP).data == one


# ---- 8: the app page's policy ---------------------------------------------------------------------------------------

def test_the_app_page_policy_gains_exactly_the_hash_of_its_import_map(client):
    resp = client.get("/")
    maps = IMPORT_MAP.findall(resp.get_data(as_text=True))
    assert len(maps) == 1
    digest = "'sha256-" + base64.b64encode(hashlib.sha256(maps[0].encode()).digest()).decode() + "'"
    policy = resp.headers["Content-Security-Policy"]
    assert f"script-src 'self' {digest};" in policy
    assert policy.count("sha256-") == 1
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert maps[0].startswith('{"imports": {"/static/js/": "/static/v-')


def test_the_import_map_comes_before_the_first_module(client):
    html = client.get("/").get_data(as_text=True)
    assert html.index('type="importmap"') < html.index('type="module"')


# ---- 9: the way back ------------------------------------------------------------------------------------------------

def test_static_cache_revalidate_gives_todays_urls_and_headers(tmp_path):
    app = make_app(tmp_path, auth=False, static_cache="revalidate")
    client = app.test_client()
    resp = client.get("/")
    html = resp.get_data(as_text=True)
    found = refs(html)
    assert found and not [u for u, _ in found if "/static/v-" in u]
    assert [u for u, module in found if module and "?" in u] == [], "modules stay plain"
    assert [u for u, module in found if not module and not re.search(r"\?v=[^&\"]+$", u)] == []
    assert "importmap" not in html and "sha256-" not in resp.headers["Content-Security-Policy"]
    assert 'name="annzarro-build"' in html, "the build marker stays on"
    assert "no-cache" in client.get("/static/js/main.js").headers["Cache-Control"]
    assert "immutable" not in client.get(f"/static/v-{build(app)}/js/main.js").headers["Cache-Control"]


# ---- 10: nothing in the tree looks like a token ---------------------------------------------------------------------

def test_no_top_level_entry_of_static_starts_with_v_dash():
    assert [p.name for p in STATIC.iterdir() if p.name.startswith("v-")] == []


# ---- 12: the build on every reply -----------------------------------------------------------------------------------

def _app_with_odd_routes(tmp_path, **config):
    app = make_app(tmp_path, **config)
    for name, view in (("odd_stream", lambda: Response(iter([b"a", b"b"]), mimetype="text/plain")),
                       ("odd_304", lambda: Response(status=304))):
        app.add_url_rule(f"/odd/{name}", name, view)
        access.declare(app, name, "public")
    return app


def test_the_page_and_every_kind_of_reply_name_the_build_the_page_was_made_by(tmp_path):
    app = _app_with_odd_routes(tmp_path, auth=False)
    client = app.test_client()
    expected = build(app)
    html = client.get("/").get_data(as_text=True)
    assert re.search(rf'<meta name="annzarro-build" content="{re.escape(expected)}">', html)
    for path, status in (("/api/v1/config", 200), ("/api/v1/nothing-here", 404), ("/odd/odd_stream", 200),
                         ("/odd/odd_304", 304), ("/", 200)):
        resp = client.get(path)
        assert resp.status_code == status, path
        assert resp.headers["X-AnnZarro-Build"] == expected, path


def test_a_refused_request_and_the_login_page_name_the_build_too(tmp_path):
    app = make_app(tmp_path, auth=True)
    client = app.test_client()
    expected = build(app)
    refused = client.get("/api/v1/config")
    assert refused.status_code == 401 and refused.headers["X-AnnZarro-Build"] == expected
    assert client.get("/login").headers["X-AnnZarro-Build"] == expected


def test_a_file_under_the_current_token_does_not_carry_the_header_but_the_refusal_does(client, app):
    assert "X-AnnZarro-Build" not in client.get(f"/static/v-{build(app)}/js/main.js").headers
    assert client.get("/static/v-0.0.1-aaaaaaaaaa/js/main.js").headers["X-AnnZarro-Build"] == build(app)


def test_the_build_changes_with_the_version(client, monkeypatch):
    before = client.get("/api/v1/config").headers["X-AnnZarro-Build"]
    monkeypatch.setattr(annzarro, "__version__", "9.9.9")
    after = client.get("/api/v1/config").headers["X-AnnZarro-Build"]
    assert before != after and after.startswith("9.9.9-")

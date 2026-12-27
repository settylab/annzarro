"""The Settings tab in a real browser (admin slice S).

A server with login on and a small policy registry (tests/server/settings_helpers.py:
the real registry has no writable key until the panel keys land). Signs in as
the admin through the login form, opens /admin#settings, then:

* changes a number: the row says "admin" and what it inherits, and the value
  is served by /api/v1/policy/effective to another user;
* resets it: back to the default, no stored value left;
* a key the config file locks shows its lock and no input; a read-only limit
  shows its value; a change the config file's ceiling refuses is shown on the
  row, the switch snaps back and nothing is stored;
* an unknown stored key is listed, flagged, and removed with its button.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_settings_typing_kept import press_slowly  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402
from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.server.admin_helpers import ADMIN, PASSWORD, USER  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
SERVER = os.path.join(os.path.dirname(HERE), "server", "settings_helpers.py")


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root = tmp_path_factory.mktemp("settings")
    port = _free_port()
    env = dict(os.environ, ANNZARRO_HOME=str(root / "home"), PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    proc = subprocess.Popen([sys.executable, SERVER, str(root), str(port)], env=env, cwd=REPO,
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            urllib.request.urlopen(url + "/login", timeout=1)
            break
        except OSError:
            time.sleep(min(0.5, 0.1 * (_ + 1)))
    else:
        proc.kill()
        pytest.fail("server did not start")
    yield url, root / "users" / "annzarro_admin"
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def browser(request):
    with playwright.sync_playwright() as p:
        b = getattr(p, getattr(request, "param", "chromium")).launch()
        yield b
        b.close()


def _sign_in(page, url, user):
    page.goto(url + "/login")
    page.fill("input[name=username]", user)
    page.fill("input[name=password]", PASSWORD)
    page.click("button[type=submit], input[type=submit]")
    page.wait_for_url(lambda u: "/login" not in u, timeout=30000)
    page.wait_for_load_state("networkidle")


@pytest.fixture
def admin_page(browser, server):
    url, _ = server
    context = browser.new_context(viewport={"width": 1300, "height": 1000})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    _sign_in(page, url, ADMIN)
    page.goto(url + "/admin#settings")
    page.wait_for_selector('.policy-row[data-key="t.limit"]')
    yield page
    wait_for_late_errors(page)
    assert not errors, errors
    context.close()


def _row(page, name):
    return page.locator(f'.policy-row[data-key="{name}"]')


def _stored(admin_dir):
    path = admin_dir / "overlay.json"
    return json.loads(path.read_text()) if path.exists() else {}


def test_change_a_value_then_reset_it(admin_page, server):
    url, admin_dir = server
    row = _row(admin_page, "t.limit")
    assert row.locator(".badge").inner_text() == "default"
    assert row.locator("button", has_text="reset").count() == 0
    box = row.locator("input[type=number]")
    box.fill("3")
    box.blur()
    admin_page.wait_for_selector('.policy-row[data-key="t.limit"] .policy-inherited')
    row = _row(admin_page, "t.limit")
    assert row.locator(".badge").inner_text() == "admin"
    assert row.locator(".policy-inherited").inner_text() == "inherited: 5"
    assert row.locator("input[type=number]").input_value() == "3"
    assert _stored(admin_dir)["policy"] == {"t.limit": 3}
    # served to another user on their next request
    reply = admin_page.context.browser.new_context().request.get(url + "/api/v1/policy/effective")
    assert reply.status == 401
    other = admin_page.context.browser.new_context()
    _sign_in(other.new_page(), url, USER)
    assert other.request.get(url + "/api/v1/policy/effective").json()["values"]["t.limit"] == 3
    other.close()
    row.locator("button", has_text="reset").click()
    admin_page.wait_for_function("() => !document.querySelector('.policy-row[data-key=\"t.limit\"] .policy-inherited')")
    row = _row(admin_page, "t.limit")
    assert row.locator(".badge").inner_text() == "default"
    assert row.locator("input[type=number]").input_value() == "5"
    assert "policy" not in _stored(admin_dir)


def test_add_pressed_right_after_typing_adds_the_entry(admin_page, server):
    page, admin_dir, held = admin_page, server[1], []
    page.route("**/api/v1/admin/policy", lambda r: held.append(r) if r.request.method == "GET" and not held else r.continue_())
    with page.expect_request(lambda r: r.method == "GET" and r.url.endswith("/admin/policy")):
        _row(page, "t.limit").locator("input").fill("3")
        _row(page, "t.limit").locator("input").blur()
    entry = _row(page, "t.hosts").locator("input[type=text]")
    entry.fill("b.example.org")
    held[0].continue_()
    expect_stays(lambda: entry.input_value() == "b.example.org", "the answer must not touch the field", page=page)
    press_slowly(page, _row(page, "t.hosts").locator("button", has_text="Add"))
    _row(page, "t.hosts").locator("code", has_text="b.example.org").wait_for()
    _row(page, "t.limit").locator(".policy-inherited").wait_for()
    assert _stored(admin_dir)["policy"] == {"t.limit": 3, "t.hosts": ["a.example.org", "b.example.org"]}
    for name in ("t.limit", "t.hosts"):
        _row(page, name).locator("button", has_text="reset").click()
        _row(page, name).locator(".policy-inherited").wait_for(state="detached")
    assert "policy" not in _stored(admin_dir)


@pytest.mark.parametrize("browser", ["chromium", "webkit"], indirect=True)
def test_an_entry_left_with_tab_stays_until_it_is_added(admin_page, server):
    page, admin_dir, held = admin_page, server[1], []
    page.route("**/api/v1/admin/policy", lambda r: held.append(r) if r.request.method == "GET" and not held else r.continue_())
    with page.expect_request(lambda r: r.method == "GET" and r.url.endswith("/admin/policy")):
        _row(page, "t.limit").locator("input").fill("3")
        _row(page, "t.limit").locator("input").blur()
    entry = _row(page, "t.hosts").locator("input[type=text]")
    try:
        entry.fill("b.example.org")
        held[0].continue_()
        expect_stays(lambda: entry.input_value() == "b.example.org", "the answer must not touch the field", page=page)
        page.keyboard.press("Tab")
        _row(page, "t.limit").locator(".policy-inherited").wait_for()
        assert entry.input_value() == "b.example.org"
        _row(page, "t.hosts").locator("button", has_text="Add").click()
        _row(page, "t.hosts").locator("code", has_text="b.example.org").wait_for()
        assert entry.input_value() == ""
        assert _stored(admin_dir)["policy"] == {"t.limit": 3, "t.hosts": ["a.example.org", "b.example.org"]}
    finally:
        page.context.request.put(server[0] + "/api/v1/admin/policy", data=json.dumps({"t.limit": None, "t.hosts": None}), headers={
            "Content-Type": "application/json", "Origin": server[0],
            "X-AnnZarro-CSRF": page.locator('meta[name="annzarro-csrf"]').get_attribute("content")})
    assert "policy" not in _stored(admin_dir)


def test_a_locked_key_and_a_read_only_limit(admin_page):
    locked = _row(admin_page, "t.mode")
    assert locked.locator(".badge").inner_text() == "locked"
    assert locked.locator('[aria-label="locked"]').count() == 1
    assert locked.locator("select").count() == 0
    assert locked.locator(".policy-readonly-value").inner_text() == "ask"
    assert locked.locator("button", has_text="reset").count() == 0
    limit = _row(admin_page, "t.fixed")
    assert limit.locator("input").count() == 0
    assert limit.locator(".policy-readonly-value").inner_text() == "9"
    assert "config file" in limit.inner_text()


def test_a_refused_change_is_shown_and_not_applied(admin_page, server):
    _, admin_dir = server
    # the config file sets t.switch off, and an admin may narrow a restrict key but not widen it
    row = _row(admin_page, "t.switch")
    assert row.locator(".badge").inner_text() == "config"
    switch = row.locator("input[type=checkbox]")
    assert not switch.is_checked()
    switch.click()
    admin_page.wait_for_selector('.policy-row[data-key="t.switch"] [role=alert]:not([hidden])')
    assert "does not allow a wider value" in row.locator("[role=alert]").inner_text()
    assert not switch.is_checked(), "the switch snaps back"
    assert "policy" not in _stored(admin_dir)


def test_an_unknown_stored_key_is_flagged_and_can_be_removed(admin_page, server):
    url, admin_dir = server
    path = admin_dir / "overlay.json"
    data = _stored(admin_dir) or {"version": 1}
    data["policy"] = {"t.gone": True}
    path.write_text(json.dumps(data))
    admin_page.reload()
    admin_page.wait_for_selector(".policy-unknown")
    box = admin_page.locator(".policy-unknown")
    assert "t.gone" in box.inner_text() and "not a setting" in box.inner_text()
    box.locator("button", has_text="remove").click()
    admin_page.wait_for_selector(".policy-unknown", state="detached")
    assert "policy" not in _stored(admin_dir)


def test_dataset_refresh_off_is_kept_after_a_reload(admin_page, server):
    """dataset.refresh (the Refresh dataset button): set to off on the Settings page, the page reloaded, the value is kept."""
    _, admin_dir = server
    row = _row(admin_page, "dataset.refresh")
    assert row.locator("select").input_value() == "all"
    row.locator("select").select_option("off")
    admin_page.wait_for_function("() => document.querySelector('.policy-row[data-key=\"dataset.refresh\"] .badge').innerText === 'admin'")
    assert _stored(admin_dir)["policy"]["dataset.refresh"] == "off"
    admin_page.reload()
    admin_page.wait_for_selector('.policy-row[data-key="dataset.refresh"]')
    assert _row(admin_page, "dataset.refresh").locator("select").input_value() == "off"
    _row(admin_page, "dataset.refresh").locator("button", has_text="reset").click()
    admin_page.wait_for_function("() => document.querySelector('.policy-row[data-key=\"dataset.refresh\"] .badge').innerText === 'default'")
    assert "dataset.refresh" not in _stored(admin_dir).get("policy", {})

"""The desktop Settings page (/desktop/settings) in a real browser, on a server in owner mode.

The server is what the desktop app starts: ANNZARRO_ELECTRON_MODE=1, ANNZARRO_REQUIRE_TOKEN, --auth-disabled and an absolute
--state-dir. The run's token goes in as an extra header on every request of a browser context, the way the app's windows
carry it. Then:

* every pane renders, with the right words and no page error (General shows the browser line: there is no bridge here);
* a point size set in Plots is stored, survives a reload, is the effective policy, and is the default of a new Cell Plot;
* the privacy master switch fixes the four keys below it, and turning it off frees them;
* a limit set out of order shows the server's sentence on its row and stores nothing; raising a limit works;
* "Reset all" clears every limit the owner changed;
* without the header the page is the 403 text; with only the cookie of /desktop/enter the page and the five routes are refused.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import os
import socket
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
DATA_DIR = os.path.join(os.path.dirname(HERE), "data")
STORE = os.path.join(DATA_DIR, "fixture_small.zarr")
HEADER = "X-AnnZarro-Token"
PANES = ["general", "plots", "privacy", "features", "advanced", "diagnostics"]
PLOTS_INTRO = "Plots you create from now on use these, in open windows too. Plots already open keep their style."
POINT_SIZE = "ui.defaults.point_size"
FOUR = ["panel.gene-set.external_requests", "panel.gene-set.links", "panel.gene-set.services", "panel.gene-set.species_search"]
FIVE_ROUTES = [("GET", "/desktop/settings"), ("GET", "/api/v1/admin/policy"), ("GET", "/api/v1/admin/health"),
               ("POST", "/api/v1/admin/cache/clear"), ("POST", "/api/v1/admin/text-index/rebuild")]


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Owner:
    """A running owner-mode server: its address, token and admin state folder."""

    def __init__(self, url, token, state):
        self.url, self.token, self.state = url, token, state
        self.admin_dir = os.path.join(state, "auth", "annzarro_admin")

    def stored(self):
        path = os.path.join(self.admin_dir, "overlay.json")
        if not os.path.exists(path):
            return {}
        with open(path) as handle:
            return json.load(handle).get("policy", {})


@pytest.fixture(scope="module")
def owner():
    root = tempfile.mkdtemp(prefix="desktop-settings-")
    state, port, token = os.path.join(root, "state"), _free_port(), "browser-" + os.urandom(16).hex()
    env = dict(os.environ, ANNZARRO_ELECTRON_MODE="1", ANNZARRO_REQUIRE_TOKEN=token, ANNZARRO_SETTINGS_TOKEN="second-" + token, ANNZARRO_HOME=os.path.join(root, "home"),
               ANNZARRO_HEADLESS="1", PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1", "--port", str(port),
                             "--data-dir", DATA_DIR, "--state-dir", state, "--auth-disabled", "--no-browser"],
                            env=env, cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    try:
        for step in range(150):
            try:
                request = urllib.request.Request(url + "/desktop/settings", headers={HEADER: token})
                assert urllib.request.urlopen(request, timeout=2).status == 200
                break
            except OSError:
                try:                       # waits on the process, so an early exit ends the loop at once
                    proc.wait(timeout=min(0.5, 0.1 * (step + 1)))
                except subprocess.TimeoutExpired:
                    continue
                pytest.fail("the owner-mode server ended before it listened")
        else:
            pytest.fail("the owner-mode server did not start")
        yield Owner(url, token, state)
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(10)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def settings(browser, owner):
    """A page with the token header, on /desktop/settings; after the test every key the owner changed is back at its default."""
    context = browser.new_context(viewport={"width": 1000, "height": 900}, extra_http_headers={HEADER: owner.token, "X-AnnZarro-Settings": "second-" + owner.token})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    # a refused change is the server's 400 on the policy route, shown on its row; every other failed request is an error
    refusal = lambda r: r.status == 400 and r.request.method == "PUT" and r.url.endswith("/api/v1/admin/policy")  # noqa: E731
    page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 and not refusal(r) and "favicon" not in r.url else None)
    yield page, context, errors
    changed = list(owner.stored())
    if changed:
        assert context.request.put(owner.url + "/api/v1/admin/policy", data=json.dumps({k: None for k in changed}),
                                   headers={"Content-Type": "application/json", "Origin": owner.url}).status == 200
    context.close()
    assert not errors, errors


def _open(page, owner, pane, ready):
    page.goto(f"{owner.url}/desktop/settings#{pane}")
    page.wait_for_selector(ready)


def _row(page, name):
    return page.locator(f'.policy-row[data-key="{name}"]')


def _set(page, name, value):
    box = _row(page, name).locator("input[type=number]")
    box.fill(str(value))
    box.dispatch_event("change")


def _effective(context, owner):
    return context.request.get(owner.url + "/api/v1/policy/effective").json()["values"]


def test_every_pane_renders_with_its_words(settings, owner):
    page, _, _ = settings
    page.goto(f"{owner.url}/desktop/settings")
    page.wait_for_selector("#admin-nav a")
    assert page.locator("#admin-nav a").all_inner_texts() == ["General", "Plots", "Privacy", "Features", "Advanced", "Diagnostics"]
    assert page.title() == "AnnZarro Settings"
    assert page.locator("#admin-user, a[href*=logout], meta[name=annzarro-csrf]").count() == 0

    _open(page, owner, "general", "#admin-main *")
    page.wait_for_function("() => document.querySelector('#admin-main').innerText.includes('set in the AnnZarro app')")
    assert "Keep running, the data folder and updates are set in the AnnZarro app." in page.inner_text("#admin-main")

    _open(page, owner, "plots", f'.policy-row[data-key="{POINT_SIZE}"]')
    assert PLOTS_INTRO in page.inner_text("#admin-main")
    assert page.locator(".policy-row").count() == 4

    _open(page, owner, "privacy", ".policy-master")
    assert "Keep everything on this computer" in page.inner_text(".policy-master")
    assert [r.get_attribute("data-key") for r in page.locator(".policy-row").all()] == FOUR

    _open(page, owner, "features", '.policy-row[data-key="dataset.refresh"]')
    for name in ("dataset.refresh", "dataset.panel_sets.write"):
        # On and Off only: drawn as the same switch as a boolean key (the rule is in policy-widgets.js onOffChoices)
        assert _row(page, name).locator("option").count() == 0, name
        assert _row(page, name).locator("input[role=switch]").count() == 1, name

    _open(page, owner, "advanced", '.policy-row[data-key="limits.refuse_s"]')
    assert "These limits keep AnnZarro responsive on this computer" in page.inner_text("#admin-main")
    assert _row(page, "limits.compute_budget_mb").locator("input").count() == 0       # a memory budget is read-only
    assert "fixed for this version" in _row(page, "limits.compute_budget_mb").inner_text()
    assert _row(page, "limits.max_requests").count() == 0                              # a worker setting is not offered

    _open(page, owner, "diagnostics", "#admin-cache-clear")
    page.wait_for_function("() => document.querySelector('#admin-main').innerText.includes('Memory')")
    text = page.inner_text("#admin-main")
    assert "Memory" in text and "Cache" in text
    assert "Read budget" not in text and "Active users" not in text and page.locator("#admin-health-workers").count() == 0


def test_a_point_size_survives_a_reload_and_reaches_a_new_cell_plot(settings, owner, browser):
    page, context, _ = settings
    _open(page, owner, "plots", f'.policy-row[data-key="{POINT_SIZE}"]')
    assert _row(page, POINT_SIZE).locator(".badge").inner_text() == "default"
    _set(page, POINT_SIZE, 9)
    page.wait_for_function("() => document.querySelector('.policy-row[data-key=\"%s\"] .badge').innerText === 'changed'" % POINT_SIZE)
    assert owner.stored()[POINT_SIZE] == 9
    page.reload()
    page.wait_for_selector(f'.policy-row[data-key="{POINT_SIZE}"]')
    assert _row(page, POINT_SIZE).locator("input[type=number]").input_value() == "9"
    assert _row(page, POINT_SIZE).locator(".badge").inner_text() == "changed"
    assert _effective(context, owner)[POINT_SIZE] == 9

    # a Cell Plot opened now (in an app window: the same header) starts from it
    app_context = browser.new_context(viewport={"width": 520, "height": 420}, extra_http_headers={HEADER: owner.token})
    try:
        window = app_context.new_page()
        failures = []
        window.on("pageerror", lambda e: failures.append(str(e)))
        pid = "cell-plot-A"
        axis = {"type": "obsm", "key": "X_umap"}
        cfg = {"id": pid, "x": {**axis, "column": "0"}, "y": {**axis, "column": "1"}, "z": None, "equalAspect": False,
               "color": {"type": "obs", "key": "cell_type", "column": ""}}
        view = {"v": 1, "subset": None, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": pid, "controlsVisible": True}],
                                                  "controlState": {pid: True}, "panelConfigs": {pid: cfg}}}
        encoded = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
        window.goto(f"{owner.url}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={encoded}")
        window.wait_for_function("() => { const g = document.querySelector('.tile .js-plotly-plot'); return !!g && !!g._fullLayout; }")
        size = window.evaluate("async () => (await import('/static/js/config.js')).Config.DEFAULTS.POINT_SIZE")
        assert size == 9
        assert not failures, failures
    finally:
        app_context.close()

    _row(page, POINT_SIZE).locator("button", has_text="reset").click()
    page.wait_for_function("() => document.querySelector('.policy-row[data-key=\"%s\"] .badge').innerText === 'default'" % POINT_SIZE)
    assert POINT_SIZE not in owner.stored()


def test_the_privacy_master_switch_fixes_the_four_keys_below_it(settings, owner):
    page, context, _ = settings
    _open(page, owner, "privacy", "#policy-no-external")
    assert not page.locator("#policy-no-external").is_checked()
    for name in FOUR:
        assert _row(page, name).locator(".badge").inner_text() == "default", name
    page.locator("#policy-no-external").check()
    for name in FOUR:
        page.wait_for_function("(k) => document.querySelector('.policy-row[data-key=\"' + k + '\"] .badge').innerText === 'fixed'", arg=name)
    assert _effective(context, owner)["outbound.allow_external"] is False
    assert owner.stored()["outbound.allow_external"] is False
    page.locator("#policy-no-external").uncheck()
    for name in FOUR:
        page.wait_for_function("(k) => document.querySelector('.policy-row[data-key=\"' + k + '\"] .badge').innerText === 'default'", arg=name)
    assert _effective(context, owner)["outbound.allow_external"] is True


def test_refresh_and_panel_set_keys_are_switches_and_a_change_round_trips(settings, owner):
    page, context, _ = settings
    _open(page, owner, "features", '.policy-row[data-key="dataset.refresh"]')
    for name in ("dataset.refresh", "dataset.panel_sets.write"):
        row = _row(page, name)
        assert row.locator("select").count() == 0, name
        assert row.locator("input[role=switch]").is_checked(), name
    _row(page, "dataset.refresh").locator("input[role=switch]").uncheck()
    page.wait_for_function("() => document.querySelector('.policy-row[data-key=\"dataset.refresh\"] .badge').innerText !== 'default'")
    assert owner.stored()["dataset.refresh"] == "off"
    page.reload()
    page.wait_for_selector('.policy-row[data-key="dataset.refresh"]')
    assert not _row(page, "dataset.refresh").locator("input[role=switch]").is_checked()
    with page.expect_response(lambda r: r.request.method == "PUT" and r.url.endswith("/api/v1/admin/policy")) as sent:
        _row(page, "dataset.refresh").locator("input[role=switch]").check()
    assert sent.value.status == 200
    assert owner.stored().get("dataset.refresh") in ("all", None)


def test_a_limit_out_of_order_shows_the_servers_sentence_and_raising_works(settings, owner):
    page, context, _ = settings
    _open(page, owner, "advanced", '.policy-row[data-key="limits.refuse_s"]')
    _set(page, "limits.refuse_s", 30)
    page.wait_for_selector('.policy-row[data-key="limits.refuse_s"] [role=alert]:not([hidden])')
    said = _row(page, "limits.refuse_s").locator("[role=alert]").inner_text()
    assert said == ("Refuse above (s) is 30, below ask_first_s (60); lower ask_first_s first "
                    "(live_update_s <= ask_first_s <= refuse_s)."), said
    assert "limits.refuse_s" not in owner.stored()
    assert _row(page, "limits.refuse_s").locator("input[type=number]").input_value() == "600"
    # raising a limit above its default is allowed here: nobody above the owner to hold it
    _set(page, "limits.bars_3d_max", 50000)
    page.wait_for_selector('.policy-row[data-key="limits.bars_3d_max"] .policy-default')
    assert _row(page, "limits.bars_3d_max").locator(".badge").inner_text() == "changed"
    assert _effective(context, owner)["limits.bars_3d_max"] == 50000


def test_reset_all_clears_every_limit_the_owner_changed(settings, owner):
    page, context, _ = settings
    _open(page, owner, "advanced", '.policy-row[data-key="limits.matrix_values"]')
    assert page.locator(".policy-reset-all").count() == 0
    _set(page, "limits.matrix_values", 1000)
    page.wait_for_selector('.policy-row[data-key="limits.matrix_values"] .policy-default')
    _set(page, "limits.bars_3d_max", 500)
    page.wait_for_selector('.policy-row[data-key="limits.bars_3d_max"] .policy-default')
    assert owner.stored()["limits.matrix_values"] == 1000
    reset = page.locator(".policy-reset-all")
    assert reset.inner_text() == "Reset all 2 limits"
    reset.click()
    page.wait_for_selector(".policy-reset-all", state="detached")
    assert owner.stored() == {}
    for name, value in (("limits.matrix_values", "400000"), ("limits.bars_3d_max", "40000")):
        assert _row(page, name).locator("input[type=number]").input_value() == value, name
        assert _row(page, name).locator(".badge").inner_text() == "default", name
    assert _effective(context, owner)["limits.matrix_values"] == 400000


def test_an_app_window_holds_the_run_token_but_cannot_change_a_setting(browser, owner):
    """The app windows send the run token, not the Settings secret: their PUT and POST are 403 settings_window_only."""
    context = browser.new_context(extra_http_headers={HEADER: owner.token})
    try:
        for method, path in FIVE_ROUTES[1:]:
            if method == "GET":
                continue
            reply = context.request.fetch(owner.url + path, method=method, data="{}",
                                          headers={"Content-Type": "application/json", "Origin": owner.url})
            assert reply.status == 403 and "settings_window_only" in reply.text(), (method, path, reply.status)
        assert owner.stored() == {}
    finally:
        context.close()


def test_without_the_header_the_page_is_the_403_text(browser, owner):
    context = browser.new_context()
    try:
        page = context.new_page()
        response = page.goto(owner.url + "/desktop/settings")
        assert response.status == 403
        assert "Open in Browser" in page.inner_text("body")
        assert page.locator("#admin-nav").count() == 0
        for method, path in FIVE_ROUTES[1:]:
            reply = context.request.fetch(owner.url + path, method=method, data="{}", headers={"Content-Type": "application/json"})
            assert reply.status == 403, (method, path)
    finally:
        context.close()


def test_the_cookie_of_open_in_browser_opens_neither_the_page_nor_the_five_routes(browser, owner):
    holder = browser.new_context(extra_http_headers={HEADER: owner.token})
    context = browser.new_context()
    try:
        ticket = holder.request.post(owner.url + "/api/v1/desktop/browser-ticket").json()["ticket"]
        page = context.new_page()
        page.goto(f"{owner.url}/desktop/enter?t={ticket}&next=/")
        assert any(c["name"] for c in context.cookies()), "the cookie was set"
        assert context.request.get(owner.url + "/api/v1/datasets").status == 200       # the cookie does open the view
        shown = page.goto(owner.url + "/desktop/settings")
        assert shown.status == 404
        assert "Settings are in the AnnZarro app" in page.inner_text("body")
        assert page.locator("#admin-nav").count() == 0
        for method, path in FIVE_ROUTES[1:]:
            reply = context.request.fetch(owner.url + path, method=method, data="{}", headers={"Content-Type": "application/json"})
            assert reply.status == 404, (method, path, reply.status)
        assert owner.stored() == {}
    finally:
        context.close()
        holder.close()


def test_opening_settings_leaves_the_gene_and_cell_back_arrows_off(browser, owner):
    """Nothing the Settings window does to an app window (a policy change it sees, a blur, a focus set again to the same value) turns on a history arrow."""
    context = browser.new_context(viewport={"width": 1400, "height": 900}, extra_http_headers={HEADER: owner.token})
    settings_context = browser.new_context(extra_http_headers={HEADER: owner.token, "X-AnnZarro-Settings": "second-" + owner.token})
    try:
        app = context.new_page()
        app.goto(f"{owner.url}/?dataset_path={urllib.parse.quote(STORE)}")
        focused = "async () => { const d = (await import('/static/js/data-manager.js')).DataManager; return !!(d.getFocusedGene() && d.getFocusedCell()); }"
        app.wait_for_function(focused, timeout=60000)
        arrows = "() => ['gene', 'cell'].map((k) => [document.getElementById(k + '-history-back').disabled, document.getElementById(k + '-history-forward').disabled])"
        assert app.evaluate(arrows) == [[True, True], [True, True]]
        window = settings_context.new_page()
        window.goto(f"{owner.url}/desktop/settings#general")
        window.wait_for_selector("#admin-main *")
        reply = settings_context.request.put(owner.url + "/api/v1/admin/policy", data=json.dumps({POINT_SIZE: 7}),
                                             headers={"Content-Type": "application/json", "Origin": owner.url})
        assert reply.status == 200
        try:
            # the app page sees the new policy version on its next reply, the window blurs and focuses, and the focus is set again to its own value
            app.evaluate("async () => { await fetch('/api/v1/policy/effective'); window.dispatchEvent(new Event('blur')); window.dispatchEvent(new Event('focus')); }")
            app.evaluate("""async () => { const d = (await import('/static/js/data-manager.js')).DataManager;
                const g = d.getFocusedGene(), c = d.getFocusedCell();
                d.setFocusedGene(null, true); d.setFocusedGene(g); d.setFocusedCell(null, true); d.setFocusedCell(c); }""")
            app.wait_for_function("() => document.querySelector('#focused-gene').value !== ''")
            assert app.evaluate(arrows) == [[True, True], [True, True]]
        finally:
            settings_context.request.put(owner.url + "/api/v1/admin/policy", data=json.dumps({POINT_SIZE: None}),
                                         headers={"Content-Type": "application/json", "Origin": owner.url})
    finally:
        context.close()
        settings_context.close()

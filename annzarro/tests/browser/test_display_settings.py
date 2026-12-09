"""The Plot display settings reach the page: an admin changes the automatic opacity level, the next load draws it.

A server with login on, the policy changed through the real admin API (the Settings page's own route), then a Cell Plot on the
200-cell fixture in a small window, where the cells overlap enough for the level to matter. After a reload the plot's automatic
opacity is the rule's value for the level the admin set, a larger level is more opaque, and the page's defaults carry the policy's
point size and opacity too. The group is on the Settings page. Every setting this file changes is removed afterwards.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import urllib.parse

import pytest

from annzarro.tests.browser.test_outbound_policy import (  # noqa: F401  (server, browser are fixtures)
    Client, browser, server)
from annzarro.tests.browser.test_memory_guard import STORE
from annzarro.tests.server.multiworker_helpers import PASSWORD

PID = "cell-plot-A"
LEVEL = "ui.defaults.auto_opacity_level"
KEYS = [LEVEL, "ui.defaults.auto_size_scale", "ui.defaults.point_size", "ui.defaults.point_opacity"]
STATE = """() => {
  const m = window.__s13;
  const g = document.querySelector('.tile .js-plotly-plot');
  const pts = g.data.filter(t => t.meta !== 'az-legend' && t.meta !== 'az-colorbar' && !/^focused/i.test(t.name || '') && t.x && t.x.length > 1);
  const n = pts.reduce((s, t) => s + t.x.length, 0);
  const d = m.Config.DEFAULTS;
  return { n, opacities: [...new Set(pts.map(t => t.marker.opacity))], level: d.AUTO_OPACITY_LEVEL, scale: d.AUTO_SIZE_SCALE,
           pointSize: d.POINT_SIZE, pointOpacity: d.POINT_OPACITY,
           want: m.autoPointStyle(n, m.pointStyleBase(), false, m.plotArea(g)).opacity };
}"""


@pytest.fixture
def admin(server):
    client = Client(server).sign_in("root", admin_page=True)

    class Admin:
        def set(self, **changes):
            reply = client.put("/api/v1/admin/policy", changes)
            assert reply.status == 200, reply.body

        def policy(self):
            return client.get("/api/v1/admin/policy").json()

    yield Admin()
    assert client.put("/api/v1/admin/policy", {key: None for key in KEYS}).status == 200


def _link(root):
    x = {"type": "obsm", "key": "X_umap", "column": "0"}
    y = {"type": "obsm", "key": "X_umap", "column": "1"}
    cfg = {"id": PID, "x": x, "y": y, "z": None, "equalAspect": False, "color": {"type": "obs", "key": "cell_type", "column": ""}}
    view = {"v": 1, "subset": None, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PID, "controlsVisible": True}],
            "controlState": {PID: True}, "panelConfigs": {PID: cfg}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={enc}"


def _opened(browser, root):
    context = browser.new_context(viewport={"width": 520, "height": 420})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(root + "/login")
    page.fill("#username", "root")
    page.fill("#password", PASSWORD)
    page.click("button[type=submit]")
    page.wait_for_url(lambda u: "/login" not in u, timeout=30000)
    return context, page, errors


def _state(page, root):
    page.goto("about:blank")
    page.goto(_link(root))
    page.wait_for_function("() => { const g = document.querySelector('.tile .js-plotly-plot'); return !!g && !!g._fullLayout && !!g._fullLayout._plots.xy._scene; }", timeout=60000)
    page.evaluate("""async () => { window.__s13 = {
        ...(await import('/static/js/utils/point-style.js')), ...(await import('/static/js/utils/view-point-style.js')),
        ...(await import('/static/js/panels/plot-utilities/plot-make.js')), ...(await import('/static/js/config.js')) }; }""")
    page.wait_for_function("(s) => { const r = (%s)(); return r.n === 200 && r.opacities.length === 1 && r.opacities[0] === r.want; }" % STATE, timeout=60000)
    return page.evaluate(STATE)


def test_the_four_keys_are_in_the_plot_display_group_of_the_settings(admin):
    keys = {k["name"]: k for k in admin.policy()["keys"]}
    for name in KEYS:
        assert keys[name]["area"] == "display", keys[name]
    assert keys[LEVEL]["subgroup"] == "Automatic point style"


def test_a_changed_level_changes_the_automatic_opacity_after_a_reload(server, browser, admin):
    context, page, errors = _opened(browser, server)
    try:
        admin.set(**{LEVEL: 0.02})
        low = _state(page, server)
        admin.set(**{LEVEL: 2})
        high = _state(page, server)
        assert low["level"] == 0.02 and high["level"] == 2, (low, high)
        assert low["opacities"] == [low["want"]] and high["opacities"] == [high["want"]], (low, high)
        assert low["opacities"][0] < high["opacities"][0], (low, high)
        # a value the admin removes is the default again
        admin.set(**{LEVEL: None})
        assert _state(page, server)["level"] == 0.2
        assert not errors, errors
    finally:
        context.close()


def test_the_point_size_and_opacity_defaults_come_from_the_policy_too(server, browser, admin):
    context, page, errors = _opened(browser, server)
    try:
        admin.set(**{"ui.defaults.point_size": 3, "ui.defaults.point_opacity": 0.6})
        s = _state(page, server)
        assert s["pointSize"] == 3 and s["pointOpacity"] == 0.6, s
        assert not errors, errors
    finally:
        context.close()

"""The automatic opacity of a 3D plot is the overdraw rule (design-091-auto-opacity.md), not 1.

The 200-cell fixture is too sparse for the shipped level to make anything translucent, so the rule's level is made small
(as test_auto_point_area.py steepens the size curve). A new 3D Cell Plot (z on an obs column, no opacity named) draws its
points at the rule's value for the 3D size and the area the data box covers; where the browser cannot blend by depth the
scene says so and the opacity is 1. A link that names an opacity keeps it. Needs Playwright with Chromium; skipped
otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_default_equal_aspect import (  # noqa: F401  (server is a fixture)
    ABSENT, EMB, OBS, _app, _link, server, playwright)

Z = OBS("total_counts")
LEVEL = ("level: base.level > 0 ? base.level : AUTO_OPACITY_LEVEL", "level: 0.0005")      # the rule's level (point-style.js)
# The graph's state, read in the page; the modules are loaded once so a wait_for_function can read it without an async call
LOAD = """async () => {
  window.__s13 = {
    ...(await import('/static/js/utils/point-style.js')),
    ...(await import('/static/js/utils/view-point-style.js')),
    ...(await import('/static/js/panels/plot-utilities/plot-make.js')),
  };
  window.__s13.state = () => {
    const m = window.__s13, gd = document.querySelector('.tile .js-plotly-plot');
    const traces = gd.data.filter(t => t.type === 'scatter3d' && t.x && t.x.length > 1 && t.marker);   // not the focus markers
    const n = traces.reduce((s, t) => s + t.x.length, 0);
    const fl = gd._fullLayout;
    const scene = fl && fl.scene && fl.scene._scene;
    const status = scene && typeof scene.getOITStatus === 'function' ? scene.getOITStatus() : null;
    const area = m.plotArea(gd);
    const opacities = [...new Set(traces.map(t => t.marker.opacity))];
    const fallback = !!status && status.mode === 'legacy' && !['off', 'no-oit-objects', null, undefined].includes(status.reason);
    const want = m.autoPointStyle(n, { ...m.pointStyleBase(), opaque3D: fallback }, true, area).opacity;
    return {n, opacities, fallback, want, rect: fl && fl._size ? fl._size.w * fl._size.h : null, area,
            ratio: fl && fl.scene ? fl.scene.aspectratio : null, mode: status && status.mode};
  };
}"""


def _run_steep(server, body):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 1000})

            def steep(route):
                text = route.fetch().text()
                assert LEVEL[0] in text, "the level line of point-style.js changed: update LEVEL"
                route.fulfill(body=text.replace(*LEVEL), content_type="text/javascript")

            page.route("**/utils/point-style.js*", steep)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            body(page)
            assert not errors, errors
        finally:
            browser.close()


def _markers(page, condition="s.n > 0"):
    """The state once the 3D markers are drawn and `condition` (JavaScript on `s`) holds."""
    page.wait_for_selector(".tile .js-plotly-plot", timeout=60000)
    page.evaluate(LOAD)
    try:
        page.wait_for_function("() => { const s = window.__s13.state(); return %s; }" % condition, timeout=60000)
    except playwright.TimeoutError:
        pytest.fail(f"3D markers never reached {condition}: {page.evaluate('() => window.__s13.state()')}")
    return page.evaluate("() => window.__s13.state()")


def test_a_new_3d_plot_draws_the_rules_opacity_and_one_without_depth_blending(server):
    def body(page):
        page.goto(_link(server, "umap", x=EMB("X_umap", "0"), y=EMB("X_umap", "1"), z=Z, equalAspect=False,
                          pointSize=ABSENT, pointOpacity=ABSENT))
        m = _markers(page, "s.n > 0 && s.opacities.length === 1 && s.opacities[0] === s.want")
        assert m["opacities"] == [m["want"]], m
        if not m["fallback"]:
            assert m["want"] < 1, m      # the small level makes the 200 cells translucent
    _run_steep(server, body)


def test_the_area_of_a_3d_plot_is_the_part_the_data_box_covers(server):
    def body(page):
        page.goto(_link(server, "umap", x=EMB("X_umap", "0"), y=EMB("X_umap", "1"), z=Z, equalAspect=True,
                          pointSize=ABSENT, pointOpacity=ABSENT))
        m = _markers(page, "s.n > 0 && s.ratio")
        assert all(m["ratio"][k] > 0 for k in "xyz"), m     # the scene's aspect ratio can be read
        assert 0 < m["area"] <= m["rect"], m
    _run_steep(server, body)


def test_a_link_with_an_opacity_keeps_it_in_3d(server):
    def body(page):
        page.goto(_link(server, "umap", x=EMB("X_umap", "0"), y=EMB("X_umap", "1"), z=Z, equalAspect=False, pointOpacity=0.35))
        assert _markers(page, "s.n > 0 && s.opacities.length === 1")["opacities"] == [0.35]
    _run_steep(server, body)

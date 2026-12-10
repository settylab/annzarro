"""The automatic opacity of a 3D plot is 1 (the operator's decision), though the overdraw rule (design-091-auto-opacity.md) gives 2D plots less.

The 200-cell fixture is too sparse for the shipped level to make anything translucent, so the rule's level is made small
(as test_auto_point_area.py steepens the size curve) and the 2D rule is then well under 1; a new 3D Cell Plot (z on an obs
column, no opacity named) still draws at 1. A link that names an opacity keeps it. Needs Playwright with Chromium; skipped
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
    const rule2D = m.autoPointStyle(n, m.pointStyleBase(), false, area).opacity;
    return {n, opacities, fallback, want, rule2D, rect: fl && fl._size ? fl._size.w * fl._size.h : null, area,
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


def test_a_new_3d_plot_draws_automatic_opacity_1_even_where_the_rule_would_make_it_translucent(server):
    def body(page):
        page.goto(_link(server, "umap", x=EMB("X_umap", "0"), y=EMB("X_umap", "1"), z=Z, equalAspect=False,
                          pointSize=ABSENT, pointOpacity=ABSENT))
        m = _markers(page, "s.n > 0")
        # the level is made so small that the 2D rule would give this plot well under 1
        assert m["rule2D"] < 1, m
        assert m["opacities"] == [1], m
    _run_steep(server, body)


def test_a_link_with_an_opacity_keeps_it_in_3d(server):
    def body(page):
        page.goto(_link(server, "umap", x=EMB("X_umap", "0"), y=EMB("X_umap", "1"), z=Z, equalAspect=False, pointOpacity=0.35))
        assert _markers(page, "s.n > 0 && s.opacities.length === 1")["opacities"] == [0.35]
    _run_steep(server, body)

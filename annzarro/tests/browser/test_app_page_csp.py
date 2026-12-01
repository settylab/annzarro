"""The app page's Content-Security-Policy blocks a script the page did not ship, and the app runs under it.

A name in a link or a dataset that gets past the page's escaping must still not run: an inline script, an
event-handler attribute and a script from another host are refused by the browser. The same page, with a
Cell Plot (WebGL), a Cell Table and the clustering worker, raises no CSP violation, so the policy asks nothing the
app needs and does not give.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import urllib.parse

import pytest

from annzarro.tests.browser.test_escape_plotly import DATA, UMAP, _link_for, browser, server  # noqa: F401  (fixtures)

WATCH = """() => {
  window.__violations = [];
  document.addEventListener('securitypolicyviolation', (e) => window.__violations.push(e.violatedDirective + ' ' + (e.blockedURI || '')));
}"""


PIXELS = """() => {
  const gd = document.querySelector(".tile[data-tile-id='cell-plot-a'] .js-plotly-plot");
  const c = gd.querySelector('.gl-container canvas, canvas');
  if (!c) return false;
  const copy = document.createElement('canvas');
  copy.width = c.width; copy.height = c.height;
  const ctx = copy.getContext('2d');
  ctx.drawImage(c, 0, 0);
  const data = ctx.getImageData(0, 0, copy.width, copy.height).data;
  const seen = new Set();
  for (let i = 0; i < data.length && seen.size < 3; i += 4) seen.add((data[i] << 16) | (data[i + 1] << 8) | data[i + 2] | (data[i + 3] << 24));
  return seen.size > 1;
}"""


def _watch(page):
    page.add_init_script(WATCH.replace("() => {", "(() => {", 1) + ")()")


@pytest.mark.expects_script_refusal
def test_a_script_the_page_did_not_ship_does_not_run(server, browser):  # noqa: F811
    page = browser.new_page()
    try:
        _watch(page)
        page.goto(f"{server}/?dataset_path={urllib.parse.quote(DATA['store'], safe='/')}")
        page.wait_for_selector(".panel-type-option[data-type='cell-plot']", timeout=30000)
        page.evaluate("""() => {
            const s = document.createElement('script');
            s.textContent = 'window.__pwned = 1';
            document.body.appendChild(s);
            const i = document.createElement('img');
            i.setAttribute('onerror', 'window.__pwned = 2');
            i.src = 'x:';
            document.body.appendChild(i);
            const f = document.createElement('script');
            f.src = 'https://example.invalid/x.js';
            document.body.appendChild(f);
        }""")
        page.wait_for_function("() => window.__violations.length >= 2", timeout=10000)
        assert page.evaluate("window.__pwned") is None
        kinds = page.evaluate("window.__violations")
        assert any(k.startswith("script-src") for k in kinds), kinds
    finally:
        page.close()


def test_the_app_runs_under_the_policy_without_a_violation(server, browser):  # noqa: F811
    plot = {"id": "cell-plot-a", "title": "p", "x": UMAP(0), "y": UMAP(1), "color": {"type": "obs", "key": "kind"}}
    table = {"id": "cell-table-b", "title": "t", "columns": [{"type": "obs", "key": "kind", "column": ""}]}
    gene = {"id": "gene-plot-c", "title": "g", "x": UMAP(0), "y": UMAP(1), "color": {"type": "obs", "key": "kind"}}
    genes = {"id": "gene-table-d", "title": "gt", "columns": []}
    page = browser.new_page(viewport={"width": 1600, "height": 1100})
    try:
        _watch(page)
        console = []
        page.on("console", lambda m: console.append(m.text) if "Content Security Policy" in m.text else None)
        page.on("pageerror", lambda e: console.append(str(e)))
        page.goto(_link_for(server, {"cell-plot-a": plot, "cell-table-b": table,
                                              "gene-plot-c": gene, "gene-table-d": genes}))
        for tile in ("cell-plot-a", "gene-plot-c"):
            page.wait_for_selector(f".tile[data-tile-id='{tile}'] .js-plotly-plot .main-svg", timeout=30000)
        for tile in ("cell-table-b", "gene-table-d"):
            page.wait_for_selector(f".tile[data-tile-id='{tile}'] table tbody tr", timeout=30000)
        page.wait_for_load_state("networkidle")
        assert page.evaluate("window.__violations") == []
        assert console == [], console
        # the WebGL plot drew its points (regl compiled its shaders), and the libraries are there
        assert page.evaluate("document.querySelector('.js-plotly-plot canvas') !== null")
        assert page.evaluate("typeof Plotly === 'object' && typeof bootstrap === 'object' && !!$.fn.DataTable")
        # a WebGL plot really drew: its canvas holds more than one colour (regl compiled its shaders)
        assert page.evaluate(PIXELS) is True
        # the clustering worker (a module worker of this server) starts and answers
        order = page.evaluate("""async () => {
            const H = await import('/static/js/utils/hclust.js');
            const client = H.createHclustClient();
            const r = await client.cluster(new Float64Array([1, 2, 3, 4, 2, 3, 4, 6, 9, 1, 0, 3]), 4, 3, {});
            if (client.terminate) client.terminate();
            return Array.from(r.order);
        }""")
        assert sorted(order) == [0, 1, 2, 3], order
        assert page.evaluate("window.__violations") == []
    finally:
        page.close()

"""The browser memory guard in a real browser (static/js/utils/memory-guard*.js).

Headless Chromium on the committed 200-cell fixture. The guard's budget is
made small enough that 200 points matter: through the server's ui.memory
(proving it reaches the browser through /api/v1/config), or, where a test
needs a ceiling between two states, by setting the page's
Config.DEFAULTS.MEMORY from what the ledger holds at that moment.

1. ui.memory.heap_gb below what the app itself holds: the plot is not
   drawn, and the panel says why (block); with enforce: warn it is drawn
   with a warning tag.
2. A second Cell Plot that would not fit: the create tile and the duplicate
   tile are disabled with the reason; closing the plot frees its share and
   enables them again. Closing loses the plot's WebGL contexts (release-plot.js)
   and removes it from the ledger.
3. The subset dialog: with three plots open "All" does not fit and its chip
   is disabled with "needs ~"; the footer gives the headroom; with one plot
   it is enabled again.
4. Export: the full-resolution buttons are disabled with the reason written
   under them, the plot "as shown" is offered beside them and downloads a
   PNG of the plot's on-screen size; the modebar camera refuses in the
   status strip and offers "Export as shown". With room, the full export
   downloads a PNG of the export's size and leaves the live plot as it was.
5. A crash marker left by a page that died while drawing a panel: the panel
   is not drawn again until "Draw anyway".
6. The cell table builds rows only for the page shown (deferRender).
7. Closing frees only what is private to a panel: a closed table still
   filters the plot linked to it, the focused cell and the panel set
   outlive the panel, Reopen works, and the closed plot's ledger entry and
   WebGL contexts are gone.

Needs Playwright with Chromium; skipped otherwise, unless
ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import base64
import http.server
import json
import os
import re
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")
from annzarro.tests.browser.table_filter import search  # noqa: E402
from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
DATA_DIR = os.path.join(os.path.dirname(HERE), "data")
STORE = os.path.join(DATA_DIR, "fixture_small.zarr")


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _serve(tmp_path_factory, config=None, data_dir=None, auth=False):
    """Start a server of its own; ``(root, process)``. Its home folder is ``process.home``, with its output in ``server.log``."""
    home = tmp_path_factory.mktemp("home")
    for _ in range(3):      # the port is free when it is chosen; another process may take it before the server does
        root, proc = _start(home, _free_port(), config, data_dir, auth)
        if root:
            proc.home = home
            return root, proc
    pytest.fail("the server did not start:\n" + (home / "server.log").read_text(errors="replace")[-4000:])


def _start(home, port, config, data_dir, auth):
    """``(root, process)`` once this very server answers on ``port``; ``(None, None)`` when it ended or never did."""
    instance = uuid.uuid4().hex
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1", ANNZARRO_INSTANCE_ID=instance,
               PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    extra = []
    if config:
        (home / "config.yaml").write_text(config)
        extra = ["--config", str(home / "config.yaml")]
    with open(home / "server.log", "wb") as log:
        proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", *extra, "--host", "127.0.0.1",
                                 "--port", str(port), "--data-dir", data_dir or DATA_DIR, "--no-browser", *([] if auth else ["--auth-disabled"])],
                                env=env, cwd=REPO, stdout=log, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    for i in range(120):
        if proc.poll() is not None:
            return None, None
        try:
            try:
                reply = urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            except urllib.error.HTTPError as refused:       # with sign-in on it refuses the unsigned read
                reply = refused
            with reply:
                if reply.headers.get("X-AnnZarro-Instance") == instance:
                    return root, proc
        except OSError:
            pass
        time.sleep(min(0.5, 0.1 * (i + 1)))
    proc.kill()
    proc.wait(10)
    return None, None


def test_a_port_another_program_has_is_not_taken_for_the_server(tmp_path_factory, monkeypatch):
    """The other program answers every request; the server started is the one the tests get."""
    class Yes(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Yes) as other:
        threading.Thread(target=other.serve_forever, daemon=True).start()
        taken, ports = other.server_address[1], iter([other.server_address[1], _free_port()])
        monkeypatch.setattr(sys.modules[__name__], "_free_port", lambda: next(ports))
        root, proc = _serve(tmp_path_factory)
        try:
            assert root != f"http://127.0.0.1:{taken}"
            assert proc.poll() is None
        finally:
            proc.terminate()
            proc.wait(10)
            other.shutdown()


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc = _serve(tmp_path_factory)
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def tiny_server(tmp_path_factory):
    """A JS heap budget below what the app alone holds (0.17 GB): no plot fits."""
    root, proc = _serve(tmp_path_factory, "ui:\n  memory:\n    heap_gb: 0.1\n")
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def warn_server(tmp_path_factory):
    root, proc = _serve(tmp_path_factory, "ui:\n  memory:\n    heap_gb: 0.1\n    enforce: warn\n")
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def empty_server(tmp_path_factory):
    """A JS heap ceiling of 1 MB: nothing of this dataset fits, however many panels are closed."""
    root, proc = _serve(tmp_path_factory, "ui:\n  memory:\n    heap_gb: 0.001\n")
    yield root
    proc.terminate()
    proc.wait(10)


def _plot(pid):
    return {"id": pid,
            "x": {"type": "obsm", "key": "X_umap", "column": "0"},
            "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "color": {"type": "obs", "key": "cell_type"}}


def _link(root, ids=("cell-plot-a",), extra=None):
    configs = {pid: _plot(pid) for pid in ids}
    tiles = [{"type": "tile", "id": pid, "controlsVisible": True} for pid in ids]
    if extra:
        for pid, cfg in extra.items():
            configs[pid] = cfg
            tiles.append({"type": "tile", "id": pid, "controlsVisible": True})
    def nest(nodes):
        # splits are binary: a, (b, (c, ...))
        if len(nodes) == 1:
            return nodes[0]
        return {"type": "split", "direction": "horizontal",
                "panes": [{"percentage": 50}, {"percentage": 50}], "children": [nodes[0], nest(nodes[1:])]}
    hierarchy = [nest(tiles)]
    view = {"v": 1, "subset": None,
            "layout": {"v": 1, "hierarchy": hierarchy,
                       "controlState": {t["id"]: True for t in tiles}, "panelConfigs": configs}}
    payload = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={payload}"


# "Cannot read properties of undefined (reading 'filter')": a wait read a figure or a model that is briefly absent
_NOT_THERE = re.compile(r"Cannot read propert(y|ies) of (undefined|null)")


def until(page, js, arg=None, timeout=30.0):
    """Poll an async page function until it returns something truthy.

    Not page.wait_for_function: it does not await a predicate's promise, so
    an async predicate (a Promise, always truthy) passes at once."""
    end = time.time() + timeout
    last = None
    while True:
        try:
            value = page.evaluate(js, arg)
        except Exception as error:      # noqa: BLE001  playwright's Error
            # a read of something that is not there yet (a plot between its purge and its next draw): not an answer, wait on
            if not _NOT_THERE.search(str(error)):
                raise
            value, last = None, error
        if value:
            return value
        if time.time() > end:
            raise AssertionError(f"timed out waiting for: {js[:120]}" + (f" (it last raised: {str(last).splitlines()[0]})" if last else ""))
        time.sleep(0.1)


def _drawn(page, pid):
    page.wait_for_selector(f'.tile[data-tile-id="{pid}"] .js-plotly-plot', timeout=30000)
    until(page, """async (pid) => {
        const g = await import('/static/js/utils/memory-guard-ui.js');
        return !!g.ledger.get(pid) && !g.ledger.pending.has(pid);
    }""", pid)


# Set the page's JS heap ceiling so that exactly `free` bytes are left after
# what the ledger holds now (the guard multiplies needs by 1 + margin).
SET_FREE = """async (free) => {
    const { Config } = await import('/static/js/config.js');
    const g = await import('/static/js/utils/memory-guard-ui.js');
    const m = await import('/static/js/utils/memory-guard.js');
    const held = g.held().heap;
    Config.DEFAULTS.MEMORY = { ...(Config.DEFAULTS.MEMORY || {}), heap_gb: (held + free) / (m.GB * m.HEAP_USABLE_SHARE), margin: 0.2 };
    document.dispatchEvent(new CustomEvent(g.MEMORY_EVENT));
    return held;
}"""

# What a new Cell Plot of the cells shown needs (its peak), from the model.
NEW_PLOT_NEED = """async () => {
    const m = await import('/static/js/utils/memory-guard.js');
    const { DataManager } = await import('/static/js/data-manager.js');
    const n = DataManager.getCells().length;
    return m.panelCost({ kind: 'cell-plot', n, large: false, colour: 'numeric' }).peak.heap * 1.2;
}"""


@pytest.fixture
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        try:
            yield b
        finally:
            b.close()


@pytest.fixture
def page(browser):
    context = browser.new_context(accept_downloads=True, viewport={"width": 1400, "height": 1000})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    yield page
    wait_for_late_errors(page)
    assert not errors, errors
    context.close()


def test_config_reaches_the_browser_and_blocks_the_draw(tiny_server, page):
    cfg = json.loads(urllib.request.urlopen(tiny_server + "/api/v1/config").read())
    assert cfg["ui"]["memory"]["heap_gb"] == 0.1
    assert cfg["ui"]["memory"]["enforce"] == "block"
    page.goto(_link(tiny_server))
    page.wait_for_selector('.tile[data-tile-id="cell-plot-a"] .coverage-placeholder', timeout=30000)
    text = page.inner_text('.tile[data-tile-id="cell-plot-a"] .coverage-placeholder')
    # one line of numbers (the JS heap is the ceiling that binds); the ways out are the buttons
    assert "Needs ~" in text and "of JS memory" in text and "free" in text, text
    # the headline names the ceiling that binds (here the JS heap)
    assert "Not drawn: not enough JS memory" in text, text
    # the way out, offered where the plot would be
    assert page.locator('.tile[data-tile-id="cell-plot-a"] .coverage-placeholder [data-ps-action="subset"]').count() == 1
    assert page.locator('.tile[data-tile-id="cell-plot-a"] .js-plotly-plot').count() == 0
    assert page.evaluate("""async () => {
        const g = await import('/static/js/utils/memory-guard-ui.js');
        return g.ledger.panels().length;
    }""") == 0


def test_warn_draws_and_says_so(warn_server, page):
    page.goto(_link(warn_server))
    _drawn(page, "cell-plot-a")
    tag = page.locator('.tile[data-tile-id="cell-plot-a"] .ps-tag[data-tag="memory"]')
    tag.wait_for(timeout=10000)
    assert tag.inner_text() == "Over the memory budget"


def test_tiles_follow_the_headroom_and_close_frees(server, page):
    page.goto(_link(server))
    _drawn(page, "cell-plot-a")
    create = page.locator('.panel-type-option[data-type="cell-plot"]').last
    create.wait_for(state="attached", timeout=10000)
    assert "memory-blocked" not in (create.get_attribute("class") or "")

    need = page.evaluate(NEW_PLOT_NEED)
    page.evaluate(SET_FREE, need * 0.5)
    page.wait_for_function("""() => [...document.querySelectorAll('.panel-type-option[data-type="cell-plot"]')]
        .every(o => o.classList.contains('memory-blocked'))""", timeout=5000)
    title = create.get_attribute("title")
    assert title.startswith("Needs ~") and "with 2 plots open" in title and "Close a plot" in title, title
    assert create.locator(".memory-note").inner_text() == "Not enough JS memory"
    # the gene plot tile is not a Cell Plot of 200 cells: its own check
    # the duplicate tile of the open plot is refused the same way
    # (a row refuses only what makes a tile: its Duplicate button, with the reason; Go to still works)
    dup = page.locator('.source-panel-option').first
    assert "memory-blocked" in dup.get_attribute("class")
    assert dup.locator(".panel-duplicate-btn").is_disabled()
    assert "duplicate it" in dup.locator(".panel-duplicate-btn").get_attribute("title")
    assert dup.locator(".panel-goto-btn").is_enabled()
    # a click on a refused tile opens nothing
    before = page.locator(".tile[data-tile-id^='cell-plot']").count()
    create.click(force=True)
    page.wait_for_timeout(300)
    assert page.locator(".tile[data-tile-id^='cell-plot']").count() == before

    # close the plot: its WebGL contexts are lost and its share is free again
    page.evaluate("""() => {
        const gd = document.querySelector('.tile[data-tile-id="cell-plot-a"] .js-plotly-plot');
        window.__gls = gd._fullLayout._glcanvas.data().filter(d => d.regl).map(d => d.regl._gl);
    }""")
    assert page.evaluate("() => window.__gls.length") == 1      # one context per 2D graph (our plotly.js fork, ANNZARRO_CHANGES.md)
    page.evaluate("() => window.PanelManager.closePanel('cell-plot-a')")
    assert page.evaluate("() => window.__gls.every(gl => gl.isContextLost())")
    assert page.evaluate("""async () => {
        const g = await import('/static/js/utils/memory-guard-ui.js');
        return g.ledger.get('cell-plot-a') === null && g.ledger.plotCount() === 0;
    }""")
    page.wait_for_function("""() => [...document.querySelectorAll('.panel-type-option[data-type="cell-plot"]')]
        .every(o => !o.classList.contains('memory-blocked'))""", timeout=5000)

    # a panel created interactively is in the ledger once drawn (its init and
    # the dataset both start a draw; the first one's end must not lose the second)
    page.evaluate("""() => window.PanelManager.createPanelInLayout('cell-plot', { id: 'cell-plot-n',
        x: { type: 'obsm', key: 'X_umap', column: '0' }, y: { type: 'obsm', key: 'X_umap', column: '1' },
        color: { type: 'obs', key: 'cell_type' } })""")
    _drawn(page, "cell-plot-n")


def test_subset_chips_count_every_open_plot(server, page):
    ids = ("cell-plot-a", "cell-plot-b", "cell-plot-c")
    page.goto(_link(server, ids))
    for pid in ids:
        _drawn(page, pid)
    # a ceiling where, with three plots, 100 cells fit and all 200 do not,
    # and with one plot all 200 do (the fixture's sizes are tiny, so the
    # ceiling sits between the needs of 100 and 200 cells)
    need = page.evaluate("""async () => {
        const g = await import('/static/js/utils/memory-guard-ui.js');
        return [100, 200].map(n => g.subsetCheck(n, 5000000).needBytes);     // already x (1 + margin)
    }""")
    resident = page.evaluate("""async () => {
        const g = await import('/static/js/utils/memory-guard-ui.js');
        return g.ledger.get('cell-plot-b').resident.heap;
    }""")
    free3 = (need[0] + need[1]) / 2
    assert free3 + 2 * resident > need[1] / 3
    page.evaluate(SET_FREE, free3)
    page.click("#subset-button")
    page.wait_for_selector("#subset-preset-all", state="visible")
    page.wait_for_function("() => document.getElementById('subset-preset-all').classList.contains('sp-memory')",
                           timeout=5000)
    chip = page.locator("#subset-preset-all")
    assert chip.locator(".sp-mem").inner_text().startswith("needs ~")
    title = chip.get_attribute("title")
    assert "with 3 plots open" in title and "Close a panel or choose a smaller size" in title, title
    # a size the estimate rules out is a try (amendment 1): the chip is enabled, and Apply is not primary and says what it risks
    assert not page.is_disabled("#subset-n-all")
    # the current spec is every cell: Apply is a try, and the footer says why
    page.wait_for_function("() => /^Try 200 cells$/.test(document.getElementById('subset-apply').textContent) && !document.getElementById('subset-apply').disabled", timeout=5000)
    assert "btn-outline-secondary" in page.get_attribute("#subset-apply", "class") and "btn-primary" not in page.get_attribute("#subset-apply", "class")
    footer = page.inner_text("#subset-memory")
    assert footer.startswith("200 cells: Needs ~"), footer
    # the presets that fit stay; a smaller size brings Apply back, and the
    # footer gives the headroom
    assert [c["n"] for c in page.evaluate(CHIPS) if c["memory"]] == [None]
    page.click('#subset-presets button[data-n="100"]')
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled", timeout=10000)
    assert page.inner_text("#subset-memory").startswith("Free browser memory with 3 plots open: ")
    assert page.inner_text("#subset-memory").endswith("(estimated)")
    page.click('#subset-modal [data-bs-dismiss="modal"]')
    page.wait_for_selector("#subset-modal", state="hidden")

    page.evaluate("() => { window.PanelManager.closePanel('cell-plot-b'); window.PanelManager.closePanel('cell-plot-c'); }")
    page.click("#subset-button")
    page.wait_for_selector("#subset-preset-all", state="visible")
    page.wait_for_function("() => !document.getElementById('subset-preset-all').classList.contains('sp-memory')",
                           timeout=5000)
    assert "with 1 plot open" in page.inner_text("#subset-memory")


CHIPS = """() => [...document.querySelectorAll('#subset-presets .subset-preset')].map(c => ({
    n: c.dataset.n ? Number(c.dataset.n) : null, memory: c.classList.contains('sp-memory')
}))"""


def _png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    assert head[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", head[16:24])


def _open_menu(page, pid="cell-plot-a"):
    page.click(f"#aesthetics-menu-btn-{pid}")
    group = page.locator(f"details[data-panel='{pid}'][data-section='export']")      # folded at first, then as it was left
    if not group.evaluate("e => e.open"):
        group.locator("summary").click()
    page.wait_for_selector(f"#download-png-{pid}", state="visible")


def test_export_when_it_does_not_fit_offers_the_plot_as_shown(server, page):
    page.goto(_link(server))
    _drawn(page, "cell-plot-a")
    page.evaluate(SET_FREE, 1000)
    _open_menu(page)
    for fmt in ("png", "svg", "jpeg", "webp"):
        assert page.is_disabled(f"#download-{fmt}-cell-plot-a")
    note = page.inner_text(".export-memory-note")
    assert note.startswith("Full resolution: Needs ~") and "Export it as shown instead" in note, note
    shown = page.locator("#download-shown-png-cell-plot-a")
    size = page.evaluate("""() => { const gd = document.querySelector('.tile[data-tile-id="cell-plot-a"] .js-plotly-plot');
        return [gd._fullLayout.width * 2, gd._fullLayout.height * 2]; }""")
    assert f"As shown ({size[0]} × {size[1]} px)" in page.inner_text(".export-shown-row")
    with page.expect_download() as dl:
        shown.click()
    path = dl.value.path()
    assert tuple(_png_size(path)) == tuple(size)
    # a download closes the menu, sooner or later: open it again for the next one
    page.keyboard.press("Escape")
    page.wait_for_selector("#download-shown-svg-cell-plot-a", state="hidden")
    _open_menu(page)
    with page.expect_download() as dl:
        page.click("#download-shown-svg-cell-plot-a")
    svg = open(dl.value.path(), encoding="utf-8").read()
    assert svg.startswith("<svg") and "data:image/png;base64" in svg   # the WebGL points as an image
    # the live plot keeps its drag layer (Plotly's own toSVG would remove it)
    assert page.locator('.tile[data-tile-id="cell-plot-a"] .draglayer').count() == 1

    # the modebar camera refuses in the status strip, with "Export as shown"
    page.keyboard.press("Escape")
    page.mouse.click(5, 5)
    page.hover('.tile[data-tile-id="cell-plot-a"] .js-plotly-plot')
    page.click('.tile[data-tile-id="cell-plot-a"] .modebar-btn[data-title="Download plot as a png"]')
    tag = page.locator('.tile[data-tile-id="cell-plot-a"] .ps-tag[data-tag="memory"]')
    tag.wait_for(timeout=5000)
    assert tag.inner_text() == "Not exported: JS memory"
    action = page.locator('.tile[data-tile-id="cell-plot-a"] [data-ps-action="export-shown"]')
    action.wait_for(state="visible", timeout=5000)     # the first refusal opens its popover
    with page.expect_download() as dl:
        action.click()
    assert tuple(_png_size(dl.value.path())) == tuple(size)


def test_full_export_with_room(server, page):
    page.goto(_link(server))
    _drawn(page, "cell-plot-a")
    before = page.evaluate("""() => { const gd = document.querySelector('.tile[data-tile-id="cell-plot-a"] .js-plotly-plot');
        return JSON.stringify({ n: gd.data.length, x: Array.from(gd.data[0].x.slice(0, 5)), range: gd.layout.xaxis.range,
                                uid: gd.data.map(t => t.uid) }); }""")
    contexts = page.evaluate("async () => (await import('/static/js/utils/release-plot.js')).liveWebglContexts()")
    _open_menu(page)
    assert not page.is_disabled("#download-png-cell-plot-a")
    assert page.locator(".export-memory-note").count() == 0
    with page.expect_download() as dl:
        page.click("#download-png-cell-plot-a")
    w, h = _png_size(dl.value.path())
    assert (w, h) in ((1200, 800), (2400, 1600)), (w, h)
    # The download arrives before the export has finished with the page: the button stays busy and the menu is
    # drawn again when it ends, and a click on a busy export is ignored. The next export goes when none is.
    page.wait_for_function("() => !document.querySelector('.export-btn[aria-busy=\"true\"]')", timeout=30000)
    playwright.expect(page.locator("#download-svg-cell-plot-a")).to_be_enabled()
    with page.expect_download() as dl:
        page.locator("#download-svg-cell-plot-a").click()
    assert open(dl.value.path(), encoding="utf-8").read().startswith("<svg")
    page.wait_for_function("() => !document.querySelector('.export-btn[aria-busy=\"true\"]')", timeout=30000)
    after = page.evaluate("""() => { const gd = document.querySelector('.tile[data-tile-id="cell-plot-a"] .js-plotly-plot');
        return JSON.stringify({ n: gd.data.length, x: Array.from(gd.data[0].x.slice(0, 5)), range: gd.layout.xaxis.range,
                                uid: gd.data.map(t => t.uid) }); }""")
    assert after == before
    # the off-screen plots of both exports gave their WebGL contexts back
    assert page.evaluate("async () => (await import('/static/js/utils/release-plot.js')).liveWebglContexts()") == contexts
    assert page.locator("body > div.js-plotly-plot").count() == 0


def test_a_crash_while_drawing_waits_for_draw_anyway(server, page):
    # what a page that died while drawing leaves behind (a page closed on
    # purpose clears it on pagehide): set from a page of the same origin
    page.goto(server + "/static/css/styles.css")
    page.evaluate("""() => localStorage.setItem('annzarro_memory_pending',
        JSON.stringify({ panel: 'cell-plot-a', n: 95624334, action: 'draw', at: Date.now() }))""")
    page.goto(_link(server))
    placeholder = page.locator('.tile[data-tile-id="cell-plot-a"] .coverage-placeholder')
    placeholder.wait_for(timeout=30000)
    assert "ended (most likely out of memory) while it drew this plot of 95,624,334 points" in placeholder.inner_text()
    assert page.locator('.tile[data-tile-id="cell-plot-a"] .js-plotly-plot').count() == 0
    # the crash made the guard more careful in this browser
    # (scoped to the crash's size: memory-guard.js readLearned)
    learned = page.evaluate("() => JSON.parse(localStorage.getItem('annzarro_memory_margin'))")
    assert learned["margin"] == 0.25 and learned["n"] == 95624334, learned
    # read once: the marker is gone
    assert page.evaluate("() => localStorage.getItem('annzarro_memory_pending')") is None
    page.click('.tile[data-tile-id="cell-plot-a"] .coverage-placeholder [data-ps-action="draw-anyway"]')
    _drawn(page, "cell-plot-a")


def test_cell_table_renders_only_the_page_shown(server, page):
    table = {"id": "cell-table-t", "pageLength": 25,
             "columns": [{"type": "obs", "key": "cell_type", "column": ""},
                         {"type": "obs", "key": "total_counts", "column": ""}]}
    page.goto(_link(server, ids=(), extra={"cell-table-t": table}))
    page.wait_for_selector('.tile[data-tile-id="cell-table-t"] .dataTables_scrollBody table tbody tr', timeout=30000)
    rows = page.evaluate("""() => {
        const t = jQuery('.tile[data-tile-id="cell-table-t"] .dataTables_scrollBody table').DataTable();
        return { data: t.rows().count(), nodes: t.rows().nodes().toArray().filter(Boolean).length };
    }""")
    assert rows["data"] == 200
    assert rows["nodes"] <= 25, rows
    assert page.evaluate("""async () => {
        const g = await import('/static/js/utils/memory-guard-ui.js');
        const e = g.ledger.get('cell-table-t');
        return e && e.kind === 'cell-table' && e.n === 200;
    }""")


def test_closing_frees_only_what_is_private(server, page):
    """Closing a panel frees its own drawing, never what other panels read.

    The behaviour kept is the one recorded on v030-preview (9cc53c6) before
    the cleanup changed: a plot filtered by a table keeps showing the rows
    that passed the table after the table is closed, also after it redraws,
    and still lists the table as its filter; the focused cell and the panel
    set outlive the panel they were set in. The table then reopened
    unfiltered (its search was not saved); since T8 it reopens with its
    search, and the plot keeps its cells.
    """
    x = {"type": "obsm", "key": "X_umap", "column": "0"}
    y = {"type": "obsm", "key": "X_umap", "column": "1"}
    plot = {"id": "cell-plot-B", "x": x, "y": y, "z": None, "color": {"type": "obs", "key": "cell_type", "column": ""}}
    table = {"id": "cell-table-A", "columns": [{"type": "obs", "key": "cell_type", "column": ""}]}
    page.goto(_link(server, ids=(), extra={"cell-plot-B": plot, "cell-table-A": table}))
    _drawn(page, "cell-plot-B")
    page.wait_for_selector('.tile[data-tile-id="cell-table-A"] .dataTables_scrollBody tbody tr', timeout=30000)
    page.select_option('.tile[data-tile-id="cell-plot-B"] select.table-filter-select', "cell-table-A")
    page.click("#remove-non-table-entries-cell-plot-B")
    search(page, "cell-table-A", "cell_01")
    strip = '.tile[data-tile-id="cell-plot-B"] .plot-status'
    page.wait_for_function(f"""() => /^100 of 200 cells shown/.test(
        document.querySelector('{strip}')?.getAttribute('data-summary') || '')""", timeout=15000)
    page.evaluate("""async () => {
        const { DataManager } = await import('/static/js/data-manager.js');
        DataManager.setFocusedCell('cell_0150');
    }""")

    page.evaluate("() => window.PanelManager.closePanel('cell-table-A')")
    state = """() => ({
        summary: document.querySelector('%s')?.getAttribute('data-summary') || '',
        options: [...document.querySelectorAll('.tile[data-tile-id="cell-plot-B"] select.table-filter-select option')].map(o => o.value),
        value: document.querySelector('.tile[data-tile-id="cell-plot-B"] select.table-filter-select').value,
        frozen: (() => { const s = window.PanelManager.getPanel('cell-table-A').getConfig();
                         return Array.isArray(s.currentEntries) ? s.currentEntries.length : null; })()
    })""" % strip
    s = page.evaluate(state)
    assert s["summary"].startswith("100 of 200 cells shown"), s
    assert s["options"] == ["none", "cell-table-A"] and s["value"] == "cell-table-A", s
    assert s["frozen"] == 100, s
    # B redrawn from scratch still applies the closed table's rows
    page.evaluate("() => window.PanelManager.getPanel('cell-plot-B').refreshPlot()")
    page.wait_for_timeout(1500)
    s = page.evaluate(state)
    assert s["summary"].startswith("100 of 200 cells shown"), s

    # Reopen: the table comes back with its search (user decision T8, since
    # v030-preview it came back unfiltered), and B still shows its 100 cells
    page.click('.panel-closed-btn[data-id="cell-table-A"]')
    page.wait_for_selector('.tile[data-tile-id="cell-table-A"] .dataTables_scrollBody tbody tr', timeout=30000)
    assert "of 100 entries" in page.inner_text('.tile[data-tile-id="cell-table-A"] .dataTables_info')
    page.wait_for_function(f"""() => /^100 of 200 cells shown/.test(
        document.querySelector('{strip}')?.getAttribute('data-summary') || '')""", timeout=15000)

    # close the plot: its memory and WebGL contexts go, the focus and the panel set stay
    page.evaluate("""() => {
        const gd = document.querySelector('.tile[data-tile-id="cell-plot-B"] .js-plotly-plot');
        window.__gls = gd._fullLayout._glcanvas.data().filter(d => d.regl).map(d => d.regl._gl);
    }""")
    page.evaluate("() => window.PanelManager.closePanel('cell-plot-B')")
    assert page.evaluate("() => window.__gls.length === 1 && window.__gls.every(gl => gl.isContextLost())")
    assert page.evaluate("""async () => {
        const g = await import('/static/js/utils/memory-guard-ui.js');
        const { DataManager } = await import('/static/js/data-manager.js');
        return g.ledger.get('cell-plot-B') === null && DataManager.getFocusedCell() === 'cell_0150';
    }""")
    # the closed plot is still offered for Reopen and saved with the panel set
    assert page.locator('.panel-closed-btn[data-id="cell-plot-B"]').count() == 1
    page.wait_for_function("""() => Object.keys(localStorage).some(k => /autosave/.test(k)
        && /cell-plot-B/.test(localStorage.getItem(k)))""", timeout=20000)
    # Reopen B: drawn again from its settings, with the table filter
    page.click('.panel-closed-btn[data-id="cell-plot-B"]')
    _drawn(page, "cell-plot-B")
    assert page.input_value('.tile[data-tile-id="cell-plot-B"] select.table-filter-select') == "cell-table-A"


@pytest.fixture(scope="module")
def large_server(tmp_path_factory):
    """Large-plot mode above 100 points: the fixture's 200 cells draw large."""
    root, proc = _serve(tmp_path_factory, "ui:\n  defaults:\n    large_plot_points: 100\n")
    yield root
    proc.terminate()
    proc.wait(10)


def test_large_plot_recolour_replaces_itself(large_server, page):
    """A large-mode recolour redraws the plot in place: the guard charges only
    its growth, not the new plot on top of the old (12f93f8 refused the
    recolour of the 95.6M plot that way)."""
    page.goto(_link(large_server))
    _drawn(page, "cell-plot-a")
    assert page.evaluate("""async () => (await import('/static/js/utils/memory-guard-ui.js')).ledger.get('cell-plot-a').large""")
    # less free than a whole new plot needs, more than nothing
    need = page.evaluate("""async () => {
        const m = await import('/static/js/utils/memory-guard.js');
        return m.panelCost({ kind: 'cell-plot', n: 200, large: true, colour: 'numeric' }).peak.heap * 1.2;
    }""")
    page.evaluate(SET_FREE, need * 0.5)
    # a new plot would be refused
    page.wait_for_function("""() => [...document.querySelectorAll('.panel-type-option[data-type="cell-plot"]')]
        .every(o => o.classList.contains('memory-blocked'))""", timeout=5000)
    # the recolour goes through
    page.evaluate("""async () => {
        const p = window.PanelManager.getPanel('cell-plot-a');
        p.setConfig({ color: { type: 'obs', key: 'total_counts', column: '' } });
        await p.refreshPlot();
    }""")
    assert page.locator('.tile[data-tile-id="cell-plot-a"] .ps-tag[data-tag="memory"]').count() == 0
    assert page.locator('.tile[data-tile-id="cell-plot-a"] .coverage-placeholder').count() == 0
    until(page, """async () => {
        const g = await import('/static/js/utils/memory-guard-ui.js');
        return !g.ledger.pending.has('cell-plot-a') && !!g.ledger.get('cell-plot-a');
    }""")


def test_large_plot_redraw_lets_the_old_plot_go(large_server, page):
    """A large-mode redraw (a recolour) does not keep the plot it replaces.

    On 12f93f8 it did: Plotly.react into the drawn large plot kept the old
    calc beside the new one for good (95.6M points: 1.93 GB of JS heap after
    the draw, 3.46 GB after any recolour; 150M: the first recolour crashed
    the tab), so the guard's rule that such a redraw replaces the plot was
    false. Here a WeakRef to the old plot's calcdata must be empty after the
    recolour and a forced GC, and the old WebGL contexts lost.
    """
    page.goto(_link(large_server))
    _drawn(page, "cell-plot-a")
    page.evaluate("""() => {
        const gd = document.querySelector('.tile[data-tile-id="cell-plot-a"] .js-plotly-plot');
        window.__oldCalc = new WeakRef(gd.calcdata);
        window.__oldGl = gd._fullLayout._glcanvas.data().filter(d => d.regl).map(d => d.regl._gl);
    }""")
    page.evaluate("""async () => {
        const p = window.PanelManager.getPanel('cell-plot-a');
        p.setConfig({ color: { type: 'obs', key: 'total_counts', column: '' } });
        await p.refreshPlot();
    }""")
    _drawn(page, "cell-plot-a")
    cdp = page.context.new_cdp_session(page)
    for _ in range(3):
        cdp.send("HeapProfiler.collectGarbage")
    assert page.evaluate("() => window.__oldGl.length > 0 && window.__oldGl.every(gl => gl.isContextLost())")
    assert page.evaluate("() => window.__oldCalc.deref() === undefined"), "the old plot's calcdata is still alive"


# -- the allocation probe (static/js/utils/alloc-probe.js) --------------------------

# Test hook: the probe's allocator refuses what a browser with a small array-buffer
# budget would (here a buffer of more than 3,600 bytes, 120 points at the model's
# 30 B per point of transient blocks (40 B of buffers less the 10 kept, G6); the fixture draws 200 points).
REFUSING_ALLOCATOR = """() => { window.__annzarroAllocator = (type, length) => {
    const T = {u8: Uint8Array, u16: Uint16Array, u32: Uint32Array, f32: Float32Array, f64: Float64Array}[type];
    if (length * T.BYTES_PER_ELEMENT > 3600) throw new RangeError('Array buffer allocation failed');
    return new T(length);
}; }"""

# a plot's data requests: its series come in the binary encoding
DATA_REQUEST = re.compile(r'/api/v1/data/(obsm|layer)/|format=f32')
PLACEHOLDER = '.tile[data-tile-id="cell-plot-a"] .coverage-placeholder'


def test_failed_probe_says_so_offers_a_subset_and_requests_nothing(large_server, page):
    """A large plot whose buffers the browser refuses is not drawn, and no plot
    data is requested (the probe runs before the requests)."""
    requests = []
    page.on("request", lambda r: requests.append(r.url))
    page.add_init_script(f"({REFUSING_ALLOCATOR})()")
    page.goto(_link(large_server))
    page.wait_for_selector(PLACEHOLDER, timeout=30000)
    text = " ".join(page.inner_text(PLACEHOLDER).split())
    # 200 cells: the largest size the hook lets through is 120 points -> 112 probed -> 50; 4 parts
    assert "This browser cannot hold 200 points; use a subset (4 parts of 50)" in text, text
    # the way out: the subset dialog
    page.click(f"{PLACEHOLDER} button[data-ps-action='subset']")
    page.wait_for_selector("#subset-apply", state="visible", timeout=10000)
    # the tab is alive and nothing of the plot was asked for
    assert page.evaluate("() => 1 + 1") == 2
    data = [u for u in requests if DATA_REQUEST.search(u)]
    assert data == [], data
    assert page.locator('.tile[data-tile-id="cell-plot-a"] .js-plotly-plot').count() == 0 or \
        not page.evaluate("() => !!document.querySelector('.tile[data-tile-id=\"cell-plot-a\"] .js-plotly-plot')._fullLayout")


def test_passing_probe_draws_and_asks_before_requesting(large_server, page):
    """Control: with the real allocator the same link draws, and its data requests go out."""
    requests = []
    page.on("request", lambda r: requests.append(r.url))
    page.goto(_link(large_server))
    _drawn(page, "cell-plot-a")
    assert page.locator(PLACEHOLDER).count() == 0
    assert [u for u in requests if DATA_REQUEST.search(u)]


def test_lost_webgl_context_releases_and_offers_a_subset(large_server, page):
    """webglcontextlost on a large plot: released, the same message, Subset and
    Redraw offered; the context coming back is said; Redraw draws again."""
    page.goto(_link(large_server))
    _drawn(page, "cell-plot-a")
    page.evaluate("""() => {
        const gd = document.querySelector('.tile[data-tile-id="cell-plot-a"] .js-plotly-plot');
        window.__ext = gd._fullLayout._glcanvas.data().filter(d => d.regl)
            .map(d => d.regl._gl.getExtension('WEBGL_lose_context'));
        window.__ext[0].loseContext();
    }""")
    page.wait_for_selector(PLACEHOLDER, timeout=10000)
    text = " ".join(page.inner_text(PLACEHOLDER).split())
    assert re.search(r"This browser cannot hold 200 points; use a subset \(\d+ parts? of \d+\)", text), text
    assert page.locator(f"{PLACEHOLDER} button[data-ps-action='subset']").count() == 1
    assert page.locator(f"{PLACEHOLDER} button[data-ps-action='redraw']").count() == 1
    # the context returns: the panel says Redraw can work
    page.evaluate("() => window.__ext[0].restoreContext()")
    page.wait_for_function("""() => /graphics context is back/.test(
        document.querySelector('.tile[data-tile-id="cell-plot-a"] .coverage-placeholder')?.textContent || '')""",
        timeout=10000)
    page.click(f"{PLACEHOLDER} button[data-ps-action='redraw']")
    _drawn(page, "cell-plot-a")
    page.wait_for_function("""() => !document.querySelector('.tile[data-tile-id="cell-plot-a"] .coverage-placeholder')
        && !!document.querySelector('.tile[data-tile-id="cell-plot-a"] .js-plotly-plot')?._fullLayout""", timeout=30000)


# -- a refusal no closing of panels can fix says so ----------------------------------

TABLE = {"id": "cell-table-t", "pageLength": 25,
         "columns": [{"type": "obs", "key": "cell_type", "column": ""}]}


def _placeholder(page, pid):
    page.wait_for_selector(f'.tile[data-tile-id="{pid}"] .coverage-placeholder', timeout=30000)
    box = page.locator(f'.tile[data-tile-id="{pid}"] .coverage-placeholder')
    actions = [a.get_attribute("data-ps-action") for a in box.locator("[data-ps-action]").all()]
    return box.inner_text(), actions


# The dataset has 5 million cells (the table counts DataManager.getCells()), and the limit leaves
# room for the table's rows up to `rows` beside the app itself: 5 million exceed the whole ceiling.
SET_ROWS_LIMIT = """async ({ rows, cells }) => {
    const { Config } = await import('/static/js/config.js');
    const { DataManager } = await import('/static/js/data-manager.js');
    const g = await import('/static/js/utils/memory-guard-ui.js');
    const m = await import('/static/js/utils/memory-guard.js');
    const fake = []; fake.length = cells;
    DataManager.getCells = () => fake;
    DataManager.getSubset = () => ({ n: cells, subset: null });
    DataManager.getSubsetReply = () => ({ n_total: cells });
    const raw = m.panelCost({ kind: 'cell-table', n: rows }).peak.heap;
    const held = g.held(g.ledger.panels().map(e => e.id)).heap;
    Config.DEFAULTS.LARGE_PLOT_POINTS = 5000000;
    Config.DEFAULTS.MEMORY = { ...(Config.DEFAULTS.MEMORY || {}), total_gb: 1e6, margin: 0.2,
        heap_gb: (held + raw * 1.2 + 1) / (m.GB * m.HEAP_USABLE_SHARE) };
    document.dispatchEvent(new CustomEvent(g.MEMORY_EVENT));
}"""


def test_table_too_big_for_an_empty_page_offers_the_subset_that_fits(server, page):
    page.goto(_link(server, ids=(), extra={"cell-table-t": TABLE}))
    page.wait_for_selector('.tile[data-tile-id="cell-table-t"] .dataTables_scrollBody table tbody tr', timeout=30000)
    page.evaluate(SET_ROWS_LIMIT, {"rows": 2_000_000, "cells": 5_000_000})
    page.evaluate("() => window.PanelManager.getPanel('cell-table-t').refreshTable()")
    text, actions = _placeholder(page, "cell-table-t")
    assert text.startswith("Too many rows for this browser"), text
    assert re.search(r"5M rows need ~3\.9 GB; this browser gives a page at most 1\.7 GB of JS memory\.", text), text
    assert "free with" not in text, text
    # nothing else is open and closing would not help; half the cells would not fit either
    assert "close-others" not in actions and "subset-half" not in actions, actions
    # the estimate itself is above the ceiling: loading it anyway cannot work
    assert "draw-anyway" not in actions and "may run the tab out of memory" not in text, (actions, text)
    assert "subset" in actions
    shows = [a for a in actions if a.startswith("subset-n:")]
    assert shows == ["subset-n:2000000"], actions
    # a table does not offer more than the large-plot line, whatever fits (a table of millions of rows holds the page)
    page.evaluate("""async () => {
        const { Config } = await import('/static/js/config.js');
        Config.DEFAULTS.LARGE_PLOT_POINTS = 1000000;
        window.PanelManager.getPanel('cell-table-t').refreshTable();
    }""")
    _, actions = _placeholder(page, "cell-table-t")
    assert [a for a in actions if a.startswith("subset-n:")] == ["subset-n:1000000"], actions
    # the offered size fits, one row more does not
    fits = page.evaluate("""async () => {
        const g = await import('/static/js/utils/memory-guard-ui.js');
        const f = n => g.tableCheck({ id: 'cell-table-t', kind: 'cell-table', n }).fits;
        return [f(2000000), f(2000001)];
    }""")
    assert fits == [True, False], fits


def test_show_n_cells_asks_the_server_for_that_subset(server, page):
    page.goto(_link(server, ids=(), extra={"cell-table-t": TABLE}))
    page.wait_for_selector('.tile[data-tile-id="cell-table-t"] .dataTables_scrollBody table tbody tr', timeout=30000)
    # the action as a refusal offers it
    page.evaluate("""async () => {
        const { drawPlaceholder } = await import('/static/js/utils/panel-surface.js');
        drawPlaceholder(document.getElementById('table-container-cell-table-t'), null, 'cells', {
            actions: [['subset-n:50', 'Show 50 cells']],
            say: { severity: 'warning', headline: 'Too many rows for this browser', lines: ['x'] } });
    }""")
    # the request is waited for where it is made (a callback list polled with time.sleep never sees events: they are delivered
    # only while a Playwright call runs)
    def asks_for_50(request):
        return "/data/subset" in request.url and re.search(r"(?<!\d)50(?!\d)", request.url + (request.post_data or "")) is not None
    with page.expect_request(asks_for_50, timeout=20000):
        page.locator('.tile[data-tile-id="cell-table-t"] [data-ps-action="subset-n:50"]').click()


def test_table_refused_beside_a_plot_still_offers_close_others(server, page):
    page.goto(_link(server, extra={"cell-table-t": TABLE}))
    _drawn(page, "cell-plot-a")
    page.wait_for_selector('.tile[data-tile-id="cell-table-t"] .dataTables_scrollBody table tbody tr', timeout=30000)
    # room for the plot or the table, not both
    page.evaluate(SET_FREE, 1e6)
    page.evaluate("() => window.PanelManager.getPanel('cell-table-t').refreshTable()")
    text, actions = _placeholder(page, "cell-table-t")
    assert text.startswith("Not loaded: not enough JS memory"), text
    assert "free with 1 plot open" in text, text
    assert "close-others" in actions and "subset-half" in actions and "draw-anyway" in actions, actions
    assert not any(a.startswith("subset-n:") for a in actions)
    page.locator('.tile[data-tile-id="cell-table-t"] [data-ps-action="close-others"]').click()
    page.wait_for_selector('.tile[data-tile-id="cell-table-t"] .dataTables_scrollBody table tbody tr', timeout=30000)
    assert page.locator('.tile[data-tile-id="cell-table-t"] .coverage-placeholder').count() == 0


def test_table_above_the_ceiling_itself_offers_no_load_anyway(empty_server, page):
    page.goto(_link(empty_server, ids=(), extra={"cell-table-t": TABLE}))
    text, actions = _placeholder(page, "cell-table-t")
    assert text.startswith("Too many rows for this browser"), text
    assert "200 rows need ~6 MB; this browser gives a page at most 1 MB of JS memory." in text, text
    # not even one row fits an empty page: only the subset dialog remains; and it is no risk worth offering
    assert actions == ["subset"], actions
    assert "may run the tab out of memory" not in text


def test_plot_above_the_ceiling_itself_says_so(empty_server, page):
    page.goto(_link(empty_server))
    text, actions = _placeholder(page, "cell-plot-a")
    assert text.startswith("Too many points for this browser"), text
    assert "200 points need ~" in text and "this browser gives a page at most 1 MB of JS memory." in text, text
    # a Cell Plot the estimate rules out (doomed) can be tried; a table cannot (the test above)
    assert actions == ["subset", "try-anyway"], actions

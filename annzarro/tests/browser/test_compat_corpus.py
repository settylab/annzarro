"""Views saved by older releases still open: the compatibility corpus.

annzarro/tests/compat/<version>/ holds share links and panel set files that
release itself wrote (make_corpus.py, run against the release's tag), and
the state it restored from them. Every later version must open each one
without a page error and restore its layout and panels: the same tile tree
(ids and split sizes), the same panel types, the same focused gene.

The same pixels are not required across versions; within one version,
test_export_reproducible.py holds the figures to the byte.

They name their store by the absolute path it had on the machine that made
them, which no other machine has. They carry no fingerprint (that came with
v0.4.1), so the store is found by its name in this server's data directory,
and the user is told it was opened from there.

Needs Playwright with Chromium; skipped otherwise, unless
ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import glob
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.compat.make_corpus import STATE_JS, TREE_JS
from annzarro.tests.ui_helpers import wait_until_settled

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
FIXTURE = os.path.join(os.path.dirname(HERE), "data", "fixture_small.zarr")
COMPAT = os.path.join(os.path.dirname(HERE), "compat")

# releases whose files carry no store fingerprint (it came with v0.4.1): the store is found by its name and the user is told
NO_FINGERPRINT = {"v0.4.0"}
ENTRIES = []
for manifest_path in sorted(glob.glob(os.path.join(COMPAT, "*", "manifest.json"))):
    with open(manifest_path) as fh:
        manifest = json.load(fh)
    for name, entry in sorted(manifest["entries"].items()):
        for kind in ("link", "panel_set"):
            ENTRIES.append(pytest.param(os.path.dirname(manifest_path), manifest, name, entry, kind,
                                        id=f"{manifest['version']}-{name}-{kind}"))


def test_the_corpus_is_there():
    assert ENTRIES, f"no compat corpus under {COMPAT}"


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("data")
    shutil.copytree(FIXTURE, data_dir / "fixture_small.zarr")
    port = _free_port()
    env = dict(os.environ, ANNZARRO_HOME=str(tmp_path_factory.mktemp("home")), ANNZARRO_HEADLESS="1",
               PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1",
                             "--port", str(port), "--data-dir", str(data_dir), "--no-browser", "--auth-disabled"],
                            env=env, cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    for _ in range(160):
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            break
        except OSError:
            time.sleep(min(0.5, 0.1 * (_ + 1)))
    else:
        proc.kill()
        pytest.fail("server did not start")
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


# A release's old view may throw a while after it has opened (a timer). A case's page is therefore not closed when the case
# ends but when two later cases have ended, and never before it has been open for OLD_PAGE_S with its panels loaded.
OLD_PAGE_S = 2.5
OLD_PAGES = 2


class _OldPages:
    def __init__(self):
        self.held, self.late = [], []

    def hold(self, case, ctx, page, errors, loaded_at):
        self.held.append((case, ctx, page, errors, loaded_at))
        while len(self.held) > OLD_PAGES:
            self.close_oldest()

    def close_oldest(self):
        case, ctx, page, errors, loaded_at = self.held.pop(0)
        try:
            left = loaded_at + OLD_PAGE_S - time.monotonic()
            if left > 0:
                expect_stays(lambda: True, "a timer of the old page may still throw: no event says none is coming",
                             page=page, seconds=left)
            page.evaluate("() => 0")        # delivers a page error still queued
        finally:
            ctx.close()
        self.late += [f"{case}: {error}" for error in errors]


@pytest.fixture(scope="module")
def old_pages(browser):
    keep = _OldPages()
    yield keep
    while keep.held:
        keep.close_oldest()
    assert not keep.late, "page errors thrown after a case had passed:\n" + "\n".join(keep.late)


def _settle(page):
    """Returns when the panels had stopped loading: the page's age is counted from there."""
    page.wait_for_function("() => window.PanelManager && PanelManager.getActivePanels().length > 0", timeout=30000)
    page.wait_for_function("() => window.annzarroPlotState && !JSON.parse(window.annzarroPlotState()).loading",
                           timeout=30000)
    loaded_at = time.monotonic()
    wait_until_settled(page)
    return loaded_at


def _normal(node):
    """A recorded split in the normal form of 0.9.0 (utils/layout-tree.js normaliseLayout), sizes still unrounded: a split inside a
    split of its own direction is flattened, its panes' shares multiplied by the share it had."""
    if not isinstance(node, dict) or "split" not in node:
        return node
    panes, sizes = [], []
    for pane, size in zip(node["panes"], node["sizes"]):
        pane = _normal(pane)
        if isinstance(pane, dict) and pane.get("split") == node["split"]:
            total = sum(pane["sizes"]) or 100
            panes += pane["panes"]
            sizes += [size * inner / total for inner in pane["sizes"]]
        else:
            panes.append(pane)
            sizes.append(size)
    return {"split": node["split"], "sizes": sizes, "panes": panes}


def _rounded(node):
    if not isinstance(node, dict) or "split" not in node:
        return node
    return {"split": node["split"], "sizes": [round(v) for v in node["sizes"]], "panes": [_rounded(p) for p in node["panes"]]}


def in_normal_form(tree):
    """The tile tree a release recorded (test_nested_split_links.py's reading of the DOM) as the normal form shows it: a stacked
    split that is a row is rows (a stack with nothing beside it), a nested split of its own direction is one split with the
    product of the shares. The recorded files stay as that release wrote them."""
    out = []
    for row in tree:
        content = _normal(row["content"]) if isinstance(row, dict) else row
        if isinstance(row, dict) and isinstance(content, dict) and content.get("split") == "vertical":
            out += [{"content": _rounded(pane)} for pane in content["panes"]]
        elif isinstance(row, dict):
            out.append({"content": _rounded(content)})
        else:
            out.append(row)
    return out


def test_the_recorded_tree_in_the_normal_form():
    nested = [{"content": {"split": "horizontal", "sizes": [50, 50], "panes": [{"id": "a"}, {"split": "horizontal", "sizes": [50, 50], "panes": [{"id": "b"}, {"id": "c"}]}]}}, "selector"]
    assert in_normal_form(nested) == [{"content": {"split": "horizontal", "sizes": [50, 25, 25], "panes": [{"id": "a"}, {"id": "b"}, {"id": "c"}]}}, "selector"]
    stacked = [{"content": {"split": "vertical", "sizes": [55, 45], "panes": [{"id": "a"}, {"id": "b"}]}}, "selector"]
    assert in_normal_form(stacked) == [{"content": {"id": "a"}}, {"content": {"id": "b"}}, "selector"]


@pytest.mark.parametrize("folder, manifest, name, entry, kind", ENTRIES)
def test_an_older_view_opens_with_its_layout_and_panels(request, server, browser, old_pages, folder, manifest, name, entry, kind):
    ctx = browser.new_context(viewport={"width": 1400, "height": 1000})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    passed = False
    try:
        if kind == "link":
            page.goto(entry["link"].replace("{root}", server))
        else:
            page.goto(server + "/")
            page.wait_for_function("() => !!(window.annzarro && window.annzarro.ready)", timeout=30000)
            page.evaluate("() => window.annzarro.ready")       # the page has finished starting
            page.click("#btn-load-session")
            page.wait_for_selector("#session-modal", state="visible")
            page.click("#toggle-upload-btn")
            page.set_input_files("#session-file-upload", os.path.join(folder, entry["panel_set"]))
            # the uploaded file's card: Load opens the layout, and the load's notice says where it opened
            load = page.locator("#upload-card .session-load")
            load.wait_for(timeout=30000)
            if manifest["version"] in NO_FINGERPRINT:       # its dataset is not at the path of then, and the button says what it loads on
                page.wait_for_function("() => /Load on the current dataset/.test(document.querySelector('#upload-card .session-load').textContent)", timeout=30000)
            load.click(timeout=30000)
            page.wait_for_selector(".tile[data-tile-id]", timeout=30000)
            at_load = " ".join(page.eval_on_selector_all(".notification", "els => els.map(e => e.innerText)"))
        if manifest["version"] in NO_FINGERPRINT and kind == "link":
            # its dataset is not at the path of then: the one of the same name is offered, and opens on a press
            asked = page.locator(".notification-ask", has_text="fixture_small.zarr has the same name")
            asked.wait_for(timeout=30000)
            assert page.locator(".js-plotly-plot").count() == 0
            asked.locator("button[data-action='offer']").click()
            page.wait_for_function("() => !document.querySelector('.panel-no-data')", timeout=30000)
        loaded_at = _settle(page)
        state = page.evaluate(STATE_JS)
        want = entry["restored"]
        assert page.query_selector(".panel-no-data") is None, "opened without data"
        assert page.evaluate(TREE_JS) == in_normal_form(want["tree"])
        assert sorted(p["type"] for p in state["panels"]) == sorted(p["type"] for p in want["panels"])
        assert state["focusedGene"] == want["focusedGene"]
        notices = " ".join(page.eval_on_selector_all(".notification", "els => els.map(e => e.innerText)"))
        if kind == "panel_set":
            notices = at_load + " " + notices
        assert "Opened on another path" not in notices, notices      # nothing is guessed: a fingerprint names the store, or the user did
        assert not errors, errors
        passed = True
    finally:
        if passed:
            old_pages.hold(request.node.callspec.id, ctx, page, errors, loaded_at)     # closed later; its errors fail the module
        else:
            ctx.close()

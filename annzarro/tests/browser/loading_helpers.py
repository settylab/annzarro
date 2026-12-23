"""Shared pieces of the loading-clarity browser tests: a server on two copies of the fixture,
a share link with N plots/tables, and a route that makes the data requests slow."""
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
FIXTURE = os.path.join(os.path.dirname(HERE), "data", "fixture_small.zarr")

#: data requests a slow shared filesystem would hold up
SLOW = ("/data/dataset_structure", "/data/obs", "/data/obsm", "/data/cells", "/data/genes",
        "/data/names", "/data/fingerprint", "/data/X", "/api/v1/datasets")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(tmp_path_factory, extra_args=(), config=None, prepare=None):
    # one folder holds both, so a caller finds the home as data.parent / "home" (mktemp counts per name, so
    # "home3" and "data3" are not a pair once any other test has asked for a "home" alone)
    base = tmp_path_factory.mktemp("server")
    home = base / "home"
    data = base / "data"
    home.mkdir()
    data.mkdir()
    shutil.copytree(FIXTURE, data / "fixture_small.zarr")
    shutil.copytree(FIXTURE, data / "other_small.zarr")
    if prepare:
        prepare(data)
    port = free_port()
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1",
               PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    cmd = [sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1", "--port", str(port),
           "--data-dir", str(data), "--no-browser", "--auth-disabled", *extra_args]
    if config:
        (home / "config.yaml").write_text(config)
        cmd += ["--config", str(home / "config.yaml")]
    proc = subprocess.Popen(cmd, env=env, cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    for i in range(120):
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            break
        except OSError:
            time.sleep(min(0.5, 0.1 * (i + 1)))
    else:
        proc.kill()
        pytest.fail("server did not start")
    return root, proc, data


def make_link(root, store, ids=("cell-plot-A", "gene-plot-B", "cell-table-C")):
    """A share link of one tile per id (a plot of UMAP coloured by cell_type, a gene plot, a table)."""
    def config(i):
        if i.startswith("cell-plot"):
            return {"id": i, "title": "Cell Plot " + i[-1], "x": {"type": "obsm", "key": "X_umap", "column": "0"},
                    "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None,
                    "color": {"type": "obs", "key": "cell_type", "column": ""}}
        return {"id": i}
    view = {"v": 1, "layout": {"v": 1,
            "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in ids],
            "controlState": {i: True for i in ids},
            "panelConfigs": {i: config(i) for i in ids}}}
    payload = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(str(store), safe='/')}#view={payload}"


def slow(page, ms):
    """Hold every request in SLOW for ``ms`` (the link's own page and static files are not delayed)."""
    def handler(route):
        if any(k in route.request.url for k in SLOW) and "/datasets/folder" not in route.request.url:
            page.wait_for_timeout(ms)
        route.continue_()
    page.route("**/api/v1/**", handler)


def hold(page, keys=("/data/obs", "/data/obsm", "/data/X")):
    """Hold the panels' data requests (not the ones that open the dataset) until the returned function is called (a load that stays busy for as
    long as the test needs, however slow the machine is; ``slow`` holds for a fixed time, which a test
    doing several steps inside it can outlast). Returns ``release()``."""
    state = {"open": False}

    def handler(route):
        if any(k in route.request.url for k in keys):
            while not state["open"]:
                page.wait_for_timeout(50)
        route.continue_()
    page.route("**/api/v1/**", handler)

    def release():
        state["open"] = True
    return release


OPEN_TILES = "() => [...document.querySelectorAll('.tile-container .tile[data-tile-id]')].map(t => t.dataset.tileId)"


def note_panels(page):
    """Just before a step of the history to another dataset, which builds every panel anew (a step on the same one keeps panels): the panels that
    stand now, for ``view_shown``."""
    page.evaluate("() => document.querySelectorAll('.tile-container .tile[data-tile-id]').forEach(t => { t.__beforeStep = true; })")


def view_shown(page, ids=None, timeout=60_000):
    """After that step: its view is there, with just the panels ``ids``. The panels before the step stand for a moment, then the page is empty,
    then the view is there: a count of panels is right at once where both views have as many, and a read after it finds none."""
    page.wait_for_function("""(ids) => { const tiles = [...document.querySelectorAll('.tile-container .tile[data-tile-id]')];
        return tiles.length > 0 && !tiles.some(t => t.__beforeStep) && (!ids || JSON.stringify(tiles.map(t => t.dataset.tileId).sort()) === JSON.stringify(ids)); }""",
                           arg=sorted(ids) if ids else None, timeout=timeout)


#: Where something is drawn, the loading display is the badge in the bottom bar (utils/wait.js), not a line: this is it as a notice,
#: `{state: working|ask, badge, text, actions}` (text: the pop-over's sentence and detail; actions: `name|label`), or null.
BADGE_NOTICE = """(root) => {
    const tag = document.querySelector(root + ' .ps-tag[data-tag="wait"]');
    const pop = tag && document.querySelector(root + ' .ps-pop[data-pop="wait"]');
    if (!pop) return null;
    return { state: tag.classList.contains('ps-tag--warning') ? 'ask' : 'working', badge: tag.textContent.trim(),
             text: pop.querySelector('.ps-pop-text').textContent.replace(/\\s+/g, ' ').trim(),
             actions: [...pop.querySelectorAll('[data-ps-action]')].map(b => b.dataset.psAction + '|' + b.textContent.trim()) };
}"""


def badge_notice(page, root):
    return page.evaluate(BADGE_NOTICE, root)


#: a drawn table's column state: no box lies over its rows, so it is the bottom bar's tag and pop-over (and the column's header and card).
#: `{state, text, actions}`; null when no column says anything
TABLE_NOTICE = """(root) => {
    const box = document.querySelector(root);
    const strip = box && box.parentNode.querySelector('[data-coverage-for$="-for-' + box.id + '"]');      // the strip is the box's sibling
    const pop = strip && strip.querySelector('.ps-pop[data-pop="score"]');
    if (!pop || !strip.querySelector('.ps-tag[data-tag="score"]')) return null;
    return { state: box.dataset.sourceState, text: pop.querySelector('.ps-pop-text').textContent.replace(/\\s+/g, ' ').trim(),
             actions: [...pop.querySelectorAll('[data-ps-action]')].map(b => b.dataset.psAction + '|' + b.textContent.trim()) };
}"""


def table_notice(page, root):
    return page.evaluate(TABLE_NOTICE, root)


def wait_table_notice(page, root, state, timeout=30):
    from annzarro.tests.browser.test_memory_guard import until
    until(page, "([root, state]) => { const e = (" + TABLE_NOTICE + ")(root); return !!e && e.state === state; }", [root, state], timeout=timeout)
    return table_notice(page, root)


def wait_no_table_notice(page, root):
    from annzarro.tests.browser.test_memory_guard import until
    until(page, "(root) => !(" + TABLE_NOTICE + ")(root)", root)


def _strip(root):
    return f"[data-coverage-for$='-for-{root.split()[-1].lstrip('#')}']"


def table_action(page, root, name):
    """Press a button of a drawn table's column state: the bottom bar's tag opens it."""
    button = f"{_strip(root)} .ps-pop[data-pop='score'] [data-ps-action='{name}']"
    if not page.locator(button + ":visible").count():
        page.click(f"{_strip(root)} .ps-tag[data-tag='score']")
    page.click(button)


def badge_action(page, root, name):
    """Press a button of the badge's pop-over (opened first)."""
    if not page.locator(f"{root} .ps-pop[data-pop='wait'] [data-ps-action='{name}']:visible").count():
        page.click(f"{root} .ps-tag[data-tag='wait']")
    page.click(f"{root} .ps-pop[data-pop='wait'] [data-ps-action='{name}']")


#: What a panel says over itself, wherever the loading display puts it: a card (`.score-notice`, its own state), the line where nothing
#: is drawn (`.az-wait`), or the badge in the bottom bar where something is. `{state, text, actions}`; a question is state `ask`
#: in the line and the badge (a card said `awaiting`); null when it says nothing.
ANY_NOTICE = """(tile) => {
    const el = document.querySelector(tile + ' .score-notice') || document.querySelector(tile + ' .az-wait');
    if (el) return { state: el.dataset.state, text: el.textContent.replace(/\\s+/g, ' ').trim(),
             actions: [...el.querySelectorAll('[data-ps-action], [data-wait-action]')].map(b => (b.dataset.psAction || b.dataset.waitAction) + '|' + b.textContent.trim()) };
    const tag = document.querySelector(tile + ' .ps-tag[data-tag="wait"]');
    const pop = tag && document.querySelector(tile + ' .ps-pop[data-pop="wait"]');
    if (!pop) return null;
    return { state: tag.classList.contains('ps-tag--warning') ? 'ask' : 'working', badge: tag.textContent.trim(),
             text: pop.querySelector('.ps-pop-text').textContent.replace(/\\s+/g, ' ').trim(),
             actions: [...pop.querySelectorAll('[data-ps-action]')].map(b => b.dataset.psAction + '|' + b.textContent.trim()) };
}"""

#: true once the panel asks a question, in whichever form
ASKS = "(tile) => { const e = (" + ANY_NOTICE + ")(tile); return !!e && (e.state === 'awaiting' || e.state === 'ask'); }"


def any_notice(page, root):
    return page.evaluate(ANY_NOTICE, root)


def press(page, root, name):
    """A button of a card, of the line, or of the badge's pop-over (opened first)."""
    seen = f"{root} [data-ps-action='{name}']:visible, {root} [data-wait-action='{name}']:visible"
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    badge = page.locator(f"{root} .ps-tag[data-tag='wait']")
    try:
        page.locator(seen).first.wait_for(state="visible", timeout=1000)
    except PlaywrightTimeout:
        if page.locator(f"{_strip(root)} .ps-pop[data-pop='score'] [data-ps-action='{name}']").count():
            table_action(page, root, name)                   # a drawn table's column state: in the bar's pop-over
            return
        badge.wait_for(state="visible", timeout=30_000)      # the button is in the badge's pop-over
        badge.click()
    page.click(seen)

"""The card says what opening does on a store that has a clustering column (`leiden`): the colour half of fillFromDataset only fires there.

Design-0100-view-diff sections 2, 3 and 12.3: the live side is a capture (its colour is as captured), and a panel that follows a closed table follows the
settled id. Review of 6f03d71c, findings H1 and M1.
"""
import base64
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import numpy as np
import pytest
import zarr

from annzarro.tests.browser.test_escape_titles import _store, _strings, _port, ARRAY, N, REPO  # noqa: F401
from annzarro.tests.browser.test_escape_titles import browser  # noqa: F401
from annzarro.tests.browser.test_what_will_change import CARD, P1, UMAP, open_page, toast
from annzarro.tests.zarr_compat import new_array

STORE = {}
GRP = {"type": "obs", "key": "grp", "column": ""}
LEIDEN = {"type": "obs", "key": "leiden", "column": ""}
NONE = {"type": "none", "key": "", "column": ""}


def _with_leiden(path):
    _store(path)
    g = zarr.open_group(str(path), mode="r+")
    obs = g["obs"]
    cat = obs.create_group("leiden")
    cat.attrs.update({"ordered": False, "encoding-type": "categorical", "encoding-version": "0.2.0"})
    _strings(cat, "categories", ["0", "1", "2"])
    c = new_array(cat, "codes", shape=(N,), dtype="int8")
    c[:] = (np.arange(N) % 3).astype("int8")
    c.attrs.update(ARRAY)
    order = list(obs.attrs["column-order"]) + ["leiden"]
    obs.attrs.update({"column-order": order})
    zarr.consolidate_metadata(str(path))


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    data = tmp_path_factory.mktemp("data")
    _with_leiden(data / "leiden.zarr")
    home = tmp_path_factory.mktemp("home")
    STORE["path"] = str(data / "leiden.zarr")
    port = _port()
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1", PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1", "--port", str(port), "--data-dir", str(data),
                             "--no-browser", "--auth-disabled"], env=env, cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 120
    while proc.poll() is None and time.monotonic() < deadline:
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            break
        except OSError:
            try:
                proc.wait(0.2)   # the process itself is what is waited on: a poll, not a fixed pause
            except subprocess.TimeoutExpired:
                pass
    yield root
    proc.terminate()
    proc.wait(10)


def _link(root, view):
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(STORE['path'], safe='/')}#view={enc}"


def _view(tiles, panels):
    return {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in tiles],
                               "controlState": {i: True for i in tiles}, "panelConfigs": panels}}


def _plot(pid, **extra):
    return {"id": pid, "title": pid, "x": UMAP(0), "y": UMAP(1), "z": None, **extra}


CAPTURE = "async () => (await import('/static/js/session-manager.js')).SessionManager.captureView()"


def _settled(page):
    page.wait_for_load_state("networkidle")
    page.wait_for_function("() => /\\d/.test(document.getElementById('cell-count').textContent)", timeout=60000)


def _paste(page, text):
    page.click("#btn-open-link")
    page.wait_for_selector("#open-link-field", state="visible", timeout=10000)
    page.fill("#open-link-field", text)
    page.wait_for_function("() => !document.getElementById('open-link-open').disabled", timeout=60000)
    page.wait_for_selector(f"{CARD} .change-card, {CARD} .session-card-header", timeout=30000)
    # the card is drawn once more when the dataset's own fill arrives: no row says "chosen when it opens" after that
    page.wait_for_function("() => { const c = document.querySelector('#open-link-card'); return !!c && !c.textContent.includes('chosen when it opens'); }", timeout=30000)
    return page.locator(f"{CARD}").inner_text()


def _pick_colour_none(page, pid):
    page.evaluate("""(pid) => { const s = document.getElementById(`color-type-select-${pid}`); s.value = 'none';
                      s.dispatchEvent(new Event('change', { bubbles: true })); }""", pid)
    _settled(page)


def test_a_live_none_colour_against_a_link_that_writes_leiden_says_color_by_live_colour_none_against_a_link_that_writes_leiden(server, browser):
    page, seen = open_page(browser, _link(server, _view([P1], {P1: _plot(P1, color=GRP)})))
    try:
        _settled(page)
        _pick_colour_none(page, P1)
        before = page.evaluate(CAPTURE)["layout"]["panelConfigs"][P1]
        said = _paste(page, _link(server, _view([P1], {P1: _plot(P1, color=LEIDEN)})))
        page.click("#open-link-open")
        toast(page, "Link opened")
        _settled(page)
        after = page.evaluate(CAPTURE)["layout"]["panelConfigs"][P1]
        assert "Color by" in said and "Nothing on screen changes." not in said, f"colour {before.get('color')} -> {after.get('color')}; card: {said}"
    finally:
        page.close()


def test_a_live_none_colour_against_its_own_capture_says_nothing_changes_and_stays_none(server, browser):
    page, seen = open_page(browser, _link(server, _view([P1], {P1: _plot(P1, color=GRP)})))
    try:
        _settled(page)
        _pick_colour_none(page, P1)
        capture = page.evaluate(CAPTURE)
        before = capture["layout"]["panelConfigs"][P1]
        said = _paste(page, _link(server, capture))
        page.click("#open-link-open")
        toast(page, "Link opened")
        _settled(page)
        after = page.evaluate(CAPTURE)["layout"]["panelConfigs"][P1]
        assert before["color"]["type"] == after["color"]["type"] == "none", (before["color"], after["color"])
        assert "Color by" not in said and "Nothing on screen changes." in said, f"own capture: colour {before.get('color')} -> {after.get('color')}; card: {said}"
    finally:
        page.close()


GT = lambda tid, text: {"id": tid, "title": tid, "columns": [{"type": "var", "key": "_index", "column": ""}], "searchText": text}   # noqa: E731
GS, T1 = "gene-set-H", "gene-table-T1"


def test_a_gene_set_following_a_closed_table_says_it_follows_gene_set_follows_a_closed_table_only_through_the_settle(server, browser):
    page, seen = open_page(browser, _link(server, _view([GS], {GS: {"id": GS, "tableFilter": T1}, T1: GT(T1, "G1")})), ready=f".tile[data-tile-id='{GS}']")
    try:
        _settled(page)
        before = page.evaluate(CAPTURE)["layout"]["panelConfigs"]
        said = _paste(page, _link(server, _view([GS], {GS: {"id": GS}, T1: GT(T1, "")})))
        page.click("#open-link-open")
        toast(page, "Link opened")
        _settled(page)
        after = page.evaluate(CAPTURE)["layout"]["panelConfigs"]
        assert "Nothing on screen changes." not in said and "ollows" in said, f"the Gene Set follows {T1}, whose filter changes: {said}"
    finally:
        page.close()

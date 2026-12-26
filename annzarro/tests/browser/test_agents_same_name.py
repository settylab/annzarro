"""Two datasets that end in the same path, one in the data directory and one in an added folder: what is made for the one an agent was
given is never opened on the other, and nothing of the other is told to the agent. Against the real routes, with a page and an agent.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

import numpy as np
import pytest

from annzarro.server.agent import store
from annzarro.tests.browser.test_agents_levels import World, _agent_name, _open_panel, _set_level, browser  # noqa: F401  (a fixture)
from annzarro.tests.browser.test_agents_page import _free_port
from annzarro.tests.browser.test_agents_proposals import P1, REPO
from annzarro.tests.browser.test_agents_table_filter import FOLLOWS, IS_X, T
from annzarro.tests.browser.test_what_will_change import plot, view_of
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.server.test_categorical_codes import _categorical
from annzarro.tests.server.test_focus_rows import _array, _dataframe
from annzarro.tests.zarr_compat import open_group

GIVEN, OPEN = 200, 333      # the cells of the dataset the agent was given, and of the one the user has open
SHORT = "lab/x.zarr"        # both end in it; from the data directory it names the open one


def _store(path, cells):
    rng = np.random.default_rng(cells)
    root = open_group(str(path))
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    _array(root, "X", rng.random((cells, 3), dtype=np.float32))
    _array(root.create_group("obsm"), "X_umap", (rng.random((cells, 2)) * 2 - 1).astype(np.float32))
    _dataframe(root, "obs", [f"c{i}" for i in range(cells)], {"C": np.arange(cells).astype(np.float64)})
    _categorical(root["obs"], "A", np.arange(cells) % 2, ["x", "z"])
    root["obs"].attrs["column-order"] = ["C", "A"]
    _dataframe(root, "var", [f"g{i}" for i in range(3)], {"mean": np.zeros(3)})


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    yield from serve(tmp_path_factory)


def serve(tmp_path_factory, relative=None):
    """The server; ``relative``: what stands before the data directory's own name, for one started in the folder above it."""
    data, added, home = (tmp_path_factory.mktemp(name) for name in ("same-data", "same-added", "same-home"))
    os.chmod(home, 0o700)
    for folder, cells in ((data, OPEN), (added, GIVEN)):
        (folder / "lab").mkdir()
        _store(folder / SHORT, cells)
    site = tmp_path_factory.mktemp("same-site") / "site.yaml"
    site.write_text(f"server:\n  allowed_dirs: [{json.dumps(str(added))}]\nagent:\n  connections: true\n")
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_CONFIG=str(site), ANNZARRO_HEADLESS="1",
               PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    given, folder = (relative + data.name, str(data.parent)) if relative is not None else (str(data), REPO)
    port = _free_port()
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--auth-disabled", "--host", "127.0.0.1", "--port", str(port),
                             "--data-dir", given, "--no-browser"], env=env, cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 120
    try:
        while True:
            try:
                urllib.request.urlopen(root + "/api/v1/config", timeout=1)
                break
            except OSError:
                if proc.poll() is not None or time.monotonic() > deadline:
                    pytest.fail("server did not start")
        yield root, str(added / SHORT), str(data / SHORT), {"state_dir": str(home)}, False
    finally:
        proc.terminate()
        proc.wait(10)


def _world(server, browser, request, tmp_path):
    w = World(server, browser, _agent_name(request), tmp_path)
    if request.param == "everything":
        w.user("POST", f"/api/v1/agent/grants/{w.gid}/scope", {"see_view": True, "version": w.grant()["version"]})
        w.user("POST", f"/api/v1/agent/grants/{w.gid}/scope", {"dataset": w.a, "images": "on", "values": True, "version": w.grant()["version"]})
        assert w.grant()["see_view"] is True
    return w


@pytest.fixture(params=["cautious", "everything"])
def world(server, browser, request, tmp_path):  # noqa: F811
    """The agent has the added folder's dataset only: with the rights it starts with, or with all the user can give for it."""
    w = _world(server, browser, request, tmp_path)
    yield w
    w.close()


@pytest.fixture(params=["cautious", "everything"])
def turned(server, browser, request, tmp_path):  # noqa: F811
    """The other way round: the agent has the data directory's dataset only, and its grant holds the short name, as an earlier version kept it."""
    root, added, _, *rest = server
    w = _world((root, SHORT, added, *rest), browser, request, tmp_path)

    def shorten(data):
        grant = data["grants"][w.gid]
        grant.update(datasets=[SHORT], called={SHORT: SHORT}, scopes={SHORT: next(iter(grant["scopes"].values()))})
    store.update({"state_dir": w.state_dir}, shorten)
    assert w.grant()["datasets"] == [SHORT]
    yield w
    w.close()


def _size(page):
    """The plot's point size; None while the page is replacing the plot."""
    return page.evaluate(f"() => {{ const p = window.PanelManager.getPanel('{P1}'); return p ? p.getConfig().pointSize : null; }}")


def _told(world, proposed):
    """All the agent can ask about its proposal and the user's view, as one text."""
    told = {"proposal": world.status(proposed), "view": world.agent.tool("get_view")}
    print("TOLD", json.dumps(told))
    return told


def _is_report(response):
    return response.url.endswith("/result") and '"phase":"accepted"' in (response.request.post_data or "").replace(" ", "")


def _until_reported(page):
    """Until the page has told the server what it showed of the accepted proposal."""
    if not page.reports:
        page.wait_for_event("response", _is_report, timeout=45000)


def _nothing_of_the_open_one(world, proposed):
    told = _told(world, proposed)
    assert told["proposal"]["result"] is None and told["proposal"]["status"] == "pending", told["proposal"]
    assert str(OPEN) not in json.dumps({k: v for k, v in told["proposal"].items() if k in ("result", "why", "next")})
    view = told["view"].get("structuredContent") or {}
    assert view.get("view") is None and view.get("panels") is None, view


def _page(world, dataset, cells=OPEN):
    """A page with ``dataset`` open under that very name: a link's is looked up first, what the desktop app or a script opens is not."""
    page = world.page(world.a if dataset == world.a else world.b)
    page.reports = []
    page.on("response", lambda response: page.reports.append(response) if _is_report(response) else None)
    if dataset == SHORT:
        assert page.evaluate("(path) => window.annzarro.openDataset(path)", SHORT)["ok"]
    page.wait_for_function("(path) => { const d = window.annzarro.getDataset(); return d.status === 'open' && d.path === path; }", arg=dataset, timeout=45000)
    page.wait_for_function("(n) => document.getElementById('cell-count').textContent.includes(n)", arg=str(cells))
    return page


def _card(page, proposed):
    card = f".agents-proposal[data-proposal='{proposed['proposal']}']"
    _open_panel(page, "For you")
    page.wait_for_selector(card, timeout=45000)
    return card


SUBSET = {"where": [{"col": "A", "op": "in", "values": ["x"]}]}


@pytest.mark.parametrize("spelled", ["short", "whole"])
def test_a_proposal_is_not_opened_on_the_dataset_of_the_same_name(world, spelled):
    _offered_nowhere(world, _page(world, SHORT if spelled == "short" else world.b))


def test_a_grant_with_the_short_name_does_not_mean_the_dataset_of_the_same_name(turned):
    _offered_nowhere(turned, _page(turned, turned.b, GIVEN))


def _offered_nowhere(world, page):
    proposed = world.propose(9, subset=SUBSET)
    card = _card(page, proposed)
    page.wait_for_function("(c) => { const e = document.querySelector(c); return e.querySelector('.agents-proposal-elsewhere') || [...e.querySelectorAll('button')].some((b) => b.textContent === 'Accept' && !b.disabled); }",
                           arg=card, timeout=30000)
    offered = page.query_selector(f"{card} button:text-is('Preview')")
    if offered:         # what follows from it is said by the failure
        offered.click()
        page.wait_for_selector("#agents-preview-bar")
        page.click("#agents-preview-bar button:has-text('Keep')")
        page.wait_for_selector("#agents-preview-bar", state="detached")
        _until_reported(page)
    _nothing_of_the_open_one(world, proposed)
    assert offered is None and _size(page) == 3


#: a plot of the cells that meet a condition the agent wrote, by a table the proposal brings
CONDITION = {T: {"id": T, "title": "Cells", "columns": [{"type": "obs", "key": "A", "column": ""}], "searchBuilderConfig": {"logic": "AND", "criteria": [IS_X]}}}


@pytest.mark.parametrize("condition", [False, True], ids=["larger-points", "a-condition"])
def test_a_change_without_asking_leaves_the_dataset_of_the_same_name_alone(world, condition):
    page = _page(world, SHORT)
    _set_level(world, page, "change")
    panels = {P1: plot(P1, pointSize=9, autoPointSize=False, **(FOLLOWS if condition else {})), **(CONDITION if condition else {})}
    proposed = world.tool("propose_view", dataset=world.a, set={"view": view_of(panels)}, mode="replace", description="larger points", reason="to look")
    try:
        expect_stays(lambda: _size(page) == 3, "nothing changes on another dataset", page=page, seconds=10.0)
    except BaseException:         # what the agent is told then belongs to the failure (pytest.fail is no AssertionError)
        _until_reported(page)
        _told(world, proposed)
        raise
    _nothing_of_the_open_one(world, proposed)
    assert _size(page) == 3


def counted_with_values_only(world, dataset, proposed, cells):
    """Of a proposal with a condition an agent without Values hears that the condition was applied, and no count; with Values the count of `dataset`'s cells."""
    if not world.grant()["scopes"][dataset]["values"]:
        assert world.status(proposed)["result"]["subset"] == {"applied": True}
        world.user("POST", f"/api/v1/agent/grants/{world.gid}/scope", {"dataset": dataset, "values": True, "version": world.grant()["version"]})
    assert world.status(proposed)["result"]["subset"]["n_total"] == cells


def test_the_same_proposal_opens_on_its_own_dataset(world):
    """The way itself works: the page takes it where the given dataset is open, and the agent is told of that one."""
    page = _page(world, world.a, GIVEN)
    proposed = world.propose(9, subset=SUBSET)
    page.click(f"{_card(page, proposed)} button:text-is('Accept')", timeout=30000)
    page.wait_for_function(f"() => {{ const p = window.PanelManager.getPanel('{P1}'); return p && p.getConfig().pointSize === 9; }}", timeout=45000)
    _until_reported(page)
    told = _told(world, proposed)["proposal"]
    assert told["status"] == "accepted"
    counted_with_values_only(world, world.a, proposed, GIVEN)


def _everything_told(world, proposed):
    """All the agent can read after the user's answer, but for ids, hashes and the digits of times."""
    told = {"proposal": world.status(proposed), "wait": world.tool("wait_for_decision", proposal=proposed["proposal"]),
            "view": world.agent.tool("get_view"), "whoami": world.tool("whoami")}
    text = json.dumps(told, sort_keys=True).replace(proposed["proposal"], "ID").replace(proposed["sha256"], "HASH")
    return re.sub(r"\d{4}-\d\d-\d\dT[\d:.]+", "TIME", text)


def test_an_agent_cannot_tell_a_proposal_added_to_the_other_dataset_from_one_declined_there(world):
    """The user's press opens it on the dataset of the same name; the agent hears what it hears after Decline, also after a late report and Undo."""
    page = _page(world, SHORT)
    told = {}
    for button in ("Decline", "Accept on this dataset"):
        proposed = world.propose(9, subset=SUBSET)
        page.click(f"{_card(page, proposed)} button:text-is('{button}')", timeout=30000)
        if button != "Decline":
            page.wait_for_function(f"() => {{ const p = window.PanelManager.getPanel('{P1}'); return p && p.getConfig().pointSize === 9; }}", timeout=45000)
        deadline = time.monotonic() + 20
        while world.status(proposed)["status"] == "pending" and time.monotonic() < deadline:
            world.tool("wait_for_decision", proposal=proposed["proposal"])
        told[button] = _everything_told(world, proposed)
        print("TOLD", button, told[button])
    assert json.loads(told["Decline"])["proposal"]["status"] == "closed"
    assert told["Accept on this dataset"] == told["Decline"] and str(OPEN) not in told["Decline"] and not page.reports

    late = {"sha256": proposed["sha256"], "page": "0" * 16, "phase": "accepted", "subset": {"n": 167, "n_total": OPEN}, "dataset": SHORT}
    assert world.user("POST", f"/api/v1/agent/proposals/{proposed['proposal']}/result", late) == {"kept": False}
    page.click("#view-undo")
    page.wait_for_function(f"() => {{ const p = window.PanelManager.getPanel('{P1}'); return p && p.getConfig().pointSize === 3; }}", timeout=45000)
    assert _everything_told(world, proposed) == told["Decline"]

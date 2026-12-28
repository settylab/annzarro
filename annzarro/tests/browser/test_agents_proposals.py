"""Proposals in the page (M3 contract 5, 6, 7), against the agent routes mocked through `proposal_form` (agents_mock.py): the card and the
notice, Preview, Keep, Accept, Discard, Decline, Undo, and what a proposal's filter does to the user's own kept filter.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.agents_mock import OWNER_TOKEN, AgentMock, grant
from annzarro.tests.browser.test_agents_page import STORAGE_KEY
from annzarro.tests.browser.test_escape_titles import _store as _grp_store
from annzarro.tests.browser.test_view_diff_prediction import CAPTURED, PAIRS, SAME_OPENED, STYLES, link_of
from annzarro.tests.browser.test_what_will_change import link, paste, plot, table, view_of
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.server.test_categorical_codes import _categorical
from annzarro.tests.ui_helpers import dataset_path, open_dataset, start_open_dataset, wait_for_open
from annzarro.tests.server.test_focus_rows import _array, _dataframe
from annzarro.tests.zarr_compat import open_group

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
P1, P2, P3, T1 = "cell-plot-P1", "cell-plot-P2", "cell-plot-P3", "cell-table-T1"
N = 200


def _store(path):
    """`cluster` (x, z; no y), `C` (1 and 2), no B and no D: the dataset of filter-intent's case."""
    rng = np.random.default_rng(1)
    root = open_group(str(path))
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    _array(root, "X", rng.random((N, 3), dtype=np.float32))
    _array(root.create_group("obsm"), "X_umap", (rng.random((N, 2)) * 2 - 1).astype(np.float32))
    _dataframe(root, "obs", [f"c{i}" for i in range(N)], {"C": (np.arange(N) % 4 < 2).astype(np.float64), "grp": np.arange(N).astype(np.float64)})
    _categorical(root["obs"], "A", np.arange(N) % 2, ["x", "z"])
    root["obs"].attrs["column-order"] = ["C", "grp", "A"]
    _dataframe(root, "var", [f"g{i}" for i in range(3)], {"mean": np.zeros(3)})


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    data = tmp_path_factory.mktemp("proposals-data")
    _store(data / "a.zarr")
    _store(data / "b.zarr")
    _grp_store(data / "m.zarr")      # the prediction pairs' store (a `grp` category)
    home = tmp_path_factory.mktemp("proposals-home")
    os.chmod(home, 0o700)
    site = tmp_path_factory.mktemp("proposals-site") / "site.yaml"
    site.write_text("agent:\n  connections: true\n")
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_CONFIG=str(site), ANNZARRO_HEADLESS="1",
               PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    from annzarro.tests.browser.test_agents_page import _free_port
    port = _free_port()
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--auth-disabled", "--host", "127.0.0.1", "--port", str(port),
                             "--data-dir", str(data), "--no-browser"], env=env, cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 120
    while True:
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            break
        except OSError:
            if proc.poll() is not None or time.monotonic() > deadline:
                proc.kill()
                pytest.fail("server did not start")
    yield root, str(data / "a.zarr"), str(data / "b.zarr")
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


class Mock(AgentMock):
    """The contract's mock, which can also hold an accept back until the test lets it go."""
    held = None
    hold = False
    hold_end = "/accept"      # which request is held

    def handle(self, route):
        if self.hold and route.request.url.endswith(self.hold_end):
            self.held = route
            return
        super().handle(route)

    def release(self):
        self.hold = False
        super().handle(self.held)


def _mock(dataset):
    mock = Mock()
    mock.grants = [grant(datasets=[dataset])]
    return mock


def _doc(panels, **extra):
    return {"view": view_of(panels, **extra)}


ONE = {P1: plot(P1, pointSize=3, autoPointSize=False)}
CHANGED = {P1: plot(P1, pointSize=9, autoPointSize=False), P3: plot(P3)}


def _open(browser, server, mock, panels=ONE, dataset=None, **extra):
    root, a, _ = server
    ctx = browser.new_context(viewport={"width": 1500, "height": 1000})
    mock.install(ctx)
    ctx.add_init_script(f"if (!localStorage.getItem({json.dumps(STORAGE_KEY)})) localStorage.setItem({json.dumps(STORAGE_KEY)}, {json.dumps(OWNER_TOKEN)});")
    page = ctx.new_page()
    page.goto(link(root, dataset or a, panels, **extra))
    for pid in list(panels)[:1]:
        page.wait_for_selector(f".tile[data-tile-id='{pid}']", timeout=60000)
    page.wait_for_function("() => /\\d/.test(document.getElementById('cell-count').textContent)", timeout=60000)
    page.wait_for_selector("#btn-agents:not([hidden])", timeout=30000)
    return ctx, page


def _card(page, row, ready=True):
    if not page.query_selector("#agents-panel:not([hidden])"):
        page.click("#btn-agents")
    card = f".agents-proposal[data-proposal='{row['id']}']"
    page.wait_for_selector(card, timeout=30000)
    if ready:
        page.wait_for_selector(f"{card} button:has-text('Decline')")
        page.wait_for_function("(s) => [...document.querySelectorAll(s + ' button')].every((b) => !b.disabled)", arg=card, timeout=30000)
    return card


def _tiles(page):
    return page.evaluate("() => [...document.querySelectorAll('.tile-container .tile[data-tile-id]')].map((t) => t.dataset.tileId).sort()")


CONFIGS = "async () => (await import('/static/js/session-manager.js')).SessionManager.captureView().layout.panelConfigs"
INTENT = "() => { const k = Object.keys(sessionStorage).find((x) => x.startsWith('annzarro.subsetSize:')); return k ? sessionStorage.getItem(k) : null; }"
IDX = "() => (history.state || {}).azIdx || 0"
CELLS = "() => document.getElementById('cell-count').textContent"


def _results(mock):
    return [r["body"]["phase"] for r in mock.requests if r["path"].endswith("/result")]


def _wait(page, condition, what, timeout=30.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return
        page.evaluate("() => new Promise((r) => requestAnimationFrame(r))")      # lets the page and the route handlers run
    raise AssertionError(what)


#: false while a view is being opened or applied; else the page writes what it still has to write of the view on screen, and says so once that is done
WRITE_IT = """async () => { const { proposalHost } = await import('/static/js/app/proposal-host.js'), { viewOpening } = await import('/static/js/app/open-view.js'),
        { onUndecidedPreview } = await import('/static/js/app/preview-entry.js'), marked = () => !!(history.state || {}).azPreview;
    const idle = () => !viewOpening() && !proposalHost().busy();
    if (!idle()) return false;
    const at = proposalHost().position(), leaves = marked() && !onUndecidedPreview();      // the user's view on a discarded proposal's entry gets its own
    await proposalHost().written();
    if (idle() && proposalHost().position() !== at && !(leaves && !marked())) throw new Error(`an entry of its own was written: ${at}, now ${proposalHost().position()}`);
    return idle(); }"""


def _entry_written(page):
    """The entry of the view opened last has had its last write, which follows its load. A change made before that is part of the entry: it makes none of its
    own, and a Back has nothing to turn round. On a slow computer that is seconds after the view is on screen."""
    _wait(page, lambda: page.evaluate(WRITE_IT), "the entry of the view on screen is written", timeout=60.0)


# ------------------------------------------------------------------------------------------------------- the card and the notice (5)

def test_a_proposal_shows_a_card_and_one_notice_in_the_tab_of_its_dataset_and_takes_no_focus(server, browser):
    root, a, b = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    other_ctx, other = _open(browser, server, mock, dataset=b)
    page.focus("#btn-open-link")
    mock.propose(_doc(CHANGED), dataset=a, description="Look at <img src=x onerror=window.__pwned=1> the clusters.")
    page.wait_for_function("() => [...document.querySelectorAll('.notification-title')].some((e) => e.textContent.trim() === 'Agents')", timeout=40000)
    assert page.evaluate("() => document.activeElement.id") == "btn-open-link", "the notice takes no focus"
    assert page.query_selector("#agents-panel:not([hidden])") is None, "and opens no panel"
    said = page.inner_text("#agents-notices .notification-ask")
    assert "proposes a change to your view." in said and "Claude Code" in said and "img" not in said, "who and what, none of the agent's own words"
    assert page.locator("#agents-notices .notification-ask button:not(.notification-close)").all_inner_texts() == ["Show", "Later"]
    assert page.get_attribute("#btn-agents", "aria-label") == "Agents: 1 proposal is waiting"
    card = _card(page, mock.proposals[0])
    assert page.query_selector(f"{card} .agents-frame-block img") is None and "<img src=x" in page.inner_text(f"{card} .agents-frame-block")
    assert page.evaluate("() => window.__pwned") is None
    elsewhere = _card(other, mock.proposals[0], ready=False)
    assert "which is not open in this tab." in other.inner_text(elsewhere)
    assert other.eval_on_selector_all(f"{elsewhere} button", "(e) => e.map((b) => b.textContent)") == ["Open a.zarr and accept", "Accept on this dataset", "Decline"]
    other.click(".agents-panel-head .btn-close")
    # the panel was open there for the card: what stood in it is not told again
    expect_stays(lambda: other.query_selector(".notification-ask") is None, "a tab whose panel showed the card is not told", page=other, seconds=3.0)
    ctx.close()
    other_ctx.close()


def test_what_will_change_on_the_card_is_what_the_link_card_says_of_the_same_document(server, browser):
    root, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    paste(page, link(root, a, CHANGED))
    linked = page.inner_text("#open-link-card .change-card")
    page.click("#open-link-cancel")
    page.wait_for_selector("#open-link-modal.show", state="hidden")
    row = mock.propose(_doc(CHANGED), dataset=a, findings=[{"level": "warning", "code": "w", "message": "A warning.", "value": "<b>x</b>"}])
    card = _card(page, row)
    assert page.inner_text(f"{card} .change-card") == linked
    assert page.query_selector(f"{card} .agents-frame-block .agents-proposal-findings") is None, "findings stand outside the agent's frame"
    assert "A warning. “<b>x</b>”" in page.inner_text(f"{card} .agents-proposal-findings")
    new = page.locator(f"{card} .change-card li[data-status='new']")
    assert new.count() == 1 and new.locator("i").count() == 1, "one list, with the icon of the panel's type in it"
    assert page.locator(f"{card} [data-panel-id]").count() == page.locator(f"{card} .change-card [data-panel-id]").count(), "and no second one"
    ctx.close()


def test_a_document_that_does_not_match_its_hash_and_a_page_without_sha256_apply_nothing(server, browser):
    _, a, _ = server
    mock = _mock(a)
    row = mock.propose(_doc(CHANGED), dataset=a)
    row["text"] = row["text"].replace('"pointSize":9', '"pointSize":8')
    ctx, page = _open(browser, server, mock)
    card = _card(page, row, ready=False)
    page.wait_for_function("(s) => document.querySelector(s + ' .agents-proposal-problem').textContent.includes('did not arrive intact')", arg=card)
    assert page.eval_on_selector_all(f"{card} button:disabled", "(e) => e.map((b) => b.textContent)") == ["Preview", "Accept"]
    assert page.query_selector(f"{card} .change-card") is None
    ctx.close()
    mock = _mock(a)
    row = mock.propose(_doc(CHANGED), dataset=a)
    root = server[0]
    ctx = browser.new_context()
    mock.install(ctx)
    ctx.add_init_script(f"localStorage.setItem({json.dumps(STORAGE_KEY)}, {json.dumps(OWNER_TOKEN)}); Object.defineProperty(Crypto.prototype, 'subtle', {{ get: () => undefined }});")
    page = ctx.new_page()
    page.goto(link(root, a, ONE))
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)
    card = _card(page, row, ready=False)
    page.wait_for_function("(s) => document.querySelector(s + ' .agents-proposal-problem').textContent.includes('Open AnnZarro over HTTPS')", arg=card)
    assert page.eval_on_selector_all(f"{card} button:disabled", "(e) => e.length") == 2
    ctx.close()


@pytest.mark.parametrize("width,height", [(1440, 900), (1000, 700), (600, 800)])
def test_the_notice_covers_nothing_the_user_acts_on(server, browser, width, height):
    """Real pointer clicks (Playwright refuses one another element would take) while the notice of two proposals is up."""
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    page.set_viewport_size({"width": width, "height": height})
    row = mock.propose(_doc(CHANGED), dataset=a)
    mock.propose(_doc({P2: plot(P2)}), dataset=a, gid="g2", agent="Other")
    page.wait_for_function("() => document.querySelector('#agents-notices')?.textContent.includes('Also waiting: 1 proposal.')", timeout=40000)
    assert page.locator("#agents-notices .notification-ask").count() == 1, "one notice, whatever waits"
    page.click("#btn-agents", timeout=5000)
    card = _card(page, row)
    page.click(".agents-panel-head .btn-close", timeout=5000)
    page.wait_for_selector("#agents-panel", state="hidden")
    expect_stays(lambda: page.query_selector("#agents-notices .notification-ask") is None, "what stood in the open panel is not told again", page=page, seconds=2.0)
    page.click("#btn-agents", timeout=5000)
    page.click(f"{card} button:has-text('Preview')", timeout=5000)
    page.wait_for_selector("#agents-preview-bar")
    page.click("#agents-preview-bar button:has-text('Discard')", timeout=5000)
    page.wait_for_selector("#agents-preview-bar", state="detached")
    ctx.close()


# ------------------------------------------------------------------------------------------------ preview, keep, discard, accept (6)

def test_preview_outlines_what_changes_keep_accepts_once_and_undo_returns_the_view_before(server, browser):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock, panels={**ONE, T1: table(T1)})
    page.wait_for_selector(f".tile[data-tile-id='{T1}']")
    before, at, look = page.evaluate(CAPTURED), page.evaluate(IDX), page.evaluate(STYLES)
    row = mock.propose(_doc({**CHANGED, T1: table(T1)}), dataset=a)
    card = _card(page, row)
    page.click(f"{card} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']")
    assert page.query_selector("#agents-panel:not([hidden])") is None, "Preview closes the panel"
    assert page.evaluate(IDX) == at + 1, "one history entry"
    assert page.eval_on_selector_all(".tile.agents-proposed", "(e) => e.map((t) => t.dataset.tileId).sort()") == [P1, P3]
    _wait(page, lambda: _results(mock) == ["preview"], "the page sends the preview result")
    assert not mock.count("POST", "accept")
    page.click("#agents-preview-bar button:has-text('Keep')")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    assert page.query_selector(".tile.agents-proposed") is None
    assert [r["body"]["sha256"] for r in mock.count("POST", "accept")] == [row["sha256"]]
    _wait(page, lambda: _results(mock) == ["preview", "accepted"], "the accepted result follows")
    assert page.evaluate(IDX) == at + 1, "Keep writes no second entry"
    assert mock.proposals[0]["status"] == "accepted"
    page.click("#view-undo")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']", state="detached")
    page.wait_for_function("(want) => ((history.state || {}).azIdx || 0) === want", arg=at)
    _wait(page, lambda: page.evaluate(CONFIGS)[P1].get("pointSize") == before[P1].get("pointSize"), "the plot is as before")
    after = page.evaluate(CONFIGS)
    differs = page.evaluate(SAME_OPENED, {"before": before, "after": {i: after.get(i, {}) for i in before}, "looks": {"before": look, "after": page.evaluate(STYLES)}})
    assert not any(differs.values()), f"Undo shows the view before, panel for panel: {differs}"
    # what is on screen: the added plot stays listed, closed, in Current panels, as after any undone step (app/history-apply.js closes, never removes)
    assert _tiles(page) == sorted(before)
    ctx.close()


def test_discard_after_the_users_own_changes_returns_to_the_view_before_and_leaves_the_card(server, browser):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    at = page.evaluate(IDX)
    row = mock.propose(_doc(CHANGED), dataset=a)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']")
    _entry_written(page)
    for pid in (P3, P1):
        entry = page.evaluate(IDX)
        page.click(f".tile[data-tile-id='{pid}'] .tile-close")
        page.wait_for_selector(f".tile[data-tile-id='{pid}']", state="detached")
        page.wait_for_function("(n) => history.state.azIdx > n", arg=entry)      # the close is an entry of its own
    _own_filter(page)                                                       # a third change, of the cells
    assert page.evaluate(IDX) > at + 3
    page.click("#agents-preview-bar button:has-text('Discard')")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    page.wait_for_function("(want) => ((history.state || {}).azIdx || 0) === want", arg=at)
    page.wait_for_selector(f".tile[data-tile-id='{P1}']")
    assert _tiles(page) == [P1]
    _wait(page, lambda: "discarded" in _results(mock), "discarded is told")
    assert mock.proposals[0]["status"] == "pending" and not mock.count("POST", "decline")
    _card(page, row)
    ctx.close()


def test_a_preview_and_its_discard_leave_the_unlisted_closed_panels_of_the_users_view(server, browser):
    """A closed panel of a type not known here is kept as configuration (utils/closed-restore.js): the proposal's own goes with the preview."""
    _, a, _ = server
    mine, theirs = ({i: {"id": i, "title": i, "n": n}} for i, n in (("widget-thing-9", 1), ("gadget-thing-1", 2)))

    def with_closed(panels, closed):
        layout = view_of(panels)["layout"]
        return {"layout": {**layout, "panelConfigs": {**panels, **closed}}}

    def unlisted():
        return {i: c for i, c in page.evaluate(CONFIGS).items() if i.split("-")[0] in ("widget", "gadget")}
    mock = _mock(a)
    ctx, page = _open(browser, server, mock, **with_closed(ONE, mine))
    assert unlisted() == mine
    row = mock.propose(_doc(CHANGED, **with_closed(CHANGED, theirs)), dataset=a)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']")
    assert unlisted() == theirs, "the view on screen is the proposal's"
    page.click("#agents-preview-bar button:has-text('Discard')")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']", state="detached")
    _wait(page, lambda: unlisted() == mine, "the view before has its own again, and none of the proposal's")
    ctx.close()


def test_accept_from_the_card_asks_the_server_first_and_a_409_touches_nothing(server, browser):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    at = page.evaluate(IDX)
    row = mock.propose(_doc(CHANGED), dataset=a)
    card = _card(page, row)
    mock.hold = True
    page.click(f"{card} button:has-text('Accept')")
    _wait(page, lambda: mock.held is not None, "the accept is sent")
    expect_stays(lambda: _tiles(page) == [P1] and page.evaluate(IDX) == at, "nothing moves until the answer comes", page=page, seconds=2.0)
    mock.release()
    page.wait_for_selector(f".tile[data-tile-id='{P3}']")
    assert page.evaluate(IDX) == at + 1
    second = mock.propose(_doc({P2: plot(P2)}), dataset=a)
    card = _card(page, second)
    mock.end(second["id"], "declined")
    page.click(f"{card} button:has-text('Accept')")
    expect_stays(lambda: _tiles(page) == [P1, P3], "a 409 leaves the screen as it is", page=page, seconds=2.0)
    ctx.close()


@pytest.mark.parametrize("own", [False, True], ids=["none", "its-own"])
def test_a_view_sent_back_without_the_names_kept_for_another_dataset_keeps_them(server, browser, own):
    """The agent is not shown them, so its view lacks them, or has some of its own making; the card names no change for it."""
    _, a, _ = server
    kept = {"here": "a.zarr#1", "kept": {"other.zarr#2": {"groups": [{"name": "x", "label": "B cells", "key": ["c:x"]}]}}}
    group = {"id": "cell-grouping-G1", "title": "Types", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "A"}}]}
    mock = _mock(a)
    ctx, page = _open(browser, server, mock, {**ONE, group["id"]: {**group, "namesOf": kept}})
    held = "(id) => window.PanelManager.getPanel(id).getConfig().namesOf"
    before = page.evaluate(held, group["id"])
    assert "B cells" in json.dumps(before["kept"])
    sent = {**group, "namesOf": {"here": "a.zarr#1", "kept": {"MADE UP#2": {"groups": [{"name": "x", "label": "MADE UP", "key": ["c:x"]}]}}}} if own else group
    row = mock.propose(_doc({**CHANGED, group["id"]: sent}), dataset=a)
    card = _card(page, row)
    assert "Unchanged: Types" in page.inner_text(card)
    page.click(f"{card} button:has-text('Accept')")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']")
    assert page.evaluate(held, group["id"])["kept"] == before["kept"]
    expect_stays(lambda: "MADE UP" not in page.inner_text("body"), "nothing of the agent's own text may come, so there is no event to wait for", page=page, seconds=1)
    ctx.close()


def test_a_withdrawal_back_and_reload_end_a_preview_and_only_one_runs_at_a_time(server, browser):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    row = mock.propose(_doc(CHANGED), dataset=a)
    other = mock.propose(_doc({P2: plot(P2)}), dataset=a, gid="g2", agent="Other")
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.click("#btn-agents")
    card = _card(page, other, ready=False)
    page.wait_for_selector(f"{card} .change-card")
    assert page.eval_on_selector_all(f"{card} button:disabled", "(e) => e.map((b) => b.textContent)") == ["Preview", "Accept"]
    mock.end(row["id"], "withdrawn", "The agent withdrew it.")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']", state="detached")
    withdrawn = "The agent withdrew this proposal, so the preview was closed."
    _wait(page, lambda: withdrawn in page.inner_text("#notification-container"), "the notice comes after the view before is back")
    page.click(f"{_card(page, other)} button:has-text('Preview')")
    page.wait_for_selector(f".tile[data-tile-id='{P2}']")
    page.wait_for_selector("#agents-preview-bar")      # before it, Back overtakes an opening proposal, which the agent is not told
    page.go_back()
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _wait(page, lambda: _results(mock).count("discarded") == 1, "Back says discarded")
    assert mock.proposals[1]["status"] == "pending"
    page.click(f"{_card(page, other)} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.reload()
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)      # as a Discard: the view from before the preview
    _wait(page, lambda: _tiles(page) == [P1], "the reload lands on the view from before")
    assert page.query_selector("#agents-preview-bar") is None
    page.click(f"{_card(page, other)} button:has-text('Accept')")
    _wait(page, lambda: mock.proposals[1]["status"] == "accepted", "accepted after the reload")
    _wait(page, lambda: _tiles(page) == [P2], "and then opened: the server is asked first")
    ctx.close()


def test_an_add_proposal_has_no_preview_and_its_panels_arrive_closed(server, browser):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    at = page.evaluate(IDX)
    row = mock.propose(_doc({P2: plot(P2), T1: table(T1)}, subset={"n": 10, "seed": 0}), dataset=a, mode="add",
                       findings=[{"level": "note", "code": "subset_ignored_in_add", "message": "An add proposal does not change the cells shown."}])
    card = _card(page, row)
    assert "Adds 2 panels to Current panels, closed. Nothing on screen changes." in page.inner_text(card)
    assert "does not change the cells shown" in page.inner_text(card)
    assert page.eval_on_selector_all(f"{card} button", "(e) => e.map((b) => b.textContent)") [-2:] == ["Add", "Decline"]
    cells, kept = page.evaluate(CELLS), page.evaluate(INTENT)
    page.click(f"{card} button:has-text('Add')")
    _wait(page, lambda: _results(mock) == ["accepted"], "the add is accepted and told")
    assert _tiles(page) == [P1] and page.evaluate(CELLS) == cells and page.evaluate(IDX) == at
    assert page.evaluate("() => window.PanelManager.getAllPanels().length") == 3
    assert page.evaluate(INTENT) == kept
    ctx.close()


def test_declining_the_previewed_proposal_discards_the_preview_first(server, browser):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    row = mock.propose(_doc(CHANGED), dataset=a)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.click("#btn-agents")
    page.click(f"{_card(page, row, ready=False)} button:has-text('Decline')")
    page.wait_for_selector(f".agents-proposal", state="detached")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']", state="detached")
    assert mock.proposals[0]["status"] == "declined"
    ctx.close()


def test_a_proposal_of_30_tiles_arrives_with_its_panels_closed_and_the_links_sentence(server, browser):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    many = {f"cell-table-M{i}": table(f"cell-table-M{i}") for i in range(30)}
    row = mock.propose(_doc(many), dataset=a)
    card = _card(page, row)
    sentence = "It has 30 panels, so they are listed closed; reopen the ones you want."
    assert sentence in page.inner_text(card)
    page.click(f"{card} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    assert sentence in page.inner_text("#agents-preview-bar")
    assert _tiles(page) == []
    ctx.close()


# ---------------------------------------------------------------------------------------------------------------- the filter (7.4)

MINE = {"where": [{"col": "A", "op": "in", "values": ["x", "y"]}, {"col": "B", "op": ">", "value": 1}]}
THEIRS = [{"col": "A", "op": "in", "values": ["x"]}, {"col": "C", "op": "==", "value": 1}, {"col": "D", "op": "==", "value": 2}]


def _seed_intent(page, intent=MINE):
    page.evaluate("""async (intent) => {
        const c = await import('/static/js/utils/subset-carry.js');
        c.saveSubsetIntent(window.sessionStorage, window.location.origin, 'local', intent);
    }""", intent)


def _where(page):
    raw = page.evaluate(INTENT)
    return {c["col"]: c for c in (json.loads(raw) or {}).get("where", [])} if raw else {}


def _own_filter(page):
    """The user's own Apply in the dialog: `A in {z}`."""
    from annzarro.tests.browser.subset_menu_helpers import tick_levels
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible")
    if not page.is_checked("#subset-enabled"):
        page.check("#subset-enabled")
    for _ in range(page.locator("#subset-conditions .subset-condition").count()):
        page.locator("#subset-conditions .subset-condition").first.locator(".subset-remove").first.click()
    page.click("#subset-add-condition")
    page.locator("#subset-conditions .subset-condition").first.locator(".subset-col").select_option("A")
    tick_levels(page, 0, on=["z"])
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
    at = page.evaluate(IDX)
    page.click("#subset-apply")
    page.wait_for_function("(n) => history.state.azIdx > n", arg=at, timeout=30000)
    _wait(page, lambda: _where(page).get("A", {}).get("values") == ["z"], "the user's own filter is kept")


def _start_filter_case(server, browser):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    _seed_intent(page)
    row = mock.propose(_doc(ONE, subset={"n": None, "seed": 0, "where": THEIRS}), dataset=a)
    return ctx, page, mock, row


def _back_to(page, at):
    page.evaluate("(n) => history.go(n - ((history.state || {}).azIdx || 0))", at)      # the tab's first entry has no azIdx
    page.wait_for_function("(n) => ((history.state || {}).azIdx || 0) === n", arg=at)


def _intent_stays(page, want, why):
    expect_stays(lambda: page.evaluate(INTENT) == want, f"{why}: nothing is written, so there is no event to wait for", page=page, seconds=3.0)


def test_the_filter_of_a_proposal_writes_nothing_at_preview_merges_at_keep_and_undo_puts_it_back(server, browser):
    ctx, page, mock, row = _start_filter_case(server, browser)
    kept, cells, at = page.evaluate(INTENT), page.evaluate(CELLS), page.evaluate(IDX)
    card = _card(page, row)
    page.wait_for_selector(f"{card} .change-card li:has-text('Kept for other datasets')", state="attached")      # in the card's second drawing
    said = page.locator(f"{card} .change-card").text_content()
    assert "replaced by this view's filter" not in said, "a proposal keeps what this dataset lacks"
    page.click(f"{card} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    assert "No column 'D' here." in page.inner_text("#agents-preview-bar")
    _wait(page, lambda: page.evaluate(CELLS).startswith("50"), "the proposal's 50 cells")      # not "another text": it is "-" while the cells load
    assert page.evaluate(INTENT) == kept, "a preview writes no intent"
    page.click("#agents-preview-bar button:has-text('Discard')")
    page.wait_for_function("(want) => document.getElementById('cell-count').textContent === want", arg=cells, timeout=30000)
    _intent_stays(page, kept, "Discard")
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.click("#agents-preview-bar button:has-text('Keep')")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _wait(page, lambda: "C" in _where(page), "Keep writes the merged intent")
    merged = _where(page)
    assert sorted(merged) == ["A", "B", "C"] and sorted(merged["A"]["values"]) == ["x", "y"], merged
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible")
    page.wait_for_function("() => document.querySelector('#subset-conditions').parentElement.textContent.includes('Not in this dataset')")
    dialog = page.locator("#subset-conditions").locator("..").text_content()
    assert "y" in dialog.split("Not in this dataset", 1)[1] and "B" in dialog and "D >" not in dialog and "D ==" not in dialog, dialog
    page.keyboard.press("Escape")
    at_kept = page.evaluate(IDX)
    _back_to(page, at_kept - 1)
    _wait(page, lambda: page.evaluate(INTENT) == kept, "Undo restores the intent byte for byte")
    _back_to(page, at_kept)
    _wait(page, lambda: _where(page) == merged, "Redo gives the merged one")
    ctx.close()


def test_history_around_a_previews_entry_leaves_no_intent_of_the_agents(server, browser):
    ctx, page, mock, row = _start_filter_case(server, browser)
    kept = page.evaluate(INTENT)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    preview_at = page.evaluate(IDX)
    _own_filter(page)
    assert page.evaluate(IDX) > preview_at
    _back_to(page, preview_at)
    _wait(page, lambda: page.evaluate(INTENT) == kept, "Undo back to the preview gives the user's intent again")
    page.click("#agents-preview-bar button:has-text('Discard')")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _intent_stays(page, kept, "Discard from there")
    ctx.close()


def test_after_keep_the_users_own_later_filter_and_undo_give_the_merged_intent_at_the_proposals_entry(server, browser):
    ctx, page, mock, row = _start_filter_case(server, browser)
    page.click(f"{_card(page, row)} button:has-text('Accept')")
    _wait(page, lambda: "C" in _where(page), "Accept writes the merged intent")
    merged, proposal_at = _where(page), page.evaluate(IDX)
    _own_filter(page)
    mine, mine_at = _where(page), page.evaluate(IDX)
    _back_to(page, proposal_at)
    _wait(page, lambda: _where(page) == merged, "B and y are still there")
    _back_to(page, mine_at)
    _wait(page, lambda: _where(page).get("A", {}).get("values") == ["z"], f"the user's own again: {mine}")
    ctx.close()


def test_a_proposal_that_says_nothing_of_cells_or_asks_for_all_of_them_leaves_the_intent_alone(server, browser):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    _seed_intent(page)
    kept = page.evaluate(INTENT)
    for extra in ({}, {"subset": None}):
        row = mock.propose(_doc(CHANGED, **extra), dataset=a, gid=f"g{len(mock.proposals)}")
        page.click(f"{_card(page, row)} button:has-text('Accept')")
        _wait(page, lambda: _results(mock).count("accepted") == len(mock.proposals), "accepted")
        assert page.evaluate(INTENT) == kept, extra
    ctx.close()


def test_a_locked_page_shows_nothing_of_a_proposal_and_asks_for_none(server, browser):
    root, a, _ = server
    mock = _mock(a)
    mock.owner = False
    row = mock.propose(_doc(CHANGED), dataset=a)
    ctx = browser.new_context()
    mock.install(ctx)
    page = ctx.new_page()
    page.goto(link(root, a, ONE))
    page.wait_for_selector("#btn-agents:not([hidden])", timeout=30000)
    expect_stays(lambda: page.query_selector(".agents-proposal, .notification-ask, #agents-preview-bar") is None
                 and not [r for r in mock.requests if r["path"].startswith("proposals")],
                 "a locked page is told nothing, so there is no event to wait for", page=page, seconds=3.0)
    assert row["status"] == "pending"
    ctx.close()


# ---------------------------------------------------------------------------- the card's prediction, on the proposal path (6.4)

OF_AN_AGENT = [*PAIRS, ("own look: a font size of the user's, incoming names no look", {P1: plot(P1, fontSize=18)}, ([P1], {P1: plot(P1)}), "changed")]


@pytest.mark.parametrize("name,live,incoming,says", OF_AN_AGENT, ids=[p[0].split(":")[0] for p in OF_AN_AGENT])
def test_the_card_predicts_what_accepting_the_proposal_does(server, browser, name, live, incoming, says):
    root = server[0]
    store = os.path.join(os.path.dirname(server[1]), "m.zarr")
    open_ids, panels = incoming
    mock = _mock(store)
    ctx = browser.new_context(viewport={"width": 1500, "height": 1000})
    mock.install(ctx)
    ctx.add_init_script(f"if (!localStorage.getItem({json.dumps(STORAGE_KEY)})) localStorage.setItem({json.dumps(STORAGE_KEY)}, {json.dumps(OWNER_TOKEN)});")
    page = ctx.new_page()
    page.goto(link(root, store, live) if live is not None else link_of(root, store, [P1], {}))
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)
    page.wait_for_load_state("networkidle")
    before, look = page.evaluate(CAPTURED), page.evaluate(STYLES)
    document = {"view": {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in open_ids],
                                            "controlState": {i: True for i in open_ids}, "panelConfigs": panels}}}
    row = mock.propose(document, dataset=store)
    card = _card(page, row)
    page.wait_for_function("(s) => { const c = document.querySelector(s + ' .change-card'); return !!c && !c.textContent.includes('chosen when it opens'); }",
                           arg=card, timeout=30000)
    block = page.locator(f"{card} .change-card")
    said = "changed" if block.locator(f"li[data-status='changed'][data-panel-id='{P1}']").count() else "unchanged"
    assert said == says, f"{name}: the card says {said}: {block.text_content()}"
    text = block.text_content()
    page.click(f"{card} button:has-text('Accept')")
    _wait(page, lambda: _results(mock) == ["accepted"], "accepted and drawn")
    page.wait_for_load_state("networkidle")
    after = page.evaluate(CAPTURED)
    differs = page.evaluate(SAME_OPENED, {"before": before, "after": {P1: after.get(P1, {})}, "looks": {"before": look, "after": page.evaluate(STYLES)}})[P1]
    if says == "unchanged":
        assert not differs, f"{name}: called Unchanged, but accepting changed {differs}: {before.get(P1)} -> {after.get(P1)}"
    elif "chosen when it opens" not in text:
        assert differs, f"{name}: called Changed, but accepting left it equal"
    ctx.close()


# ------------------------------------------------------------------- an undecided proposal is never the user's view or filter (review)

def _sharing(dataset):
    mock = Mock()
    mock.grants = [grant(datasets=[dataset], see_view=True)]
    return mock


def _never_uploaded(page, mock, pid, why, seconds=8.0):
    expect_stays(lambda: not [v for v in mock.views if pid in json.dumps(v)], why, page=page, seconds=seconds)


def _previewing(server, browser, earlier=False):
    """A preview on screen. `earlier`: the user changed their view first, so Back from the view before the preview stays in the app."""
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock)
    _wait(page, lambda: len(mock.views) > 0, "the user's own view is uploaded first (the tick is on)")
    if earlier:
        page.click(f".tile[data-tile-id='{P1}'] .tile-close")
        page.wait_for_function(f"() => ({IDX})() === 1", timeout=20000)
    row = mock.propose(_doc(CHANGED), dataset=a)
    page.evaluate("""() => { window.__previewAddresses = [];
        for (const name of ['pushState', 'replaceState']) {
            const real = history[name];
            history[name] = function (state, ...rest) { real.call(this, state, ...rest); if (state && state.azPreview) window.__previewAddresses.push(location.hash); };
        } }""")
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']")
    return ctx, page, mock, row


def test_a_preview_is_not_uploaded_as_the_users_view_and_keep_is(server, browser):
    ctx, page, mock, _ = _previewing(server, browser)
    _never_uploaded(page, mock, P3, "a previewed proposal is not the user's view: no PUT view holds it")
    page.click("#agents-preview-bar button:has-text('Keep')")
    _wait(page, lambda: [v for v in mock.views if P3 in json.dumps(v)], "once kept it is the user's view and is uploaded", timeout=40)
    ctx.close()


def test_forward_after_discard_or_back_never_shows_the_proposal_without_its_bar(server, browser):
    ctx, page, mock, row = _previewing(server, browser)
    at = page.evaluate(IDX) - 1
    page.click("#agents-preview-bar button:has-text('Discard')")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']", state="detached")
    for step in ("go_forward", "redo"):
        page.go_forward() if step == "go_forward" else page.keyboard.press("Control+Shift+Z")
        expect_stays(lambda: _tiles(page) == [P1], f"{step}: a discarded preview's entry is no step into the proposal", page=page, seconds=4.0)
        assert page.evaluate(IDX) == at
    _never_uploaded(page, mock, P3, "nothing of the discarded proposal is uploaded")
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.go_back()
    page.wait_for_selector("#agents-preview-bar", state="detached")
    page.go_forward()
    expect_stays(lambda: _tiles(page) == [P1], "Forward after leaving by Back shows the view before", page=page, seconds=4.0)
    ctx.close()


def test_a_reload_during_a_preview_lands_on_the_view_before_and_writes_no_intent(server, browser):
    ctx, page, mock, row = _start_filter_case(server, browser)
    kept, cells, at = page.evaluate(INTENT), page.evaluate(CELLS), page.evaluate(IDX)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    _own_filter(page)                       # a change of the user's on top of the preview goes with it
    mine = page.evaluate(INTENT)
    page.reload()
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)
    page.wait_for_function("(want) => document.getElementById('cell-count').textContent === want", arg=cells, timeout=60000)
    _intent_stays(page, mine, "the reload itself")
    assert page.evaluate(IDX) == at and page.query_selector("#agents-preview-bar") is None
    assert kept != mine
    page.reload()
    page.wait_for_function("(want) => document.getElementById('cell-count').textContent === want", arg=cells, timeout=60000)
    ctx.close()


def test_a_reload_right_after_preview_leaves_the_intent_byte_for_byte(server, browser):
    ctx, page, mock, row = _start_filter_case(server, browser)
    kept, cells = page.evaluate(INTENT), page.evaluate(CELLS)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.wait_for_function("(before) => document.getElementById('cell-count').textContent !== before", arg=cells)
    page.reload()
    page.wait_for_function("(want) => document.getElementById('cell-count').textContent === want", arg=cells, timeout=60000)
    _intent_stays(page, kept, "the reload")
    ctx.close()


def test_accept_proposal_refuses_a_proposal_for_another_dataset(server, browser):
    _, a, b = server
    mock = _mock(a)
    mock.grants = [grant(datasets=[a, b])]
    ctx, page = _open(browser, server, mock, dataset=b)
    at = page.evaluate(IDX)
    for mode in ("replace", "add"):
        row = mock.propose(_doc(CHANGED), dataset=a, mode=mode, gid=f"g-{mode}")
        _card(page, row, ready=False)
        out = page.evaluate("async (row) => (await import('/static/js/agents/proposal-apply.js')).acceptProposal(row)",
                            {k: row[k] for k in ("id", "sha256", "mode", "agent", "dataset", "panels")})
        assert out == {"status": "other_dataset"}, out
        assert row["status"] == "pending" and not mock.count("POST", "accept")
        assert page.evaluate(IDX) == at and _tiles(page) == [P1]
        assert page.evaluate("() => window.PanelManager.getAllPanels().length") == 1
    ctx.close()


def test_a_proposal_for_a_dataset_of_the_same_name_is_for_another_dataset(server, browser):
    """The open path ends in the name the proposal is for, and the server says that it is another dataset."""
    _, a, _ = server
    mock = _mock(a)
    mock.other_files.add("a.zarr")
    mock.dataset_names["a.zarr"] = "one/a.zarr"
    ctx, page = _open(browser, server, mock)
    row = mock.propose(_doc(CHANGED), dataset="a.zarr")
    card = _card(page, row, ready=False)
    assert "For one/a.zarr, which is not open in this tab." in page.inner_text(card), "named as the rest of the panel names it"
    assert page.eval_on_selector_all(f"{card} button", "(e) => e.map((b) => b.textContent)") == ["Open one/a.zarr and accept", "Accept on this dataset", "Decline"]
    expect_stays(lambda: page.query_selector(".notification-ask") is None, "the panel showed it", page=page, seconds=3.0)
    assert not mock.count("POST", "accept") and not _results(mock) and _tiles(page) == [P1]
    ctx.close()


def test_a_page_that_judged_by_an_older_answer_is_told_by_the_server(server, browser):
    """The folder changed after the last answer: the server looks once more at Accept, and the user reads why nothing opened."""
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    row = mock.propose(_doc(CHANGED), dataset=a)
    card = _card(page, row)
    mock.other_files.add(a)
    page.click(f"{card} button:has-text('Accept')")
    page.wait_for_function("() => document.getElementById('notification-container').textContent.includes('The open dataset changed, so nothing was done. Choose again on the card.')", timeout=15000)
    assert row["status"] == "pending" and _tiles(page) == [P1] and not _results(mock)
    ctx.close()


def test_nothing_of_a_dataset_opened_after_accept_is_sent_with_the_result(server, browser):
    """The page reads its panels once they are drawn. Another dataset opened by then is not the one the agent asked about."""
    _, a, b = server
    mock = _mock(a)
    mock.grants = [grant(datasets=[a])]
    ctx, page = _open(browser, server, mock)
    row = mock.propose(_doc(CHANGED), dataset=a)
    card = _card(page, row)
    page.evaluate("""() => { const real = window.annzarroHeadless;
        window.annzarroHeadless = { ...real, settled: () => { window.__asked = true; return new Promise((done) => { window.__drawn = done; }); } }; }""")
    page.click(f"{card} button:has-text('Accept')")
    page.wait_for_function("() => window.__asked", timeout=30000)
    open_dataset(page, b)
    page.evaluate("() => window.__drawn()")
    _wait(page, lambda: _results(mock) == ["accepted"], "the agent is told that it was accepted")
    sent = mock.count("POST", "result")[0]["body"]
    assert sent["panels"] is None and sent["dataset"] == a, sent
    ctx.close()


# ------------------------------------------------------------------- a control that does nothing is disabled; a failed accept is said

def _redo(page):
    return page.get_attribute("#view-redo", "aria-disabled")


def _redo_becomes(page, value):
    page.wait_for_function("(v) => document.getElementById('view-redo').getAttribute('aria-disabled') === v", arg=value, timeout=15000)


def test_redo_is_disabled_when_only_a_discarded_preview_is_ahead(server, browser):
    ctx, page, mock, row = _previewing(server, browser)
    page.click("#agents-preview-bar button:has-text('Discard')")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']", state="detached")
    _redo_becomes(page, "true")
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.go_back()                                                  # left by Back: the same
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _redo_becomes(page, "true")
    page.reload()
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)
    _redo_becomes(page, "true")
    at = page.evaluate(IDX)
    page.click(f".tile[data-tile-id='{P1}'] .tile-close")          # the user's own change takes the preview's place
    page.wait_for_function("(n) => history.state.azIdx > n", arg=at)
    page.click("#view-undo")
    page.wait_for_selector(f".tile[data-tile-id='{P1}']")
    _redo_becomes(page, "false")
    ctx.close()


# ------------------------------------------------------------------- a reload, or a step, at the worst moment of a preview

#: a draw that has not finished: the page's restore marker stands, as it does while the proposal's panels are still being drawn
DRAWING = "() => window.sessionManager.beginRestore('test')"
#: the browser's loss of the entry's state in a reload that is already under way
LOST = """async () => { const { ownNavigation } = await import('/static/js/utils/own-navigation.js');
    ownNavigation(() => history.replaceState(null, ''));
    history.replaceState = history.pushState = () => {};      // the state is lost in the new page: no write of the old one finds it gone
    location.reload(); }"""
MARK = "() => sessionStorage.getItem('annzarro.previewOpen')"
OPENED = "async () => { await window.annzarro.ready; return window.annzarro.getDataset().status; }"


def _reloaded(page, trigger=None):
    """Reload, and wait until the new page's start-up is over: what it opened by itself is on screen by then. Returns the dataset's status."""
    page.evaluate("() => { window.beforeTheReload = true; }")
    page.reload() if trigger is None else page.evaluate(trigger)
    page.wait_for_function("() => !window.beforeTheReload && window.annzarro && window.annzarro.ready", timeout=60000)
    return page.evaluate(OPENED)


def _drawing_then(way, page, at):
    page.evaluate(DRAWING)
    if way == "Back":
        page.go_back()
    elif way == "Discard":
        page.click("#agents-preview-bar button:has-text('Discard')")
    if way != "none":
        page.wait_for_function(f"(at) => ({IDX})() === at", arg=at)


@pytest.mark.parametrize("way", ["Back", "Discard", "none"])
def test_a_reload_while_the_proposal_is_still_drawn_opens_the_view_before(server, browser, way):
    """The marker of the proposal's draw said "did not finish" of the view before it, so the reloaded page opened nothing, for good."""
    ctx, page, _, _ = _previewing(server, browser)
    _drawing_then(way, page, page.evaluate(IDX) - 1)
    assert _reloaded(page) == "open", "the view from before the preview opens by itself"
    assert _tiles(page) == [P1] and page.query_selector("#agents-preview-bar") is None
    assert page.evaluate(IDX) == 0
    ctx.close()


def test_a_reload_while_undo_is_applied_opens_the_view_undo_returns_to(server, browser):
    """The same without any agent: Undo of the user's own change, reloaded before the panels are drawn again."""
    _, a, _ = server
    ctx, page = _open(browser, server, _mock(a))
    page.click(f".tile[data-tile-id='{P1}'] .tile-close")
    page.wait_for_function(f"() => ({IDX})() === 1", timeout=20000)
    page.evaluate(DRAWING)
    page.evaluate("() => history.back()")
    page.wait_for_function(f"() => ({IDX})() === 0")
    assert _reloaded(page) == "open", "the view Undo returned to opens by itself"
    assert _tiles(page) == [P1]
    ctx.close()


def test_a_tab_that_ends_without_leaving_during_a_step_back_is_still_held_back(server, browser):
    """A tab that crashes removes nothing: the marker of the step stands, and the view is not drawn by itself again."""
    ctx, page, _, _ = _previewing(server, browser)
    page.evaluate("""() => { const remove = Storage.prototype.removeItem;
        Storage.prototype.removeItem = function (key) { if (key !== 'annzarro_restoring') remove.call(this, key); }; }""")
    _drawing_then("Back", page, page.evaluate(IDX) - 1)
    page.wait_for_function("() => !!localStorage.getItem('annzarro_restoring')")
    assert _reloaded(page) != "open"
    ctx.close()


def test_a_reload_that_loses_the_history_state_still_leaves_the_preview(server, browser):
    """The browser starts the new page without the entry's state when the page writes its address while the reload is already under way."""
    ctx, page, _, _ = _previewing(server, browser)
    at = page.evaluate(IDX) - 1
    assert _reloaded(page, LOST) == "open"
    assert _tiles(page) == [P1] and page.query_selector("#agents-preview-bar") is None, "the undecided proposal is not the user's view"
    assert page.evaluate(IDX) == at
    ctx.close()


def test_a_link_put_in_the_address_during_a_preview_opens(server, browser):
    """Its entry has no state either, and it is the user's: the page does not step out of it."""
    root, a, _ = server
    ctx, page, _, _ = _previewing(server, browser)
    fragment = link(root, a, {P2: plot(P2)}).split("#", 1)[1]
    assert _reloaded(page, f"() => {{ location.hash = {json.dumps(fragment)}; }}") == "open"
    assert _tiles(page) == [P2]
    ctx.close()


def test_a_state_lost_again_before_the_step_out_has_landed_still_leaves_the_preview(server, browser):
    """The reloaded page is reloaded in its turn just as it steps out, and the state is lost once more."""
    ctx, page, _, _ = _previewing(server, browser)
    page.add_init_script("""if (sessionStorage.getItem('test-lose') === '1') history.go = () => {
        sessionStorage.setItem('test-lose', 'done'); history.replaceState(null, ''); location.reload(); };""")
    page.evaluate("() => sessionStorage.setItem('test-lose', '1')")
    page.evaluate("() => { window.beforeTheReload = true; }")
    page.evaluate(LOST)
    page.wait_for_function("() => sessionStorage.getItem('test-lose') === 'done' && !window.beforeTheReload && window.annzarro && window.annzarro.ready"
                           " && !Object.hasOwn(history, 'go')", timeout=60000)
    assert page.evaluate(OPENED) == "open"
    assert _tiles(page) == [P1] and page.query_selector("#agents-preview-bar") is None, "the undecided proposal is not the user's view"
    assert page.evaluate(MARK) is None, "the step out has landed: the mark is over"
    ctx.close()


def test_a_copy_of_the_app_in_a_frame_of_the_tab_leaves_the_mark_of_the_preview(server, browser):
    """Such a frame has the tab's session storage. (The drawing frame has one of its own: test_agent_stage.py.)"""
    ctx, page, _, _ = _previewing(server, browser)
    page.evaluate("""async () => { const html = await (await fetch('/')).text(); const f = document.createElement('iframe'); f.id = 'copy';
        f.srcdoc = html.replace('<head>', `<head><base href="${location.origin}/">`); document.body.append(f); }""")
    page.wait_for_function("() => { const w = document.getElementById('copy').contentWindow; return !!(w && w.annzarro && w.annzarro.ready); }", timeout=60000)
    page.evaluate("async () => { await document.getElementById('copy').contentWindow.annzarro.ready; }")
    assert page.evaluate(MARK) is not None, "the frame's start took the mark away"
    page.evaluate("() => document.getElementById('copy').remove()")
    assert _reloaded(page, LOST) == "open"
    assert _tiles(page) == [P1] and page.query_selector("#agents-preview-bar") is None
    ctx.close()


def test_another_address_without_a_state_is_not_taken_for_the_preview(server, browser):
    """The address check alone: no popstate came that would have cleared the mark."""
    root, a, _ = server
    ctx, page, _, _ = _previewing(server, browser)
    other = link(root, a, {P2: plot(P2)})
    assert page.evaluate(MARK) is not None
    to_other = """async () => { const { ownNavigation } = await import('/static/js/utils/own-navigation.js');
        ownNavigation(() => history.replaceState(null, '', %s)); location.reload(); }""" % json.dumps(other)
    assert _reloaded(page, to_other) == "open"
    assert _tiles(page) == [P2]
    ctx.close()


def test_an_earlier_address_of_the_preview_put_in_the_address_opens(server, browser):
    """The user put it there: the new entry clears the mark (popstate), though the address is one the preview had."""
    ctx, page, _, _ = _previewing(server, browser)
    # the entry is written once more when the panel has closed and the plots have their new size
    page.wait_for_function("() => location.hash !== window.__previewAddresses[0] && JSON.parse(sessionStorage.getItem('annzarro.previewOpen')).links.length > 1", timeout=20000)
    first = page.evaluate("() => window.__previewAddresses[0]")
    assert _reloaded(page, f"() => {{ location.hash = {json.dumps(first)}; }}") == "open"
    assert _tiles(page) == [P1, P3]
    ctx.close()


def test_the_previews_address_visited_anew_is_a_link_and_opens(server, browser):
    """No reload: the user came to it, so it is not stepped out of, though the tab still holds the mark."""
    ctx, page, _, _ = _previewing(server, browser)
    address = page.evaluate("() => location.href")
    page.goto("about:blank")
    page.add_init_script("history.go = (by) => { window.steppedBy = by; };")      # said, not taken: the step would leave the app
    page.goto(address)
    page.wait_for_function("() => window.annzarro && window.annzarro.ready", timeout=60000)
    assert page.evaluate(OPENED) == "open"
    assert page.evaluate("() => window.steppedBy === undefined"), "the page stepped out of a link of the user's"
    assert _tiles(page) == [P1, P3]
    ctx.close()


BREAK = """() => { window.whole = {};
    for (const k of ['applyLayoutStep', 'restoreLayout', 'replacePanel']) {
        window.whole[k] = window.PanelManager[k]; window.PanelManager[k] = async () => { throw new Error('test'); }; } }"""
MEND = "() => Object.assign(window.PanelManager, window.whole)"
SETTLED = "async () => (await import('/static/js/app/preview-entry.js')).viewSettled()"
STUCK = "#agents-preview-bar:has-text('could not be shown again')"


def _stuck(server, browser, way="Back"):
    """The proposal still on screen because the view before it did not load, with its bar."""
    ctx, page, mock, _ = _previewing(server, browser)
    page.evaluate(BREAK)
    page.go_back() if way == "Back" else _discard(page)
    page.wait_for_function(f"() => ({IDX})() === 0 && document.body.textContent.includes('View not restored')", timeout=20000)
    assert P3 in _tiles(page), "the case: the proposal's panels are still there"
    assert page.query_selector(STUCK), "the proposal is on screen without its bar"
    return ctx, page, mock


@pytest.mark.parametrize("way", ["Back", "Discard"])
def test_a_view_before_that_does_not_load_leaves_the_bar_with_a_discard_that_works(server, browser, way):
    ctx, page, mock = _stuck(server, browser, way)
    since = len(mock.views)
    assert page.evaluate(SETTLED) is False, "what is on screen is not the user's view"
    assert [b.inner_text() for b in page.query_selector_all("#agents-preview-bar button")] == ["Discard"]
    expect_stays(lambda: not _open_in_uploads(mock, P3, since), "the proposal is not uploaded as the user's view", page=page, seconds=7.0)
    _discard(page)      # still broken: the same again, not the bar gone
    page.wait_for_selector(f"{STUCK} button:has-text('Discard'):not([disabled])")      # the bar stays meanwhile, its buttons off
    assert page.evaluate(SETTLED) is False
    page.evaluate(MEND)
    _discard(page)
    page.wait_for_selector(f".tile[data-tile-id='{P3}']", state="detached")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    page.wait_for_function(SETTLED)
    assert _tiles(page) == [P1]
    ctx.close()


#: the view the page would save, its share link's view, and all the browser has stored
EVERYWHERE = """async () => { const { SessionManager } = await import('/static/js/session-manager.js'); const deep = await import('/static/js/utils/deeplink.js');
    await SessionManager.saveToLocalStorage();
    const shared = deep.parseDeepLinkLocation(new URL(await window.annzarro.viewUrl(), location.href));
    return { saved: JSON.stringify(SessionManager.captureView()), shared: JSON.stringify(await deep.decodeViewPayload(shared.payload)),
        stored: JSON.stringify([{ ...localStorage }, { ...sessionStorage }]) }; }"""


def _leave(page, way):
    """Discard, or Back until the preview's entry is behind."""
    if way == "Discard":
        _discard(page)
    else:
        page.go_back()
    page.wait_for_selector("#agents-preview-bar", state="detached")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']", state="detached")
    _wait(page, lambda: page.evaluate(SETTLED), "the view before is back")


@pytest.mark.parametrize("way", ["Back", "Discard"])
def test_nothing_of_a_proposal_stays_after_discard_or_back(server, browser, way):
    ctx, page, mock, _ = _previewing(server, browser)
    at = page.evaluate(IDX) - 1
    _leave(page, way)
    left = page.evaluate(EVERYWHERE)
    assert [where for where, text in left.items() if P1 not in text] == [], "the case: each holds the user's own view"
    assert [where for where, text in left.items() if P3 in text] == []
    assert (page.evaluate(IDX), _tiles(page)) == (at, [P1])
    ctx.close()


@pytest.mark.parametrize("way", ["Back", "Discard"])
def test_a_panel_of_the_user_stays_whatever_a_left_proposal_did_with_it(server, browser, way):
    """P1 is changed by the proposal, P2 closed by it, P4 closed by the user before and opened by it; one more is made during the preview."""
    _, a, _ = server
    P4 = "cell-plot-P4"
    mock = _mock(a)
    ctx, page = _open(browser, server, mock, panels={**ONE, P2: plot(P2, pointSize=4, autoPointSize=False), P4: plot(P4, pointSize=5, autoPointSize=False)})
    page.click(f".tile[data-tile-id='{P4}'] .tile-close")
    _wait(page, lambda: _tiles(page) == [P1, P2], "the user closed one")
    page.wait_for_function(f"() => ({IDX})() === 1", timeout=20000)
    proposed = {**CHANGED, P4: plot(P4, pointSize=8, autoPointSize=False)}
    page.click(f"{_card(page, mock.propose(_doc(proposed), dataset=a))} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar button:has-text('Keep'):not([disabled])", timeout=60000)
    _wait(page, lambda: _tiles(page) == sorted([P1, P3, P4]), "the proposal's view")
    page.evaluate("(id) => { window.PanelManager.registerClosedPanel('cell-plot', { id, title: 'Mine' }); }", "cell-plot-mine")
    _leave(page, way)
    _wait(page, lambda: _tiles(page) == [P1, P2], "the user's own view is back")
    held = page.evaluate(CONFIGS)
    assert sorted(held) == sorted([P1, P2, P4, "cell-plot-mine"])
    assert [held[i]["pointSize"] for i in (P1, P2, P4)] == [3, 4, 5]
    ctx.close()


#: the next view's panels are there and draw, but it counts as opened only when `window.drawn()` is called
SLOW_DRAW = """() => { const real = window.PanelManager.restoreLayout; window.PanelManager.restoreLayout = async (...args) => {
    window.PanelManager.restoreLayout = real; await real.apply(window.PanelManager, args); await new Promise((r) => { window.drawn = r; }); }; }"""


@pytest.mark.parametrize("way", ["Back", "Discard"])
@pytest.mark.parametrize("early", [True, False], ids=["before its panels are there", "while they draw"])
def test_a_panel_made_while_a_proposal_opens_stays_after_discard_or_back(server, browser, early, way):
    """One new, and (before the proposal's are there) one brought back under the very id that the proposal gives to a panel of its own."""
    _, a, _ = server
    P4 = "cell-plot-P4"
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    card = _card(page, mock.propose(_doc({**CHANGED, P4: plot(P4)}, subset=FEWER), dataset=a))
    waiting = []
    if early:
        page.route("**/api/v1/data/subset**", lambda route: waiting.append(route))
    else:
        page.evaluate(SLOW_DRAW)
    page.click(f"{card} button:has-text('Preview')")
    _wait(page, lambda: waiting or page.evaluate("() => !!window.drawn"), "the case: the proposal is opening")
    assert (P3 in page.evaluate(CONFIGS)) is not early
    assert not page.query_selector("#agents-preview-bar")
    made = page.evaluate("""(ids) => ids.map((id) => window.PanelManager.registerClosedPanel('cell-plot', { ...(id ? { id } : {}), title: id || 'New' }).getId())""",
                         [None, P4] if early else [None])
    if early:
        for route in waiting:
            route.continue_()
        page.unroute("**/api/v1/data/subset**")
    else:
        page.evaluate("() => window.drawn()")
    page.wait_for_selector("#agents-preview-bar button:has-text('Keep'):not([disabled])", timeout=60000)
    _wait(page, lambda: P3 in _tiles(page), "the proposal's view")
    _leave(page, way)
    assert sorted(page.evaluate(CONFIGS)) == sorted([P1, *made])
    ctx.close()


def test_the_panels_of_a_flat_list_go_too_though_the_document_gives_them_no_id(server, browser):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    flat = {k: v for k, v in plot(P3).items() if k != "id"}
    card = _card(page, mock.propose({"view": {"v": 1, "panels": [{"type": "cell_plot", "title": "Flat", "config": flat}]}}, dataset=a))
    page.click(f"{card} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar button:has-text('Keep'):not([disabled])", timeout=60000)
    assert len(_tiles(page)) == 1 and _tiles(page) != [P1], "the proposal's view"
    _discard(page)
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED), "the view before is back")
    assert list(page.evaluate(CONFIGS)) == [P1]
    ctx.close()


def test_back_while_a_proposal_still_opens_leaves_nothing_of_it(server, browser):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    card = _card(page, mock.propose(_doc(CHANGED), dataset=a))
    page.evaluate(SLOW_DRAW)
    page.click(f"{card} button:has-text('Preview')")
    _wait(page, lambda: page.evaluate("() => !!window.drawn") and P3 in _tiles(page), "the case: the proposal's panels are there")
    assert not page.query_selector("#agents-preview-bar")
    page.go_back()
    page.evaluate("() => window.drawn()")
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED), "the user's own view is back")
    _wait(page, lambda: list(page.evaluate(CONFIGS)) == [P1], "and nothing of the proposal")
    assert not page.query_selector("#agents-preview-bar")
    ctx.close()


def test_a_later_step_that_lands_ends_a_preview_whose_view_before_did_not_load(server, browser):
    """Forward: the proposal's entry is stepped back out of, and the view before it is applied once more."""
    ctx, page, _ = _stuck(server, browser)
    page.evaluate(MEND)
    page.go_forward()
    page.wait_for_selector("#agents-preview-bar", state="detached")
    page.wait_for_function(SETTLED)
    assert _tiles(page) == [P1]
    ctx.close()


def test_a_dataset_switch_ends_a_preview_whose_view_before_did_not_load(server, browser):
    _, _, b = server
    ctx, page, _ = _stuck(server, browser)
    page.evaluate(MEND)
    start_open_dataset(page, b)
    wait_for_open(page, b)
    page.wait_for_selector("#agents-preview-bar", state="detached")
    page.wait_for_function(SETTLED)
    ctx.close()


def test_the_bar_stays_after_back_until_the_proposal_is_off_the_screen(server, browser):
    ctx, page, _, _ = _previewing(server, browser)
    page.evaluate("""(pid) => {
        window.seen = [];
        const look = () => {
            const bar = document.getElementById('agents-preview-bar');
            window.seen.push({ proposal: !!document.querySelector(`.tile[data-tile-id='${pid}']`), bar: !!bar,
                off: !!bar && [...bar.querySelectorAll('button')].every((b) => b.disabled) });
        };
        new MutationObserver(look).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled'] });
    }""", P3)
    page.go_back()
    page.wait_for_selector(f".tile[data-tile-id='{P3}']", state="detached")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    seen = page.evaluate("() => window.seen")
    assert not [s for s in seen if s["proposal"] and not s["bar"]], "the proposal was on screen without its bar"
    assert [s for s in seen if s["proposal"] and s["off"]], "its buttons are off while the view goes back"
    ctx.close()


def test_redo_after_undoing_a_kept_preview_is_enabled(server, browser):
    ctx, page, mock, _ = _previewing(server, browser)
    page.click("#agents-preview-bar button:has-text('Keep')")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    page.click("#view-undo")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']", state="detached")
    _redo_becomes(page, "false")
    page.click("#view-redo")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']")
    ctx.close()


def test_an_accept_the_server_refuses_says_so(server, browser):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    row = mock.propose(_doc(CHANGED), dataset=a)
    card = _card(page, row)
    mock.hold = True
    page.click(f"{card} button:has-text('Accept')")
    _wait(page, lambda: mock.held is not None, "the accept is sent")
    mock.end(row["id"], "declined")
    mock.release()
    page.wait_for_function("() => document.getElementById('notification-container').textContent.includes('Not accepted: the proposal was declined.')", timeout=15000)
    assert _tiles(page) == [P1]
    ctx.close()


def test_an_accepted_proposal_that_could_not_open_is_said_to_the_user_and_the_agent(server, browser):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    row = mock.propose(_doc(CHANGED), dataset=a)
    card = _card(page, row)
    page.evaluate("async () => { (await import('/static/js/app/proposal-host.js')).proposalHost().open = async () => ({ status: 'cancelled' }); }")
    page.click(f"{card} button:has-text('Accept')")
    _wait(page, lambda: _results(mock) == ["accepted"], "the agent is told")
    sent = mock.count("POST", "result")[0]["body"]["panels"]
    assert sorted(sent) == [P1, P3] and {r["state"] for r in sent.values()} == {"error"}, sent
    page.wait_for_function("() => document.getElementById('notification-container').textContent.includes('accepted but not opened')", timeout=15000)
    ctx.close()


# ------------------------------------------------------- no transition of a preview lets the proposal's view out (review round 2)

def _open_in_uploads(mock, pid, since=0):
    """The uploads that hold `pid` as an open panel (a closed one says nothing of the screen)."""
    return [v for v in mock.views[since:] if pid in json.dumps(((v.get("view") or {}).get("layout") or {}).get("hierarchy"))]


def _discard(page):
    page.click("#agents-preview-bar button:has-text('Discard')")


def _lands(page, at):
    page.wait_for_function("(n) => ((history.state || {}).azIdx || 0) === n", arg=at, timeout=20000)


def _step(page, by, lands):
    """Back or Forward as the user presses it, and the position the page ends on."""
    page.evaluate("""(by) => new Promise((done) => { window.addEventListener('popstate', () => setTimeout(done, 500), { once: true }); history.go(by); })""", by)
    _lands(page, lands)


TRANSITIONS = {
    "Back while previewing": lambda page, at, mock: page.go_back(),
    "Undo while previewing": lambda page, at, mock: page.click("#view-undo"),
    "reload while previewing": lambda page, at, mock: page.reload(),
    "Back then Forward at once": lambda page, at, mock: (page.go_back(), page.go_forward()),
    "Forward as Discard lands": lambda page, at, mock: (_discard(page), _lands(page, at), page.evaluate("() => history.forward()")),
    "Back as Discard lands": lambda page, at, mock: (_discard(page), _lands(page, at), page.evaluate("() => history.back()")),
    "reload as Discard lands": lambda page, at, mock: (_discard(page), page.reload()),
    "Discard at once after the user's own change": lambda page, at, mock: (page.click(f".tile[data-tile-id='{P1}'] .tile-close"), _discard(page)),
    "Discard, Undo, Redo": lambda page, at, mock: (_discard(page), _lands(page, at), page.keyboard.press("Control+z"),
                                                   page.keyboard.press("Control+Shift+Z")),
    # each step is waited for: Forward is stepped back out of, so the position returns to where it was
    "Discard, Forward, Back, Forward": lambda page, at, mock: (_discard(page), _lands(page, at), _step(page, 1, at), _step(page, -1, at - 1),
                                                               _step(page, 1, at)),
}


@pytest.mark.parametrize("name", list(TRANSITIONS))
def test_no_transition_uploads_the_proposals_view(server, browser, name):
    ctx, page, mock, row = _previewing(server, browser, earlier=True)
    at, since = page.evaluate(IDX) - 1, len(mock.views)
    assert at == 1
    assert not _open_in_uploads(mock, P3)
    TRANSITIONS[name](page, at, mock)
    expect_stays(lambda: not _open_in_uploads(mock, P3, since), f"{name}: nothing undecided is uploaded", page=page, seconds=7.0)
    _wait(page, lambda: page.query_selector("#agents-preview-bar") is not None or P3 not in _tiles(page), f"{name}: the proposal is never on screen without its bar")
    assert page.url.startswith(server[0]), "still in the app"
    assert row["status"] == "pending"
    ctx.close()


def test_back_while_keep_is_on_its_way_uploads_nothing_undecided(server, browser):
    ctx, page, mock, row = _previewing(server, browser)
    since = len(mock.views)
    mock.hold = True
    page.click("#agents-preview-bar button:has-text('Keep')")
    _wait(page, lambda: mock.held is not None, "the accept is sent")
    page.go_back()
    expect_stays(lambda: not _open_in_uploads(mock, P3, since), "Back before the answer: nothing undecided is uploaded", page=page, seconds=5.0)
    mock.release()
    _wait(page, lambda: row["status"] == "accepted", "kept")
    ctx.close()


def test_forward_past_the_users_own_change_on_top_of_a_discarded_preview_stays_out(server, browser):
    ctx, page, mock, row = _start_filter_case(server, browser)
    at = page.evaluate(IDX)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    _own_filter(page)
    top = page.evaluate(IDX)
    _discard(page)
    _lands(page, at)
    page.evaluate("(n) => history.go(n)", top - at)
    expect_stays(lambda: page.query_selector("#agents-preview-bar button:not([disabled])") is None, "the discarded preview stays discarded", page=page, seconds=4.0)
    _wait(page, lambda: page.evaluate(IDX) == at and page.query_selector("#agents-preview-bar") is None, f"stepped back out to {at}, and the bar goes with the proposal")
    ctx.close()


def test_an_accept_answered_after_a_dataset_switch_is_said_and_sent_as_not_opened(server, browser):
    _, a, b = server
    mock = _mock(a)
    mock.grants = [grant(datasets=[a, b])]
    ctx, page = _open(browser, server, mock)
    row = mock.propose(_doc(CHANGED), dataset=a)
    card = _card(page, row)
    mock.hold = True
    page.click(f"{card} button:has-text('Accept')")
    _wait(page, lambda: mock.held is not None, "the accept is sent")
    open_dataset(page, b)
    mock.release()
    _wait(page, lambda: _results(mock) == ["accepted"], "the agent is told")
    sent = mock.count("POST", "result")[0]["body"]["panels"]
    assert sorted(sent) == [P1, P3] and {r["state"] for r in sent.values()} == {"error"}, sent
    page.wait_for_function("() => document.getElementById('notification-container').textContent.includes('accepted but not opened')", timeout=15000)
    assert P3 not in _tiles(page)
    ctx.close()


def test_a_dataset_switch_during_a_preview_is_a_discard(server, browser):
    _, a, b = server
    mock = _sharing(a)
    mock.grants = [grant(datasets=[a, b], see_view=True)]
    ctx, page = _open(browser, server, mock)
    _seed_intent(page)
    _wait(page, lambda: len(mock.views) > 0, "the user's own view is uploaded first")
    row = mock.propose(_doc(CHANGED, subset={"n": None, "seed": 0, "where": THEIRS}), dataset=a)
    kept, since = page.evaluate(INTENT), len(mock.views)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']")
    open_dataset(page, b)
    _wait(page, lambda: page.query_selector("#agents-preview-bar") is None and _tiles(page) == [P1], "the new dataset opens with the layout from before")
    expect_stays(lambda: _tiles(page) == [P1] and not _open_in_uploads(mock, P3, since), "nothing of the preview becomes the user's", page=page, seconds=6.0)
    assert page.evaluate(INTENT) == kept, "no filter of the preview's is the user's"
    _wait(page, lambda: _results(mock)[-1:] == ["discarded"], "the agent is told")
    assert row["status"] == "pending"
    ctx.close()


# ------------------------------------------------------------------- a switch and a server that does not answer (review round 3 lows)

def _no_preview_on(page, mock, since):
    expect_stays(lambda: page.query_selector("#agents-preview-bar") is None and _tiles(page) == [P1] and not _open_in_uploads(mock, P3, since),
                 "nothing of the proposal is on the new dataset", page=page, seconds=5.0)


def test_a_switch_does_not_wait_for_a_keep_the_server_has_not_answered(server, browser):
    _, a, b = server
    mock = _sharing(a)
    mock.grants = [grant(datasets=[a, b], see_view=True)]
    ctx, page = _open(browser, server, mock)
    row = mock.propose(_doc(CHANGED), dataset=a)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    mock.hold = True
    page.click("#agents-preview-bar button:has-text('Keep')")
    _wait(page, lambda: mock.held is not None, "the accept is sent")
    since = len(mock.views)
    start_open_dataset(page, b)
    _wait(page, lambda: dataset_path(page) == b, "the switch goes on although the server has not answered the Keep", timeout=20)
    wait_for_open(page, b)
    _no_preview_on(page, mock, since)
    mock.release()
    _wait(page, lambda: _results(mock)[-1:] == ["accepted"], "the agent is told")
    sent = mock.count("POST", "result")[-1]["body"]["panels"]
    assert {r["state"] for r in sent.values()} == {"error"}, sent
    page.wait_for_function("() => document.getElementById('notification-container').textContent.includes('accepted but not opened')", timeout=15000)
    _no_preview_on(page, mock, since)
    ctx.close()


def test_a_switch_while_a_preview_is_still_loading_waits_for_it_or_gives_it_up(server, browser):
    """The card's Preview has its document by then; what is still loading is stood for by a document the server does not send."""
    _, a, b = server
    ctx, page = _open(browser, server, _mock(a))
    got = page.evaluate("""async ([a, b]) => {
        const apply = await import('/static/js/agents/proposal-apply.js');
        const entry = await import('/static/js/app/preview-entry.js');
        const text = JSON.stringify({ view: {} });
        const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
        const sha256 = [...new Uint8Array(bytes)].map((x) => x.toString(16).padStart(2, '0')).join('');
        let answer = null;
        let opened = 0;
        const host = { dataset: () => a, steps: () => 0, recorded: () => true, notify() {}, keptWhere: () => undefined, open: async () => { opened += 1; return { status: 'cancelled' }; } };
        const proposals = apply.createProposals({ api: { proposal: () => new Promise((done) => { answer = done; }) }, page: 'x', host: () => host,
            closePanel() {}, changed() {} });
        const preview = proposals.preview({ id: 'f'.repeat(32), sha256, dataset: a, is_open: true, held_against: a });
        const leaving = entry.leaveForSwitch(b);
        if (!leaving) return { waits: false };
        const from = performance.now();
        await leaving;
        const waited = performance.now() - from;
        answer({ document: text });             // late: nothing of it may open
        await preview;
        return { waits: true, waited, opened, previewing: proposals.previewing(), bar: !!document.getElementById('agents-preview-bar') };
    }""", [a, b])
    assert got["waits"], "a preview still loading is one a switch has to take back"
    assert 4000 < got["waited"] < 9000, got
    assert got["opened"] == 0 and got["previewing"] is None and not got["bar"], got
    ctx.close()


# ------------------------------------------------------------------------- the user's last session, cells and closed panels after a preview

#: the autosave's tick, then the layout of every session stored: the page's own save, which `lastSessions()` leaves out, and the last sessions
SAVED = """async () => { const manager = window.sessionManager; await manager.saveToLocalStorage();
    const own = Object.keys(localStorage).filter((k) => k.startsWith('annzarro_autosave')).map((k) => JSON.parse(localStorage.getItem(k)));
    return [...own, ...manager.lastSessions().map((s) => s.session)].map((d) => d.view).filter(Boolean).map((v) => v.layout); }"""
#: the view before the preview fails, but only after longer than a Discard waits for it (5 s)
FAIL_LATE = """() => { for (const k of ['applyLayoutStep', 'restoreLayout', 'replacePanel'])
    window.PanelManager[k] = async () => { await new Promise((r) => setTimeout(r, 7000)); throw new Error('test'); }; }"""
#: Discard is pressed `ms` after the bar appears
SOON = """(ms) => new MutationObserver((_, me) => { const press = () => [...document.querySelectorAll('#agents-preview-bar button')].find((b) => b.textContent.trim() === 'Discard');
    if (press()) { me.disconnect(); setTimeout(() => { const b = press(); if (b) b.click(); }, ms); } }).observe(document.body, { childList: true, subtree: true })"""
FEWER = {"n": None, "seed": 0, "where": [{"col": "grp", "op": "<", "value": 50}]}


def _own_saved(page):
    """What is stored is the user's view: P1 in their size, and not the proposal's P3."""
    saved = page.evaluate(SAVED)
    return bool(saved) and all(P3 not in json.dumps(v["hierarchy"]) and v["panelConfigs"][P1]["pointSize"] == 3 for v in saved)


def test_an_undecided_proposal_is_never_the_users_last_session(server, browser):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    card = _card(page, mock.propose(_doc(CHANGED), dataset=a))
    page.evaluate("() => { for (const k of Object.keys(localStorage)) if (k.startsWith('annzarro_autosave')) localStorage.removeItem(k); }")
    page.click(f"{card} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar button:has-text('Keep'):not([disabled])", timeout=60000)

    assert _own_saved(page), "the last session is the user's view from just before the preview"
    page.evaluate(FAIL_LATE)
    page.go_back()
    expect_stays(lambda: _own_saved(page), "nor is it while the view before is awaited, and once that has failed", page=page, seconds=9.0, interval=0.5)
    assert page.query_selector(STUCK) and P3 in _tiles(page), "the case: the proposal is still on screen"
    ctx.close()


@pytest.mark.parametrize("ms, delay", [(0, 0), (200, 0), (0, 400), (500, 400)])
def test_a_discard_soon_after_the_bar_appears_brings_back_the_users_cells(server, browser, ms, delay):
    """`delay`: how much later each answer of the server comes, ms."""
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    mine = page.evaluate(CELLS)
    card = _card(page, mock.propose(_doc(CHANGED, subset=FEWER), dataset=a))
    page.evaluate("(ms) => { const real = window.fetch; window.fetch = async (...a) => { if (ms) await new Promise((r) => setTimeout(r, ms)); return real(...a); }; }", delay)
    page.evaluate(SOON, ms)
    page.click(f"{card} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.wait_for_selector("#agents-preview-bar", state="detached", timeout=40000)
    _wait(page, lambda: page.evaluate(CELLS) == mine and _tiles(page) == [P1], "the user's own view is back")
    expect_stays(lambda: page.evaluate(CELLS) == mine and _tiles(page) == [P1], "nothing of the proposal comes later", page=page, seconds=4.0)
    ctx.close()


def test_a_discard_after_the_store_is_gone_shows_nothing_of_the_proposal(server, browser):
    _, a, _ = server
    path = os.path.join(os.path.dirname(a), "gone.zarr")
    _store(path)
    mock = _mock(path)
    ctx, page = _open(browser, server, mock, dataset=path, subset={"n": None, "seed": 0, "where": [{"col": "A", "op": "in", "values": ["z"]}]})
    mine = page.evaluate(CELLS)
    page.click(f"{_card(page, mock.propose(_doc(CHANGED, subset=FEWER), dataset=path))} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar button:has-text('Keep'):not([disabled])", timeout=60000)
    page.wait_for_function(f"(mine) => ({CELLS})() !== mine", arg=mine)
    shutil.rmtree(path)
    _discard(page)
    page.wait_for_function("() => window.annzarro.getDataset().status === 'nodata'", timeout=30000)
    page.wait_for_selector("#agents-preview-bar", state="detached", timeout=30000)
    _wait(page, lambda: _tiles(page) == [P1], "the user's layout, without data")
    ctx.close()


def _refuse_cells(page):
    """From here the server does not say which cells of the first dataset a subset shows: not that they cannot be made, only that it failed."""
    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache()")      # the page remembers earlier answers
    page.route("**/api/v1/data/subset*", lambda route: route.continue_() if "b.zarr" in route.request.url
               else route.fulfill(status=500, content_type="application/json", body='{"error": "test"}'))


def _notices(page):
    return page.inner_text("#notification-container")


@pytest.mark.parametrize("button", ["Preview", "Accept"])
def test_a_proposal_whose_cells_cannot_be_loaded_leaves_the_users_view_and_its_place_in_the_history(server, browser, button):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    mine, at = page.evaluate(CELLS), page.evaluate(IDX)
    card = _card(page, mock.propose(_doc(CHANGED, subset=FEWER), dataset=a))
    page.evaluate("""async () => { const { DataManager } = await import('/static/js/data-manager.js');
        DataManager.previewSubset = async (path, subset) => ({ subset }); }""")      # the filter passes, the cells do not come
    _refuse_cells(page)
    page.click(f"{card} button:has-text('{button}')")
    page.wait_for_function("() => document.getElementById('notification-container').textContent.includes('Proposal not opened')", timeout=30000)
    page.wait_for_function(SETTLED, timeout=20000)
    _lands(page, at)
    assert _tiles(page) == [P1] and page.evaluate(CELLS) == mine and page.evaluate(CONFIGS)[P1]["pointSize"] == 3
    assert not page.query_selector("#agents-preview-bar")
    assert not page.query_selector("#notification-container button:has-text('Retry')"), "a proposal opens by its own buttons only"
    if button == "Accept":
        assert "its data could not be loaded. Your view is unchanged." in _notices(page)
    ctx.close()


@pytest.mark.parametrize("way", ["Back", "Discard"])
def test_when_the_cells_of_the_view_before_cannot_be_loaded_the_proposal_keeps_its_bar(server, browser, way):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock, subset={"n": None, "seed": 0, "where": [{"col": "A", "op": "in", "values": ["z"]}]})
    mine = page.evaluate(CELLS)
    page.click(f"{_card(page, mock.propose(_doc(CHANGED, subset=FEWER), dataset=a))} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar button:has-text('Keep'):not([disabled])", timeout=60000)
    page.wait_for_function(f"(mine) => ({CELLS})() !== mine", arg=mine)
    _refuse_cells(page)
    page.go_back() if way == "Back" else _discard(page)
    page.wait_for_selector(STUCK, timeout=20000)
    assert P3 in _tiles(page) and page.evaluate(SETTLED) is False
    _discard(page)      # still refused: the same again, not the bar gone
    expect_stays(lambda: P3 in _tiles(page) and page.evaluate(SETTLED) is False, "the proposal is not taken for the user's view", page=page, seconds=2.0)
    page.wait_for_selector(STUCK)
    page.unroute("**/api/v1/data/subset*")
    _discard(page)
    page.wait_for_selector("#agents-preview-bar", state="detached", timeout=40000)
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(CELLS) == mine, "the user's own view is back")
    page.wait_for_function(SETTLED)
    ctx.close()


@pytest.mark.parametrize("closed", ["by hand", "by a link", "by hand, then a reload"])
def test_a_panel_the_user_had_closed_keeps_its_settings_when_the_discard_needs_a_second_try(server, browser, closed):
    """The proposal opens the closed panel with settings of its own."""
    root, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock, panels={**ONE, P2: plot(P2)})
    if closed == "by a link":
        paste(page, link(root, a, {P2: plot(P2)}))
        page.click("#open-link-open")
    else:
        page.click(f".tile[data-tile-id='{P1}'] .tile-close")
    _wait(page, lambda: _tiles(page) == [P2], "P1 is closed")
    page.wait_for_function(f"() => ({IDX})() === 1", timeout=20000)
    if "reload" in closed:
        assert _reloaded(page) == "open"
    assert page.evaluate(CONFIGS)[P1]["pointSize"] == 3
    page.click(f"{_card(page, mock.propose(_doc(CHANGED), dataset=a))} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar button:has-text('Keep'):not([disabled])", timeout=60000)
    page.evaluate(BREAK)
    page.go_back()
    page.wait_for_selector(STUCK, timeout=20000)
    page.evaluate(MEND)
    _discard(page)
    page.wait_for_selector("#agents-preview-bar", state="detached", timeout=40000)
    _wait(page, lambda: _tiles(page) == [P2], "the user's own view is back")
    assert page.evaluate(CONFIGS)[P1]["pointSize"] == 3
    ctx.close()


#: The view before the preview comes after `wait` ms, or never (0); a step that is never applied is given up on after 8 s instead of 30 s.
SLOW_BACK = """(wait) => { const later = window.setTimeout; window.setTimeout = (fn, ms, ...rest) => later.call(window, fn, ms === 30000 ? 8000 : ms, ...rest); window.whole = {};
    for (const k of ['applyLayoutStep', 'restoreLayout', 'replacePanel']) { const real = window.whole[k] = window.PanelManager[k];
        window.PanelManager[k] = async (...args) => { await new Promise((r) => { if (wait) later(r, wait); }); return real.apply(window.PanelManager, args); }; } }"""


@pytest.mark.parametrize("wait", [7000, 0], ids=["late", "never"])
def test_until_the_view_before_is_back_after_discard_the_proposal_is_not_the_users(server, browser, wait):
    """It takes longer than a step the browser refused is waited for (5 s). One that never comes brings the bar back."""
    ctx, page, mock, _ = _previewing(server, browser)
    page.wait_for_selector("#agents-preview-bar button:has-text('Keep'):not([disabled])", timeout=60000)
    page.evaluate(SLOW_BACK, wait)
    since = len(mock.views)
    _discard(page)

    def own():
        return _own_saved(page) and not _open_in_uploads(mock, P3, since)
    expect_stays(own, "the proposal is neither the last session nor uploaded", page=page, seconds=12.0, interval=0.5)
    if not wait:
        page.wait_for_selector(STUCK, timeout=10000)
        page.evaluate(MEND)
        _discard(page)
    _wait(page, lambda: _tiles(page) == [P1] and not page.query_selector("#agents-preview-bar"), "the user's own view is back", timeout=60)
    expect_stays(own, "and is what is saved from now on", page=page, seconds=2.0)
    ctx.close()

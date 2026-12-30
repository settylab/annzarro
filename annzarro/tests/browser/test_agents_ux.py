"""The Agents interface as a person meets it (lane ev-ux): the header with agents on fits a laptop, a dataset is called by its name, the
keyboard keeps its place after a decision, a pending agent is asked about in one place, and the locked button says what it is."""
import os

import pytest

from annzarro.tests.browser.agents_mock import OWNER_KEY, AgentMock, grant
from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_page import DATA_DIR, _open, _panel, _ready, browser, on_server  # noqa: F401  (fixtures)
from annzarro.tests.browser.waits import dialog_open

LONG = "/fh/fast/lab/user/somebody/projects/aging/atlas/data/bm_aging_annzarro.zarr"


@pytest.fixture
def view(on_server, browser):
    """``view(mock) -> page``, at 1440 x 900, with a dataset open where ``dataset=True``; every context is closed after the test."""
    root, _ = on_server
    made = []

    def make(mock, width=1440, dataset=False):
        ctx, page = _open(browser, root, mock, path="/?dataset_path=" + os.path.join(DATA_DIR, "fixture_small.zarr") if dataset else "/")
        made.append(ctx)
        page.set_viewport_size({"width": width, "height": 900})
        if dataset:
            page.wait_for_selector("#dataset-button[data-state='open']", timeout=60000)
        return page
    yield make
    for ctx in made:
        ctx.close()


def _focused(page):
    return page.evaluate("() => { const a = document.activeElement; return [a.tagName, a.dataset.grant || '', a.dataset.focusKey || a.id, a.textContent.trim().slice(0, 40)]; }")


@pytest.mark.parametrize("width", [1366, 1440])
def test_with_agents_on_the_header_fits_and_keeps_the_other_labels(view, width):
    mock = AgentMock()
    mock.grants = [grant("g1", status="pending", datasets=[], scopes={})]      # the badge too
    page = view(mock, width)
    _ready(page)
    page.wait_for_function("() => document.querySelector('#btn-agents').dataset.state !== 'locked'")
    # the header is fitted in the frame after something in it has changed
    page.wait_for_function("() => { const row = document.querySelector('.app-header .global-controls > .row'); return row.scrollWidth - row.clientWidth <= 1; }", timeout=15000)
    got = page.evaluate("""() => {
        const header = document.querySelector('.app-header'), row = header.querySelector('.global-controls > .row');
        const unlabelled = [...header.querySelectorAll('.header-actions .btn:not(.agents-button) .btn-label')]
            .filter((l) => l.textContent.trim() && getComputedStyle(l).display === 'none').map((l) => l.textContent.trim());
        const badge = document.querySelector('.agents-badge').getBoundingClientRect();
        return { classes: header.className, over: row.scrollWidth - row.clientWidth, unlabelled, badgeRight: badge.right, width: innerWidth };
    }""")
    assert "header-wrapped" not in got["classes"] and got["over"] <= 1, got
    assert got["unlabelled"] == [], got
    assert got["badgeRight"] <= got["width"], got


def test_a_dataset_is_named_not_pathed(view):
    mock = AgentMock()
    mock.grants = [grant("g1", datasets=[LONG], scopes={LONG: {"images": "ask", "values": False}})]
    mock.dataset_names = {LONG: "atlas/bm_aging_annzarro.zarr"}
    mock.drawn = [{"id": "r1", "agent": "Claude Code", "dataset": LONG, "at": "2026-12-12T14:00:00Z", "panels": [], "conditions": ["Only cells where age > 41.5."]}]
    written = f"{LONG[:99]}…"
    mock.activity = [{"id": "1", "at": "2026-12-12T14:00:00Z", "agent": "Claude Code", "grant": "g1", "dataset": LONG, "dataset_text": written,
                      "text": f'"Claude Code" looked at the structure of {written}.'}]
    page = view(mock)
    _panel(page)
    show_part(page, "Agents")
    row = page.locator(".agents-row[data-grant=g1]")
    name = row.locator(".agents-scope-name .agents-dataset")
    assert name.inner_text() == "atlas/bm_aging_annzarro.zarr" and name.get_attribute("title") == LONG
    row.locator(".agents-about-datasets summary").click()
    assert "Of each dataset it can read: column, gene and group names, how many cells each group has, and a column\u2019s lowest and highest value; not the values cell by cell" in row.inner_text()
    assert row.locator(".agents-images-note").inner_text() == "Images can show the names of groups, numbers and the values of single cells."
    assert page.locator("#agents-panel [data-drawn=r1] .agents-condition").all_inner_texts() == ["Only cells where age > 41.5."]
    for part in ("#agents-panel [data-drawn]", ".agents-activity-list"):
        text = page.locator(part).first.text_content()
        assert "atlas/bm_aging_annzarro.zarr" in text and "/fh/fast" not in text, (part, text)


def test_a_pending_agent_is_asked_about_in_one_place(view):
    mock = AgentMock()
    mock.grants = [grant("g3", name="Second", status="pending", datasets=[], scopes={})]
    page = view(mock)
    _panel(page)
    card = page.locator(".agents-card[data-grant=g3]")
    assert card.locator("button").all_inner_texts() == ["Review…", "Deny"]
    show_part(page, "Agents")
    assert page.locator(".agents-row[data-grant=g3]").count() == 0
    assert "Connected agents" in page.inner_text("#agents-panel") and "No agent is connected yet." in page.inner_text("#agents-panel")


def test_the_focus_stays_in_the_panel_after_each_decision_and_escape_closes_it(view):
    mock = AgentMock()
    mock.grants = [grant("g3", name="Second", status="pending", datasets=[], scopes={}), grant("g4", name="Third", status="pending", datasets=[], scopes={})]
    page = view(mock, dataset=True)
    _panel(page)
    review = ".agents-card[data-grant=g3] button:has-text('Review…')"
    page.click(review)
    dialog_open(page)
    page.wait_for_function("() => document.querySelector('.agents-dialog').contains(document.activeElement)")
    page.keyboard.press("Escape")
    page.wait_for_function("() => !document.querySelector('.agents-dialog')")
    assert _focused(page)[2] == "review-g3", _focused(page)
    assert page.is_visible("#agents-panel"), "the Escape that closed the dialog leaves the panel"
    page.click(review)
    dialog_open(page)
    box = page.locator(".agents-dialog input[id^=agents-allow-ds-]").first
    if not box.is_checked():
        box.check()
    page.click(".agents-dialog .btn-primary:has-text('Allow')")
    page.wait_for_function("() => document.activeElement.matches('.agents-card[data-grant=g4]')")      # the next one that waits: its row is in another part
    page.click(".agents-card[data-grant=g4] button:has-text('Deny')")
    page.wait_for_function("() => !document.querySelector('.agents-card[data-grant=g4]') && document.activeElement.textContent === 'Waiting for you'")
    show_part(page, "Agents")
    page.click(".agents-row[data-grant=g3] button:has-text('Revoke')")
    page.click(".agents-row[data-grant=g3] .session-card-ask button:has-text('Revoke')")
    page.wait_for_function("() => !document.querySelector('.agents-row[data-grant=g3]') && document.activeElement.matches('#agents-panel .agents-heading')")
    page.keyboard.press("Escape")
    page.wait_for_selector("#agents-panel", state="hidden")
    assert page.evaluate("() => document.activeElement.id") == "btn-agents"


def test_escape_closes_the_panel_when_the_focus_has_left_it(view):
    page = view(AgentMock())
    _panel(page)
    page.evaluate("() => { document.activeElement.blur(); }")
    page.keyboard.press("Escape")
    page.wait_for_selector("#agents-panel", state="hidden")


def test_the_locked_button_is_agents_with_a_lock_and_unlocking_opens_the_panel(view):
    page = view(AgentMock(owner=False))
    _ready(page)
    button = page.locator("#btn-agents")
    assert button.get_attribute("title") == "Agents (locked). Click to unlock."
    assert button.locator(".fa-robot").count() == 1 and button.locator(".agents-lock").is_visible()
    assert button.locator(".btn-label").text_content() == "Agents"
    assert button.get_attribute("aria-controls") == "agents-panel" and button.get_attribute("aria-haspopup") is None
    button.click()
    dialog_open(page)
    assert page.inner_text(".agents-dialog code") == "annzarro agent unlock"
    assert page.locator(".agents-dialog summary").inner_text() == "Using an SSH tunnel?"
    assert not page.locator(".agents-dialog details p").is_visible()
    page.fill("#agents-unlock-key", OWNER_KEY)
    page.click(".agents-dialog .btn-primary")
    page.wait_for_selector("#agents-panel:not([hidden])")
    assert not button.locator(".agents-lock").is_visible()
    assert page.locator("#agents-panel a:has-text('Learn more')").first.get_attribute("href").endswith("/user-guide/agents.html")


def test_the_page_id_of_an_unlock_is_a_tooltip(view):
    mock = AgentMock()
    mock.activity = [{"id": "1", "at": "2026-12-12T14:00:00Z", "agent": None, "grant": None, "text": "You (page 1a2b) unlocked a page."}]
    page = view(mock)
    _panel(page)
    line = page.locator(".agents-activity-list li").first
    assert "page 1a2b" not in line.text_content() and line.get_attribute("title") == "You (page 1a2b)"


def test_one_escape_closes_a_plot_popover_and_the_next_the_panel(view):
    page = view(AgentMock())
    _panel(page)
    page.evaluate("""async () => {
        const surface = await import('/static/js/utils/panel-surface.js');
        const box = document.createElement('div'), host = document.createElement('div');
        box.id = 'probe';
        box.append(host);
        document.body.append(box);
        surface.renderCoverageNotice(host, null, 'cells', { persistent: true });      // a strip is painted only where there is one to state
        surface.setStatusTag(host, 'large', { text: 'Large', pop: { text: 'why', actions: [] } });
        document.querySelector('#probe .ps-tag').click();
    }""")
    popover = "() => document.querySelector('#probe .ps-pop--tag').hidden"
    assert page.evaluate(popover) is False
    page.keyboard.press("Escape")
    assert page.evaluate(popover) is True and page.is_visible("#agents-panel"), "that Escape was the popover's"
    page.keyboard.press("Escape")
    page.wait_for_selector("#agents-panel", state="hidden")


def test_cancel_and_revoke_all_leave_the_focus_in_the_panel(view):
    mock = AgentMock()
    mock.grants = [grant("g1")]
    mock.renders = [{"id": "r1", "grant": "g1", "agent": "Claude Code", "status": "waiting_idle", "total": 1, "dataset": "fixture_small.zarr",
                     "panels": [], "current": None}]
    page = view(mock)
    _panel(page)
    held = "() => document.querySelector('#agents-panel').contains(document.activeElement) && !document.querySelector('.agents-drawing')"
    page.click(".agents-drawing button:has-text('Cancel')")
    mock.renders = []
    mock.bump()
    page.wait_for_function(held)
    page.click(".agents-foot button:has-text('Revoke all')")
    page.click(".agents-foot .session-card-ask button:has-text('Revoke all')")
    page.wait_for_function("() => !document.querySelector('.agents-row') && document.activeElement.matches('#agents-panel .agents-heading')")

"""A link, or other cells chosen on it, whose page is reloaded before it stands: it is opened again. Where the tab ended, it is not drawn by itself, and
the welcome screen offers it beside the last session."""

import shutil
from pathlib import Path

import pytest

from annzarro.tests.browser.killed_tab import ENDS
from annzarro.tests.browser.subset_menu_helpers import PLOT
from annzarro.tests.browser.test_other_cells_while_a_view_opens import AT, _choose, _on, _open, _stands, _still_opens, link, page, server, view  # noqa: F401
from annzarro.tests.browser.test_tab_killed_twice import _saved
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.e2e.dsb_servers import Session

OFFERS = ".sessions-list .last-session"
LISTED = "() => window.sessionManager.lastSessions().map((e) => [!!e.session.fromLink, e.key])"


def _reloaded(page, server, donors):
    """The page after its tab ended: what it offers, the link first."""
    first = _still_opens(page, server, "link")
    if donors:
        _choose(page, *donors)
        _on(page, first + 2)
    page.evaluate(ENDS)
    page.reload()
    _offered(page)


def _offered(page):
    _wait(page, lambda: page.locator(OFFERS).count() == 2, "both are offered", timeout=30)
    labels = page.locator(f"{OFFERS} .last-session__label").all_inner_texts()
    assert labels[0].startswith("Link not opened"), labels
    assert "session (autosaved" in labels[1], labels
    assert page.locator(OFFERS).first.locator(".last-session__unfinished").inner_text().strip().startswith("Did not finish loading")
    expect_stays(lambda: page.locator(".tile[data-tile-id^='cell-plot']").count() == 0, "nothing is drawn by itself", page=page, seconds=1.5)


def _load(page, nth):
    item = page.locator(OFFERS).nth(nth)
    item.locator(".load-actions[data-status='ready']").wait_for(timeout=30000)
    item.locator(".session-load").click()


@pytest.mark.parametrize("donors,cells", [((), "600"), (("donor_1",), "100 of 600")])
def test_a_reload_opens_the_link_again_with_the_cells_chosen_on_it(page, server, donors, cells):  # noqa: F811
    """Twice, the second time before it stands again; the session before it stays among the last ones."""
    first = _still_opens(page, server, "link")
    if donors:
        _choose(page, *donors)
        _on(page, first + 2)
    page.reload()
    page.wait_for_function("() => window.annzarro && window.annzarro.ready")
    page.reload()
    _stands(page, 9, cells)
    assert _links(page) == [False]


@pytest.mark.parametrize("donors,cells", [((), "600"), (("donor_1",), "100 of 600")])
def test_the_link_is_offered_with_the_cells_chosen_on_it(page, server, donors, cells):  # noqa: F811
    _reloaded(page, server, donors)
    _load(page, 0)
    _stands(page, 9, cells)
    _wait(page, lambda: [link for link, _ in page.evaluate(LISTED)] == [False], "the last session is still offered, and the link no more", timeout=30)


def test_taking_the_last_session_leaves_the_link_to_be_taken(page, server):  # noqa: F811
    _reloaded(page, server, ("donor_1",))
    _load(page, 1)
    _stands(page, 3, "600")
    kept = [key for link, key in page.evaluate(LISTED) if link]
    assert len(kept) == 1, page.evaluate(LISTED)
    page.evaluate("(key) => { window.sessionManager.restoreLastSession(key); }", kept[0])
    _stands(page, 9, "100 of 600")


def test_a_second_reload_before_one_is_taken_loses_neither(page, server):  # noqa: F811
    _reloaded(page, server, ("donor_1",))
    page.reload()
    _offered(page)
    _load(page, 0)
    _stands(page, 9, "100 of 600")


def _slow_plots(page):
    """The server's answers to a plot are late from here on, in this tab and the ones it opens; what waits."""
    held = []
    page.context.route("**/api/v1/data/obsm/**", lambda asked: held.append(asked))
    return held


def _reload(page):
    """The tab ended and the user reloads it; only then are the server's answers let go, or the page before would still get the ones it waits for."""
    page.evaluate(ENDS)
    page.reload(wait_until="commit")
    page.context.unroute_all()


def _awaited(page, held):
    page.locator(f".tile[data-tile-id='{PLOT}']").wait_for(timeout=60000)
    _wait(page, lambda: bool(held), "the plot's answer is awaited", timeout=30)


@pytest.mark.parametrize("saved", [True, False], ids=["the view was saved by then", "it was not saved yet"])
def test_a_link_whose_plot_the_server_is_slow_to_answer_is_offered_after_a_reload(page, server, saved):  # noqa: F811
    """Nothing held inside the page: the server's answers to the plot are late, and the tab ends. Where it had saved the view, that is offered once, as the
    tab's own; before that the link is offered, first, beside the session before it."""
    first, held = page.evaluate(AT), _slow_plots(page)
    _open(page, server, "link", store=server[2])
    _on(page, first + 1)
    _awaited(page, held)
    if saved:
        _saved(page)
    assert page.evaluate("() => !!localStorage.getItem('annzarro_restoring')"), "the case: it is still drawn"
    _reload(page)
    due = 1 if saved else 2
    _wait(page, lambda: page.locator(OFFERS).count() == due and page.locator(OFFERS).first.locator(".last-session__unfinished").count() == 1, "the view is offered as one that did not finish", timeout=30)
    if not saved:
        assert page.locator(f"{OFFERS} .last-session__label").first.inner_text().startswith("Link not opened")
    _load(page, 0)
    _stands(page, 9, "400")      # all cells of the second store
    if not saved:
        before = [key for link, key in page.evaluate(LISTED) if not link]
        assert len(before) == 1, page.evaluate(LISTED)
        page.evaluate("(key) => { window.sessionManager.restoreLastSession(key); }", before[0])
        _stands(page, 3, "600")


@pytest.fixture
def tab(server):  # noqa: F811
    """A tab in a browser without any session before."""
    s = Session(server[0], width=1400, height=900)
    yield s.page
    s.close()


def _click(page, url, where):
    """The user clicks the link on a page that is not AnnZarro's (a message, a document): the page it opens in this tab (`where` "") or a new one ("_blank")."""
    page.goto("about:blank")
    page.set_content(f'<a href="{url}" target="{where}">the view</a>')
    if not where:
        page.click("a")
        return page
    with page.context.expect_page() as opened:
        page.click("a")
    return opened.value


def _to(server, store):  # noqa: F811
    return link(server[0], store, view())


def _links(page):
    return page.evaluate("() => window.sessionManager.lastSessions().map((e) => !!e.session.fromLink)")


@pytest.mark.parametrize("where", ["", "_blank"])
def test_a_clicked_link_is_offered_after_a_reload(server, tab, where):  # noqa: F811
    """The ordinary way to a link, in this tab or a new one."""
    held = _slow_plots(tab)
    page = _click(tab, _to(server, server[1]), where)  # noqa: F811
    _awaited(page, held)
    _reload(page)
    _wait(page, lambda: page.locator(OFFERS).count() == 1, "the link is offered", timeout=30)
    assert _links(page) == [True]
    expect_stays(lambda: page.locator(".tile[data-tile-id^='cell-plot']").count() == 0, "nothing is drawn by itself", page=page, seconds=1.5)
    _load(page, 0)
    _stands(page, 9, "600")


def test_a_link_whose_dataset_is_gone_says_so(server, tab, tmp_path):  # noqa: F811
    gone = Path(server[1]).with_name("gone.zarr")
    shutil.copytree(server[1], gone)
    held = _slow_plots(tab)
    tab.goto(_to(server, str(gone)))
    _awaited(tab, held)
    shutil.move(gone, tmp_path / "gone.zarr")
    _reload(tab)
    _wait(tab, lambda: tab.locator(OFFERS).count() == 1, "the link is offered", timeout=30)
    item = tab.locator(OFFERS).first
    _wait(tab, lambda: "Choose dataset" in item.inner_text(), "it asks for another dataset, as every last session whose dataset is gone", timeout=30)


def test_a_view_of_the_page_itself_is_offered_once(server, tab):  # noqa: F811
    """No link that is new to the browser: the tab's own view, saved, and reloaded twice, the second time before it is drawn."""
    tab.goto(_to(server, server[1]))
    _stands(tab, 9, "600")
    _saved(tab)
    held = _slow_plots(tab)
    tab.reload()
    _awaited(tab, held)
    _reload(tab)
    _wait(tab, lambda: tab.locator(OFFERS).count() >= 1, "it is offered", timeout=30)
    assert _links(tab) == [False], "once, as the session it is"
    _load(tab, 0)
    _stands(tab, 9, "600")

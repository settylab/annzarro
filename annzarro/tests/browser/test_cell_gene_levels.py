"""Choose levels on the Cell-Gene Plot's Groups row (design-091-cgene-levels, Amendment 3c): the plot remembers every manual tick and untick
(`cellAxis.unticked`, `ticked`, `fixed`); the New levels control says what a group in neither does.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import time

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    served, page, _open, _plot, _sig, _drawn, _config, _state, P, TP, S1, GENES)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

# the groups the main trace draws: the distinct values of its other axis
GROUPS = """(s) => { const p = document.querySelector(s + ' .cgene-plot');
  const main = (p.data || []).filter((t) => !t.name && ['scatter', 'scattergl'].includes(t.type));
  return new Set(main.flatMap((t) => Array.from(t.y || []))).size; }"""


def _open_with(page, served, axis, **fields):
    _open(page, served, {P: _plot(cellAxis=axis, sections=[{"source": S1, "rows": "genes"}], **fields), S1: _sig(S1, "Markers", GENES[:3])}, open_ids=(P, S1))
    return _drawn(page)


def test_a_link_with_unticked_groups_draws_the_rest_and_a_group_not_in_the_list_is_drawn(page, served):
    _open_with(page, served, {"type": "obs", "key": "cell_type"})
    all_groups = page.evaluate(GROUPS, TP)
    assert all_groups >= 3
    _open_with(page, served, {"type": "obs", "key": "cell_type", "unticked": ["c:Monocyte"]})
    assert page.evaluate(GROUPS, TP) == all_groups - 1
    # an id that no group has unticks nothing
    _open_with(page, served, {"type": "obs", "key": "cell_type", "unticked": ["c:nobody"]})
    assert page.evaluate(GROUPS, TP) == all_groups
    assert _config(page)["cellAxis"]["unticked"] == ["c:nobody"], "a stored id the data lacks is kept, for when it returns"


def test_an_older_link_with_levels_is_a_fixed_list_and_is_not_rewritten_on_open(page, served):
    _open_with(page, served, {"type": "obs", "key": "cell_type", "levels": ["c:Monocyte"]})
    assert page.evaluate(GROUPS, TP) == 1, "only the listed group is drawn"
    assert _config(page)["cellAxis"] == {"type": "obs", "key": "cell_type", "levels": ["c:Monocyte"]}
    page.click(f"{TP} .cgene-choose")
    page.wait_for_selector("[data-popover='cgene-levels']")
    assert page.get_attribute("[data-popover='cgene-levels'] [role=radio][data-fixed=true]", "aria-checked") == "true"
    assert page.inner_text(f"{TP} .cgene-choose") == "Choose levels (fixed list) ▾"


# ---- the link and its pop-over (commit 4)
from annzarro.tests.browser.test_cell_gene_group_off import CELL_TYPE, GA, _grouping, _toggle  # noqa: E402

LINK = f"{TP} .cgene-choose"
POP = "[data-popover='cgene-levels']"


def _open_grouping_plot(page, served, entries=(), **fields):
    _open(page, served, {P: _plot(cellAxis={"type": "cell-group", "key": GA}, sections=[{"source": S1, "rows": "genes"}], **fields),
                         S1: _sig(S1, "Markers", GENES[:3]), GA: _grouping(entries)}, open_ids=(P, S1, GA))
    return _drawn(page)


def _untick(page, label):
    page.locator(f"{POP} .cgene-level__tick", has_text=label).locator("input").click()


def test_the_link_opens_a_pop_over_with_the_groups_and_names_and_order(page, served):
    _open_grouping_plot(page, served)
    assert page.inner_text(LINK) == "Choose levels ▾"
    page.click(LINK)
    page.wait_for_selector(POP)
    assert page.inner_text(f"{POP} .az-popover-title") == "Levels of Grouping 1"
    labels = page.locator(f"{POP} .cgene-level__label").all_inner_texts()
    assert labels[:2] == ["B cell", "T cell"] and len(labels) >= 5
    assert page.locator(f"{POP} .az-pop-order .az-pop-order__edit").count() == 1
    assert page.locator(f"{POP} .cgene-rest, {POP} .ccnt-rest").count() == 0, "no Unticked levels radio here"
    assert "left out of this plot" in page.inner_text(f"{POP} .cgene-levels__left")


def test_unticking_a_group_removes_it_asks_the_server_for_nothing_says_so_and_undo_brings_it_back(page, served):
    _open_grouping_plot(page, served)
    all_groups = page.evaluate(GROUPS, TP)
    asked = len(page.calls)
    page.click(LINK)
    page.wait_for_selector(POP)
    _untick(page, "T cell")
    until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().cellAxis.unticked || []).length === 1", P)
    assert _config(page)["cellAxis"]["unticked"] == ["c:T cell"]
    until(page, f"(s) => ({GROUPS})(s) === {all_groups - 1}", TP)
    assert len(page.calls) == asked, "Dots narrows in the browser: no request"
    until(page, "(s) => document.querySelector(s + ' .cgene-message').textContent.includes('T cell left out of this plot.')", TP)
    page.keyboard.press("Escape")
    page.click(f"{TP} .cgene-undo")
    until(page, "(id) => !(window.PanelManager.getPanel(id).getConfig().cellAxis.unticked)", P)
    until(page, f"(s) => ({GROUPS})(s) === {all_groups}", TP)


def test_a_group_the_grouping_turned_off_is_listed_apart_and_cannot_be_ticked(page, served):
    _open_grouping_plot(page, served, [{"name": "NK cell", "key": ["c:NK cell"], "off": True}])
    page.click(LINK)
    page.wait_for_selector(POP)
    assert page.locator(f"{POP} .cgene-levels__off-head").count() == 1
    assert page.locator(f"{POP} .cgene-level--off").count() == 1
    assert page.locator(f"{POP} .cgene-level--off input").count() == 0


def test_edit_names_and_order_opens_the_grouping_from_the_pop_over_and_stays_in_cluster(page, served):
    _open_grouping_plot(page, served)
    page.click(LINK)
    page.wait_for_selector(POP)
    page.click(f"{POP} .az-pop-order__edit")
    page.wait_for_selector(POP, state="detached")
    page.click(f"{TP} .cgene-cluster-btn")
    page.wait_for_selector("[data-popover='cluster'] .az-pop-order__edit")


def test_the_choice_survives_a_link_and_a_new_group_is_drawn(page, served):
    _open(page, served, {P: _plot(cellAxis={"type": "cell-group", "key": GA, "unticked": ["c:T cell"]}, sections=[{"source": S1, "rows": "genes"}]),
                         S1: _sig(S1, "Markers", GENES[:3]), GA: _grouping()}, open_ids=(P, S1, GA))
    _drawn(page)
    n = page.evaluate(GROUPS, TP)
    link = page.evaluate("() => window.PanelManager.saveLayout().panelConfigs")
    assert link[P]["cellAxis"]["unticked"] == ["c:T cell"]
    # a group that is not in the list is drawn: the same plot with another id unticked draws the others
    _open(page, served, {P: _plot(cellAxis={"type": "cell-group", "key": GA, "unticked": ["c:other"]}, sections=[{"source": S1, "rows": "genes"}]),
                         S1: _sig(S1, "Markers", GENES[:3]), GA: _grouping()}, open_ids=(P, S1, GA))
    _drawn(page)
    assert page.evaluate(GROUPS, TP) == n + 1


def test_the_levels_tag_says_how_many_groups_are_drawn_and_the_pop_over_opens_from_the_panel(page, served):
    _open_grouping_plot(page, served)
    n = page.evaluate(GROUPS, TP)
    assert page.locator(f"{TP} .ps-tag[data-tag='cgene-levels']").count() == 0, "nothing unticked: no tag"
    page.click(LINK)
    page.wait_for_selector(POP)
    _untick(page, "T cell")
    tag = page.locator(f"{TP} .ps-tag[data-tag='cgene-levels']")
    tag.wait_for(timeout=30000)
    assert tag.inner_text().strip() == f"{n - 1} of {n} groups drawn"
    assert "1 is unticked in this plot" in tag.get_attribute("title")
    page.keyboard.press("Escape")
    page.evaluate("(id) => window.PanelManager.getPanel(id).chooseLevels()", P)
    page.wait_for_selector(POP)


def test_with_every_group_unticked_the_plot_says_so_and_choose_levels_is_the_way_out(page, served):
    ids = [f"c:{t}" for t in ("B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet")]
    _open(page, served, {P: _plot(cellAxis={"type": "cell-group", "key": GA, "unticked": ids + ["@small"]}, sections=[{"source": S1, "rows": "genes"}]),
                         S1: _sig(S1, "Markers", GENES[:3]), GA: _grouping()}, open_ids=(P, S1, GA))
    until(page, "(s) => { const a = document.querySelector(s + ' .cgene-alloff'); return !!a && !a.hidden; }", TP, timeout=60)
    assert page.inner_text(f"{TP} .cgene-alloff__text") == "No group is ticked in this plot."
    assert page.inner_text(f"{TP} .cgene-alloff__open") == "Choose levels"
    page.click(f"{TP} .cgene-alloff__open")
    page.wait_for_selector(POP)


# ---- the figures and the requests (commit 6)
from annzarro.tests.browser.test_cell_gene_box_beyond_limit import (  # noqa: E402,F401 (the fixtures)
    BOXES, GENE_SET, _hovers, served_small_matrix)


def test_an_unticked_group_is_in_no_box_and_the_servers_tier_is_asked_without_it(page, served_small_matrix):
    config = _plot(cellAxis={"type": "cell-group", "key": GA, "unticked": ["c:NK cell"]}, sections=[{"source": S1, "rows": "genes"}], mode="box", boxes="group_genes")
    _open(page, served_small_matrix, {P: config, S1: _sig(S1, "Markers", GENE_SET), GA: _grouping()}, open_ids=(P, S1, GA))
    until(page, BOXES, TP, timeout=60)
    assert len(_hovers(page)) == 5, "five groups are ticked"
    sent = [c for c in page.calls if c.get("shape") == "boxes"]
    assert len(sent) == 1 and sent[0]["groups_off"] == [["c:NK cell"]], sent


def test_choose_levels_keeps_its_list_and_stays_tickable_while_the_servers_boxes_recompute(page, served_small_matrix):
    config = _plot(cellAxis={"type": "cell-group", "key": GA}, sections=[{"source": S1, "rows": "genes"}], mode="box", boxes="group_genes")
    _open(page, served_small_matrix, {P: config, S1: _sig(S1, "Markers", GENE_SET), GA: _grouping()}, open_ids=(P, S1))     # the grouping's panel is closed: no other reader of its groups keeps a ready reply
    until(page, BOXES, TP, timeout=60)
    page.click(LINK)
    page.wait_for_selector(POP)
    labels = page.locator(f"{POP} .cgene-level__label").all_inner_texts()
    counts = page.locator(f"{POP} .cgene-level__n").all_inner_texts()
    assert len(labels) >= 5
    held = []

    def hold(route, request):
        if request.method == "POST" and not json.loads(request.post_data or "{}").get("estimate_only"):
            held.append(route)       # the recompute is asked for and not answered: it stays pending until the test lets it go
            return
        route.continue_()
    page.route("**/api/v1/data/cell_groups**", hold)
    _untick(page, "T cell")
    deadline = time.monotonic() + 30
    while not held:                  # each evaluate lets Playwright run its route handlers
        assert time.monotonic() < deadline, "the recompute's request never reached the route"
        page.evaluate("1")
    until(page, "(s) => document.querySelector(s + ' .cgene-panel').dataset.state !== 'ready'", TP)
    # pending: every level is still listed with its count, the unticked one unticked, and the others can be ticked and unticked at once
    assert page.locator(f"{POP} .cgene-level__label").all_inner_texts() == labels
    assert page.locator(f"{POP} .cgene-level__n").all_inner_texts() == counts
    assert page.locator(f"{POP} .cgene-level__tick", has_text="T cell").locator("input").is_checked() is False
    _untick(page, "NK cell")
    until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().cellAxis.unticked || []).length === 2", P)
    assert sorted(_config(page)["cellAxis"]["unticked"]) == ["c:NK cell", "c:T cell"]
    assert page.locator(f"{POP} .cgene-level__label").all_inner_texts() == labels
    assert page.locator(f"{POP} .cgene-level__tick", has_text="NK cell").locator("input").is_checked() is False
    while held:
        held.pop().continue_()
    page.unroute("**/api/v1/data/cell_groups**")
    until(page, BOXES, TP, timeout=60)
    until(page, "(s) => document.querySelector(s + ' .cgene-panel').dataset.state === 'ready'", TP, timeout=60)
    assert sorted(_config(page)["cellAxis"]["unticked"]) == ["c:NK cell", "c:T cell"], "the newest choice is what is kept once the replies land"
    assert len(_hovers(page)) == len(labels) - 2
    assert page.locator(f"{POP} .cgene-level__label").all_inner_texts() == labels


def test_a_swarm_over_groups_has_a_point_for_each_ticked_group_only(page, served):
    for unticked, want in ((None, 6), (["c:NK cell", "c:T cell"], 4)):
        axis = {"type": "obs", "key": "cell_type", **({"unticked": unticked} if unticked else {})}
        _open(page, served, {P: _plot(cellAxis=axis, sections=[{"source": S1, "rows": "genes"}], mode="swarm"), S1: _sig(S1, "Markers", GENES[:4])}, open_ids=(P, S1))
        _drawn(page)
        until(page, "(s) => document.querySelector(s + ' .cgene-plot').data.some((t) => t.name === 'swarm points')", TP, timeout=60)
        points = page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').data.find((t) => t.name === 'swarm points').x.length", TP)
        assert points == 4 * want, (unticked, points)


def test_a_column_on_the_groups_row_has_the_link_and_a_way_to_make_a_grouping_that_keeps_the_choice(page, served):
    _open(page, served, {P: _plot(cellAxis={"type": "obs", "key": "cell_type", "unticked": ["c:T cell"]}, sections=[{"source": S1, "rows": "genes"}]),
                         S1: _sig(S1, "Markers", GENES[:3])}, open_ids=(P, S1))
    _drawn(page)
    n = page.evaluate(GROUPS, TP)
    page.click(LINK)
    page.wait_for_selector(POP)
    assert page.inner_text(f"{POP} .az-popover-title") == "Levels of cell_type"
    assert page.locator(f"{POP} .cgene-level__tick input").evaluate_all("els => els.filter(e => !e.checked).length") == 1
    page.click(f"{POP} .cgene-make-grouping")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().cellAxis.type === 'cell-group'", P, timeout=30)
    axis = _config(page)["cellAxis"]
    assert "unticked" not in axis, "the choice moved into the grouping's factor: the axis starts clean"
    factor = page.evaluate("(id) => window.PanelManager.getPanel(id).getRecipe().partitionings[0]", axis["key"])
    assert factor["unticked"] == ["c:T cell"], "the same ids: the choice carries over, in the grouping's factor"
    _drawn(page)
    assert page.evaluate(GROUPS, TP) == n


def test_changing_groups_drops_the_choice(page, served):
    _open(page, served, {P: _plot(cellAxis={"type": "obs", "key": "cell_type", "unticked": ["c:T cell"]}, sections=[{"source": S1, "rows": "genes"}]),
                         S1: _sig(S1, "Markers", GENES[:3])}, open_ids=(P, S1))
    _drawn(page)
    keys = page.evaluate("(s) => [...document.querySelectorAll(s + ' .cgene-axis-key option')].map((o) => o.value).filter(Boolean)", TP)
    other = next(k for k in keys if k != "cell_type")
    page.select_option(f"{TP} .cgene-axis-key", other)
    until(page, f"(id) => window.PanelManager.getPanel(id).getConfig().cellAxis.key === '{other}'", P, timeout=30)
    assert "unticked" not in _config(page)["cellAxis"]


def _swap_to(page, fixed):
    page.click(f"{POP} [role=radio][data-fixed={'true' if fixed else 'false'}]")


def test_the_operators_example_in_the_pop_over_untick_two_swap_tick_one_swap_back_and_the_picture_never_moves(page, served):
    _open_grouping_plot(page, served)
    all_groups = page.evaluate(GROUPS, TP)
    page.click(LINK)
    page.wait_for_selector(POP)
    _untick(page, "B cell")
    _untick(page, "T cell")
    until(page, f"(s) => ({GROUPS})(s) === {all_groups - 2}", TP)
    assert _config(page)["cellAxis"]["unticked"] == ["c:B cell", "c:T cell"]
    assert "ticked" not in _config(page)["cellAxis"] and "fixed" not in _config(page)["cellAxis"]
    _swap_to(page, True)
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().cellAxis.fixed === true", P)
    axis = _config(page)["cellAxis"]
    assert axis["unticked"] == ["c:B cell", "c:T cell"] and len(axis["ticked"]) == all_groups - 2 and "levels" not in axis
    assert page.evaluate(GROUPS, TP) == all_groups - 2, "the swap does not change the picture"
    assert page.inner_text(LINK) == "Choose levels (fixed list) ▾"
    assert page.locator(f"{POP} .cgene-levels__pinned").count() == 1
    _untick(page, "B cell")        # the box is the toggle: this ticks B cell again
    until(page, f"(s) => ({GROUPS})(s) === {all_groups - 1}", TP)
    axis = _config(page)["cellAxis"]
    assert axis["unticked"] == ["c:T cell"] and "c:B cell" in axis["ticked"]
    # the three keys survive a link round trip, and the picture is the same after a swap back and forth
    link = page.evaluate("() => window.PanelManager.saveLayout().panelConfigs")
    assert link[P]["cellAxis"]["fixed"] is True
    _swap_to(page, False)
    until(page, "(id) => !window.PanelManager.getPanel(id).getConfig().cellAxis.fixed", P)
    assert page.evaluate(GROUPS, TP) == all_groups - 1
    _swap_to(page, True)
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().cellAxis.fixed === true", P)
    assert page.evaluate(GROUPS, TP) == all_groups - 1


# ---- over the level limit (Amendment 3d): the server's `limits.groups` is lowered to 2, so it refuses the small fixture's cell_type
from annzarro.tests.browser.test_cell_gene_box_cells import _serve_limits  # noqa: E402


@pytest.fixture
def served_few_levels(tmp_path_factory):
    proc, root, store = _serve_limits(tmp_path_factory, "limits:\n  groups: 2\n")
    yield root, store
    proc.terminate()
    proc.wait(10)



def test_over_the_limit_the_row_is_inactive_choose_levels_lists_the_names_ticking_two_draws_two_and_under_the_limit_the_stored_mode_returns(page, served_few_levels):
    _open(page, served_few_levels, {P: _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}]), S1: _sig(S1, "Markers", GENES[:3])}, open_ids=(P, S1))
    until(page, "(s) => !document.querySelector(s + ' .cgene-inactive').hidden", TP)
    assert page.get_attribute(f"{TP} .cgene-panel", "data-state") == "empty", "not a refusal or failure state"
    assert page.locator(f"{TP} .ps-tag[data-tag='refused'], {TP} .cgene-message--error").count() == 0, "the server's refusal is shown as this state, not as an error"
    text = page.inner_text(f"{TP} .cgene-inactive__text")
    assert text.startswith("cell_type has ") and "More than 2 can't be drawn; choose a subset." in text
    assert page.inner_text(LINK) == "⚠ Choose levels ▾"
    page.click(LINK)
    page.wait_for_selector(f"{POP} .cgene-level__tick")
    assert "Fixed list (required)" in page.inner_text(f"{POP} .cgene-levels__pinned")
    assert "0 of at most 2 ticked" in page.inner_text(f"{POP} .cgene-levels__counter")
    assert page.locator(f"{POP} .cgene-levels__actions button", has_text="Tick all").is_disabled()
    assert page.locator(f"{POP} [role=radio]").evaluate_all("els => els.every(e => e.disabled)")
    _untick(page, "B cell")
    _untick(page, "T cell")
    until(page, f"(s) => ({GROUPS})(s) === 2", TP)
    assert _config(page)["cellAxis"].get("ticked") == ["c:B cell", "c:T cell"] and "fixed" not in _config(page)["cellAxis"], "a tick over the limit does not set fixed"
    assert page.locator(f"{POP} .cgene-level__tick input:not(:checked)").evaluate_all("els => els.every(e => e.disabled)"), "at the cap no more can be ticked"
    assert page.inner_text(LINK) == "Choose levels (fixed list) ▾"
    page.keyboard.press("Escape")
    link = page.evaluate("() => window.PanelManager.saveLayout().panelConfigs")
    assert link[P]["cellAxis"]["ticked"] == ["c:B cell", "c:T cell"]


# ---- a tick keeps the list where it was (0.9.8)
from annzarro.tests.browser.level_scroll import scroll_and_pick, click_box, assert_kept  # noqa: E402

SCROLLER = f"{POP} .az-levels__list"
ROW = f"{POP} .cgene-level"


def _open_sample_levels(page, served):
    _open_with(page, served, {"type": "obs", "key": "sample"})
    page.click(LINK)
    page.wait_for_selector(f"{POP} .cgene-level")


def test_unticking_two_neighbouring_levels_keeps_the_list_scrolled_and_the_focus(page, served):
    _open_sample_levels(page, served)
    top, ids = scroll_and_pick(page, SCROLLER, ROW)
    done = []
    for id_ in ids:
        click_box(page, ROW, id_)
        done.append(id_)
        until(page, "(want) => { const u = window.PanelManager.getPanel('%s').getConfig().cellAxis.unticked || []; return want.every((i) => u.includes(i)); }" % P, done)
        _drawn(page)
        assert_kept(page, SCROLLER, ROW, id_, top)


def test_typing_in_the_search_starts_the_list_at_the_top_and_opening_does_too(page, served):
    _open_with(page, served, {"type": "obs", "key": "many"})
    page.click(LINK)
    page.wait_for_selector(f"{POP} .cgene-levels__search")
    assert page.evaluate("(s) => document.querySelector(s).scrollTop", SCROLLER) == 0
    top, _ids = scroll_and_pick(page, SCROLLER, ROW)
    page.fill(f"{POP} .cgene-levels__search", "m00")
    until(page, "([s, f]) => { const l = document.querySelector(s); return l && l.scrollTop === 0 && document.querySelector(f).value === 'm00'; }", [SCROLLER, f"{POP} .cgene-levels__search"])
    assert page.evaluate("() => document.activeElement.classList.contains('cgene-levels__search')"), "the search keeps the focus"
    # closed and opened again: at the top
    page.keyboard.press("Escape")
    page.click(LINK)
    page.wait_for_selector(f"{POP} .cgene-level")
    assert page.evaluate("(s) => document.querySelector(s).scrollTop", SCROLLER) == 0


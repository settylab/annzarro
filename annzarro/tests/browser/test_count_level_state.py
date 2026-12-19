"""A Count Plot input remembers its level choices and says what a new level does (design-091-cgene-levels Amendments 2 to 3c), in a real browser.

On the 6-type cell_type column of the grouping fixture:

- unticking a level writes `unticked` only; the New levels control swaps to a fixed list (`fixed`, `ticked` the levels shown) and back with the
  picture unchanged, the link says "(fixed list)" and the pinned line is in the list;
- a level never seen follows the mode: drawn by default, left out in a fixed list;
- an older link's `levels` reads as a fixed list, is not rewritten when opened, and the first tick replaces it by the new keys;
- a remembered level the data lacks is listed under its state and Forget all removes them.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402

served = cc.served
page = cc.page
CC, S = cc.CC, cc.S
POP = "[data-popover='levels']"
TYPES = ["B cell", "Dendritic", "Monocyte", "NK cell", "Platelet", "T cell"]


def _open(page, served, **x):
    cc._open(page, served, {CC: cc._count(mode="bar", x={**cc.CELL_TYPE, **x})})
    cc._drawn(page, "bar")


def _ticks(page):
    return cc._plot(page)["layout"]["xaxis"].get("ticktext")


def _x(page):
    return cc._config(page)["x"]


def _open_levels(page):
    page.click(f"{S} [data-row='x'] .ccnt-choose")
    page.wait_for_selector(f"{POP} .ccnt-level")


def _link(page):
    return page.inner_text(f"{S} [data-row='x'] .ccnt-choose").strip()


def _mode(page, fixed):
    page.click(f"{POP} .ccnt-levels__mode [data-fixed='{'true' if fixed else 'false'}']")


def test_swapping_the_mode_keeps_the_picture_and_the_link_and_the_list_say_it(page, served):
    _open(page, served)
    _open_levels(page)
    page.click(f"{POP} .ccnt-level[data-id='c:Dendritic'] input[type=checkbox]")
    cc._drawn(page, "bar", "Array.isArray(c.x.unticked)")
    shown = _ticks(page)
    assert "Dendritic" not in shown and _x(page)["unticked"] == ["c:Dendritic"]
    assert not {"levels", "ticked", "fixed"} & set(_x(page)), "a tick writes the unticked set only"
    assert _link(page) == "Choose levels ▾" and page.locator(f"{POP} .ccnt-levels__pinned").count() == 0
    _mode(page, True)
    cc._drawn(page, "bar", "c.x.fixed === true")
    x = _x(page)
    assert x["unticked"] == ["c:Dendritic"] and set(x["ticked"]) == {f"c:{t}" for t in TYPES if t != "Dendritic"} and "levels" not in x
    assert _ticks(page) == shown, "the picture does not change"
    assert _link(page) == "Choose levels (fixed list) ▾"
    assert "Fixed list" in page.inner_text(f"{POP} .ccnt-levels__pinned")
    assert page.get_attribute(f"{POP} .ccnt-levels__mode [data-fixed='true']", "aria-checked") == "true"
    _mode(page, False)
    cc._drawn(page, "bar", "c.x.fixed === undefined")
    assert _ticks(page) == shown and _link(page) == "Choose levels ▾"
    assert _x(page)["unticked"] == ["c:Dendritic"] and len(_x(page)["ticked"]) == 5, "nothing is dropped at a swap"


def test_a_level_never_seen_is_drawn_by_default_and_left_out_in_a_fixed_list(page, served):
    # two types remembered; the other four were never seen by this plot
    _open(page, served, unticked=["c:B cell"])
    ticks = _ticks(page)
    assert "B cell" not in ticks and {"Dendritic", "Monocyte", "NK cell", "Platelet", "T cell"} <= set(ticks), "the levels the plot never saw are drawn"
    _open(page, served, fixed=True, ticked=["c:B cell", "c:T cell"])
    ticks = _ticks(page)
    assert {"B cell", "T cell"} <= set(ticks) and not {"Dendritic", "Monocyte", "NK cell", "Platelet"} & set(ticks), "a fixed list draws what it lists"


def test_an_older_links_levels_is_a_fixed_list_that_is_not_rewritten_until_the_choice_changes(page, served):
    _open(page, served, levels=["c:T cell", "c:B cell"])
    assert "levels" in _x(page) and not {"ticked", "unticked", "fixed"} & set(_x(page)), "opening writes nothing"
    assert _link(page) == "Choose levels (fixed list) ▾"
    assert "NK cell" not in _ticks(page)
    _open_levels(page)
    assert page.get_attribute(f"{POP} .ccnt-levels__mode [data-fixed='true']", "aria-checked") == "true"
    page.click(f"{POP} .ccnt-level[data-id='c:NK cell'] input[type=checkbox]")
    cc._drawn(page, "bar", "c.x.ticked !== undefined")
    x = _x(page)
    assert "levels" not in x and x["fixed"] is True and set(x["ticked"]) == {"c:T cell", "c:B cell", "c:NK cell"}
    assert "NK cell" in _ticks(page)


def test_a_remembered_level_the_data_lacks_is_listed_with_its_state_and_forget_removes_it(page, served):
    _open(page, served, unticked=["c:Gone", "c:B cell"], ticked=["c:Never"])
    _open_levels(page)
    rows = page.evaluate("() => [...document.querySelectorAll(\"[data-popover='levels'] .ccnt-levels__absent-row\")].map((r) => [r.dataset.id, r.textContent.trim()])")
    assert sorted(r[0] for r in rows) == ["c:Gone", "c:Never"], "a level that exists (B cell) is not listed there"
    text = dict(rows)
    assert "unticked, not in this dataset" in text["c:Gone"] and "ticked, not in this dataset" in text["c:Never"]
    assert "B cell" not in _ticks(page) and "Gone" not in "".join(_ticks(page))
    page.click(f"{POP} .ccnt-levels__forget-all")
    cc._drawn(page, "bar", "c.x.ticked === undefined")
    assert _x(page)["unticked"] == ["c:B cell"]
    assert page.locator(f"{POP} .ccnt-levels__absent").count() == 0


# ---- a tick keeps the list where it was (0.9.8)
from annzarro.tests.browser.level_scroll import scroll_and_pick, click_box, assert_kept  # noqa: E402

SCROLLER = f"{POP} .az-levels__list"
ROW = f"{POP} .ccnt-level"


def test_unticking_two_neighbouring_levels_keeps_the_list_scrolled_and_the_focus(page, served):
    _open(page, served, source={"type": "obs", "key": "sample"})
    _open_levels(page)
    top, ids = scroll_and_pick(page, SCROLLER, ROW)
    done = []
    for id_ in ids:
        click_box(page, ROW, id_)
        done.append(id_)
        cc._drawn(page, "bar", f"{done!r}.every((i) => (c.x.unticked || []).includes(i))")
        assert_kept(page, SCROLLER, ROW, id_, top, in_view=ids[1] if id_ == ids[0] else False)      # an unticked level moves to the end of the list; its neighbour stays


def test_the_list_keeps_its_place_when_the_plots_reply_arrives_later(page, served):
    _open(page, served, source={"type": "obs", "key": "sample"})
    _open_levels(page)
    top, (first, second) = scroll_and_pick(page, SCROLLER, ROW)
    held, gate = [], {"open": False}
    page.route("**/data/cell_groups*", lambda route: route.continue_() if gate["open"] else held.append(route))      # the reply is held until the test lets it go
    with page.expect_request("**/data/cell_groups*"):                         # the tick asks the plot again
        click_box(page, ROW, first)
    assert_kept(page, SCROLLER, ROW, first, top, in_view=second)             # the paint before the reply
    gate["open"] = True
    for route in held:
        route.continue_()
    cc._drawn(page, "bar", f"({first!r}) && (c.x.unticked || []).includes({first!r})")
    assert_kept(page, SCROLLER, ROW, first, top, in_view=second)             # the paint after it
    click_box(page, ROW, second)
    cc._drawn(page, "bar", f"(c.x.unticked || []).includes({second!r})")
    assert_kept(page, SCROLLER, ROW, second, top, in_view=False)

"""A pie of several rings, one per factor of a grouping (Cell Count Plot), in a real browser: the rings' radii as drawn, the hover
through the holes of the rings outside, the Slices select and its reasons, and the link.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

served = cc.served
page = cc.page
CC, GA, S = cc.CC, cc.GA, cc.S
BY = {"source": {"type": "cell-group", "key": GA}}
TWO = {"id": GA, "title": "Cell types by condition", "version": 1, "partitionings": [cc.CELL_TYPE, cc.CONDITION]}
ONE = {"id": GA, "title": "Cell types", "version": 1, "partitionings": [cc.CELL_TYPE]}

# each pie trace's box (a whole circle) in page pixels: the rings, in the order Plotly drew them
RINGS = """(s) => [...document.querySelectorAll(s + ' .ccnt-plot .pielayer .trace')].map((t) => {
    const r = t.getBoundingClientRect();
    return { r: r.width / 2, cx: r.left + r.width / 2, cy: r.top + r.height / 2 };
})"""


def _shot(page, name):
    folder = os.environ.get("ANNZARRO_SHOTS")
    if folder:
        os.makedirs(folder, exist_ok=True)
        page.locator(S).screenshot(path=os.path.join(folder, name))


def _open(page, served, rings=None, grouping=TWO, **config):
    count = cc._count(mode="pie", x=BY, **config)
    if rings:
        count["rings"] = rings
    cc._open(page, served, {CC: count, GA: grouping}, open_ids=(CC, GA))
    cc._drawn(page, "pie")


def _rings(page, n):
    until(page, "([s, n]) => document.querySelectorAll(s + ' .ccnt-plot .pielayer .trace').length === n", [S, n])
    return page.evaluate(RINGS, S)


def _config(page):
    return cc._config(page)


def test_rings_by_factor_draw_two_rings_at_the_radii_the_figure_asks_for_and_undo_returns_the_pie(page, served):
    _open(page, served)
    assert len(_rings(page, 1)) == 1
    page.select_option(f"{S} .ccnt-rings", "factors")
    cc._drawn(page, "pie", "c.rings && c.rings.by === 'factors'")
    rings = _rings(page, 2)
    _shot(page, "rings-two.png")
    # no hole, equal widths: the core's radius is half the outer ring's
    assert abs(rings[0]["r"] / rings[1]["r"] - 0.5) < 1.5 / rings[1]["r"], rings
    assert abs(rings[0]["cx"] - rings[1]["cx"]) < 1 and abs(rings[0]["cy"] - rings[1]["cy"]) < 1
    before = rings[1]["r"]
    # another shape of the panel: the same proportions at another size
    page.set_viewport_size({"width": 900, "height": 1100})
    until(page, "([s, r]) => { const t = [...document.querySelectorAll(s + ' .ccnt-plot .pielayer .trace')]; return t.length === 2 && Math.abs(t[1].getBoundingClientRect().width / 2 - r) > 5; }", [S, before])
    small = page.evaluate(RINGS, S)
    assert abs(small[0]["r"] / small[1]["r"] - 0.5) < 1.5 / small[1]["r"], small
    # one Undo returns the single pie
    page.click(f"{S} .ccnt-undo")
    cc._drawn(page, "pie", "!c.rings")
    assert len(_rings(page, 1)) == 1
    assert page.evaluate("(s) => document.querySelector(s + ' .ccnt-rings').value", S) == "groups"


def test_the_core_is_hovered_through_the_hole_of_the_ring_outside_it(page, served):
    _open(page, served, rings={"by": "factors"})
    rings = _rings(page, 2)
    core = rings[0]
    # a point inside the core, up and to the right of the centre (the core's first slice covers 12 o'clock to 150 degrees)
    page.mouse.move(core["cx"] + 0.5 * core["r"] * 0.7, core["cy"] - 0.5 * core["r"] * 0.7)
    page.mouse.move(core["cx"] + 0.5 * core["r"] * 0.7 + 1, core["cy"] - 0.5 * core["r"] * 0.7)
    until(page, "(s) => !!document.querySelector(s + ' .hoverlayer .hovertext')", S)
    text = page.evaluate("(s) => document.querySelector(s + ' .hoverlayer .hovertext').textContent", S)
    print("CORE HOVER", repr(text))
    assert text.startswith("cell_type: ") and "Cells: " in text and "condition" not in text, f"the core is one factor deep: {text}"
    # a point in the outer ring says both factors
    outer = rings[1]
    page.mouse.move(outer["cx"] + 0.75 * outer["r"] * 0.7, outer["cy"] - 0.75 * outer["r"] * 0.7)
    page.mouse.move(outer["cx"] + 0.75 * outer["r"] * 0.7 + 1, outer["cy"] - 0.75 * outer["r"] * 0.7)
    until(page, "(s) => /condition: /.test(document.querySelector(s + ' .hoverlayer .hovertext')?.textContent || '')", S)
    both = page.evaluate("(s) => document.querySelector(s + ' .hoverlayer .hovertext').textContent", S)
    print("OUTER HOVER", repr(both))
    assert both.startswith("cell_type: ") and "Fraction of " in both, both


def test_a_link_with_rings_reloads_as_rings_a_one_factor_grouping_refuses_them_and_a_column_has_no_select(page, served):
    _open(page, served, rings={"by": "factors", "groups": True})
    assert len(_rings(page, 3)) == 3
    assert page.evaluate("(s) => document.querySelector(s + ' .ccnt-rings').value", S) == "factors-groups"
    assert page.inner_text(f"{S} .ccnt-row--labels label:has(.ccnt-ring)").strip() == "Hole"
    # one factor: the ring entries are greyed with their reason, and the pie is the one it always was
    _open(page, served, rings={"by": "factors"}, grouping=ONE)
    assert len(_rings(page, 1)) == 1
    disabled = page.evaluate("(s) => [...document.querySelectorAll(s + ' .ccnt-rings option')].map((o) => [o.value, o.disabled, o.title])", S)
    assert disabled[0][:2] == ["groups", False]
    assert all(d[1] and "has one factor" in d[2] for d in disabled[1:]), disabled
    # a column on Slices: no select
    cc._open(page, served, {CC: cc._count(mode="pie", x=cc.CELL_TYPE)})
    cc._drawn(page, "pie")
    assert not page.is_visible(f"{S} .ccnt-rings")

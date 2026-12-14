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


def _preset(page, name):
    """Open the Rings menu and click a preset."""
    if not page.is_visible("[data-popover='rings']"):
        page.click(f"{S} .ccnt-rings-list")
        page.wait_for_selector("[data-popover='rings']")
    page.click(f"[data-popover='rings'] .ccnt-ring-preset[data-preset='{name}']")


def _pressed(page):
    """The preset pressed in the open Rings menu (None when the list was edited away from all three)."""
    if not page.is_visible("[data-popover='rings']"):
        page.click(f"{S} .ccnt-rings-list")
        page.wait_for_selector("[data-popover='rings']")
    return page.evaluate("() => (document.querySelector(\"[data-popover='rings'] .ccnt-ring-preset[aria-pressed='true']\") || { dataset: {} }).dataset.preset || null")


def _rings(page, n):
    until(page, "([s, n]) => document.querySelectorAll(s + ' .ccnt-plot .pielayer .trace').length === n", [S, n])
    return page.evaluate(RINGS, S)


def _config(page):
    return cc._config(page)


def test_rings_by_factor_draw_two_rings_at_the_radii_the_figure_asks_for_and_undo_returns_the_pie(page, served):
    _open(page, served)
    assert len(_rings(page, 1)) == 1
    _preset(page, "factors")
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
    assert _pressed(page) == "groups"


def test_the_core_is_hovered_through_the_hole_of_the_ring_outside_it(page, served):
    _open(page, served, rings={"by": "factors"})
    rings = _rings(page, 2)
    core = rings[0]
    # a point inside the core, up and to the right of the centre (the core's first slice covers 12 o'clock to 150 degrees)
    page.mouse.move(core["cx"] + 0.5 * core["r"] * 0.7, core["cy"] - 0.5 * core["r"] * 0.7)
    page.mouse.move(core["cx"] + 0.5 * core["r"] * 0.7 + 1, core["cy"] - 0.5 * core["r"] * 0.7)
    until(page, "(s) => !!document.querySelector(s + ' .hoverlayer .hovertext')", S)
    text = page.evaluate("(s) => document.querySelector(s + ' .hoverlayer .hovertext').textContent", S)
    assert text.startswith("cell_type: ") and "Cells: " in text and "condition" not in text, f"the core is one factor deep: {text}"
    # a point in the outer ring says both factors
    outer = rings[1]
    page.mouse.move(outer["cx"] + 0.75 * outer["r"] * 0.7, outer["cy"] - 0.75 * outer["r"] * 0.7)
    page.mouse.move(outer["cx"] + 0.75 * outer["r"] * 0.7 + 1, outer["cy"] - 0.75 * outer["r"] * 0.7)
    until(page, "(s) => /condition: /.test(document.querySelector(s + ' .hoverlayer .hovertext')?.textContent || '')", S)
    both = page.evaluate("(s) => document.querySelector(s + ' .hoverlayer .hovertext').textContent", S)
    assert both.startswith("cell_type: ") and "Fraction of " in both, both


def test_a_link_with_rings_reloads_as_rings_a_one_factor_grouping_refuses_them_and_a_column_has_no_select(page, served):
    _open(page, served, rings={"by": "factors", "groups": True})
    assert len(_rings(page, 3)) == 3
    assert _pressed(page) == "factors-groups"
    assert page.inner_text(f"{S} .ccnt-row--labels label:has(.ccnt-ring)").strip() == "Hole"
    # one factor: the Rings menu is greyed with its reason, and the pie is the one it always was
    _open(page, served, rings={"by": "factors"}, grouping=ONE)
    assert len(_rings(page, 1)) == 1
    assert page.is_disabled(f"{S} .ccnt-rings-list")
    assert page.get_attribute(f"{S} .ccnt-rings-list", "title") == "'Cell types' has one factor: its groups are the only ring."
    # a column on Slices: no Rings menu
    cc._open(page, served, {CC: cc._count(mode="pie", x=cc.CELL_TYPE)})
    cc._drawn(page, "pie")
    assert not page.is_visible(f"{S} .ccnt-rings-list")


# ------------------------------------------------------------------ Plot Options

POP = "[data-popover='plot-options']"
LEGEND = """(s) => [...document.querySelectorAll(s + ' .ccnt-plot .legend .traces')].map((t) => t.querySelector('text').textContent.trim())"""
SLICES = "(s) => document.querySelectorAll(s + ' .ccnt-plot .pielayer .slice').length"
DATA = "(s) => document.querySelector(s + ' .ccnt-plot').data.filter((t) => t.type === 'pie').map((t) => ({ hole: t.hole, labels: t.labels, colors: t.marker.colors, values: t.values }))"


def _options(page, section):
    if not page.is_visible(POP):
        page.click(f"{S} .ccnt-options-btn")
        page.wait_for_selector(POP)
    page.evaluate("(id) => { const d = document.querySelector(`[data-popover='plot-options'] details[data-section='${id}']`); if (!d.open) d.querySelector('summary').click(); }", section)


def _set(page, option, value):
    page.fill(f"{POP} [data-option='{option}']", str(value))
    page.press(f"{POP} [data-option='{option}']", "Enter")


def test_the_legend_has_a_heading_per_factor_ring_legends_off_keeps_the_outer_ring_and_an_entry_hides_no_slice(page, served):
    _open(page, served, rings={"by": "factors"})
    until(page, "(s) => document.querySelectorAll(s + ' .ccnt-plot .legend .traces').length === 10", S)
    names = page.evaluate(LEGEND, S)
    # cell_type (6 levels), condition (2): a heading before each factor's levels
    assert names[0] == "cell_type" and names[7] == "condition" and names[-2:] == ["ctrl", "treated"], names
    slices = page.evaluate(SLICES, S)
    page.locator(f"{S} .ccnt-plot .legend .traces").nth(1).click()
    page.locator(f"{S} .ccnt-plot .legend .traces").nth(8).click()
    assert page.evaluate(SLICES, S) == slices, "a legend entry of a ring is inert: hiding is Choose levels' job"
    _shot(page, "rings-legend.png")
    _options(page, "legend")
    page.uncheck(f"{POP} [data-option='ringLegend']")
    until(page, "(s) => document.querySelectorAll(s + ' .ccnt-plot .legend .traces').length === 2", S)
    assert page.evaluate(LEGEND, S) == ["ctrl", "treated"], "the outermost ring's entries, no heading"
    assert cc._config(page)["rings"]["legend"] is False
    page.click(f"{S} .ccnt-undo")
    until(page, "(s) => document.querySelectorAll(s + ' .ccnt-plot .legend .traces').length === 10", S)


def test_ring_widths_and_hole_size_move_the_radii_and_are_greyed_with_their_reason_where_they_do_not_apply(page, served):
    _open(page, served, rings={"by": "factors"})
    _options(page, "panel:pie")
    assert page.is_disabled(f"{POP} [data-option='holeSize']")
    assert page.get_attribute(f"{POP} [data-option='holeSize']", "title") == "Turn on Hole."
    assert page.is_enabled(f"{POP} [data-option='ringRatio']")
    assert page.is_disabled(f"{POP} [data-option='ringGap']")
    assert page.get_attribute(f"{POP} [data-option='ringGap']", "title") == "This pie has no groups ring."
    # Ring widths 2: the outer ring is twice as wide as the core, so the core reaches a third of the radius
    _set(page, "ringRatio", 2)
    cc._drawn(page, "pie", "c.rings && c.rings.ratio === 2")
    until(page, "([s]) => { const t = [...document.querySelectorAll(s + ' .ccnt-plot .pielayer .trace')]; return t.length === 2 && Math.abs(t[0].getBoundingClientRect().width / t[1].getBoundingClientRect().width - 1 / 3) < 0.01; }", [S])
    # the Hole on, its size 30: the hole of each ring is its inner radius over its outer
    page.check(f"{S} .ccnt-ring")
    cc._drawn(page, "pie", "c.ring === true")
    _options(page, "panel:pie")
    assert page.is_enabled(f"{POP} [data-option='holeSize']")
    _set(page, "holeSize", 30)
    cc._drawn(page, "pie", "c.hole === 30")
    until(page, "([s]) => { const t = [...document.querySelectorAll(s + ' .ccnt-plot .pielayer .trace')]; return t.length === 2 && Math.abs(t[0].getBoundingClientRect().width / t[1].getBoundingClientRect().width - (0.3 + 0.7 / 3)) < 0.01; }", [S])
    holes = [d["hole"] for d in page.evaluate(DATA, S)]
    assert abs(holes[0] - 0.3 / (0.3 + 0.7 / 3)) < 1e-9 and abs(holes[1] - (0.3 + 0.7 / 3)) < 1e-9, holes
    # the single pie: Ring widths is greyed and says why, Hole size still acts
    _preset(page, "groups")
    cc._drawn(page, "pie", "!c.rings || !c.rings.by")
    _options(page, "panel:pie")
    assert page.is_disabled(f"{POP} [data-option='ringRatio']")
    assert page.get_attribute(f"{POP} [data-option='ringRatio']", "title") == "This pie has one ring."
    assert page.evaluate(DATA, S)[0]["hole"] == 0.3


def test_the_exported_svg_holds_both_rings_and_the_names(page, served):
    _open(page, served, rings={"by": "factors"}, labels="count", names=True)
    until(page, "(s) => document.querySelectorAll(s + ' .ccnt-plot .annotation-text-g text').length > 3", S)
    svg = page.evaluate("""async (s) => { const X = await import('/static/js/utils/plot-export.js');
        const raw = String(await X.exportImageData(document.querySelector(s + ' .ccnt-plot'), 'full', { format: 'svg', width: 700, height: 700, scale: 1 }));
        return (raw.startsWith('data:') ? decodeURIComponent(raw.slice(raw.indexOf(',') + 1)) : raw); }""", S)
    # two traces (the rings) in the pie layer, 6 slices in the core and 12 in the outer ring
    assert svg.count('class="trace"') == 2 and svg.count('class="slice"') == 18, (svg.count('class="trace"'), svg.count('class="slice"'))
    text = svg.replace("\n", " ")
    for word in ("B cell", "ctrl"):
        assert word in text, word


# ------------------------------------------------------------------ the groups ring

SLICE_AT = """([s, r, deg]) => {
    const plot = document.querySelector(s + ' .ccnt-plot');
    const t = [...plot.querySelectorAll('.pielayer .trace')].pop().getBoundingClientRect();
    const R = t.width / 2, cx = t.left + R, cy = t.top + R;
    const a = deg * Math.PI / 180;
    const e = document.elementFromPoint(cx + r * R * Math.sin(a), cy - r * R * Math.cos(a));
    return !!(e && e.closest && e.closest('.pielayer .slice'));
}"""


def _band(page):
    """The width of the empty band before the outermost ring, as a fraction of the radius, scanned along one ray."""
    gone = [r / 1000 for r in range(400, 900, 2)
            if not page.evaluate(SLICE_AT, [S, r / 1000, 47])]
    return (max(gone) - min(gone) + 0.002) if gone else 0.0


def test_the_groups_ring_is_the_third_ring_in_the_groups_colours_with_a_gap_of_three_percent_and_each_choice_is_one_undo_step(page, served):
    _open(page, served)
    single = page.evaluate(DATA, S)[0]
    _preset(page, "factors-groups")
    cc._drawn(page, "pie", "c.rings && c.rings.groups === true")
    rings = _rings(page, 3)
    assert len(rings) == 3
    data = page.evaluate(DATA, S)
    # the outer ring holds the same groups with the same cells; its default colours continue after the factor rings (cell_type 6 steps,
    # condition 2), where the single pie's start at the first
    default = page.evaluate("async () => { const C = await import('/static/js/panels/plot-utilities/colors.js'); return C.groupColours(64); }")
    assert sorted(data[2]["values"]) == sorted(single["values"])
    assert sorted(single["colors"]) == sorted(default[:len(single["colors"])])
    assert sorted(data[2]["colors"]) == sorted(default[8:8 + len(data[2]["colors"])])
    _shot(page, "rings-groups.png")
    # the empty band between rings 2 and 3 is 3% of the radius and no slice is under it; no band elsewhere
    band = _band(page)
    assert abs(band - 0.03) < 0.01, band
    # Gap 0 closes it
    _options(page, "panel:pie")
    assert page.is_enabled(f"{POP} [data-option='ringGap']")
    _set(page, "ringGap", 0)
    cc._drawn(page, "pie", "c.rings && c.rings.gap === 0")
    assert _band(page) == 0.0
    # the legend's last section lists the groups under the grouping's title
    names = page.evaluate(LEGEND, S)
    at = names.index("Cell types by condition")
    assert len(names) - at - 1 == len(data[2]["values"]), names
    # each choice is one undo step: the gap, then the select, then the select again
    page.click(f"{S} .ccnt-undo")
    cc._drawn(page, "pie", "c.rings && c.rings.gap === undefined")
    page.click(f"{S} .ccnt-undo")
    cc._drawn(page, "pie", "!c.rings")
    assert len(_rings(page, 1)) == 1


# ------------------------------------------------------------------ the ring list

LIST = "[data-popover='rings']"
FIRST = "(s) => { const t = document.querySelector(s + ' .ccnt-plot').data.filter((p) => p.type === 'pie'); return { rings: t.length, core: t[0].labels.length }; }"


def _list(page):
    if not page.is_visible(LIST):
        page.click(f"{S} .ccnt-rings-list")
        page.wait_for_selector(LIST)


def test_the_ring_list_unticks_and_reorders_the_factors_one_undo_step_each_and_keeps_one_ring(page, served):
    _open(page, served, rings={"by": "factors"})
    assert page.is_visible(f"{S} .ccnt-rings-list")
    page.click(f"{S} .ccnt-rings-list")
    page.wait_for_selector(LIST)
    rows = page.evaluate("() => [...document.querySelectorAll(\"[data-popover='rings'] .ccnt-ring-row[data-factor]\")].map((r) => [r.dataset.factor, r.dataset.ring])")
    assert rows == [["0", "1"], ["1", "2"]], rows
    core = page.evaluate(FIRST, S)["core"]
    # condition inward: it becomes the core (2 slices), stored as the sources in ring order
    page.click(f"{LIST} .ccnt-ring-row[data-factor='1'] .ccnt-ring-move--in")
    cc._drawn(page, "pie", "c.rings && c.rings.factors && c.rings.factors[0].key === 'condition'")
    until(page, "([s]) => document.querySelector(s + ' .ccnt-plot').data.filter((p) => p.type === 'pie')[0].labels.length === 2", [S])
    assert [f["key"] for f in cc._config(page)["rings"]["factors"]] == ["condition", "cell_type"]
    _shot(page, "rings-reordered.png")
    # one undo step back to the grouping's order: nothing stored
    page.click(f"{S} .ccnt-undo")
    cc._drawn(page, "pie", "c.rings && !c.rings.factors")
    assert page.evaluate(FIRST, S)["core"] == core
    # untick the second factor: a pie of the first alone
    _list(page)
    page.click(f"{LIST} .ccnt-ring-tick[data-factor='1']")
    cc._drawn(page, "pie", "c.rings && c.rings.factors && c.rings.factors.length === 1")
    until(page, "([s]) => document.querySelector(s + ' .ccnt-plot').data.filter((p) => p.type === 'pie').length === 1", [S])
    # the last ring cannot be unticked: it says why and the config is as it was
    page.click(f"{LIST} .ccnt-ring-tick[data-factor='0']")
    until(page, "() => document.querySelector(\"[data-popover='rings'] .ccnt-ring-note\").textContent === 'A pie needs one ring.'")
    assert len(cc._config(page)["rings"]["factors"]) == 1
    assert page.is_checked(f"{LIST} .ccnt-ring-tick[data-factor='0']")
    # All factors: one step
    _list(page)
    page.click(f"{LIST} .ccnt-ring-preset[data-preset='factors']")
    cc._drawn(page, "pie", "c.rings && !c.rings.factors")
    until(page, "([s]) => document.querySelector(s + ' .ccnt-plot').data.filter((p) => p.type === 'pie').length === 2", [S])
    page.click(f"{S} .ccnt-undo")
    cc._drawn(page, "pie", "c.rings && c.rings.factors && c.rings.factors.length === 1")
    # the Groups row ticks the groups ring; the list is then no preset
    _list(page)
    page.click(f"{LIST} .ccnt-ring-groups")
    cc._drawn(page, "pie", "c.rings && c.rings.groups === true")
    assert _pressed(page) is None


# ------------------------------------------------------------------ the link from the Cell Grouping panel

GROUPING = f".tile[data-tile-id=\"{GA}\"]"
LINK = f"{GROUPING} .cgg__ring-pie"
PLOTS = "() => window.PanelManager.getActivePanels().filter((p) => p.getType() === 'cell-count').map((p) => p.getId())"


def _grouping_only(page, served, grouping):
    cc._goto_fresh(page, cc._url(served, [GA], {GA: grouping}))
    page.wait_for_selector(LINK, state="visible", timeout=30000)


def test_the_ring_pie_link_opens_a_ring_pie_beside_the_grouping_then_shows_it_and_opens_a_new_one_after_a_mode_change(page, served):
    _grouping_only(page, served, TWO)
    assert page.is_enabled(LINK)
    assert page.evaluate(PLOTS) == []
    page.click(LINK)
    until(page, "() => window.PanelManager.getActivePanels().filter((p) => p.getType() === 'cell-count').length === 1")
    plot = page.evaluate(PLOTS)[0]
    until(page, "(id) => { const p = window.PanelManager.getPanel(id); return document.querySelectorAll(`.tile[data-tile-id='${id}'] .ccnt-plot .pielayer .trace`).length === 3; }", plot)
    config = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig()", plot)
    assert config["mode"] == "pie" and config["rings"] == {"by": "factors", "groups": True} and config["x"]["source"]["key"] == GA, config
    # beside the grouping: the same row of the layout
    boxes = page.evaluate("([a, b]) => [a, b].map((id) => { const r = document.querySelector(`.tile[data-tile-id='${id}']`).getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })", [GA, plot])
    assert boxes[0][2] <= boxes[1][0] + 2 or boxes[1][2] <= boxes[0][0] + 2, boxes
    # a second click opens nothing and shows the plot: its tile is marked and its title focused (PanelManager.revealPanel)
    page.evaluate("() => { document.querySelectorAll('.tile.tile-revealed').forEach((t) => t.classList.remove('tile-revealed')); }")
    page.click(LINK)
    until(page, "(id) => !!document.querySelector(`.tile[data-tile-id='${id}'].tile-revealed`)", plot)
    assert len(page.evaluate(PLOTS)) == 1
    assert page.evaluate("(id) => document.activeElement === document.querySelector(`.tile[data-tile-id='${id}'] .tile-title`)", plot)
    # a look edit keeps it the grouping's ring pie
    page.evaluate("(id) => window.PanelManager.getPanel(id).updateConfig({ ...window.PanelManager.getPanel(id).getConfig(), ring: true })", plot)
    page.click(LINK)
    assert len(page.evaluate(PLOTS)) == 1
    # switched to Bar, it is not: a click opens a new one
    page.evaluate("([id, ga]) => window.PanelManager.getPanel(id).updateConfig({ version: 1, mode: 'bar', x: { source: { type: 'cell-group', key: ga } } })", [plot, GA])
    page.click(LINK)
    until(page, "() => window.PanelManager.getActivePanels().filter((p) => p.getType() === 'cell-count').length === 2")


def test_the_ring_pie_link_is_disabled_with_its_sentence_for_a_grouping_of_one_factor(page, served):
    _grouping_only(page, served, ONE)
    assert page.is_disabled(LINK)
    assert page.get_attribute(LINK, "title") == "'Cell types' has one factor: its groups are the only ring."
    assert page.inner_text(LINK) == "Ring pie"


# ------------------------------------------------------------------ the Rings menu: presets and fit

def test_each_preset_draws_its_figure_and_is_one_undo_step_and_an_edit_leaves_none_pressed(page, served):
    _open(page, served)
    assert _pressed(page) == "groups"
    expect = {"factors": 2, "factors-groups": 3, "groups": 1}
    for name, rings in expect.items():
        _preset(page, name)
        until(page, "([s, n]) => document.querySelectorAll(s + ' .ccnt-plot .pielayer .trace').length === n", [S, rings])
        assert _pressed(page) == name
    # each was one undo step: three undos walk back to the single pie we began with
    page.click(f"{S} .ccnt-undo")
    until(page, "([s]) => document.querySelectorAll(s + ' .ccnt-plot .pielayer .trace').length === 3", [S])
    page.click(f"{S} .ccnt-undo")
    until(page, "([s]) => document.querySelectorAll(s + ' .ccnt-plot .pielayer .trace').length === 2", [S])
    page.click(f"{S} .ccnt-undo")
    until(page, "([s]) => document.querySelectorAll(s + ' .ccnt-plot .pielayer .trace').length === 1", [S])
    # an edit after a preset: no preset is pressed
    _preset(page, "factors-groups")
    cc._drawn(page, "pie", "c.rings && c.rings.groups === true")
    _list(page)
    page.click(f"{LIST} .ccnt-ring-row[data-factor='1'] .ccnt-ring-move--in")
    cc._drawn(page, "pie", "c.rings && c.rings.factors && c.rings.factors[0].key === 'condition'")
    assert _pressed(page) is None
    # Groups only: ticking a factor gives that ring and keeps Groups
    _list(page)
    page.click(f"{LIST} .ccnt-ring-preset[data-preset='groups']")
    cc._drawn(page, "pie", "!c.rings || !c.rings.by")
    _list(page)
    page.click(f"{LIST} .ccnt-ring-tick[data-factor='1']")
    cc._drawn(page, "pie", "c.rings && c.rings.groups === true && c.rings.factors && c.rings.factors.length === 1")
    assert len(_rings(page, 2)) == 2


def test_the_rings_trigger_sits_with_choose_levels_in_its_size_and_the_arrows_are_small_squares(page, served):
    _open(page, served, rings={"by": "factors"})
    style = """([s]) => {
        const a = document.querySelector(s + ' [data-input=x] .ccnt-choose:not(.ccnt-rings-list)');
        const b = document.querySelector(s + ' [data-input=x] .ccnt-rings-list');
        const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
        const ca = getComputedStyle(a), cb = getComputedStyle(b);
        return { top: [ra.top, rb.top], inExtra: !!b.closest('.ccnt-row__extra'), font: [ca.fontSize, cb.fontSize], pad: [ca.padding, cb.padding], deco: [ca.textDecorationLine, cb.textDecorationLine] };
    }"""
    got = page.evaluate(style, [S])
    assert abs(got["top"][0] - got["top"][1]) <= 2, got
    assert got["inExtra"] and got["font"][0] == got["font"][1] and got["pad"][0] == got["pad"][1] and got["deco"][0] == got["deco"][1], got
    _list(page)
    arrows = page.evaluate("""() => {
        const row = document.querySelector("[data-popover='rings'] .ccnt-ring-row[data-factor='0']");
        const [up, down] = [...row.querySelectorAll('.ccnt-ring-move')].map((b) => b.getBoundingClientRect());
        const label = row.querySelector('label').getBoundingClientRect();
        return { up: [up.width, up.height], down: [down.width, down.height], gap: down.left - up.right, labelGap: up.left - label.right };
    }""")
    assert arrows["up"] == [24, 24] and arrows["down"] == [24, 24], arrows
    assert abs(arrows["gap"] - 4) <= 1 and arrows["labelGap"] >= 3, arrows
    _shot(page, "rings-menu-open.png")


# ------------------------------------------------------------------ default colours that continue

COLOURS = """([s]) => { const t = document.querySelector(s + ' .ccnt-plot').data.filter((p) => p.type === 'pie'); return t.map((p) => p.marker.colors); }"""
LEGEND_COLOURS = """([s]) => [...document.querySelectorAll(s + ' .ccnt-plot .legend .traces')].map((t) => {
    const mark = t.querySelector('.legendpoints path');
    return mark && getComputedStyle(mark).fillOpacity !== '0' ? getComputedStyle(mark).fill : null; }).filter(Boolean)"""


def _rgb(hexcolour):
    h = hexcolour.lstrip("#")
    return f"rgb({int(h[0:2], 16)}, {int(h[2:4], 16)}, {int(h[4:6], 16)})"


def test_default_colours_continue_from_ring_to_ring_and_a_palette_set_in_the_grouping_shows_in_its_ring(page, served):
    _open(page, served, rings={"by": "factors", "groups": True})
    default = page.evaluate("async () => { const C = await import('/static/js/panels/plot-utilities/colors.js'); return C.groupColours(64); }")
    core, outer, groups = page.evaluate(COLOURS, [S])
    # cell_type has 6 steps, condition 2: the rings share no colour and each starts where the one inside it stopped
    assert core == default[:6] and outer[:2] == default[6:8], (core, outer)
    assert groups[0] == default[8], groups
    assert not (set(core) & set(outer)) and not (set(outer) & set(groups)) and not (set(core) & set(groups))
    # the legend's three sections hold the same colours as the slices
    legend = page.evaluate(LEGEND_COLOURS, [S])
    assert set(legend) == {_rgb(c) for c in set(core) | set(outer) | set(groups)}, legend
    # a palette on condition in the grouping: that ring shows it; the groups ring still continues after cell_type (6 steps), not after the palette
    edited = {**TWO, "partitionings": [cc.CELL_TYPE, {**cc.CONDITION, "colors": {"palette": "Set1"}}]}
    page.evaluate("(cfg) => window.PanelManager.getPanel('%s').setConfig(cfg)" % GA, edited)
    set1 = page.evaluate("async () => { const C = await import('/static/js/panels/plot-utilities/colors.js'); return C.groupColours(2, 'Set1'); }")
    until(page, "([s, c]) => { const t = document.querySelector(s + ' .ccnt-plot').data.filter((p) => p.type === 'pie'); return t[1].marker.colors[0] === c; }", [S, set1[0]])
    core2, outer2, groups2 = page.evaluate(COLOURS, [S])
    assert core2 == default[:6] and outer2[:2] == set1 and groups2[0] == default[6], (core2, outer2, groups2)

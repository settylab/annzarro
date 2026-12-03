"""A Venn's own controls in a real browser (operator, 0.8.0): "controlling the names and stats shown, and toggle enabling that
the area of the sections reflects the amount in them".

Served as test_count_sets.py serves it (the grouping fixture, 1,200 cells). Three sets (levels of a column, a condition
on a number, a boolean column) draw a Venn; then, each on the drawn page:

1.  Labels (Count and fraction, Count, Fraction, None) and Names: each draws what it says and is one Undo step; a value is
    stored only when it differs from its default, and going back to the default removes the field.
2.  Area reflects counts: each circle's area is in proportion to its set's cells (measured from the shapes Plotly drew),
    the label of each region is still the brute-force count, one Undo returns equal circles, and an old link (none of the
    fields) draws the equal circles as before.
3.  Export (SVG) carries the labels the plot shows, fixed and proportional; screenshots are kept for the report when
    ANNZARRO_SHOTS is set.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import math
import os
import re

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: F401,E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_cell_count_panel import (  # noqa: E402,F401  (fixtures: served, page)
    CC, S, served, page, _count, _open, _config,
)
from annzarro.tests.browser.test_count_sets import (  # noqa: E402
    LEVELS_SET, COND_SET, BOOL_SET, _drawn, _membership, _regions, _undo_steps,
)

SETS = [LEVELS_SET, COND_SET, BOOL_SET]

FIGURE = """(s) => { const p = document.querySelector(s + ' .ccnt-plot');
    const t = p._fullData.find(d => d.name === 'regions');
    const circles = p._fullLayout.shapes.filter(h => h.type === 'circle');
    return { text: Array.from(t.text), names: p._fullLayout.annotations.map(a => a.text).filter(x => /^[ABC] · /.test(x)),
        radii: circles.map(h => (h.x1 - h.x0) / 2),
        sentence: (p._fullLayout.annotations.find(a => a.xref === 'paper' && a.yanchor === 'top') || {}).text || null,
        leaders: p._fullLayout.annotations.filter(a => a.showarrow).map(a => a.text),
        centres: circles.map(h => [(h.x0 + h.x1) / 2, (h.y0 + h.y1) / 2]) }; }"""


FIXED = [(-0.55, 0.32), (0.55, 0.32), (0, -0.62)]


def _fixed(fig):
    """Whether the circles are the fixed layout's (equal, at the places of draw-sets.js `VENN`)."""
    return len(fig["centres"]) == 3 and all(abs(c[0] - f[0]) < 1e-9 and abs(c[1] - f[1]) < 1e-9 for c, f in zip(fig["centres"], FIXED))


def _figure(page):
    return page.evaluate(FIGURE, S)


def _shot(page, name):
    folder = os.environ.get("ANNZARRO_SHOTS")
    if folder:
        os.makedirs(folder, exist_ok=True)
        page.locator(S).screenshot(path=os.path.join(folder, name))


def _venn(page, served, **extra):
    _open(page, served, {CC: _count(mode="venn", sets=SETS, **extra)})
    _drawn(page, "venn")
    until(page, "(s) => !!document.querySelector(s + ' .ccnt-plot')._fullData", S)


def _wait_text(page, predicate):
    until(page, f"(s) => {{ const f = ({FIGURE})(s); return ({predicate}); }}", S)


def _svg(page):
    return page.evaluate("""async (s) => { const p = document.querySelector(s + ' .ccnt-plot');
        const url = await window.Plotly.toImage(p, { format: 'svg', width: 900, height: 600 });
        return decodeURIComponent(url.split(',').slice(1).join(',')); }""", S)


def test_venn_controls_sit_in_the_labels_row_and_default_to_what_old_links_drew(page, served):
    _venn(page, served)
    row = page.evaluate("""(s) => { const r = document.querySelector(s + ' .ccnt-row--labels');
        return { shown: r.offsetParent !== null, select: [...r.querySelectorAll('.ccnt-labels option')].map(o => o.textContent),
                 value: r.querySelector('.ccnt-labels').value, names: r.querySelector('.ccnt-names').checked,
                 area: r.querySelector('.ccnt-venn-area').checked, areaShown: r.querySelector('.ccnt-venn-area').offsetParent !== null,
                 areaLabel: r.querySelector('.ccnt-venn-area').parentElement.textContent.trim() }; }""", S)
    assert row == {"shown": True, "select": ["Count and fraction", "Count and %", "Count", "Fraction", "%", "None"], "value": "both", "names": True,
                   "area": False, "areaShown": True, "areaLabel": "Area reflects counts"}, row
    brute = _regions(SETS)
    fig = _figure(page)
    assert [t.split("<br>")[0] for t in fig["text"]] == [f"{brute.get(c, 0):,}" for c in range(1, 8)]
    assert all(re.search(r"<br>[\d.<]+$", t) for t in fig["text"]) and len(fig["names"]) == 3
    assert fig["radii"] == [1, 1, 1] and _fixed(fig), "the fixed layout"
    config = _config(page)
    assert not any(k in config for k in ("vennLabels", "vennNames", "vennArea")), config
    # the row is not there in another mode (the pie's Names is its own)
    page.select_option(f"{S} .ccnt-mode", "upset")
    _drawn(page, "upset")
    assert not page.is_visible(f"{S} .ccnt-venn-area")


def test_each_label_mode_and_names_is_one_undo_step_and_stored_only_off_its_default(page, served):
    _venn(page, served)
    brute = _regions(SETS)
    counts = [f"{brute.get(c, 0):,}" for c in range(1, 8)]
    steps = _undo_steps(page)

    for value, check in (("count", lambda t: t in counts), ("share", lambda t: re.fullmatch(r"[\d.<]+", t) is not None), ("none", lambda t: t == "")):
        page.select_option(f"{S} .ccnt-labels", value)
        _drawn(page, "venn", f"c.vennLabels === '{value}'")
        _wait_text(page, "f.text.every(t => " + {"count": "/^[\\d,]+$/.test(t)", "share": "/^[\\d.<]+$/.test(t)", "none": "t === ''"}[value] + ")")
        fig = _figure(page)
        assert all(check(t) for t in fig["text"]), (value, fig["text"])
        if value == "count":
            assert fig["text"] == counts
        steps += 1
        assert _undo_steps(page) == steps, f"{value} is one step"
        _shot(page, f"venn-fixed-{value}.png")

    # back to the default removes the field
    page.select_option(f"{S} .ccnt-labels", "both")
    _drawn(page, "venn", "c.vennLabels === undefined")
    _wait_text(page, "f.text.every(t => t.includes('<br>'))")
    steps += 1
    assert _undo_steps(page) == steps

    page.uncheck(f"{S} .ccnt-names")
    _drawn(page, "venn", "c.vennNames === false")
    _wait_text(page, "f.names.length === 0")
    steps += 1
    assert _undo_steps(page) == steps
    _shot(page, "venn-fixed-no-names.png")
    page.check(f"{S} .ccnt-names")
    _drawn(page, "venn", "c.vennNames === undefined")
    _wait_text(page, "f.names.length === 3")
    steps += 1

    # Undo walks them back, one each: names on, then names off, labels both, labels none
    page.click(f"{S} .ccnt-undo")
    _drawn(page, "venn", "c.vennNames === false")
    _wait_text(page, "f.names.length === 0")
    page.click(f"{S} .ccnt-undo")
    _drawn(page, "venn", "c.vennNames === undefined")
    page.click(f"{S} .ccnt-undo")
    _drawn(page, "venn", "c.vennLabels === 'none'")
    _wait_text(page, "f.text.every(t => t === '')")
    assert page.input_value(f"{S} .ccnt-labels") == "none"


def test_area_reflects_counts_draws_circles_in_proportion_to_their_sets_and_is_one_step(page, served):
    _venn(page, served)
    inside = _membership(SETS)
    sizes = [int(inside[:, s].sum()) for s in range(3)]
    brute = _regions(SETS)
    steps = _undo_steps(page)
    page.check(f"{S} .ccnt-venn-area")
    _drawn(page, "venn", "c.vennArea === true")
    _wait_text(page, "!f.centres.every(([x, y], i) => Math.abs(x - [-0.55, 0.55, 0][i]) < 1e-9 && Math.abs(y - [0.32, 0.32, -0.62][i]) < 1e-9)")
    fig = _figure(page)
    assert _undo_steps(page) == steps + 1
    big = max(sizes)
    # the circles are fitted to the regions, not to the sets alone: a set's circle is near its size, and the plot says how near
    for r, n in zip(fig["radii"], sizes):
        assert abs(r ** 2 - n / big) < 0.25 * (n / big) + 0.05, (fig["radii"], sizes)
    assert not _fixed(fig)
    assert fig["sentence"] and fig["sentence"].removeprefix("\u2020 marks a region drawn off scale. ").startswith("Areas "), fig["sentence"]
    # every region that has cells shows its count, inside it or on a leader line: they are the brute-force counts
    drawn = [(c, t) for c, t in zip(range(1, 8), fig["text"]) if t]
    for code, text in drawn:
        assert text.split("<br>")[0].rstrip("\u2020") == f"{brute.get(code, 0):,}", (code, text)
    leaders = [t.split("<br>")[0].rstrip("\u2020") for t in fig["leaders"]]
    shown = sorted([t.split("<br>")[0].rstrip("\u2020") for _, t in drawn] + leaders)
    assert shown == sorted(f"{n:,}" for c, n in brute.items() if c > 0 and n > 0) or fig["sentence"].find("Not drawn") >= 0, (shown, brute)
    _shot(page, "venn-proportional-both.png")
    for value in ("count", "share", "none"):
        page.select_option(f"{S} .ccnt-labels", value)
        _drawn(page, "venn", f"c.vennLabels === '{value}' && c.vennArea === true")
        _wait_text(page, "f.text.every(t => " + {"count": "!t.includes('%') && !t.includes('<br>')", "share": "t === '' || /^[\\d.<]+\\u2020?$/.test(t)", "none": "t === ''"}[value] + ")")
        _shot(page, f"venn-proportional-{value}.png")
    page.select_option(f"{S} .ccnt-labels", "both")
    _drawn(page, "venn", "c.vennLabels === undefined && c.vennArea === true")
    page.uncheck(f"{S} .ccnt-names")
    _drawn(page, "venn", "c.vennNames === false")
    _wait_text(page, "f.names.length === 0")
    _shot(page, "venn-proportional-no-names.png")
    page.check(f"{S} .ccnt-names")
    _drawn(page, "venn", "c.vennNames === undefined")

    # off again: the field is gone and the equal circles are back, as one Undo from the toggle
    page.uncheck(f"{S} .ccnt-venn-area")
    _drawn(page, "venn", "c.vennArea === undefined")
    _wait_text(page, "f.radii.every(r => r === 1)")
    page.click(f"{S} .ccnt-undo")
    _drawn(page, "venn", "c.vennArea === true")
    _wait_text(page, "!f.centres.every(([x, y], i) => Math.abs(x - [-0.55, 0.55, 0][i]) < 1e-9 && Math.abs(y - [0.32, 0.32, -0.62][i]) < 1e-9)")


def test_two_sets_draw_the_overlap_in_proportion_and_an_impossible_three_says_so(page, served):
    _open(page, served, {CC: _count(mode="venn", sets=SETS[:2], vennArea=True)})
    _drawn(page, "venn")
    until(page, "(s) => !!document.querySelector(s + ' .ccnt-plot')._fullData", S)
    inside = _membership(SETS[:2])
    a, b, ab = int(inside[:, 0].sum()), int(inside[:, 1].sum()), int((inside[:, 0] & inside[:, 1]).sum())
    geometry = page.evaluate("""(s) => { const [c0, c1] = document.querySelector(s + ' .ccnt-plot')._fullLayout.shapes.filter(h => h.type === 'circle');
        return [(c0.x1 - c0.x0) / 2, (c1.x1 - c1.x0) / 2, Math.hypot((c1.x0 + c1.x1) / 2 - (c0.x0 + c0.x1) / 2, (c1.y0 + c1.y1) / 2 - (c0.y0 + c0.y1) / 2)]; }""", S)
    r0, r1, d = geometry
    lens = (r0 ** 2 * math.acos((d * d + r0 ** 2 - r1 ** 2) / (2 * d * r0)) + r1 ** 2 * math.acos((d * d + r1 ** 2 - r0 ** 2) / (2 * d * r1))
            - 0.5 * math.sqrt((-d + r0 + r1) * (d + r0 - r1) * (d - r0 + r1) * (d + r0 + r1)))
    per = math.pi / max(a, b)
    assert abs(lens - ab * per) / (ab * per) < 1e-4, (lens, ab * per)
    _shot(page, "venn-proportional-two-sets.png")
    assert _figure(page)["sentence"] == "Areas match the counts."



def test_an_old_link_with_none_of_the_fields_draws_the_equal_circles_and_nothing_is_stored(page, served):
    _venn(page, served)
    fig = _figure(page)
    assert fig["radii"] == [1, 1, 1] and _fixed(fig)
    assert not any(k in _config(page) for k in ("vennLabels", "vennNames", "vennArea"))


def test_export_carries_the_labels_the_plot_shows(page, served):
    _venn(page, served)
    brute = _regions(SETS)
    svg = _svg(page)
    for code in range(1, 8):
        assert f"{brute.get(code, 0):,}" in svg
    assert "A · " in svg and "B · " in svg and "C · " in svg
    page.select_option(f"{S} .ccnt-labels", "share")
    _drawn(page, "venn", "c.vennLabels === 'share'")
    _wait_text(page, "f.text.every(t => /^[\\d.<]+$/.test(t))")
    page.uncheck(f"{S} .ccnt-names")
    _drawn(page, "venn", "c.vennNames === false")
    _wait_text(page, "f.names.length === 0")
    svg = _svg(page)
    assert "A · " not in svg and re.search(r">0\.\d+<", svg)
    page.check(f"{S} .ccnt-venn-area")
    _drawn(page, "venn", "c.vennArea === true")
    _wait_text(page, "!f.centres.every(([x, y], i) => Math.abs(x - [-0.55, 0.55, 0][i]) < 1e-9 && Math.abs(y - [0.32, 0.32, -0.62][i]) < 1e-9)")
    svg = _svg(page)
    assert svg.count("<circle") + svg.count("<path") >= 3 and re.search(r">0\.\d+<", svg) and "A · " not in svg


PIXELS = """(s) => [...document.querySelectorAll(s + ' .ccnt-plot .shapelayer path')].map(p => { const r = p.getBoundingClientRect();
    return [r.left + r.width / 2, r.top + r.height / 2, r.width, r.height]; })"""


def test_circles_of_an_edited_plot_are_where_a_fresh_plot_puts_them(page, served):
    """The circles are drawn in the hidden axes' coordinates: after edits, in pixels, they are those of the plot opened from the final config."""
    _venn(page, served)
    for step in (lambda: page.check(f"{S} .ccnt-venn-area"), lambda: page.select_option(f"{S} .ccnt-labels", "share"),
                 lambda: page.uncheck(f"{S} .ccnt-names"), lambda: page.uncheck(f"{S} .ccnt-venn-area"), lambda: page.check(f"{S} .ccnt-venn-area")):
        step()
        _drawn(page, "venn")
    _drawn(page, "venn", "c.vennArea === true && c.vennNames === false && c.vennLabels === 'share'")
    _wait_text(page, "f.names.length === 0 && f.text.every(t => t === '' || /^[\\d.<]+\\u2020?$/.test(t))")
    config = _config(page)
    edited = page.evaluate(PIXELS, S)
    # the same page, loaded again from a link of the final config: a fresh drawing
    _open(page, served, {CC: {"id": CC, **config}})
    until(page, f"""(s) => {{ const r = document.querySelector(s + ' .ccnt-panel');
        return r && r.dataset.drawn === 'venn' && r.dataset.state === 'ready' && document.querySelectorAll(s + ' .ccnt-plot .shapelayer path').length > 0; }}""", S, timeout=60)
    fresh = page.evaluate(PIXELS, S)
    assert len(edited) == len(fresh) >= 3, (edited, fresh)
    for a, b in zip(edited, fresh):
        assert all(abs(x - y) <= 1.5 for x, y in zip(a, b)), (edited, fresh)


# ------------------------------------------------------------------ the area-proportional Venn says how it fits and shows every count (venn-area-082.md)

NAMES = """(s) => { const p = document.querySelector(s + ' .ccnt-plot');
    const named = p._fullLayout.annotations.filter(a => /^[ABC] · /.test(a.text)).map(a => [a.text[0], a.x, a.y]);
    const t = p._fullData.find(d => d.name === 'regions');
    const leaders = p._fullLayout.annotations.filter(a => a.showarrow).length;
    return { named, text: Array.from(t.text), leaders,
        sentence: (p._fullLayout.annotations.find(a => a.xref === 'paper' && a.yanchor === 'top') || {}).text || null }; }"""


def _regions_labelled(page, brute):
    """Whether every region that has cells has its count in the plot: as the text at its place or on a leader."""
    got = page.evaluate(NAMES, S)
    return got, sum(1 for t in got["text"] if t) + got["leaders"] >= sum(1 for c, n in brute.items() if c > 0 and n > 0) or "Not drawn" in (got["sentence"] or "")


def test_area_on_off_on_brings_every_count_each_time_and_leaves_each_set_on_its_side(page, served):
    brute = _regions(SETS)
    _venn(page, served)
    fixed = page.evaluate(NAMES, S)
    assert [n[0] for n in sorted(fixed["named"], key=lambda n: n[1])][:2] == ["A", "B"] or fixed["named"][0][1] < fixed["named"][1][1]
    for turn in range(3):
        page.check(f"{S} .ccnt-venn-area")
        _drawn(page, "venn", "c.vennArea === true")
        _wait_text(page, "!f.centres.every(([x, y], i) => Math.abs(x - [-0.55, 0.55, 0][i]) < 1e-9 && Math.abs(y - [0.32, 0.32, -0.62][i]) < 1e-9)")
        got, ok = _regions_labelled(page, brute)
        assert ok, (turn, got)
        by = {n[0]: n for n in got["named"]}
        assert by["A"][1] < by["B"][1], "A is left of B, as in the equal circles"
        assert by["C"][2] < min(by["A"][2], by["B"][2]) + 1e-9 or by["C"][2] < by["A"][2] + 0.5, "C is below"
        assert got["sentence"] and got["sentence"].removeprefix("\u2020 marks a region drawn off scale. ").startswith("Areas "), got["sentence"]
        page.uncheck(f"{S} .ccnt-venn-area")
        _drawn(page, "venn", "c.vennArea === undefined")
        _wait_text(page, "f.radii.every(r => r === 1)")
        again = page.evaluate(NAMES, S)
        assert all(t for t, n in zip(again["text"], [brute.get(c, 0) for c in range(1, 8)]) if n > 0), "the equal circles show every count"
        assert again["sentence"] is None


def test_the_sentence_and_the_set_sizes_are_in_the_exported_figure(page, served):
    _venn(page, served, vennArea=True)
    _wait_text(page, "f.sentence !== null")
    svg = _svg(page)
    assert "Areas " in svg and ("match the counts" in svg or "approximate" in svg or "do not follow" in svg or "cannot follow" in svg)
    inside = _membership(SETS)
    assert f"({int(inside[:, 0].sum()):,})" in svg, "the set's size is in its name"


def test_a_resized_plot_keeps_every_count_the_labels_follow_its_size(page, served):
    """The first draw used a size read before the panel settled and a resize drew nothing again, so counts that did not fit the
    size of the first draw stayed missing until a toggle: now the plot is drawn again for its new size."""
    brute = _regions(SETS)
    _venn(page, served, vennArea=True)
    for width, height in ((1400, 900), (760, 520), (520, 420)):
        page.set_viewport_size({"width": width, "height": height})
        # the figure says the size it was fitted for: it is the plot's size now (a draw for the old size would not)
        until(page, """(s) => { const p = document.querySelector(s + ' .ccnt-plot'); const m = p._fullLayout && p._fullLayout.meta;
            return !!m && Math.abs(m.drawnFor[0] - p.clientWidth) < 24 && Math.abs(m.drawnFor[1] - p.clientHeight) < 24; }""", S)
        # the drawing follows the size: every region with cells is shown (inside, or on a leader) or listed, at each size
        until(page, f"""(s) => {{ const p = document.querySelector(s + ' .ccnt-plot');
            const t = p._fullData.find(d => d.name === 'regions');
            const n = Array.from(t.text).filter(Boolean).length + p._fullLayout.annotations.filter(a => a.showarrow).length;
            return n >= {sum(1 for c, v in brute.items() if c > 0 and v > 0)}; }}""", S)


# ------------------------------------------------------------------ V1b: a poor fit is said and offered, and no layout falls back

TAG = """(s) => { const t = document.querySelector(s + ' .ps-tag[data-tag="ccnt-venn-fit"]'); return t ? { text: t.textContent.trim(), title: t.getAttribute('title') || '' } : null; }"""
CT = {"type": "obs", "key": "cell_type"}


def _levels(*names):
    return {"source": CT, "member": {"levels": [f"c:{n}" for n in names]}}


# circles and ellipses can be laid out for these counts (every region that has cells exists, none that has not) but cannot follow them: 14.5%
# off with circles, and ellipses do not halve that (0.8.3: the earlier fixture, 7% off with circles, is drawn by ellipses within 5% now)
POOR = [_levels("B cell", "Dendritic"), _levels("NK cell", "Monocyte"), _levels("B cell", "NK cell", "Platelet")]
# three sets that pairwise overlap and never all three together, with nothing of one set alone: no circles draw it at all
NONE = [_levels("B cell", "T cell"), _levels("T cell", "NK cell"), _levels("B cell", "NK cell")]


def test_a_poor_fit_is_said_in_the_strip_and_one_step_shows_equal_circles(page, served):
    _open(page, served, {CC: _count(mode="venn", sets=POOR, vennArea=True)})
    _drawn(page, "venn")
    until(page, "(s) => !!document.querySelector(s + ' .ccnt-plot')._fullData", S)
    until(page, f"(s) => !!({TAG})(s)", S)
    assert page.evaluate(TAG, S)["text"] == "Poor fit"
    fig = _figure(page)
    assert fig["sentence"] and ("do not follow the counts well" in fig["sentence"] or "approximate" in fig["sentence"]), fig["sentence"]
    steps = _undo_steps(page)
    page.click(f"{S} .ps-tag[data-tag='ccnt-venn-fit']")
    page.click("text=Show equal circles")
    _drawn(page, "venn", "c.vennArea === undefined")
    assert _undo_steps(page) == steps + 1
    _wait_text(page, "f.radii.every(r => r === 1)")
    assert page.evaluate(TAG, S) is None
    page.click(f"{S} .ccnt-undo")
    _drawn(page, "venn", "c.vennArea === true")


# the counts of the earlier POOR fixture: three circles are 7% off, three ellipses draw them within 5% (0.8.3, V2)
ELLIPSES = [_levels("B cell", "T cell"), _levels("NK cell", "Monocyte"), _levels("T cell", "NK cell", "Platelet")]


def test_counts_that_circles_miss_are_drawn_with_ellipses_and_the_sentence_says_so(page, served):
    _open(page, served, {CC: _count(mode="venn", sets=ELLIPSES, vennArea=True)})
    _drawn(page, "venn")
    until(page, "(s) => !!document.querySelector(s + ' .ccnt-plot')._fullData", S)
    _wait_text(page, "f.sentence !== null")
    fig = _figure(page)
    assert fig["radii"] == [], "no circle is drawn: the sets are ellipses"
    paths = page.evaluate("(s) => document.querySelector(s + ' .ccnt-plot')._fullLayout.shapes.filter(h => h.type === 'path').length", S)
    assert paths == 3
    assert re.search(r"[dD]rawn with ellipses\.$", fig["sentence"]), fig["sentence"]
    # the strip does not call it a poor fit, and every count with cells has a place
    assert page.evaluate(TAG, S) is None
    svg = _svg(page)
    assert svg.count("<path") >= 3
    _shot(page, "venn-proportional-ellipses.png")


def test_counts_that_no_circles_can_draw_fall_back_to_equal_circles_with_the_reason_and_the_option_stays_on(page, served):
    _open(page, served, {CC: _count(mode="venn", sets=NONE, vennArea=True)})
    _drawn(page, "venn")
    until(page, "(s) => !!document.querySelector(s + ' .ccnt-plot')._fullData", S)
    _wait_text(page, "f.sentence !== null")
    fig = _figure(page)
    assert fig["sentence"].startswith("Areas cannot follow these counts: ") and fig["sentence"].endswith("Showing equal circles."), fig["sentence"]
    assert _fixed(fig) and fig["radii"] == [1, 1, 1]
    assert _config(page)["vennArea"] is True, "the stored option stays on: the proportional picture returns when the data allows"
    until(page, f"(s) => !!({TAG})(s)", S)


def test_labels_offer_percent_in_a_venn_and_in_a_bar_plot_and_each_is_one_step(page, served):
    _venn(page, served)
    page.select_option(f"{S} .ccnt-labels", "percent")
    _drawn(page, "venn", "c.vennLabels === 'percent'")
    _wait_text(page, "f.text.some(t => t) && f.text.every(t => t === '' || /^(\\d+(\\.\\d)?%|<0\\.1%)$/.test(t))")
    page.select_option(f"{S} .ccnt-labels", "countPercent")
    _drawn(page, "venn", "c.vennLabels === 'countPercent'")
    _wait_text(page, "f.text.some(t => t) && f.text.every(t => t === '' || /^[\\d,]+<br>(\\d+(\\.\\d)?%|<0\\.1%)$/.test(t))")
    page.click(f"{S} .ccnt-undo")
    _drawn(page, "venn", "c.vennLabels === 'percent'")
    # the Count Plot's other modes share the control: a bar prints the same shares as percents
    _open(page, served, {CC: _count(mode="bar", x={"source": {"type": "obs", "key": "cell_type"}}, labels="percent")})
    _drawn(page, "bar")
    texts = page.evaluate("(s) => Array.from(document.querySelector(s + ' .ccnt-plot')._fullData[0].text || [])", S)
    assert texts and all(t.endswith("%") for t in texts), texts
    assert "Percent" in page.evaluate("(s) => [...document.querySelectorAll(s + ' .ccnt-labels option')].map(o => o.textContent)", S)


def test_a_venn_drawn_while_its_panel_is_hidden_shows_every_count_once_it_is_shown(page, served):
    """A panel restored collapsed or hidden has width 0 when it first draws: the figure is built for that size, and the
    change to a real size has to draw it again."""
    brute = _regions(SETS)
    need = sum(1 for c, v in brute.items() if c > 0 and v > 0)
    _venn(page, served)
    page.evaluate("(s) => { document.querySelector(s).style.display = 'none'; }", S)
    page.evaluate("(id) => window.PanelManager.getPanel(id).updateConfig({ vennArea: true })", CC)
    until(page, "(s) => { const p = document.querySelector(s + ' .ccnt-plot'); const m = p._fullLayout && p._fullLayout.meta; return !!m && p.clientWidth === 0; }", S)
    page.evaluate("(s) => { document.querySelector(s).style.display = ''; }", S)
    until(page, f"""(s) => {{ const p = document.querySelector(s + ' .ccnt-plot'); const m = p._fullLayout.meta;
        if (!m || p.clientWidth === 0 || Math.abs(m.drawnFor[0] - p.clientWidth) >= 24) return false;
        const t = p._fullData.find(d => d.name === 'regions');
        return Array.from(t.text).filter(Boolean).length + p._fullLayout.annotations.filter(a => a.showarrow).length >= {need}; }}""", S)


DRAWN_TEXT = """(s) => { const p = document.querySelector(s + ' .ccnt-plot');
    return { figure: Array.from(p._fullData.find(d => d.name === 'regions').text),
             drawn: [...p.querySelectorAll('.scatterlayer .textpoint')].map(n => n.textContent) }; }"""


def _text_drawn(page, kind):
    """What the regions say in the figure and what Plotly drew on the page (the page, not the figure, is what is seen)."""
    until(page, """(a) => { const p = document.querySelector(a.s + ' .ccnt-plot'); const t = p && p._fullData && p._fullData.find(d => d.name === 'regions');
        return !!t && (a.none === Array.from(t.text).every(x => x === '')); }""", {"s": S, "none": kind == "none"})
    return page.evaluate(DRAWN_TEXT, S)


@pytest.mark.parametrize("kind", ["both", "countPercent", "count", "share", "percent"])
def test_labels_none_then_a_kind_draws_the_regions_text_again(page, served, kind):
    """The operator (0.8.2): Labels None, then Count, left the Venn without any label. Every kind, from None, draws its text on
    the page, and kind, None, kind does too."""
    _venn(page, served, vennLabels="none")
    assert not any(_text_drawn(page, "none")["drawn"])
    page.select_option(f"{S} .ccnt-labels", kind)
    first = _text_drawn(page, kind)
    assert first["drawn"] and all(first["drawn"]) and len(first["drawn"]) == 7, (kind, first)
    expected = ["".join(t.replace("<br>", "").split()) for t in first["figure"]]
    assert ["".join(t.split()) for t in first["drawn"]] == expected, (kind, first)
    page.select_option(f"{S} .ccnt-labels", "none")
    assert not any(_text_drawn(page, "none")["drawn"])
    page.select_option(f"{S} .ccnt-labels", kind)
    back = _text_drawn(page, kind)
    assert back["figure"] == first["figure"] and ["".join(t.split()) for t in back["drawn"]] == expected, (kind, back)


NOTE = "\u2020 marks a region drawn off scale."


def _daggers(fig):
    return [t for t in [*fig["text"], *fig["leaders"]] if "\u2020" in t]


def test_the_sentence_explains_the_dagger_when_one_is_shown_and_only_then(page, served):
    """The operator (0.8.2): keep the dagger, and say in the sentence under the plot what it is."""
    _venn(page, served, vennArea=True)
    _wait_text(page, "f.sentence !== null")
    fig = _figure(page)
    assert _daggers(fig), "the fixture's three sets have regions drawn off scale"
    assert fig["sentence"].startswith(f"{NOTE} Areas are approximate, within "), fig["sentence"]
    assert fig["sentence"].count("\u2020") == 1, "the note says it once"
    # no label, no dagger, and then no explanation of it
    page.select_option(f"{S} .ccnt-labels", "none")
    _wait_text(page, "f.text.every(t => t === '') && f.sentence !== null")
    fig = _figure(page)
    assert not _daggers(fig) and "\u2020" not in fig["sentence"], fig["sentence"]
    assert fig["sentence"].startswith("Areas are approximate")


def test_a_venn_drawn_to_scale_exactly_has_no_dagger_and_no_note(page, served):
    _open(page, served, {CC: _count(mode="venn", sets=SETS[:2], vennArea=True)})
    _drawn(page, "venn")
    until(page, "(s) => !!document.querySelector(s + ' .ccnt-plot')._fullData", S)
    fig = _figure(page)
    assert fig["sentence"] == "Areas match the counts." and not _daggers(fig)

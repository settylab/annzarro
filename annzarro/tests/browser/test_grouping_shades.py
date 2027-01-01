"""A grouping colored in "Shades of <first factor>", in a real browser against the real cell_groups route.

The store is the grouping fixture (tests/core/grouping_store.py): cell_type with 6 levels, condition with 2, 12 groups.

1.  The choice stands in "Color groups by", colors the plot and the group list, is one Undo step, and a link holds its name alone.
2.  Fewer than two categorical factors: the groups' own colors again, said in one line; one Undo brings the factor and the choice back.
3.  With a subset on, every group keeps the shade it has over all cells, from one more request; a second plot asks nothing.
4.  While that answer is out the plot says so and no image is made; refused, the plot says what its shades go by.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json

import pytest

from annzarro.tests.browser import waits
from annzarro.tests.browser.test_cell_group_plots import (  # noqa: F401
    C, CELL_TYPE, CONDITION, GA, P, _computes, _grouping, _open, _plot, _traces, _url, by, page, served)
from annzarro.tests.browser.test_focus_outside_subset import _api
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.core import grouping_store as gstore

A = f'.tile[data-tile-id="{GA}"]'
Q = "cell-plot-Q"
BY = "[data-popover='settings'] select.cgrp-color-by"
SHADES = {"colors": {"by": "shades"}}
NAMES = [f"{t} | {c}" for t, _ in gstore.CELL_TYPES for c in gstore.CONDITIONS]
TAG = '.plot-status .ps-tag[data-tag="shades"]'


def _configs(*parts, **extra):
    return {P: _plot(color=by(GA)), GA: _grouping(partitionings=parts or (CELL_TYPE, CONDITION), **extra)}


def _colors(page):
    return {name: colour for name, colour, _ in _traces(page) if name in NAMES}


def _wait_names(page, names):
    until(page, """([t, names]) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        return !!(gd && gd.data && names.every(n => gd.data.some(d => d.name === n))); }""", [C, names])


def _with_subset(url, spec):
    head, enc = url.split("#view=")
    view = json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)))
    view["subset"] = spec
    return f"{head}#view={base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip('=')}"


@pytest.fixture(scope="module")
def full(served):
    """The colors over all cells, as the page draws them with no subset."""
    from annzarro.tests.browser.test_cell_group_plots import playwright
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 1000})
        _open(page, served, _configs(**SHADES))
        _wait_names(page, NAMES)
        got = _colors(page)
        browser.close()
    assert len(set(got.values())) == 12, got
    return got


@pytest.fixture(scope="module")
def thin(served):
    """A subset in which a cell type has cells of its second condition and none of its first, and the groups it shows."""
    root, store = served
    obs = gstore.make_data().obs
    for seed in range(40):
        spec = {"n": 12, "seed": seed}
        cells = _api(root, "cells", dataset_path=store, subset=json.dumps(spec))["cells"]
        shown = {f"{t} | {c}" for t, c in zip(obs.loc[cells, "cell_type"], obs.loc[cells, "condition"])}
        lone = [t for t, _ in gstore.CELL_TYPES if f"{t} | treated" in shown and f"{t} | ctrl" not in shown]
        gone = [t for t, _ in gstore.CELL_TYPES if not any(n.startswith(f"{t} |") for n in shown)]
        if lone and gone:
            return spec, [n for n in NAMES if n in shown], f"{lone[0]} | treated"
    raise AssertionError("no such subset")


def _whole(page):
    return [c for c in _computes(page) if not c.get("subset")]


def test_the_choice_colors_the_plot_is_one_undo_step_and_a_link_holds_its_name_alone(page, served, full):
    _open(page, served, _configs(), open_ids=(P, GA))
    _wait_names(page, NAMES)
    before, asked = _colors(page), len(page.calls)
    page.click(f"{A} .cgrp-settings-btn")
    entries = page.locator(f"{BY} option").all_text_contents()
    assert "Shades of cell_type" in entries and "Shades of condition" not in entries, entries
    page.select_option(BY, "shades")
    until(page, "([t, n, c]) => document.querySelector(t + ' .js-plotly-plot').data.some(d => d.name === n && d.marker && d.marker.color === c)",
          [C, NAMES[1], full[NAMES[1]]])
    assert _colors(page) == full
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().colors", GA) == {"by": "shades"}
    waits.expect_stays(lambda: len(page.calls) == asked, "a color asks nothing of the server, no estimate either", page=page)
    page.keyboard.press("Escape")
    page.click(f"{A} .cgrp-undo")
    until(page, "([t, n, c]) => document.querySelector(t + ' .js-plotly-plot').data.some(d => d.name === n && d.marker && d.marker.color === c)",
          [C, NAMES[1], before[NAMES[1]]])
    assert _colors(page) == before


def test_without_a_second_factor_the_choice_goes_with_a_line_and_one_undo_brings_both_back(page, served, full):
    _open(page, served, _configs(**SHADES), open_ids=(P, GA))
    _wait_names(page, NAMES)
    page.click(f"{A} .az-card[data-index='1'] .az-card__more")
    page.click("[data-popover='card-menu'] [data-op='remove']")
    until(page, "(t) => /two categorical factors/.test(document.querySelector(t).textContent)", A)
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().colors || null", GA) is None
    page.click(f"{A} .cgrp-undo")
    _wait_names(page, NAMES)
    assert _colors(page) == full


def test_a_group_keeps_its_shade_in_a_subset_and_a_second_plot_asks_nothing(page, served, full, thin):
    spec, shown, lone = thin
    configs = {**_configs(**SHADES), Q: _plot(id=Q, title="Cell Plot 2", color=by(GA))}
    page.goto(_with_subset(_url(served, [P, Q], configs), spec))
    _wait_names(page, shown)
    until(page, "([t, n, c]) => document.querySelector(t + ' .js-plotly-plot').data.some(d => d.name === n && d.marker && d.marker.color === c)",
          [C, lone, full[lone]])
    assert _colors(page) == {n: full[n] for n in shown}
    assert len(_whole(page)) == 1, [c.get("subset") for c in _computes(page)]
    assert page.locator(TAG).count() == 0


@pytest.mark.parametrize("answer", ["late", "refused"])
def test_until_the_answer_the_plot_says_so_and_no_image_is_made(page, served, full, thin, answer):
    spec, shown, lone = thin
    held = []

    def route(r):
        body = json.loads(r.request.post_data or "{}")
        if body.get("subset") or body.get("estimate_only"):
            r.continue_()
        else:
            held.append(r)
    page.route("**/api/v1/data/cell_groups*", route)
    def whole(r):
        body = json.loads(r.post_data or "{}") if "/data/cell_groups" in r.url and r.method == "POST" else {"subset": True}
        return not body.get("subset") and not body.get("estimate_only")
    with page.expect_request(whole):          # the line stands from the estimate on; the request follows it
        page.goto(_with_subset(_url(served, [P], _configs(**SHADES)), spec))
    _wait_names(page, shown)
    until(page, "([t, s]) => /Shades may still change/.test((document.querySelector(t + ' ' + s) || {}).textContent || '')", [C, TAG])
    assert len(held) == 1
    assert _colors(page)[lone] != full[lone]
    waits_for = "async () => (await import('/static/js/utils/load-scope.js')).notFinal()"
    assert "the shades of a grouping" in page.evaluate(waits_for)
    if answer == "late":
        # Export, Copy and the command (`annzarro export` and an agent's picture: headless.exportPanel) make no image of these colors
        tag = f'{C} .ps-tag[data-tag="export"]'
        assert page.evaluate("""(t) => { const b = [...document.querySelectorAll(t + ' .modebar-btn')].find((e) => /png|image/i.test(e.dataset.title || '')); if (b) b.click(); return !!b; }""", C)
        until(page, "(s) => /Not exported/.test((document.querySelector(s) || {}).textContent || '')", tag)
        box = page.locator(f"{C} .js-plotly-plot").bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.keyboard.press("ControlOrMeta+c")
        until(page, "(s) => /Not copied/.test((document.querySelector(s) || {}).textContent || '')", tag)
        made = page.evaluate("(id) => window.annzarroHeadless.exportPanel(id, {formats: ['svg'], waitMs: 300})", P)
        assert "svg" not in made and "the shades of a grouping" in made.get("refused", ""), made
    if answer == "late":
        held[0].continue_()
        until(page, "([t, s]) => !document.querySelector(t + ' ' + s)", [C, TAG])
        assert _colors(page) == {n: full[n] for n in shown}
        made = page.evaluate("(id) => window.annzarroHeadless.exportPanel(id, {formats: ['svg'], waitMs: 10000})", P)
        assert "svg" in made, made
    else:
        held[0].fulfill(status=403, content_type="application/json", body=json.dumps({"error": "Not allowed"}))
        until(page, "([t, s]) => /Shades of the groups shown/.test((document.querySelector(t + ' ' + s) || {}).textContent || '')", [C, TAG])
        assert _colors(page)[lone] != full[lone]
    until(page, "async () => !(await import('/static/js/utils/load-scope.js')).notFinal()")
    assert len(held) == 1, "not asked again"


def _bins(key):
    return {"source": {"type": "obs", "key": key}, "binning": {"method": "equal_count", "bins": 3}}


def _drawn(page):
    """What the page has of the grouping: each group's key and color, in the reply's order, and the entries of the menu."""
    until(page, """async (id) => { const { groupSources } = await import('/static/js/utils/group-host.js'); const h = groupSources().sources.handlesOf(id)[0];
        const s = h && h.read(); return !!(s && s.state === 'ready' && s.values); }""", GA)
    return page.evaluate("""async (id) => { const { sources } = (await import('/static/js/utils/group-host.js')).groupSources();
        const reply = sources.handlesOf(id)[0].read().values.reply; const c = sources.coloursOf(id, reply);
        return reply.groups.map((g, i) => [g.key, c.groups[i]]); }""", GA)


def _entries(page):
    if not page.is_visible(BY):
        page.click(f"{A} .cgrp-settings-btn")
    return page.locator(f"{BY} option").all_text_contents()


@pytest.mark.parametrize("parts,parent", [((_bins("score"), CELL_TYPE, CONDITION), 1), ((CELL_TYPE, _bins("score"), CONDITION), 0)],
                         ids=["bins first", "bins between"])
def test_the_shades_are_of_the_first_categorical_factor_and_count_over_all_the_others(page, served, parts, parent):
    _open(page, served, _configs(*parts, **SHADES), open_ids=(P, GA))
    children = {}
    for key, colour in _drawn(page):
        if len(key) == 3:
            children.setdefault(key[parent], []).append(colour)
    assert len(children) == 6 and len(children["c:B cell"]) == 6, children
    first = page.evaluate("async () => (await import('/static/js/utils/palettes.js')).DEFAULT_PALETTE.slice(0, 6)")
    assert [children[f"c:{t}"][0] for t, _ in gstore.CELL_TYPES] == first, "the first child has its level's own color"
    assert all(None not in c and len(set(c)) == len(c) for c in children.values()), children
    entries = _entries(page)
    assert "Shades of cell_type" in entries and not any(e.startswith("Shades of") and "cell_type" not in e for e in entries), entries


@pytest.mark.parametrize("parts", [(_bins("score"), _bins("signed")), (_bins("score"), CELL_TYPE)], ids=["two scores", "a score and a column"])
def test_with_fewer_than_two_categorical_factors_there_is_no_entry(page, served, parts):
    _open(page, served, _configs(*parts), open_ids=(P, GA))
    _drawn(page)
    assert not any(e.startswith("Shades of") for e in _entries(page))


def test_factors_turned_round_keep_the_choice_and_the_entry_has_the_new_name(page, served):
    _open(page, served, _configs(**SHADES), open_ids=(P, GA))
    _wait_names(page, NAMES)
    page.click(f"{A} .az-card[data-index='0'] .az-card__more")
    page.click("[data-popover='card-menu'] [data-op='down']")
    until(page, "(s) => document.querySelector(s + ' .az-card .az-card__title').textContent === 'condition'", A)
    page.keyboard.press("Escape")
    entries = _entries(page)
    assert "Shades of condition" in entries and "Shades of cell_type" not in entries, entries
    assert page.input_value(BY) == "shades"
    _wait_names(page, ["ctrl | B cell"])
    children = {}
    for key, colour in _drawn(page):
        children.setdefault(key[0], []).append(colour)
    assert sorted(len(c) for c in children.values()) == [6, 6] and all(len(set(c)) == 6 for c in children.values()), children


@pytest.mark.parametrize("css", ["#f6c", "#FF66CC80", "rgb(255, 102, 204)", "hotpink", "nosuchcolor"])
def test_a_color_in_any_spelling_is_a_parent(page, served, css):
    part = {**CELL_TYPE, "colors": {"overrides": {"c:B cell": css}}}
    _open(page, served, _configs(part, CONDITION, **SHADES), open_ids=(P, GA))
    got = [c for key, c in _drawn(page) if key[0] == "c:B cell"]
    want = page.evaluate("""async (css) => { const { family } = await import('/static/js/utils/shades.js'); const { DEFAULT_PALETTE } = await import('/static/js/utils/palettes.js');
        return { hand: family(css).slice(0, 2), none: DEFAULT_PALETTE[0] }; }""", {"hotpink": "#ff69b4"}.get(css, "#ff66cc"))
    assert (got[0] == want["none"]) if css == "nosuchcolor" else (got == want["hand"]), (got, want)


BUTTON = f"#category-palette-button-{P}"
STRIP = """([t, names, b]) => { const gd = document.querySelector(t + ' .js-plotly-plot'); const at = Object.fromEntries((gd.data || []).filter((d) => d.marker && typeof d.marker.color === 'string').map((d) => [d.name, d.marker.color.toLowerCase()]));
    const strip = document.querySelector(b + ' .az-strip-picker__strip');
    return { drawn: names.map((n) => at[n]), strip: strip && strip.dataset.colours ? strip.dataset.colours.split(',').map((c) => c.toLowerCase()) : null }; }"""


@pytest.mark.parametrize("choice", ["0", "shades"])
def test_the_plots_palette_strip_follows_the_colors_of_the_grouping(page, served, choice):
    """The plot is recolored in place, with no draw: its strip beside "Grouping colors" has the new colors too, and again after Undo."""
    _open(page, served, _configs(), open_ids=(P, GA))
    _wait_names(page, NAMES)
    same = "(a) => { const r = (" + STRIP + ")(a); return !!r.strip && String(r.strip) === String(r.drawn); }"
    until(page, same, [C, NAMES, BUTTON])
    before = page.evaluate(STRIP, [C, NAMES, BUTTON])["drawn"]
    page.click(f"{A} .cgrp-settings-btn")
    page.select_option(BY, choice)
    until(page, "([a, was]) => String((" + STRIP + ")(a).drawn) !== String(was)", [[C, NAMES, BUTTON], before])
    until(page, same, [C, NAMES, BUTTON], timeout=5)
    page.keyboard.press("Escape")
    page.click(f"{A} .cgrp-undo")
    until(page, "([a, was]) => String((" + STRIP + ")(a).drawn) === String(was)", [[C, NAMES, BUTTON], before])
    until(page, same, [C, NAMES, BUTTON], timeout=5)


def test_small_groups_keep_their_place_whatever_is_done_with_them(page, served):
    """Three thresholds and three modes on the server's own replies: a group that is drawn has the same shade in all."""
    sample = {"source": {"type": "obs", "key": "sample"}}
    seen = {}
    for threshold in (17, 20, 23):
        for mode in ("keep", "collect", "hide"):
            _open(page, served, _configs(CONDITION, sample, **SHADES, small={"threshold": threshold, "mode": mode}), open_ids=(P, GA))
            until(page, "async () => !(await import('/static/js/utils/load-scope.js')).notFinal()")
            seen[threshold, mode] = {json.dumps(k): c for k, c in _drawn(page) if len(k) == 2}
    kept = seen[17, "keep"]
    assert len(kept) == 60
    order = list(kept)
    gaps = [k for (t, m), got in seen.items() if m == "hide" for i, k in enumerate(order[:29]) if k not in got and order[i + 1] in got]
    assert gaps, "a group left out before one that is drawn, or this row holds nothing"
    for case, got in seen.items():
        assert got == {k: kept[k] for k in got}, case
        assert (len(got) == 60) == (case[1] == "keep"), (case, len(got))


def test_each_note_under_colors_has_a_line_of_its_own(page, served):
    gray = {**CONDITION, "colors": {"overrides": {"c:ctrl": "#808080"}}}
    _open(page, served, _configs(gray, {"source": {"type": "obs", "key": "sample"}}, **SHADES), open_ids=(P, GA))
    _drawn(page)
    page.click(f"{A} .cgrp-settings-btn")
    until(page, "(s) => document.querySelectorAll(s).length === 2", "[data-popover='settings'] .cgrp-shades-note")
    first, second = page.evaluate("""() => [...document.querySelectorAll("[data-popover='settings'] .cgrp-shades-note")].map((e) => {
        const r = document.createRange(); r.selectNodeContents(e); const b = r.getBoundingClientRect(); return { text: e.textContent, left: b.left, top: b.top, bottom: b.bottom }; })""")
    assert first["text"].endswith("so its shades are gray.") and "more than 15 groups" in second["text"], (first, second)
    assert second["top"] >= first["bottom"] - 1 and abs(second["left"] - first["left"]) <= 1, ("the second note under the first, from the same edge", first, second)


@pytest.mark.parametrize("way", ["scrolled", "never seen"])
def test_a_plot_off_screen_whose_shades_wait_holds_back_no_image_but_its_own(page, served, full, thin, way):
    """`never seen`: the choice came back by Redo with the plot off screen, so it was on screen at no moment of the request."""
    spec, shown, lone = thin
    q, r, v, gb, gc = "cell-plot-Q", "cell-plot-R", "cell-plot-V", "cell-grouping-B", "cell-grouping-C"
    slow = {gb: "condition", gc: "sample"}          # two groupings that take long: they have the page's two places
    configs = {**_configs(), q: _plot(id=q, title="Cell Plot 2", color=by(gb)), r: _plot(id=r, title="Cell Plot 3", color=by(gc)), v: _plot(id=v, title="Cell Plot 4"),
               **{g: _grouping(pid=g, title=g, partitionings=({"source": {"type": "obs", "key": k}},)) for g, k in slow.items()}}
    held, whole = [], []

    def route(r):
        body = json.loads(r.request.post_data or "{}")
        keys = [p["source"].get("key") for p in body.get("partitionings", body.get("recipe", {}).get("partitionings", []))]
        if body.get("estimate_only") or len(keys) == 2:
            if not body.get("estimate_only") and not body.get("subset"):
                whole.append(body)
            return r.continue_()
        held.append(r)
    page.route("**/api/v1/data/cell_groups*", route)
    page.set_viewport_size({"width": 1500, "height": 700})
    tile = lambda i: f'.tile[data-tile-id="{i}"]'  # noqa: E731
    see = lambda i, part="": page.evaluate("(s) => document.querySelector(s).scrollIntoView({ block: 'center' })", tile(i) + part)  # noqa: E731
    save = """(t) => { const b = [...document.querySelectorAll(t + ' .modebar-btn')].find((e) => /png|image/i.test(e.dataset.title || '')); if (b) b.click(); return !!b; }"""
    waits_for = "async () => (await import('/static/js/utils/settle-bus.js')).workUnderWay().join()"
    # by its place in the window, two frames on: the page's observer has reported by then
    seen = """async (s) => { for (let i = 0; i < 2; i++) await new Promise(requestAnimationFrame);
        const b = document.querySelector(s + ' .js-plotly-plot').getBoundingClientRect(); return b.bottom > 0 && b.top < window.innerHeight; }"""
    page.goto(_with_subset(_url(served, [P, GA], configs), spec))
    _wait_names(page, shown)
    for n, i in ((1, q), (2, r), (2, v)):          # opened once the first plot has its groups, so they ask after it; each stands below the last
        page.evaluate("(id) => { window.PanelManager.reopenClosedPanel(id); }", i)
        page.wait_for_selector(tile(i))
        see(i)
        waits._wait(page, lambda n=n: len(held) == n, f"{i} asks")
    see(GA)
    page.click(f"{A} .cgrp-settings-btn")
    page.select_option(BY, "shades")
    page.keyboard.press("Escape")
    see(P)
    until(page, "([t, s]) => /Shades may still change/.test((document.querySelector(t + ' ' + s) || {}).textContent || '')", [C, TAG])
    assert "the shades of a grouping" in page.evaluate(waits_for)
    assert not whole, "it waits for a place"
    if way == "never seen":
        page.click("#view-undo")
        until(page, "([t, s]) => !document.querySelector(t + ' ' + s)", [C, TAG])
    see(v, " .js-plotly-plot")
    until(page, f"async (s) => !(await ({seen})(s[0])) && await ({seen})(s[1])", [C, tile(v)])
    if way == "never seen":
        page.click("#view-redo")
        until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().colors || {}).by === 'shades'", GA)
        until(page, "([t, s]) => /Shades may still change/.test((document.querySelector(t + ' ' + s) || {}).textContent || '')", [C, TAG])
        assert not page.evaluate(seen, C)
    # the plot in sight is final: its image is made
    until(page, "async () => !(await import('/static/js/utils/load-scope.js')).notFinal()", timeout=8)
    with page.expect_download():
        assert page.evaluate(save, tile(v))
    # the one off screen still has passing colors: its own is not, by the button, by Copy or by the command
    assert _colors(page)[lone] != full[lone]
    assert page.evaluate(save, C)
    until(page, "(s) => /Not exported/.test((document.querySelector(s) || {}).textContent || '')", f'{C} .ps-tag[data-tag="export"]')
    assert page.evaluate("async (s) => (await import('/static/js/panels/plot-utilities/plot-aesthetics-menu.js')).copyPlotToClipboard(document.querySelector(s), {})", f"{C} .js-plotly-plot") is False
    until(page, "(s) => /Not copied/.test((document.querySelector(s) || {}).textContent || '')", f'{C} .ps-tag[data-tag="export"]')
    made = page.evaluate("(id) => window.annzarroHeadless.exportPanel(id, {formats: ['svg'], waitMs: 300})", P)
    assert "svg" not in made and "the shades of a grouping" in made.get("refused", ""), made
    assert "svg" in page.evaluate("(id) => window.annzarroHeadless.exportPanel(id, {formats: ['svg'], waitMs: 300})", v), "the other plot's is made"
    see(P)
    until(page, "async () => /the shades of a grouping/.test((await import('/static/js/utils/settle-bus.js')).workUnderWay().join())")
    assert not whole
    for h in held:
        h.continue_()
    until(page, "([t, s]) => !document.querySelector(t + ' ' + s)", [C, TAG])
    until(page, "async () => !(await import('/static/js/utils/load-scope.js')).notFinal()")
    assert len(whole) == 1 and _colors(page) == {n: full[n] for n in shown}
    with page.expect_download():
        assert page.evaluate(save, C)


def test_an_answer_that_comes_while_the_plot_is_off_screen_colors_it_there(page, served, full, thin):
    """On screen as the request began, then scrolled away: at no moment may its image be made with the passing colors, and nobody scrolls back."""
    spec, shown, lone = thin
    v, held, go = "cell-plot-V", [], []

    def route(r):
        body = json.loads(r.request.post_data or "{}")
        if body.get("subset") or body.get("estimate_only") or go:
            r.continue_()
        else:
            held.append(r)
    page.route("**/api/v1/data/cell_groups*", route)
    page.set_viewport_size({"width": 1500, "height": 700})
    page.goto(_with_subset(_url(served, [P, GA], {**_configs(**SHADES), v: _plot(id=v, title="Cell Plot 4")}), spec))
    _wait_names(page, shown)
    waits._wait(page, lambda: len(held) == 1, "the request began with the plot on screen")
    other = f'.tile[data-tile-id="{v}"] .js-plotly-plot'
    page.evaluate("(id) => { window.PanelManager.reopenClosedPanel(id); }", v)
    page.wait_for_selector(other)
    page.evaluate("(s) => document.querySelector(s).scrollIntoView({ block: 'center' })", other)
    off = "(s) => document.querySelector(s + ' .js-plotly-plot').getBoundingClientRect().bottom <= 0"
    until(page, off, C)
    assert _colors(page)[lone] != full[lone]
    page.evaluate("""async ([t, name, want]) => {
        const { notFinal } = await import('/static/js/utils/load-scope.js');
        const gd = document.querySelector(t + ' .js-plotly-plot'), s = window.__seen = { passing: 0, free: 0, final: 0 };
        const look = () => {
            const d = (gd.data || []).find((d) => d.name === name && d.marker), may = !notFinal(gd);
            if (d && d.marker.color === want) s.final += may; else { s.passing++; s.free += may; }
            if (s.final < 20) setTimeout(look, 0);
        };
        look(); }""", [C, lone, full[lone]])
    go.append(True)          # every one that is out, and any that comes: a panel opened meanwhile may have made the page ask anew
    for h in held:
        h.continue_()
    until(page, "() => window.__seen.final >= 20")
    seen = page.evaluate("() => window.__seen")
    assert seen["passing"] > 0 and seen["free"] == 0, seen
    assert page.evaluate(off, C) and _colors(page) == {n: full[n] for n in shown}
    assert "svg" in page.evaluate("(id) => window.annzarroHeadless.exportPanel(id, {formats: ['svg'], waitMs: 10000})", P)

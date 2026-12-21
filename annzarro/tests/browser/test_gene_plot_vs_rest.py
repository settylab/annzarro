"""A Gene Plot coloured by "Mean difference vs. rest" of one group (A5 P2b), in a real browser against the real cell_groups route.

The value is the group's mean minus the mean of the rest, per gene, from the group's moments and the universe the route reads with
them ("universe": true); a group that is turned off is out of every rest, taken out of the universe from its own moments (the browser
asks for them once, as a plain `genes` request). The expected values come from the fixture's arrays with NumPy, never from the app:

    value[gene] = x[B cell, gene].mean() - x[every other cell that is in a group and not off, gene].mean()

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import axis_sets, waits  # noqa: E402
from annzarro.tests.browser.test_gene_plot_group_stat import (  # noqa: E402,F401  (fixtures: served, page, served_csr)
    B, C, DATA, G, GA, _act, _genes, _grouping, _notice, _open, _plot, _stat, _until_notice, _wait_colours, page, served, served_csr,
    served_csr_ask)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

CELL_TYPE = DATA.obs["cell_type"].astype(str).to_numpy()


def _want(off=()):
    """NumPy: B cell's mean minus the mean of the cells in a group (every cell here) that is not B and not in `off`, per gene, sorted."""
    x = DATA.logged.astype(np.float64)
    rest = ~B & ~np.isin(CELL_TYPE, list(off))
    return np.sort(x[B].mean(axis=0) - x[rest].mean(axis=0))


def _until_values(page, want, timeout=60):
    until(page, """([t, want]) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        const v = ((gd && gd.data) || []).flatMap(d => Array.from((d.marker && d.marker.color) || [])).filter(x => typeof x === 'number' && x === x).sort((a, b) => a - b);
        return v.length === want.length && v.every((x, i) => Math.abs(x - want[i]) < 1e-6 * Math.max(1, Math.abs(want[i])) + 1e-7); }""",
          [C, list(want)], timeout=timeout)


def _off(*names):
    return {"groupOverrides": [{"name": n, "key": [f"c:{n}"], "off": True} for n in names]}


def _set_off(page, names):
    keys = [[f"c:{n}"] for n in names]       # the groups turned off, as the grouping's menu writes them: an except list in `visible`
    page.evaluate("""([id, keys]) => { window.PanelManager.getPanel(id).updateConfig({ visible: keys.length ? { mode: 'except', keys } : undefined }); }""", [GA, keys])


def _plain(call, key):
    return call.get("group") == [f"c:{key}"] and not call.get("universe") and not call.get("transform")


@pytest.mark.parametrize("fixture", ["served", "served_csr"])
def test_the_value_equals_numpy_and_asks_for_the_universe_once(page, request, fixture):
    served = request.getfixturevalue(fixture)
    if fixture == "served_csr":
        from annzarro.tests.core.moments_helpers import settle
        settle(served[1])
    _open(page, served, {G: _plot(color=_stat()), GA: _grouping()})
    _wait_colours(page, 40)
    axis_sets.until_methods(page, G, "color", "(o) => o.some((e) => e.value === 'mean_vs_rest' && !e.disabled)")
    with page.expect_request(lambda r: "/data/cell_groups" in r.url and r.method == "POST" and json.loads(r.post_data or "{}").get("universe") is True):
        axis_sets.choose_aggregation(page, C, "color", "mean_vs_rest")
    _until_values(page, _want())
    asked = [c for c in _genes(page) if c.get("universe")]
    assert len(asked) == 1 and asked[0]["group"] == ["c:B cell"] and "transform" not in asked[0], asked
    # back to the mean reads the moments already held; the universe is no part of it
    n = len(_genes(page))
    axis_sets.choose_aggregation(page, C, "color", "mean")
    waits.expect_stays(lambda: len(_genes(page)) == n, "a statistic of held moments asks for nothing", page=page, seconds=1.0)


def test_a_group_that_is_off_is_out_of_the_rest_by_one_plain_request_and_the_toggle_asks_for_nothing_more(page, served):
    _open(page, served, {G: _plot(color=_stat(stat="mean_vs_rest")), GA: _grouping()})
    _until_values(page, _want())
    main = [c for c in _genes(page) if c.get("universe")]
    assert len(main) == 1
    n = len(_genes(page))
    _set_off(page, ["T cell"])
    _until_values(page, _want(off=["T cell"]))
    new = _genes(page)[n:]
    side = [c for c in new if _plain(c, "T cell")]
    assert len(side) == 1, new
    assert not [c for c in new if c.get("universe")], "the main request is the one it was: off is no part of it"
    # turn it on: nothing is asked; off again: held, nothing is asked
    n = len(_genes(page))
    _set_off(page, [])
    _until_values(page, _want())
    _set_off(page, ["T cell"])
    _until_values(page, _want(off=["T cell"]))
    waits.expect_stays(lambda: len(_genes(page)) == n, "a toggle of a group read before asks for nothing", page=page, seconds=1.0)
    # a second group off: one more request, for it alone
    _set_off(page, ["T cell", "NK cell"])
    _until_values(page, _want(off=["T cell", "NK cell"]))
    assert len([c for c in _genes(page)[n:] if _plain(c, "NK cell")]) == 1


def test_the_main_request_is_byte_identical_with_and_without_a_group_off(page, served):
    _open(page, served, {G: _plot(color=_stat(stat="mean_vs_rest")), GA: _grouping(**_off("T cell"))})
    _until_values(page, _want(off=["T cell"]))
    first = [c for c in _genes(page) if c.get("universe")]
    assert len(first) == 1
    page.goto("about:blank")
    _open(page, served, {G: _plot(color=_stat(stat="mean_vs_rest")), GA: _grouping()})
    _until_values(page, _want())
    plain = [c for c in _genes(page) if c.get("universe")]
    assert json.dumps(first[0], sort_keys=True) == json.dumps(plain[0], sort_keys=True), (first[0], plain[0])


def test_with_most_groups_off_the_rest_is_the_other_groups_that_are_on(page, served):
    """Four of six groups off (no small group: its threshold is 1): `merge` reads the other group that is on, with no universe at all."""
    others = [n for n in sorted(set(CELL_TYPE)) if n not in ("B cell", "T cell")]
    _open(page, served, {G: _plot(color=_stat(stat="mean_vs_rest")), GA: _grouping(small={"threshold": 1, "mode": "keep"}, **_off(*others))})
    x = DATA.logged.astype(np.float64)
    T = CELL_TYPE == "T cell"
    _until_values(page, np.sort(x[B].mean(axis=0) - x[T].mean(axis=0)))
    assert not [c for c in _genes(page) if c.get("universe")], "merge needs no universe"
    assert {tuple(c["group"]) for c in _genes(page)} == {("c:B cell",), ("c:T cell",)}


def test_a_group_with_no_rest_says_so_and_draws_nothing(page, served):
    others = [n for n in sorted(set(CELL_TYPE)) if n != "B cell"]
    _open(page, served, {G: _plot(color=_stat(stat="mean_vs_rest")), GA: _grouping(small={"threshold": 1, "mode": "keep"}, **_off(*others))})
    until(page, """(t) => { const el = document.querySelector(t + ' .score-notice'); return !!el && el.dataset.state === 'norest'; }""", C, timeout=60)
    assert "holds every grouped cell, so there is nothing to compare it with" in page.inner_text(f"{C} .score-notice")


def test_the_strip_says_the_counts_and_what_was_left_out(page, served):
    _open(page, served, {G: _plot(color=_stat(stat="mean_vs_rest")), GA: _grouping(**_off("T cell"))})
    _until_values(page, _want(off=["T cell"]))
    until(page, """(t) => [...document.querySelectorAll(t + ' .ps-tag')].some(e => /B cell: 500 cells . rest: 400 cells/.test(e.textContent))""", C, timeout=30)
    tag = page.evaluate("""(t) => { const e = [...document.querySelectorAll(t + ' .ps-tag')].find(x => /rest:/.test(x.textContent)); return e ? e.title : ''; }""", C)
    assert "The rest leaves out the group that is turned off (300 cells)." in tag, tag



def _settle(page, n=40):
    """Answer every ask-first notice (this server asks before every computation) until the colours are drawn.

    Each round waits for a stated condition: a Compute button that is there, enabled and not the one already pressed, or the n
    colours drawn. The press is one in-page step, so the notice cannot be redrawn between the look and the press, and a notice
    that asks again brings a new button, which is pressed in turn. Nothing is retried blind."""
    drawn = """([t, n]) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        return !!gd && ((gd.data) || []).flatMap(d => Array.from((d.marker && d.marker.color) || [])).filter(x => typeof x === 'number').length === n; }"""
    ask = "(t) => { const b = document.querySelector(t + \" .score-notice [data-ps-action='score-compute'], \" + t + \" .az-wait [data-wait-action='score-compute'], \" + t + \" .ps-pop[data-pop='wait'] [data-ps-action='score-compute']\"); return b && !b.disabled && b !== window.__pressed ? b : null; }"
    for _ in range(12):
        until(page, f"([t, n]) => !!({ask})(t) || !document.querySelector(t + ' .score-notice, ' + t + ' .az-wait, ' + t + ' .ps-tag[data-tag=wait]') && ({drawn})([t, n])", [C, n], timeout=60)
        if not page.evaluate(f"(t) => {{ const b = ({ask})(t); if (!b) return false; window.__pressed = b; b.click(); return true; }}", C):
            return
    raise AssertionError("the plot never drew")


def test_a_layer_being_written_shows_the_dataset_changing_notice_for_vs_rest_and_draws_by_itself(page, served_csr_ask):
    """The universe is read from the kept gene statistics, so a layer written to just now has none to give: Mean draws, "vs. rest" says
    the layer is being written to and asks again by itself (no button), and draws when writing has stopped."""
    from annzarro.tests.core.moments_helpers import age_recent, overwrite_a_chunk
    _open(page, served_csr_ask, {G: _plot(color=_stat()), GA: _grouping()})
    _settle(page)
    overwrite_a_chunk(served_csr_ask[1], "csr", 1, layer="logged")               # written just now: not settled
    axis_sets.choose_aggregation(page, C, "color", "mean_vs_rest")
    _until_notice(page, "awaiting")
    _act(page, "score-compute")
    said = _until_notice(page, "changing")
    assert said["text"].startswith("'logged' is being written to. Mean difference vs. rest is drawn when writing has stopped."), said
    assert page.locator(f"{C} .score-notice [data-ps-action]").count() == 0, "no button while the page asks again by itself"
    age_recent(served_csr_ask[1], 400)                                            # writing has stopped
    _settle(page)
    assert _notice(page) is None


# ------------------------------------------------------------------ a signed statistic colours red-blue around 0 unless a map was picked

def _settings(page):
    return page.evaluate("(id) => { const c = window.PanelManager.getPanel(id).getConfig(); return { scale: c.colorScale, centred: !!c.centeringActive, note: c.signedColourDefault === true }; }", G)


def _marker(page):
    return page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); const m = ((gd && gd.data) || []).map(d => d.marker).find(m => m && Array.isArray(m.color));
        return m ? { cmin: m.cmin, cmax: m.cmax, first: JSON.stringify(m.colorscale[0]) } : null; }""", C)


def test_a_signed_statistic_takes_red_blue_centred_on_zero_and_gives_the_default_back(page, served):
    _open(page, served, {G: _plot(color=_stat()), GA: _grouping()})
    _wait_colours(page, 40)
    before = _settings(page)
    assert before["scale"] != "RdBu" and not before["centred"] and not before["note"], before
    default = before["scale"]
    axis_sets.choose_aggregation(page, C, "color", "mean_vs_rest")
    _until_values(page, _want())
    assert _settings(page) == {"scale": "RdBu", "centred": True, "note": True}
    until(page, """(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); const m = ((gd && gd.data) || []).map(d => d.marker).find(m => m && Array.isArray(m.color));
        return !!m && m.cmin === -m.cmax && m.cmax > 0; }""", C, timeout=30)
    # leaving it gives the plot's own map back, while nobody moved it
    axis_sets.choose_aggregation(page, C, "color", "mean")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().colorScale !== 'RdBu'", G)
    assert _settings(page) == {"scale": default, "centred": False, "note": False}


def test_a_map_the_user_picked_wins_and_an_old_link_is_unchanged(page, served):
    _open(page, served, {G: _plot(color=_stat(), colorScale="Viridis"), GA: _grouping()})
    _wait_colours(page, 40)
    axis_sets.choose_aggregation(page, C, "color", "mean_vs_rest")
    _until_values(page, _want())
    assert _settings(page) == {"scale": "Viridis", "centred": False, "note": False}, "the user's map stays"
    # a link that already holds the statistic opens as it was stored: nothing is adopted at load
    page.goto("about:blank")
    _open(page, served, {G: _plot(color=_stat(stat="mean_vs_rest")), GA: _grouping()})
    _until_values(page, _want())
    stored = _settings(page)
    assert stored["scale"] != "RdBu" and not stored["centred"] and not stored["note"], stored

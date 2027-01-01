"""Ceilings are questions, not refusals (design-next/large-3d-083-amendment-1.md): a 3D plot above ``ui.defaults.three_d_max_points`` and a
Cell Plot the memory estimate rules out are drawn only on request, after a question that says what was tested and estimated. Nothing tried is
drawn again by itself (a grant is per plot, per size, this page only), a tab that ended on a try teaches no margin, and a size the browser
itself refuses to allocate cannot be tried.

The 200-cell fixture is served with ``large_plot_points`` 100 and ``three_d_max_points`` 150, so a 3D plot of 200 cells is above the line.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import re
import time

import pytest

from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_axis_title_restore import _start  # noqa: E402
from annzarro.tests.browser.test_large_3d import (  # noqa: E402,F401  (fixtures and helpers)
    CELL_TYPE, DRAWN, GD, PID, TILE, Z, link, open_plot, page, press)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

TOGGLE = f'{TILE} button[id^="z-axis-toggle-"]'
ASK = ".notification-ask"
LOW_HEAP = "  memory:\n    heap_gb: 0.004\n"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    proc, root = _start(tmp_path_factory.mktemp("home"), 100, extra_config="    three_d_max_points: 150\n")
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def tight_server(tmp_path_factory):
    """A browser page of 4 MB of JS memory: the heap one Cell Plot needs (5 MB) is more than the page holds even when empty (`doomed`)."""
    proc, root = _start(tmp_path_factory.mktemp("home"), 100, extra_config="    three_d_max_points: 150\n" + LOW_HEAP)
    yield root
    proc.terminate()
    proc.wait(10)


def store(page, key, value):
    """Put a localStorage value in place before the app starts (once per page)."""
    page.add_init_script(f"if (!sessionStorage.__seeded_{key}) {{ sessionStorage.__seeded_{key} = '1'; "
                         f"localStorage.setItem({json.dumps(key)}, {json.dumps(json.dumps(value))}); }}")


def ask_lines(page):
    return page.evaluate("() => document.querySelector('.notification-ask .notification-message, .notification-ask').innerText")


def test_the_3d_toggle_above_the_line_shows_the_panels_refusal_and_a_try_draws_on_the_typed_path(page, server):
    open_plot(page, server, CELL_TYPE, z=None)
    why = ("3D plots above 150 cells are drawn only on request: little or nothing is tested beyond that size. "
           "This plot has 200. Click for the estimate and the choice to try it.")
    assert page.get_attribute(TOGGLE, "aria-disabled") is None and page.get_attribute(TOGGLE, "disabled") is None
    described = page.evaluate("(s) => document.getElementById(document.querySelector(s).getAttribute('aria-describedby')).textContent", TOGGLE)
    assert described == why
    page.focus(TOGGLE)
    page.wait_for_function("(w) => [...document.querySelectorAll('.tooltip.show .tooltip-inner')].some(e => e.textContent === w)", arg=why, timeout=5000)
    page.keyboard.press("Enter")
    # the panel's refusal is the one gate: a tag on the plot, which stays 2D, says what a try risks and offers it; no popover opens
    page.wait_for_selector(f"{TILE} .ps-tag[data-tag='refused']", timeout=10000)
    assert page.locator(ASK).count() == 0
    page.evaluate("(g) => document.querySelector(g).closest('.tile').querySelector('.ps-tag[data-tag=\"refused\"]').click()", GD)
    pop = page.inner_text(f"{TILE} .ps-pop[data-pop='refused']")
    for line in ("3D plots above 150 cells are drawn only on request, and this plot has 200",
                 "Estimated time to draw: <1 s. (from 2D plots; 3D is not timed at this size)",
                 "The tab may stop responding, or the browser may close it with every panel."):
        assert line in pop, (line, pop)
    assert page.evaluate("(g) => document.querySelector(g).data.some(t => t.type === 'scattergl') && !document.querySelector(g)._fullLayout.scene", GD)
    page.click(f"{TILE} .ps-pop[data-pop='refused'] [data-ps-action='try-anyway']")
    until(page, "(g) => { const gd = document.querySelector(g); return !!gd && !!gd._fullLayout && !!gd._fullLayout.scene && gd.data.some(t => t.type === 'scatter3d'); }", GD, timeout=60)
    status = page.evaluate("(g) => document.querySelector(g).__azLarge3d()", GD)
    assert status["blocked"] == [] and status["flat"] == status["traces"] > 0, status
    tags = {t[0]: t for t in page.evaluate("(g) => [...document.querySelector(g).closest('.tile').querySelectorAll('.plot-status .ps-tag')].map(t => [t.dataset.tag, t.textContent.trim(), t.getAttribute('title')])", GD)}
    assert tags["tried"][1] == "Drawn on request"
    assert tags["tried"][2] == "This plot is larger than what was tested or estimated to fit. You chose to try it."
    # a recolour does not ask again
    page.evaluate("(id) => window.PanelManager.getPanel(id).refreshPlot()", PID)
    until(page, DRAWN, GD, timeout=60)
    assert page.locator(ASK).count() == 0
    # the size is now tested in this browser (readTried), so the line rises to it: a later visit does not ask about 200 cells. The grant itself
    # is the page's memory only: with the record forgotten, a new page refuses the plot again
    assert json.loads(page.evaluate("() => localStorage.getItem('annzarro_memory_tried')"))["3d"]["ok"]["n"] == 200
    page.evaluate("() => localStorage.removeItem('annzarro_memory_tried')")
    page.goto("about:blank")
    page.goto(link(server, CELL_TYPE))
    page.wait_for_selector(f"{TILE} .coverage-placeholder", timeout=60000)
    refusal = " ".join(page.inner_text(f"{TILE} .coverage-placeholder").split())
    assert "3D plots above 150 cells are drawn only on request, and this plot has 200: show up to 150 cells, turn 3D off, or try it anyway" in refusal, refusal
    actions = [a.get_attribute("data-ps-action") for a in page.locator(f"{TILE} .coverage-placeholder [data-ps-action]").all()]
    assert actions == ["subset-n:150", "subset", "3d-off", "try-anyway"], actions


def test_a_cell_plot_the_estimate_rules_out_can_be_tried_but_a_table_cannot(page, tight_server):
    page.goto(link(tight_server, CELL_TYPE, z=None))
    page.wait_for_selector(f"{TILE} .coverage-placeholder [data-ps-action='try-anyway']", timeout=60000)
    actions = [a.get_attribute("data-ps-action") for a in page.locator(f"{TILE} .coverage-placeholder [data-ps-action]").all()]
    assert "draw-anyway" not in actions and actions[-1] == "try-anyway", actions
    # the panel's refusal is the one gate: it carries everything the question did, and its Try anyway asks nothing more
    text = " ".join(page.inner_text(f"{TILE} .coverage-placeholder").split())
    want = page.evaluate("""async (id) => { const ui = await import('/static/js/utils/memory-guard-ui.js'); const m = await import('/static/js/utils/memory-guard.js');
        const r = ui.drawCheck({ id, kind: 'cell-plot', n: 200, large: true, colour: 'categorical', threeD: false }); return m.emptyPageWhy(r, '200 points'); }""", PID)
    assert want in text, (want, text)
    for line in ("Estimated time to draw: <1 s.", "The tab may stop responding, or the browser may close it with every panel."):
        assert line in text, (line, text)
    page.click(f"{TILE} .coverage-placeholder [data-ps-action='try-anyway']")
    until(page, DRAWN, GD, timeout=60)
    assert page.locator(f"{TILE} .coverage-placeholder").count() == 0
    assert page.locator(ASK).count() == 0, "no second question"


def test_a_tab_that_ended_on_a_try_is_not_sent_into_the_plot_again_and_teaches_no_margin(page, server):
    # a 2D plot of 200 cells: the 3D line comes first for a 3D one (refused above the line before the guard is asked)
    store(page, "annzarro_memory_pending", {"panel": PID, "n": 200, "action": "draw", "tried": True, "threeD": False,
                                            "at": int(time.time() * 1000), "page": "an-earlier-page"})
    page.goto(link(server, CELL_TYPE, z=None))
    page.wait_for_selector(f"{TILE} .coverage-placeholder", timeout=60000)
    text = " ".join(page.inner_text(f"{TILE} .coverage-placeholder").split())
    assert "Not drawn: the tab ended last time" in text, text
    assert "The browser tab ended while it tried this plot of 200 points." in text, text
    actions = [a.get_attribute("data-ps-action") for a in page.locator(f"{TILE} .coverage-placeholder [data-ps-action]").all()]
    assert actions[-2:] == ["subset", "try-anyway"] and "draw-anyway" not in actions, actions
    stored = page.evaluate("() => [localStorage.getItem('annzarro_memory_margin'), localStorage.getItem('annzarro_memory_tried')]")
    assert stored[0] is None, "a tried crash teaches no margin"
    assert json.loads(stored[1])["2d"]["ended"]["n"] == 200
    # the refusal carries the tab-ended line of the record, and draws nothing by itself
    assert "This browser's tab ended on" in text and "while it tried 200 cells." in text, text
    assert page.evaluate("(g) => !document.querySelector(g)", GD) or not page.evaluate("(g) => { const d = document.querySelector(g); return !!(d && d._fullLayout); }", GD)


def test_a_size_this_browser_drew_in_3d_is_not_asked_about(page, server):
    store(page, "annzarro_memory_tried", {"v": 1, "2d": {"ok": None, "ended": None}, "3d": {"ok": {"n": 200, "at": int(time.time() * 1000)}, "ended": None}})
    open_plot(page, server, CELL_TYPE, z=None)
    assert page.get_attribute(TOGGLE, "aria-describedby") is None, "no reason: 200 cells are tested here"
    page.click(TOGGLE)
    until(page, "(g) => { const gd = document.querySelector(g); return !!gd && !!gd._fullLayout && !!gd._fullLayout.scene && gd.data.some(t => t.type === 'scatter3d'); }", GD, timeout=60)
    assert page.locator(ASK).count() == 0


def refusing(limit):
    """An allocator that refuses a typed array of more than `limit` bytes, as a browser with a small array-buffer budget does."""
    return """() => { window.__annzarroAllocator = (type, length) => {
    const T = {u8: Uint8Array, u16: Uint16Array, u32: Uint32Array, f32: Float32Array, f64: Float64Array}[type];
    if (length * T.BYTES_PER_ELEMENT > %d) throw new RangeError('Array buffer allocation failed');
    return new T(length); }; }""" % limit


def test_a_refused_probe_can_be_tried_and_the_draw_probes_only_the_buffers_it_really_fills(page, server):
    """The probe asks for the draw's modelled peak (40 or 54 B a point): 200 points need a 6,000 byte block, which this browser refuses. The real
    buffers (the key, X, Y, Z: at most 800 bytes) it gives: a tried draw asks for those only, and goes ahead."""
    page.add_init_script(f"({refusing(3600)})()")
    page.goto(link(server, CELL_TYPE))
    page.wait_for_selector(f"{TILE} .coverage-placeholder [data-ps-action='try-anyway']", timeout=60000)
    page.click(f"{TILE} .coverage-placeholder [data-ps-action='try-anyway']")
    until(page, "(g) => { const gd = document.querySelector(g); return !!gd && !!gd._fullLayout && !!gd._fullLayout.scene && gd.data.some(t => t.type === 'scatter3d'); }", GD, timeout=60)
    assert page.locator(f"{TILE} .coverage-placeholder").count() == 0


def test_a_refusal_whose_subset_parts_divide_the_cells_exactly_is_tried_like_any_other(page, server):
    """The real-store run at 600M cells (3 parts of 200M exactly) was refused again after Try anyway while 700M (4 parts) drew: the same shape here is
    200 cells and a browser giving 5,000 bytes at a time, which refuses the modelled transient block (6,000) and suggests 2 parts of 100."""
    page.add_init_script(f"({refusing(5000)})()")
    page.add_init_script(f"({COUNT_ASKS})()")
    page.goto(link(server, CELL_TYPE, z=None))
    page.wait_for_selector(f"{TILE} .coverage-placeholder [data-ps-action='try-anyway']", timeout=60000)
    text = " ".join(page.inner_text(f"{TILE} .coverage-placeholder").split())
    assert "(2 parts of 100)" in text, text
    assert "Tested on this kind" not in text and "Estimated time to draw: <1 s." in text and "The tab may stop responding" in text, text
    page.click(f"{TILE} .coverage-placeholder [data-ps-action='try-anyway']")
    until(page, DRAWN, GD, timeout=60)
    assert page.locator(f"{TILE} .coverage-placeholder").count() == 0


@pytest.fixture(scope="module")
def one_gate_server(tmp_path_factory):
    """Plots above 100 cells are large, a view above 50 cells is heavy, and the page gives 5,000 bytes of array buffers: an empty page loads
    anything, and any Cell Plot of 150 or 200 cells is over what the page gives (the 700M link on a real browser: 34 GB against 17)."""
    proc, root = _start(tmp_path_factory.mktemp("home"), 100, extra_config="    subset_threshold: 50\n  memory:\n    buffers_gb: 0.000005\n")
    yield root
    proc.terminate()
    proc.wait(10)


#: counts what the page asks of the user: questions (the notification ask) and Try anyway buttons that were ever offered
COUNT_ASKS = """() => { window.__asks = 0; window.__tryButtons = 0;
    const seen = (n, sel) => n.nodeType === 1 && (n.matches(sel) || !!n.querySelector(sel));
    new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => {
        if (seen(n, '.notification-ask')) window.__asks++;
        if (seen(n, "[data-ps-action='try-anyway']")) window.__tryButtons++;
    }))).observe(document, { childList: true, subtree: true }); }"""


def test_a_link_to_a_plot_the_page_cannot_hold_is_decided_once_at_the_card_and_never_again(page, one_gate_server):
    """The 700M link of the operator met three gates in a row: the card (which priced the load with no plots open, so it said nothing of memory),
    the panel's refusal, and the question that refusal opened. The card prices the link's own Cell Plots now, so its Open is the one decision;
    a plot it did not price is met by the panel's refusal alone (the next test)."""
    page.add_init_script(f"({COUNT_ASKS})()")
    page.goto(one_gate_server + "/")
    page.goto(link(one_gate_server, CELL_TYPE, z=None, subset={"n": 150, "seed": 0}, store_fp={"n_obs": 200, "n_var": 20}))
    page.wait_for_selector("#open-link-open", state="visible", timeout=60000)
    page.wait_for_selector("#open-link-card .open-link-heavy", timeout=30000)
    assert "The tab may stop responding" in page.inner_text("#open-link-card"), "the card is the try: it says what a try risks"
    page.click("#open-link-open")
    until(page, DRAWN, GD, timeout=60)
    assert page.evaluate("() => [window.__asks, window.__tryButtons]") == [0, 0], "no question and no Try anyway after the card"
    assert page.locator(f"{TILE} .coverage-placeholder").count() == 0


def test_a_plot_refused_on_a_plain_draw_is_one_gate_and_the_refusal_is_gone_while_it_draws(page, one_gate_server):
    """One Try anyway on the panel's refusal and the draw: the refusal does not stay on screen, with buttons, until the draw replaces it (a click
    on it was the second and third gate)."""
    held = []
    page.route(re.compile(r"/obsm/"), lambda route: held.append(route))   # the draw's data waits: the refusal would still be on screen
    page.add_init_script(f"({COUNT_ASKS})()")
    page.goto(link(one_gate_server, CELL_TYPE, z=None))
    page.wait_for_selector(f"{TILE} .coverage-placeholder [data-ps-action='try-anyway']", timeout=60000)
    page.click(f"{TILE} .coverage-placeholder [data-ps-action='try-anyway']")
    page.wait_for_function("(t) => !document.querySelector(t + \" .coverage-placeholder [data-ps-action]\")", arg=TILE, timeout=10000)
    assert "Drawing 200 points as asked" in page.inner_text(f"{TILE} .coverage-placeholder")
    for route in held:
        route.continue_()
    page.unroute(re.compile(r"/obsm/"))
    until(page, DRAWN, GD, timeout=60)
    assert page.evaluate("() => [window.__asks, window.__tryButtons]") == [0, 1]
    assert page.locator(f"{TILE} .coverage-placeholder").count() == 0


def test_a_tried_draw_whose_real_buffers_the_browser_refuses_too_ends_in_the_graceful_placeholder(page, server):
    page.add_init_script(f"({refusing(500)})()")
    page.goto(link(server, CELL_TYPE))
    page.wait_for_selector(f"{TILE} .coverage-placeholder [data-ps-action='try-anyway']", timeout=60000)
    page.click(f"{TILE} .coverage-placeholder [data-ps-action='try-anyway']")
    page.wait_for_function("(t) => /The browser said: Array buffer allocation failed/.test(document.querySelector(t + ' .coverage-placeholder')?.textContent || '')",
                           arg=TILE, timeout=30000)
    text = " ".join(page.inner_text(f"{TILE} .coverage-placeholder").split())
    assert "This browser cannot hold 200 points" in text, text
    actions = [a.get_attribute("data-ps-action") for a in page.locator(f"{TILE} .coverage-placeholder [data-ps-action]").all()]
    assert "try-anyway" not in actions, "the same size is not tried twice"
    assert page.evaluate("() => 1 + 1") == 2, "the tab is alive"


@pytest.fixture(scope="module")
def block_server(tmp_path_factory):
    """Every plot is large (100) and every view of 200 cells is heavy (subset threshold 50), and nothing fits a 4 MB page: a memory block."""
    proc, root = _start(tmp_path_factory.mktemp("home"), 100, extra_config="    subset_threshold: 50\n" + LOW_HEAP)
    yield root
    proc.terminate()
    proc.wait(10)


def test_the_link_card_under_a_memory_block_is_a_try_and_opening_it_grants_the_load(page, block_server):
    """A heavy link the memory guard blocks: Open is enabled but not primary and not focused: an Enter is Cancel, and nothing opens; choosing it opens
    the plot, which passes the guard without a second question."""
    page.goto(block_server + "/")       # the address-bar question is asked of a link opened over a page, as test_link_confirm.py does
    page.goto(link(block_server, CELL_TYPE, z=None, subset={"n": 150, "seed": 0}, store_fp={"n_obs": 200, "n_var": 20}))
    page.wait_for_selector("#open-link-open", state="visible", timeout=60000)
    page.wait_for_selector("#open-link-card .open-link-heavy", timeout=30000)
    state = page.evaluate("""() => { const b = document.querySelector('#open-link-open'); return { disabled: b.disabled, primary: b.classList.contains('btn-primary'),
        focused: document.activeElement === b, card: document.querySelector('#open-link-card').textContent }; }""")
    assert state["disabled"] is False and state["primary"] is False and state["focused"] is False, state
    assert "The tab may stop responding, or the browser may close it with every panel." in state["card"]
    page.wait_for_function("() => { const m = document.querySelector('#open-link-card').closest('.modal'); return m.classList.contains('show') && !bootstrap.Modal.getInstance(m)._isTransitioning; }")
    page.keyboard.press("Enter")
    page.wait_for_selector("#open-link-open", state="hidden")
    waits.expect_stays(lambda: page.evaluate("() => window.annzarro.getDataset().status") == "none",
                       "Enter is Cancel: no dataset starts to open", page=page, seconds=1.5)
    assert page.locator(f"{TILE} .js-plotly-plot").count() == 0, "Enter is Cancel, not Open"
    page.goto(block_server + "/")
    page.goto(link(block_server, CELL_TYPE, z=None, subset={"n": 150, "seed": 0}, store_fp={"n_obs": 200, "n_var": 20}))
    page.wait_for_selector("#open-link-open", state="visible", timeout=60000)
    page.wait_for_selector("#open-link-card .open-link-heavy", timeout=30000)
    page.click("#open-link-open")
    until(page, DRAWN, GD, timeout=60)
    assert page.locator(f"{TILE} .coverage-placeholder").count() == 0, "the load is granted: no second question"


@pytest.fixture(scope="module")
def plain_server(tmp_path_factory):
    proc, root = _start(tmp_path_factory.mktemp("home"), 100)
    yield root
    proc.terminate()
    proc.wait(10)


def test_the_subset_dialog_prices_a_large_3d_plot_by_the_large_model_and_offers_every_size(page, plain_server):
    """On the first 0.8.3 branch a 3D Cell Plot above the threshold was priced by the regular model (about 660 B a point: 6.6 GB at 10M, 197 GB at
    300M), and the size buttons were greyed. It is priced by the large 3D model now (about 54 B a point), and a size the estimate rules out is a try."""
    open_plot(page, plain_server, CELL_TYPE)
    entry = page.evaluate("async (id) => { const g = await import('/static/js/utils/memory-guard-ui.js'); const e = g.ledger.get(id); return { large: e.large, threeD: e.threeD }; }", PID)
    assert entry == {"large": True, "threeD": True}
    # a computer of 16 GB: 10M and 100M cells in 3D fit by the large model (about 0.7 GB and 7 GB with the margin, as measured sizes go); by
    # the regular model they were refused (6.6 GB of JS heap at 10M, against a 4 GB page)
    verdicts = page.evaluate("""async () => { const { Config } = await import('/static/js/config.js'); const g = await import('/static/js/utils/memory-guard-ui.js');
        Config.DEFAULTS.MEMORY = { total_gb: 16, margin: 0.2 };
        return [1e7, 1e8].map(n => { const r = g.subsetCheck(n, 100); return [r.verdict, r.changed, r.binding, r.binding && r.limitBytes]; }); }""")
    # Safari ends a page at a limit of its own, 7 GB where the page cannot see the computer's memory (utils/memory-guard.js BUFFER_CEILING_GB):
    # 100M cells are over it there, and for that reason alone
    webkit = page.context.browser.browser_type.name == "webkit"
    assert verdicts == [["ok", 1, None, None], ["block", 1, "buffers", 7e9] if webkit else ["ok", 1, None, None]], verdicts
    page.click("#subset-button")
    page.wait_for_selector("#subset-preset-all", state="visible")
    assert not page.is_disabled("#subset-n-all")
    assert page.evaluate("() => [...document.querySelectorAll('#subset-presets .subset-preset')].every(c => !c.disabled && c.getAttribute('aria-disabled') !== 'true')")
    assert "no table filters or extra hover columns" in page.inner_text("#subset-modal")


@pytest.fixture(scope="module")
def regular_tight_server(tmp_path_factory):
    """Plots of up to 1,000 cells are regular, and the page holds 4 MB: the plot is doomed, and not a large one."""
    proc, root = _start(tmp_path_factory.mktemp("home"), 1000, extra_config=LOW_HEAP)
    yield root
    proc.terminate()
    proc.wait(10)


def test_a_tried_regular_plot_is_tagged_and_recorded_like_a_large_one(page, regular_tight_server):
    page.goto(link(regular_tight_server, CELL_TYPE, z=None))
    page.wait_for_selector(f"{TILE} .coverage-placeholder [data-ps-action='try-anyway']", timeout=60000)
    page.click(f"{TILE} .coverage-placeholder [data-ps-action='try-anyway']")
    until(page, "(g) => { const gd = document.querySelector(g); return !!gd && !!gd._fullLayout && !gd.__isLarge && gd.data.length > 0; }", GD, timeout=60)
    tags = {t[0]: t for t in page.evaluate("(g) => [...document.querySelector(g).closest('.tile').querySelectorAll('.plot-status .ps-tag')].map(t => [t.dataset.tag, t.textContent.trim()])", GD)}
    assert tags["tried"][1] == "Drawn on request", tags
    until(page, "() => { const s = localStorage.getItem('annzarro_memory_tried'); return !!s && JSON.parse(s)['2d'].ok !== null; }", None, timeout=30)
    assert json.loads(page.evaluate("() => localStorage.getItem('annzarro_memory_tried')"))["2d"]["ok"]["n"] == 200


@pytest.fixture(scope="module")
def ask_server(tmp_path_factory):
    """Every plot above 100 cells is large, and a view of more than 50 cells asks before it grows (subset_threshold)."""
    proc, root = _start(tmp_path_factory.mktemp("home"), 100, extra_config="    subset_threshold: 50\n")
    yield root
    proc.terminate()
    proc.wait(10)


def test_the_subset_dialog_under_a_block_is_a_try_and_the_growth_question_is_too(page, ask_server):
    """A browser page that holds nothing blocks every size: Apply of the subset dialog says what it risks (Try N cells, not primary), and the
    growth question that follows a larger subset (Load all) is enabled, not primary and not focused."""
    page.goto(link(ask_server, CELL_TYPE, z=None, subset={"n": 20, "seed": 0}))
    until(page, "(g) => { const gd = document.querySelector(g); return !!gd && !!gd._fullLayout && gd.data.length > 0; }", GD, timeout=60)
    page.evaluate("async () => { const { Config } = await import('/static/js/config.js'); Config.DEFAULTS.MEMORY = { total_gb: 0.1, margin: 0.2 }; }")
    page.wait_for_selector("#subset-button", timeout=60000)
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible", timeout=10000)
    page.evaluate("() => { const n = document.getElementById('subset-n'); n.value = '150'; n.dispatchEvent(new Event('input', { bubbles: true })); }")
    page.wait_for_function("() => /^Try 150 cells$/.test(document.getElementById('subset-apply').textContent)", timeout=15000)
    cls = page.get_attribute("#subset-apply", "class")
    assert "btn-outline-secondary" in cls and "btn-primary" not in cls
    assert not page.is_disabled("#subset-apply")
    assert page.evaluate("() => document.activeElement === document.getElementById('subset-apply')") is False
    # every cell: the growth question of the dialog (200 cells are far more than the 20 shown) asks, and its Load all is a try as well
    page.evaluate("() => { const a = document.getElementById('subset-enabled'); a.checked = false; a.dispatchEvent(new Event('change', { bubbles: true })); }")
    page.wait_for_selector("#subset-load-all", state="visible", timeout=15000)
    cls = page.get_attribute("#subset-load-all", "class")
    assert not page.is_disabled("#subset-load-all") and "btn-primary" not in cls, cls
    assert page.evaluate("() => document.activeElement === document.getElementById('subset-load-all')") is False


def test_a_placeholder_drawn_on_the_panel_does_not_take_its_grant_away(page, server):
    """The race of the real-store runs: after Try anyway the panel meets placeholders (a refusal replaced, a cancelled load); drawPlaceholder
    forgets the panel's memory entry, and that took the grant with it: the draw's own probe then refused the size again."""
    open_plot(page, server, CELL_TYPE, z=None)
    kept = page.evaluate("""async (id) => { const g = await import('/static/js/utils/memory-guard-ui.js'); const s = await import('/static/js/utils/panel-surface.js');
        g.grantTry(id, { n: 600000000, threeD: false });
        const host = document.querySelector('.tile[data-tile-id="' + id + '"] .js-plotly-plot') || document.getElementById('plot-container-' + id);
        const before = g.triedFor(id, 600000000, false);
        g.forget(id);                                                        // what drawPlaceholder does
        const afterForget = g.triedFor(id, 600000000, false);
        s.drawPlaceholder(document.getElementById('plot-container-' + id), null, 'cells', { say: { severity: 'warning', headline: 'x', lines: ['y'] } });
        const afterPlaceholder = g.triedFor(id, 600000000, false);
        g.dropGrant(id);
        return [before, afterForget, afterPlaceholder, g.triedFor(id, 600000000, false), g.triedFor(id, 700000000, false)]; }""", PID)
    assert kept == [True, True, True, False, False], kept

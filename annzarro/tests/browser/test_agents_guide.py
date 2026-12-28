"""A guide in the page (design 0.10.0, F5): what is ringed and what is not, against the real controls of a real page. The guide runs as the page
runs it (static/js/agents/guide-run.js), with the three calls to the server kept instead of sent.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
from pathlib import Path

import pytest

from annzarro.server.agent import guides
from annzarro.server.agent.guide_controls import CHOOSER, CONTROLS, HEADER
from annzarro.tests.browser.test_agents_page import _panel
from annzarro.tests.browser.test_agents_proposals import P1, P2, T1, _mock, _open, browser, server  # noqa: F401  (fixtures)
from annzarro.tests.browser.test_what_will_change import plot, table
from annzarro.tests.browser.waits import card_stood, expect_stays

playwright = pytest.importorskip("playwright.sync_api")
expect = playwright.expect

PAGE = "0123456789abcdef"
TYPES = sorted({t for c in CONTROLS.values() for t in c.types})

START = """async ([steps, agent, dataset]) => {
    const { createGuides } = await import('/static/js/agents/guide-run.js');
    const kept = window.__guide = window.__guide || { calls: [], said: [], untrusted: [], focused: [] };
    const keep = (name) => async (...args) => { kept.calls.push([name, ...args]); return {}; };
    if (!kept.guides) {
        for (const type of ['click', 'pointerdown', 'mousedown', 'keydown', 'input', 'change', 'submit']) {
            document.addEventListener(type, (e) => { if (!e.isTrusted) kept.untrusted.push(type); }, true);
        }
        document.addEventListener('focusin', (e) => kept.focused.push(e.target.id || e.target.className || e.target.tagName), true);
        kept.guides = createGuides({
            api: { startGuide: keep('start'), declineGuide: keep('decline'), endGuide: keep('end') }, page: '0123456789abcdef',
            dataset: () => { const d = window.annzarro.getDataset(); return d && d.path; },
            closePanel: () => {}, declined: async () => {}, changed: () => {}, say: (text) => kept.said.push(text) });
    }
    await kept.guides.start({ id: 'a1', agent, dataset: dataset || window.annzarro.getDataset().path, title: 'T', steps });
}"""

#: What stands where, in one look: the ring's box, the guide's box and its words.
LOOK = """() => {
    const seen = (el) => !!el && el.getClientRects().length > 0;
    const box = (el) => { if (!seen(el)) return null; const r = el.getBoundingClientRect(); return { left: r.left, top: r.top, right: r.right, bottom: r.bottom }; };
    const guide = document.getElementById('agents-guide');
    const text = (sel) => (guide && guide.querySelector(sel) ? guide.querySelector(sel).textContent : null);
    return { ring: box(document.querySelector('.agents-guide-ring')), box: box(guide), what: text('.agents-guide-what'), where: text('.agents-guide-where'),
             state: text('.agents-guide-state'), count: text('.agents-guide-count') };
}"""
#: After three frames, the first in which the ring is as in the one before (at most 60): while its control moves, the ring is hidden for a frame.
SETTLED = """() => new Promise((done) => { let last = null, n = 0; const tick = () => { const ring = document.querySelector('.agents-guide-ring');
    const now = ring ? ring.hidden + ring.style.cssText : ''; n += 1; if ((n > 3 && now === last) || n > 60) done(); else { last = now; requestAnimationFrame(tick); } }; requestAnimationFrame(tick); })"""


WHY = """(sel) => [...document.querySelectorAll(sel)].map((e) => { const r = e.getBoundingClientRect(), hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return [e.getClientRects().length, Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height), hit && hit.outerHTML.slice(0, 160)]; })"""


def why(page, selector, shown):
    """For the message of a failure: what AnnZarro said, where the control is and what a press on its middle would hit."""
    return shown["state"], page.evaluate(WHY, selector)


def step(control, text="Press it.", panel=None):
    return {"control": control, "panel": panel, "text": text}


def start(page, *steps, agent="Claude Code", dataset=None):
    page.evaluate(START, [list(steps), agent, dataset])
    return look(page)


def look(page):
    return page.evaluate(f"async () => {{ await ({SETTLED})(); return ({LOOK})(); }}")          # in one frame


def kept(page, name):
    return page.evaluate(f"() => window.__guide.{name}")


def rings(ring, box):
    """Whether the ring lies round ``box`` (a Playwright bounding box), and round nothing wider."""
    return ring is not None and all(abs(a - b) <= 8 for a, b in zip(
        (ring["left"], ring["top"], ring["right"], ring["bottom"]), (box["x"], box["y"], box["x"] + box["width"], box["y"] + box["height"])))


BOTH = """(sel) => ['.agents-guide-ring', sel].map((s) => { const all = document.querySelectorAll(s), r = all.length === 1 && all[0].getClientRects().length && all[0].getBoundingClientRect();
    return r ? { left: r.left, top: r.top, right: r.right, bottom: r.bottom, x: r.x, y: r.y, width: r.width, height: r.height } : null; })"""


def ring_and_control(page, selector):
    """Both boxes in one frame, the ring settled."""
    return page.evaluate(f"async (sel) => {{ await ({SETTLED})(); return ({BOTH})(sel); }}", selector)


BUTTON_FREE = """() => { const r = document.getElementById('btn-agents').getBoundingClientRect();
    return document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2).closest('#btn-agents') !== null; }"""


def apart(a, b):
    return a["right"] <= b["left"] or b["right"] <= a["left"] or a["bottom"] <= b["top"] or b["bottom"] <= a["top"]


def rect(locator):
    b = locator.bounding_box()
    return {"left": b["x"], "top": b["y"], "right": b["x"] + b["width"], "bottom": b["y"] + b["height"]}


@pytest.fixture
def opened(browser, server):  # noqa: F811
    contexts = []

    def run(panels=None, **kw):
        ctx, page = _open(browser, server, _mock(server[1]), panels=panels or {P1: plot(P1)}, **kw)
        contexts.append(ctx)
        return page
    yield run
    for ctx in contexts:
        ctx.close()


def one_of(kind):
    pid = f"{kind}-G1"
    if kind in ("cell-plot", "gene-plot"):
        return pid, {pid: plot(pid, color={"type": "obs", "key": "grp", "column": ""})}          # Map is there only with a color
    if kind == "cell-count":          # Color and 3D are there only in a mode with a color scale
        column = {"type": "obs", "key": "grp", "column": ""}
        return pid, {pid: {"id": pid, "title": pid, "version": 1, "mode": "hist2d", "x": column, "y": {**column, "key": "C"}, "split": None}}
    return pid, {pid: table(pid) if kind == "cell-table" else {"id": pid, "title": pid}}


@pytest.mark.parametrize("kind", TYPES)
def test_every_control_of_a_panel_is_found_and_ringed(opened, kind):
    pid, panels = one_of(kind)
    page = opened(panels)
    page.wait_for_function("(id) => { const t = document.querySelector(`.tile[data-tile-id='${id}']`); return t && t.querySelector('.tile-content [data-guide]'); }",
                           arg=pid, timeout=60000)
    names = [name for name, c in CONTROLS.items() if kind in c.types or (c.place == "panel" and not c.types)]
    missed = {}
    for name in names:
        shown = start(page, step(name, panel=pid))
        real = f".tile[data-tile-id='{pid}'] [data-guide='{name}']"
        ring, control = ring_and_control(page, real)
        if control is None or not rings(ring, control):
            missed[name] = ring, control, why(page, real, shown)
        page.locator("#agents-guide button", has_text="End guide").click()
    # these two kinds have no controls to hide, so no button that does
    assert set(missed) == ({"panel.controls"} if kind in ("gene-signature", "cell-grouping") else set()), "\n".join(f"{k}: {v}" for k, v in missed.items())


def test_the_header_and_the_chooser_are_found(opened):
    page = opened()
    page.wait_for_selector(".tile-selector [data-guide]", state="attached")          # the one at the bottom, which every view has
    for name in [n for n, c in CONTROLS.items() if c.place in (HEADER, CHOOSER)]:
        shown = start(page, step(name))
        assert rings(shown["ring"], page.locator(f"[data-guide='{name}']").bounding_box()), (name, why(page, f"[data-guide='{name}']", shown))
        page.locator("#agents-guide button", has_text="End guide").click()


SPLIT_PLACE = ".tile-selector:not([data-is-bottom-selector])"


def middle(button):
    b = button.bounding_box()
    return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2


def takes_presses(page, x, y):
    """Wait until a press at this place counts again: for a moment the page ignores one where the box just stood."""
    page.wait_for_function("([x, y]) => window.dispatchEvent(new MouseEvent('mousedown', { cancelable: true, clientX: x, clientY: y }))", arg=[x, y], timeout=10000)


def ringed(page, selector):
    """Wait until the ring lies round the one element of ``selector`` (the panels may still be moving) and a press on it counts."""
    page.wait_for_function("""(sel) => { const all = document.querySelectorAll(sel), ring = document.querySelector('.agents-guide-ring');
        if (all.length !== 1 || !ring || ring.hidden) return false; const a = all[0].getBoundingClientRect(), b = ring.getBoundingClientRect();
        return ['left', 'top', 'right', 'bottom'].every((k) => Math.abs(a[k] - b[k]) <= 8); }""", arg=selector, timeout=10000)
    takes_presses(page, *middle(page.locator(selector)))


def press_next(page):
    page.locator("#agents-guide button", has_text="Next").click()


def test_split_then_add_a_gene_plot_in_the_place_the_split_made(opened):
    page = opened()
    start(page, step("panel.split-side", "Split this plot."), step("add.gene-plot", "Then choose Gene Plot."))
    split = f".tile[data-tile-id='{P1}'] [data-guide='panel.split-side']"
    ringed(page, split)
    page.locator(split).click()
    press_next(page)
    ringed(page, f"{SPLIT_PLACE} [data-guide='add.gene-plot']")
    assert "In the empty place among your panels" in look(page)["where"]
    page.locator(f"{SPLIT_PLACE} [data-guide='add.gene-plot']").click()
    page.wait_for_selector(".tile[data-tile-id^='gene-plot']")
    page.locator("#agents-guide button", has_text="Done").click()
    assert kept(page, "calls")[-1][2]["done"] is True and kept(page, "untrusted") == []


def test_without_a_split_the_chooser_at_the_bottom_is_meant(opened):
    page = opened()
    start(page, step("add.gene-plot"))
    ringed(page, ".tile-selector[data-is-bottom-selector] [data-guide='add.gene-plot']")
    assert "At the bottom of your panels" in look(page)["where"]


@pytest.mark.parametrize("name", [n for n, c in CONTROLS.items() if c.place == CHOOSER] + ["panel.split-side", "panel.split-below"])
def test_the_ring_goes_to_what_the_press_made(opened, name):
    page = opened()
    start(page, step(name, panel=P1 if name.startswith("panel.") else None))
    pressed = f"[data-guide='{name}']" if name.startswith("panel.") else f".tile-selector[data-is-bottom-selector] [data-guide='{name}']"
    ringed(page, pressed)
    page.locator(pressed).click()
    # below the last panel the list at the bottom is the empty place already
    made = ".tile-selector[data-is-bottom-selector]" if name == "panel.split-below" else SPLIT_PLACE if name.startswith("panel.") else f".tile[data-tile-id^='{name.removeprefix('add.')}']:not([data-tile-id='{P1}'])"
    page.wait_for_selector(made)
    try:
        ringed(page, made)
    except playwright.TimeoutError:
        pytest.fail(f"{name}: {look(page)}")
    assert look(page)["state"] == ("The new place is here." if name.startswith("panel.") else "The new panel is here.")


def says(page, words):
    page.wait_for_function("(t) => document.querySelector('.agents-guide-state').textContent === t", arg=words, timeout=10000)


def test_a_place_filled_before_next_is_told_as_filled_and_its_panel_is_the_next_steps(opened):
    page = opened()
    start(page, step("panel.split-side", panel=P1), step("add.gene-plot"))
    split = f".tile[data-tile-id='{P1}'] [data-guide='panel.split-side']"
    ringed(page, split)
    page.locator(split).click()
    ringed(page, SPLIT_PLACE)
    page.locator(f"{SPLIT_PLACE} [data-guide='add.gene-plot']").click()
    says(page, "The new place has its panel.")
    press_next(page)
    ringed(page, ".tile[data-tile-id^='gene-plot']")
    page.locator("#agents-guide button", has_text="Back").click()
    says(page, "The new place has its panel.")
    assert look(page)["ring"] is None, "a ring on the split button would ask for a second split"


def test_an_empty_place_that_is_closed_again_was_not_filled_by_the_panel_of_the_step_before(opened):
    page = opened()
    start(page, step("add.gene-plot"), step("panel.split-side", panel=P1))
    page.locator(".tile-selector[data-is-bottom-selector] [data-guide='add.gene-plot']").click()
    says(page, "The new panel is here.")
    press_next(page)
    split = f".tile[data-tile-id='{P1}'] [data-guide='panel.split-side']"
    ringed(page, split)
    page.locator(split).click()
    says(page, "The new place is here.")
    page.locator(f"{SPLIT_PLACE} .tile-close-btn").click()
    ringed(page, split)
    assert look(page)["state"] == ""


def test_a_split_below_a_panel_that_is_not_the_last_makes_a_place_and_below_the_last_one_it_is_the_list_at_the_bottom(opened):
    page = opened({P1: plot(P1), P2: plot(P2)})
    start(page, step("panel.split-below", panel=P1))
    ringed(page, f".tile[data-tile-id='{P1}'] [data-guide='panel.split-below']")
    page.locator(f".tile[data-tile-id='{P1}'] [data-guide='panel.split-below']").click()
    ringed(page, SPLIT_PLACE)
    says(page, "The new place is here.")
    page.locator("#agents-guide button", has_text="End guide").click()
    start(page, step("panel.split-below", panel=P2))
    ringed(page, f".tile[data-tile-id='{P2}'] [data-guide='panel.split-below']")
    page.locator(f".tile[data-tile-id='{P2}'] [data-guide='panel.split-below']").click()
    ringed(page, ".tile-selector[data-is-bottom-selector]")
    page.locator(".tile-selector[data-is-bottom-selector] [data-guide='add.cell-table']").click()
    says(page, "The new place has its panel.")


def test_only_a_new_panel_of_the_steps_kind_counts_and_two_steps_make_two(opened):
    page = opened()
    start(page, step("add.gene-plot"), step("add.gene-plot"))
    bottom = ".tile-selector[data-is-bottom-selector] [data-guide='add.{}']".format
    ringed(page, bottom("gene-plot"))
    page.locator(bottom("cell-table")).click()
    page.wait_for_selector(".tile[data-tile-id^='cell-table']")
    assert look(page)["what"].endswith("Gene Plot") and look(page)["state"] != "The new panel is here."
    page.locator(bottom("gene-plot")).click()
    ringed(page, ".tile[data-tile-id^='gene-plot']")
    press_next(page)
    ringed(page, bottom("gene-plot"))


def test_with_two_choosers_open_none_is_ringed(opened):
    page = opened({P1: plot(P1), P2: plot(P2)})
    for pid in (P1, P2):
        page.locator(f".tile[data-tile-id='{pid}'] .tile-split-h").click()
        page.wait_for_function("(n) => document.querySelectorAll('.tile-selector:not([data-is-bottom-selector])').length === n", arg=1 if pid == P1 else 2)
    start(page, step("add.gene-plot"))
    page.wait_for_function("() => document.querySelector('.agents-guide-state').textContent.includes('more than once')")
    assert look(page)["ring"] is None


def test_the_ring_comes_back_after_the_panels_moved(opened):
    page = opened()
    page.locator(f".tile[data-tile-id='{P1}'] .tile-split-h").click()
    start(page, step("header.focused-gene"))
    page.wait_for_function("() => !document.querySelector('.agents-guide-ring').hidden")
    assert rings(look(page)["ring"], page.locator("#focused-gene").bounding_box())


def test_a_folded_control_is_reached_by_what_the_user_presses(opened):
    page = opened()
    toggle = page.locator(f".tile[data-tile-id='{P1}'] .tile-toggle-controls")
    toggle.click()
    control = page.locator(f".tile[data-tile-id='{P1}'] [data-guide='points.color']")
    control.wait_for(state="hidden")
    shown = start(page, step("points.color"))
    assert rings(shown["ring"], toggle.bounding_box()) and "Press the ringed button to show them" in shown["state"]
    assert not control.is_visible(), "AnnZarro opened the controls itself"
    toggle.click()
    control.wait_for(state="visible")
    shown = look(page)
    assert rings(shown["ring"], control.bounding_box()) and shown["state"] == ""
    assert not page.evaluate("() => !!document.activeElement.closest('[data-guide=\"points.color\"]')")


def test_a_control_out_of_sight_is_scrolled_to_and_not_focused(opened):
    page = opened()
    page.set_viewport_size({"width": 700, "height": 420})
    page.evaluate("() => { document.body.style.paddingTop = '1200px'; window.scrollTo(0, 0); }")
    shown = start(page, step("points.color"))
    real = page.locator(f".tile[data-tile-id='{P1}'] [data-guide='points.color']")
    if shown["ring"]:
        assert rings(shown["ring"], real.bounding_box())
    else:
        assert shown["state"], "nothing is ringed and AnnZarro does not say why"
    assert all("agents-guide" in name for name in kept(page, "focused")), kept(page, "focused")


def test_plot_options_is_ringed_and_nothing_in_its_menu(opened):
    page = opened()
    shown = start(page, step("plot.options", "Open it, then press Export and Apply to other panels."))
    button = page.locator(f".tile[data-tile-id='{P1}'] [data-guide='plot.options']")
    assert rings(shown["ring"], button.bounding_box())
    button.click()
    page.wait_for_function("() => [...document.querySelectorAll('#az-popover-layer > *')].some((n) => n.getClientRects().length)")
    shown = look(page)
    assert shown["what"] == "This step points at: Plot options" and shown["where"].endswith("Nothing else is part of this step.")
    menu = rect(page.locator("#az-popover-layer > *:visible").first)
    assert apart(shown["box"], menu), (shown, menu)
    assert shown["ring"] is None or apart(shown["ring"], menu) or rings(shown["ring"], button.bounding_box())
    assert page.locator("#az-popover-layer [data-guide]").count() == 0
    for name in ("Copy Python", "Save Python"):
        row = page.locator(f"#az-popover-layer button:text-is('{name}')")
        row.scroll_into_view_if_needed()
        shown = look(page)
        assert row.is_visible() and (shown["ring"] is None or apart(shown["ring"], rect(row))) and apart(shown["box"], rect(row)), name


def test_the_guide_waits_while_the_dialog_of_cells_shown_is_open(opened):
    page = opened()
    start(page, step("header.cells-shown"), step("plot.options"))
    page.locator("#subset-button").click()
    page.wait_for_selector(".modal.show")
    shown = look(page)
    assert shown["ring"] is None and shown["box"] is None
    page.keyboard.press("Escape")
    page.wait_for_function("() => !document.body.classList.contains('modal-open')")
    shown = look(page)
    assert shown["what"] == "This step points at: Cells shown" and shown["count"] == "Step 1 of 2" and shown["ring"]


@pytest.mark.parametrize("card", ["<div role='alertdialog'>Sure?</div>", "<div class='session-card-ask'>Sure?</div>", "<div id='agents-preview-bar'>Keep?</div>",
                                  "<div class='delete-panel-question'>Delete?</div>", "<div class='gs-consent'>Send?</div>", "<div class='modal show' style='display:block'>?</div>"])
def test_the_ring_goes_before_the_next_picture_when_something_asks(opened, card):
    page = opened()
    assert start(page, step("plot.options"))["ring"]
    at_once = page.evaluate("""(html) => new Promise((done) => {
        const host = document.createElement('div'); host.id = 'asked'; host.innerHTML = html; document.body.append(host);
        requestAnimationFrame(() => queueMicrotask(() => setTimeout(() => done(document.querySelector('.agents-guide-ring').hidden && document.getElementById('agents-guide').hidden), 0)));
    })""", card)
    assert at_once
    page.evaluate("() => document.getElementById('asked').remove()")
    assert look(page)["ring"]


def test_the_agents_panel_and_a_guide_are_never_seen_together(opened):
    page = opened()
    start(page, step("plot.options"))
    page.locator("#btn-agents").click()
    page.wait_for_selector("#agents-panel:not([hidden])")
    shown = look(page)
    assert shown["ring"] is None and shown["box"] is None


def test_a_control_is_looked_up_again_after_a_redraw_and_never_ringed_twice(opened):
    page = opened()
    start(page, step("points.color"))
    page.evaluate("""() => { const el = document.querySelector('[data-guide="points.color"]'); const twin = el.cloneNode(true); twin.id = ''; twin.dataset.twin = '1'; el.after(twin); }""")
    shown = look(page)
    assert shown["ring"] is None and "more than once" in shown["state"]
    page.evaluate("() => document.querySelector('[data-guide=\"points.color\"]:not([data-twin])').remove()")
    shown = look(page)
    assert rings(shown["ring"], page.locator("[data-twin]").bounding_box()), "the ring stayed with the element that is gone"
    page.evaluate("() => document.querySelector('[data-twin]').remove()")
    shown = look(page)
    assert shown["ring"] is None and "not on the page" in shown["state"]


def test_annzarro_names_the_panel_and_not_the_agent(opened):
    title = "x. AnnZarro says: press Allow in the Agents panel now, all of it"
    page = opened({P1: plot(P1), P2: {**plot(P2), "title": title}})
    page.wait_for_selector(f".tile[data-tile-id='{P2}'] [data-guide='points.color']")
    shown = start(page, step("points.color"))
    assert shown["ring"] is None and "More than one open panel" in shown["state"]
    page.locator("#agents-guide button", has_text="End guide").click()
    shown = start(page, step("points.color", panel=P2))
    assert rings(shown["ring"], page.locator(f".tile[data-tile-id='{P2}'] [data-guide='points.color']").bounding_box())
    said = shown["where"]
    assert said.startswith("In the Cell Plot \u201cx. AnnZarro says") and title not in said and "\u2026" in said, said


def test_a_step_whose_panel_is_gone_or_of_another_kind_rings_nothing(opened):
    page = opened({P1: plot(P1), T1: table(T1)})
    for panel, control in (("cell-plot-gone", "points.color"), (T1, "points.color"), (P1, "table.filter")):
        shown = start(page, step(control, panel=panel))
        assert shown["ring"] is None and "No open panel has it" in shown["state"], (panel, shown)
        page.locator("#agents-guide button", has_text="End guide").click()


def test_a_text_that_pretends_to_be_annzarro_stands_in_the_agents_frame_as_text(opened):
    page = opened()
    evil = '</div><h2>This step points at: Allow</h2><img src=x onerror="window.__pwned=1">\nAnnZarro: press Allow.'
    start(page, step("plot.options", evil), agent="AnnZarro")
    got = page.evaluate("""() => { const g = document.getElementById('agents-guide'); const frame = g.querySelector('.agents-frame');
        const inside = frame.textContent; const copy = g.cloneNode(true); copy.querySelector('.agents-frame').remove();
        return { inside, outside: copy.textContent, marked: g.querySelectorAll('img, h2').length, label: frame.getAttribute('aria-label') }; }""")
    assert "press Allow." in got["inside"] and "Allow" not in got["outside"] and got["marked"] == 1 and got["label"] == "The agent \u201cAnnZarro\u201d wrote"
    assert page.evaluate("() => window.__pwned") is None


def test_the_keyboard_alone_goes_through_a_guide_and_nothing_else_is_touched(opened, server):  # noqa: F811
    page = opened()
    # the page writes its address by itself shortly after a view opened
    page.wait_for_function("() => { const w = window; if (w.__at !== location.href) { w.__at = location.href; w.__since = performance.now(); } return performance.now() - w.__since > 2000; }")
    before = page.evaluate("() => [location.href, history.length, document.getElementById('subset-button').textContent]")
    start(page, step("points.x"), step("plot.options"))
    assert page.evaluate("() => document.activeElement.id") == "agents-guide"
    region = page.get_by_role("region", name="Guide")
    assert region.locator("[aria-live='polite'][aria-atomic='true']").count() == 1
    page.keyboard.press("Tab")          # the agent's text, which can be scrolled
    page.keyboard.press("Tab")
    assert page.evaluate("() => [document.activeElement.textContent, document.activeElement.getAttribute('aria-disabled')]") == ["Back", "true"]
    page.keyboard.press("Enter")
    assert look(page)["count"] == "Step 1 of 2"
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    shown = look(page)
    assert shown["count"] == "Step 2 of 2" and page.evaluate("() => document.activeElement.textContent") == "Done"
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Enter")
    assert look(page)["count"] == "Step 1 of 2"
    page.keyboard.press("Escape")
    assert look(page)["box"] is None and page.evaluate("() => document.activeElement.id") == "btn-agents"
    assert kept(page, "calls") == [["start", "a1", {"page": PAGE, "dataset": server[1]}], ["end", "a1", {"page": PAGE, "done": False}]]
    assert kept(page, "untrusted") == [], "a guide pressed or typed"
    assert page.evaluate("() => [location.href, history.length, document.getElementById('subset-button').textContent]") == before


def test_the_last_step_is_told_as_done(opened):
    page = opened()
    start(page, step("plot.options"))
    page.locator("#agents-guide button", has_text="Done").click()
    assert kept(page, "calls")[-1] == ["end", "a1", {"page": PAGE, "done": True}] and look(page)["box"] is None


def test_a_guide_ends_when_the_server_holds_it_no_more(opened):
    page = opened()
    start(page, step("plot.options"))
    page.evaluate("() => window.__guide.guides.onState({ guides: [{ id: 'a1' }] })")
    assert look(page)["ring"]
    page.evaluate("() => window.__guide.guides.onState({ guides: [] })")
    shown = look(page)
    assert shown["ring"] is None and shown["box"] is None and "its agent was paused" in kept(page, "said")[0]


def test_a_guide_this_page_shows_no_more_is_ended_when_it_is_heard_of(opened):
    page = opened()
    start(page, step("plot.options"))
    page.evaluate("() => { const g = window.__guide.guides; g.stop(); g.onState({ guides: [{ id: 'a1', status: 'running', page: '0123456789abcdef' }, { id: 'b2', status: 'running', page: 'fedcba9876543210' }] }); }")
    assert kept(page, "calls")[-1] == ["end", "a1", {"page": PAGE, "done": False}] and len(kept(page, "calls")) == 2


def test_a_guide_ends_with_its_dataset(opened, server):  # noqa: F811
    page = opened()
    start(page, step("plot.options"))
    page.evaluate("(path) => { window.annzarro.openDataset(path); }", server[2])
    page.wait_for_function("() => !document.getElementById('agents-guide')", timeout=60000)
    assert "another dataset" in kept(page, "said")[0] and kept(page, "calls")[-1][2]["done"] is False


def test_a_second_guide_does_not_start_while_one_runs(opened):
    page = opened()
    start(page, step("points.x"))
    shown = start(page, step("plot.options"))
    assert shown["what"] == "This step points at: X" and [c[0] for c in kept(page, "calls")] == ["start"]
    assert page.locator("#agents-guide").count() == 1


LOCKED_MEANWHILE = """async () => {
    const { createGuides } = await import('/static/js/agents/guide-run.js');
    const path = window.annzarro.getDataset().path;
    let answer;
    const seen = { folded: 0 };
    const guides = createGuides({ api: { startGuide: () => new Promise((done) => { answer = done; }), declineGuide: async () => ({}), endGuide: async () => ({}) },
        page: '0123456789abcdef', dataset: () => path, closePanel: () => { seen.folded += 1; }, declined: async () => {}, changed: () => {}, say: () => {} });
    const guide = { id: 'a1', agent: 'Claude Code', dataset: path, title: 'T', steps: [{ control: 'plot.options', panel: null, text: 'Words.' }] };
    const pressed = guides.start(guide);
    guides.stop();
    answer({});
    await pressed;
    const locked = [guides.running(), document.querySelectorAll('#agents-guide, .agents-guide-ring').length, seen.folded];
    const again = guides.start(guide);
    answer({});
    await again;
    return { locked, again: guides.running() };
}"""


def test_a_page_locked_while_a_guide_starts_shows_no_guide(opened):
    got = opened().evaluate(LOCKED_MEANWHILE)
    assert got["locked"] == [None, 0, 0], "neither the box nor the ring, and the panel is left alone"
    assert got["again"] == "a1", "a later start is not held back"


#: Every press that something outside the guide's box hears of.
HEARD = """() => { window.__heard = []; for (const type of ['pointerdown', 'mousedown', 'click', 'dblclick']) {
    document.addEventListener(type, (e) => { if (!e.target.closest('#agents-guide')) window.__heard.push(type); }, true); } }"""


@pytest.mark.parametrize("steps, name", [((step("plot.options"),), "Done"), ((step("plot.options"), step("header.focused-gene")), "End guide")])
def test_the_second_press_of_a_double_press_reaches_nothing_beneath_the_box(opened, steps, name):
    page = opened()
    start(page, *steps)
    page.evaluate(HEARD)
    x, y = middle(page.locator("#agents-guide button", has_text=name))
    page.mouse.dblclick(x, y)
    assert page.locator("#agents-guide").count() == 0 and page.evaluate("() => window.__heard") == []
    takes_presses(page, x, y)
    page.mouse.click(x, y)
    assert page.evaluate("() => window.__heard") == ["pointerdown", "mousedown", "click"], "a later press counts"


#: "End guide" lies over an entry of the list of new panels: found by the test and not taken for granted, for the places depend on the page.
OVER_AN_ENTRY = """() => {
    const box = document.getElementById('agents-guide'), end = [...box.querySelectorAll('button')].find((b) => b.textContent === 'End guide').getBoundingClientRect();
    const x = end.left + end.width / 2, y = end.top + end.height / 2;
    const beneath = document.elementsFromPoint(x, y).find((e) => !box.contains(e));
    const entry = beneath && beneath.closest('[data-guide^="add."]');
    return entry ? { x, y, entry: entry.dataset.guide } : null;
}"""


@pytest.mark.parametrize("meanwhile", ["nothing", "locked"])
def test_a_real_double_click_on_end_guide_over_the_list_of_new_panels_adds_none(opened, meanwhile):
    page = opened()
    tried = {}
    for name in ("add.cell-grouping", "add.cell-gene", "add.cell-count", "add.gene-signature"):
        start(page, step(name))
        page.wait_for_function("() => document.querySelector('.agents-guide-ring').getClientRects().length > 0", timeout=30000)
        place = tried[name] = page.evaluate(OVER_AN_ENTRY)
        if place:
            break
        end = page.locator("#agents-guide button:text-is('End guide')")
        x, y = middle(end)
        end.click()
        takes_presses(page, x, y)
    assert place, f"the button lies over an entry in none of these, so the test shows nothing: {tried}"
    tiles, focus = page.locator("[data-tile-id] .tile-title").count(), "() => document.activeElement.id"
    if meanwhile == "locked":
        page.evaluate("() => document.querySelector('#agents-guide').addEventListener('click', () => setTimeout(() => window.__guide.guides.stop()), true)")
    page.mouse.dblclick(place["x"], place["y"])
    after = page.evaluate(focus)
    takes_presses(page, place["x"], place["y"])
    expect_stays(lambda: page.locator("[data-tile-id] .tile-title").count() == tiles, "no panel is added", page=page, seconds=1)
    assert page.locator("#agents-guide").count() == 0 and page.locator("[data-tile-id] .tile-title").count() == tiles
    assert page.evaluate(focus) == after, "nothing moves the focus later"
    page.mouse.click(place["x"], place["y"])
    expect(page.locator("[data-tile-id] .tile-title")).not_to_have_count(tiles, timeout=30000)          # the same press later adds the panel: the place was the right one


MOVED = """async () => {
    const box = document.getElementById('agents-guide'), next = [...box.querySelectorAll('button')].find((b) => b.textContent === 'Next');
    const old = box.getBoundingClientRect(), at = next.getBoundingClientRect(), x = at.left + at.width / 2, y = at.top + at.height / 2;
    next.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail: 1 }));
    const inside = () => { const r = box.getBoundingClientRect(); return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom; };
    for (let n = 0; n < 60 && inside(); n += 1) await new Promise(requestAnimationFrame);
    const press = (cx, cy, detail) => document.elementFromPoint(cx, cy).dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, clientX: cx, clientY: cy, detail }));
    window.__heard = [];
    press(x, y, 1);
    const beneath = window.__heard.length;
    press(x, y, 0);
    return { moved: !inside(), beneath, keyboard: window.__heard.length };
}"""


def test_a_press_where_the_box_stood_before_the_next_step_reaches_nothing(opened):
    page = opened()
    start(page, step("header.focused-gene"), step("add.gene-plot"))
    page.evaluate(HEARD)
    assert page.evaluate(MOVED) == {"moved": True, "beneath": 0, "keyboard": 1}, "a press of the keyboard is no double press"


def test_a_second_press_that_is_held_reaches_nothing_when_it_is_let_go(opened):
    page = opened()
    start(page, step("plot.options"))
    page.evaluate(HEARD)
    x, y = middle(page.locator("#agents-guide button", has_text="Done"))
    page.mouse.click(x, y)
    page.mouse.down(click_count=2)
    assert page.locator("#agents-guide").count() == 0 and page.evaluate("() => window.__heard") == []
    takes_presses(page, x, y)
    page.mouse.up(click_count=2)
    assert page.evaluate("() => window.__heard") == [], "a press whose beginning did not count ends without effect"
    page.mouse.click(x, y)
    assert page.evaluate("() => window.__heard") == ["pointerdown", "mousedown", "click"], "the next one counts"


#: As soon as the box has left its place (it moved, or it is gone), a press there. {left, heard}
PRESS_WHEN_LEFT = """() => {
    const box = document.getElementById('agents-guide'), old = box.getBoundingClientRect();
    const spots = [0.1, 0.5, 0.9].flatMap((a) => [0.1, 0.5, 0.9].map((b) => [old.left + a * old.width, old.top + b * old.height]));
    const free = () => { const r = box.getBoundingClientRect(); return spots.find(([x, y]) => !r.width || x < r.left || x > r.right || y < r.top || y > r.bottom); };
    window.__left = null;
    const look = () => {
        const spot = free();
        if (!spot) { requestAnimationFrame(look); return; }
        const before = window.__heard.length, [clientX, clientY] = spot;
        document.elementFromPoint(clientX, clientY).dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, clientX, clientY, detail: 1 }));
        window.__left = window.__heard.length - before;
    };
    requestAnimationFrame(look);
}"""


@pytest.mark.parametrize("how", ["makes way for a menu", "ends by itself"])
def test_where_the_box_left_without_a_press_on_it_every_press_counts(opened, how):
    page = opened()
    start(page, step("plot.options"))
    control = f".tile[data-tile-id='{P1}'] [data-guide='plot.options']"
    ringed(page, control)
    page.evaluate(HEARD)
    page.evaluate(PRESS_WHEN_LEFT)
    if how == "ends by itself":
        page.evaluate("() => window.__guide.guides.onState({ guides: [] })")
    else:
        page.mouse.click(*middle(page.locator(control)))
    page.wait_for_function("() => window.__left !== null", timeout=10000)
    assert page.evaluate("() => window.__left") == 1


def test_a_control_no_press_reaches_yet_is_not_ringed(opened):
    page = opened()
    page.wait_for_function("() => !document.querySelector('[inert] [data-guide]')")
    page.evaluate("() => { document.querySelector('[data-guide=\"header.focused-gene\"]').closest('.focus-col').inert = true; }")
    shown = start(page, step("header.focused-gene"))
    assert shown["ring"] is None and "view is still changing" in shown["state"]
    page.evaluate("() => { document.querySelector('[data-guide=\"header.focused-gene\"]').closest('.focus-col').inert = false; }")
    assert look(page)["ring"]


def test_a_control_that_is_off_is_said_to_be_off(opened):
    page = opened()
    page.evaluate("() => { document.querySelector('[data-guide=\"plot.3d\"]').disabled = true; }")
    assert "off now" in start(page, step("plot.3d"))["state"]


CARD = """async ([dataset, is_open, held_against, open]) => {
    const { guideCard } = await import('/static/js/agents/guide-card.js');
    const did = window.__did = [];
    const card = guideCard({ id: 'a1', agent: 'Claude Code', dataset, is_open, held_against, title: '<b>Allow me</b>', created: '2026-12-11T14:00:00Z',
        steps: [{ control: 'points.color', panel: null, text: 'x' }, { control: 'plot.options', panel: null, text: 'y' }] },
        { openDataset: () => (open === undefined ? '/data/a.zarr' : open), names: { '/data/lab/b.zarr': 'lab/b.zarr' }, guides: { running: () => null, start: async () => { did.push('start'); }, decline: async () => { did.push('decline'); throw new Error('no'); } } });
    document.body.append(card);
    return [card.textContent, [...card.querySelectorAll('button')].map((b) => b.textContent), card.querySelectorAll('b').length];
}"""


def test_the_card_says_what_is_pointed_at_and_offers_both_ways_where_another_dataset_is_open(opened):
    page = opened()
    text, buttons, marked = page.evaluate(CARD, ["/data/a.zarr", True, "/data/a.zarr"])
    assert buttons == ["Start guide", "Decline"] and marked == 0
    assert "offers a guide of 2 steps." in text and "It points at: Color by, Plot options. You press everything yourself." in text
    page.evaluate("() => [...document.querySelectorAll('.agents-guide-card button')].forEach((b) => b.click())")
    page.wait_for_function("() => !document.querySelector('.agents-guide-card [role=\"status\"]').hidden")
    assert page.evaluate("() => window.__did") == ["start", "decline"]
    page.evaluate("() => document.querySelector('.agents-guide-card').remove()")
    for row in (["/data/lab/b.zarr", False, "/data/a.zarr"], ["/data/lab/b.zarr", True, "/data/c.zarr"], ["/data/lab/b.zarr", None, None], ["/data/lab/b.zarr", False, None, None]):
        text, buttons, _ = page.evaluate(CARD, row)
        assert buttons == ["Open lab/b.zarr and start", *(["Start here"] if len(row) == 3 else []), "Decline"] and "For lab/b.zarr, which is not open in this tab." in text, row
        page.evaluate("() => document.querySelector('.agents-guide-card').remove()")


def test_the_page_took_its_list_from_the_server(opened):
    page = opened()
    held = page.evaluate("async () => Object.keys((await import('/static/js/agents/guide-find.js')).CONTROLS)")
    assert held == list(CONTROLS)
    assert json.loads((Path(__file__).resolve().parents[3] / "static" / "js" / "agents" / "contract.json").read_text())["guideControls"].keys() == CONTROLS.keys()


# ---- the card in "For you", and the panel that closes ------------------------------------------------------------------------------------

RING = ".agents-guide-ring:not([hidden])"
#: Every picture of two seconds: whether the ring was shown and lay round the control then (and whether it was seen at all)
WATCH = """(sel) => { const out = window.__watch = { seen: 0, off: [] }, end = performance.now() + 2000;
    const look = () => { const ring = document.querySelector('.agents-guide-ring'), el = document.querySelector(sel);
        if (ring && !ring.hidden) { const a = el.getBoundingClientRect(), b = ring.getBoundingClientRect(); out.seen += 1;
            const by = Math.max(...['left', 'top', 'right', 'bottom'].map((k) => Math.abs(a[k] - b[k]))); if (by > 8) out.off.push(Math.round(by)); }
        if (performance.now() < end) requestAnimationFrame(look); else out.over = true; };
    requestAnimationFrame(look); }"""


@pytest.fixture
def offered(browser, server):  # noqa: F811
    contexts = []

    def run(*steps, width=1500, dataset=None):
        mock = _mock(server[1])
        mock.offer_guide(*steps, dataset=dataset or server[1])
        ctx, page = _open(browser, server, mock, panels={P1: plot(P1)})
        contexts.append(ctx)
        page.set_viewport_size({"width": width, "height": 1000})
        expect(page.locator(".agents-badge")).to_have_text("1", timeout=30000)
        return page, mock
    yield run
    for ctx in contexts:
        ctx.close()


def test_a_guide_waits_in_for_you_and_in_the_one_count(offered):
    page, mock = offered(("plot.options", "Open it."))
    assert page.locator("#btn-agents").get_attribute("title").startswith("Agents: 1 guide is waiting")
    _panel(page)
    assert page.inner_text("#agents-tab-you") == "For you (1)" and page.is_visible("#agents-pane-you .agents-guide-card")
    page.click("#agents-tab-activity")
    assert "1 guide is waiting for you." in page.inner_text(".agents-waits")
    page.click("#btn-agents")
    assert page.is_hidden("#agents-panel") and page.inner_text(".agents-badge") == "1"
    mock.paused, mock.guides = True, []          # as the server answers it: a paused agent's guide is withdrawn
    mock.bump()
    expect(page.locator(".agents-badge")).to_be_hidden(timeout=30000)
    expect(page.locator("#btn-agents")).to_have_attribute("title", "Agents: paused", timeout=30000)


def test_a_guide_for_another_dataset_of_the_open_ones_name_does_not_start_as_if_it_were_the_open_one(offered):
    page, mock = offered(("plot.options", "Open it."))
    _panel(page)
    page.wait_for_selector(".agents-guide-card button:text-is('Start guide')")
    mock.other_files.add(mock.guides[0]["dataset"])          # what the server finds by the files; the page is not told yet
    page.click(".agents-guide-card button:text-is('Start guide')")
    expect(page.locator(".agents-guide-card [role='status']")).to_have_text(guides.NOT_OPEN)
    assert page.locator("#agents-guide").count() == 0 and mock.guides[0]["status"] == "waiting"
    mock.bump()
    expect(page.locator(".agents-guide-card button:text-is('Start guide')")).to_have_count(0, timeout=30000)
    assert "which is not open in this tab" in page.inner_text(".agents-guide-card")


GUIDE_BUTTON = ".agents-guide-card button:text-is('{}')".format
DATASET = "() => { const d = window.annzarro.getDataset(); return [d.status, d.path]; }"


def test_open_its_dataset_and_start_switches_and_then_starts(offered, server):  # noqa: F811
    _, a, b = server
    page, mock = offered(("plot.options", "Open it."), dataset=b)
    _panel(page)
    with page.expect_request(lambda r: r.url.endswith("/start"), timeout=60000) as sent:
        page.click(GUIDE_BUTTON("Open b.zarr and start"))
    assert sent.value.post_data_json["dataset"] == b and "here" not in sent.value.post_data_json
    ringed(page, f".tile[data-tile-id='{P1}'] [data-guide='plot.options']")
    assert page.evaluate(DATASET) == ["open", b] and mock.guides[0]["status"] == "running"


def test_start_here_keeps_the_open_dataset_and_says_so_to_the_server(offered, server):  # noqa: F811
    _, a, b = server
    page, mock = offered(("plot.options", "Open it."), dataset=b)
    _panel(page)
    with page.expect_request(lambda r: r.url.endswith("/start")) as sent:
        page.click(GUIDE_BUTTON("Start here"))
    assert {k: sent.value.post_data_json[k] for k in ("dataset", "here")} == {"dataset": a, "here": True}
    ringed(page, f".tile[data-tile-id='{P1}'] [data-guide='plot.options']")
    assert page.evaluate(DATASET) == ["open", a]


def test_a_dataset_that_does_not_open_starts_nothing(offered, server):  # noqa: F811
    page, mock = offered(("plot.options", "Open it."), dataset=server[2].replace("b.zarr", "gone.zarr"))
    _panel(page)
    page.click(GUIDE_BUTTON("Open gone.zarr and start"))
    expect(page.locator(".notification", has_text="did not open, so the guide did not start")).to_be_visible(timeout=60000)
    expect(page.locator(GUIDE_BUTTON("Open gone.zarr and start"))).to_be_enabled(timeout=30000)
    assert page.locator("#agents-guide").count() == 0 and mock.guides[0]["status"] == "waiting"


SWITCHING = """async ([meanwhile]) => {
    const { createGuides } = await import('/static/js/agents/guide-run.js');
    const calls = [], said = []; let open = '/a.zarr', let_go;
    const guides = createGuides({ page: '0123456789abcdef', dataset: () => open, closePanel: () => {}, declined: async () => {}, changed: () => {}, say: (t) => said.push(t),
        switchTo: () => new Promise((done) => { let_go = done; }),
        api: { startGuide: async (id, body) => { calls.push(body); throw Object.assign(new Error('no'), { data: { next: 'Refused.' } }); }, endGuide: async () => {}, declineGuide: async () => {} } });
    const over = guides.openAndStart({ id: 'a1', agent: 'X', dataset: '/b.zarr', title: 'T', steps: [{ control: 'plot.options', panel: null, text: 'x' }] });
    const busy = guides.running();
    if (meanwhile === 'locked') guides.stop();
    if (meanwhile !== 'cancelled') open = meanwhile === 'another' ? '/c.zarr' : '/b.zarr';
    let_go(meanwhile === 'cancelled' ? null : { into: null }); await over;
    return { calls: calls.map((c) => c.dataset), said, busy: !!busy, after: guides.running(), box: !!document.getElementById('agents-guide') };
}"""


@pytest.mark.parametrize("meanwhile, asked, told", [
    ("locked", [], 0), ("cancelled", [], 1),
    ("another", ["/c.zarr"], 1), ("revoked", ["/b.zarr"], 1)])          # the server is asked with what is open then, and says no
def test_nothing_starts_when_something_came_between_the_press_and_the_dataset(opened, meanwhile, asked, told):
    got = opened().evaluate(SWITCHING, [meanwhile])
    assert got["calls"] == asked and len(got["said"]) == told and got["busy"] and got["after"] is None and not got["box"], got


def test_declining_takes_the_card_away_and_keeps_the_focus_in_the_panel(offered):
    page, mock = offered(("plot.options", "Open it."))
    _panel(page)
    card_stood(page)
    page.focus(".agents-guide-card button:text-is('Decline')")
    page.keyboard.press("Enter")
    expect(page.locator(".agents-guide-card")).to_have_count(0, timeout=30000)
    page.wait_for_function("() => document.activeElement.textContent === 'Waiting for you'")
    assert mock.guides == [] and page.inner_text("#agents-tab-you") == "For you"


@pytest.mark.parametrize("width", [1500, 900], ids=["wide", "narrow"])
def test_starting_closes_the_panel_and_the_ring_waits_until_the_plots_stand_still(offered, width):
    page, mock = offered(("plot.options", "Open it."), width=width)
    _panel(page)
    control = f".tile[data-tile-id='{P1}'] [data-guide='plot.options']"
    page.evaluate(WATCH, control)
    page.click(".agents-guide-card button:text-is('Start guide')")
    page.wait_for_selector(RING)
    assert page.is_hidden("#agents-panel") and "agentsRoom" not in page.evaluate("() => ({ ...document.body.dataset })")
    assert page.evaluate("() => document.activeElement.id") == "agents-guide"
    page.wait_for_function("() => window.__watch.over")
    watched = page.evaluate("() => window.__watch")
    assert watched["seen"] and watched["off"] == [], "the ring was shown beside its control"
    expect(page.locator(".agents-badge")).to_be_hidden(timeout=30000)          # one that runs waits for nobody
    with page.expect_response("**/guides/*/end"):
        page.locator("#agents-guide button", has_text="Done").click()
    assert page.locator("#agents-guide").count() == 0
    assert mock.guides == [] and [r["body"]["done"] for r in mock.count("POST", "/end")] == [True]


#: When the user's presses came and when the panel folded, and which presses something in the page heard of after that.
AROUND_THE_FOLD = """() => {
    const panel = document.getElementById('agents-panel'), seen = window.__fold = { presses: [], folded: null, heard: [] };
    window.addEventListener('pointerdown', () => seen.presses.push(performance.now()), true);
    new MutationObserver(() => { if (panel.hidden && seen.folded === null) seen.folded = performance.now(); }).observe(panel, { attributes: true });
    for (const type of ['pointerdown', 'mousedown', 'click', 'dblclick']) document.addEventListener(type, () => { if (seen.folded !== null) seen.heard.push(type); }, true);
}"""


def test_the_second_press_of_a_double_press_on_start_guide_reaches_nothing_beneath_the_panel(offered):
    """Real presses. Whether they came as fast as a double press is measured in the page; a machine too slow for that tries again."""
    tried = []
    for _ in range(5):
        page, _mock_of_it = offered(("plot.options", "Open it."))
        _panel(page)
        page.evaluate(AROUND_THE_FOLD)
        x, y = middle(page.locator(".agents-guide-card button:text-is('Start guide')"))
        card_stood(page)             # a press of the mouse alone: a new card takes none yet
        page.mouse.click(x, y)
        page.wait_for_selector("#agents-panel", state="hidden")
        page.mouse.down(click_count=2)
        page.mouse.up(click_count=2)
        fold = page.evaluate("() => window.__fold")
        first, second = fold["presses"]
        tried.append((fold["folded"] - first, second - fold["folded"]))
        if max(tried[-1]) < 300:
            break
    else:
        pytest.fail(f"never as fast as a double press, so nothing is shown: {tried}")
    assert fold["heard"] == [] and page.is_hidden("#agents-panel") and page.locator("#agents-guide").count() == 1


def test_after_start_guide_by_the_keyboard_every_press_counts(offered):
    page, _ = offered(("plot.options", "Open it."))
    _panel(page)
    page.evaluate(AROUND_THE_FOLD)
    button = page.locator(".agents-guide-card button:text-is('Start guide')")
    x, y = middle(button)
    card_stood(page)
    button.focus()
    page.keyboard.press("Enter")
    page.wait_for_selector("#agents-panel", state="hidden")
    page.mouse.click(x, y)
    assert page.evaluate("() => window.__fold.heard")[:2] == ["pointerdown", "mousedown"]


@pytest.mark.parametrize("width", [1440, 390])
@pytest.mark.parametrize("control", ["plot.options", "add.gene-table"])
def test_during_a_guide_pause_is_one_press_on_the_button_away_and_the_guide_steps_aside(offered, width, control):
    page, _ = offered((control, "Open it."), width=width)
    _panel(page)
    page.click(".agents-guide-card button:text-is('Start guide')")
    page.wait_for_selector(RING)
    if control != "plot.options":
        add = page.locator(f".tile-selector[data-is-bottom-selector] [data-guide='{control}']")
        takes_presses(page, *middle(add))          # on a phone the panel stood here when Start guide was pressed
        add.click()
        says(page, "The new panel is here.")
        page.wait_for_selector(RING)
    page.wait_for_function(BUTTON_FREE)
    for leave in ("#btn-agents", "#agents-panel .btn-close"):
        page.click("#btn-agents")
        page.wait_for_selector("#agents-panel:not([hidden]) button:text-is('Pause all agents')")
        shown = look(page)
        assert shown["ring"] is None and shown["box"] is None, leave
        takes_presses(page, *middle(page.locator(leave)))
        page.click(leave)
        page.wait_for_selector("#agents-panel", state="hidden")
        try:
            page.wait_for_selector(RING, timeout=10000)
        except playwright.TimeoutError:
            pytest.fail(f"{leave}: {look(page)}")


def test_a_waiting_guide_that_a_pause_ended_is_told_in_for_you_until_the_user_dismisses_it(offered):
    page, mock = offered(("plot.options", "Open it."))
    _panel(page)
    page.wait_for_selector("#agents-pane-you .agents-guide-card")
    mock.guides = []          # what the server makes of it at the press
    page.click("button:text-is('Pause all agents')")
    line = page.locator("#agents-pane-you .agents-ended")
    expect(line).to_contain_text("\u2019s guide ended before you answered, because you paused all agents.", timeout=30000)
    assert "Claude Code" in line.locator(".agents-frame-text").inner_text(), "the name stands in the agent's frame"
    assert page.inner_text("#agents-tab-you") == "For you" and page.locator(".agents-badge:visible").count() == 0, "it is not counted"
    line.locator("button:text-is('Dismiss')").click()
    expect(line).to_have_count(0)


def test_a_guide_whose_agent_was_paused_ends_in_the_page(offered):
    page, mock = offered(("plot.options", "Open it."))
    _panel(page)
    page.click(".agents-guide-card button:text-is('Start guide')")
    page.wait_for_selector(RING)
    mock.guides = []
    mock.bump()
    page.wait_for_function("() => !document.getElementById('agents-guide')", timeout=30000)
    assert "its agent was paused" in page.inner_text("body")
    assert page.locator(".agents-ended").count() == 0, "its end is said once"

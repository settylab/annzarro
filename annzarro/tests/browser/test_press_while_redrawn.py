"""A button of a panel's status strip, or of a notice over its plot, does what it says when it is pressed while the words around it
change: by mouse, by touch and by key, with the focus kept. And Cancel in the loading badge stops every wait its pop-over names.

The store and the fake score route are test_gene_score_plots.py's.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import pytest

from annzarro.tests.browser import axis_sets
from annzarro.tests.browser import test_gene_score_plots as gs
from annzarro.tests.browser.test_gene_score_plots import C, page, served  # noqa: F401
from annzarro.tests.browser.test_memory_guard import until

POP = f"{C} .ps-pop[data-pop='wait']"
TAG = f"{C} .ps-tag[data-tag='wait']"
CANCEL = f"{POP} [data-ps-action='cancel']"

#: calls panel-surface.js on the plot, as the panels do
SURFACE = """async ([tile, name, ...args]) => { const m = await import('/static/js/utils/panel-surface.js');
    m[name](document.querySelector(tile + ' .js-plotly-plot'), ...args); }"""


def _progress(page, done):
    gs._frame(page, 0, type="progress", done=done, total=9, queue={"ahead": 0, "sharing": 0})
    until(page, "([tag, n]) => { const t = document.querySelector(tag); return !!t && t.textContent.includes(n + ' of 9 genes'); }", [TAG, str(done)])


def _computing(page, served):
    """A drawn plot whose colour, a score, is being computed."""
    gs._slow(page, "auto", 30)
    gs._open(page, served, plots=(("cell-plot-C", gs._cell("cell-plot-C", color={"type": "none", "key": "", "column": ""})),))
    until(page, "(t) => { const g = document.querySelector(t + ' .js-plotly-plot'); return !!(g && g.data && g.data.length); }", C)
    axis_sets.pick_set(page, C, "color", gs.SIG)
    until(page, "() => window.__ctls.length === 1")
    _progress(page, 1)


def _press(page, selector, how, meanwhile):
    """Press what `selector` names, run `meanwhile` before letting go."""
    if how == "key":
        page.focus(selector)
        page.keyboard.down("Space")
        meanwhile()
        assert page.evaluate("(s) => document.activeElement === document.querySelector(s)", selector), "the focus is still on it"
        page.keyboard.up("Space")
        return
    box = page.locator(selector).bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    if how == "mouse":
        page.mouse.move(x, y)
        page.mouse.down()
        meanwhile()
        page.mouse.up()
        return
    cdp = page.context.new_cdp_session(page)
    cdp.send("Emulation.setTouchEmulationEnabled", {"enabled": True})
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    meanwhile()
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})


@pytest.mark.parametrize("how", ["mouse", "touch", "key"])
def test_one_press_on_cancel_stops_the_score_while_its_count_goes_up(page, served, how):  # noqa: F811
    _computing(page, served)
    page.click(TAG)
    _press(page, CANCEL, how, lambda: _progress(page, 2))
    page.wait_for_selector(f"{C} .score-notice[data-state='cancelled']", timeout=5000)
    assert page.evaluate("() => window.__aborted") == 1


@pytest.mark.parametrize("how", ["mouse", "touch", "key"])
def test_one_press_on_a_tag_opens_it_while_its_words_change(page, served, how):  # noqa: F811
    _computing(page, served)
    _press(page, TAG, how, lambda: _progress(page, 2))
    page.wait_for_selector(POP, state="visible", timeout=5000)


def test_a_press_on_another_tags_button_holds_too(page, served):  # noqa: F811
    _computing(page, served)
    tag = {"text": "One", "pop": {"text": "Why", "actions": [["probe", "Do it", True]]}}
    page.evaluate(SURFACE, [C, "setStatusTag", "probe", tag])
    page.click(f"{C} .ps-tag[data-tag='probe']")
    page.evaluate("""() => { window.__ran = 0; document.addEventListener('click', (e) => { if (e.target.closest('[data-ps-action="probe"]')) window.__ran++; }); }""")

    def new_words_and_a_tag_before_it():
        _progress(page, 2)
        page.evaluate(SURFACE, [C, "setStatusTag", "unasked", {"text": "First", "pop": {"text": "First"}}])
        page.evaluate(SURFACE, [C, "setStatusTag", "probe", {**tag, "text": "Two"}])
        assert page.locator(f"{C} .ps-tags .ps-tag").evaluate_all("(all) => all.map(t => t.textContent)")[0] == "First"

    _press(page, f"{C} [data-ps-action='probe']", "mouse", new_words_and_a_tag_before_it)
    assert page.evaluate("() => window.__ran") == 1
    assert not page.locator(f"{C} .ps-pop[data-pop='probe']").is_visible(), "a button closes its pop-over"


@pytest.mark.parametrize("how", ["mouse", "touch"])
def test_a_button_stays_under_the_pointer_while_the_text_over_it_grows(page, served, how):  # noqa: F811
    """The pop-over hangs at its right edge and is as wide as its words: a longer sentence must not carry the button away."""
    _computing(page, served)
    tag = {"text": "One", "pop": {"text": "Why", "actions": [["probe", "Do it", True]]}}
    page.evaluate(SURFACE, [C, "setStatusTag", "probe", tag])
    page.click(f"{C} .ps-tag[data-tag='probe']")
    page.evaluate("""() => { window.__ran = 0; document.addEventListener('click', (e) => { if (e.target.closest('[data-ps-action="probe"]')) window.__ran++; }); }""")
    more = {**tag, "pop": {**tag["pop"], "text": "Reading the values of 60 cells, and computing the score of nine genes for every one of them. " * 2}}
    button = f"{C} [data-ps-action='probe']"
    before = page.locator(button).bounding_box()
    during = []

    def longer():
        page.evaluate(SURFACE, [C, "setStatusTag", "probe", more])
        assert page.inner_text(f"{C} .ps-pop[data-pop='probe'] .ps-pop-text").startswith("Reading"), "the new words are said at once"
        during.append(page.locator(button).bounding_box())

    _press(page, button, how, longer)
    page.wait_for_function("() => window.__ran === 1", timeout=5000)
    assert abs(during[0]["x"] - before["x"]) < 1 and abs(during[0]["y"] - before["y"]) < 1, (before, during)
    page.click(f"{C} .ps-tag[data-tag='probe']")
    page.wait_for_function("([s, x]) => document.querySelector(s).getBoundingClientRect().x < x - 20", arg=[button, before["x"]], timeout=5000)      # let go: as wide as its words again


def test_a_press_itself_wraps_no_line_of_the_pop_over(page, served):  # noqa: F811
    """The width held is not a fraction of a pixel less than the words need. Tried with 60 texts; the letter spacing
    gives them the widths with fractions that some screens have (without it they are whole here)."""
    _computing(page, served)
    page.add_style_tag(content=".ps-pop-text { letter-spacing: 0.013px; }")
    tag = {"text": "One", "pop": {"text": "Why", "actions": [["probe", "Do it", True]]}}
    page.evaluate(SURFACE, [C, "setStatusTag", "probe", tag])
    page.click(f"{C} .ps-tag[data-tag='probe']")
    grown, below = page.evaluate("""async (tile) => { const m = await import('/static/js/utils/panel-surface.js'), plot = document.querySelector(tile + ' .js-plotly-plot'), grown = [];
        let below = 0;      // widths that rounding to the nearest makes smaller
        const pop = () => document.querySelector(tile + " .ps-pop[data-pop='probe']");
        for (let n = 1; n <= 60; n++) {
            m.setStatusTag(plot, 'probe', { text: 'One', pop: { text: 'Reading ' + 'il1m'.repeat(9).slice(0, 1 + n % 30) + n, actions: [['probe', 'Do it', true]] } });
            const { height: before, width } = pop().getBoundingClientRect(), button = pop().querySelector('[data-ps-action]');
            if (Math.round(width) < width) below++;
            button.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
            if (pop().getBoundingClientRect().height > before + 1) grown.push(n);
            button.dispatchEvent(new PointerEvent('pointercancel', { bubbles: true }));
            await new Promise((done) => setTimeout(done, 60));
        }
        return [grown, below]; }""", C)
    assert below > 10, "the case: there are such widths"
    assert grown == []


def test_a_button_that_became_another_one_is_not_pressed(page, served):  # noqa: F811
    """The press began on a button that is gone: the one in its place is not what the user chose."""
    _computing(page, served)
    tag = {"text": "One", "pop": {"text": "Why", "actions": [["probe-a", "Do A", True]]}}
    page.evaluate(SURFACE, [C, "setStatusTag", "probe", tag])
    page.click(f"{C} .ps-tag[data-tag='probe']")
    page.evaluate("""() => { window.__ran = []; document.addEventListener('click', (e) => { const b = e.target.closest('[data-ps-action]'); if (b) window.__ran.push(b.dataset.psAction); }); }""")
    other = {"text": "One", "pop": {"text": "Why", "actions": [["probe-b", "Do B", True]]}}
    _press(page, f"{C} [data-ps-action='probe-a']", "mouse", lambda: page.evaluate(SURFACE, [C, "setStatusTag", "probe", other]))
    assert page.evaluate("() => window.__ran") == []


@pytest.mark.parametrize("how", ["mouse", "key"])
def test_a_button_whose_words_changed_is_not_pressed(page, served, how):  # noqa: F811
    """"Cancel" became "Cancel for 2 plots" before the button was let go: the user chose the first."""
    _computing(page, served)
    tag = {"text": "One", "pop": {"text": "Why", "actions": [["probe", "Cancel", True]]}}
    page.evaluate(SURFACE, [C, "setStatusTag", "probe", tag])
    page.click(f"{C} .ps-tag[data-tag='probe']")
    page.evaluate("""() => { window.__ran = 0; document.addEventListener('click', (e) => { if (e.target.closest('[data-ps-action="probe"]')) window.__ran++; }); }""")
    button = f"{C} [data-ps-action='probe']"
    more = {**tag, "pop": {"text": "Why", "actions": [["probe", "Cancel for 2 plots", True]]}}
    if how == "key":
        page.focus(button)
        page.keyboard.down("Space")
    else:
        box = page.locator(button).bounding_box()
        page.mouse.move(box["x"] + 8, box["y"] + box["height"] / 2)
        page.mouse.down()
    page.evaluate(SURFACE, [C, "setStatusTag", "probe", more])
    assert page.inner_text(button) == "Cancel for 2 plots"
    if how == "key":
        page.keyboard.up("Space")
    else:
        page.mouse.up()
    assert page.evaluate("() => window.__ran") == 0


@pytest.mark.parametrize("how", ["mouse", "key"])
def test_a_press_on_a_notices_button_holds_while_its_words_change(page, served, how):  # noqa: F811
    gs._slow(page, "refused", 840, tried={"allowed": True, "max_s": 1800, "why": None})
    gs._open(page, served, wait=False)
    page.wait_for_selector(f"{C} .score-notice[data-state='refused']", timeout=30000)
    # a refusal is drawn with the plot and painted once more by itself: that one ends first, or it takes the test's words away
    until(page, "async () => (await window.annzarroHeadless.settled([], {timeoutMs: 30000})).ok")
    # the notice as it is with two digits changed over: the card keeps its size, so the button stays under the pointer
    new = page.evaluate("""(t) => { const n = document.querySelector(t + ' .score-notice');
        const other = (part) => n.querySelector(part).textContent.replace('14 minutes', '41 minutes');
        return { state: n.dataset.state, headline: other('.coverage-placeholder__headline'), text: other('.filter-notice__text'),
        tick: n.querySelector('[data-ps-tick]').dataset.psTick,
        actions: [...n.querySelectorAll('[data-ps-action]')].map(b => [b.dataset.psAction, b.textContent]) }; }""", C)
    button = page.locator(f"{C} .score-notice [data-ps-action='score-compute']")
    at = button.bounding_box()

    def words():
        page.evaluate(SURFACE, [C, "setScoreNotice", new])
        assert "41 minutes" in page.inner_text(f"{C} .score-notice")
        assert button.bounding_box() == at

    _press(page, f"{C} .score-notice [data-ps-action='score-compute']", how, words)
    until(page, "() => window.__ctls.length === 1")


def test_cancel_stops_the_score_and_the_read_the_pop_over_names(page, served):  # noqa: F811
    """The plot reads a new axis while its score is computed: one Cancel stops both, and the panel says so, with Load."""
    _computing(page, served)
    held = []
    page.route("**/data/obs**", lambda route: held.append(route))
    page.select_option(axis_sets.sel(C, "x", "type"), "obs")
    until(page, "(pop) => /Reading/.test(document.querySelector(pop).textContent)", POP)
    said = page.locator(f"{POP} .ps-pop-text").text_content()
    assert "Computing" in said and "Reading" in said, said
    assert held, "the read is on its way"
    gs._action(page, "cancel")
    page.wait_for_selector(f"{C} .score-notice[data-state='cancelled']", timeout=5000)
    page.wait_for_selector(f"{C} .ps-tag[data-tag='cancelled']", timeout=5000)
    assert page.evaluate("() => window.__aborted") == 1
    until(page, "(tag) => !document.querySelector(tag)", TAG)
    assert gs._drawn(page), "what was drawn stays"
    page.unroute("**/data/obs**")
    page.click(f"{C} .ps-tag[data-tag='cancelled']")
    page.click(f"{C} .ps-pop[data-pop='cancelled'] [data-ps-action='redraw']")
    page.wait_for_selector(f"{C} .ps-tag[data-tag='cancelled']", state="detached", timeout=30000)

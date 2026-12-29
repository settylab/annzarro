"""The stop for all agents stands in the head of the Agents panel, which stays, and what stays above the list and lies over its lower end leaves the stops
of the list free in a narrow window and with large letters too (static/js/agents/panel.js, panel-sight.js, static/css/agents.css).

Needs Playwright (Chromium, or another with --engine); skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.agents_mock import grant
from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_lower_end import CAME_OVER
from annzarro.tests.browser.test_agents_page_scrolls import ROOT
from annzarro.tests.browser.test_agents_press_guard import browser, server, world  # noqa: F401
from annzarro.tests.browser.test_agents_proposals import CHANGED, _doc
from annzarro.tests.browser.waits import card_stood, expect_stays

ALL = "[data-focus-key='pause-all']"
LONG = "The assistant of the image analysis group, second one"
#: how much of an element nothing lies over, in its middle column, and how high it is
FREE = """(el) => { const r = el.getBoundingClientRect(); let free = 0;
    for (let y = Math.ceil(r.top); y < r.bottom; y += 1) { const at = document.elementFromPoint(r.left + r.width / 2, y); if (at && el.contains(at)) free += 1; } return [free, Math.floor(r.height)]; }"""
BOX = "(css) => { const r = document.querySelector(css).getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, height: r.height }; }"
#: the window's width, the letters, the window's height: 320 x 256 is 1280 x 1024 at 400 %, 720 x 450 is 1440 x 900 at 200 %; above 100 % are the reader's own larger letters
SIZES = [(390, 100, 700), (320, 100, 700), (320, 150, 700), (320, 200, 700), (720, 100, 450), (320, 100, 256)]
sizes = pytest.mark.parametrize("width, letters, height", SIZES, ids=[f"{w}x{h}-{s}%" for w, s, h in SIZES])


def _wholly_free(found):
    free, high = found.evaluate(FREE)
    return high > 0 and free >= high - 1


def _eight(world, width, letters, height=700):  # noqa: F811
    world.mock.grants = [grant(f"g{n}", name=f"Agent {n}", datasets=[world.a]) for n in range(8)]
    page = world.open()
    page.set_viewport_size({"width": width, "height": height})
    page.evaluate("(size) => { document.documentElement.style.fontSize = `${size}%`; }", letters)
    world.show()
    show_part(page, "Agents")
    page.locator("#agents-pane-agents .agents-row").nth(7).wait_for(state="attached")
    card_stood(page)
    return page


def _connects(world, gid, name):  # noqa: F811
    """An agent the user does not know of has connected: the sentence at the lower end names it."""
    world.mock.grants.append(grant(gid, name=name, datasets=[world.a], page="here", way="encrypted", connected={"what": "connected", "at": "2026-12-11T14:00:00Z", "address": "127.0.0.1"}))
    world.mock.bump()


def _sentence(world, page, name=LONG):  # noqa: F811
    _connects(world, "g9", name)
    page.locator(".agents-waits").wait_for(state="visible", timeout=30000)
    card_stood(page)


def _stops(page):
    return page.locator("#agents-pane-agents .agents-row [data-focus-key^='pause-']")


@sizes
def test_the_stop_for_all_is_in_sight_in_every_part_however_far_the_user_has_scrolled(world, width, letters, height):  # noqa: F811
    page = _eight(world, width, letters, height)
    _sentence(world, page)
    for part in ("For you", "Activity", "Agents"):
        show_part(page, part)
        for far in (0, 0.5, 1):
            page.evaluate(f"(far) => {{ {ROOT}.scrollTop = far * ({ROOT}.scrollHeight - {ROOT}.clientHeight); }}", far)
            card_stood(page)
            assert _wholly_free(page.locator(ALL)), (part, far)
    card_stood(page)
    page.mouse.click(*[sum(page.evaluate(BOX, ALL)[k] for k in pair) / 2 for pair in (("left", "right"), ("top", "bottom"))])
    page.wait_for_function(f"() => document.querySelector(\"{ALL}\").textContent === 'Resume all agents'", timeout=10000)
    assert world.mock.paused


@pytest.mark.parametrize("way", ["Tab", "Shift+Tab"])
@sizes
def test_every_pause_a_key_goes_to_stands_wholly_free(world, width, letters, height, way):  # noqa: F811
    page = _eight(world, width, letters, height)
    _sentence(world, page)
    page.locator("#agents-pane-agents").evaluate(f"(pane, back) => {{ const all = [...pane.querySelectorAll('button')].filter((b) => b.offsetHeight); (back ? all.at(-1) : document.querySelector(\"{ALL}\")).focus(); }}", way != "Tab")
    met = {}
    for _ in range(140):
        key = page.evaluate("() => document.activeElement.closest('#agents-pane-agents .agents-row') && document.activeElement.dataset.focusKey")
        if key and key.startswith("pause-"):
            page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
            met[key] = page.locator(f"[data-focus-key='{key}']").evaluate(FREE)
        if len(met) == _stops(page).count():
            break
        page.keyboard.press(way)
    assert len(met) == 9, "the way led past every Pause"
    assert {key: free for key, free in met.items() if free[0] < free[1] - 1} == {}


@sizes
def test_every_pause_can_be_scrolled_free_and_one_press_counts(world, width, letters, height):  # noqa: F811
    page = _eight(world, width, letters, height)
    _sentence(world, page)
    keys = _stops(page).evaluate_all("(all) => all.map((b) => b.dataset.focusKey)")
    assert len(keys) == 9
    for key in [*keys, *reversed(keys)]:
        stop = page.locator(f"[data-focus-key='{key}']")
        stop.evaluate("(b) => b.scrollIntoView({ block: 'nearest' })")
        assert _wholly_free(stop), key
    card_stood(page)
    box = page.evaluate(BOX, "[data-focus-key='pause-g0']")
    page.mouse.click((box["left"] + box["right"]) / 2, (box["top"] + box["bottom"]) / 2)
    page.wait_for_function("() => document.querySelector(\"[data-focus-key='pause-g0']\").textContent === 'Resume'", timeout=10000)
    assert len(world.mock.count("POST", "g0/pause")) == 1


@pytest.mark.parametrize("name", ["Stranger", LONG], ids=["a short name", "a long name"])
@sizes
def test_the_way_to_a_new_agent_is_in_sight_at_the_right_and_over_no_pause(world, width, letters, height, name):  # noqa: F811
    page = _eight(world, width, letters, height)
    _sentence(world, page, name)
    show, panel, line = (page.evaluate(BOX, css) for css in (".agents-waits > button", "#agents-panel", ".agents-waits"))
    assert _wholly_free(page.locator(".agents-waits > button")), "in sight without scrolling in the sentence"
    assert show["left"] >= panel["left"] and show["right"] <= panel["right"] and line["right"] - show["right"] < 0.6 * 16 * letters / 100 + 2, "at the right edge"
    pauses = _stops(page).evaluate_all("(all) => all.map((b) => b.getBoundingClientRect().right)")
    if letters < 200:       # there a Pause is as wide as the row: test_a_press_meant_for_a_pause_the_sentence_has_just_come_over_... holds what such a press gives
        assert max(pauses) <= show["left"], "no Pause stands in its column"
    page.evaluate(f"() => {{ {ROOT}.scrollTop = {ROOT}.scrollHeight / 2; }}")     # the parts' names stand at their place under the head
    card_stood(page)
    tabs, below = page.evaluate(BOX, ".agents-tabs"), page.evaluate(BOX, ".agents-below")
    pause = page.evaluate(BOX, "[data-focus-key='pause-g0']")
    assert below["top"] - tabs["bottom"] > pause["height"], "there is room for a stop between the parts' names and the sentence"


@sizes
def test_the_head_takes_a_third_of_the_window_at_the_most(world, width, letters, height):  # noqa: F811
    page = _eight(world, width, letters, height)
    assert page.evaluate(BOX, ".agents-panel-head")["height"] <= (height / 3 if height > 256 else 92)      # there a third is 85 px, and the fonts of the browsers differ by a pixel or two


@sizes
def test_the_place_of_the_stop_for_all_is_no_lower_without_its_button(world, width, letters, height):  # noqa: F811
    """Drawn anew it is gone for a moment: were the place lower then, WebKit would cut where the user has scrolled to by as much."""
    page = _eight(world, width, letters, height)
    full, bare, button = page.evaluate("""() => { const place = document.querySelector('.agents-all'), [b] = place.childNodes, high = () => place.getBoundingClientRect().height;
        const full = high(), button = b.getBoundingClientRect().height; b.remove(); const bare = high(); place.append(b); return [full, bare, button]; }""")
    assert abs(full - bare) < 0.5 and abs(full - button) < 0.5, (full, bare, button)


@sizes
def test_the_head_is_as_high_while_pause_all_has_no_answer(world, width, letters, height):  # noqa: F811
    page = _eight(world, width, letters, height)
    page.route("**/pause-all*", lambda route: None)
    page.evaluate(f"""() => {{ const seen = window.__seen = new Set(); const frame = () => {{
        seen.add(['.agents-panel-head', "{ALL}", '.agents-tabs', "[data-focus-key='pause-g0']"].map((css) => {{ const r = document.querySelector(css).getBoundingClientRect(); return [r.top, r.width, r.height].map(Math.round).join(' '); }}).join(' | ')); requestAnimationFrame(frame); }}; frame(); }}""")
    page.locator(ALL).click()
    page.wait_for_function(f"() => document.querySelector(\"{ALL}\").textContent.startsWith('Pausing')", timeout=5000)
    page.wait_for_function("() => document.querySelector('.agents-stopping').textContent.includes('no answer yet')", timeout=6000)
    page.wait_for_function(f"() => document.querySelector(\"{ALL}\").textContent === 'Pause all agents'", timeout=15000)
    page.locator(".agents-aside .dialog-note").wait_for(timeout=15000)
    page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    seen = page.evaluate("() => [...window.__seen]")
    assert len(seen) == 1, seen


#: the head's height with these words of a stop, whether their first line is wholly in the title's place, and whether every line is, by the height of the letters
SAYS = """(words) => { const head = document.querySelector('.agents-panel-head'), says = head.querySelector('.agents-stopping'); says.textContent = words;
    const range = document.createRange(); range.selectNodeContents(says); const at = says.getBoundingClientRect(), half = parseFloat(getComputedStyle(says).fontSize) / 2;
    const wholly = [...range.getClientRects()].map((r) => { const middle = (r.top + r.bottom) / 2; return middle - half >= at.top - 1 && middle + half <= at.bottom + 1 && r.left >= at.left - 1 && r.right <= at.right + 1; });
    const height = head.offsetHeight; says.textContent = ''; return [height, wholly[0] ?? true, wholly.every(Boolean)]; }"""


@pytest.mark.parametrize("lock", [False, True], ids=["", "with Lock"])
@pytest.mark.parametrize("letters", [100, 150, 200])
@pytest.mark.parametrize("wide", [None, 17, 18, 20, 21, 23], ids=lambda n: f"{n} letters" if n else "320 px")
def test_the_words_of_a_stop_move_no_button_of_the_head_and_can_be_read(world, wide, letters, lock):  # noqa: F811
    """At every width near the one where the words take the title's place."""
    page = _eight(world, wide * 16 * letters // 100 + 1 if wide else 320, letters)
    if lock:
        page.evaluate("() => { [...document.querySelectorAll('.agents-panel-head button')].find((b) => b.textContent === 'Lock').hidden = false; }")
    empty = page.evaluate(SAYS, "")[0]
    for words in ("Pausing\u2026", "Pausing\u2026 no answer yet", "Taking away\u2026 no answer yet"):
        assert page.evaluate(SAYS, words) == [empty, True, True], words
    assert page.evaluate(SAYS, "Making a new key\u2026 no answer yet")[:2] == [empty, True], "the longest: at large letters beside Lock its last words have no room; the lower end says it in full"


def test_a_pause_pressed_just_as_the_sentence_of_pause_all_comes_pauses_that_agent(world):  # noqa: F811
    page = _eight(world, 390, 100, 2400)       # the panel is the lower two thirds of the window: the foot and the first agents stand in it at once, and a sentence in the foot would move them
    page.route("**/pause-all*", lambda route: None)
    pause = page.evaluate(BOX, "[data-focus-key='pause-g1']")
    assert _wholly_free(page.locator("[data-focus-key='pause-g1']")) and page.evaluate(BOX, ".agents-foot")["bottom"] < pause["top"], "the case"
    page.locator(ALL).click()
    page.wait_for_function("() => document.querySelector('#agents-panel .dialog-note')", polling="raf", timeout=20000)
    page.mouse.click((pause["left"] + pause["right"]) / 2, (pause["top"] + pause["bottom"]) / 2)
    page.wait_for_function("() => document.querySelector(\"[data-focus-key='pause-g1']\").textContent === 'Resume'", timeout=10000)
    assert [g["id"] for g in world.mock.grants if g.get("paused")] == ["g1"], "that agent and no other"


@pytest.mark.parametrize("ms", [100, 200, 300])
@pytest.mark.parametrize("answer", ["at once", "after the second press"])
def test_two_presses_in_a_hurry_pause_and_do_not_resume(world, answer, ms):  # noqa: F811
    page, held = _eight(world, 390, 100), []
    if answer != "at once":
        page.route("**/pause-all*", lambda route: held.append(route))
    box = page.evaluate(BOX, ALL)
    at = (box["left"] + box["right"]) / 2, (box["top"] + box["bottom"]) / 2
    page.mouse.click(*at)
    page.evaluate("(ms) => new Promise((done) => setTimeout(done, ms))", ms)
    page.mouse.click(*at)
    for route in held:
        route.fallback()
    page.wait_for_function(f"() => document.querySelector(\"{ALL}\").textContent === 'Resume all agents'", timeout=10000)
    expect_stays(lambda: world.mock.paused and all(r["body"].get("paused", True) for r in world.mock.count("POST", "pause-all")), "nothing resumes for a press that was meant for Pause", page=page, seconds=2)


def test_a_press_on_the_stop_for_all_counts_while_news_comes(world):  # noqa: F811
    """An agent connects and the state has another version while the button is held down: it stays the same button."""
    page = _eight(world, 390, 100)
    page.locator(ALL).evaluate("(b) => { b.dataset.first = ''; }")
    box = page.evaluate(BOX, ALL)
    page.mouse.move((box["left"] + box["right"]) / 2, (box["top"] + box["bottom"]) / 2)
    page.mouse.down()
    _connects(world, "g9", "Stranger")
    page.locator("#agents-pane-agents .agents-row[data-grant=g9]").wait_for(state="attached", timeout=30000)
    assert page.locator(ALL).get_attribute("data-first") is not None, "the same button"
    page.mouse.up()
    page.wait_for_function(f"() => document.querySelector(\"{ALL}\").textContent === 'Resume all agents'", timeout=10000)
    assert world.mock.paused


#: the lines of a sentence, first to last, that nothing lies over
READ = """(el) => { const r = el.getBoundingClientRect(), step = 6; let seen = 0, all = 0;
    for (let y = r.top + 2; y < r.bottom - 1; y += step) { all += 1; const at = document.elementFromPoint(r.left + r.width / 2, y); if (at && el.contains(at)) seen += 1; } return [seen, all]; }"""


#: whether these words of a sentence are in sight, each line of them
WORDS = """(el, words) => { const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let node = null; while ((node = walk.nextNode()) && !node.data.includes(words)); if (!node) return false;
    const range = document.createRange(), from = node.data.indexOf(words); range.setStart(node, from); range.setEnd(node, from + words.length);
    return [...range.getClientRects()].every((r) => el.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2))); }"""


def _is_told(page, letters, words):
    """The sentence is in sight at once: every line of it, or, with letters of 200 %, its first ones with ``words``, which say what did not count, and the others as the lower end is scrolled."""
    note = page.locator("#agents-panel .dialog-note")
    seen, every = note.evaluate(READ)
    assert note.evaluate(WORDS, words) and (letters == 200 or seen == every), f"{seen} of {every} steps in sight"
    expect_stays(lambda: note.count() == 1 and note.evaluate(WORDS, words) and note.evaluate(READ) == [seen, every], "it stays, and no news takes it away", page=page, seconds=2.5)
    if seen < every:
        assert note.evaluate("""(el) => { const range = document.createRange(), end = document.querySelector('.agents-below'), last = () => [...range.getClientRects()].at(-1);
            range.selectNodeContents(el); end.scrollTop += last().bottom - end.getBoundingClientRect().bottom + 4; const r = last(); return el.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); }"""), "its last line can be scrolled to"


def _to_the_end(page):
    page.evaluate(f"() => {{ {ROOT}.scrollTop = {ROOT}.scrollHeight; }}")
    card_stood(page)


def _press_all(page):
    box = page.evaluate(BOX, ALL)
    page.mouse.click((box["left"] + box["right"]) / 2, (box["top"] + box["bottom"]) / 2)


@pytest.mark.parametrize("part", ["For you", "Agents", "Activity"])
@pytest.mark.parametrize("answer, words", [("refused", "This was not kept. Try again."), ("none", "this may not be paused. Press the button again.")], ids=["refused", "none"])
@sizes
def test_a_pause_all_that_was_not_kept_is_told_in_sight_of_the_button(world, width, letters, height, answer, words, part):  # noqa: F811
    page = _eight(world, width, letters, height)
    page.route("**/pause-all*", lambda route: route.fulfill(status=503, content_type="application/json", body='{"error": "The change could not be kept."}') if answer == "refused" else None)
    show_part(page, part)
    _to_the_end(page)
    _press_all(page)
    note = page.locator("#agents-panel .dialog-note")
    note.wait_for(timeout=30000)
    assert words in note.inner_text()
    _is_told(page, letters, "This was not kept." if answer == "refused" else "this may not be paused.")
    assert _wholly_free(page.locator(ALL)), "beside the button"
    if answer == "none":
        sure = page.locator(".agents-not-yet")
        for part_of_it in ("Press Revoke all.", "you allowed."):
            sure.evaluate("""(el, words) => { const node = el.firstChild, end = document.querySelector('.agents-below'), range = document.createRange(), from = node.data.indexOf(words);
                range.setStart(node, from); range.setEnd(node, from + words.length); end.scrollTop += range.getBoundingClientRect().bottom - end.getBoundingClientRect().bottom + 4; }""", part_of_it)
            assert sure.evaluate(WORDS, part_of_it), "what stops an agent for certain stands below it as long as no answer has come, and all of it can be scrolled to"


@pytest.mark.parametrize("part", ["For you", "Agents", "Activity"])
@sizes
def test_a_question_that_pause_all_takes_away_is_told_in_sight_of_the_button(world, width, letters, height, part):  # noqa: F811
    """The question of "Revoke all" stands above the parts, far up by now."""
    page = _eight(world, width, letters, height)
    show_part(page, part)
    page.locator("[data-focus-key='revoke-all']").click()
    page.locator(".agents-foot .session-card-ask").wait_for(timeout=5000)
    _to_the_end(page)
    _press_all(page)
    page.wait_for_function(f"() => document.querySelector(\"{ALL}\").textContent === 'Resume all agents'", timeout=10000)
    page.locator(".agents-foot .session-card-ask").wait_for(state="detached", timeout=5000)
    page.locator("#agents-panel .dialog-note").wait_for(timeout=10000)
    _is_told(page, letters, "nothing was taken away")


def test_a_pause_all_that_was_not_kept_leaves_the_open_question_and_both_are_in_sight(world):  # noqa: F811
    page = _eight(world, 390, 100)
    page.route("**/pause-all*", lambda route: route.fulfill(status=503, content_type="application/json", body='{"error": "The change could not be kept."}'))
    page.locator("[data-focus-key='revoke-all']").click()
    asks = page.locator(".agents-foot .session-card-ask")
    asks.wait_for(timeout=5000)
    question = asks.inner_text()
    _press_all(page)
    note = page.locator("#agents-panel .dialog-note")
    note.wait_for(timeout=30000)
    assert "All agents: This was not kept. Try again." in note.inner_text()
    expect_stays(lambda: asks.count() == 1 and asks.inner_text() == question and len(set(asks.evaluate(READ))) == 1 and len(set(note.evaluate(READ))) == 1,
                 "the question as it was, and what became of the stop", page=page, seconds=2.5)


@sizes
def test_resume_all_is_one_line_and_no_wider_than_the_panel(world, width, letters, height):  # noqa: F811
    world.mock.paused = True
    page = _eight(world, width, letters, height)
    button, head = page.evaluate(BOX, ALL), page.evaluate(BOX, ".agents-panel-head")
    assert page.locator(ALL).inner_text() == "Resume all agents"
    lines = page.locator(ALL).evaluate("(b) => { const range = document.createRange(); range.selectNodeContents(b); return new Set([...range.getClientRects()].map((r) => Math.round(r.top))).size; }")
    assert lines == 1 and head["left"] <= button["left"] and button["right"] <= head["right"], (lines, button, head)


@pytest.mark.parametrize("width, height", [(1280, 720), (1400, 500), (390, 844), (390, 560)])
def test_revoke_all_is_in_sight_as_the_panel_opens_at_a_card_that_waits(world, width, height):  # noqa: F811
    """The panel scrolls to the first card as it opens. "Revoke all" stands above the parts and scrolls away, as "Pause all agents" in the head does not."""
    world.mock.grants = [grant("g1", name="Agent 1", datasets=[world.a])]
    world.mock.propose(_doc(CHANGED), dataset=world.a)
    page = world.open()
    page.set_viewport_size({"width": width, "height": height})
    world.show()
    page.locator("#agents-pane-you .agents-card").first.wait_for()
    card_stood(page)
    top = page.evaluate("() => document.getElementById('agents-panel').scrollTop")
    assert top > 0, f"the case: the panel has scrolled to the card ({top})"
    reached = "(css) => { const b = document.querySelector(css), r = b.getBoundingClientRect(); return b.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); }"
    expect_stays(lambda: page.evaluate(reached, "[data-focus-key='revoke-all']") and page.evaluate(reached, ALL), "both stops for all can be pressed", page=page, seconds=1)


def test_the_tab_key_meets_the_stop_for_all_once_between_the_title_and_the_parts(world):  # noqa: F811
    page = _eight(world, 390, 100)
    page.locator("#agents-panel .btn-close").focus()
    met = []
    for _ in range(12):
        page.keyboard.press("Tab")
        met.append(page.evaluate("() => document.activeElement.dataset.focusKey || document.activeElement.textContent.trim()"))
        if met[-1].startswith("Agents"):
            break
    assert met[0] == "pause-all" and met.count("pause-all") == 1 and met[-1].startswith("Agents"), met
    page.keyboard.press("Tab")
    assert page.locator(ALL).evaluate("(b) => b.parentElement.getAttribute('role') + ' ' + b.parentElement.getAttribute('aria-label')") == "group All agents"


@pytest.mark.parametrize("after", [0, 300])
@pytest.mark.parametrize("letters", [100, 200])
def test_a_press_meant_for_a_pause_the_sentence_has_just_come_over_gives_nothing_and_is_told(world, letters, after):  # noqa: F811
    page = _eight(world, 320, letters)
    _sentence(world, page)
    line = page.evaluate(BOX, ".agents-waits > span")
    world.mock.grants.pop()
    world.mock.bump()
    page.locator(".agents-waits").wait_for(state="hidden", timeout=30000)
    y = (line["top"] + min(line["bottom"], 690)) / 2
    page.evaluate(f"(y) => {{ const r = document.querySelector(\"[data-focus-key='pause-g3']\").getBoundingClientRect(); {ROOT}.scrollTop += r.top + r.height / 2 - y; }}", y)
    card_stood(page)
    pause = page.evaluate(BOX, "[data-focus-key='pause-g3']")
    assert pause["top"] < y < pause["bottom"], "the case: that Pause stands where the sentence comes"
    page.evaluate("() => { window.__came = false; const step = () => { if (document.querySelector('.agents-waits').offsetHeight) window.__came = true; else requestAnimationFrame(step); }; step(); }")
    _connects(world, "g10", LONG)
    page.wait_for_function("() => window.__came", timeout=30000)
    if after:
        page.evaluate("(ms) => new Promise((done) => setTimeout(done, ms))", after)
    page.mouse.click((pause["left"] + pause["right"]) / 2, y)
    page.wait_for_function("(words) => document.querySelector('.agents-too-soon').textContent === words", arg=CAME_OVER, timeout=3000)
    expect_stays(lambda: [r["path"] for r in world.mock.requests if r["method"] == "POST" and "/grants/" in r["path"]] == [], "a press that met the sentence asks nothing of the server", page=page, seconds=1)

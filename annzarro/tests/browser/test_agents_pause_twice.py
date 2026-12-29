"""Pause and Resume are one button at one place. A second press in a hurry never sets an agent going again, and a pause that did not arrive is not
said to have worked."""
import pytest

from annzarro.tests.browser.agents_mock import grant
from annzarro.tests.browser.test_agents_press_guard import browser, server, world  # noqa: F401
from annzarro.tests.browser.waits import card_stood, expect_stays

WHICH = {"all": ("pause-all", "Pause all agents", "Resume all agents", "**/agent/pause-all*"), "one": ("pause-g1", "Pause", "Resume", "**/grants/g1/pause*")}


@pytest.fixture(params=list(WHICH))
def pausing(request, world):  # noqa: F811
    key, pause, resume, url = WHICH[request.param]
    page = world.open()
    world.mock.grants.append(grant("g2", "Codex"))
    world.mock.bump()
    world.show()
    page.click("#agents-tab-agents")
    page.wait_for_selector("#agents-pane-agents [data-grant=g2]")
    page.wait_for_selector(f"[data-focus-key='{key}']:text-is('{pause}')")
    is_paused = lambda: world.mock.paused if request.param == "all" else world.mock.grants[0]["paused"]  # noqa: E731
    return page, f"[data-focus-key='{key}']", pause, resume, url, is_paused


#: presses once, and again so many ms after the word has changed, by the page's own clock
BOX = "(at) => document.activeElement === document.querySelector(at).closest('.agents-row-actions, .agents-all')"      # before the button, named: the agent, paused
AGAIN = """([at, resume, ms, key]) => { const el = () => document.querySelector(at); window.__again = 0;
    const watch = new MutationObserver(() => { if (el().textContent !== resume) return;
        watch.disconnect();
        setTimeout(() => { window.__again += 1; window.__focus = document.activeElement === el().closest('.agents-row-actions, .agents-all'); (key ? document.activeElement : el()).click(); }, ms); });
    watch.observe(document.getElementById('agents-panel'), { subtree: true, childList: true, characterData: true }); }"""


@pytest.mark.parametrize("ms", [0, 450, 1000])
def test_a_second_press_after_the_word_has_changed_does_not_resume(pausing, ms):
    page, at, _pause, resume, _url, is_paused = pausing
    page.evaluate(AGAIN, [at, resume, ms, False])
    box = page.locator(at).bounding_box()          # by the mouse, once: the second press is refused with a word, which `click` would take for its own
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.wait_for_function("() => window.__again === 1")
    expect_stays(is_paused, "it stays paused", page=page)
    page.click(at)                  # Resume, once its word has stood
    page.wait_for_function("([at, resume]) => document.querySelector(at).textContent !== resume", arg=[at, resume])
    assert not is_paused()


def test_enter_twice_does_not_resume_for_the_focus_goes_to_the_box_of_the_button(pausing):
    page, at, _pause, resume, _url, is_paused = pausing
    page.evaluate(AGAIN, [at, resume, 450, True])
    page.focus(at)
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__again === 1")
    assert page.evaluate("() => window.__focus"), "the focus is on the box before the button"
    expect_stays(is_paused, "it stays paused", page=page)
    page.wait_for_selector(f"{at}:not([aria-disabled])")
    page.keyboard.press("Tab")
    card_stood(page)
    page.keyboard.press("Enter")
    page.wait_for_function("([at, resume]) => document.querySelector(at).textContent !== resume", arg=[at, resume])
    assert not is_paused()


def test_a_held_enter_pauses_and_no_more_through_a_redraw_too(pausing, world):  # noqa: F811
    page, at, _pause, resume, _url, is_paused = pausing
    page.focus(at)
    page.keyboard.down("Enter")
    page.wait_for_selector(f"{at}:text-is('{resume}')")
    page.keyboard.down("Enter")      # the key repeats where the focus is now
    page.wait_for_selector(f"{at}:not([aria-disabled])")
    page.keyboard.down("Enter")
    expect_stays(is_paused, "it stays paused", page=page)
    # an agent at work, and one that is gone: a row's button is another one now, drawn after the time, and has the focus again; the one for all is the same
    page.evaluate("(at) => { document.querySelector(at).__old = true; }", at)
    world.mock.grants[0]["last_address"] = "10.0.0.9"
    world.mock.grants[0]["last_used"] = "2026-12-11T15:00:00Z"
    del world.mock.grants[1:]
    world.mock.bump()
    page.wait_for_selector("#agents-pane-agents [data-grant=g2]", state="detached")
    page.wait_for_function("([at, same]) => !!document.querySelector(at).__old === same", arg=[at, "pause-all" in at])
    assert page.evaluate(BOX, at)
    page.keyboard.down("Enter")
    expect_stays(is_paused, "it stays paused on the new button", page=page)
    page.keyboard.up("Enter")
    page.keyboard.press("Tab")
    card_stood(page)                 # Resume gives: it waits its time
    page.keyboard.press("Enter")     # a press of its own
    page.wait_for_function("([at, resume]) => document.querySelector(at).textContent !== resume", arg=[at, resume])
    assert not is_paused()


def test_space_held_a_little_long_pauses_once_and_does_not_resume(pausing):
    page, at, _pause, resume, _url, is_paused = pausing
    page.focus(at)
    for _ in range(3):
        page.keyboard.down("Space")      # the second and third are the key's repeat
    assert not is_paused(), "Space presses when it comes up"
    page.keyboard.up("Space")
    page.wait_for_selector(f"{at}:text-is('{resume}'):not([aria-disabled])")
    expect_stays(is_paused, "it is paused", page=page)


def test_a_finger_that_came_too_early_and_went_elsewhere_takes_nothing_from_the_next_press(pausing):
    page, at, _pause, resume, _url, is_paused = pausing
    page.click(at)
    page.wait_for_selector(f"{at}:text-is('{resume}')")
    page.evaluate("""(at) => { const b = document.querySelector(at);
        b.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })); document.body.dispatchEvent(new PointerEvent('pointerup', { bubbles: true })); }""", at)
    page.wait_for_selector(f"{at}:not([aria-disabled])")
    page.evaluate("(at) => document.querySelector(at).click()", at)      # as a screen reader presses
    page.wait_for_function("([at, resume]) => document.querySelector(at).textContent !== resume", arg=[at, resume])
    assert not is_paused()


def test_while_it_is_pausing_it_says_so_through_a_redraw_and_a_second_press_pauses_again(pausing, world):  # noqa: F811
    page, at, _pause, resume, url, is_paused = pausing
    held = []
    page.route(url, lambda route: held.append(route))
    page.click(at)
    page.wait_for_selector(f"{at}:text-is('Pausing…')")
    assert not is_paused() and not page.is_disabled(at)
    world.mock.grants[0]["last_address"] = "10.0.0.9"
    world.mock.grants[0]["last_used"] = "2026-12-11T15:00:00Z"
    world.mock.bump()
    page.wait_for_selector("#agents-pane-agents [data-grant=g1]:has-text('10.0.0.9')")
    assert page.inner_text(at) == "Pausing…"
    with page.expect_request(url):
        page.click(at)
    assert len(held) == 2 and not any('"paused":false' in (route.request.post_data or "") for route in held)
    for route in held:
        route.fallback()             # on to the mock
    page.wait_for_selector(f"{at}:text-is('{resume}')")
    assert is_paused()


#: what comes back -> what the page says: a 500 without a word of AnnZarro may be of a proxy before it, where the Pause may still wait
NOT_PAUSED = {"no answer": "AnnZarro has not answered yet, so this may not be paused.", "a refusal": "That did not work. Try again.",
              "a bare 500": "AnnZarro did not answer, so this choice may or may not have arrived."}


@pytest.mark.parametrize("how", NOT_PAUSED)
def test_a_pause_that_did_not_work_is_said_and_can_be_pressed_again(pausing, how):
    page, at, pause, resume, url, is_paused = pausing
    first = []

    def fails(route):
        if first:
            route.fallback()         # the second press reaches the mock
            return
        first.append(route)
        if how != "no answer":
            route.fulfill(status=500, body="{}" if how == "a bare 500" else '{"error": "test"}', content_type="application/json")
    page.route(url, fails)
    page.click(at)
    if how == "no answer":          # soon in the head, which the pointer on the stop keeps from nothing
        page.wait_for_function("() => document.querySelector('.agents-stopping').textContent === 'Pausing\u2026 no answer yet'", timeout=6000)
    page.wait_for_selector(f"#agents-panel :text('{NOT_PAUSED[how]}')", timeout=30000)          # the pointer rests on the stop: what would come over it waits ten seconds
    page.wait_for_selector(f"{at}:text-is('{pause}')")
    assert not is_paused() and len(first) == 1
    page.click(at)
    page.wait_for_selector(f"{at}:text-is('{resume}')")
    assert is_paused()


def test_a_pause_without_an_answer_is_not_spoken_of_once_the_panel_was_closed(pausing):
    page, at, pause, _resume, url, _is_paused = pausing
    held = []
    page.route(url, lambda route: held.append(route))
    page.click(at)
    page.wait_for_selector(f"{at}:text-is('Pausing…')")
    page.click("#agents-panel .btn-close")
    page.click("#btn-agents")
    page.click("#agents-tab-agents")
    page.wait_for_selector(f"{at}:text-is('{pause}')")
    expect_stays(lambda: "has not answered yet" not in page.inner_text("#agents-panel"), "nothing is said of it", page=page, seconds=6.0)
    for route in held:
        route.abort()

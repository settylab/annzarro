"""Where a question of the Agents interface goes on below the window's edge, that edge says "More below", until the last button is in sight.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_lost_stop import _finger
from annzarro.tests.browser.test_agents_press_guard import KINDS, browser, server, world  # noqa: F401  (fixtures)
from annzarro.tests.browser.test_agents_proposals import _wait
from annzarro.tests.browser.waits import card_stood, dialog_open, expect_stays

pytest.importorskip("playwright.sync_api")

MORE, ALLOW = ".agents-dialog .agents-more span", ".agents-dialog .btn-primary:has-text('Allow')"
#: how much of a thing lies in the window, and whether the hint lies over its middle
SEEN = """(el) => { const b = el.getBoundingClientRect(), at = document.elementFromPoint((b.left + b.right) / 2, Math.max(0, Math.min(innerHeight - 1, (b.top + b.bottom) / 2)));
    return { part: Math.max(0, Math.min(b.bottom, innerHeight) - Math.max(b.top, 0)) / b.height, top: b.top, bottom: b.bottom, hidden: !!at?.closest('.agents-more') }; }"""


def _question(world, size, style=""):  # noqa: F811
    page = world.open()
    page.set_viewport_size({"width": size[0], "height": size[1]})
    if style:
        page.add_style_tag(content=style)
    world.show()
    show_part(page, "For you")
    cid = KINDS["review a request"].make(world.mock, 1, world.a)
    card_stood(page)
    page.click(f".agents-card[data-grant='{cid}'] button:has-text('Review')")
    dialog_open(page)
    return page


def _seen(page, css):
    return page.locator(css).evaluate(SEEN)


def _says(page, more, why):
    _wait(page, lambda: page.is_visible(MORE) is more, why)
    expect_stays(lambda: page.is_visible(MORE) is more, "and it stays so", page=page, seconds=0.5)


@pytest.mark.parametrize("size", [(320, 568), (320, 640), (360, 640)], ids=str)
def test_a_question_that_goes_on_below_the_edge_says_so_until_its_last_button_is_in_sight(world, size):  # noqa: F811
    page = _question(world, size)
    assert _seen(page, ALLOW)["part"] < 0.5, "the case: Allow lies below the edge"
    _says(page, True, "it goes on below")
    assert page.inner_text(MORE) == "More below" and page.get_attribute(".agents-more", "aria-hidden") == "true"
    assert abs(_seen(page, MORE)["bottom"] - size[1]) < 1, "at the window's lower edge"
    assert _seen(page, ".agents-dialog .btn-close")["part"] == 1, "the way out is in sight"
    long = "() => document.querySelector('.agents-dialog').scrollHeight"
    before = page.evaluate(long)
    page.mouse.move(size[0] / 2, size[1] - 8)      # over the hint itself: the wheel turns there too
    page.mouse.wheel(0, 2000)
    _says(page, False, "its end is in sight")
    assert _seen(page, ALLOW)["part"] == 1 and page.evaluate(long) == before, "and it is as long as without it"


@pytest.mark.parametrize("size", [(390, 664), (390, 844), (1440, 900)], ids=str)
def test_a_question_whose_last_button_is_in_sight_says_nothing_of_the_kind(world, size):  # noqa: F811
    page = _question(world, size)
    assert _seen(page, ALLOW)["part"] >= 0.5
    _says(page, False, "nothing is missing")
    assert not _seen(page, ALLOW)["hidden"]


def test_a_finger_that_draws_the_question_up_comes_to_its_end(world):  # noqa: F811
    """From the words themselves."""
    page = _question(world, (320, 640))
    _says(page, True, "it goes on below")
    _finger(page, "touchStart", 160, 630)
    for y in range(620, 300, -20):
        _finger(page, "touchMove", 160, y)
    _finger(page, "touchEnd")
    _says(page, False, "its end is in sight")
    assert _seen(page, ALLOW)["part"] == 1 and not world.mock.count("POST", "/allow")


@pytest.mark.parametrize("press", ["mouse", "finger"])
def test_a_press_on_the_words_gives_nothing_and_closes_nothing(world, press):  # noqa: F811
    """Not to what lies below them either: here Allow itself."""
    page = _question(world, (320, 640))
    page.evaluate("""() => { const el = document.querySelector('.agents-dialog'), allow = [...el.querySelectorAll('.modal-footer button')].at(-1).getBoundingClientRect();
        el.scrollTo(0, allow.top - innerHeight + allow.height * 0.4); }""")
    box = page.locator(ALLOW).bounding_box()
    assert 0.3 < _seen(page, ALLOW)["part"] < 0.5, "the case: less than half of Allow is in the window"
    _says(page, True, "it goes on below")
    at = box["x"] + box["width"] / 2, (box["y"] + 640) / 2
    if press == "mouse":
        page.mouse.click(*at)
    else:
        _finger(page, "touchStart", *at)
        _finger(page, "touchEnd")
    expect_stays(lambda: page.locator(".agents-dialog.show").count() == 1 and not world.mock.count("POST", "/allow"), "nothing is given, the question stands", page=page, seconds=1)


def test_the_words_come_and_go_as_the_window_turns_and_the_question_grows(world):  # noqa: F811
    page = _question(world, (390, 700))
    _says(page, False, "all of it is in sight")
    page.set_viewport_size({"width": 700, "height": 390})
    _says(page, True, "the window is lower now")
    page.set_viewport_size({"width": 390, "height": 700})
    _says(page, False, "and high again")
    page.add_style_tag(content="html { font-size: 150% !important; }")
    _wait(page, lambda: _seen(page, ALLOW)["part"] < 0.5, "the case: larger letters move Allow below the edge")
    _says(page, True, "the question has grown")


def test_the_words_stand_until_the_last_of_several_rows_of_buttons_and_over_an_error_too(world):  # noqa: F811
    page = _question(world, (390, 690), ".agents-dialog .modal-footer > * { flex: 1 0 100%; }")
    assert _seen(page, ".agents-dialog .modal-footer .btn:has-text('Cancel')")["part"] > 0.5 > _seen(page, ALLOW)["part"], "the case: one of two is in the window"
    _says(page, True, "the last one is missing")
    page.uncheck(".agents-dialog .modal-body input[type=checkbox] >> nth=0")
    page.mouse.move(195, 300)
    page.mouse.wheel(0, 2000)
    _says(page, False, "its end is in sight")
    page.click(ALLOW)
    page.wait_for_function("() => document.querySelector('.agents-dialog [role=alert]').textContent")
    page.evaluate("() => document.querySelector('.agents-dialog').scrollTo(0, 0)")
    _says(page, True, "with the error's line it goes on below again")


#: each of the other dialogs, opened as its caller does it: what it is built from, the last thing in it, and how low the window is where 568 is not low enough
OTHERS = {
    "a pasted code": ("""const { askPaste } = await at('paste-dialog.js'); askPaste({ code: 'AAAA-BBBB', datasets: [{ path: '/d/a.zarr', label: 'a' }, { path: '/d/b.zarr', label: 'b' }],
        policy: {}, agents: [{ id: 'g', name: 'Agent', created: 1 }], note: 'It is asked again.' });""", ".btn-primary"),
    "unlock": ("(await at('unlock-dialog.js')).openUnlockDialog(async () => {}, 'It is locked again.');", ".btn-primary"),
    "unlock, or go on as a visitor": ("(await at('unlock-dialog.js')).openUnlockDialog(async () => {}, 'It is locked again.', { visitors: true, goOn: async () => {} });", ".btn-primary"),
    "unlock elsewhere": ("(await at('unlock-dialog.js')).openUnlockDialog(async () => {}, 'It is locked again. '.repeat(20), { mayUnlock: false });", ".modal-footer .btn"),
    "no key at all": ("(await at('unlock-dialog.js')).openUnlockDialog(async () => {}, 'It is locked again. '.repeat(20), { mayUnlock: false, unlockOff: true });", ".modal-footer .btn"),
    "agents cannot start": ("""const { cannotStartParts } = await at('cannot-start.js');
        openDialog({ title: 'It could not start.', body: cannotStartParts({ reason: 'A long reason. '.repeat(40), fix: 'a command' }), footer: [] }).show();""", ".modal-body pre"),
    "what was applied without asking": ("""const { createAutoApply } = await at('proposal-auto.js'), ids = ['a'], look = { still: true, position: 1, acts: 0, view: 'd\\n{}' };
        const state = { grants: [{ id: 'g', level: 'change', level_page: 'here' }], proposals: [{ id: 'p', grant: 'g', agent: 'Agent', mode: 'add', dataset: 'd', held_against: 'd', is_open: true }] };
        const host = { dataset: () => 'd', position: () => 1, recorded: () => true, onStep: () => {}, panelIds: () => [...ids], ask: async () => 'review', notify: () => {} };
        createAutoApply({ page: 'here', api: { proposal: async () => ({ agent: 'Agent', description: 'd', reason: 'A long reason. '.repeat(60) }) }, holder: { holds: () => true },
            gate: { whenIdle: async () => true }, watch: { look: () => look, applied: () => look, differs: () => false }, state: () => state, host: () => host, visible: () => true, blocked: () => false,
            guiding: () => false, changed: () => {}, noted: () => {}, compare: async () => null, accept: async () => { ids.push('b'); return { status: 'accepted', position: 1, told: null }; },
        }).arrived(state.proposals[0]);""", ".modal-footer .btn", 300),
    "its last button is hidden": ("""const last = document.createElement('button'), first = document.createElement('button'), text = document.createElement('p'); first.textContent = 'Close'; last.hidden = true;
        text.textContent = 'A long text. '.repeat(80); openDialog({ title: 'A question', body: [text], footer: [first, last] }).show();""", ".modal-footer button:not([hidden])"),
}


@pytest.mark.parametrize("which", OTHERS)
def test_every_dialog_says_it_until_its_end_is_in_sight(world, which):  # noqa: F811
    opened, last, *low = OTHERS[which]
    page = world.open()
    page.set_viewport_size({"width": 320, "height": low[0] if low else 568})
    page.evaluate("async () => { const at = (file) => import(new URL('static/js/agents/' + file, document.baseURI).href), { openDialog } = await at('modal.js'); " + opened + " }")
    dialog_open(page)
    last = ".agents-dialog " + last
    assert _seen(page, last)["part"] < 0.5, "the case: it goes on below the edge"
    _says(page, True, "it goes on below")
    assert _seen(page, ".agents-dialog .btn-close")["part"] == 1, "the way out is in sight"
    page.mouse.move(160, 30)
    page.mouse.wheel(0, 5000)
    _says(page, False, "its end is in sight")
    assert _seen(page, last)["part"] == 1


def test_what_the_keyboard_comes_to_is_not_under_the_words(world):  # noqa: F811
    """With letters twice as large: the longest form of the question."""
    page = _question(world, (320, 640), "html { font-size: 200% !important; }")
    _says(page, True, "it goes on below")
    assert _seen(page, ".agents-dialog .btn-close")["part"] == 1
    came = []
    for _ in range(20):
        page.keyboard.press("Tab")
        now = page.evaluate_handle("() => document.activeElement").as_element()
        came.append(now.evaluate("(el) => el.textContent.trim() || el.id || el.className"))
        _wait(page, lambda: now.evaluate(SEEN)["part"] > 0.5 and not now.evaluate(SEEN)["hidden"], f"{came[-1]} can be seen")
        if came[-1] == "Allow":
            break
    assert came[-1] == "Allow" and len(came) > 3, came
    _says(page, False, "its end is in sight")


def test_what_the_keyboard_comes_to_where_the_words_lie_comes_out_from_under_them(world):  # noqa: F811
    """It stands in the window already, so a browser need not scroll for it."""
    page = _question(world, (320, 568))
    page.evaluate("""() => { const el = document.querySelector('.agents-dialog'), tick = [...el.querySelectorAll('.modal-body input[type=checkbox]')].at(-1);
        el.scrollTo(0, tick.getBoundingClientRect().bottom - innerHeight + 6); [...el.querySelectorAll('button')].find((b) => b.textContent.startsWith('Choose datasets')).focus({ preventScroll: true }); }""")
    tick = ".agents-dialog .modal-body input[type=checkbox] >> nth=-1"
    _says(page, True, "it goes on below")
    before = _seen(page, tick)
    assert before["part"] == 1 and before["hidden"], "the case: it is in the window, and the words lie over it"
    page.keyboard.press("Tab")
    assert page.locator(tick).evaluate("(el) => el === document.activeElement"), "the case: the keyboard has come to it"
    _wait(page, lambda: _seen(page, tick)["part"] == 1 and not _seen(page, tick)["hidden"], "it is seen whole")

"""A dialog that grants something counts a click only while it is fully open: the first answer wins, Cancel is final, and a click while
it fades in or out does nothing. Also where a close asked for during the fade is carried out later (``deferred``)."""
import pytest

from annzarro.tests.browser import test_opener_panel_entries as op
from annzarro.tests.browser.test_opener_panel_entries import browser, server  # noqa: F401
from annzarro.tests.browser.waits import dialog_open

DEFER = """() => { const P = window.bootstrap.Modal.prototype, hide = P.hide;
  P.hide = function () { if (this._isTransitioning) this._element.addEventListener('shown.bs.modal', () => hide.call(this), { once: true }); else hide.call(this); }; }"""

# what: allow or unlock; clicks: [[button, when]], when = opening | open | closing; the dialog's own answer is returned when it is gone
RUN = """async ([what, clicks]) => {
  const at = (file) => new URL('static/js/agents/' + file, document.baseURI).href;
  const keys = [], wait = (ms) => new Promise(r => setTimeout(r, ms));
  let answer = 'pending', done;
  const opened = new Promise(r => { const look = setInterval(() => { if (document.querySelector('.agents-dialog[data-answers]')) { clearInterval(look); r(); } }, 20); });
  if (what === 'allow') {
    const { askAllow } = await import(at('allow-dialog.js'));
    done = askAllow({ grant: { id: 'g', name: 'Agent' }, datasets: [{ path: '/d/a.zarr', label: 'a' }, { path: '/d/b.zarr', label: 'b' }], policy: {} }).then(a => { answer = a; });
  } else {
    const { openUnlockDialog } = await import(at('unlock-dialog.js'));
    const dialog = openUnlockDialog(async (key, accepted) => { keys.push(key); accepted(); });
    document.getElementById('agents-unlock-key').value = 'x'.repeat(43);
    done = new Promise(r => dialog.el.addEventListener('hidden.bs.modal', r, { once: true }));
  }
  const el = [...document.querySelectorAll('.agents-dialog')].pop();
  const press = (name) => { if (el.isConnected && name === 'Enter') document.getElementById('agents-unlock-key').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    else if (el.isConnected) [...el.querySelectorAll('.modal-footer button')].find(b => b.textContent.trim() === name).click(); };
  for (const [name, when] of clicks) {
    if (when === 'opening') await wait(60); else if (when === 'closing') await wait(60); else await opened;
    press(name);
  }
  const gone = await Promise.race([done.then(() => true), wait(3000).then(() => false)]);
  if (!gone) { await opened; press('Cancel'); await done; }
  return { gone, answer: what === 'allow' ? answer : keys.length };
}"""

ALL = {"datasets": ["/d/a.zarr", "/d/b.zarr"], "seeView": False}


@pytest.fixture(params=["as it is", "deferred"])
def page(browser, server, request):  # noqa: F811
    page, context = op._open_page(browser, op._standard(server))
    page.wait_for_load_state("networkidle")
    if request.param == "deferred":
        page.evaluate(DEFER)
    yield page
    assert not page.errors, page.errors
    context.close()


@pytest.mark.parametrize("what, yes, none, given", [("allow", "Allow", None, ALL), ("unlock", "Unlock", 0, 1)], ids=["allow", "unlock"])
def test_the_first_answer_wins_and_a_click_during_the_fade_does_nothing(page, what, yes, none, given):
    run = lambda *clicks: page.evaluate(RUN, [what, list(clicks)])  # noqa: E731
    assert run([yes, "open"]) == {"gone": True, "answer": given}
    assert run(["Cancel", "open"]) == {"gone": True, "answer": none}
    assert run(["Cancel", "open"], [yes, "closing"]) == {"gone": True, "answer": none}, "Cancel is final"
    assert run([yes, "open"], ["Cancel", "closing"]) == {"gone": True, "answer": given}, "the whole answer, once"
    assert run([yes, "opening"]) == {"gone": False, "answer": none}, "a click while it fades in"
    assert run(["Cancel", "opening"], [yes, "open"]) == {"gone": True, "answer": given}, "a Cancel that did nothing does not linger"
    if what == "unlock":
        assert run(["Cancel", "open"], ["Enter", "closing"]) == {"gone": True, "answer": none}, "Enter in the key field, after Cancel"


def test_a_key_given_at_once_is_taken_by_the_first_enter(page):
    """As a password manager does it, or a quick hand: nobody's Enter falls into the field by chance, so it counts before a button does."""
    page.emulate_media(reduced_motion="reduce")
    page.evaluate("""async () => { const { openUnlockDialog } = await import(new URL('static/js/agents/unlock-dialog.js', document.baseURI).href);
        window.__keys = []; openUnlockDialog(async (key, accepted) => { window.__keys.push([key, document.querySelector('.agents-dialog').hasAttribute('data-answers')]); accepted(); });
        const field = document.getElementById('agents-unlock-key');
        while (document.activeElement !== field) await new Promise((r) => setTimeout(r, 5));
        field.value = 'k'.repeat(43);
        field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })); }""")
    page.wait_for_selector(".agents-dialog", state="detached")
    assert page.evaluate("() => window.__keys") == [["k" * 43, False]], "once, and before the buttons answered"


def test_the_other_tests_wait_until_the_dialog_takes_an_answer(page):
    """``.show`` stands from the first moment of a fade, here one of a second: a click then does nothing, one after ``dialog_open`` counts."""
    page.add_style_tag(content=".modal.fade .modal-dialog { transition-duration: 1s !important; }")
    page.evaluate("""async () => { const { askAllow } = await import(new URL('static/js/agents/allow-dialog.js', document.baseURI).href);
        askAllow({ grant: { id: 'g', name: 'Agent' }, datasets: [{ path: '/d/a.zarr', label: 'a' }], policy: {} }).then((a) => { window.__answer = a; }); }""")
    allow = "() => [...document.querySelectorAll('.agents-dialog.show button')].find((b) => b.textContent.trim() === 'Allow').click()"
    page.wait_for_selector(".agents-dialog.show")
    page.evaluate(allow)
    dialog_open(page)
    assert page.evaluate("() => window.__answer === undefined"), "the early click counted"
    page.evaluate(allow)
    page.wait_for_selector(".agents-dialog", state="detached")
    assert page.evaluate("() => window.__answer.datasets") == ["/d/a.zarr"]


def test_a_dialog_that_never_opens_is_described(page):
    page.add_style_tag(content=".modal.fade .modal-dialog { transition-duration: 60s !important; }")
    page.evaluate("""async () => { const { askAllow } = await import(new URL('static/js/agents/allow-dialog.js', document.baseURI).href);
        askAllow({ grant: { id: 'g', name: 'Agent' }, datasets: [], policy: {} }); }""")
    page.wait_for_selector(".agents-dialog.show")
    with pytest.raises(AssertionError, match="not fully open after 500 ms") as said:
        dialog_open(page, timeout=500)
    for word in ("'isShown': True", "'isTransitioning': True", "'reducedMotion': False", "'visibility': 'visible'", "'opacity'", "'transform'", "'msSinceShow': "):
        assert word in str(said.value), said.value

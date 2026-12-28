"""Every browser test also checks that the app page's script policy refused nothing.

The app page says ``script-src 'self'`` (no ``'unsafe-eval'``: the bundled Plotly has precompiled regl) (annzarro/server/policy/csp.py). A feature that needed an inline
script, an event-handler attribute or another host's script would fail under it, and often silently: a plot that does not
draw, a button that does nothing. Chromium reports each refusal as a console error ("Refused to ... because it violates the
following Content Security Policy directive: script-src ..."), so each page a test opens is listened to, and the test fails at
its end if one was reported. Refusals of other directives (the outbound-host tests make connect-src ones on purpose) are not
counted. A test that injects a script to see it refused says so with ``@pytest.mark.expects_script_refusal``.
"""
import re

import pytest

from annzarro.tests.browser import engine
from annzarro.tests.browser.waits import card_stood

try:
    from playwright.sync_api import Browser, BrowserContext, ElementHandle, Error, Locator, Page
except ImportError:      # no Playwright: the tests skip themselves
    Browser = BrowserContext = ElementHandle = Error = Locator = Page = None

SCRIPT_REFUSAL = ("script-src", "Refused to execute", "Refused to evaluate", "Refused to load the script")


def pytest_addoption(parser):
    parser.addoption("--engine", choices=engine.ENGINES, default="chromium", help="the engine of every browser test that does not name its own")


def pytest_configure(config):
    config.addinivalue_line("markers", "expects_script_refusal: the test injects a script to see the page's policy refuse it")
    if Browser is not None:
        engine.use(config.getoption("--engine", "chromium"))


def pytest_collection_modifyitems(config, items):
    if config.getoption("--engine", "chromium") == "chromium":
        return
    for item in items:          # its name in the log would say another engine than it had
        if "chromium" in [value for value in getattr(getattr(item, "callspec", None), "params", {}).values() if isinstance(value, str)]:
            item.add_marker(pytest.mark.skip(reason="names its engines itself: run it without --engine"))


def pytest_sessionfinish(session):
    if hasattr(session.config, "workeroutput"):          # one of several processes: the first one tells
        session.config.workeroutput["browsers"] = dict(engine.started)


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node):
    engine.started.update(getattr(node, "workeroutput", {}).get("browsers", {}))


def pytest_terminal_summary(terminalreporter):
    terminalreporter.write_line(f"browsers started: {engine.told()}")


@pytest.fixture(autouse=True)
def _the_page_policy_refused_nothing(request, monkeypatch):
    found = []
    if Browser is not None:
        for cls in (Browser, BrowserContext):
            original = cls.new_page

            def new_page(self, *args, _original=original, **kwargs):
                page = _original(self, *args, **kwargs)
                page.on("console", lambda m: found.append(m.text) if "Content Security Policy" in m.text
                        and any(k in m.text for k in SCRIPT_REFUSAL) else None)
                return page

            monkeypatch.setattr(cls, "new_page", new_page)
    yield
    if request.node.get_closest_marker("expects_script_refusal"):
        return
    assert not found, "the page's script policy refused something the app needs:\n" + "\n".join(found[:5])


#: what the tests see of a card by themselves, ten times a second and without the program's word: how long each button of a card, and each control of the
#: part "Agents", has stood as it is.
#: It is new too where it moved on the screen in the same tenth of a second in which the panel changed, or by a scroll within 50 ms of the change: such a
#: move may be the change's doing. At a press it looks once more, so that its word is of that moment.
#: A flicker between two looks is none a user could have pressed on. It begins anew where the card was out of sight: panel, part, dialog, tab.
STANDS = """() => { const seen = window.__stands = new Map();
    const text = (n) => [...n.childNodes].map((c) => c.nodeType === 3 ? c.data : c.classList && !c.classList.contains('text-muted') ? text(c) : '').join('');
    let changed = false, watched = null, changedAt = -1e9, scrolledAt = -1e9;
    document.addEventListener('visibilitychange', () => seen.clear());
    const look = window.__look = () => {
        const panel = document.getElementById('agents-panel');
        if (panel && panel !== watched) panel.addEventListener('scroll', () => { scrolledAt = performance.now(); }, { passive: true });
        if (panel && panel !== watched) new MutationObserver((all) => { if (all.some((c) => !(c.target.closest || (() => c.target.parentNode && c.target.parentNode.closest('.agents-too-soon'))).call(c.target, '.agents-too-soon'))) { changed = true; changedAt = performance.now(); } })
            .observe(watched = panel, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['hidden', 'open', 'class', 'style'] });
        if (document.querySelector('.modal.show')) { seen.clear(); return; }
        const there = new Set();
        for (const el of document.querySelectorAll('#agents-pane-you .agents-card button, #agents-pane-you .agents-card input, #agents-pane-agents button, #agents-pane-agents input')) {
            const box = el.getBoundingClientRect(), card = el.closest('.agents-card') || el.closest('.session-card-ask') || el, row = el.closest('[data-grant]') || card;
            if (!box.width || (el.closest('details:not([open])') && !el.closest('summary'))) continue;
            const key = JSON.stringify(card.dataset.render || card.dataset.proposal || card.dataset.offer || row.dataset.grant || card.dataset.drawn) + (el.dataset.focusKey || el.id || el.textContent);
            const now = [text(card), el.checked, Math.round(box.left), Math.round(box.top + document.getElementById('agents-panel').scrollTop), el.disabled].join('|'), was = seen.get(key);
            there.add(key);
            if (!was || was.now !== now || ((changed || Math.abs(scrolledAt - changedAt) < 50) && Math.abs(was.top - box.top) >= 4)) seen.set(key, { now, top: box.top, since: performance.now() });
            else was.top = box.top;
            el.__stood = () => { const at = seen.get(key); return at ? performance.now() - at.since : 0; };      // out of sight between two looks: as new
        }
        for (const key of [...seen.keys()]) if (!there.has(key)) seen.delete(key);
        changed = false;
    };
    setInterval(look, 100); }"""
#: more than the program asks for, and the look before
STOOD_LONG_MS = 900


#: a file is one of the agents' by its name, or by what it takes from them: a probe under any name has the same presses
OF_THE_AGENTS = re.compile(r"^\s*(?:from|import)\s.*\b(?:agents_mock|agents_order|test_agents?_\w+)\b", re.M)


def of_the_agents(path):
    return path.name.startswith("test_agent") or bool(OF_THE_AGENTS.search(path.read_text(encoding="utf-8")))


@pytest.fixture(autouse=True)
def _a_press_that_came_too_soon_is_given_again(request, monkeypatch):
    """A card of the Agents panel, or a control of its part "Agents", takes a press only once it has stood a moment (press-guard.js), and Playwright presses within milliseconds. So in the tests
    of the agents a press is given at once, as ever, and once more only where the page says that it came too soon. Then the card must have been new: a page
    that refuses a press on a card that stood fails the test, and so does one on which the card never stands."""
    if Page is None or not of_the_agents(request.node.path):
        return
    for cls in (Browser, BrowserContext):
        made = cls.new_page

        def new_page(self, *args, _made=made, **kwargs):
            page = _made(self, *args, **kwargs)
            page.add_init_script(f"({STANDS})()")
            return page
        monkeypatch.setattr(cls, "new_page", new_page)
    refused = "() => { const said = document.querySelector('.agents-too-soon'); return !!said && !!said.textContent; }"

    def again(cls, name, element):
        original = getattr(cls, name)

        def press(self, *args, **kwargs):
            page = self if cls is Page else self.page if cls is Locator else self.owner_frame().page
            if kwargs.get("trial") or not page.evaluate("() => !!document.querySelector('#agents-panel:not([hidden])')"):
                return original(self, *args, **kwargs)
            for _ in range(4):
                original(self, *args, **{**kwargs, "trial": True})          # it is there and can be pressed
                stood = element(self, args, kwargs).evaluate("""(el) => { const said = document.querySelector('.agents-too-soon'), card = el.closest('#agents-pane-you .agents-card, #agents-pane-agents');
                    if (said) said.textContent = '';
                    if (window.__look) window.__look();
                    return card || !el.isConnected ? (el.__stood && card ? el.__stood() : 0) : null; }""")          # drawn anew meanwhile: as new
                if stood is None:
                    return original(self, *args, **kwargs)
                try:
                    done = original(self, *args, **kwargs)
                except Error:          # `check` finds the box as it was
                    if not page.evaluate(refused):
                        raise
                else:
                    if page.is_closed() or not page.evaluate(refused):
                        return done
                # refused: again, for it may have moved or changed once more (another card above it went), but never where it had stood
                assert stood < STOOD_LONG_MS, f"an honest press was refused: the card had stood {stood:.0f} ms"
                page.evaluate("() => { document.querySelector('.agents-too-soon').textContent = ''; }")
                card_stood(page)
            raise AssertionError("a card that never stands: four presses were refused")
        monkeypatch.setattr(cls, name, press)
    for name in ("click", "dblclick", "check"):
        again(Page, name, lambda page, args, kwargs: page.locator(args[0] if args else kwargs["selector"]).first)
        again(Locator, name, lambda found, args, kwargs: found)
        again(ElementHandle, name, lambda handle, args, kwargs: handle)

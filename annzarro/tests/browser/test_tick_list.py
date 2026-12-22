"""The tick list (static/js/ui/tick-list.js): a Filter field over grouped names, a tick per row, a list that stays open.

Real keys and clicks on the app page in Chromium and WebKit. The page has no dataset: the test builds a button and opens the list with
its own state, a Set the test also changes "from outside". Screenshots of both themes go to the pytest temp directory.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import socket
import subprocess
import sys
import urllib.request

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
POP = "[data-popover='tick-list']"
FIELD = f"{POP} .az-sf-field"
ROWS = f"{POP} [role=option]"
BTN = "#tl-open"

OPEN = """async ([n, text]) => {
    const { openTickList } = await import('/static/js/ui/tick-list.js');
    const b = document.createElement('button');
    b.id = 'tl-open'; b.textContent = 'Column'; b.style.cssText = 'position:fixed;left:30px;top:60px;z-index:2000';
    document.body.appendChild(b);
    const on = new Set(['obs 1']); window.__on = on; window.__log = [];
    const obs = Array.from({ length: n }, (_, i) => ({ id: 'obs ' + i, text: 'obs ' + i, note: i % 3 ? '' : 'category' }));
    const pca = Array.from({ length: 50 }, (_, i) => ({ id: 'pca:' + i, text: 'pca:' + i }));
    window.__tl = openTickList({ anchor: b, label: 'Columns of the dataset',
        rows: 7.5, stateOf: (id) => (id === 'pca:2' ? 'reading\\u2026' : ''),
        groups: [{ heading: 'obs', items: obs }, { heading: 'obsm \\u00b7 pca', short: 'pca', word: 'dimensions', all: true, items: pca }, { heading: 'empty', items: [] }],
        isOn: (id) => on.has(id), toggle: (id) => { window.__log.push(id); if (on.has(id)) on.delete(id); else on.add(id); },
        foot: () => on.size + ' in the table' });
}"""


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    home, data, port = tmp_path_factory.mktemp("home"), tmp_path_factory.mktemp("data"), _free_port()
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1", PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1", "--port", str(port), "--data-dir", str(data),
                             "--no-browser", "--auth-disabled"], env=env, cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    for _ in range(300):
        try:
            urllib.request.urlopen(url + "/api/v1/config", timeout=1)
            break
        except OSError:
            try:
                proc.wait(timeout=0.2)
                pytest.fail("server exited")
            except subprocess.TimeoutExpired:
                pass
    else:
        proc.kill()
        pytest.fail("server did not start")
    yield url
    proc.terminate()
    proc.wait(10)


@pytest.fixture(params=["chromium", "webkit"])
def page(request, root):
    with playwright.sync_playwright() as p:
        try:
            browser = getattr(p, request.param).launch()
        except playwright.Error:
            if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
                raise
            pytest.skip(f"{request.param} is not installed")
        try:
            page = browser.new_page(viewport={"width": 1200, "height": 900})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(root + "/")
            page.wait_for_function("() => !!(window.annzarro && window.annzarro.getDataset)", timeout=30_000)
            yield page
            assert not errors, errors
        finally:
            browser.close()


def open_list(page, n=300):
    page.evaluate(OPEN, [n, ""])
    page.wait_for_selector(FIELD)
    page.wait_for_function("(s) => document.activeElement === document.querySelector(s)", arg=FIELD)


def log(page):
    return page.evaluate("() => window.__log.slice()")


def ticked(page):
    return page.eval_on_selector_all(f"{ROWS}[aria-selected=true]", "(els) => els.map((e) => e.title)")


def foot(page):
    return page.inner_text(f"{POP} .az-tl-foot")


def test_filter_and_tick_three_by_keyboard_untick_by_mouse(page):
    open_list(page)
    assert page.get_attribute(f"{POP} [role=listbox]", "aria-multiselectable") == "true"
    assert page.get_attribute(FIELD, "role") == "combobox"
    assert foot(page).startswith("1 in the table \u00b7 \u2191\u2193 move \u00b7 Enter ticks \u00b7 Esc closes")
    page.keyboard.type("pca 4")
    page.wait_for_function("(s) => document.querySelector(s).textContent.includes(' of ')", arg=f"{POP} .az-sf-count")
    assert page.inner_text(f"{POP} .az-sf-count") == "14 of 350"
    headings = page.eval_on_selector_all(f"{POP} .az-sf-heading", "(els) => els.map((e) => e.textContent)")
    assert headings == ["obsm \u00b7 pca"], "only a group with matches keeps its heading"
    for _ in range(3):
        page.keyboard.press("Enter")
        page.keyboard.press("ArrowDown")
    assert log(page) == ["pca:4", "pca:14", "pca:24"]
    assert page.get_attribute(FIELD, "aria-activedescendant")
    assert page.evaluate("(s) => { const f = document.querySelector(s); return f.selectionStart === 0 && f.selectionEnd === f.value.length; }", FIELD), \
        "after Enter the field's text is selected, so the next name replaces it"
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Space")
    assert page.input_value(FIELD) == "pca 4 ", "Space types a space"
    assert page.locator(POP).count() == 1, "the list stays open"
    assert foot(page).startswith("4 in the table")
    assert ticked(page) == ["pca:4", "pca:14", "pca:24"]
    page.locator(f"{ROWS}[aria-selected=true]").first.click()
    assert log(page)[-1] == "pca:4"
    page.wait_for_function("() => document.querySelectorAll(\"[data-popover='tick-list'] [aria-selected=true]\").length === 2")
    assert foot(page).startswith("3 in the table")
    assert page.evaluate("(s) => document.activeElement === document.querySelector(s)", FIELD), "focus stays in the field"


def test_all_row_ticks_what_is_shown_in_one_call_and_unticks_when_all_are_in(page):
    open_list(page)
    page.keyboard.type("pca 0-9")
    page.wait_for_function("(s) => document.querySelector(s).textContent === '10 of 350'", arg=f"{POP} .az-sf-count")
    all_row = page.locator(f"{ROWS}.az-tl-all")
    assert all_row.inner_text().startswith("pca: dimensions 0 to 9 \u00b7 10 columns")
    assert "az-sf-active" in all_row.get_attribute("class"), "the all row is the active row, so Enter takes the ten"
    page.keyboard.press("Enter")
    assert log(page) == [f"pca:{i}" for i in range(10)]
    assert all_row.get_attribute("aria-selected") == "true"
    assert foot(page).startswith("11 in the table")
    assert page.locator(f"{ROWS}:not(.az-tl-all)").count() == 10 and page.locator(f"{ROWS}[aria-selected=true]").count() == 11
    page.keyboard.press("Enter")
    assert all_row.get_attribute("aria-selected") == "false" and foot(page).startswith("1 in the table")
    assert page.evaluate("() => window.__on.size") == 1
    page.keyboard.press("Enter")
    page.fill(FIELD, "pca:2")
    page.wait_for_function("(s) => document.querySelector(s).textContent.includes(' of ')", arg=f"{POP} .az-sf-count")
    assert "reading\u2026" in page.inner_text(f"{ROWS}[title='pca:2']"), "a ticked row says its state"
    assert page.locator(POP + " [role=listbox]").evaluate("(e) => e.clientHeight") <= 7.5 * 28 + 1


def test_refresh_reads_the_outside_change_and_esc_gives_the_focus_back(page):
    open_list(page)
    page.evaluate("() => { window.__on.add('obs 5'); window.__on.delete('obs 1'); }")
    assert "obs 1" in ticked(page), "nothing changes until refresh is called"
    page.evaluate("() => window.__tl.refresh()")
    page.wait_for_function("() => [...document.querySelectorAll(\"[data-popover='tick-list'] [aria-selected=true]\")].some((e) => e.title === 'obs 5')")
    assert "obs 1" not in ticked(page)
    assert foot(page).startswith("1 in the table")
    page.keyboard.press("Escape")
    page.wait_for_selector(POP, state="detached")
    assert page.evaluate("() => document.activeElement === document.querySelector('#tl-open')")


def test_fifty_thousand_names_draw_only_the_rows_in_view(page):
    open_list(page, n=50_000)
    assert page.inner_text(f"{POP} .az-sf-count") == "50,050"
    assert page.locator(ROWS).count() < 40
    page.keyboard.type("obs 49999")
    page.wait_for_function("(s) => document.querySelector(s).textContent === '1 of 50,050'", arg=f"{POP} .az-sf-count")
    assert page.locator(ROWS).count() == 1
    page.keyboard.press("End")
    page.fill(FIELD, "")
    page.keyboard.press("End")
    page.wait_for_function("(s) => document.querySelector(s).title === 'pca:49'", arg=f"{ROWS}[aria-selected=false]:last-child")
    assert page.locator(ROWS).count() < 40


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_both_themes_screenshot(page, theme, tmp_path_factory):
    page.evaluate("(t) => document.documentElement.setAttribute('data-theme', t)", theme)
    open_list(page, n=1200)
    page.keyboard.type("obs 1")
    page.wait_for_function("(s) => document.querySelector(s).textContent.includes(' of ')", arg=f"{POP} .az-sf-count")
    out = tmp_path_factory.getbasetemp() / f"tick-list-{theme}-{page.context.browser.browser_type.name}.png"
    page.locator(POP).screenshot(path=str(out))
    print(out)
    assert out.stat().st_size > 2000

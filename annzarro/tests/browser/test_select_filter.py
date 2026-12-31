"""The filterable menu (static/js/ui/select-filter.js): a <select> with more than 10 options opens a pop-over with a Filter field.

Real clicks and keys on the app page. The Cell Plot's colour key is the operator's case: a store with 90 obs columns, six of them
named ``landmark_*``. Selects built in the page cover the rest (the threshold, disabled and inert selects, a refill while open,
sections, 5,000 options). ``select_option`` does not open a menu, so the tests that use it elsewhere are unaffected; one test here
holds that.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import urllib.parse
import urllib.request

import numpy as np
import pytest
import zarr

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")
from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "..", "data")
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
N_OBS = 200
CELL = "cell-plot-A"
TILE = f'.tile[data-tile-id="{CELL}"]'
COLOR_KEY = f'{TILE} .axis-key-select[data-axis="color"]'
BROWSER = os.environ.get("ANNZARRO_SF_BROWSER", "chromium")      # "webkit" runs the file in WebKit (the Safari risk of the design)
LANDMARKS = [f"landmark_{i}" for i in range(6)]
PICKER = "[data-popover='select-filter']"
FIELD = f"{PICKER} .az-sf-field"
ROWS = f"{PICKER} [role=option]"


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _store(path):
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), path)
    g = zarr.open_group(str(path), mode="r+")
    obs = g["obs"]
    order = list(obs.attrs["column-order"])
    names = LANDMARKS + [f"feature_{i:02d}" for i in range(90 - len(LANDMARKS) - len(order))]
    for k, name in enumerate(names):
        col = obs.create_array(name, shape=(N_OBS,), dtype="float64")
        col[:] = np.linspace(0, 1, N_OBS) * (k + 1)
        col.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    obs.attrs["column-order"] = order + names
    wide = g["obsm"].create_array("X_wide", shape=(N_OBS, 41), dtype="float64")      # a plain array of 41 columns, named 0..40
    wide[:] = np.random.default_rng(0).normal(size=(N_OBS, 41))
    wide.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    zarr.consolidate_metadata(str(path))
    return len(order) + len(names)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    data = tmp_path_factory.mktemp("data")
    n_columns = _store(data / "wide.zarr")
    home = tmp_path_factory.mktemp("home")
    port = _free_port()
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1",
               PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1",
                             "--port", str(port), "--data-dir", str(data), "--no-browser", "--auth-disabled"],
                            env=env, cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    for _ in range(300):
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            break
        except OSError:
            try:
                proc.wait(timeout=0.2)           # the process ending is the only thing to see here
                pytest.fail("server exited")
            except subprocess.TimeoutExpired:
                pass
    else:
        proc.kill()
        pytest.fail("server did not start")
    yield root, str(data / "wide.zarr"), n_columns
    proc.terminate()
    proc.wait(10)


def _link(root, store, **fields):
    cfg = {"id": CELL, "title": "t", "z": None, "pointSize": 8, "pointOpacity": 1, "color": {"type": "none"}}
    cfg.update(fields)
    view = {"v": 1, "constants": {}, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": CELL, "controlsVisible": True}],
                                                 "controlState": {CELL: True}, "panelConfigs": {CELL: cfg}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


@pytest.fixture
def pw():
    with playwright.sync_playwright() as p:
        yield p


@pytest.fixture
def page(pw, server):
    """The app with the Cell Plot drawn, colour by ``cell_type``, and the colour key menu filled."""
    root, store, _ = server
    browser = getattr(pw, BROWSER).launch()
    try:
        page = browser.new_page(viewport={"width": 1400, "height": 1000})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(_link(root, store, x={"type": "obsm", "key": "X_umap", "column": "0"}, y={"type": "obsm", "key": "X_umap", "column": "1"},
                        color={"type": "obs", "key": "cell_type", "column": ""}))
        page.wait_for_selector(f"{TILE} .js-plotly-plot", timeout=60_000)
        page.wait_for_function("(s) => { const e = document.querySelector(s); return e && !e.disabled && e.options.length > 10 && e.value === 'cell_type'; }",
                               arg=COLOR_KEY, timeout=30_000)
        yield page
        wait_for_late_errors(page)
        assert not errors, errors
    finally:
        browser.close()


@pytest.fixture
def bare(pw, server):
    """The app page with no dataset: selects the test builds itself."""
    browser = getattr(pw, BROWSER).launch()
    try:
        page = browser.new_page(viewport={"width": 1200, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(server[0] + "/")
        page.wait_for_function("() => !!(window.annzarro && window.annzarro.getDataset)", timeout=30_000)
        yield page
        wait_for_late_errors(page)
        assert not errors, errors
    finally:
        browser.close()


MAKE = """([id, n, spec]) => {
    const s = document.createElement('select');
    s.id = id;
    s.className = 'form-select form-select-sm';
    s.style.cssText = 'position:fixed;left:20px;top:' + (140 + 40 * document.querySelectorAll('select[aria-label="Test menu"]').length) + 'px;width:260px;z-index:2000';
    s.setAttribute('aria-label', 'Test menu');
    const opts = spec || Array.from({length: n}, (_, i) => ({ text: 'option ' + i, value: 'v' + i }));
    for (const o of opts) {
        const el = new Option(o.text, o.value);
        if (o.disabled) { el.disabled = true; el.title = 'no, because'; }
        if (o.alt) el.dataset.alt = o.alt;
        (o.group ? (s.querySelector('optgroup[label="' + o.group + '"]') || s.appendChild(Object.assign(document.createElement('optgroup'), { label: o.group }))) : s).appendChild(el);
    }
    document.body.appendChild(s);
    window.__events = [];
    for (const t of ['input', 'change']) s.addEventListener(t, () => window.__events.push(t));
    return s.options.length;
}"""


def make(page, n=30, spec=None, sid="t1"):
    page.evaluate(MAKE, [sid, n, spec])
    return f"#{sid}"


def events(page):
    return page.evaluate("() => window.__events.slice()")


def focused(page, selector):
    return page.evaluate("(s) => document.activeElement === document.querySelector(s)", selector)


def texts(page):
    return page.eval_on_selector_all(ROWS, "(els) => els.map((e) => e.textContent.replace(/^\\u2713?/, ''))")


def values(page, select):
    return page.eval_on_selector(select, "(s) => [...s.options].map((o) => o.value)")


def wait_closed(page):
    page.wait_for_selector(PICKER, state="detached")


# ----------------------------------------------------------------------------------------------------------------- threshold

def test_ten_options_or_fewer_stay_native_and_eleven_open_the_picker(bare):
    ten = make(bare, 10, sid="ten")
    eleven = make(bare, 11, sid="eleven")
    # a native menu is not part of the page: the only thing to see is that no pop-over appears
    bare.click(ten)
    assert bare.locator(PICKER).count() == 0
    bare.keyboard.press("Escape")             # a native menu closes on it; nothing else happens
    bare.click(eleven)
    bare.wait_for_selector(PICKER)
    assert focused(bare, FIELD)


def test_a_multiple_select_and_an_opted_out_select_stay_native(bare):
    bare.evaluate(MAKE, ["multi", 30, None])
    bare.evaluate("() => { document.querySelector('#multi').multiple = true; document.querySelector('#multi').size = 3; }")
    bare.evaluate(MAKE, ["optout", 30, None])
    bare.evaluate("() => { const d = document.createElement('div'); d.dataset.azFilter = 'off'; document.body.appendChild(d); "
                  "d.appendChild(document.querySelector('#optout')); }")
    bare.click("#optout")
    bare.click("#multi")
    assert bare.locator(PICKER).count() == 0


# ----------------------------------------------------------------------------------------------------------------- the colour key

def test_it_opens_on_the_current_entry(page, server):
    n_columns = server[2]
    page.click(COLOR_KEY)
    page.wait_for_selector(PICKER)
    assert focused(page, FIELD)
    current = page.locator(f"{ROWS}[aria-selected='true']")
    assert current.count() == 1
    assert current.inner_text().strip().endswith("cell_type")
    assert current.locator(".az-menu-check").inner_text() == "✓"
    box = page.evaluate("""() => { const l = document.querySelector('.az-sf-list').getBoundingClientRect();
        const r = document.querySelector("[role=option][aria-selected=true]").getBoundingClientRect();
        return { inside: r.top >= l.top - 1 && r.bottom <= l.bottom + 1, rows: document.querySelectorAll('[role=option]').length }; }""")
    assert box["inside"]
    assert box["rows"] < 40, "a windowed list: far fewer rows than the %d options" % n_columns
    assert page.get_attribute(f"{PICKER} [role=option]", "aria-setsize") is not None


def test_landmark_filters_the_90_columns(page, server):
    page.click(COLOR_KEY)
    page.wait_for_selector(PICKER)
    page.keyboard.type("landmark")
    page.wait_for_function("() => document.querySelectorAll('[data-popover=select-filter] [role=option]').length === 6")
    assert sorted(t.strip() for t in texts(page)) == sorted(LANDMARKS)
    assert page.locator(f"{ROWS} mark").count() == 6
    assert page.inner_text(f"{PICKER} .az-sf-count") == "6 of %d" % (page.evaluate("(s) => document.querySelector(s).options.length", COLOR_KEY))
    page.fill(FIELD, "zzzz")
    page.wait_for_selector(f"{PICKER} .az-sf-empty:not([hidden])")
    assert page.inner_text(f"{PICKER} .az-sf-empty") == "No match"
    page.keyboard.press("Enter")
    assert page.locator(PICKER).count() == 1, "Enter with no row chooses nothing"


def test_a_choice_by_keyboard_runs_the_existing_change_path(page):
    before = page.evaluate("() => location.hash")
    page.evaluate("""(s) => { window.__ev = []; const e = document.querySelector(s);
        for (const t of ['input', 'change']) e.addEventListener(t, () => window.__ev.push(t)); }""", COLOR_KEY)
    page.click(COLOR_KEY)
    page.wait_for_selector(PICKER)
    page.keyboard.type("landmark_3")
    page.wait_for_function("() => document.querySelectorAll('[data-popover=select-filter] [role=option]').length === 1")
    page.keyboard.press("Enter")
    wait_closed(page)
    assert page.eval_on_selector(COLOR_KEY, "(s) => s.value") == "landmark_3"
    assert page.evaluate("() => window.__ev") == ["input", "change"]
    assert focused(page, COLOR_KEY)
    # the plot is redrawn with a numeric colour scale, and the link follows
    page.wait_for_function("""(tile) => { const gd = document.querySelector(tile + ' .js-plotly-plot');
        return gd && gd.data && gd.data.some((t) => t.marker && t.marker.colorscale && t.marker.showscale !== false); }""", arg=TILE, timeout=30_000)
    page.wait_for_function("(old) => location.hash !== old", arg=before, timeout=30_000)


def test_a_choice_by_click_and_the_arrow_keys(page):
    page.click(COLOR_KEY)
    page.wait_for_selector(PICKER)
    page.keyboard.type("landmark")
    page.wait_for_function("() => document.querySelectorAll('[data-popover=select-filter] [role=option]').length === 6")
    assert page.get_attribute(f"{ROWS}:nth-child(1)", "class").count("az-sf-active") == 1
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowUp")
    active = page.eval_on_selector(FIELD, "(f) => document.getElementById(f.getAttribute('aria-activedescendant')).textContent")
    assert active.strip().endswith("landmark_1")
    page.click(f"{ROWS} >> text=landmark_4")
    wait_closed(page)
    assert page.eval_on_selector(COLOR_KEY, "(s) => s.value") == "landmark_4"


def test_escape_tab_and_an_outside_click_close_without_a_change(page):
    for how in ("Escape", "Tab", "outside"):
        page.click(COLOR_KEY)
        page.wait_for_selector(PICKER)
        page.keyboard.type("landmark")
        if how == "outside":
            page.mouse.click(5, 5)
        else:
            page.keyboard.press(how)
        wait_closed(page)
        assert page.eval_on_selector(COLOR_KEY, "(s) => s.value") == "cell_type", how
        if how in ("Escape",):
            assert focused(page, COLOR_KEY), how
        if how == "Tab":
            assert page.evaluate("() => document.activeElement !== document.body"), "the browser tabbed on from the select"


def test_a_key_on_the_focused_select_opens_it_with_the_character(page):
    page.focus(COLOR_KEY)
    page.keyboard.type("l")
    page.wait_for_selector(PICKER)
    assert page.input_value(FIELD) == "l"
    assert focused(page, FIELD)


def test_choosing_the_current_entry_dispatches_nothing(bare):
    sel = make(bare, 30)
    bare.click(sel)
    bare.wait_for_selector(PICKER)
    bare.keyboard.press("Enter")                       # the first entry is the selected one
    wait_closed(bare)
    assert events(bare) == []
    assert focused(bare, sel)


def test_select_option_still_works_and_opens_nothing(page):
    page.select_option(COLOR_KEY, "landmark_2")
    assert page.eval_on_selector(COLOR_KEY, "(s) => s.value") == "landmark_2"
    assert page.locator(PICKER).count() == 0


# ----------------------------------------------------------------------------------------------------------------- built selects

def test_disabled_entries_headings_and_a_hit_by_the_second_name(bare):
    spec = [{"text": "plain", "value": "p"}] \
        + [{"text": f"apple {i}", "value": f"a{i}", "group": "Fruit"} for i in range(6)] \
        + [{"text": "pear", "value": "pe", "group": "Fruit", "disabled": True}] \
        + [{"text": f"leek {i}", "value": f"l{i}", "group": "Veg"} for i in range(5)] \
        + [{"text": "zzz", "value": "z", "alt": "second name"}]
    sel = make(bare, spec=spec)
    bare.click(sel)
    bare.wait_for_selector(PICKER)
    assert bare.locator(f"{PICKER} .az-sf-heading").count() == 2
    assert bare.get_attribute(f"{ROWS}[aria-disabled='true']", "title") == "no, because"
    bare.click(f"{ROWS}[aria-disabled='true']", force=True)
    assert bare.locator(PICKER).count() == 1 and events(bare) == [], "a disabled row cannot be chosen and the picker stays"
    bare.fill(FIELD, "leek")
    bare.wait_for_function("() => document.querySelectorAll('[data-popover=select-filter] .az-sf-heading').length === 1")
    bare.fill(FIELD, "second")
    bare.wait_for_function("() => document.querySelectorAll('[data-popover=select-filter] [role=option]').length === 1")
    assert bare.locator(f"{ROWS} .az-sf-alt").inner_text() == "second name"
    bare.fill(FIELD, "")
    bare.wait_for_function("() => document.querySelectorAll('[data-popover=select-filter] [role=option]').length > 5")
    for _ in range(8):
        bare.keyboard.press("ArrowDown")
    bare.keyboard.press("Enter")
    wait_closed(bare)
    assert events(bare) == ["input", "change"]


def test_arrow_down_steps_over_a_disabled_entry(bare):
    spec = [{"text": f"o{i}", "value": f"v{i}", "disabled": i == 1} for i in range(14)]
    sel = make(bare, spec=spec)
    bare.click(sel)
    bare.wait_for_selector(PICKER)
    bare.keyboard.press("ArrowDown")
    bare.keyboard.press("Enter")
    wait_closed(bare)
    assert bare.eval_on_selector(sel, "(s) => s.value") == "v2"


def test_a_disabled_or_inert_select_never_opens_and_one_disabled_while_open_closes(bare):
    sel = make(bare, 30)
    bare.evaluate("(s) => { document.querySelector(s).disabled = true; }", sel)
    bare.click(sel, force=True)
    bare.evaluate("(s) => { const e = document.querySelector(s); e.disabled = false; e.inert = true; }", sel)
    bare.click(sel, force=True)
    assert bare.locator(PICKER).count() == 0
    bare.evaluate("(s) => { document.querySelector(s).inert = false; }", sel)
    bare.click(sel)
    bare.wait_for_selector(PICKER)
    bare.evaluate("(s) => { document.querySelector(s).disabled = true; }", sel)
    wait_closed(bare)
    assert events(bare) == []


def test_a_refill_while_open_is_followed(bare):
    sel = make(bare, 30)
    bare.click(sel)
    bare.wait_for_selector(PICKER)
    bare.keyboard.type("fresh")
    bare.wait_for_selector(f"{PICKER} .az-sf-empty:not([hidden])")
    bare.evaluate("""(s) => { const e = document.querySelector(s); e.replaceChildren();
        for (let i = 0; i < 20; i++) e.appendChild(new Option('fresh ' + i, 'f' + i)); }""", sel)
    bare.wait_for_function("() => document.querySelector('[data-popover=select-filter] .az-sf-count').textContent === '20 of 20'")
    assert bare.input_value(FIELD) == "fresh", "the typed text is kept"
    bare.keyboard.press("Enter")
    wait_closed(bare)
    assert bare.eval_on_selector(sel, "(s) => s.value") == "f0"


def test_a_second_press_on_the_select_closes_the_picker(bare):
    sel = make(bare, 30)
    bare.click(sel)
    bare.wait_for_selector(PICKER)
    bare.click(sel)
    wait_closed(bare)
    assert focused(bare, sel)


# ----------------------------------------------------------------------------------------------------------------- performance

def test_5000_options_draw_a_bounded_window(bare):
    sel = make(bare, 5000)
    bare.evaluate("(s) => { const e = document.querySelector(s); e.selectedIndex = 2500; }", sel)
    count = "() => document.querySelectorAll('[data-popover=select-filter] [role=option]').length"
    bare.click(sel)
    bare.wait_for_selector(PICKER)
    first = bare.evaluate(count)
    assert 0 < first <= 30, first
    inside = bare.evaluate("""() => { const l = document.querySelector('.az-sf-list').getBoundingClientRect();
        const r = document.querySelector('[role=option][aria-selected=true]').getBoundingClientRect();
        return r.top >= l.top - 1 && r.bottom <= l.bottom + 1; }""")
    assert inside, "the selected row is drawn and in view"
    bare.keyboard.type("1")                  # still matches thousands
    bare.wait_for_function("() => document.querySelector('[data-popover=select-filter] .az-sf-count').textContent.endsWith('of 5000')")
    assert 0 < bare.evaluate(count) <= 30
    bare.evaluate("() => { const l = document.querySelector('.az-sf-list'); l.scrollTop = l.scrollHeight; }")
    bare.wait_for_function("""() => { const rows = [...document.querySelectorAll('[data-popover=select-filter] [role=option]')];
        const n = Number(document.querySelector('[data-popover=select-filter] .az-sf-count').textContent.split(' ')[0]);
        return rows.length > 0 && Number(rows[rows.length - 1].getAttribute('aria-posinset')) === n; }""")
    assert 0 < bare.evaluate(count) <= 30


# The list's times beside the browser's own work on the same 5,000 options, taken in turn, the fastest of each: a slow machine slows both.
# `own` is a refill of the open list (read, filter, draw): most of the time to open is the browser laying the select out again.
TIMED = """async (sel) => {
    const select = document.querySelector(sel), best = {};
    const box = (e) => e.getBoundingClientRect();
    const time = async (name, work) => {
        const t0 = performance.now();
        await work();
        best[name] = Math.min(best[name] ?? Infinity, performance.now() - t0);
    };
    const press = () => select.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true, button: 0 }));
    const list = () => document.querySelector('.az-sf-list');
    const copy = () => { const c = select.cloneNode(true); document.body.appendChild(c); box(c); c.remove(); };
    const read = () => [...select.children].map((o) => ({ value: o.value, text: o.label || o.text, lower: (o.label || o.text).toLowerCase(),
        alt: o.dataset.alt || '', title: o.title, disabled: o.disabled, hidden: o.hidden }));
    for (let i = 0; i < 12; i++) {
        await time('open', () => { press(); box(list()); });
        document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
        box(select);
        await time('copy', copy);
    }
    press();
    const field = document.querySelector('.az-sf-field');
    for (let i = 0; i < 30; i++) {
        await time('step', () => { field.value = i % 2 ? 'o' : 'op'; field.dispatchEvent(new Event('input', { bubbles: true })); box(list()); });
        await time('read', read);
        let drawn = false;
        const seen = new MutationObserver(() => { drawn = true; });
        seen.observe(document.querySelector('.az-sf-spacer'), { childList: true });
        await time('own', async () => { select.options[0].setAttribute('label', 'option 0'); await null; box(list()); });
        await null;
        seen.disconnect();
        if (!drawn) throw new Error('the open list was not filled again');
    }
    return best;
}"""


def test_open_and_a_filter_step_are_within_the_loose_bound(bare):
    sel = make(bare, 5000)
    bare.evaluate("(s) => { document.querySelector(s).selectedIndex = 2500; }", sel)
    ms = bare.evaluate(TIMED, sel)
    got = {"open": ms["open"] / ms["copy"], "step": ms["step"] / ms["read"], "own": ms["own"] / ms["read"]}
    print("select-filter, 5,000 options:", ", ".join(f"{k} {v:.2f}" for k, v in got.items()), "of the browser's own;", ", ".join(f"{k} {v:.1f} ms" for k, v in ms.items()))
    assert max(ms["open"], ms["step"], ms["own"]) < 150, ms      # what slows the browser's own work too, a style for example, no share shows
    if BROWSER != "chromium":        # its clock counts whole milliseconds: too coarse for a share
        return
    # chosen between the list as it is (at most 1.08, 0.68, 1.74, also on a busy machine) and one twice as slow (at least 2.03, 0.87, 2.56)
    assert got["open"] < 1.6, (got, ms)
    assert got["step"] < 0.85, (got, ms)
    assert got["own"] < 2.15, (got, ms)


# ----------------------------------------------------------------------------------------------------------------- where it sits

def test_a_select_inside_an_open_popover_opens_beside_it_and_a_choice_leaves_it_open(bare):
    sel = make(bare, 30)
    bare.evaluate("""async (s) => {
        const { createPopover } = await import('/static/js/ui/popover.js');
        const anchor = document.createElement('button');
        anchor.id = 'outer-anchor';
        anchor.textContent = 'outer';
        anchor.style.cssText = 'position:fixed;left:400px;top:100px';
        document.body.appendChild(anchor);
        const pop = createPopover({ anchor, name: 'outer', title: 'Outer', render: (body) => {
            const sel = document.querySelector(s);
            sel.style.cssText = 'position:static;width:200px';
            body.appendChild(sel);
        } });
        pop.open();
    }""", sel)
    bare.wait_for_selector("[data-popover='outer']")
    bare.click(sel)
    bare.wait_for_selector(PICKER)
    bare.keyboard.press("ArrowDown")
    bare.keyboard.press("Enter")
    wait_closed(bare)
    assert bare.locator("[data-popover='outer']").count() == 1
    assert events(bare) == ["input", "change"]


def test_a_select_in_a_modal_opens_its_picker_inside_the_modal(bare):
    sel = make(bare, 30)
    bare.evaluate("""(s) => { const m = document.createElement('div'); m.className = 'modal show'; m.style.display = 'block'; m.id = 'm';
        m.appendChild(document.querySelector(s)); document.body.appendChild(m); }""", sel)
    bare.click(sel)
    bare.wait_for_selector("#m [data-popover='select-filter']")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_open_select_keeps_its_chevron_in_both_themes(bare, theme):
    sel = make(bare, 30)
    bare.evaluate("(t) => document.documentElement.setAttribute('data-theme', t)", theme)
    read = "(s) => { const c = getComputedStyle(document.querySelector(s)); return { image: c.backgroundImage, repeat: c.backgroundRepeat }; }"
    before = bare.evaluate(read, sel)
    assert before["image"].startswith("url("), before
    bare.click(sel)
    bare.wait_for_selector(PICKER)
    bare.wait_for_function("(s) => document.querySelector(s).classList.contains('az-popover-anchor-open')", arg=sel)
    during = bare.evaluate(read, sel)
    assert during["image"] == before["image"], "the chevron stays while the picker is open"
    assert during["repeat"] == "no-repeat", during


def test_the_columns_of_a_plain_array_are_in_numeric_order_and_the_picker_opens_on_the_selected_one(page):
    key = f'{TILE} .axis-key-select[data-axis="x"]'
    col = f'{TILE} .axis-column-select[data-axis="x"]'
    page.select_option(f'{TILE} .axis-type-select[data-axis="x"]', "obsm")
    page.wait_for_function("(s) => [...document.querySelector(s).options].some((o) => o.value === 'X_wide')", arg=key, timeout=15_000)
    page.select_option(key, "X_wide")
    page.wait_for_function("(s) => document.querySelector(s).options.length === 41", arg=col, timeout=15_000)
    assert values(page, col) == [str(i) for i in range(41)]
    page.select_option(col, "17")
    page.click(col)
    page.wait_for_selector(PICKER)
    current = page.locator(f"{ROWS}[aria-selected='true']")
    assert current.count() == 1 and current.inner_text().strip().endswith("17")
    page.keyboard.press("Escape")
    wait_closed(page)
    assert page.eval_on_selector(col, "(s) => s.value") == "17"

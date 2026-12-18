"""The colour-entries tag's pop-over and the choice past 64 categories, in a real browser, in the regular and the large path
(design-many-colour-categories A2.3 step F).

The shared store of ``many_colours_store``; the large path is the same server settings with ``ui.defaults.large_plot_points: 100``.

- the pop-over lists each combined entry with its blend's chip and its members, each with the stored colour, label and cells;
- ``other`` lists its members, and a choice of ``similar`` that cannot be drawn says why (``plain`` has no stored colours);
- Similar colors, Other and Repeat colors switch the picture, each choice one Undo step, from the pop-over and from Plot Options;
- the choice is stored, and a link carries it;
- a column of 64 categories or fewer shows neither the pop-over nor the select.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
Set ANNZARRO_SHOTS=<dir> to save PNGs of the open pop-over.
"""
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import urllib.request

import pytest

from annzarro.tests import many_colours_store as store_module

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

COLUMNS = store_module.COLUMNS
SHOTS = os.environ.get("ANNZARRO_SHOTS")
PID = "cell-plot-M"


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module", params=["regular", "large"])
def server(request, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("colours")
    _client, path = store_module.build(tmp, genes=True)
    store_module.clear()
    home = tmp_path_factory.mktemp("home")
    cfg = home / "c.yaml"
    cfg.write_text("ui:\n  defaults:\n    large_plot_points: 100\n    three_d_max_points: 0\n" if request.param == "large" else "ui: {}\n")
    exe = shutil.which("annzarro", path=os.path.dirname(sys.executable)) or shutil.which("annzarro")
    if not exe:
        (pytest.fail if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1" else pytest.skip)("annzarro console script not found")
    port = _free_port()
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1")
    proc = subprocess.Popen([exe, "start", "--config", str(cfg), "--host", "127.0.0.1", "--port", str(port),
                             "--data-dir", str(tmp / "data"), "--no-browser", "--auth-disabled"],
                            env=env, cwd=home, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    for _ in range(300):
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            break
        except OSError:
            try:
                proc.wait(0.1)
                pytest.fail("server exited")
            except subprocess.TimeoutExpired:
                pass
    else:
        proc.kill()
        pytest.fail("server did not start")
    yield root, path, request.param
    proc.terminate()
    proc.wait(10)


def _view(column, past=None):
    cfg = {"id": PID, "title": "colours", "z": None,
           "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
           "color": {"type": "obs", "key": column, "column": ""}}
    if past:
        cfg["colorsPast"] = past
    return {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PID, "controlsVisible": True}],
                               "controlState": {PID: True}, "panelConfigs": {PID: cfg}}}


def _url(root, path, view):
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={path}#view={enc}"


# the plot drew every cell, nothing is loading, and the colour-entries tag is (or is not) in the strip
SETTLED = """([wantTag, text]) => {
  const tile = document.querySelector('.tile[data-tile-id="cell-plot-M"]');
  const g = tile && tile.querySelector('.js-plotly-plot');
  if (!g || !g.data || !g.data.length) return false;
  if ([...document.querySelectorAll('.loading-overlay, .spinner-border')].some(e => e.offsetParent !== null)) return false;
  const tag = tile.querySelector('.plot-status .ps-tag[data-tag="colour-entries"]');
  if (!wantTag) return !tag;
  return !!tag && (!text || tag.textContent.trim() === text);
}"""

STATE = """() => {
  const tile = document.querySelector('.tile[data-tile-id="cell-plot-M"]');
  const g = tile.querySelector('.js-plotly-plot');
  const groups = new Map();
  for (const t of g.data) if (t.legendgroup && t.legendgroup.startsWith('az-colour-')) groups.set(t.legendgroup, t.marker && t.marker.color);
  const tag = tile.querySelector('.plot-status .ps-tag[data-tag="colour-entries"]');
  const undo = document.querySelector('#plot-undo-cell-plot-M');
  return { groups: [...groups.keys()], tag: tag ? tag.textContent.trim() : null,
    config: window.PanelManager.getPanel('cell-plot-M').getConfig().colorsPast ?? null,
    undo: undo ? { disabled: undo.disabled, title: undo.title } : null, hash: location.hash };
}"""

POP = """() => {
  const pop = document.querySelector('.tile[data-tile-id="cell-plot-M"] .plot-status .ps-pop[data-pop="colour-entries"]');
  if (!pop || pop.hidden) return null;
  const rgb = (el) => getComputedStyle(el).backgroundColor;
  const entries = [...pop.querySelectorAll('.ps-entry')].map(e => ({ kind: e.dataset.kind, colour: rgb(e.querySelector('.ps-entry-head .ps-chip-dot')),
    members: [...e.querySelectorAll('.ps-members li:not(.ps-member-more)')].map(li => ({ label: li.querySelector('.ps-member-name').textContent,
      colour: rgb(li.querySelector('.ps-chip-dot')), none: li.querySelector('.ps-chip-dot').classList.contains('ps-chip-dot--none'),
      cells: li.querySelector('.ps-member-cells') ? li.querySelector('.ps-member-cells').textContent : null })) }));
  const list = pop.querySelector('.ps-entries');
  return { text: pop.querySelector('.ps-pop-text').textContent, kinds: [...pop.querySelectorAll('.ps-kinds li')].map(l => l.textContent), entries,
    choices: [...pop.querySelectorAll('.ps-choice')].map(b => ({ action: b.dataset.psAction, text: b.textContent, pressed: b.getAttribute('aria-pressed') })),
    scrolls: list ? list.scrollHeight > list.clientHeight : false, listHeight: list ? list.clientHeight : 0 };
}"""


def _rgb(hexcolour):
    h = hexcolour.lstrip("#")
    return "rgb(%d, %d, %d)" % tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _label(column, rank):
    return f"{column}-{COLUMNS[column]['code_of_rank'][rank]:03d}"


def _open(page, server, column, past=None, tag="any"):
    root, path, _mode = server
    page.goto(_url(root, path, _view(column, past)))
    if past:
        # a link that differs from the page on screen only in its view (a hash change) is applied after the goto returns, and the plot
        # on screen can already show the tag asked for: wait for the plot that was drawn for the choice asked for
        try:
            page.wait_for_function("""(want) => { const s = document.getElementById('category-palette-cell-plot-M');
                return !!(s && s._colourEntries && s._colourEntries.requested === want); }""", arg=past, timeout=90000)
        except playwright.TimeoutError as error:
            raise AssertionError(f"no plot was drawn for the choice {past!r}\n" + _why_not_settled(page, tag)) from error
    settle(page, tag)


def settle(page, tag="any"):
    """Wait for the plot with its tag: ``tag`` is the tag text, True for any, False for none."""
    want = tag is not False
    try:
        page.wait_for_function(SETTLED, arg=[want, tag if isinstance(tag, str) else None], timeout=90000)
    except playwright.TimeoutError as error:
        raise AssertionError(_why_not_settled(page, tag)) from error


WATCH = """() => {
  const tile = document.querySelector('.tile[data-tile-id="cell-plot-M"]');
  const g = tile && tile.querySelector('.js-plotly-plot');
  const tag = tile && tile.querySelector('.plot-status .ps-tag[data-tag="colour-entries"]');
  return { tile: !!tile, traces: g && g.data ? g.data.length : null, large: !!(g && g.__isLarge), tag: tag ? tag.textContent.trim() : null,
    tags: tile ? [...tile.querySelectorAll('.plot-status .ps-tag')].map(t => t.textContent.trim()) : null,
    loading: [...document.querySelectorAll('.loading-overlay, .spinner-border')].filter(e => e.offsetParent !== null).map(e => e.className),
    dialogs: [...document.querySelectorAll('dialog[open], .modal.show')].map(e => (e.id || e.className) + ': ' + e.textContent.trim().slice(0, 160)),
    canvases: [...document.querySelectorAll('canvas')].map(c => { try { const gl = c.getContext('webgl2') || c.getContext('webgl'); return gl ? (gl.isContextLost() ? 'lost' : 'live') : 'none'; } catch (e) { return 'error'; } }),
    glLost: window.__glLost || 0, errors: window.__errors || [], timeline: window.__timeline || [], writes: window.__writes || [] };
}"""

# the choice the link carried when the page opened, and the one in the address now (null: none)
LINK_CHOICE = """async () => {
  const D = await import('/static/js/utils/deeplink.js');
  const choice = async (hash) => {
    const payload = new URLSearchParams((hash || '').replace(/^#/, '')).get('view');
    if (!payload) return 'no view';
    try { const view = await D.decodeViewPayload(payload); return Object.values((view.layout || {}).panelConfigs || {}).map(c => c.colorsPast ?? null); }
    catch (e) { return 'unreadable: ' + e.message; }
  };
  return { atOpen: await choice(window.__bootHash), now: await choice(location.hash) };
}"""

WATCH_INIT = """() => {
  window.__glLost = 0; window.__errors = [];
  window.addEventListener('webglcontextlost', () => { window.__glLost++; }, true);
  window.addEventListener('error', (e) => window.__errors.push(String(e.message)));
  window.addEventListener('unhandledrejection', (e) => window.__errors.push('rejection: ' + String(e.reason && e.reason.message || e.reason)));
  // every write of the address, with the colour choice it carries (null: none), for the test that takes a link from it
  window.__writes = [];
  for (const m of ['pushState', 'replaceState']) {
    const was = history[m].bind(history);
    history[m] = (state, title, url) => {
      const at = (performance.now() | 0) + ' ' + m;
      const payload = new URLSearchParams(String(url).split('#')[1] || '').get('view');
      const result = was(state, title, url);
      const length = history.length;
      if (!payload) window.__writes.push(at + ' no view, entries ' + length);
      else import('/static/js/utils/deeplink.js').then((D) => D.decodeViewPayload(payload))
        .then((v) => window.__writes.push(at + ' ' + JSON.stringify(Object.values((v.layout || {}).panelConfigs || {}).map(c => c.colorsPast ?? null)) + ', entries ' + length),
              (e) => window.__writes.push(at + ' unreadable, entries ' + length));
      return result;
    };
  }
  // when the colour choice, the tag and the address changed, from the first script on: where a choice in the link got lost
  window.__bootHash = location.hash; window.__timeline = [];
  let last = '';
  const look = () => {
    const panel = window.PanelManager && window.PanelManager.getPanel && window.PanelManager.getPanel('cell-plot-M');
    const config = panel && panel.getConfig ? panel.getConfig() : null;
    const tag = document.querySelector('.tile[data-tile-id="cell-plot-M"] .plot-status .ps-tag[data-tag="colour-entries"]');
    const now = JSON.stringify([config ? (config.colorsPast ?? null) : 'no panel', tag ? tag.textContent.trim() : null, location.hash.length]);
    if (now !== last) { last = now; window.__timeline.push((performance.now() | 0) + ' ' + now); }
    if (window.__timeline.length < 60) requestAnimationFrame(look);
  };
  requestAnimationFrame(look);
}"""


def watch(page):
    """What a page that does not settle will have to tell: its console, its failed requests, a lost WebGL context."""
    page._seen = {"console": [], "failed": []}
    page.add_init_script("(" + WATCH_INIT + ")()")
    page.on("console", lambda m: page._seen["console"].append(f"{m.type}: {m.text[:200]}") if m.type in ("error", "warning", "info") else None)
    page.on("pageerror", lambda e: page._seen["console"].append(f"pageerror: {str(e)[:200]}"))
    page.on("requestfailed", lambda r: page._seen["failed"].append(f"{r.method} {r.url[:120]} {r.failure}"))
    page.on("response", lambda r: page._seen["failed"].append(f"{r.status} {r.url[:120]}") if r.status >= 400 else None)
    return page


ADDRESS_CARRIES = """async (want) => {
  const D = await import('/static/js/utils/deeplink.js');
  const payload = new URLSearchParams(location.hash.replace(/^#/, '')).get('view');
  if (!payload) return false;
  try { const view = await D.decodeViewPayload(payload); return Object.values((view.layout || {}).panelConfigs || {}).some(c => c.colorsPast === want); }
  catch (e) { return false; }
}"""


def address_carries(page, choice):
    """Wait until the address decodes to a view that holds the choice: the link a page hands over is what its address says."""
    try:
        page.wait_for_function(ADDRESS_CARRIES, arg=choice, timeout=60000)
    except playwright.TimeoutError as error:
        raise AssertionError(f"the address never carried colorsPast={choice!r}\n" + _why_not_settled(page, choice)) from error


def _why_not_settled(page, tag):
    try:
        state = page.evaluate(STATE)
        state["groups"] = state["groups"][:4]
        state["hash"] = len(state["hash"] or "")
        seen = page.evaluate(WATCH)
        seen["link"] = page.evaluate(LINK_CHOICE)
    except Exception as error:   # the page is gone or stuck: say so
        state, seen = None, f"not readable: {error}"
    return (f"the plot did not settle with {tag!r} in 90 s\nstate: {state}\npage: {seen}\n"
            f"console: {getattr(page, '_seen', {}).get('console', [])[-25:]}\nrequests: {getattr(page, '_seen', {}).get('failed', [])[-12:]}")


def _open_pop(page):
    page.click('.tile[data-tile-id="cell-plot-M"] .plot-status .ps-tag[data-tag="colour-entries"]')
    page.wait_for_function("() => { const p = document.querySelector('.ps-pop[data-pop=\"colour-entries\"]'); return !!p && !p.hidden; }")
    return page.evaluate(POP)


def _shot(page, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        page.screenshot(path=os.path.join(SHOTS, f"{name}.png"))


def _run(server, check, viewport=None):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            _new = browser.new_page
            browser.new_page = lambda *a, **k: watch(_new(*a, **k))
            page = browser.new_page(viewport=viewport or {"width": 1500, "height": 1000})
            check(page)
        finally:
            browser.close()


def test_the_pop_over_lists_each_blend_with_its_members_and_their_stored_colours(server):
    stored = {_label("l3", r): c for r, c in enumerate(COLUMNS["l3"]["colours"])}

    def check(page):
        _open(page, server, "l3", tag="Colors combined: 79 categories in 64")
        pop = _open_pop(page)
        _shot(page, f"pop-l3-{server[2]}")
        assert pop["text"].startswith("79 categories are drawn in 64 colors"), pop["text"]
        assert sum(int(k.split()[0]) for k in pop["kinds"]) == 79, pop["kinds"]
        assert [c["text"] for c in pop["choices"]] == ["Similar colors", "Other", "Repeat colors"]
        assert [c["pressed"] for c in pop["choices"]] == ["true", "false", "false"]
        assert pop["entries"], "79 categories in 64 entries: some entries are combined"
        assert any(e["kind"] == "blend" for e in pop["entries"])
        for e in pop["entries"]:
            assert len(e["members"]) > 1
            for m in e["members"]:
                assert m["colour"] == _rgb(stored[m["label"]]), (m, stored[m["label"]])    # the member's own stored colour
                assert m["cells"] and int(m["cells"].replace(",", "")) > 0
        pair = [e for e in pop["entries"] if _label("l3", 3) in [m["label"] for m in e["members"]]]
        assert len(pair) == 1 and _label("l3", 10) in [m["label"] for m in pair[0]["members"]]
        assert pair[0]["kind"] == "identical" and pair[0]["colour"] == _rgb(COLUMNS["l3"]["colours"][3])
        # each member of a blend is listed once, over all the entries
        names = [m["label"] for e in pop["entries"] for m in e["members"]]
        assert len(names) == len(set(names))

    _run(server, check)


def test_447_categories_are_listed_in_a_compact_scrolling_pop_over(server):
    def check(page):
        _open(page, server, "sub", tag=True)
        pop = _open_pop(page)
        _shot(page, f"pop-sub-{server[2]}")
        listed = sum(len(e["members"]) for e in pop["entries"])
        assert listed >= 300, listed                      # 447 categories in 64 entries: most are in combined entries
        assert pop["scrolls"] and pop["listHeight"] <= 260, pop["listHeight"]
        box = page.locator('.ps-pop[data-pop="colour-entries"]').bounding_box()
        assert box["height"] < 700, box

    _run(server, check)


def test_other_lists_its_members_and_a_choice_that_cannot_be_drawn_says_why(server):
    def check(page):
        _open(page, server, "plain", tag="Other: 7 categories")
        pop = _open_pop(page)
        _shot(page, f"pop-plain-{server[2]}")
        assert pop["text"].startswith("70 categories are drawn in 64 colors")
        assert len(pop["entries"]) == 1 and pop["entries"][0]["kind"] == "other" and len(pop["entries"][0]["members"]) == 7
        assert all(m["none"] for m in pop["entries"][0]["members"]), "no stored colours: no member colour to show"
        assert [c["pressed"] for c in pop["choices"]] == ["false", "true", "false"], "no stored colors: the default asked for is other"
        # a link that asks for similar colours on a column without stored colours: other, and the pop-over says why
        _open(page, server, "plain", past="similar", tag="Other: 7 categories")
        pop = _open_pop(page)
        assert "no usable colors for this column" in pop["text"], pop["text"]
        assert pop["choices"][0]["pressed"] == "true"

    _run(server, check)


def _pressed(page):
    return [c["action"].split(":")[1] for c in page.evaluate(POP)["choices"] if c["pressed"] == "true"]


def test_the_choice_switches_the_picture_one_undo_step_each(server):
    def check(page):
        _open(page, server, "l3", tag="Colors combined: 79 categories in 64")
        s = page.evaluate(STATE)
        assert s["undo"]["disabled"] and s["config"] is None
        assert all(g.startswith("az-colour-entry-") for g in s["groups"])
        for choice, tag, group in (("other", "Other: 16 categories", "az-colour-other"), ("repeat", "Colors repeat: 79 categories in 64 colors", "az-colour-group-")):
            _open_pop(page)
            page.click(f'.ps-pop[data-pop="colour-entries"] .ps-choice[data-ps-action="colours-past:{choice}"]')
            settle(page, tag)
            s = page.evaluate(STATE)
            assert s["config"] == choice and s["undo"]["title"] == "Undo: colors past 64", s
            assert any(g.startswith(group) for g in s["groups"]), (choice, s["groups"])
            assert len(s["groups"]) <= 64
            assert _open_pop(page) and _pressed(page) == [choice]
            _shot(page, f"choice-{choice}-{server[2]}")
            page.keyboard.press("Escape")
            # one step: Undo goes back to the picture before it, and there is nothing more to undo
            page.click("#plot-undo-cell-plot-M")
            settle(page, "Colors combined: 79 categories in 64")
            s = page.evaluate(STATE)
            assert s["config"] is None and s["undo"]["disabled"], s
            assert all(g.startswith("az-colour-entry-") for g in s["groups"])

    _run(server, check)


def test_plot_options_has_the_same_choice_only_for_a_column_past_64(server):
    def check(page):
        _open(page, server, "l3", tag=True)
        page.click("#aesthetics-menu-btn-cell-plot-M")
        page.wait_for_selector("[data-popover='plot-options']")
        page.evaluate("() => document.querySelectorAll(\"[data-popover='plot-options'] details\").forEach((d) => { d.open = true; })")
        select = page.locator("#colors-past-cell-plot-M")
        assert select.is_visible()
        assert select.input_value() == "similar", "the default is shown"
        select.scroll_into_view_if_needed()
        _shot(page, f"options-{server[2]}")
        select.select_option("other")
        settle(page, "Other: 16 categories")
        s = page.evaluate(STATE)
        assert s["config"] == "other" and "az-colour-other" in s["groups"]
        page.keyboard.press("Escape")
        page.click("#plot-undo-cell-plot-M")
        settle(page, "Colors combined: 79 categories in 64")
        assert page.evaluate(STATE)["config"] is None
        # a column of 5 categories: nothing is combined, so the select is not offered
        _open(page, server, "few", tag=False)
        page.click("#aesthetics-menu-btn-cell-plot-M")
        page.wait_for_selector("[data-popover='plot-options']")
        assert page.locator("#colors-past-cell-plot-M").count() == 0 or not page.locator("#colors-past-cell-plot-M").is_visible()

    _run(server, check)


def test_the_choice_is_stored_and_a_link_carries_it(server):
    root, path, _mode = server

    def check(page):
        _open(page, server, "l3", tag=True)
        entries = page.evaluate("() => history.length")
        _open_pop(page)
        page.click('.ps-pop[data-pop="colour-entries"] .ps-choice[data-ps-action="colours-past:repeat"]')
        settle(page, "Colors repeat: 79 categories in 64 colors")
        # the address records the settled change as an entry (the view is in the link), and the link is the address once it says so
        page.wait_for_function("(n) => history.length > n", arg=entries, timeout=30000)
        address_carries(page, "repeat")
        # the address write that carried it is in the log (the log decodes each write a moment after it is made); whether it pushed
        # an entry or rewrote the one the action before had pushed is the history policy's (utils/url-history.js), not this test's
        page.wait_for_function("() => window.__writes.some(w => w.includes('[\"repeat\"]'))", timeout=30000)
        link = page.url
        page2 = page.context.browser.new_page(viewport={"width": 1500, "height": 1000})
        page2.goto(link)
        settle(page2, "Colors repeat: 79 categories in 64 colors")
        s = page2.evaluate(STATE)
        assert s["config"] == "repeat" and all(g.startswith("az-colour-group-") for g in s["groups"]), s
        assert _open_pop(page2) and _pressed(page2) == ["repeat"]

    _run(server, check)


def test_a_few_categories_have_no_pop_over(server):
    def check(page):
        _open(page, server, "few", tag=False)
        assert page.evaluate(STATE)["tag"] is None

    _run(server, check)


def test_the_palette_menu_says_how_the_categories_are_drawn(server):
    def check(page):
        _open(page, server, "l3", tag=True)
        page.click("#category-palette-button-cell-plot-M")
        note = page.locator("[data-popover='palette-cell-plot-M'] .az-strip-picker__note, .az-strip-picker__note")
        note.first.wait_for(state="visible")
        assert note.first.text_content() == "79 categories are drawn in 64 blended colors. More than 64 categories in Plot Options changes this."
        _shot(page, f"palette-{server[2]}")
        page.keyboard.press("Escape")
        _open(page, server, "plain", tag=True)
        page.click("#category-palette-button-cell-plot-M")
        page.locator(".az-strip-picker__note").first.wait_for(state="visible")
        assert page.locator(".az-strip-picker__note").first.text_content().startswith("7 categories are drawn together as other.")
        page.keyboard.press("Escape")
        _open(page, server, "few", tag=False)
        page.click("#category-palette-button-cell-plot-M")
        page.wait_for_selector(".az-strip-picker__list")
        assert page.locator(".az-strip-picker__note").count() == 0

    _run(server, check)


def test_a_gene_plot_has_the_pop_over_and_the_choice_too(server):
    root, path, _mode = server
    pid = "gene-plot-G"
    cfg = {"id": pid, "title": "colours", "z": None,
           "x": {"type": "varm", "key": "X_gene", "column": "0"}, "y": {"type": "varm", "key": "X_gene", "column": "1"},
           "color": {"type": "var", "key": "l3", "column": ""}}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": pid, "controlsVisible": True}],
                               "controlState": {pid: True}, "panelConfigs": {pid: cfg}}}
    sel = f'.tile[data-tile-id="{pid}"]'

    def tag(page, text):
        page.wait_for_function("""([sel, text]) => { const t = document.querySelector(sel + ' .plot-status .ps-tag[data-tag="colour-entries"]');
            return !!t && t.textContent.trim() === text && ![...document.querySelectorAll('.loading-overlay, .spinner-border')].some(e => e.offsetParent !== null); }""",
                               arg=[sel, text], timeout=90000)

    def check(page):
        page.goto(_url(root, path, view))
        tag(page, "Colors combined: 79 categories in 64")
        page.click(f'{sel} .plot-status .ps-tag[data-tag="colour-entries"]')
        page.wait_for_selector(f'{sel} .ps-pop[data-pop="colour-entries"] .ps-entry')
        assert page.locator(f'{sel} .ps-pop[data-pop="colour-entries"] .ps-choice[aria-pressed="true"]').text_content() == "Similar colors"
        _shot(page, f"pop-gene-{server[2]}")
        page.click(f'{sel} .ps-pop[data-pop="colour-entries"] .ps-choice[data-ps-action="colours-past:other"]')
        tag(page, "Other: 16 categories")
        assert page.evaluate("(p) => window.PanelManager.getPanel(p).getConfig().colorsPast", pid) == "other"
        page.click(f"#plot-undo-{pid}")
        tag(page, "Colors combined: 79 categories in 64")
        assert page.is_disabled(f"#plot-undo-{pid}")

    _run(server, check)


def test_a_draw_that_was_replaced_leaves_the_tag_of_the_draw_that_replaced_it(server):
    """A draw is stopped by the next one, but one waiting for the legend's labels used to go on and write its tag after it."""
    if server[2] != "large":
        pytest.skip("only the large path reads the legend's labels after it has the colour table")

    def check(page):
        _open(page, server, "l3", tag="Colors combined: 79 categories in 64")
        page.evaluate("""async () => {
          const url = performance.getEntriesByType('resource').map(e => e.name).find(n => /\/static\/(v-[^/]+\/)?js\/data-manager\.js/.test(n));
          const { DataManager: dm } = await import(url);
          const was = dm.loadCategoryLabels.bind(dm);
          window.__held = 0;
          window.__release = null;
          dm.loadCategoryLabels = (...args) => {
            if (window.__held++ > 0) return was(...args);        // only the first call after this is held: the draw that is replaced
            const read = was(...args);      // the labels arrive, and the draw hears of them a task later
            window.__arrived = read.then(() => true, () => true);
            return new Promise((resolve, reject) => { window.__release = () => read.then(resolve, reject); });
          };
        }""")
        page.evaluate("() => document.getElementById('plot-container-cell-plot-M').__azSetColoursPast('other')")         # a draw that waits for the labels
        page.wait_for_function("() => !!window.__release")
        page.evaluate("() => window.__arrived")
        page.evaluate("() => document.getElementById('plot-container-cell-plot-M').__azSetColoursPast('repeat')")  # replaces it
        settle(page, "Colors repeat: 79 categories in 64 colors")
        page.evaluate("() => window.__release()")                              # the replaced draw gets its labels
        page.evaluate("() => new Promise(r => setTimeout(r, 0))")
        page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
        assert page.evaluate(STATE)["tag"] == "Colors repeat: 79 categories in 64 colors"

    _run(server, check)


def test_a_link_opened_while_the_page_has_a_write_pending_is_the_view_that_opens(server):
    """A link pasted into the tab changes only the hash and the page reloads to show it. The page's own write of the view on screen
    (pending, or in flight) must not put that view over the link: the reload would open the old view (view-history.js, reloadForLink)."""
    root, path, _mode = server

    def check(page):
        _open(page, server, "plain", tag="Other: 7 categories")
        link = _url(root, path, _view("plain", "similar"))
        # a busy page (a slow machine): the reload the link asks for, a zero-delay timer, comes after the page's own write has been made
        page.evaluate("""() => { const was = window.setTimeout.bind(window);
            window.setTimeout = (fn, ms, ...rest) => was(fn, ms === 0 && String(fn).includes('reload') ? 250 : ms, ...rest); }""")
        # a click is an action: the write of the view is pending from it; the link arrives in the same task
        page.evaluate("""(hash) => { document.querySelector('.tile[data-tile-id="cell-plot-M"] .plot-status .ps-tag[data-tag="colour-entries"]').click();
            location.hash = hash; }""", link.split("#", 1)[1])
        page.wait_for_function("""() => { const s = document.getElementById('category-palette-cell-plot-M');
            return !!(s && s._colourEntries && s._colourEntries.requested === 'similar'); }""", timeout=90000)
        settle(page, "Other: 7 categories")
        assert "no usable colors for this column" in _open_pop(page)["text"]

    _run(server, check)

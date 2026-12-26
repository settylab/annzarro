"""The opener's current panels are rows: any name fits, one click rule, Duplicate is its own button.

Design: panel-set-display-082 (the opener's "Current panels"). Recorded before this change: a long title ran
out of its fixed-height card and pushed the icon out of it, an unbroken one was wider than the card, and a
click anywhere on a card duplicated the panel (a closed one reopened only through its "Closed" pill).

Now every panel is a row (`li.panel-entry`): its type icon, the title on two lines at most, a line that says
what it is, and buttons. A click on a row takes you to that panel (Go to for an open one, Reopen for a closed
one); Duplicate is a button; a click on a row never makes a panel.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import re
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser.test_memory_guard import STORE, _serve  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
CSS = os.path.join(REPO, "static", "css", "panel-entry.css")

T120 = ("Bone marrow hematopoietic stem and progenitor cells colored by cell type with the interferon "
        "response score overlaid")[:120]
TNOSP = "Wide" * 16                                   # 64 characters, no space
TCJK = "骨髄造血幹細胞と前駆細胞のインターフェロン応答の解析結果"       # no spaces, wraps between characters
TPLAIN = "Cell Plot 1"
TITLES = {"O1": T120, "O2": TNOSP, "O3": TCJK, "O4": TPLAIN, "C1": T120, "C2": TNOSP, "C3": TCJK, "C4": TPLAIN}
X = {"type": "obsm", "key": "X_umap", "column": "0"}
Y = {"type": "obsm", "key": "X_umap", "column": "1"}
CT = {"type": "obs", "key": "cell_type", "column": ""}

OPENER = ".tile-container > .tile-selector"
ROW = ".panel-entry"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc = _serve(tmp_path_factory)      # the suite's shared server helper (a free port per worker)
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _plot(pid, title):
    return {"id": pid, "title": title, "x": X, "y": Y, "z": None, "color": CT}


def _link(root, open_ids, configs, direction="vertical", selector=False):
    """A link with `open_ids` on the page (stacked, so the first can be off screen) and the rest closed."""
    tiles = [{"type": "tile", "id": i, "controlsVisible": True} for i in open_ids]

    def nest(nodes):
        """A split holds two children: the first node, then a split of the rest."""
        if len(nodes) == 1:
            return nodes[0]
        first = 100 // len(nodes)
        return {"type": "split", "direction": direction, "panes": [{"percentage": first}, {"percentage": 100 - first}],
                "children": [nodes[0], nest(nodes[1:])]}

    if selector:       # the pane's opener: a narrow second pane (about 240 px of 1200)
        hierarchy = [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 80}, {"percentage": 20}],
                      "children": [nest(tiles), {"type": "selector"}]}]
    else:
        hierarchy = [nest(tiles)]
    view = {"v": 1, "layout": {"v": 1, "hierarchy": hierarchy, "controlState": {i: True for i in open_ids},
                               "panelConfigs": configs}}
    payload = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={payload}"


def _standard(root, **kw):
    configs = {f"cell-plot-{k}": _plot(f"cell-plot-{k}", t) for k, t in TITLES.items()}
    opens = [f"cell-plot-O{i}" for i in range(1, 5)]
    return _link(root, opens, configs, **kw)


def _open_page(browser, url, width=1400, height=900, **ctx):
    context = browser.new_context(viewport={"width": width, "height": height}, **ctx)
    page = context.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.goto(url)
    # the closed panels of a link are listed first, and the list is built again once the open ones stand: every row is there then
    code = url.split("#view=")[1]
    count = len(json.loads(base64.urlsafe_b64decode(code + "=" * (-len(code) % 4)))["layout"]["panelConfigs"])
    page.wait_for_function("([rows, n]) => document.querySelectorAll(rows).length === n", arg=[f"{OPENER} {ROW}", count], timeout=30000)
    page.wait_for_load_state("networkidle")       # start-up builds the opener's list more than once: a test acts on the last one
    return page, context


@pytest.fixture
def page(browser, server):
    page, context = _open_page(browser, _standard(server))
    yield page
    wait_for_late_errors(page)
    assert not page.errors, page.errors
    context.close()


def _row(page, pid):
    return page.locator(f'{ROW}[data-id="{pid}"]')


PANELS = """() => { const open = new Set(window.PanelManager.getActivePanels().map(p => p.getId()));
    return window.PanelManager.getAllPanels().map(p => ({ id: p.getId(), title: p.getTitle(), open: open.has(p.getId()) })); }"""

# every part of every visible row, as rectangles
GEOMETRY = """() => {
  const R = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, t: r.top, r: r.right, b: r.bottom }; };
  const inside = (a, o) => a.l >= o.l - 0.5 && a.r <= o.r + 0.5 && a.t >= o.t - 0.5 && a.b <= o.b + 0.5;
  const hit = (a, b) => a.l < b.r - 0.5 && b.l < a.r - 0.5 && a.t < b.b - 0.5 && b.t < a.b - 0.5;
  const root = document.querySelector('%s');
  const rows = [...root.querySelectorAll('.panel-entry')].filter(r => r.getClientRects().length);
  const out = { rows: rows.length, outside: [], overlap: [], rowOverlap: [], lines: {}, hscroll: [] };
  const rects = rows.map(R);
  rows.forEach((row, i) => {
    const box = rects[i];
    const parts = [...row.querySelectorAll('.panel-entry__icon, .panel-entry__title, .panel-entry__meta, button')]
      .filter(p => p.getClientRects().length);
    parts.forEach(p => { if (!inside(R(p), box)) out.outside.push([row.dataset.id, p.className]); });
    for (let a = 0; a < parts.length; a++) for (let b = a + 1; b < parts.length; b++)
      if (hit(R(parts[a]), R(parts[b]))) out.overlap.push([row.dataset.id, parts[a].className, parts[b].className]);
    for (let j = i + 1; j < rows.length; j++) if (hit(box, rects[j])) out.rowOverlap.push([row.dataset.id, rows[j].dataset.id]);
    const title = row.querySelector('.panel-entry__title');
    const lh = parseFloat(getComputedStyle(title).lineHeight);
    out.lines[row.dataset.id] = { lines: Math.round(title.clientHeight / lh), cut: title.scrollHeight > title.clientHeight + 1,
                                  title: title.title, text: title.textContent };
  });
  const list = root.querySelector('.panel-entry-list');
  out.hscroll = [document.documentElement.scrollWidth - document.documentElement.clientWidth,
                 list ? list.scrollWidth - list.clientWidth : 0, root.scrollWidth - root.clientWidth];
  return out;
}""" % OPENER


def _check_geometry(page, root=OPENER):
    # the panels of the link open one after the other: the list is whole when all eight rows stand
    page.wait_for_function(f"() => document.querySelectorAll('{root} .panel-entry').length >= 8", timeout=30000)
    geo = page.evaluate(GEOMETRY.replace(OPENER, root))
    assert geo["rows"] >= 8, geo
    assert not geo["outside"], geo["outside"]
    assert not geo["overlap"], geo["overlap"]
    assert not geo["rowOverlap"], geo["rowOverlap"]
    assert all(v <= 1 for v in geo["hscroll"]), geo["hscroll"]
    for pid, info in geo["lines"].items():
        assert 1 <= info["lines"] <= 2, (pid, info)
    return geo


# ---------------------------------------------------------------- 1 to 4: any name fits


@pytest.mark.parametrize("width", [1400, 560, 360])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_no_overflow_no_overlap_two_lines_at_page_widths(browser, server, width, theme):
    page, context = _open_page(browser, _standard(server), width=width, color_scheme=theme)
    try:
        geo = _check_geometry(page)
        assert geo["rows"] == 8
        shots = os.environ.get("ANNZARRO_SHOTS")
        if shots:
            page.locator(f"{OPENER} .source-selection-grid").screenshot(path=os.path.join(shots, f"opener-{theme}-{width}.png"))
        assert not page.errors, page.errors
    finally:
        context.close()


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_240_px_pane_opener_fits(browser, server, theme):
    configs = {f"cell-plot-{k}": _plot(f"cell-plot-{k}", t) for k, t in TITLES.items()}
    url = _link(server, ["cell-plot-O1", "cell-plot-O2", "cell-plot-O3", "cell-plot-O4"], configs,
                direction="horizontal", selector=True)
    page, context = _open_page(browser, url, width=1200, color_scheme=theme)
    try:
        pane = ".split-pane > .tile-selector"
        page.wait_for_selector(f"{pane} {ROW}")
        width = page.evaluate(f"document.querySelector('{pane}').getBoundingClientRect().width")
        assert width <= 260, width
        _check_geometry(page, pane)
        assert not page.errors, page.errors
    finally:
        context.close()


def test_a_cut_title_has_the_full_name_and_every_button_names_it(page):
    geo = page.evaluate(GEOMETRY)
    cut = {pid: info for pid, info in geo["lines"].items() if info["cut"]}
    assert cut, "the 120-character and the unbroken titles are cut at 1400 px"
    for pid, info in geo["lines"].items():
        full = TITLES[pid.replace("cell-plot-", "")]
        assert info["text"] == full
        assert (info["title"] == full) == info["cut"], (pid, info)
    for pid, full in ((f"cell-plot-{k}", t) for k, t in TITLES.items()):
        for button in _row(page, pid).locator("button").all():
            assert full in (button.get_attribute("aria-label") or ""), (pid, button.inner_html())


# ---------------------------------------------------------------- 5: a title is text


def test_a_title_is_text(browser, server):
    evil = "<b>bold</b><img src=x onerror=window.__pwned=1>"
    configs = {"cell-plot-O1": _plot("cell-plot-O1", evil), "cell-plot-C1": _plot("cell-plot-C1", evil)}
    page, context = _open_page(browser, _link(server, ["cell-plot-O1"], configs))
    try:
        for pid in ("cell-plot-O1", "cell-plot-C1"):
            row = _row(page, pid)
            assert row.locator(".panel-entry__title").text_content() == evil
            assert row.locator("b, img").count() == 0
        strip = page.evaluate("""async (evil) => {
            const { panelIconStrip } = await import('/static/js/ui/panel-entry.js');
            const host = document.createElement('div');
            host.append(panelIconStrip([{ type: 'cell-plot', title: evil }, { type: 'gene-table', title: evil }], { max: 1 }));
            return { html: host.innerHTML, labels: [...host.querySelectorAll('[role=img]')].map(e => e.getAttribute('aria-label')),
                     tags: host.querySelectorAll('b, img').length, pwned: window.__pwned === undefined };
        }""", evil)
        assert strip["tags"] == 0 and strip["pwned"], strip
        assert strip["labels"][0] == f"Cell Plot: {evil}"
        assert not page.errors, page.errors
    finally:
        context.close()


# ---------------------------------------------------------------- 6 to 8: the click rule


IN_VIEW = """(id) => { const r = document.querySelector(`.tile[data-tile-id="${id}"]`).getBoundingClientRect();
    return r.bottom > 0 && r.top < window.innerHeight; }"""


def _in_view(page, pid):
    return page.evaluate(IN_VIEW, pid)


def _wait_in_view(page, pid):
    """The scroll is smooth: it takes a moment to arrive."""
    page.wait_for_function(IN_VIEW, arg=pid, timeout=10000)


def _off_screen_first(page):
    page.wait_for_load_state("networkidle")       # start-up builds the opener's list more than once: scroll to a row of the last one
    page.locator(f"{OPENER} {ROW}").last.scroll_into_view_if_needed()
    assert not _in_view(page, "cell-plot-O1"), "the layout must put the first plot above the opener"


def _revealed(page, pid):
    return page.evaluate("""(id) => { const t = document.querySelector(`.tile[data-tile-id="${id}"]`);
        return { outline: getComputedStyle(t).outlineStyle, focus: document.activeElement === t.querySelector('.tile-title') }; }""", pid)


def test_a_click_on_an_open_row_goes_to_the_panel_and_makes_nothing(page):
    _off_screen_first(page)
    page.wait_for_load_state("networkidle")       # the page's own start-up requests are done: count only Go to's
    before = page.evaluate(PANELS)
    requests = []
    # the header's dataset info (main.js mountDatasetInfo) loads on its own schedule after the dataset opens
    page.on("request", lambda r: requests.append(r.url) if "/api/v1/datasets/info" not in r.url else None)
    _row(page, "cell-plot-O1").locator(".panel-entry__title").click()
    page.wait_for_function("(id) => document.activeElement === document.querySelector(`.tile[data-tile-id=\"${id}\"] .tile-title`)",
                           arg="cell-plot-O1")
    assert page.evaluate(PANELS) == before
    _wait_in_view(page, "cell-plot-O1")
    assert _revealed(page, "cell-plot-O1") == {"outline": "solid", "focus": True}
    assert requests == [], requests
    assert page.locator(OPENER).is_visible()                    # the opener stays


def test_enter_on_go_to_does_the_same(page):
    _off_screen_first(page)
    before = page.evaluate(PANELS)
    button = _row(page, "cell-plot-O2").locator(".panel-goto-btn")
    button.focus()
    page.keyboard.press("Enter")
    page.wait_for_function("(id) => document.activeElement === document.querySelector(`.tile[data-tile-id=\"${id}\"] .tile-title`)",
                           arg="cell-plot-O2")
    assert page.evaluate(PANELS) == before
    _wait_in_view(page, "cell-plot-O2")
    assert _revealed(page, "cell-plot-O2")["outline"] == "solid"


def _is_open(page, pid):
    return next(p["open"] for p in page.evaluate(PANELS) if p["id"] == pid)


def test_a_click_on_a_closed_row_reopens_it_with_its_id(page):
    before = page.evaluate(PANELS)
    _row(page, "cell-plot-C3").locator(".panel-entry__title").click()
    page.wait_for_function("() => window.PanelManager.getActivePanels().some(p => p.getId() === 'cell-plot-C3')")
    after = page.evaluate(PANELS)
    assert len(after) == len(before)                              # reopened, not duplicated
    assert _is_open(page, "cell-plot-C3")


def test_enter_on_reopen_reopens(page):
    button = _row(page, "cell-plot-C4").locator(".panel-closed-btn")
    assert button.get_attribute("data-id") == "cell-plot-C4"
    n = len(page.evaluate(PANELS))
    button.focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.PanelManager.getActivePanels().some(p => p.getId() === 'cell-plot-C4')")
    assert len(page.evaluate(PANELS)) == n


def test_duplicate_is_a_button_and_a_click_elsewhere_never_makes_a_panel(page):
    n = len(page.evaluate(PANELS))
    _row(page, "cell-plot-O4").locator(".panel-entry__meta").click()
    _row(page, "cell-plot-O4").locator(".panel-entry__icon").click()
    assert len(page.evaluate(PANELS)) == n
    _row(page, "cell-plot-O4").locator(".panel-duplicate-btn").click()
    page.wait_for_function("(n) => window.PanelManager.getAllPanels().length === n + 1", arg=n)
    panels = page.evaluate(PANELS)
    newest = [p for p in panels if p["id"] not in {f"cell-plot-{k}" for k in TITLES}]
    assert len(newest) == 1 and newest[0]["open"]
    assert newest[0]["title"] not in [p["title"] for p in panels if p is not newest[0]]   # a unique title


def test_duplicate_of_a_closed_panel_leaves_the_original_closed(page):
    n = len(page.evaluate(PANELS))
    _row(page, "cell-plot-C1").locator(".panel-duplicate-btn").click()
    page.wait_for_function("(n) => window.PanelManager.getAllPanels().length === n + 1", arg=n)
    assert not _is_open(page, "cell-plot-C1")


# ---------------------------------------------------------------- 11: keyboard and touch


def test_tab_reaches_every_button_in_order_with_a_visible_ring(page):
    first = page.locator(f"{OPENER} .source-selection-grid button").first
    first.focus()
    expected = page.evaluate(f"[...document.querySelectorAll('{OPENER} .source-selection-grid button')]"
                             ".filter(b => b.getClientRects().length).map(b => b.getAttribute('aria-label') || b.textContent.trim())")
    seen = []
    for _ in expected:
        seen.append(page.evaluate("""() => { const e = document.activeElement;
            return [e.getAttribute('aria-label') || e.textContent.trim(), getComputedStyle(e).outlineStyle]; }"""))
        page.keyboard.press("Tab")
    assert [s[0] for s in seen] == expected
    assert all(s[1] != "none" for s in seen), [x for x in seen if x[1] == "none"]
    # one tab stop for the row's action: the row itself is not focusable
    assert page.evaluate(f"[...document.querySelectorAll('{OPENER} .panel-entry')].every(r => r.tabIndex < 0)")


def test_with_no_hover_reopen_is_visible_and_a_tap_reopens(browser, server):
    page, context = _open_page(browser, _standard(server), has_touch=True)
    try:
        button = _row(page, "cell-plot-C2").locator(".panel-closed-btn")
        button.scroll_into_view_if_needed()
        assert "Reopen" in button.inner_text()
        box = button.bounding_box()
        page.touchscreen.tap(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.wait_for_function("() => window.PanelManager.getActivePanels().some(p => p.getId() === 'cell-plot-C2')")
        assert not page.errors, page.errors
    finally:
        context.close()


# ---------------------------------------------------------------- 12 and 13: groups, order, many panels


def test_groups_and_order(page):
    heads = page.locator(f"{OPENER} .panel-group-head > h4").all_text_contents()
    assert [re.sub(r"\s+", " ", h).strip() for h in heads] == ["Open (4)", "Closed (4)"]
    open_ids = page.evaluate(f"[...document.querySelectorAll('{OPENER} .panel-group[data-group=open] .panel-entry')].map(r => r.dataset.id)")
    page_order = page.evaluate("[...document.querySelectorAll('.tile[data-tile-id]')].map(t => t.dataset.tileId)")
    assert open_ids == page_order
    # the panel closed last comes first among the closed
    page.evaluate("() => window.PanelManager.closePanel('cell-plot-O2')")
    page.wait_for_function(f"() => document.querySelector('{OPENER} .panel-group[data-group=closed] .panel-entry').dataset.id === 'cell-plot-O2'")
    page.evaluate("() => window.PanelManager.closePanel('cell-plot-O1')")
    page.wait_for_function(f"() => document.querySelector('{OPENER} .panel-group[data-group=closed] .panel-entry').dataset.id === 'cell-plot-O1'")
    closed = page.evaluate(f"[...document.querySelectorAll('{OPENER} .panel-group[data-group=closed] .panel-entry')].map(r => r.dataset.id)")
    assert closed[:2] == ["cell-plot-O1", "cell-plot-O2"]
    assert closed[2:] == [f"cell-plot-C{i}" for i in range(1, 5)]      # then the set's order


def _many(server, n=30):
    configs = {"cell-plot-O1": _plot("cell-plot-O1", "Open one")}
    for i in range(1, n + 1):
        configs[f"cell-plot-M{i}"] = _plot(f"cell-plot-M{i}", f"Many panel {i:02d}")
    return _link(server, ["cell-plot-O1"], configs)


def test_many_closed_panels_show_twelve_then_all_and_a_filter_finds_one(browser, server):
    page, context = _open_page(browser, _many(server))
    try:
        visible = f"{OPENER} .panel-group[data-group=closed] .panel-entry:visible"
        assert page.locator(visible).count() == 12
        more = page.locator(f"{OPENER} .panel-group-more")
        assert more.inner_text().strip() == "Show all 30 closed panels"
        more.click()
        assert page.locator(visible).count() == 30
        assert page.locator(f"{OPENER} .panel-group-more").inner_text().strip() == "Show fewer"
        page.locator(f"{OPENER} .panel-group-more").click()
        assert page.locator(visible).count() == 12
        box = page.locator(f"{OPENER} .panel-filter")
        box.fill("Many panel 17")
        page.wait_for_function(f"() => document.querySelectorAll('{OPENER} .panel-entry:not([hidden])').length === 1")
        assert page.locator(f"{OPENER} .panel-entry:visible").get_attribute("data-id") == "cell-plot-M17"
        box.fill("zzz-no-such")
        assert "No panel matches" in page.locator(OPENER).inner_text()
        box.press("Escape")
        assert box.input_value() == ""
        assert page.locator(f"{OPENER} .panel-entry:visible").count() == 13
        assert not page.errors, page.errors
    finally:
        context.close()


# ---------------------------------------------------------------- 14: icons


def test_each_row_has_its_types_icon_and_the_buttons_theirs(browser, server):
    configs = {"cell-plot-O1": _plot("cell-plot-O1", "A plot"),
               "cell-table-C1": {"id": "cell-table-C1", "title": "A table", "columns": [CT]},
               "gene-table-C2": {"id": "gene-table-C2", "title": "Genes"},
               "gene-signature-C3": {"id": "gene-signature-C3", "title": "A signature"}}
    page, context = _open_page(browser, _link(server, ["cell-plot-O1"], configs))
    try:
        icons = page.evaluate("""async () => {
            const { Config } = await import('/static/js/config.js');
            const want = Object.fromEntries(Config.PANEL_TYPES.map(t => [t.type, t.icon]));
            return [...document.querySelectorAll('.tile-container > .tile-selector .panel-entry')].map(r => {
                const type = r.dataset.id.replace(/-[^-]+$/, '');
                const i = r.querySelector('.panel-entry__icon');
                const cls = (want[type] || '').split(' ').filter(c => c.startsWith('fa-'));
                return [r.dataset.id, i.getAttribute('role'), !!i.getAttribute('aria-label'),
                        cls.every(c => i.querySelector('i').classList.contains(c))];
            }); }""")
        assert len(icons) == 4 and all(r[1] == "img" and r[2] and r[3] for r in icons), icons
        open_row, closed_row = _row(page, "cell-plot-O1"), _row(page, "cell-table-C1")
        assert open_row.locator(".panel-goto-btn i.fa-arrow-right").count() == 1
        assert open_row.locator(".panel-duplicate-btn i.fa-clone").count() == 1
        assert closed_row.locator(".panel-closed-btn i.fa-window-restore").count() == 1
        assert closed_row.locator(".panel-duplicate-btn i.fa-clone").count() == 1
        assert closed_row.locator(".delete-panel-btn i.fa-trash-alt").count() == 1
        assert open_row.locator(".delete-panel-btn").count() == 0
        assert not page.errors, page.errors
    finally:
        context.close()


# ---------------------------------------------------------------- 15: tokens only


def test_the_stylesheet_has_no_color_literal():
    css = open(CSS, encoding="utf-8").read()
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b", css)
    assert not re.findall(r"\b(?:rgb|rgba|hsl|hsla|oklch|color-mix)\(", css)
    assert "var(--az-" in css


# ---------------------------------------------------------------- 16: reduced motion


def test_reduced_motion_scrolls_without_smooth_and_does_not_animate(browser, server):
    page, context = _open_page(browser, _standard(server), reduced_motion="reduce")
    try:
        page.evaluate("""() => { window.__scrolls = []; const f = Element.prototype.scrollIntoView;
            Element.prototype.scrollIntoView = function (o) { window.__scrolls.push(o && o.behavior); return f.call(this, o); }; }""")
        _off_screen_first(page)
        _row(page, "cell-plot-O1").locator(".panel-goto-btn").click()
        page.wait_for_function("(id) => getComputedStyle(document.querySelector(`.tile[data-tile-id=\"${id}\"]`)).outlineStyle === 'solid'",
                               arg="cell-plot-O1")
        assert "smooth" not in page.evaluate("window.__scrolls")
        assert page.evaluate("getComputedStyle(document.querySelector('.tile[data-tile-id=\"cell-plot-O1\"]')).animationName") == "none"
        assert not page.errors, page.errors
    finally:
        context.close()


# ---------------------------------------------------------------- 9 and 10: details and the second line

OBS = {"type": "obs", "key": "cell_type", "column": ""}
KINDS = {
    "cell-plot": ("Cell Plot", _plot("cell-plot-K1", "Plot K")),
    "gene-plot": ("Gene Plot", {"id": "gene-plot-K2", "title": "Gene plot K", "x": {"type": "var", "key": "gene_name", "column": ""},
                                "y": {"type": "var", "key": "gene_name", "column": ""}}),
    "cell-table": ("Cell Table", {"id": "cell-table-K3", "title": "Table K", "columns": [OBS]}),
    "gene-table": ("Gene Table", {"id": "gene-table-K4", "title": "Genes K", "columns": [{"type": "var", "key": "gene_name", "column": ""}]}),
    "gene-signature": ("Gene Signature", {"id": "gene-signature-K5", "title": "Signature K", "genes": [f"GENE{i:03d}" for i in range(42)]}),
    "gene-set": ("Gene Set Analysis", {"id": "gene-set-K6", "title": "Analysis K", "tableFilter": "gene-table-K4"}),
    "cell-grouping": ("Cell Grouping", {"id": "cell-grouping-K7", "title": "Grouping K", "version": 1, "partitionings": [{"source": OBS}]}),
    "cell-gene": ("Cell-Gene Plot", {"id": "cell-gene-K8", "title": "Dots K", "mode": "dots", "version": 1, "cellAxis": OBS,
                                     "sections": [{"source": "gene-signature-K5", "rows": "set"}]}),
    "cell-count": ("Cell Count Plot", {"id": "cell-count-K9", "title": "Counts K", "mode": "bar", "version": 1, "x": {"source": OBS}}),
}
ALL_KINDS = tuple(KINDS)
# the row's second line for each type, from the saved settings alone (a signature and a table are used by other panels here)
META = {
    "cell-plot": "X_umap · color cell_type",
    "gene-plot": "gene_name × gene_name",
    "cell-table": "1 column",
    "gene-table": "1 column · used by 1 panel",
    "gene-signature": "42 genes · used by 1 panel",
    "gene-set": "from Genes K",
    "cell-grouping": "cell_type",
    "cell-gene": "Dots · 1 section · by cell_type",
    "cell-count": "Bar · cell_type",
}


def _kinds_link(server, open_kinds):
    configs = {c["id"]: c for _, c in KINDS.values()}
    return _link(server, [KINDS[k][1]["id"] for k in open_kinds], configs, direction="horizontal")


def _facts(body):
    return body.evaluate("e => Object.fromEntries([...e.querySelectorAll('dt')].map(t => [t.textContent, t.nextElementSibling.textContent]))")


def _close_all(page):
    """The header's own Close all, as a user closes every panel."""
    page.click("#btn-close-all")
    page.locator(".notification-ask").get_by_role("button", name="Close all", exact=True).click()


def test_close_all_with_every_type_open_throws_no_page_error(browser, server):
    """Closing a panel whose draw is still settling used to throw in the Cell Count Plot (`_scene` was already gone)."""
    page, context = _open_page(browser, _kinds_link(server, ALL_KINDS), width=1400, height=1000)
    try:
        page.wait_for_function(f"() => document.querySelectorAll('{OPENER} .panel-entry').length === {len(KINDS)}", timeout=60000)
        page.evaluate("() => Promise.all(window.PanelManager.getAllPanels().map(p => p.initDone))")
        _close_all(page)
        page.wait_for_function(f"() => document.querySelectorAll('{OPENER} .panel-entry.closed-panel').length === {len(KINDS)}", timeout=30000)
        page.wait_for_load_state("networkidle")
        assert not page.errors, page.errors
    finally:
        context.close()


@pytest.mark.parametrize("state", ["open", "closed"])
def test_details_make_nothing_and_say_what_the_saved_settings_say(browser, server, state):
    """Every type, open and then closed: the row's second line, and Details with no request and no panel made."""
    page, context = _open_page(browser, _kinds_link(server, ALL_KINDS), width=1400, height=1000)
    try:
        page.wait_for_function(f"() => document.querySelectorAll('{OPENER} .panel-entry').length === {len(KINDS)}", timeout=60000)
        if state == "closed":
            # closed once built: closing a panel in the middle of its first draw is another test's subject
            page.evaluate("() => Promise.all(window.PanelManager.getAllPanels().map(p => p.initDone))")
            page.wait_for_load_state("networkidle")
            _close_all(page)
            page.wait_for_function(f"() => document.querySelectorAll('{OPENER} .panel-entry.closed-panel').length === {len(KINDS)}", timeout=30000)
        for kind, (_, config) in KINDS.items():
            assert _row(page, config["id"]).locator(".panel-entry__meta").inner_text() == META[kind], kind
        page.wait_for_load_state("networkidle")
        before = page.evaluate(PANELS)
        requests = []
        # the header's dataset info (main.js mountDatasetInfo) loads on its own schedule after the dataset opens
        # the page's own startup reads are not Details': the header's dataset info, and the store's identity (utils/store-identity.js),
        # which one open asks for once, however slowly it answers (a throttled page issues it inside this window)
        identity = []
        page.on("request", lambda r: (identity if "/api/v1/data/fingerprint" in r.url else requests).append(r.url)
                if "/api/v1/datasets/info" not in r.url else None)
        for kind, (label, config) in KINDS.items():
            button = _row(page, config["id"]).locator(".panel-details-btn")
            assert "fa-circle-info" in button.locator("i").get_attribute("class")
            assert config["title"] in button.get_attribute("aria-label")
            button.click()
            body = page.locator("[data-popover=panel-details] .pe-info")
            body.wait_for()
            text = body.inner_text()
            assert config["title"] in page.locator("[data-popover=panel-details]").inner_text(), kind
            facts = _facts(body)
            assert facts["Type"] == label, (kind, facts)
            assert facts["State"] == ("Open" if state == "open" else "Closed"), (kind, facts)
            assert body.locator("h5", has_text="Inputs").count() == 1, (kind, text)
            assert text.rstrip().endswith("No data was loaded."), (kind, text)
            page.keyboard.press("Escape")
            page.wait_for_function("() => !document.querySelector('[data-popover=panel-details]')")
            assert page.evaluate("document.activeElement.classList.contains('panel-details-btn')"), kind
        assert page.evaluate(PANELS) == before
        assert requests == [], requests
        assert len(identity) <= 1, f"the store's identity is asked once, not once per Details: {identity}"
        assert not page.errors, page.errors
    finally:
        context.close()


def test_the_details_of_a_panel_from_a_set_name_the_set_and_its_dataset(browser, server):
    page, context = _open_page(browser, _kinds_link(server, ("cell-plot",)), width=1400, height=1000)
    try:
        page.wait_for_function(f"() => document.querySelectorAll('{OPENER} .panel-entry').length === {len(KINDS)}", timeout=30000)
        page.evaluate("""() => { const p = window.PanelManager.getPanel('cell-table-K3');
            p._addedFrom = { set: 'House style', otherDataset: 'other.zarr' }; }""")
        page.evaluate("() => window.PanelManager.closePanel('cell-plot-K1')")      # a repopulate: the row is built again
        _row(page, "cell-table-K3").locator(".panel-details-btn").click()
        facts = page.locator("[data-popover=panel-details] .pe-info").evaluate(
            "e => Object.fromEntries([...e.querySelectorAll('dt')].map(t => [t.textContent, t.nextElementSibling.textContent]))")
        assert facts["From"] == 'the panel set "House style"' and facts["Dataset"] == "saved on other.zarr", facts
        assert "other dataset" in _row(page, "cell-table-K3").locator(".panel-entry__meta").inner_text()
    finally:
        context.close()

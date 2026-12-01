"""Visual parity of the Plot Options pop-over on all four plot kinds (Cell, Gene, Cell-Gene, Count): for every shared piece of
the body (surface, header, heading, section, field row, label, number box, select, range, check, help line, Reset link, footer)
the computed styles that define the look must be the same in every kind that has it, in light and in dark.

Any difference fails and names the piece, the property and the values. EXCEPTIONS is the named list of allowed differences
(empty). A screenshot of each pop-over, light and dark, goes to ANNZARRO_SHOTS when it is set.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_panel import served, page, _url, _plot, _sig, P, S1, GENES  # noqa: E402,F401
from annzarro.tests.browser.test_cell_gene_plot_options import _configs, CP, GP, _drawn  # noqa: E402
from annzarro.tests.browser.test_cell_count_panel import CELL_TYPE, CONDITION  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

SHOTS = os.environ.get("ANNZARRO_SHOTS")
CC = "cell-count-A"
POP = "[data-popover='plot-options']"

# kind -> (tile id, the button that opens its Plot Options)
KINDS = {
    "cell-plot": (CP, f"#aesthetics-menu-btn-{CP}"),
    "gene-plot": (GP, f"#aesthetics-menu-btn-{GP}"),
    "cell-gene": (P, f'.tile[data-tile-id="{P}"] .cgene-options-btn'),
    "cell-count": (CC, f'.tile[data-tile-id="{CC}"] .ccnt-options-btn'),
}

# the pieces of the body, by selector inside the pop-over (the first visible match is read)
PIECES = {
    "surface": ".az-popover",
    "header": ".az-popover-header",
    "title": ".az-popover-title",
    "body": ".az-popover-body",
    "section": "details.az-pop-section",
    "heading": "details.az-pop-section > summary",
    "section body": ".az-pop-section__body",
    "number row": ".az-pop-field--number",
    "label": ".az-pop-field--number .az-pop-field__label",
    "number box": ".az-pop-field--number input[type=number]",
    "select row": ".az-pop-field--select",
    "select": ".az-pop-field--select select",
    "range": "input[type=range]",
    "color box": ".az-pop-field--color input[type=color]",
    "auto toggle": ".az-pop-auto",
    "preset button": ".az-pop-preset",
    "apply button": ".az-pop-apply-others",
    "session button": ".az-pop-session-set",
    "check row": ".az-pop-field--check",
    "check label": ".az-pop-check",
    "check box": ".az-pop-check input[type=checkbox]",
    "help": ".az-pop-section__body .az-pop-help",
    "reset": ".az-pop-reset",
    "export button": ".az-pop-export-btn",
    "copy button": ".az-pop-copy-btn",
    "footer": ".az-pop-section__foot",
}

PROPS = ["display", "flexDirection", "alignItems", "justifyContent", "flexWrap", "fontFamily", "fontSize", "fontWeight", "lineHeight",
         "letterSpacing", "textTransform", "color", "backgroundColor", "borderTopWidth", "borderBottomWidth", "borderLeftWidth", "borderTopStyle", "borderLeftStyle", "overflowX", "overflowY",
         "borderTopColor", "borderBottomColor", "borderLeftColor", "borderTopLeftRadius", "paddingTop", "paddingRight", "paddingBottom",
         "paddingLeft", "marginTop", "marginRight", "marginBottom", "marginLeft", "rowGap", "columnGap", "boxShadow", "opacity"]
# the sizes only where the piece fixes them (a select's width follows its choices, a row's follows the pop-over)
SIZED = {"surface": ["width"], "export button": ["height"], "copy button": ["height"], "color box": ["width", "height"], "auto toggle": ["height"], "preset button": ["height"], "apply button": ["height"], "session button": ["height"], "number box": ["width", "height"], "select": ["height", "maxWidth"], "range": ["height"],
         "check box": ["width", "height"], "reset": ["height"], "heading": ["height"], "header": ["height"]}

# the pieces a kind does not have at all (it has no such control): piece -> kinds. Anything else must be in all four
ABSENT = {"range": ["cell-count"]}      # the Count Plot has no slider in its pop-over

# (piece, property) -> why a difference is allowed. Empty on purpose.
EXCEPTIONS = {}

READ = """([pieces, props, sized]) => {
    const pop = document.querySelector("[data-popover='plot-options']");
    const out = {};
    for (const [name, sel] of Object.entries(pieces)) {
        // a control is read in its plain state (enabled; a check box unchecked), so the state does not look like a difference
        const plain = (e) => (name === 'reset' ? e.disabled : !e.disabled && !e.checked);
        const el = [...pop.querySelectorAll(sel)].find((e) => (e.offsetParent !== null || e === pop) && (name !== 'range' && name !== 'check box' && name !== 'reset' || plain(e)))
            || (pop.matches(sel) ? pop : null);
        if (!el) continue;
        const cs = getComputedStyle(el);
        const v = {};
        for (const p of [...props, ...(sized[name] || [])]) v[p] = cs[p];
        out[name] = v;
    }
    return out;
}"""


def _frames(page):
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(r))))")


def _config():
    configs, _ = _configs("cell-plot")
    configs.update(_configs("gene-plot")[0])
    configs[P] = _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}])
    configs[S1] = _sig(S1, "Markers", GENES[:4])
    configs[CC] = {"id": CC, "title": "Count 1", "version": 1, "mode": "bar", "x": CONDITION, "split": CELL_TYPE}
    return configs


def _ready(page):
    for pid in (CP, GP):
        _drawn(page, pid)
    until(page, "(id) => { const e = document.querySelector(`.tile[data-tile-id='${id}'] .cgene-panel`); return e && e.dataset.state === 'ready'; }", P, timeout=60)
    until(page, "(id) => { const r = document.querySelector(`.tile[data-tile-id='${id}'] .ccnt-panel`); return r && r.dataset.state === 'ready'; }", CC, timeout=60)


def _snapshot(page, theme, shot_dir):
    got = {}
    for kind, (pid, button) in KINDS.items():
        page.click(button)
        page.wait_for_selector(POP)
        page.evaluate("() => document.querySelectorAll(\"[data-popover='plot-options'] details\").forEach((d) => { d.open = true; })")
        _frames(page)
        got[kind] = page.evaluate(READ, [PIECES, PROPS, SIZED])
        # the room it may take is the anchor's (placePopover): never more than 80 % of the window, whatever the kind
        assert page.evaluate("() => parseFloat(getComputedStyle(document.querySelector(\"[data-popover='plot-options']\")).maxHeight) <= 0.8 * innerHeight") , kind
        if shot_dir:
            page.locator(POP).screenshot(path=os.path.join(shot_dir, f"{kind}-{theme}.png"))
        page.keyboard.press("Escape")
        page.wait_for_selector(POP, state="detached")
    return got


def test_plot_options_look_the_same_in_all_four_plot_kinds(page, served):
    page.set_viewport_size({"width": 1700, "height": 1100})
    page.goto(_url(served, [CP, GP, P, CC], _config()))
    _ready(page)
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
    problems = []
    for theme in ("light", "dark"):
        page.click(f'#theme-toggle button[data-theme-mode="{theme}"]')
        page.wait_for_function("(t) => document.documentElement.getAttribute('data-theme') === t", arg=theme)
        _frames(page)
        got = _snapshot(page, theme, SHOTS)
        for piece in PIECES:
            have = {k: v[piece] for k, v in got.items() if piece in v}
            missing = sorted(set(KINDS) - set(have) - set(ABSENT.get(piece, ())))
            assert not missing, f"{piece}: not found in {missing} ({theme}); only {sorted(ABSENT.get(piece, ()))} may lack it"
            assert len(have) >= 2, f"{piece}: found in {sorted(have)} only ({theme}); the guard compares at least two kinds"
            for prop in set().union(*[set(v) for v in have.values()]):
                values = {k: v.get(prop) for k, v in have.items()}
                if len(set(values.values())) > 1 and (piece, prop) not in EXCEPTIONS:
                    problems.append(f"{theme} / {piece} / {prop}: {values}")
    assert not problems, "Plot Options differ between plot kinds:\n" + "\n".join(problems)


# ------------------------------------------------------------------ the point size row is the renderer's, like every other row

# Operator, 2026-11-30: the point size is the panel's own row, above the Opacity row, and not in Plot Options. The parity that
# matters now: the Size row is drawn like the Opacity row beside it (label, slider, number box, Auto), and Plot Options holds
# no size field and none of the panel's old rows.
ROW = """(pid) => {
    const grid = document.querySelector(`.tile[data-tile-id='${pid}'] .ctl-points`);
    const pick = (sel) => { const e = grid.querySelector(sel); const c = getComputedStyle(e);
        return ['fontFamily', 'fontSize', 'fontWeight', 'fontStyle', 'color', 'backgroundColor', 'borderTopWidth', 'borderTopColor', 'borderTopLeftRadius',
                'paddingTop', 'paddingLeft', 'marginTop', 'marginBottom', 'height', 'width'].map((p) => [p, c[p]]); };
    const both = (inner) => [pick(`.point-size-control ${inner}`), pick(`.point-opacity-control ${inner}`)];
    const rows = ['.point-size-control', '.point-opacity-control'].map((q) => grid.querySelector(q).getBoundingClientRect());
    const pop = document.querySelector("[data-popover='plot-options']");
    return { label: both('.ctl-label'), number: both('input[type=number]'), range: both('input[type=range]'), auto: both('.point-auto-btn'),
             row: [pick('.point-size-control'), pick('.point-opacity-control')],
             above: rows[0].bottom <= rows[1].top + 1,
             inOptions: pop.querySelectorAll(`#point-size-input-${pid}, [data-option^='pointSize'], .point-size-control`).length }; }"""


@pytest.mark.parametrize("kind", ["cell-plot", "gene-plot"])
def test_the_point_size_row_is_the_panels_drawn_like_the_opacity_row_and_not_in_plot_options(page, served, kind):
    """The size row sits above Opacity on the panel and is styled as the row beside it, with no named exception; Plot Options has none."""
    page.set_viewport_size({"width": 1700, "height": 1100})
    page.goto(_url(served, [CP, GP, P, CC], _config()))
    _ready(page)
    pid = KINDS[kind][0]
    page.click(KINDS[kind][1])
    page.wait_for_selector(POP)
    page.evaluate("() => document.querySelectorAll(\"[data-popover='plot-options'] details\").forEach((d) => { d.open = true; })")
    got = page.evaluate(ROW, pid)
    assert got.pop("inOptions") == 0, "the size row is not in Plot Options"
    assert got.pop("above"), "Size is the row above Opacity"
    bad = [f"{what} {a[i][0]}: {a[i][1]} vs {b[i][1]}" for what, (a, b) in got.items() for i in range(len(a))
           if a[i][1] != b[i][1] and not (what in ("row", "label") and a[i][0] == "width")   # a row or a label is as wide as its room and its text
           and not (what == "range" and a[i][0] in ("width", "height"))]
    assert not bad, "\n".join(bad)


# ------------------------------------------------------------------ a long pop-over scrolls smoothly, and screenshots with one group open

@pytest.mark.parametrize("kind", list(KINDS))
def test_a_long_plot_options_scrolls_in_steady_steps(page, served, kind):
    page.set_viewport_size({"width": 1700, "height": 700})
    page.goto(_url(served, [CP, GP, P, CC], _config()))
    _ready(page)
    page.click(KINDS[kind][1])
    page.wait_for_selector(POP)
    page.evaluate("() => document.querySelectorAll(\"[data-popover='plot-options'] details\").forEach((d) => { d.open = true; })")
    _frames(page)
    body = f"{POP} .az-popover-body"
    room = page.evaluate("(b) => { const e = document.querySelector(b); return e.scrollHeight - e.clientHeight; }", body)
    assert room > 300, f"{kind}: not long enough to scroll ({room})"
    box = page.locator(body).bounding_box()
    page.mouse.move(box["x"] + 40, box["y"] + box["height"] / 2)
    tops = []
    for _ in range(6):
        page.mouse.wheel(0, 120)
        _frames(page)
        tops.append(page.evaluate("(b) => document.querySelector(b).scrollTop", body))
    assert tops == sorted(tops) and len(set(tops)) == len(tops), f"{kind}: scrolling stuck or jumped {tops}"
    assert all(b - a <= 130 for a, b in zip(tops, tops[1:])), f"{kind}: a step jumped {tops}"
    # a change made while scrolled keeps the place: the same check box in every kind (Grid lines, by its concept) is scrolled to the
    # middle of the window and toggled; the body is painted again, not rebuilt from the top
    box = f"{POP} [data-concept='grid'] input[type=checkbox]"
    page.evaluate("(sel) => document.querySelector(sel).scrollIntoView({ block: 'center' })", box)
    _frames(page)
    before = page.evaluate("(b) => document.querySelector(b).scrollTop", body)
    assert before > 0, f"{kind}: the check box is at the top, nothing was scrolled"
    inside = page.evaluate("""([b, sel]) => { const r = document.querySelector(b).getBoundingClientRect(); const q = document.querySelector(sel).getBoundingClientRect();
        return q.top >= r.top && q.bottom <= r.bottom; }""", [body, box])
    assert inside, f"{kind}: the check box is not in the window"
    was = page.is_checked(box)
    page.click(box)
    _frames(page)
    assert page.is_checked(box) != was, f"{kind}: the click did not toggle it"
    assert abs(page.evaluate("(b) => document.querySelector(b).scrollTop", body) - before) <= 2, f"{kind}: a change moved the scroll"


def test_screenshots_with_the_same_group_open(page, served):
    if not SHOTS:
        pytest.skip("ANNZARRO_SHOTS names the directory")
    from PIL import Image
    page.set_viewport_size({"width": 1700, "height": 1100})
    page.goto(_url(served, [CP, GP, P, CC], _config()))
    _ready(page)
    os.makedirs(SHOTS, exist_ok=True)
    for theme in ("light", "dark"):
        page.click(f'#theme-toggle button[data-theme-mode="{theme}"]')
        page.wait_for_function("(t) => document.documentElement.getAttribute('data-theme') === t", arg=theme)
        _frames(page)
        for group in ("text", "legend"):
            files = []
            for kind, (pid, button) in KINDS.items():
                page.click(button)
                page.wait_for_selector(POP)
                page.evaluate("(g) => document.querySelectorAll(\"[data-popover='plot-options'] details\").forEach((d) => { d.open = d.dataset.section === g; })", group)
                _frames(page)
                path = os.path.join(SHOTS, f"{kind}-{group}-{theme}.png")
                page.locator(POP).screenshot(path=path)
                files.append(path)
                page.keyboard.press("Escape")
                page.wait_for_selector(POP, state="detached")
            ims = [Image.open(f) for f in files]
            sheet = Image.new("RGB", (sum(i.width for i in ims) + 16 * (len(ims) + 1), max(i.height for i in ims) + 32), (128, 128, 128))
            x = 16
            for im in ims:
                sheet.paste(im, (x, 16))
                x += im.width + 16
            sheet.save(os.path.join(SHOTS, f"side-by-side-{group}-{theme}.png"))


# ------------------------------------------------------------------ one name for one setting

# (concept) -> why a plot may name it differently. Empty on purpose.
LABEL_EXCEPTIONS = {}

LABELS = """() => [...document.querySelectorAll("[data-popover='plot-options'] [data-concept]")].map((w) => {
    const l = w.querySelector('.az-pop-field__label, .az-pop-check');
    return [w.dataset.concept, l ? l.textContent.trim() : null]; })"""


def test_a_setting_has_one_name_on_every_plot(page, served):
    page.set_viewport_size({"width": 1700, "height": 1100})
    page.goto(_url(served, [CP, GP, P, CC], _config()))
    _ready(page)
    names = {}
    for kind, (pid, button) in KINDS.items():
        page.click(button)
        page.wait_for_selector(POP)
        for concept, label in page.evaluate(LABELS):
            names.setdefault(concept, {})[kind] = label
        page.keyboard.press("Escape")
        page.wait_for_selector(POP, state="detached")
    shared = {c: v for c, v in names.items() if len(v) >= 2}
    assert len(shared) >= 10, sorted(shared)
    bad = [f"{c}: {v}" for c, v in shared.items() if len(set(v.values())) > 1 and c not in LABEL_EXCEPTIONS]
    assert not bad, "A setting is named differently on different plots:\n" + "\n".join(bad)


# ------------------------------------------------------------------ help text reads below the labels, and is legible, in both themes

HELP = """() => {
    const pop = document.querySelector("[data-popover='plot-options']");
    const rgb = (s) => s.match(/[\\d.]+/g).slice(0, 3).map(Number);
    const lum = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
    const ratio = (a, b) => { const [x, y] = [lum(rgb(a)), lum(rgb(b))].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
    const bg = getComputedStyle(pop).backgroundColor;
    const help = pop.querySelector('.az-pop-section__body .az-pop-help');
    const label = pop.querySelector('.az-pop-field__label');
    return { help: ratio(getComputedStyle(help).color, bg), label: ratio(getComputedStyle(label).color, bg),
             helpColor: getComputedStyle(help).color, labelColor: getComputedStyle(label).color }; }"""


def test_help_text_is_legible_and_never_louder_than_the_labels(page, served):
    page.set_viewport_size({"width": 1700, "height": 1100})
    page.goto(_url(served, [CP, GP, P, CC], _config()))
    _ready(page)
    for theme in ("light", "dark"):
        page.click(f'#theme-toggle button[data-theme-mode="{theme}"]')
        page.wait_for_function("(t) => document.documentElement.getAttribute('data-theme') === t", arg=theme)
        _frames(page)
        for kind, (pid, button) in KINDS.items():
            page.click(button)
            page.wait_for_selector(POP)
            page.evaluate("() => document.querySelectorAll(\"[data-popover='plot-options'] details\").forEach((d) => { d.open = true; })")
            got = page.evaluate(HELP)
            assert got["help"] >= 4.5, f"{theme} {kind}: help contrast {got['help']:.2f} (WCAG AA is 4.5): {got}"
            assert got["help"] <= got["label"] + 0.01, f"{theme} {kind}: help is louder than the labels: {got}"
            page.keyboard.press("Escape")
            page.wait_for_selector(POP, state="detached")


def test_every_plot_offers_the_same_fonts_in_the_same_order(page, served):
    page.set_viewport_size({"width": 1700, "height": 1100})
    page.goto(_url(served, [CP, GP, P, CC], _config()))
    _ready(page)
    lists = {}
    for kind, (pid, button) in KINDS.items():
        page.click(button)
        page.wait_for_selector(POP)
        lists[kind] = page.evaluate("() => [...document.querySelectorAll(\"[data-popover='plot-options'] [data-concept='fontFamily'] option\")].map((o) => o.textContent)")
        page.keyboard.press("Escape")
        page.wait_for_selector(POP, state="detached")
    assert lists["cell-plot"][0] == "Open Sans" and len(lists["cell-plot"]) == 7, lists
    assert all(v == lists["cell-plot"] for v in lists.values()), lists

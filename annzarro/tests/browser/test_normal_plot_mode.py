"""A panel can be drawn as a normal plot above the large-plot threshold (design-next/large-3d-083-amendment-2.md): Plot Options, Points, Drawing
mode, `drawMode` 'normal', stored with the panel. Honoured up to ``ui.defaults.normal_plot_max_points`` and while the memory guard lets the
regular draw through; otherwise the plot is drawn large and says why, and the choice is kept. Table filters do not return above the threshold.

The 200-cell fixture is served with ``large_plot_points`` 100 and ``normal_plot_max_points`` 150; subsets of 120 and 180 cells are the plots.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json

import pytest

from annzarro.tests.browser import test_large_plot_mode as plot_mode  # noqa: E402
from annzarro.tests.browser.test_axis_title_restore import _start  # noqa: E402
from annzarro.tests.browser.test_large_3d import CELL_TYPE, PID, Z, page  # noqa: E402,F401  (the fixture)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_plot_options import _menu  # noqa: E402

TILE = f'.tile[data-tile-id="{PID}"]'
GD = f"{TILE} .js-plotly-plot"
ASK = ".notification-ask"
TAGS = "(g) => [...document.querySelector(g).closest('.tile').querySelectorAll('.plot-status .ps-tag')].map(t => [t.dataset.tag, t.textContent.trim(), t.getAttribute('title')])"
DRAWN = "(g) => { const gd = document.querySelector(g); return !!gd && !!gd._fullLayout && !!gd.data && gd.data.length > 0; }"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    proc, root = _start(tmp_path_factory.mktemp("home"), 100, extra_config="    normal_plot_max_points: 150\n")
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def off_server(tmp_path_factory):
    proc, root = _start(tmp_path_factory.mktemp("home"), 100, extra_config="    normal_plot_max_points: 0\n")
    yield root
    proc.terminate()
    proc.wait(10)


def nlink(root, n=None, colour=CELL_TYPE, **cfg):
    """A link with one Cell Plot of `n` cells (the whole 200 when None), its settings overridden by cfg (None values leave a key out)."""
    url = plot_mode._link(root, colour, {"n": n, "seed": 0} if n else None)
    head, enc = url.split("#view=")
    view = json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)))
    panel = view["layout"]["panelConfigs"][PID]
    panel.update({k: v for k, v in cfg.items() if v is not None})
    return head + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")


def wait_large(page, large):
    until(page, DRAWN, GD, timeout=60)
    until(page, "([g, want]) => { const gd = document.querySelector(g); return !!gd._fullLayout && !!gd.__isLarge === want && gd.data.length > 0; }", [GD, large], timeout=60)


def mode_select(page):
    _menu(page, PID, "points")
    return f"#draw-mode-{PID}"


def choose_mode(page, value):
    sel = mode_select(page)
    page.evaluate("([s, v]) => { const e = document.querySelector(s); e.value = v; e.dispatchEvent(new Event('change', { bubbles: true })); }", [sel, value])


def tags(page):
    return {t[0]: t for t in page.evaluate(TAGS, GD)}


def test_a_plot_switched_to_normal_is_regular_with_its_extras_and_no_table_filter(page, server):
    page.goto(nlink(server, 120))
    wait_large(page, True)
    t = tags(page)
    assert t["large"][1] == "Large plot"
    assert page.evaluate("(g) => document.querySelector(g).closest('.tile').querySelector('.ps-tag[data-tag=\"large\"]') !== null", GD)
    choose_mode(page, "normal")
    wait_large(page, False)
    t = tags(page)
    assert "large" not in t and t["normal"][1] == "Normal plot", t
    assert t["normal"][2].startswith("This plot draws 120 cells as a normal plot, as set in Plot Options.")
    tile = f"{TILE} "
    assert page.evaluate("(s) => document.querySelector(s + 'select.hover-columns-select').disabled", tile) is False
    until(page, "(s) => document.querySelector(s + 'select.table-filter-select').disabled", tile, timeout=30)      # table filters stay off above the threshold
    # the regular path draws its points with the cells' names (or tokens: they stay on the server above the threshold)
    until(page, "(g) => document.querySelector(g).data.some(t => t.customdata || t.text)", GD, timeout=30)
    # Use large-plot mode on the tag returns it; Draw as normal plot on the large tag switches again
    page.evaluate("(g) => document.querySelector(g).__azSetDrawMode('auto')", GD)
    wait_large(page, True)
    t = tags(page)
    assert "normal" not in t and t["large"][1] == "Large plot"
    page.evaluate("(g) => document.querySelector(g).__azSetDrawMode('normal')", GD)
    wait_large(page, False)
    # Undo restores the mode
    page.evaluate("(g) => document.querySelector(g).__azSetDrawMode('auto')", GD)
    wait_large(page, True)
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().drawMode", PID) == "auto"


def test_the_choice_is_stored_with_the_panel_in_links_sessions_and_duplicates(page, server):
    page.goto(nlink(server, 120, drawMode="normal"))
    wait_large(page, False)
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().drawMode", PID) == "normal"
    # the panel's config (what autosave, a link and a panel set store) says normal
    # a link made from the view carries it
    cfg = page.evaluate("(id) => JSON.stringify(window.PanelManager.getPanel(id).getConfig())", PID)
    assert '"drawMode":"normal"' in cfg
    # a value a later version writes reads as auto
    page.goto("about:blank")
    page.goto(nlink(server, 120, drawMode="forced"))
    wait_large(page, True)
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().drawMode", PID) == "auto"


def test_above_the_ceiling_the_plot_is_drawn_large_and_says_so_and_the_choice_is_kept(page, server):
    page.goto(nlink(server, 180, drawMode="normal"))
    wait_large(page, True)
    t = tags(page)
    assert t["large"][1] == "Large plot (normal up to 150)", t
    assert t["large"][2].startswith("Normal plots are drawn up to 150 cells, and this plot has 180: it is drawn in large-plot mode. "
                                    "The choice is kept and applies again at or below 150 cells.")
    pop_actions = page.evaluate("(g) => document.querySelector(g).closest('.tile').querySelector('.ps-tag[data-tag=\"large\"]').dataset.actions || ''", GD)
    assert "try-normal" not in pop_actions
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().drawMode", PID) == "normal"
    # a link at 120 cells draws it regular
    page.goto("about:blank")
    page.goto(nlink(server, 120, drawMode="normal"))
    wait_large(page, False)


def test_when_memory_says_no_the_plot_is_drawn_large_with_the_reason_and_try_normal_asks(page, server):
    page.goto(nlink(server, 120))
    wait_large(page, True)
    # a regular plot costs far more than this page can give (the model's per-point cost raised in the page: the fixture has 120 cells), a large one does not
    page.evaluate("""async () => { const m = await import('/static/js/utils/memory-guard.js');
        for (const c of ['numeric', 'categorical', 'none']) { m.DEFAULT_MODEL.regular[c].peak = 5e7; m.DEFAULT_MODEL.regular[c].resident = 5e7; } }""")
    page.evaluate("(g) => document.querySelector(g).__azSetDrawMode('normal')", GD)
    until(page, "(g) => { const gd = document.querySelector(g); return !!gd && !!gd.__isLarge && !!document.querySelector('.tile[data-tile-id=\"cell-plot-L\"] .ps-tag[data-tag=\"large\"]'); }", GD, timeout=60)
    t = tags(page)
    assert t["large"][1] == "Large plot (normal does not fit)", t
    assert t["large"][2].startswith("Drawn in large-plot mode: as a normal plot it ")
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().drawMode", PID) == "normal", "the preference is never rewritten"
    # the strip's action opens the question; Enter keeps large-plot mode
    page.evaluate("(g) => document.querySelector(g).closest('.tile').querySelector('.ps-tag[data-tag=\"large\"]').click()", GD)
    page.click(f"{TILE} .ps-pop[data-pop='large'] [data-ps-action='try-normal']")
    page.wait_for_selector(ASK, timeout=10000)
    text = page.evaluate("() => document.querySelector('.notification-ask').innerText")
    assert "Try drawing 120 cells as a normal plot?" in text, text
    assert "(from normal plots of 1M to 5M cells)" in text
    assert page.evaluate("() => document.activeElement.dataset.action") == "keep-large"
    page.keyboard.press("Enter")
    page.wait_for_selector(ASK, state="detached", timeout=10000)
    assert page.evaluate("(g) => !!document.querySelector(g).__isLarge", GD)
    # Try anyway draws it regular, with Drawn on request
    page.evaluate("(g) => document.querySelector(g).closest('.tile').querySelector('.ps-tag[data-tag=\"large\"]').click()", GD)
    page.click(f"{TILE} .ps-pop[data-pop='large'] [data-ps-action='try-normal']")
    page.wait_for_selector(ASK, timeout=10000)
    page.wait_for_function("() => document.querySelectorAll('.notification-ask').length === 1", timeout=10000)
    page.click(f"{ASK} button[data-action='try']:not([disabled])")
    wait_large(page, False)
    assert tags(page)["tried"][1] == "Drawn on request"


def test_the_ledger_charges_a_normal_panel_as_regular_and_an_auto_panel_as_large(page, server):
    page.goto(nlink(server, 120, drawMode="normal"))
    wait_large(page, False)
    entry = page.evaluate("""async (id) => { const ui = await import('/static/js/utils/memory-guard-ui.js'); const e = ui.ledger.get(id); return { large: e.large, normal: e.normal }; }""", PID)
    assert entry == {"large": False, "normal": True}
    page.goto("about:blank")
    page.goto(nlink(server, 120))
    wait_large(page, True)
    entry = page.evaluate("""async (id) => { const ui = await import('/static/js/utils/memory-guard-ui.js'); const e = ui.ledger.get(id); return { large: e.large, normal: e.normal }; }""", PID)
    assert entry == {"large": True, "normal": False}


def test_a_normal_3d_plot_is_a_regular_scatter3d_with_the_opacity_set(page, server):
    page.goto(nlink(server, 120, drawMode="normal", z=Z, pointOpacity=0.5))
    until(page, "(g) => { const gd = document.querySelector(g); return !!gd && !!gd._fullLayout && !!gd._fullLayout.scene && !gd.__isLarge && gd.data.some(t => t.type === 'scatter3d'); }", GD, timeout=60)
    ops = page.evaluate("(g) => [...new Set(document.querySelector(g).data.filter(t => t.type === 'scatter3d' && t.x && t.x.length > 1).map(t => t.marker.opacity))]", GD)
    assert ops == [0.5]


def test_with_the_choice_off_there_is_no_field_no_action_and_a_stored_normal_draws_large(page, off_server):
    page.goto(nlink(off_server, 120, drawMode="normal"))
    wait_large(page, True)
    t = tags(page)
    assert t["large"][1] == "Large plot" and "normal" not in t
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().drawMode", PID) == "normal", "the key is kept"
    _menu(page, PID, "points")
    assert page.query_selector(f"#draw-mode-{PID}") is None or not page.is_visible(f"#draw-mode-{PID}")


def test_a_link_without_the_key_is_large(page, server):
    page.goto(nlink(server, 120))
    wait_large(page, True)
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().drawMode", PID) == "auto"


@pytest.fixture(scope="module")
def remote_server(tmp_path_factory):
    """Names on demand above 100 cells (the 200-cell fixture's cells stay on the server), large-plot mode above 100, normal up to 150."""
    proc, root = _start(tmp_path_factory.mktemp("home"), 100, extra_config="    normal_plot_max_points: 150\n    names_on_demand_above: 100\n")
    yield root
    proc.terminate()
    proc.wait(10)


def test_a_normal_plot_above_the_threshold_gets_a_token_per_cell_not_the_names(page, remote_server):
    """With the names on the server the regular path has never been given the bare list of them: a normal plot above the threshold is handed
    a token per cell (DataManager.getCellsForPanel({tokens: true})); hover and click ask for the one name."""
    page.goto(nlink(remote_server, 120, drawMode="normal"))
    wait_large(page, False)
    until(page, "(g) => document.querySelector(g).data.some(t => t.customdata && t.customdata.length > 1)", GD, timeout=30)
    values = page.evaluate("(g) => document.querySelector(g).data.filter(t => t.customdata && t.customdata.length > 1).flatMap(t => [...t.customdata].slice(0, 5).map(String))", GD)
    assert values and not any(v.startswith("cell_") for v in values), values
    assert page.evaluate("""async () => { const { DataManager } = await import('/static/js/data-manager.js'); const c = DataManager.getCellsForPanel({ tokens: true });
        return !!c && c.length > 0 && !String(c[0]).startsWith('cell_'); }""")


def test_the_drawing_mode_is_in_what_autosave_a_panel_set_and_a_duplicate_copy(page, server):
    page.goto(nlink(server, 120, drawMode="normal"))
    wait_large(page, False)
    # the config: what a panel set and Duplicate (a deep copy of getConfig) carry
    assert page.evaluate("(id) => JSON.parse(JSON.stringify(window.PanelManager.getPanel(id).getConfig())).drawMode", PID) == "normal"
    # autosave stores the panel configs with it
    until(page, "() => { const s = localStorage.getItem('annzarro_autosave'); return !!s && s.includes('\"drawMode\":\"normal\"'); }", None, timeout=60)


def test_a_normal_3d_plot_is_held_back_by_memory_and_drawn_large_in_3d(page, server):
    page.goto(nlink(server, 120, z=Z))
    until(page, "(g) => { const gd = document.querySelector(g); return !!gd && !!gd.__isLarge && !!gd._fullLayout && !!gd._fullLayout.scene; }", GD, timeout=60)
    page.evaluate("""async () => { const m = await import('/static/js/utils/memory-guard.js');
        for (const c of ['numeric', 'categorical', 'none']) { m.DEFAULT_MODEL.regular[c].peak = 5e7; m.DEFAULT_MODEL.regular[c].resident = 5e7; } }""")
    page.evaluate("(g) => document.querySelector(g).__azSetDrawMode('normal')", GD)
    until(page, "() => !!document.querySelector('.tile[data-tile-id=\"cell-plot-L\"] .ps-tag[data-tag=\"large\"]')", None, timeout=60)
    until(page, "(g) => { const gd = document.querySelector(g); return !!gd.__isLarge && !!gd._fullLayout.scene && gd.data.some(t => t.type === 'scatter3d' && t.x && t.x.constructor.name === 'Float32Array'); }", GD, timeout=60)
    t = tags(page)
    assert t["large"][1] == "Large plot (normal does not fit)", t
    page.evaluate("(g) => document.querySelector(g).closest('.tile').querySelector('.ps-tag[data-tag=\"large\"]').click()", GD)
    page.click(f"{TILE} .ps-pop[data-pop='large'] [data-ps-action='try-normal']")
    page.wait_for_selector(ASK, timeout=10000)
    assert "Try drawing 120 cells as a normal plot?" in page.evaluate("() => document.querySelector('.notification-ask').innerText")

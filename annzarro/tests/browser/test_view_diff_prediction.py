"""The card's prediction against what opening does (design-0100-view-diff.md section 9, round trips 1 to 3).

Round trip 1: a view opened, captured, and compared with the view it was opened from and with its own capture: every panel is Unchanged and no
view row appears. Round trip 2: for each pair, read the card, open the view, and compare the panels' captured settings before and after through
the same `openedForm` the card uses: a panel the card calls Unchanged must be equal, one it calls Changed must differ (a row that says "chosen when it
opens" is the one exception). Round trip 3 is the closed table that a plot follows.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json

import pytest

from annzarro.tests.browser.test_what_will_change import (  # noqa: F401  (fixtures and helpers)
    CARD, DATA, P1, P2, T1, UMAP, link, nothing_ran, open_page, paste, plot, server, table, toast, view_of)
from annzarro.tests.browser.test_escape_titles import browser  # noqa: F401

GRP = {"type": "obs", "key": "grp", "column": ""}
T2 = "cell-table-T2"

# a panel of every type, as small as the store lets it be
NINE = {
    "cell-plot-A": {"x": UMAP(0), "y": UMAP(1), "z": None, "color": GRP},
    "gene-plot-B": {"z": None},
    "cell-table-C": {"columns": [GRP]},
    "gene-table-D": {"columns": [{"type": "var", "key": "_index", "column": ""}]},
    "cell-grouping-E": {"partitionings": [{"source": GRP}]},
    "cell-count-F": {"mode": "bar", "x": {"source": GRP}},
    "gene-signature-G": {"genes": ["G1"]},
    "gene-set-H": {},
    "cell-gene-I": {"cellAxis": GRP, "sections": [{"gene": "G1"}]},
}

IN_PAGE = """async ({ against }) => {
    const { diffViews } = await import('/static/js/utils/view-diff.js');
    const { SessionManager } = await import('/static/js/session-manager.js');
    await import('/static/js/panels/registrations.js');
    const { DataManager } = await import('/static/js/data-manager.js');
    const { fillFromDataset } = await import('/static/js/panels/plot-utilities/dataset-fill.js');
    const { storableSessionStyles } = await import('/static/js/utils/session-style.js');
    const { builtinStyle } = await import('/static/js/panels/plot-utilities/plot-aesthetics-menu.js');
    const structure = await DataManager.getDatasetStructure(DataManager.getCurrentDataset());
    // what the page hands the card (app/kept-filter.js): the dataset's own fill, the session's default look and the built-in one
    const pm = window.PanelManager;
    const sourceOrder = ['gene-table', 'gene-signature', 'cell-table'].flatMap(t => pm.getPanelsByType(t).map(p => p.getId()));
    const fill = (type, config) => fillFromDataset(type === 'gene-plot' ? 'genes' : 'cells', config, structure);
    const capture = SessionManager.captureView();
    const out = {};
    for (const [name, view] of [['link', against], ['capture', capture]]) {
        const d = diffViews({ dataset: 'x', view: capture, fill, sessionStyles: storableSessionStyles() || {}, siteStyle: builtinStyle(), sourceOrder }, { dataset: 'x', view });
        out[name] = { view: d.view, panels: d.panels.map(p => [p.id, p.status, p.changes.map(c => c.label)]), same: d.same };
    }
    out.configs = capture.layout.panelConfigs;
    return out;
}"""

# the settings of each panel before and after, compared through the card's own openedForm: which panel ids differ, and which only by a zoom
SAME_OPENED = """async ({ before, after, looks }) => {
    const { openedForm, compareOpened } = await import('/static/js/panels/schema/opened-form.js');
    const { builtinStyle } = await import('/static/js/panels/plot-utilities/plot-aesthetics-menu.js');
    // the page's look, as each side had it: the site's built-in look and the session's default look before and after the open (design 9, 11.2)
    const envOf = (table) => ({ siteDefaults: { style: builtinStyle() }, sessionStyle: (type) => (table && table[type]) || null });
    const out = {};
    for (const id of Object.keys(after)) {
        const type = id.replace(/-[^-]*$/, '');
        const found = compareOpened(type, openedForm(type, before[id] || {}, envOf(looks && looks.before)), openedForm(type, after[id] || {}, envOf(looks && looks.after)));
        out[id] = found.keys.length > 0 || !!found.zoom ? { keys: found.keys, zoom: found.zoom } : null;
    }
    return out;
}"""


STYLES = "async () => (await import('/static/js/utils/session-style.js')).storableSessionStyles() || {}"
CAPTURED = "async () => (await import('/static/js/session-manager.js')).SessionManager.captureView().layout.panelConfigs"


def link_of(root, store, open_ids, panels, **extra):
    """A link whose tiles are `open_ids` and whose settings are `panels` (an id with settings and no tile arrives closed)."""
    import base64
    import urllib.parse
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in open_ids],
                               "controlState": {i: True for i in open_ids}, "panelConfigs": panels}, **extra}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


def _settled(page):
    """The page has drawn what an open built: nothing is in flight and no plot is still being made."""
    page.wait_for_load_state("networkidle")
    page.wait_for_function("() => /\\d/.test(document.getElementById('cell-count').textContent)", timeout=60000)


def _the_card_has_its_second_drawing(page):
    """The card is drawn at once and once more when the dataset's own fill arrives: after that no row says "chosen when it opens" (the pairs here are on the open dataset)."""
    page.wait_for_function("() => { const c = document.querySelector('#open-link-card .change-card'); return !!c && !c.textContent.includes('chosen when it opens'); }", timeout=30000)


def _everything_settles(page, ids, timeout=90000):
    for i in ids:
        page.wait_for_selector(f".tile[data-tile-id='{i}']", timeout=timeout)
    _settled(page)


def test_round_trip_one_every_panel_type_opened_then_captured_is_unchanged_against_its_source_and_itself(server, browser):
    view = view_of({pid: {"id": pid, "title": pid, **cfg} for pid, cfg in NINE.items()})
    page, seen = open_page(browser, link(server, DATA["store"], {pid: {"id": pid, "title": pid, **cfg} for pid, cfg in NINE.items()}),
                           ready=f".tile[data-tile-id='{next(iter(NINE))}']")
    try:
        _everything_settles(page, NINE)
        got = page.evaluate(IN_PAGE, {"against": view})
        for name in ("link", "capture"):
            moving = [p for p in got[name]["panels"] if p[1] != "unchanged"]
            assert not moving, f"against the {name}: {json.dumps(moving)}; captured: {json.dumps({p[0]: got['configs'].get(p[0]) for p in moving})[:1500]}"
            assert got[name]["view"] == [], f"against the {name}: {got[name]['view']}"
    finally:
        page.close()


def test_round_trip_three_a_plot_that_follows_a_closed_table_with_another_filter_does_not_say_nothing_changes(server, browser):
    closed = lambda text: {"id": T2, "title": T2, "columns": [GRP], "searchText": text}   # noqa: E731
    follows = plot(P1, tableFilter=T2)
    page, seen = open_page(browser, link_of(server, DATA["store"], [P1], {P1: follows, T2: closed("a")}))
    try:
        paste(page, link_of(server, DATA["store"], [P1], {P1: follows, T2: closed("b")}))
        said = page.locator(f"{CARD} .change-card").text_content()
        assert "Nothing on screen changes." not in said, said
        assert "Follows" in said and "which changes" in said, said
        nothing_ran(page, seen)
    finally:
        page.close()


# (name, live panels (all open), incoming: (open ids, panels), what the card must say of P1, extra incoming view fields)
CHOOSER = {"x": UMAP(0), "y": UMAP(1), "z": None, "color": GRP, "equalAspect": True}
PAIRS = [
    ("probe 1: automatic size, incoming writes a size", {P1: plot(P1, autoPointSize=True)}, ([P1], {P1: plot(P1, pointSize=9)}), "changed"),
    ("probe 2: automatic opacity, incoming writes an opacity", {P1: plot(P1, autoPointOpacity=True)}, ([P1], {P1: plot(P1, pointOpacity=0.3)}), "changed"),
    ("probe 3: a chooser-made plot, incoming omits its axes", {P1: plot(P1, **CHOOSER)}, ([P1], {P1: {"id": P1, "title": P1, "z": None, "color": GRP}}), "unchanged"),
    ("probe 4a: a tile with no settings entry, live differs from a {}-built panel", {P1: plot(P1, title="Mine", hideNaN=True, pointSize=9, autoPointSize=False)}, ([P1], {}), "changed"),
    ("probe 4b: a tile with no settings entry, live is itself {}-built", None, ([P1], {}), "unchanged"),
    ("probe 8: a zoomed plot, incoming has no viewport", {P1: plot(P1, viewport2D={"xrange": [0, 1], "yrange": [0, 1]})}, ([P1], {P1: plot(P1)}), "changed"),
    ("pair 16: a plot writes a table that nothing has, live none", {P1: plot(P1, tableFilter="none")}, ([P1], {P1: plot(P1, tableFilter="cell-table-nothing")}), "unchanged"),
    ("pair 10: hideNaN on, incoming omits it", {P1: plot(P1, hideNaN=True)}, ([P1], {P1: plot(P1)}), "changed"),
]


@pytest.mark.parametrize("name,live,incoming,says", PAIRS, ids=[p[0].split(":")[0] for p in PAIRS])
def test_round_trip_two_the_card_predicts_what_opening_does(server, browser, name, live, incoming, says):
    open_ids, panels = incoming
    page, seen = open_page(browser, link(server, DATA["store"], live) if live is not None else link_of(server, DATA["store"], [P1], {}))
    try:
        before = page.evaluate(CAPTURED)
        look_before = page.evaluate(STYLES)
        paste(page, link_of(server, DATA["store"], open_ids, panels))
        _the_card_has_its_second_drawing(page)
        card = page.locator(f"{CARD} .change-card")
        moving = card.locator(f"li[data-status='changed'][data-panel-id='{P1}']").count()
        said = "changed" if moving else "unchanged"
        assert said == says, f"{name}: the card says {said}: {card.text_content()}"
        page.click("#open-link-open")
        toast(page, "Link opened")
        _settled(page)
        after = page.evaluate("async () => (await import('/static/js/session-manager.js')).SessionManager.captureView().layout.panelConfigs")
        differs = page.evaluate(SAME_OPENED, {"before": before, "after": {P1: after.get(P1, {})}, "looks": {"before": look_before, "after": page.evaluate(STYLES)}})[P1]
        why = json.dumps(differs)
        text = card.text_content() if card.count() else ""
        if says == "unchanged":
            assert not differs, f"{name}: called Unchanged, but opening changed {why}: {before.get(P1)} -> {after.get(P1)}"
        elif "chosen when it opens" not in text:
            assert differs, f"{name}: called Changed, but opening left it equal"
        nothing_ran(page, seen)
    finally:
        page.close()


def _split_link(root, store, direction, share, panels, **extra):
    import base64
    import urllib.parse
    tree = [{"type": "split", "direction": direction, "children": [{"type": "tile", "id": i} for i in panels],
             "panes": [{"percentage": share}, {"percentage": 100 - share}]}]
    view = {"v": 1, "layout": {"v": 1, "hierarchy": tree, "controlState": {}, "panelConfigs": panels}, **extra}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


def test_pair_eleven_another_arrangement_and_other_shares_is_one_layout_row_and_every_panel_unchanged(server, browser):
    panels = {P1: plot(P1, **CHOOSER), P2: plot(P2, **CHOOSER)}
    page, seen = open_page(browser, _split_link(server, DATA["store"], "horizontal", 30, panels), ready=f".tile[data-tile-id='{P2}']")
    try:
        before = page.evaluate(CAPTURED)
        look = page.evaluate(STYLES)
        paste(page, _split_link(server, DATA["store"], "vertical", 70, panels))
        card = page.locator(f"{CARD} .change-card")
        assert "Layout: arrangement changed" in card.text_content(), card.text_content()
        assert card.locator("li[data-status='changed']").count() == 0, card.text_content()
        page.click("#open-link-open")
        toast(page, "Link opened")
        _settled(page)
        after = page.evaluate("async () => (await import('/static/js/session-manager.js')).SessionManager.captureView().layout.panelConfigs")
        differs = page.evaluate(SAME_OPENED, {"before": before, "after": {i: after.get(i, {}) for i in panels}, "looks": {"before": look, "after": page.evaluate(STYLES)}})
        assert not any(differs.values()), differs
        nothing_ran(page, seen)
    finally:
        page.close()


def test_pair_seven_a_focus_the_link_writes_as_null_says_nothing_and_opening_keeps_the_focus(server, browser):
    page, seen = open_page(browser, link(server, DATA["store"], {P1: plot(P1)}, constants={"focusedGene": "G1"}))
    try:
        paste(page, link(server, DATA["store"], {P1: plot(P1)}, constants={"focusedGene": None}))
        assert "Focused gene" not in page.locator(f"{CARD} .change-card").text_content()
        page.click("#open-link-open")
        toast(page, "Link opened")
        _settled(page)
        focus = page.evaluate("async () => (await import('/static/js/session-manager.js')).SessionManager.captureView().constants.focusedGene")
        assert focus == "G1", focus
        nothing_ran(page, seen)
    finally:
        page.close()


def test_pair_twelve_a_default_look_cleared_by_a_link_without_one_changes_the_plot_on_default_only(server, browser):
    look = {"cell-plot": {"showGrid": False}}
    on_default = lambda pid: plot(pid, styleDefault=True, **CHOOSER)    # noqa: E731
    own = lambda pid: plot(pid, showGrid=False, **CHOOSER)               # noqa: E731
    page, seen = open_page(browser, link(server, DATA["store"], {P1: on_default(P1), P2: own(P2)}, sessionStyles=look), ready=f".tile[data-tile-id='{P2}']")
    try:
        paste(page, link(server, DATA["store"], {P1: on_default(P1), P2: own(P2)}))
        card = page.locator(f"{CARD} .change-card")
        assert "Default plot look" in card.text_content(), card.text_content()
        assert card.locator(f"li[data-status='changed'][data-panel-id='{P1}']").count() == 1, card.text_content()
        assert card.locator(f"li[data-status='changed'][data-panel-id='{P2}']").count() == 0, card.text_content()
        before, look = page.evaluate(CAPTURED), page.evaluate(STYLES)
        assert look.get("cell-plot", {}).get("showGrid") is False, look
        page.click("#open-link-open")
        toast(page, "Link opened")
        _settled(page)
        differs = page.evaluate(SAME_OPENED, {"before": before, "after": page.evaluate(CAPTURED), "looks": {"before": look, "after": page.evaluate(STYLES)}})
        assert differs[P1] and differs[P2] is None, differs   # the plot on Default took the look the link has; the one with its own look did not move
        nothing_ran(page, seen)
    finally:
        page.close()


def test_pair_five_a_plot_that_follows_an_open_table_with_another_filter_is_unchanged_and_the_table_is_changed(server, browser):
    follows = plot(P1, tableFilter=T1, **CHOOSER)
    page, seen = open_page(browser, link(server, DATA["store"], {P1: follows, T1: dict(table(T1), searchText="a")}), ready=f".tile[data-tile-id='{T1}']")
    try:
        paste(page, link(server, DATA["store"], {P1: follows, T1: dict(table(T1), searchText="b")}))
        card = page.locator(f"{CARD} .change-card")
        assert card.locator(f"li[data-status='changed'][data-panel-id='{T1}']").count() == 1, card.text_content()
        assert card.locator(f"li[data-status='changed'][data-panel-id='{P1}']").count() == 0, card.text_content()
        before, look = page.evaluate(CAPTURED), page.evaluate(STYLES)
        page.click("#open-link-open")
        toast(page, "Link opened")
        _settled(page)
        differs = page.evaluate(SAME_OPENED, {"before": before, "after": page.evaluate(CAPTURED), "looks": {"before": look, "after": look}})
        assert differs[T1] and not differs[P1], differs   # the table moved, the plot that follows it did not (its own settings are the same)
        nothing_ran(page, seen)
    finally:
        page.close()


GT = lambda tid: {"id": tid, "title": tid, "columns": [{"type": "var", "key": "_index", "column": ""}]}   # noqa: E731
GS = "gene-set-H"


def _tables_of(page, ids):
    return page.evaluate("async (ids) => { const m = await import('/static/js/session-manager.js'); const c = m.SessionManager.captureView().layout.panelConfigs;"
                         " return Object.fromEntries(ids.map(i => [i, c[i] && c[i].tableFilter])); }", ids)


def test_pair_thirteen_a_gene_set_following_t1_against_a_link_that_omits_the_key_and_brings_t1_is_unchanged(server, browser):
    page, seen = open_page(browser, link_of(server, DATA["store"], [GS, "gene-table-T1"], {GS: {"id": GS, "tableFilter": "gene-table-T1"}, "gene-table-T1": GT("gene-table-T1")}),
                           ready=".tile[data-tile-id='gene-table-T1']")
    try:
        paste(page, link_of(server, DATA["store"], [GS, "gene-table-T1"], {GS: {"id": GS}, "gene-table-T1": GT("gene-table-T1")}))
        card = page.locator(f"{CARD} .change-card")
        assert card.locator(f"li[data-status='changed'][data-panel-id='{GS}']").count() == 0, card.text_content()
        page.click("#open-link-open")
        toast(page, "Link opened")
        _settled(page)
        assert _tables_of(page, [GS])[GS] == "gene-table-T1"
        nothing_ran(page, seen)
    finally:
        page.close()


def test_pair_fourteen_the_link_lists_t2_before_t1_so_the_gene_set_changes_its_input_table(server, browser):
    page, seen = open_page(browser, link_of(server, DATA["store"], [GS, "gene-table-T1", "gene-table-T2"],
                                            {GS: {"id": GS, "tableFilter": "gene-table-T1"}, "gene-table-T1": GT("gene-table-T1"), "gene-table-T2": GT("gene-table-T2")}),
                           ready=".tile[data-tile-id='gene-table-T2']")
    try:
        paste(page, link_of(server, DATA["store"], [GS, "gene-table-T2", "gene-table-T1"], {GS: {"id": GS}, "gene-table-T1": GT("gene-table-T1"), "gene-table-T2": GT("gene-table-T2")}))
        changed = page.locator(f"{CARD} .change-card li[data-status='changed'][data-panel-id='{GS}']")
        assert changed.count() == 1 and "Input table" in changed.inner_text(), page.locator(f"{CARD} .change-card").text_content()
        page.click("#open-link-open")
        toast(page, "Link opened")
        _settled(page)
        assert _tables_of(page, [GS])[GS] == "gene-table-T2"
        nothing_ran(page, seen)
    finally:
        page.close()


def test_pair_fifteen_a_table_the_open_closes_is_picked_by_the_gene_set_the_link_brings(server, browser):
    page, seen = open_page(browser, link_of(server, DATA["store"], ["gene-table-T9"], {"gene-table-T9": GT("gene-table-T9")}), ready=".tile[data-tile-id='gene-table-T9']")
    try:
        incoming = link_of(server, DATA["store"], [GS], {GS: {"id": GS}})
        paste(page, incoming)
        card = page.locator(f"{CARD} .change-card")
        assert card.locator(f"li[data-status='new'][data-panel-id='{GS}']").count() == 1, card.text_content()
        page.click("#open-link-open")
        toast(page, "Link opened")
        _settled(page)
        assert _tables_of(page, [GS])[GS] == "gene-table-T9"
        paste(page, incoming)
        assert "Nothing on screen changes." in page.locator(f"{CARD} .change-card").text_content()
        nothing_ran(page, seen)
    finally:
        page.close()


def test_probe_nine_an_old_look_key_under_the_default_look_is_not_read_and_opening_changes_nothing(server, browser):
    own = lambda extra: plot(P1, styleDefault=True, **CHOOSER, **extra)   # noqa: E731
    page, seen = open_page(browser, link(server, DATA["store"], {P1: own({})}))
    try:
        before, look = page.evaluate(CAPTURED), page.evaluate(STYLES)
        paste(page, link(server, DATA["store"], {P1: own({"showGrid": False, "bgColor": "#ff0000"})}))
        _the_card_has_its_second_drawing(page)
        card = page.locator(f"{CARD} .change-card")
        assert card.locator(f"li[data-status='changed'][data-panel-id='{P1}']").count() == 0, card.text_content()
        page.click("#open-link-open")
        toast(page, "Link opened")
        _settled(page)
        differs = page.evaluate(SAME_OPENED, {"before": before, "after": page.evaluate(CAPTURED), "looks": {"before": look, "after": page.evaluate(STYLES)}})
        assert not differs[P1], differs
        nothing_ran(page, seen)
    finally:
        page.close()


def test_when_the_structure_request_fails_the_first_drawing_stays_and_nothing_throws(server, browser):
    from annzarro.tests.browser.waits import expect_stays
    page, seen = open_page(browser, link(server, DATA["store"], {P1: plot(P1, **CHOOSER)}))
    try:
        # the page's own copy of the structure is dropped so the card has to ask for it; the request is then refused
        page.evaluate("async () => (await import('/static/js/cache-manager.js')).CacheManager.clear()")
        page.route("**/data/dataset_structure*", lambda route: route.abort())
        paste(page, link_of(server, DATA["store"], [P1], {P1: {"id": P1, "title": P1, "z": None, "color": GRP}}))
        card = page.locator(f"{CARD} .change-card")
        assert "chosen when it opens" in card.text_content(), card.text_content()
        expect_stays(lambda: "chosen when it opens" in card.text_content() or (_ for _ in ()).throw(AssertionError("the first drawing was lost")),
                     "a request that fails sends no event to wait on: the first drawing must simply stay", page=page, seconds=1.5)
        assert not seen["errors"], seen["errors"]
        page.unroute("**/data/dataset_structure*")
    finally:
        page.close()

"""A file written anew with its genes in another order: while the gene table's new rows are on their way, and after its Cancel, no reader takes
a gene by the place its row had: a plot by its filter, a score of its genes, Gene Set Analysis. Afterwards each has the genes that pass, by name.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import copy
import os
import re
import shutil

import pytest

from annzarro.tests.browser import test_condition_names as _names
from annzarro.tests.browser.test_condition_names import DATA, page  # noqa: F401 (fixture)
from annzarro.tests.browser.test_condition_other_cells import READY, browser  # noqa: F401 (fixture)
from annzarro.tests.browser.test_gene_score_plots import _url
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.test_table_values_and_their_rows import CANCEL, own_file  # noqa: F401 (fixture)
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.core import grouping_store as gstore

TG, GP, GS, CP = "gene-table-T", "gene-plot-G", "gene-set-S", "cell-plot-C"
DUE = [name for name in DATA.var_names if "1" in name]


def _axis(kind, key, column=""):
    return {"type": kind, "key": key, "column": column}


CONFIGS = {
    TG: {"id": TG, "title": "Genes with a one", "columns": [_axis("var", "gene_name")], "searchBuilderConfig": {"logic": "AND", "criteria": [
        {"data": "gene_name", "origData": "var_gene_name_main", "condition": "contains", "type": "string", "value": ["1"]}]}},
    GP: {"id": GP, "title": "Genes", "x": _axis("layer", "logged", gstore.cell(0)), "y": _axis("layer", "logged", gstore.cell(1)), "color": {"type": "none"},
         "tableFilter": TG, "removeNonTableEntries": True},
    GS: {"id": GS, "title": "Analysis", "tableFilter": TG, "autoUpdate": False},
    CP: {"id": CP, "title": "Cells", "x": _axis("obs", "pseudotime"), "y": _axis("obs", "depth"), "color": _axis("gene-score", TG)},
}
#: the genes drawn, what Gene Set Analysis has of the table, and whether the score's plot has colors
SEEN = """([gp, gs, cp]) => { const of = (id) => document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`)?.data || [];
    const source = window.PanelManager.getPanel(gs)._debugState().source;
    return { drawn: of(gp).filter((t) => !/Focused/.test(t.name || '')).flatMap((t) => Array.from(t.customdata || [])).map((v) => String(Array.isArray(v) ? v[0] : v)).sort(),
             source: [source.status, source.count, source.hash], colored: of(cp).some((t) => Array.isArray(t.marker?.color) || ArrayBuffer.isView(t.marker?.color)) }; }"""
WHOLE = "([ids, due]) => { const s = (" + SEEN + ")(ids); return s.colored && s.source[0] === 'open' && s.source[1] === due.length && JSON.stringify(s.drawn) === JSON.stringify(due); }"


def _turned():
    data = copy.copy(DATA)
    data.var_names = DATA.var_names[::-1]
    for name in ("x", "logged", "counts"):
        setattr(data, name, getattr(DATA, name)[:, ::-1].copy())
    return data


@pytest.mark.parametrize("then", ["it comes", "canceled", "the genes are held"])
def test_no_reader_takes_a_gene_by_the_place_its_row_had(page, own_file, monkeypatch, then):  # noqa: F811
    held, on, scored, store, ids = [], [False], [], str(own_file[1]), [GP, GS, CP]
    listed = then == "the genes are held"           # the list itself: the page has its new cells then, and no genes
    page.route("**/api/v1/data/**", lambda r: held.append(r) if on[0] and ("/data/genes" in r.request.url if listed else "/data/var?" in r.request.url and "gene_name" in r.request.url)
               else r.continue_())
    page.on("request", lambda r: scored.append(set(re.findall(r"GENE\d{3}", r.url + (r.post_data or "")))) if "score" in r.url or "score" in (r.post_data or "") else None)
    files = []
    page.on("download", lambda d: files.append(d))
    page.goto(_url(own_file, [TG, GP, GS, CP], CONFIGS), wait_until="commit")
    until(page, WHOLE, [ids, DUE])
    stood = page.evaluate(SEEN, ids)
    first = page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.getGenes()[0]")
    monkeypatch.setattr(_names, "DATA", _turned() if first == DATA.var_names[0] else DATA)
    _names._store(store + ".new")
    os.rename(store, store + ".old")
    os.rename(store + ".new", store)
    shutil.rmtree(store + ".old")
    on[0] = True
    page.click("#refresh-dataset")
    if not listed:
        until(page, "async (was) => (await import('/static/js/data-manager.js')).DataManager.getGenes()[0] !== was", first)

    def right():
        now = page.evaluate(SEEN, ids)
        wrong = {"drawn": sorted(set(now["drawn"]) - set(DUE)), "source": now["source"] if now["source"][1] and now["source"][2] != stood["source"][2] else [],
                 "scored": [sorted(names - set(DUE)) for names in scored if names - set(DUE)]}
        if any(wrong.values()):
            raise AssertionError((wrong, now["source"], len(now["drawn"])))
        return True
    for _ in range(4000):
        if held:
            break
        right()
        page.evaluate("() => new Promise((r) => requestAnimationFrame(r))")
    assert held
    page.evaluate("([ids, id]) => { for (const pid of ids) window.PanelManager.getPanel(pid).onDataUpdate('tableFiltered', { id }); }", [ids, TG])
    expect_stays(right, "a gene by its old place would come by itself, at no event of the table", page=page)
    if listed:
        page.evaluate("(id) => document.dispatchEvent(new CustomEvent('exportTableToCsv', { detail: { id } }))", TG)
        expect_stays(lambda: not files, "a file of the old rows would come by itself", page=page)
    if then == "canceled":
        page.evaluate(CANCEL, TG)
        until(page, READY)
        expect_stays(right, "a gene by its old place would come by itself, at no event of the table", page=page)
        for pid in (GP, GS):
            try:
                until(page, "(t) => /shows the genes read before/.test(document.querySelector(t).textContent)", f'.tile[data-tile-id="{pid}"]')
            except AssertionError as error:
                raise AssertionError((pid, page.inner_text(f'.tile[data-tile-id="{pid}"]')[:900])) from error
    on[0] = False
    for route in held:
        try:
            route.continue_()
        except Exception:  # noqa: BLE001 -- the page gave this one up
            pass
    if then == "canceled":
        tag = f"[data-coverage-for$='-for-table-container-{TG}']"
        page.click(f"{tag} .ps-tag[data-tag='cancelled']")
        page.click(f"{tag} .ps-pop[data-pop='cancelled'] [data-ps-action='redraw']")
    until(page, WHOLE, [ids, DUE])
    right()
    assert page.evaluate(SEEN, ids)["source"] == stood["source"]


def test_a_filter_on_a_column_of_genes_that_failed_is_applied_after_a_refresh(page, own_file):  # noqa: F811
    failing = [1]
    page.route("**/api/v1/data/var?*", lambda r: r.fulfill(status=500, json={"detail": "made to fail"}) if failing and "gene_name" in r.request.url else r.continue_())
    page.goto(_url(own_file, [TG, GP], CONFIGS), wait_until="commit")
    held = f"() => !!document.querySelector('#table-container-{TG}.az-score-held, #table-container-{TG} .az-score-held')"
    until(page, held)
    until(page, READY)
    failing.clear()
    page.click("#refresh-dataset")
    until(page, """([gp, due]) => { const drawn = (document.querySelector(`.tile[data-tile-id="${gp}"] .js-plotly-plot`)?.data || []).filter((t) => !/Focused/.test(t.name || ''))
        .flatMap((t) => Array.from(t.customdata || [])).map((v) => String(Array.isArray(v) ? v[0] : v)).sort(); return JSON.stringify(drawn) === JSON.stringify(due); }""", [GP, DUE])
    assert not page.evaluate(held), "the table shows its rows"

"""
What the Gene Set panel says of genes, as an agent is told it while Values is off and the dataset's names cannot be read.

The records come from the real page; the server's own functions then withhold the set's texts. A gene may have a short name, a number,
or a word the page uses itself (SET and WAS are genes), so the page writes a gene in a sentence in quotes, where it is always found.
"""
import json
import os
import re
import shutil

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_gene_set_panel as gsp  # noqa: E402
from annzarro.tests.browser.test_memory_guard import DATA_DIR, _serve  # noqa: E402

NAMES = {"GENE003": "F2", "GENE004": "SET", "GENE005": "1234", "GENE006": "WAS"}


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    import zarr
    data = tmp_path_factory.mktemp("data")
    path = str(data / "fixture_small.zarr")
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), path)
    arrays = {k: zarr.open_array(f"{path}/var/{k}", mode="r+") for k in ("_index", "gene_name")}     
    index = [NAMES.get(str(n), str(n)) for n in arrays["_index"][:]]
    arrays["_index"][:] = np.array(index, dtype=object)
    arrays["gene_name"][:] = np.array(["" if n in NAMES.values() else n for n in index], dtype=object)
    from annzarro.core import get_reader
    assert get_reader(path).get_cell_gene_names(path, "genes")[3:7] == ["F2", "SET", "1234", "WAS"]
    root, proc = _serve(tmp_path_factory, data_dir=str(data))
    yield root, path
    proc.terminate()
    proc.wait(10)


def _settled_records(page):
    page.evaluate("() => window.annzarroHeadless.settled(['gene-set-G', 'gene-table-A'], { timeoutMs: 8000 })")
    return page.evaluate("() => window.annzarroHeadless.inspect()")


def _told(document, path, records, monkeypatch):
    """The records as an agent without Values has them from a proposal: the server's own functions, in their order."""
    from annzarro.agent import check, names_cache
    from annzarro.core import names_gateway
    from annzarro.server.agent import told, view_form

    def refuse(*a, **k):
        raise names_gateway.NotRead("remote", names_gateway.Cause.REMOTE)
    monkeypatch.setattr(names_cache, "names", refuse)
    checked = check.check_document(document, check.DatasetFacts.read(path), values=False, stored=True)
    pairs = told.make(document, told.redaction(checked))["pairs"]
    say = told.teller(pairs)
    return pairs, view_form.panel_records({k: told.record({f: r.get(f) for f in ("state", "message", "coverage", "notices")}, say) for k, r in records.items()})


@pytest.mark.parametrize("gene", ["F2", "SET", "1234"])
def test_a_focused_gene_without_an_id(site, gene, monkeypatch):
    root, path = site
    monkeypatch.setattr(gsp, "STORE", path)
    gs = {"autoUpdate": True, "idColumn": "gene_name"}
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        context, page, services, errors = gsp._open(browser, root)
        link = gsp._link(root, gs=gs, focus=gene)
        page.goto(link)
        gsp._ready(page)
        gsp.until(page, "() => { const r = window.PanelManager.getPanel('gene-set-G')._debugState().runs['mygene-card']; return r && r.status === 'error'; }")
        records = _settled_records(page)
        browser.close()
    view = {"constants": {"focusedGene": gene, "taxonomyId": "9606"}, "layout": {"hierarchy": [], "panelConfigs": {
        "gene-table-A": {"id": "gene-table-A", "title": "Gene Table 1"}, "gene-set-G": {"id": "gene-set-G", "title": "Gene Set Analysis 1", **gs}}}}
    pairs, got = _told({"name": "s", "view": view}, path, records, monkeypatch)
    assert gene in pairs, "control: the gene is withheld"
    assert "has no value in the ID column" in json.dumps(records["gene-set-G"]), "control: the page reports the sentence"
    said = json.dumps(got["gene-set-G"])
    assert "has no value in the ID column" in said and not re.search(rf"\b{gene}\b", said), said


def test_a_list_of_missing_genes(site, monkeypatch):
    """STRING knows every gene but four; their names are F2, SET, 1234 and WAS."""
    root, path = site
    monkeypatch.setattr(gsp, "STORE", path)
    from annzarro.core import get_reader
    genes = get_reader(path).get_cell_gene_names(path, "genes")
    gs = {"autoUpdate": False, "idColumn": "_index", "idType": "symbol",
          "sections": {i: {"visible": i == "string-enrichment", "params": {}} for i in gsp.VISIBLE}}
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        context, page, services, errors = gsp._open(browser, root)
        services.bodies["string-ids"] = json.dumps([{"queryItem": g, "queryIndex": i, "stringId": f"9606.ENSP{i:011d}", "ncbiTaxonId": 9606,
                                                     "taxonName": "Homo sapiens", "preferredName": g, "annotation": ""}
                                                    for i, g in enumerate(sorted(genes)) if g not in NAMES.values()])
        page.goto(gsp._link(root, gs=gs, search="", focus="F2"))
        gsp._ready(page)
        page.click(f"{gsp.GS} .gs-run")
        page.locator(f"{gsp.GS} .gs-consent:not([hidden]) button").filter(has_text=re.compile("Allow|Send")).first.click()
        gsp.until(page, "() => { const r = window.PanelManager.getPanel('gene-set-G')._debugState().runs; return Object.values(r).every((x) => x.status !== 'loading') && r['string-enrichment'].status !== 'idle'; }")
        records = _settled_records(page)
        browser.close()
    view = {"constants": {"focusedGene": "F2"}, "layout": {"hierarchy": [], "panelConfigs": {
        "gene-table-A": {"id": "gene-table-A", "title": "Gene Table 1"},
        "cell-plot-a": {"id": "cell-plot-a", "title": "SET"}, "cell-plot-b": {"id": "cell-plot-b", "title": "1234"}, "cell-plot-c": {"id": "cell-plot-c", "title": "WAS"},
        "gene-set-G": {"id": "gene-set-G", "title": "Gene Set Analysis 1", **gs}}}}
    pairs, got = _told({"name": "s", "view": view}, path, records, monkeypatch)
    assert all(n in pairs for n in NAMES.values()), "control"
    assert "1234" in json.dumps(records["gene-set-G"]), "control: the page reports the list"
    said = json.dumps(got["gene-set-G"])
    assert "not found by the service" in said and not [n for n in NAMES.values() if re.search(rf"\b{n}\b", said)], said

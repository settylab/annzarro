"""What is given by hand on one of three datasets is shown on that one only, whichever way the user goes between them.

A name that two datasets keep apart can still reach a third: the settings must say whose names they hold also where none is in use.
The datasets of test_names_of_another_dataset.py; the third has the file name of the first, in another folder."""
import copy
import json
import shutil
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_gene_set_panel as gene_set  # noqa: E402
from annzarro.tests.browser.test_names_of_another_dataset import GROUPING, NOTICE, PLOT, _open, _view, page, served  # noqa: E402,F401
from annzarro.tests.browser.test_set_and_column_names_of_another_dataset import (LEIDEN, STAT, TABLE, _count, _formula, _sets,  # noqa: E402
                                                                                 _table)
from annzarro.tests.browser.table_columns import SURFACE, apply_columns, open_columns, wait_table_ready  # noqa: E402
from annzarro.tests.e2e.dsb_servers import start  # noqa: E402
from annzarro.tests.ui_helpers import open_dataset  # noqa: E402

SCORE = {"source": {"type": "obs", "key": "score"}, "binning": {"method": "quantile", "bins": 4}}


def _grouping(**settings):
    view = _view()
    config = view["layout"]["panelConfigs"][GROUPING]
    config.pop("groupOverrides")
    config.update(settings)
    return GROUPING, PLOT, view


def _override(label, key, **more):
    return {"groupOverrides": [{"name": "1", "label": label, "key": [key], **more}]}


def _of(panel, view):
    return panel, panel, view


#: kind: (the panel, the panel that shows it, the view without a name), and what gives the panel's settings a name
KINDS = {
    "groups": (_grouping(), lambda c, name: _override(name, "c:1")),
    "quantile-groups": (_grouping(partitionings=[SCORE]), lambda c, name: _override(name, "bin:1")),
    "levels-and-colors": (_grouping(), lambda c, name: {"partitionings": [{**c["partitionings"][0], "labels": {"c:1": name},
                                                                          "colors": {"overrides": {"c:1": "#ff0000"}}}]}),
    "places": (_grouping(), lambda c, name: {**_override(name, "c:1"), "order": {"rule": "name", "anchors": [{"key": ["c:1"], "at": 0, "name": name}]}}),
    "venn": (_of(*_sets("venn")), lambda c, name: {"sets": [{**c["sets"][0], "name": name}, *c["sets"][1:]]}),
    "upset": (_of(*_sets("upset")), lambda c, name: {"sets": [{**c["sets"][0], "name": name}, *c["sets"][1:]]}),
    "bars": (_of(*_count(mode="bars", x={"source": LEIDEN})), lambda c, name: {"x": {**c["x"], "labels": {"c:1": name}}}),
    "column": (_of(*_table([STAT])), lambda c, name: {"columns": [{**c["columns"][0], "name": name}]}),
    "formula": (_of(*_table([STAT, _formula("[1: mean \u00b7 X] * 2")])), lambda c, name: {"columns": [c["columns"][0], {**c["columns"][1], "name": name}]}),
}

#: The names of ``names`` that the panel shows now; null while it is not drawn or the page is busy.
SHOWN = """([id, names]) => {
    const tile = document.querySelector(`.tile[data-tile-id="${id}"]`), plot = tile && tile.querySelector('.js-plotly-plot');
    if (!tile || document.body.hasAttribute('data-az-busy')) return null;
    const words = plot ? [...[...plot.querySelectorAll('svg text')].map((t) => t.textContent), ...(plot._fullData || []).map((t) => t.name || '')]
        : [...tile.querySelectorAll('.dataTables_scrollHead th')].map((h) => h.textContent);
    return words.length > 1 ? names.filter((n) => words.some((w) => w.includes(n))) : null; }"""


def _config(page, panel):
    return page.evaluate("(id) => JSON.parse(JSON.stringify(window.PanelManager.getPanel(id).getConfig()))", panel)


def _give(page, panel, named, name):
    if panel == TABLE:                  # its last column, on the card in the table's list of columns
        wait_table_ready(page, panel)
        open_columns(page, panel)
        card = page.locator(f"{SURFACE} .az-card").last
        card.locator(".az-card__title").dblclick()
        box = card.locator(".az-card__rename-input")
        box.fill(name)
        box.press("Enter")
        apply_columns(page, panel)
        return
    config = _config(page, panel)
    page.evaluate("([id, c]) => window.PanelManager.getPanel(id).updateConfig(c)", [panel, {**config, **named(config, name)}])


def _held(page, panel, names):
    """The names in use in the panel's settings, without those it keeps for other datasets."""
    config = _config(page, panel)
    config.pop("namesOf", None)
    return [n for n in names if n in json.dumps(config)]


@pytest.mark.parametrize("start_with", ["a-switch", "a-link"])
@pytest.mark.parametrize("kind", KINDS)
def test_every_dataset_shows_the_name_given_on_it_and_no_other(page, served, kind, start_with):
    base, a, b = served
    third = str(Path(a).parent / "sub" / "a.zarr")
    (panel, shows, view), named = copy.deepcopy(KINDS[kind][0]), KINDS[kind][1]
    names = ["Name on a", "Name on b", "Name on c"]
    given = {}

    def expect(path):
        wanted = [given[path]] if path in given else []
        page.wait_for_function(f"([id, names, wanted]) => JSON.stringify(({SHOWN})([id, names])) === JSON.stringify(wanted)",
                               arg=[shows, names, wanted], timeout=30000)
        assert _held(page, panel, names) == wanted, path

    def go(path):
        open_dataset(page, path)
        expect(path)

    config = view["layout"]["panelConfigs"][panel]
    config.update(named(config, names[0]))
    given[a] = names[0]
    if start_with == "a-link":
        _open(page, base, b, {**view, "store": {"path": "a.zarr", "name": "a.zarr"}})
        page.locator(NOTICE).wait_for(timeout=30000)
        given.pop(a)                    # the link names its dataset by the short path, another spelling than the one opened below
        expect(b)
    else:
        _open(page, base, a, view)
        expect(a)
        go(b)
    go(third)
    _give(page, panel, named, names[2])
    given[third] = names[2]
    expect(third)
    go(b)                               # no name was given here: none is shown
    _give(page, panel, named, names[1])
    given[b] = names[1]
    expect(b)
    go(third)
    if start_with == "a-switch":
        go(a)
    go(b)


def test_undo_over_three_datasets_brings_no_name_of_another(page, served):
    base, a, b = served
    third = str(Path(a).parent / "sub" / "a.zarr")
    panel, shows, view = copy.deepcopy(KINDS["groups"][0])
    view["layout"]["panelConfigs"][panel].update(_override("Name on a", "c:1"))
    factor = "(id) => window.PanelManager.getPanel(id).addFactor({source: {type: 'obs', key: 'leiden'}})"
    undo = "(id) => window.PanelManager.getPanel(id).undo()"
    _open(page, base, a, view)
    page.wait_for_function(f"([id, n]) => (({SHOWN})([id, n]) || []).length === 1", arg=[shows, ["Name on a"]], timeout=30000)
    page.evaluate(factor, panel)
    for path in (b, third):
        open_dataset(page, path)
        page.evaluate(factor, panel)
    for _ in range(3):                  # the last step was made on the first dataset
        page.evaluate(undo, panel)
        assert _held(page, panel, ["Name on a"]) == []
    open_dataset(page, a)
    assert _held(page, panel, ["Name on a"]) == ["Name on a"]


def test_a_chosen_species_stays_with_its_dataset_over_three(tmp_path_factory):
    data = gene_set._species_stores(tmp_path_factory)
    for name in ("first.zarr", "symbols.zarr"):
        shutil.copytree(gene_set.STORE, data / name)
    base, proc = start(tmp_path_factory.mktemp("home"), data)
    says = "([sel, word]) => { const f = document.querySelector(sel); return !!f && f.value.includes(word); }"
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            context, page, services, errors = gene_set._open(browser, base)
            page.goto(gene_set._species_link(base, data / "first.zarr", taxonomy="10116"))
            gene_set._ready(page)
            gene_set.until(page, says, [gene_set.SPECIES_FIELD, "Rattus"])
            for name, word, species in (("mouse_ens", "Mus musculus", "10090"), ("symbols", "not checked", "9606"), ("mouse_ens", "Mus musculus", "10090"),
                                        ("symbols", "not checked", "9606")):
                open_dataset(page, str(data / f"{name}.zarr"))
                gene_set._ready(page)
                gene_set.until(page, says, [gene_set.SPECIES_FIELD, word])
                assert gene_set._taxonomy(page)[0] == species, name
            assert not errors, errors
            browser.close()
    finally:
        proc.terminate()
        proc.wait(20)

"""Review probes (tool round 4) of Q65 (a): without Values no cell name (a value of the obs index) appears anywhere in ``plot_spec``'s answer
or in the check's. Each test asserts the correct behaviour: it fails on a leak, at the leak assertion."""
import json
import logging

import pytest

from annzarro.agent.check import check_panel_set
from annzarro.agent.plotspec.answer import plot_spec
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module

ZZ = "cell_0042"          # a cell name of the test store (the names are read from the dataset: a made-up one is not a cell name)
REAL = "cell_0007"        # a cell name of the test store (store.py: ``cell_{i:04d}``)


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("tool4q65") / "plot.zarr")


def cell_table(columns=None, **more):
    return case_module.panel_set("p", {
        "cell-table-a": {"id": "cell-table-a", "columns": columns or [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True, **more},
        "cell-plot-c": {"id": "cell-plot-c", **case_module.umap(), "tableFilter": "cell-table-a"}})


def where_in(answer, name):
    """The JSON paths of ``answer`` whose key or string value holds ``name``."""
    out = []

    def walk(v, path):
        if isinstance(v, dict):
            for k, x in v.items():
                if isinstance(k, str) and name in k:
                    out.append(path + "/{key}" + k)
                walk(x, f"{path}/{k}")
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(x, f"{path}/{i}")
        elif isinstance(v, str) and name in v:
            out.append(path)
    walk(answer, "")
    return out


def assert_no_name(doc, store, names=(ZZ, REAL)):
    ref = store_module.store_set(store, doc)               # only a stored set is redacted (ruling J4b-r2): the document is the dataset's own set
    spec = plot_spec(store, ref, values=False)
    checked = check_panel_set(store, ref, values=False).as_dict()
    for name in names:
        assert where_in(spec, name) == [], ("plot_spec", name, where_in(spec, name))
        assert where_in(checked, name) == [], ("check", name, where_in(checked, name))


# ------------------------------------------------------------------------------------------------ criteria

@pytest.mark.parametrize("name", [ZZ, REAL])
def test_a_criterion_on_a_listed_columns_key_whose_title_is_the_index_names_cells(store, name):
    """rows.py:300-301: the DATA column is the LAST column titled ``data``: ``data: "Cell ID"`` tests the cell names even when ``origData`` is a
    listed column's key; elements.py:_scrub_group keeps ``value`` on ``origData in known`` alone."""
    criterion = {"condition": "=", "data": "Cell ID", "origData": "obs_population_main", "type": "string", "value": [name]}
    assert_no_name(cell_table(searchBuilderConfig={"logic": "AND", "criteria": [criterion]}), store, (name,))


def test_a_criterion_on_a_listed_column_of_the_index_names_cells(store):
    """A listed column that IS the obs index (``{"type": "obs", "key": "_index"}``): its key ``obs__index_main`` is in ``known``."""
    criterion = {"condition": "=", "data": "_index", "origData": "obs__index_main", "type": "string", "value": [ZZ]}
    doc = cell_table(columns=[{"type": "obs", "key": "population"}, {"type": "obs", "key": "_index"}],
                     searchBuilderConfig={"logic": "AND", "criteria": [criterion]})
    assert_no_name(doc, store, (ZZ,))


@pytest.mark.parametrize("extra", ["value1", "value2", "note"])
def test_a_criterion_key_other_than_value_is_not_copied(store, extra):
    """_scrub_group drops only ``value``: any other key of a criterion on the cell names is copied as written."""
    criterion = {"condition": "=", "data": "Cell ID", "origData": "_index", "type": "string", "value": ["x"], extra: ZZ}
    assert_no_name(cell_table(searchBuilderConfig={"logic": "AND", "criteria": [criterion]}), store, (ZZ,))


def test_a_criteria_entry_that_is_not_an_object_is_not_copied(store):
    """_scrub_group appends a non-dict criterion as is."""
    assert_no_name(cell_table(searchBuilderConfig={"logic": "AND", "criteria": [ZZ]}), store, (ZZ,))


def test_a_search_text_that_is_not_a_string_is_withheld(store):
    """_without_cell_names withholds ``searchText`` only when it is a non-empty str."""
    assert_no_name(cell_table(searchText=[ZZ]), store, (ZZ,))


# ------------------------------------------------------------------------------------------------ columns that name a cell

def test_a_table_column_of_an_obsp_row_does_not_name_its_cell(store):
    """A Cell Table column ``{"type": "obsp", "key": ..., "column": <cell>}``: _take_source withholds ``column``, but ``column_key`` (the
    ``columns`` map, and a column node's label when two columns share a key) carries it."""
    doc = cell_table(columns=[{"type": "obs", "key": "population"}, {"type": "obsp", "key": "L", "column": ZZ},
                              {"type": "obsp", "key": "L", "column": REAL}])
    assert_no_name(doc, store)


@pytest.mark.parametrize("locked", [False, True])
def test_a_gene_plot_colour_of_one_cell_does_not_name_it(store, locked):
    """A Gene Plot colour by a layer's cell (``layer`` names a cell for a genes panel): the column is a cell name."""
    doc = case_module.panel_set("p", {"gene-plot-a": {"id": "gene-plot-a", "x": {"type": "varm", "key": "PCs", "column": "0"},
                                                      "y": {"type": "varm", "key": "PCs", "column": "1"},
                                                      "color": {"type": "layer", "key": "X", "column": ZZ, "locked": locked}}})
    assert_no_name(doc, store, (ZZ,))


# ------------------------------------------------------------------------------------------------ the view and the keys that hold names

def test_a_subset_condition_on_the_cell_names_does_not_name_them(store):
    """``view.subset.where`` on ``_index``: build._subset copies ``where`` as written into ``view.subset``."""
    doc = cell_table()
    doc["view"]["subset"] = {"where": [{"col": "_index", "op": "in", "values": [ZZ, REAL]}]}
    assert_no_name(doc, store)


def test_the_focused_cell_and_the_row_hints_do_not_name_cells(store):
    doc = cell_table()
    doc["view"]["constants"] = {"focusedCell": ZZ, "cellRows": {ZZ: 3, REAL: 7}}
    assert_no_name(doc, store)


def test_the_kept_selections_of_a_table_do_not_name_cells(store):
    doc = cell_table(currentEntries=[ZZ], filteredCells=[REAL], closedSelection={ZZ: True, "rows": [REAL]})
    doc["view"]["layout"]["panelConfigs"]["cell-plot-c"]["subsettedCells"] = [ZZ, REAL]
    assert_no_name(doc, store)


@pytest.mark.parametrize("where", ["focusedCell", "currentEntries", "closedSelection", "subsettedCells"])
def test_a_name_holding_key_of_the_wrong_type_is_not_echoed(store, where):
    """check.py:504 writes ``value=value`` into a ``wrong_type`` finding: a cell name in a key of the wrong kind comes back verbatim."""
    doc = cell_table()
    if where == "focusedCell":
        doc["view"]["constants"] = {"focusedCell": [ZZ]}
    elif where == "subsettedCells":
        doc["view"]["layout"]["panelConfigs"]["cell-plot-c"]["subsettedCells"] = ZZ
    else:
        doc["view"]["layout"]["panelConfigs"]["cell-table-a"][where] = ZZ if where != "currentEntries" else {"a": ZZ}
    assert_no_name(doc, store, (ZZ,))

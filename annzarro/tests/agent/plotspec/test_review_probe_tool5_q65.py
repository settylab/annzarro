"""Review probes (tool round 5) of Q65 (a): without Values no cell name (a value of the obs index) appears anywhere in ``plot_spec``'s answer
or in the check's. Each leak test asserts the correct behaviour: it fails on a leak, at the leak assertion. Each family has a control that passes."""
import json
import logging
import os

import pytest

from annzarro.agent.check import check_panel_set
from annzarro.agent.plotspec.answer import plot_spec
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module

ZZ = "cell_0042"          # a cell name of the test store (the names are read from the dataset: a made-up one is not a cell name)
REAL = "cell_0007"        # a cell name of the test store (store.py: ``cell_{i:04d}``)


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


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("tool5q65") / "plot.zarr")


@pytest.fixture(scope="module")
def named_index_store(tmp_path_factory):
    """The test store with its obs index stored under a name of its own (``obs.attrs["_index"] = "cell_id"``), as anndata writes a named index:
    the server's subset reads ``col: "cell_id"`` as the cell names (zarr_reader.get_obs_var reads any member of obs; obs_columns lists it)."""
    path = str(store_module.make_store(tmp_path_factory.mktemp("tool5q65named") / "plot.zarr"))
    os.rename(os.path.join(path, "obs", "_index"), os.path.join(path, "obs", "cell_id"))
    attrs_path = os.path.join(path, "obs", ".zattrs")
    if os.path.exists(attrs_path):
        with open(attrs_path) as fh:
            attrs = json.load(fh)
        attrs["_index"] = "cell_id"
        with open(attrs_path, "w") as fh:
            json.dump(attrs, fh)
    consolidated = os.path.join(path, ".zmetadata")
    if os.path.exists(consolidated):
        with open(consolidated) as fh:
            meta = json.load(fh)
        meta["metadata"] = {("obs/cell_id/" + k[len("obs/_index/"):] if k.startswith("obs/_index/") else k): v for k, v in meta["metadata"].items()}
        meta["metadata"]["obs/.zattrs"]["_index"] = "cell_id"
        with open(consolidated, "w") as fh:
            json.dump(meta, fh)
    from annzarro.core import get_reader
    names = get_reader(path).get_obs_var(entity="cells", dataset_path=path, column_names=["cell_id"], include_categories=False)
    assert (names.get("data", names) or {}).get("cell_id", [None] * 8)[7] == REAL, "the fixture: col cell_id must read the cell names"
    return path


def with_subset(**subset):
    doc = cell_table()
    doc["view"]["subset"] = subset
    return doc


# ------------------------------------------------------------------------------------------------ view.subset.where

@pytest.mark.parametrize("logic", ["any", "all"])
def test_a_subset_condition_on_the_cell_names_inside_a_group_does_not_name_them(store, logic):
    """build.py:_where scrubs only a TOP-LEVEL condition with ``col == "_index"``; core.subset._where_item takes ``{"any"|"all": [...]}`` groups,
    whose conditions are copied as written."""
    assert_no_name(with_subset(where=[{logic: [{"col": "_index", "op": "in", "values": [ZZ, REAL]},
                                               {"col": "_index", "op": "contains", "value": ZZ}]}]), store)


def test_a_subset_condition_on_a_named_index_does_not_name_cells(named_index_store):
    """A dataset whose index is stored as ``cell_id``: the server reads ``col: "cell_id"`` as the cell names; build._where checks ``_index`` only."""
    assert_no_name(with_subset(where=[{"col": "cell_id", "op": "in", "values": [ZZ, REAL]}]), named_index_store)


@pytest.mark.parametrize("where", [[ZZ], ZZ, [[ZZ]]], ids=["entry_text", "where_text", "entry_list"])
def test_a_subset_where_that_is_not_a_list_of_objects_is_not_copied(store, where):
    """_where returns a non-list ``where`` as is and appends a non-dict entry as is (the analogue of round 4's non-object criterion)."""
    assert_no_name(with_subset(where=where), store, (ZZ,))


def test_control_a_top_level_condition_on_the_cell_names_is_counted(store):
    assert_no_name(with_subset(where=[{"col": "_index", "op": "in", "values": [ZZ, REAL]}]), store)


def test_control_a_named_index_store_without_a_subset_names_no_cell(named_index_store):
    assert_no_name(cell_table(), named_index_store)


# ------------------------------------------------------------------------------------------------ the rest of view.subset

@pytest.mark.parametrize("subset", [{"n": 10, "balance": [ZZ]}, {"n": 10, "part": ZZ}, {"n": 10, "part": [ZZ]}],
                         ids=["balance_list", "part_text", "part_list"])
def test_a_subset_balance_or_part_of_the_wrong_type_is_not_copied(store, subset):
    """build._subset copies ``balance`` and a truthy ``part`` as written (``n`` and ``seed`` are kept only as whole numbers since round 5)."""
    assert_no_name(with_subset(**subset), store, (ZZ,))


@pytest.mark.parametrize("subset", [[ZZ], ZZ], ids=["list", "text"])
def test_a_subset_that_is_not_an_object_is_not_echoed(store, subset):
    """check.py ``bad_subset`` writes ``value=subset``: the set's subset, whatever it holds, comes back verbatim."""
    doc = cell_table()
    doc["view"]["subset"] = subset
    assert_no_name(doc, store, (ZZ,))


def test_control_a_subset_balanced_on_a_column_names_no_cell(store):
    assert_no_name(with_subset(n=10, seed=3, balance="population"), store)


# ------------------------------------------------------------------------------------------------ criteria on a column named for a cell

def _gene_table(columns, **more):
    return case_module.panel_set("p", {"gene-table-a": {"id": "gene-table-a", "columns": columns, "searchBuilderEnabled": True, **more}})


CELL_TABLE_COLS = [{"type": "obs", "key": "population"}, {"type": "obsp", "key": "L", "column": ZZ}]
GENE_TABLE_COLS = [{"type": "var", "key": "highly_variable"}, {"type": "layer", "key": "X", "column": ZZ}]


@pytest.mark.parametrize("with_orig", [True, False], ids=["origData_and_data", "data_only"])
def test_a_criterion_on_a_cell_table_column_named_for_a_cell_does_not_name_it(store, with_orig):
    """elements._scrub_group keeps ``data`` and ``origData`` as written (``_CRITERION_KEYS``); a criterion on the listed column
    ``{"type": "obsp", "key": "L", "column": <cell>}`` names it by its title ``L: <cell>`` and its key ``obsp_L_<cell>_main``, both holding the
    name the column's label (``L#1``) withholds."""
    criterion = {"condition": ">", "data": f"L: {ZZ}", "type": "num", "value": ["0"]}
    if with_orig:
        criterion["origData"] = f"obsp_L_{ZZ}_main"
    assert_no_name(cell_table(columns=CELL_TABLE_COLS, searchBuilderConfig={"logic": "AND", "criteria": [criterion]}), store, (ZZ,))


def test_a_criterion_on_a_gene_table_column_named_for_a_cell_does_not_name_it(store):
    """The Gene Table's layer column ``{"type": "layer", "key": "X", "column": <cell>}`` (a cell's values across genes)."""
    criterion = {"condition": ">", "data": f"X: {ZZ}", "origData": f"layer_X_{ZZ}_main", "type": "num", "value": ["0"]}
    assert_no_name(_gene_table(GENE_TABLE_COLS, searchBuilderConfig={"logic": "AND", "criteria": [criterion]}), store, (ZZ,))


def test_control_tables_with_a_column_named_for_a_cell_and_a_criterion_elsewhere_name_no_cell(store):
    criterion = {"condition": "=", "data": "population", "origData": "obs_population_main", "type": "string", "value": ["group_a"]}
    assert_no_name(cell_table(columns=CELL_TABLE_COLS, searchBuilderConfig={"logic": "AND", "criteria": [criterion]}), store, (ZZ,))
    assert_no_name(_gene_table(GENE_TABLE_COLS), store, (ZZ,))


# ------------------------------------------------------------------------------------------------ the check's echo of a cell-named column

@pytest.mark.parametrize("column", [[ZZ], {"a": ZZ}], ids=["list", "object"])
@pytest.mark.parametrize("where", ["cell_plot_obsp", "gene_plot_layer_locked", "cell_table_obsp"])
def test_a_cell_named_column_of_the_wrong_type_is_not_echoed(store, where, column):
    """check.py:_Walker.wrong (``value=None`` only under ``_NAME_HOLDING_KEYS``): the ``column`` of a reference to a slot named by cells
    (``obsp``; ``layer`` in a genes panel) holds a cell name, and a ``wrong_type`` finding about it carries the value."""
    if where == "cell_plot_obsp":
        doc = case_module.panel_set("p", {"cell-plot-c": {"id": "cell-plot-c", **case_module.umap(),
                                                          "color": {"type": "obsp", "key": "L", "column": column}}})
    elif where == "gene_plot_layer_locked":
        doc = case_module.panel_set("p", {"gene-plot-a": {"id": "gene-plot-a", "x": {"type": "varm", "key": "PCs", "column": "0"},
                                                          "y": {"type": "varm", "key": "PCs", "column": "1"},
                                                          "color": {"type": "layer", "key": "X", "column": column, "locked": True}}})
    else:
        doc = cell_table(columns=[{"type": "obs", "key": "population"}, {"type": "obsp", "key": "L", "column": column}])
    assert_no_name(doc, store, (ZZ,))


def test_control_a_cell_named_column_of_the_right_type_is_not_echoed(store):
    doc = case_module.panel_set("p", {"cell-plot-c": {"id": "cell-plot-c", **case_module.umap(),
                                                      "color": {"type": "obsp", "key": "L", "column": ZZ, "locked": True}}})
    assert_no_name(doc, store, (ZZ,))
    spec = plot_spec(store, store_module.store_set(store, doc), values=False)
    assert where_in(spec, ZZ) == []

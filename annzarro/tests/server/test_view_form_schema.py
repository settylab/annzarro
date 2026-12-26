"""The view form, the drawing queue's plots and the proposal's tiles read the generated schema (design 0100, lane sot-check).

Two halves. The PINS say what the real schema yields today (they hold before and after the change). The AGREEMENT tests change the
schema in a copy and say what the readers must then do: each fails while a reader keeps a list of its own."""
import copy

import pytest

from annzarro.agent import schema
from annzarro.server.agent import proposal_form, renders, view_form

HOW = "the reader must follow the schema (annzarro/agent/schema.py), not a list of its own: "


def _config(ptype, config, pid=None):
    pid = pid or f"{ptype}-1"
    return view_form.normal({"layout": {"panelConfigs": {pid: config}}}, None)[0]["layout"]["panelConfigs"][pid]


def _doc(hierarchy, configs=None):
    return {"view": {"layout": {"hierarchy": hierarchy, "panelConfigs": configs or {}}}}


def _tile(pid, *children):
    return {"type": "tile", "id": pid, **({"children": list(children)} if children else {})}


@pytest.fixture
def patched(monkeypatch):
    """``patched(fn)``: the schema as a deep copy that ``fn`` changed, for every reader (``schema._load`` is cached and replaced here)."""
    real = schema._load()

    def apply(fn):
        copy_ = copy.deepcopy(real)
        fn(copy_)
        monkeypatch.setattr(schema, "_load", lambda: copy_)
        return copy_
    return apply


# ------------------------------------------------------------------------------------------------------------------ pins

def test_pin_the_users_own_and_the_row_names_are_never_kept():
    assert _config("gene-set", {"consent": {"selection": "x"}, "autoUpdate": True, "title": "t"}) == {"title": "t"}
    kept = _config("cell-table", {"currentEntries": ["a"], "filteredCells": ["a"], "closedSelection": {"a": 1}, "searchText": "s"})
    assert kept == {"searchText": "s"}
    assert _config("gene-table", {"currentEntries": ["a"], "filteredGenes": ["g"], "closedSelection": {}, "searchText": "s"}) == {"searchText": "s"}


def test_pin_the_history_of_a_data_reference_is_not_kept():
    kept = _config("cell-plot", {"color": {"type": "obs", "key": "k", "label": "L", "history": ["a"]}})
    assert kept == {"color": {"type": "obs", "key": "k", "label": "L"}}


def test_pin_a_count_factor_keeps_its_keys_and_its_lock():
    factor = {"source": {"type": "obs", "key": "k", "history": ["a"]}, "unticked": ["l"], "fixed": True, "locked": True, "rest": "exclude",
              "junk": 1}
    assert _config("cell-count", {"x": factor})["x"] == {"source": {"type": "obs", "key": "k"}, "unticked": ["l"], "fixed": True,
                                                         "locked": True, "rest": "exclude"}
    # a factor that is only a data reference
    assert _config("cell-count", {"x": {"type": "obs", "key": "k"}})["x"] == {"type": "obs", "key": "k"}


def test_a_cell_count_factor_has_no_order():
    """DIFFERENCE from before the change (Q44): a Count input had borrowed the Cell Grouping's keys and so kept `order`; the schema's
    Count factor (schema/factor.js) has none ("no order exists outside a grouping"), so it is dropped, and a grouping's `order` is kept."""
    assert _config("cell-count", {"x": {"source": {"type": "obs", "key": "k"}, "order": {"by": "size"}}})["x"] == {"source": {"type": "obs", "key": "k"}}


def test_pin_a_cell_grouping_partitioning():
    part = {"source": {"type": "obs", "key": "k", "history": ["a"]}, "unticked": ["l"], "order": {"by": "name", "reverse": True},
            "locked": True, "junk": 1}
    kept = _config("cell-grouping", {"partitionings": [part]})["partitionings"][0]
    assert kept == {"source": {"type": "obs", "key": "k"}, "unticked": ["l"], "order": {"by": "name", "reverse": True}}


@pytest.mark.parametrize("pid, kept", [("cell-plot-1", True), ("cell-plot-" + "1" * 118, True), ("cell-plot-" + "1" * 119, False),
                                       ("cell-plot-1\n", False), ("cell-plot-1 x", False), ("cell-plot-a/b", False), ("nothing-1", False),
                                       ("cell-plot", False), ("", False), ("cell-plot-é", False)])
def test_pin_a_tile_node_needs_a_plain_id_of_a_known_type(pid, kept):
    view, _ = view_form.normal({"layout": {"hierarchy": [{"type": "tile", "id": pid}]}}, None)
    assert (len(view["layout"]["hierarchy"]) == 1) is kept
    assert (view_form.panel_type(pid) == "cell-plot") is kept


def test_pin_the_length_of_an_id_is_128():
    assert len("cell-plot-" + "1" * 118) == 128
    assert view_form.panel_type("cell-plot-" + "1" * 118) == "cell-plot"
    assert view_form.panel_type("cell-plot-" + "1" * 119) is None


def test_pin_a_node_without_a_type_or_a_tile_of_a_non_string_id():
    assert view_form.normal({"layout": {"hierarchy": [{"id": "cell-plot-1"}, "x", None]}}, None)[0]["layout"]["hierarchy"] == []


PLOTS = ["cell-plot", "gene-plot", "cell-gene", "cell-count"]


def test_pin_plots_of_the_four_plot_types_and_no_other():
    tiles = [_tile(f"{t}-a") for t in ["cell-plot", "gene-plot", "cell-gene", "cell-count", "cell-table", "gene-table", "gene-set",
                                       "gene-signature", "cell-grouping", "made-up"]]
    assert [p["type"] for p in renders.plots_of(_doc(tiles))] == PLOTS


def test_pin_plots_of_in_a_split_two_deep_in_layout_order_and_a_closed_panel():
    inner = {"type": "vertical", "children": [_tile("gene-plot-b"), _tile("cell-table-t"), _tile("cell-count-c")]}
    outer = {"type": "horizontal", "children": [_tile("cell-gene-d"), inner]}
    document = _doc([_tile("cell-plot-a"), outer, _tile("cell-plot-last")],
                    {"cell-plot-a": {"title": "  First\nplot "}, "gene-plot-b": {"title": 5}, "cell-plot-closed": {"title": "Closed"}})
    plots = renders.plots_of(document)
    assert [p["id"] for p in plots] == ["cell-plot-a", "cell-gene-d", "gene-plot-b", "cell-count-c", "cell-plot-last"]
    assert [p["type"] for p in plots] == ["cell-plot", "cell-gene", "gene-plot", "cell-count", "cell-plot"]
    assert plots[0]["title"] == renders.label("  First\nplot ", 100) and plots[1]["title"] == "" and plots[2]["title"] == "5"


@pytest.mark.parametrize("document", [None, {}, {"view": 1}, {"view": {"layout": []}}, _doc("x"), _doc([1, None, {"type": "tile"},
                                      {"type": "tile", "id": 3}])])
def test_pin_a_document_without_tiles_has_no_plots_and_no_tiles(document):
    assert renders.plots_of(document) == []
    if isinstance(document, dict):
        assert proposal_form.tiles_of(document) == []


def test_pin_tiles_of_is_depth_first_in_layout_order_and_takes_any_tile_with_a_string_id():
    nested = {"type": "split", "children": [_tile("a-1", _tile("a-2")), {"type": "split", "children": [_tile("b-1")]}, _tile("c-1")]}
    document = _doc([_tile("first-1"), nested, {"type": "selector"}, _tile("")])
    assert proposal_form.tiles_of(document) == ["first-1", "a-1", "a-2", "b-1", "c-1", ""]


# ---------------------------------------------------------------------------------------------------- agreement with the schema

def test_the_users_own_keys_of_the_schema_are_dropped_at_every_panel_type(patched):
    def change(s):
        s["panelTypes"]["gene-set"]["keys"]["shared"] = {"kind": "boolean", "owner": "user"}
        s["panelTypes"]["cell-plot"]["keys"]["shared"] = {"kind": "boolean"}
    patched(change)
    assert _config("cell-plot", {"shared": True, "title": "t"}) == {"title": "t"}, HOW + "another key marked owner: 'user' is dropped everywhere"


def test_a_key_holding_names_in_the_schema_is_dropped_wherever_it_is_named(patched):
    def change(s):
        s["panelTypes"]["cell-plot"]["keys"]["pointSize"]["holds"] = "names"
    patched(change)
    assert _config("cell-plot", {"pointSize": 3, "title": "t"}) == {"title": "t"}, HOW + "a key with holds: 'names' is dropped"


def test_a_key_that_no_longer_holds_names_is_kept(patched):
    def change(s):
        del s["panelTypes"]["cell-table"]["keys"]["filteredCells"]["holds"]
        s["panelTypes"]["cell-table"]["keys"]["filteredCells"]["default"] = None
    patched(change)
    assert _config("cell-table", {"filteredCells": ["a"]}) == {"filteredCells": ["a"]}, HOW + "the row names are the keys holding names"


def test_a_transient_key_of_the_data_reference_is_not_kept_and_a_kept_one_is(patched):
    def change(s):
        del s["dataRef"]["keys"]["history"]["transient"]
        s["dataRef"]["keys"]["label"]["transient"] = True
    patched(change)
    kept = _config("cell-plot", {"color": {"type": "obs", "key": "k", "label": "L", "history": ["a"]}})["color"]
    assert kept == {"type": "obs", "key": "k", "history": ["a"]}, HOW + "a data reference drops its transient keys, no key by name"


def test_a_factor_spec_with_another_key_keeps_it_and_one_without_a_key_drops_it(patched):
    def change(s):
        keys = s["panelTypes"]["cell-count"]["keys"]["x"]["keys"]
        keys["extra"] = {"kind": "boolean"}
        del keys["locked"]
    patched(change)
    factor = {"source": {"type": "obs", "key": "k"}, "extra": True, "locked": True}
    assert _config("cell-count", {"x": factor})["x"] == {"source": {"type": "obs", "key": "k"}, "extra": True}, \
        HOW + "a factor's keys are those of the key's own spec"


def test_a_factor_takes_nothing_from_the_cell_grouping(patched):
    def change(s):
        s["panelTypes"]["cell-grouping"]["keys"]["partitionings"]["items"]["keys"]["order"]["kind"] = "boolean"
        s["panelTypes"]["cell-grouping"]["keys"]["partitionings"]["items"]["keys"]["unticked"]["kind"] = "boolean"
    patched(change)
    kept = _config("cell-count", {"x": {"source": {"type": "obs", "key": "k"}, "unticked": ["l"]}})["x"]
    assert kept == {"source": {"type": "obs", "key": "k"}, "unticked": ["l"]}, HOW + "no key path to a Cell Grouping"


def test_the_plots_follow_the_schema(patched):
    def change(s):
        s["panelTypes"]["cell-table"]["plot"] = True
        s["panelTypes"]["cell-plot"]["plot"] = False
    patched(change)
    tiles = [_tile("cell-plot-a"), _tile("cell-table-a"), _tile("gene-plot-a")]
    assert [p["id"] for p in renders.plots_of(_doc(tiles))] == ["cell-table-a", "gene-plot-a"], HOW + "types_with('plot')"


def test_the_longest_id_is_the_schemas_maxLength(patched):
    patched(lambda s: s["document"]["view"]["keys"]["layout"]["keys"]["hierarchy"]["items"]["keys"]["id"].update(maxLength=12))
    assert view_form.panel_type("cell-plot-12") == "cell-plot" and view_form.panel_type("cell-plot-123") is None, HOW + "id maxLength"


def test_the_shape_of_an_id_is_the_schemas_pattern(patched):
    patched(lambda s: s["document"]["view"]["keys"]["layout"]["keys"]["hierarchy"]["items"]["keys"]["id"].update(pattern="^[a-z-]+$"))
    assert view_form.panel_type("cell-plot-a") == "cell-plot" and view_form.panel_type("cell-plot-1") is None, HOW + "id pattern"


def test_the_levels_hidden_in_a_legend_and_the_score_of_a_section_are_told():
    color = {"type": "obs", "key": "A", "column": "", "hiddenLevels": ["c:x"]}
    assert _config("cell-plot", {"color": color})["color"] == color
    assert _config("cell-gene", {"cellScore": "zscore_mean"}) == {"cellScore": "zscore_mean"}

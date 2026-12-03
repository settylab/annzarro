"""``carry_spec``: a subset spec made on one dataset, pruned to what another dataset can apply (0.8.3,
design-next/subset-keep-growth-guard.md 2.2).

One case per row of the design's table: a condition whose column or kind or values the dataset lacks is dropped with its reason,
the values of an ``in`` the dataset has no category for are removed and listed, a group is carried whole or dropped whole, a
filter that passes no cell is dropped altogether, and a balance column is kept when it can be balanced. What is kept is the spec
that is resolved next, so it is also what ``select_indices`` runs.
"""
import numpy as np
import pytest

from annzarro.core import categories as category_rules
from annzarro.core import subset as cs

N = 120


class Reader:
    """Just enough of a reader for the subset code: metadata, categorical codes and plain columns."""

    def __init__(self, columns, n=N):
        self.columns, self.n = columns, n

    def get_metadata(self, path):
        info = {name: {"n_categories": len(col[2])} for name, col in self.columns.items() if col[0] == "cat"}
        return {"shape": (self.n, 5), "obs_columns": list(self.columns), "obs_columns_info": info}

    def get_obs_var_codes(self, entity, dataset_path=None, column_name=None, **_):
        col = self.columns.get(column_name)
        return (np.asarray(col[1]), list(col[2])) if col and col[0] == "cat" else None

    def get_obs_var(self, entity, dataset_path=None, column_names=(), include_categories=False):
        name = column_names[0]
        col = self.columns[name]
        if col[0] == "cat":
            cats = col[2]
            return {"data": {name: [None if c < 0 else cats[c] for c in col[1]]}}
        return {"data": {name: list(col[1])}}


def cat(codes, categories):
    return ("cat", np.asarray(codes, dtype=np.int8), list(categories))


def plain(values):
    return ("plain", values)


@pytest.fixture(autouse=True)
def fresh():
    cs.clear()
    yield
    cs.clear()


def store(**extra):
    codes = np.arange(N) % 3
    columns = {
        "cell_type": cat(codes, ["B", "T", "NK"]),                    # 40 cells each
        "score": plain(list(np.arange(N, dtype=float))),               # 0 to 119
        "label": plain([f"cell{i}" for i in range(N)]),                # text
        "level": cat(codes, [10, 20, 30]),                             # categories that are numbers
        "donor": cat(np.arange(N) % 6, [f"d{i}" for i in range(6)]),
    }
    columns.update(extra)
    return Reader(columns)


def carry(reader, spec):
    return cs.carry_spec(reader, "ds", cs.parse_spec(spec))


def item(col, op, **rest):
    return {"col": col, "op": op, **rest}


def where_of(spec):
    return spec.canonical().get("where", [])


# ---------------------------------------------------------------------------------------------------- the columns

def test_a_spec_the_dataset_can_apply_is_kept_whole_and_the_report_is_empty():
    spec = {"n": 50, "seed": 3, "where": [item("cell_type", "in", values=["B", "T"]), item("score", ">", value=10)], "balance": "donor"}
    out, report = carry(store(), spec)
    assert out.canonical() == cs.parse_spec(spec).canonical()
    assert report == {"dropped": [], "missing_values": [], "balance": None, "empty": False, "kept": 2}


def test_a_condition_on_a_column_the_dataset_lacks_is_dropped_with_no_column():
    spec = {"n": 50, "where": [item("batch", "in", values=["b1"]), item("score", "<", value=30)]}
    out, report = carry(store(), spec)
    assert where_of(out) == [item("score", "<", value=30)]
    assert report["dropped"] == [{"col": "batch", "op": "in", "reason": "no_column"}]
    assert report["kept"] == 1 and report["empty"] is False


def test_a_numeric_op_needs_a_number_column_or_categories_that_are_numbers():
    reader = store()
    out, report = carry(reader, {"n": None, "where": [item("cell_type", ">", value=1), item("label", "between", value=[1, 2]),
                                                      item("level", ">=", value=20), item("score", "==", value=5)]})
    assert [c["col"] for c in where_of(out)] == ["level", "score"]
    assert report["dropped"] == [{"col": "cell_type", "op": ">", "reason": "kind"}, {"col": "label", "op": "between", "reason": "kind"}]


def test_a_text_op_needs_a_column_that_is_not_a_number():
    out, report = carry(store(), {"n": None, "where": [item("score", "contains", value="1"), item("label", "contains", value="cell1"),
                                                       item("level", "starts_with", value="2")]})
    assert [c["col"] for c in where_of(out)] == ["label"]
    assert report["dropped"] == [{"col": "score", "op": "contains", "reason": "kind"}, {"col": "level", "op": "starts_with", "reason": "kind"}]


def test_empty_and_not_empty_fit_any_column():
    out, report = carry(store(), {"n": None, "where": [item("score", "not_empty"), item("cell_type", "empty")]})
    # `empty` passes no cell here (no value is missing), so it is the one dropped, for that
    assert [c["col"] for c in where_of(out)] == ["score"]
    assert report["dropped"] == [{"col": "cell_type", "op": "empty", "reason": "no_cells"}]


# ---------------------------------------------------------------------------------------------------- in and not_in

def test_in_keeps_the_values_the_dataset_has_and_lists_the_others():
    out, report = carry(store(), {"n": None, "where": [item("cell_type", "in", values=["B", "Mono", "T", "DC"])]})
    assert where_of(out) == [item("cell_type", "in", values=["B", "T"])]
    assert report["missing_values"] == [{"col": "cell_type", "values": ["DC", "Mono"], "more": 0}]
    assert report["dropped"] == []


def test_in_with_no_value_here_is_dropped_with_no_values():
    out, report = carry(store(), {"n": None, "where": [item("cell_type", "in", values=["Mono", "DC"]), item("score", ">", value=1)]})
    assert [c["col"] for c in where_of(out)] == ["score"]
    assert report["dropped"] == [{"col": "cell_type", "op": "in", "reason": "no_values"}]
    assert report["missing_values"] == [], "a dropped item lists no values: the drop says it all"


def test_in_with_a_category_no_cell_uses_is_dropped_with_no_cells():
    reader = store(cell_type=cat(np.arange(N) % 2, ["B", "T", "NK"]))          # NK is declared and unused
    out, report = carry(reader, {"n": None, "where": [item("cell_type", "in", values=["NK"])]})
    assert where_of(out) == []
    assert report["dropped"] == [{"col": "cell_type", "op": "in", "reason": "no_cells"}]


def test_missing_values_are_capped_at_twenty_and_count_the_rest():
    values = [f"x{i:02d}" for i in range(35)] + ["B"]
    _, report = carry(store(), {"n": None, "where": [item("cell_type", "in", values=values)]})
    entry = report["missing_values"][0]
    assert len(entry["values"]) == 20 and entry["more"] == 15


def test_not_in_drops_the_values_the_dataset_lacks_without_reporting_them():
    out, report = carry(store(), {"n": None, "where": [item("cell_type", "not_in", values=["B", "Mono"])]})
    assert where_of(out) == [item("cell_type", "not_in", values=["B"])]
    assert report["missing_values"] == [] and report["dropped"] == []


def test_not_in_with_no_value_here_is_dropped_with_no_values():
    out, report = carry(store(), {"n": None, "where": [item("cell_type", "not_in", values=["Mono"])]})
    assert where_of(out) == []
    assert report["dropped"] == [{"col": "cell_type", "op": "not_in", "reason": "no_values"}]


def test_in_on_a_plain_column_does_not_prune_values():
    # a plain column's values are not listed (a per-cell pass over millions of cells): kept if it passes a cell
    out, report = carry(store(), {"n": None, "where": [item("label", "in", values=["cell1", "nope"])]})
    assert where_of(out) == [item("label", "in", values=["cell1", "nope"])]
    assert report["missing_values"] == []
    out, report = carry(store(), {"n": None, "where": [item("label", "in", values=["nope"])]})
    assert report["dropped"] == [{"col": "label", "op": "in", "reason": "no_cells"}]


# ---------------------------------------------------------------------------------------------------- cells, groups, empty

def test_a_condition_that_passes_no_cell_is_dropped_with_no_cells():
    out, report = carry(store(), {"n": None, "where": [item("score", ">", value=1e9), item("cell_type", "in", values=["B"])]})
    assert [c["col"] for c in where_of(out)] == ["cell_type"]
    assert report["dropped"] == [{"col": "score", "op": ">", "reason": "no_cells"}]


def test_a_group_is_carried_whole_or_dropped_whole():
    ok = {"any": [item("cell_type", "in", values=["B"]), item("score", ">", value=100)]}
    out, report = carry(store(), {"n": None, "where": [ok]})
    assert where_of(out) == cs.parse_spec({"n": None, "where": [ok]}).canonical()["where"] and report["dropped"] == []
    # a member the dataset cannot apply drops the group, never narrows it
    bad = {"any": [item("cell_type", "in", values=["B"]), item("batch", "in", values=["b1"])]}
    out, report = carry(store(), {"n": None, "where": [bad, item("score", "<", value=50)]})
    assert [c["col"] for c in where_of(out)] == ["score"]
    assert report["dropped"] == [{"col": "batch", "op": "any", "reason": "group"}]
    # a member of the wrong kind too
    kind = {"all": [item("score", "contains", value="1")]}
    out, report = carry(store(), {"n": None, "where": [kind]})
    assert where_of(out) == [] and report["dropped"] == [{"col": "score", "op": "all", "reason": "group"}]
    # a group no cell passes
    none = {"all": [item("score", ">", value=1e9), item("cell_type", "in", values=["B"])]}
    out, report = carry(store(), {"n": None, "where": [none]})
    assert where_of(out) == [] and report["dropped"] == [{"col": "score", "op": "all", "reason": "group"}]


def test_a_filter_that_passes_no_cell_in_all_is_dropped_altogether():
    # each condition passes cells, together they pass none: cell_type B is score 0, 3, 6 ...; score > 115 has 116 to 119
    reader = store(score=plain([float(i) for i in range(N)]), cell_type=cat([0] * 60 + [1] * 60, ["B", "T", "NK"]))
    out, report = carry(reader, {"n": 40, "where": [item("cell_type", "in", values=["B"]), item("score", ">", value=100)]})
    assert report["empty"] is True and where_of(out) == [] and report["kept"] == 0
    assert out.n == 40, "the size stays: only the filter was dropped"


def test_n_seed_and_part_are_left_as_they_were():
    out, _ = carry(store(), {"n": 30, "seed": 7, "part": 1, "where": [item("batch", "in", values=["b"])]})
    assert (out.n, out.seed, out.part) == (30, 7, 1)


# ---------------------------------------------------------------------------------------------------- balance

def test_balance_is_kept_when_the_column_exists_and_can_be_balanced():
    out, report = carry(store(), {"n": 30, "balance": "donor"})
    assert out.balance == "donor" and report["balance"] is None


def test_balance_on_a_missing_column_is_dropped_with_no_column():
    out, report = carry(store(), {"n": 30, "balance": "batch"})
    assert out.balance is None and report["balance"] == {"col": "batch", "reason": "no_column"}


def test_balance_over_the_category_limit_is_dropped_with_too_many_categories(monkeypatch):
    monkeypatch.setattr(category_rules, "MAX_BALANCE_GROUPS", 4)
    out, report = carry(store(), {"n": 30, "balance": "donor"})                      # six categories
    assert out.balance is None and report["balance"] == {"col": "donor", "reason": "too_many_categories"}


# ---------------------------------------------------------------------------------------------------- what comes next

def test_the_pruned_spec_resolves_where_the_original_would_have_failed():
    spec = cs.parse_spec({"n": 50, "where": [item("batch", "in", values=["b"]), item("cell_type", "in", values=["B", "Mono"])]})
    with pytest.raises(cs.SubsetError) as err:
        cs.resolve(store(), "ds", spec.key())
    assert err.value.status == 404 and err.value.reason == "key_not_found"
    out, _ = cs.carry_spec(store(), "ds", spec)
    subset = cs.resolve(store(), "ds", out.key())
    assert subset.info["n_eligible"] == 40 and len(subset.indices) == 40


def test_carrying_reads_no_column_the_spec_does_not_name():
    reader = store()
    asked = []
    inner = reader.get_obs_var_codes
    reader.get_obs_var_codes = lambda *a, **k: (asked.append(k.get("column_name")), inner(*a, **k))[1]
    carry(reader, {"n": None, "where": [item("cell_type", "in", values=["B"])]})
    assert set(asked) == {"cell_type"}

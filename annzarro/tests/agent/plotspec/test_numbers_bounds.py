"""How each kind of output is shown (design-0100-plot-spec.md 11.3, tests 11 and 7): the cut of a list, the summary of a grid, the hash of a value per cell."""
import numpy as np
import pytest

from annzarro.agent.plotspec import bounds
from annzarro.agent.plotspec.reference.bins import array_sha256


def test_a_scalar_is_its_value_and_a_non_finite_one_is_null_with_a_flag():
    assert bounds.present("int", np.int64(7)) == {"value": 7, "type": "int"}
    assert bounds.present("float64", 0.25) == {"value": 0.25, "type": "float64"}
    assert bounds.present("float64", float("nan")) == {"value": None, "nonfinite": "nan", "type": "float64"}
    assert bounds.present("float64", np.inf)["nonfinite"] == "inf"
    assert bounds.present("float64", -np.inf)["nonfinite"] == "-inf"
    assert bounds.present("float64", None) == {"value": None}


def test_a_float32_is_written_as_the_float32_it_is():
    assert bounds.present("float32", 0.1)["value"] == float(np.float32(0.1)) != 0.1


def test_a_list_of_300_lists_256_with_its_total_and_truncated():
    shown = bounds.present("text[]", [f"level_{i}" for i in range(300)])
    assert len(shown["value"]) == 256 and shown["value"][0] == "level_0" and shown["value"][-1] == "level_255"
    assert shown["total"] == 300 and shown["truncated"] is True


def test_a_list_of_256_or_less_has_no_total():
    shown = bounds.present("int[]", list(range(256)))
    assert len(shown["value"]) == 256 and "total" not in shown and "truncated" not in shown


def test_a_list_marks_its_non_finite_entries_by_position():
    shown = bounds.present("float64[]", [1.0, float("nan"), np.inf])
    assert shown["value"] == [1.0, None, None] and shown["nonfinite"] == {"1": "nan", "2": "inf"}


def test_a_name_has_its_control_characters_escaped_and_nothing_collapsed():
    """Round 4 (was: a name goes through the label cleaner): two levels that differ by a space must stay two in the answer."""
    assert bounds.present("text", "a\nb\x00c")["value"] == "a\\u000ab\\u0000c"
    assert bounds.present("text[]", ["x\ty", "ok"])["value"] == ["x\\u0009y", "ok"]
    assert bounds.present("text[]", ["T  cell", "T cell"])["value"] == ["T  cell", "T cell"]


def test_a_small_grid_is_listed_with_its_shape():
    grid = np.arange(12).reshape(3, 4)
    shown = bounds.present("grid", grid)
    assert shown["value"] == grid.tolist() and shown["shape"] == [3, 4]


def test_a_grid_of_64_by_64_is_a_summary_with_its_hash():
    grid = np.arange(64 * 64, dtype=np.int64).reshape(64, 64)
    shown = bounds.present("grid", grid)["value"]
    assert shown == {"shape": [64, 64], "sum": int(grid.sum()), "min": 0, "max": 4095, "sha256": array_sha256(grid, np.int64)}
    assert bounds.present("grid", grid[:32, :32])["shape"] == [32, 32]                  # 1,024 values: still listed


def test_a_value_per_cell_is_never_listed_only_its_length_and_hash():
    rows = np.arange(0, 9000, 3, dtype=np.int64)
    shown = bounds.present("cells:int64", rows)
    assert shown["value"] == {"n": 3000, "sha256": array_sha256(rows, "int64")}
    assert "3" not in str(shown["value"]["n"])[:0] and len(str(shown)) < 400


def test_the_hash_is_over_little_endian_c_order_bytes_in_the_stated_type():
    values = np.array([[1, 2], [3, 4]], dtype=np.int32)
    assert bounds.present("cells:int32", values)["value"]["sha256"] == array_sha256(values.astype(">i4"), "int32")
    assert bounds.present("cells:float64", values)["value"]["sha256"] != bounds.present("cells:int32", values)["value"]["sha256"]


def test_a_value_per_cell_of_the_tolerance_class_has_no_hash_but_its_two_ends():
    score = np.array([0.5, -2.0, np.nan, 3.25], dtype=np.float32)
    shown = bounds.present("cells:float32", score, approx=True)["value"]
    assert shown == {"n": 4, "min": -2.0, "max": 3.25} and "sha256" not in shown


def test_the_density_grid_is_a_summary_without_a_hash():
    grid = np.linspace(0, 1, 5000).reshape(50, 100)
    shown = bounds.present("approx", grid)["value"]
    assert set(shown) == {"shape", "sum", "min", "max"} and shown["shape"] == [50, 100]


def test_a_kind_the_registry_does_not_have_is_refused():
    with pytest.raises(bounds.NoSuchKind):
        bounds.present("cells:int8", [1])


def test_every_kind_the_registry_declares_is_one_the_bounds_know():
    from annzarro.agent import facts
    kinds = {out["kind"] for rule in facts.rules().values() for out in (rule.get("outputs") or {}).values()}
    assert kinds and {k for k in kinds if not _knows(k)} == set()


def _knows(kind):
    try:
        bounds.kind_class(kind)
        return True
    except bounds.NoSuchKind:
        return False

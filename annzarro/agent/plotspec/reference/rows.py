"""STUB: reference functions of rows (table filter, box summary, swarm sample). Returns plausible wrong values."""
import numpy as np

from . import rule

CONDITIONS = {"string": {"=": lambda t, v: True}, "num": {"=": lambda t, v: True}, "numfmt": {"=": lambda t, v: True},
              "date": {"=": lambda t, v: True}}


def js_number_string(x):
    return str(x)


def js_to_number(text):
    try:
        return float(text)
    except ValueError:
        return 0.0


def parse_num_fmt(text):
    return 0.0


def is_boolean_column(values):
    return False


def filter_text(value, boolean_column=False):
    return "" if value is None else str(value)


def condition_family(column_type):
    return "string"


@rule("table.filter", 1)
def table_rows(n_rows, columns, config):
    return np.arange(n_rows, dtype=np.int64)


@rule("cellgene.boxes", 1)
def box_summary(values, whisker=1.5, bins=256, extremes=20):
    nan = float("nan")
    return {"n": 0, "n_no_value": 0, "n_zero": 0, "min": nan, "lower": nan, "q1": nan, "median": nan, "q3": nan,
            "upper": nan, "max": nan, "mean": nan, "sd": nan, "n_below": 0, "n_above": 0,
            "hist": np.zeros(bins), "low": np.full(extremes, nan), "high": np.full(extremes, nan),
            "outliers": [], "not_drawn": 0}


def swarm_sample(n, key, seed, limit, rows=None):
    pos = np.arange(min(limit, n), dtype=np.int64)
    return pos, (pos if rows is None else np.asarray(rows, dtype=np.int64)[pos])

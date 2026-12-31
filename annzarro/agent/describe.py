"""``annzarro store describe``: one document that tells an author what is in a dataset, from metadata alone.

``describe_dataset`` reads ``dataset_info.read_info(parts=("structure",))``, the panel-set listing and a few
settings. It never reads a matrix: X, layers, obsm, obsp, varm and varp are described by their shape, dtype,
encoding and sparsity only. Two options read more, each narrowly:

``stats``
    cells per level of every categorical column, and min, max and missing count of every numeric column of obs and
    var. Columns only, under a time budget (``stats_budget_s``). A column that would start after the budget is
    spent is not read, and the reply says ``"capped": true``.
``gene``
    whether a gene exists, and min, max and the fraction above zero of that one column of X (or of ``layer``).

Text the dataset carries is data, not guidance. Every dataset string (a column name, a label, a stored set's name)
stands in a *value* position of the JSON, is stripped of control and format characters and is cut at
``LABEL_CHARS`` characters. Free text (the attribution fields and the README) is left out unless ``about`` is true.
The ``note`` and ``message`` sentences are ours and never quote the dataset.
"""
from __future__ import annotations

import contextvars
import math
import os
import re
import time
import unicodedata
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterator, List, Optional

import numpy as np

from annzarro.core import dataset_info, dataset_panel_sets, remote, store_details

__all__ = ["DescribeError", "describe_dataset", "format_text", "LABEL_CHARS", "STATS_BUDGET_S"]

#: Longest dataset label (column name, level, stored set name) in the reply, in characters.
LABEL_CHARS = 100
#: Seconds ``stats`` may spend before it stops starting new columns.
STATS_BUDGET_S = 10.0
#: Longest free-text field and README returned with ``about``, in characters.
ABOUT_FIELD_CHARS = 2000
ABOUT_README_CHARS = 8000
#: Levels listed per categorical column by ``stats`` (the largest first); the rest are counted in ``levels_total``.
STATS_LEVELS = 50
#: A categorical column with more categories than this is not read by ``stats``.
STATS_MAX_CATEGORIES = 10000
#: A column longer than this (rows) is not read by ``stats``.
STATS_MAX_ROWS = 200_000_000
#: A column whose values must go through Python objects (nullable, boolean) is read up to this many rows.
STATS_MAX_OBJECT_ROWS = 20_000_000

_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")
_VERSION = re.compile(r"^\d{1,3}(\.\d{1,3}){1,3}([a-z0-9.+-]{0,12})?$")
_COUNT_LAYERS = ("counts", "raw_counts", "raw", "umi", "umi_counts")
_ABOUT_FIELDS = ("title", "description", "license", "license_url", "citation", "doi", "authors", "source_url",
                 "contact", "attribution")


class DescribeError(RuntimeError):
    """The dataset cannot be described; the message says why (and never quotes the dataset)."""


# ---- cleaning --------------------------------------------------------------------------------

#: How the server paths are cut from one string, for the call that runs now (``server/agent/tools.call`` sets it for every tool); None elsewhere.
_CUT: contextvars.ContextVar = contextvars.ContextVar("paths_cut", default=None)
CUT_DEPTH = 300              # chosen: deeper than a document may nest (``setDepth``); the names are not looked for below it either (``redact.MAX_DEPTH``)


@contextmanager
def without_paths(cut: Optional[Callable[[str], str]]) -> Iterator[None]:
    """While this runs, ``cut`` takes the server paths out of every text BEFORE it is shortened (:func:`label`, :func:`escaped`, free text) and before
    names are looked for in it (``redact.redactor``). Both lose a path otherwise: one that was shortened, or that has a name replaced in one of its
    folders, is no longer known for a path, and a short name stands alone only once its folder is gone. It is set around a call, so that nothing
    the call runs has to know of the order."""
    token = _CUT.set(cut)
    try:
        yield
    finally:
        _CUT.reset(token)


def cut_paths(value: Any, depth: int = 0) -> Any:
    """``value`` with the server paths cut from every string, dict keys included (:func:`without_paths`); itself where none are cut."""
    cut = _CUT.get()
    if cut is None or depth > CUT_DEPTH:
        return value
    if isinstance(value, str):
        return cut(value)
    if isinstance(value, dict):
        out: Dict[Any, Any] = {}
        for k, v in value.items():
            key = base = cut_paths(k, depth + 1)
            n = 1
            while key in out:                        # two keys that are one without their path stay two: nothing either holds is lost
                n += 1
                key = f"{base}#{n}"
            out[key] = cut_paths(v, depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [cut_paths(v, depth + 1) for v in value]
    return value


KEPT_CHARS = 4000            # chosen: of a text that is kept whole and shortened where it is told; as much as a path can have (``PATH_MAX`` is 4096)


def label(text: Any, limit: int = LABEL_CHARS) -> str:
    """``text`` without its server paths (:func:`without_paths`) as one line of at most ``limit`` characters: control, format and separator
    characters become spaces."""
    return plain_label(cut_paths(str(text)), limit)


def plain_label(text: Any, limit: int = LABEL_CHARS) -> str:
    """:func:`label` with the paths left in: for the user's own records, and for a text that is kept whole and shortened where it is told."""
    out = []
    for ch in str(text):
        cat = unicodedata.category(ch)
        out.append(" " if cat[0] == "C" or cat in ("Zl", "Zp") else ch)
    cleaned = re.sub(r" {2,}", " ", "".join(out)).strip()
    return cleaned if len(cleaned) <= limit else cleaned[:limit - 1] + "…"


def escaped(text: Any, limit: int = LABEL_CHARS) -> str:
    """``text`` cut at ``limit`` characters with every control, format and separator character written as ``\\uXXXX``: nothing is collapsed or
    stripped, so two levels that differ by a space or an invisible character stay two (``label`` makes them one)."""
    out = "".join(f"\\u{ord(ch):04x}" if unicodedata.category(ch)[0] == "C" or unicodedata.category(ch) in ("Zl", "Zp") else ch for ch in cut_paths(str(text)))
    return out if len(out) <= limit else out[:limit - 1] + "…"


NOT_FINITE = "<not a finite number>"      # what an answer says where a number is NaN or infinite (no JSON)


def finite(value: Any) -> Any:
    """``value`` with every NaN and infinity (a float, at any depth, in a list or an object's values) written as :data:`NOT_FINITE`, for an answer that is
    dumped as JSON (``allow_nan=False``: RFC 8259 has no NaN). ``value`` itself when it holds none: nothing is copied."""
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, float):
            if not math.isfinite(item):
                break
        elif isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
    else:
        return value

    def rebuild(item: Any) -> Any:
        if isinstance(item, float):
            return item if math.isfinite(item) else NOT_FINITE
        if isinstance(item, dict):
            return {k: rebuild(v) for k, v in item.items()}
        if isinstance(item, (list, tuple)):
            return [rebuild(v) for v in item]
        return item
    return rebuild(value)


def dumps(value: Any, **options: Any) -> str:
    """``json.dumps`` of ``finite(value)`` with ``allow_nan=False``: the one place an answer becomes JSON text, and the guard that no NaN passes."""
    import json
    return json.dumps(finite(value), allow_nan=False, **options)


def _free(text: Any, limit: int) -> str:
    """Free text: control characters other than newline and tab removed, cut at ``limit`` characters."""
    kept = "".join(ch for ch in cut_paths(str(text)) if ch in "\n\t" or not unicodedata.category(ch).startswith("C"))
    return kept if len(kept) <= limit else kept[:limit - 1] + "…"


# ---- settings --------------------------------------------------------------------------------

def _limits(config: Optional[Dict[str, Any]], config_path: Optional[str], n_obs: Optional[int]) -> Dict[str, Any]:
    if config is None:
        from annzarro.cli import load_config
        config = load_config(config_path=config_path, env="production", exit_on_invalid=False)
    defaults = (config.get("ui") or {}).get("defaults") or {}
    limits = config.get("limits") or {}
    threshold = defaults.get("subset_threshold")
    subset = bool(threshold) and n_obs is not None and n_obs > threshold
    return {
        "subset_threshold": threshold,
        "subset_size": defaults.get("subset_size"),
        "default_subset_cells": defaults.get("subset_size") if subset else None,
        "opens_on_subset": subset,
        "max_cells": defaults.get("max_cells"),
        "large_plot_points": defaults.get("large_plot_points"),
        "three_d_max_points": defaults.get("three_d_max_points"),
        "normal_plot_max_points": defaults.get("normal_plot_max_points"),
        "max_levels_per_grouping": limits.get("groups"),
        "max_levels_per_axis_categorical_count_plot": limits.get("grid_categorical_levels"),
        "load_all_prompt": "decided in the browser from its free memory, see ui.memory",
        "memory_guard": (((config.get("ui") or {}).get("memory") or {}).get("enforce")),
    }


# ---- structure -------------------------------------------------------------------------------

def _matrix_kind(entry: Dict[str, Any], name: str, is_x: bool, log1p: bool) -> Dict[str, Optional[str]]:
    """What a matrix probably holds, from names and dtypes only (the values are not read): ``counts``, ``log`` or None."""
    dtype = str(entry.get("dtype") or "")
    if dtype[:1] in ("i", "u") or dtype.startswith(("int", "uint")):
        return {"matrix_kind": "counts", "matrix_kind_basis": "integer dtype"}
    if not is_x and name.lower() in _COUNT_LAYERS:
        return {"matrix_kind": "counts", "matrix_kind_basis": "layer name"}
    if is_x and log1p:
        return {"matrix_kind": "log", "matrix_kind_basis": "uns has log1p"}
    return {"matrix_kind": None, "matrix_kind_basis": None}


def _matrix(entry: Optional[Dict[str, Any]], name: str, is_x: bool, log1p: bool) -> Optional[Dict[str, Any]]:
    if entry is None:
        return None
    out = {"name": label(name), "encoding": label(entry.get("encoding")), "shape": entry.get("shape"),
           "dtype": label(entry.get("dtype")) if entry.get("dtype") else None}
    if "density" in entry:
        out["density"] = entry["density"]
        out["nnz"] = entry.get("nnz")
    out.update(_matrix_kind(entry, name, is_x, log1p))
    return out


def _slot(info: Dict[str, Any]) -> Dict[str, Any]:
    items = []
    for item in info["items"]:
        out = {"name": label(item["name"]), "encoding": label(item.get("encoding")), "shape": item.get("shape"),
               "dtype": label(item["dtype"]) if item.get("dtype") else None}
        if "density" in item:
            out["density"] = item["density"]
        if "column_names" in item:
            out["column_names"] = [label(n) for n in item["column_names"]]
        items.append(out)
    return {"items": items, "total": info["total"], "listed": len(items)}


def _table(info: Dict[str, Any]) -> Dict[str, Any]:
    columns = []
    for c in info["columns"]:
        out: Dict[str, Any] = {"name": label(c["name"]), "kind": c.get("kind"), "dtype": label(c["dtype"]) if c.get("dtype") else None,
                               "nullable": bool(c.get("nullable"))}
        if c.get("kind") == "categorical":
            out["categories"] = c.get("categories")
            out["ordered"] = bool(c.get("ordered"))
            if "labels" in c:
                out["first_labels"] = [label(v) for v in c["labels"]]
            if "colors" in c:
                out["colors"] = c["colors"]
                out["colors_match_categories"] = not c.get("colors_mismatch")
            swatches = [v for v in c.get("label_colors", []) if _COLOUR.match(str(v))]
            if swatches:
                out["first_colors"] = swatches
        columns.append(out)
    return {"index": label(info["index"]) if info.get("index") else None, "columns": columns,
            "total": info["total"], "listed": len(columns)}


def _uns(node: Dict[str, Any], depth: int = 0) -> Dict[str, Any]:
    """The uns tree as names, types and shapes. Stored values (``value``, ``colors``) are not copied: they are free text."""
    out = {"name": label(node.get("name", "")), "type": node.get("type")}
    if node.get("shape") is not None:
        out["shape"] = node["shape"]
    if node.get("dtype"):
        out["dtype"] = label(node["dtype"])
    if node.get("type") == "group":
        out["total"] = node.get("total", 0)
        out["children"] = [_uns(child, depth + 1) for child in node.get("children", [])]
    return out


def _panel_sets(path: str) -> Dict[str, Any]:
    try:
        listing = dataset_panel_sets.read_listing(path)
    except (dataset_info.InfoError, dataset_panel_sets.PanelSetError):
        return {"present": False, "default": None, "sets": [], "note": "The panel sets cannot be read."}
    sets = []
    for s in listing["sets"]:
        item: Dict[str, Any] = {"key": label(s["key"]), "name": label(s.get("name", s["key"])), "bytes": s.get("bytes")}
        if "problem" in s:
            item["problem"] = s["problem"]
        else:
            item.update(open_panels=s.get("open"), panels=s.get("total"), style_only=bool(s.get("styleOnly")),
                        saved_by_version=s["annzarro"] if isinstance(s.get("annzarro"), str) and _VERSION.match(s["annzarro"]) else None)
        sets.append(item)
    return {"present": listing["present"], "default": label(listing["default"]) if listing["default"] else None,
            "sets": sets, "truncated": listing["truncated"], "newer_format": listing.get("newer"),
            "limits": listing["limits"], "note": listing.get("note")}


# ---- about -----------------------------------------------------------------------------------

def _about(path: str, is_remote: bool) -> Dict[str, Any]:
    info = dataset_info.read_info(path, parts=("about", "readme"), remote=is_remote)
    about, readme = info["about"], info["readme"]
    out: Dict[str, Any] = {"present": bool(about.get("present")), "fields": {}}
    for key in _ABOUT_FIELDS:
        value = about.get(key)
        if value in (None, "", []):
            continue
        out["fields"][key] = ([_free(v, 200) for v in value[:50]] if isinstance(value, list)
                              else _free(value, ABOUT_FIELD_CHARS))
    out["readme"] = {"present": bool(readme.get("present")),
                     "text": _free(readme["text"], ABOUT_README_CHARS) if readme.get("text") else None,
                     "cut": bool(readme.get("truncated")) or len(readme.get("text") or "") > ABOUT_README_CHARS}
    return out


# ---- statistics ------------------------------------------------------------------------------

def _numeric(reader, path: str, entity: str, name: str, n: int) -> Optional[np.ndarray]:
    values = reader.get_obs_var_numeric(entity, path, column_name=name)
    if values is not None:
        return np.asarray(values)
    if n > STATS_MAX_OBJECT_ROWS:
        return None
    got = reader.get_obs_var(entity, path, column_names=[name], include_categories=False)
    column = ((got or {}).get("data") or {}).get(name)
    if column is None:
        return None
    return np.array([np.nan if v is None else float(v) for v in column], dtype="float64")


def _column_stats(reader, path: str, entity: str, column: Dict[str, Any], n: int, name_single: bool = True) -> Dict[str, Any]:
    out: Dict[str, Any] = {"name": label(column["name"]), "kind": column["kind"]}
    if n > STATS_MAX_ROWS:
        return {**out, "not_read": "too_many_rows"}
    kind = column["kind"]
    if kind == "categorical":
        if (column.get("categories") or 0) > STATS_MAX_CATEGORIES:
            return {**out, "not_read": "too_many_categories", "levels_total": column.get("categories")}
        got = reader.get_obs_var_codes(entity, path, column_name=column["_raw_name"])
        if got is None:
            return {**out, "not_read": "unsupported_encoding"}
        codes, categories = got
        codes = np.asarray(codes).astype("int64", copy=False)
        valid = codes >= 0
        counts = np.bincount(codes[valid], minlength=len(categories))
        order = np.argsort(-counts, kind="stable")
        order = order[counts[order] > 0] if len(order) > STATS_LEVELS else order
        if not name_single:
            out["single_cell_levels"] = int((counts == 1).sum())
            order = order[counts[order] != 1]
        shown = order[:STATS_LEVELS]
        out.update(cells=int(codes.size), missing=int((~valid).sum()), levels_total=len(categories),
                   levels=[{"level": label(categories[i]), "cells": int(counts[i])} for i in shown],
                   levels_listed=len(shown))
        return out
    if kind in ("integer", "float", "bool"):
        values = _numeric(reader, path, entity, column["_raw_name"], n)
        if values is None:
            return {**out, "not_read": "unsupported_encoding"}
        finite = values[~np.isnan(values)] if values.dtype.kind == "f" else values
        out.update(cells=int(values.size), missing=int(values.size - finite.size),
                   min=float(finite.min()) if finite.size else None, max=float(finite.max()) if finite.size else None)
        if not name_single and finite.size == 1:
            out.update(min=None, max=None)                 # the value of one cell
        return out
    return {**out, "not_read": "not_numeric_or_categorical"}


def _stats(path: str, structure: Dict[str, Any], raw_names: Dict[str, List[str]], budget_s: float, name_single: bool = True) -> Dict[str, Any]:
    from annzarro.core import get_reader
    reader = get_reader(path)
    start = time.monotonic()
    out: Dict[str, Any] = {"budget_s": budget_s, "capped": False, "columns_not_started": 0}
    for entity, axis, rows in (("cells", "obs", structure["n_obs"]), ("genes", "var", structure["n_vars"])):
        columns = []
        for column, raw in zip(structure[axis]["columns"], raw_names[axis]):
            if time.monotonic() - start > budget_s:
                out["capped"] = True
                out["columns_not_started"] += 1
                continue
            try:
                columns.append(_column_stats(reader, path, entity, {**column, "_raw_name": raw}, rows or 0, name_single or axis == "var"))
            except Exception as exc:
                columns.append({"name": label(column["name"]), "kind": column["kind"], "not_read": "read_failed",
                                "error": type(exc).__name__})
        out[axis] = columns
    out["seconds"] = round(time.monotonic() - start, 3)
    return out


# ---- one gene --------------------------------------------------------------------------------

def _gene(path: str, query: str, layer: Optional[str], structure: Dict[str, Any]) -> Dict[str, Any]:
    from annzarro.core import get_reader
    reader = get_reader(path)
    out: Dict[str, Any] = {"query": label(query), "layer": layer or "X", "found": False}
    layer_names = [item["name"] for item in structure["layers"]["items"]]
    if layer and layer != "X" and layer not in layer_names:
        return {**out, "layer_found": False, "layers": layer_names, "note": "There is no layer of that name."}
    from annzarro.agent import names_cache
    from annzarro.core import names_gateway
    try:
        names = names_cache.listed(path, "genes")
    except names_gateway.NotRead as exc:
        return {**out, "note": f"The gene names of this dataset were not read: {exc.cause.value}."}
    hits = [i for i, n in enumerate(names) if n == query]
    exact = bool(hits)
    if not hits:
        folded = query.casefold()
        hits = [i for i, n in enumerate(names) if str(n).casefold() == folded]
    if not hits:
        return {**out, "note": "No gene of that name in the var index."}
    at = hits[0]
    out.update(found=True, matches=len(hits), exact_case=exact, name=label(names[at]), index=at)
    column = (reader.get_X(path, col_indices=[at]) if not layer or layer == "X"
              else reader.get_layer(layer, path, col_indices=[at]))
    values = np.asarray(column, dtype="float64").reshape(-1)
    finite = values[~np.isnan(values)]
    out.update(cells=int(values.size), missing=int(values.size - finite.size),
               min=float(finite.min()) if finite.size else None, max=float(finite.max()) if finite.size else None,
               fraction_above_zero=float((finite > 0).mean()) if finite.size else None)
    return out


# ---- entry -----------------------------------------------------------------------------------

def _raw_column_names(path: str, is_remote: bool) -> Dict[str, List[str]]:
    """The column names as stored (uncut, in the order ``read_info`` lists them): only used to address columns."""
    names: Dict[str, List[str]] = {}
    root, close = dataset_info._open_group(path, is_remote)
    try:
        for axis in ("obs", "var"):
            names[axis] = (dataset_info._frame_columns(root[axis]) if dataset_info._has(root, axis) else [])
    finally:
        close()
    return names


def describe_dataset(dataset, *, stats: bool = False, gene: Optional[str] = None, layer: Optional[str] = None,
                     about: bool = False, config_path: Optional[str] = None, config: Optional[Dict[str, Any]] = None,
                     stats_budget_s: float = STATS_BUDGET_S, name_single: bool = True) -> Dict[str, Any]:
    """What an author needs to know about ``dataset`` (a zarr store, an .h5ad file or a remote zarr URL), as plain dicts.

    Args:
        dataset: The store.
        stats: Add cells per level and min, max and missing count of the obs and var columns (columns only, never a
            matrix), under ``stats_budget_s``; ``stats["capped"]`` says the budget ran out.
        gene: Add whether this gene exists and min, max and the fraction above zero of its column.
        layer: With ``gene``, read this layer instead of X.
        about: Add the dataset's own free text (attribution fields and README); otherwise none is returned.
        config_path: A configuration file, whose limits are reported (default: the built-in defaults). It is loaded as a command loads it, which
            sets the folders of the whole process: a running server gives ``config``.
        config: The configuration itself (``ui`` and ``limits``), where the caller has it; nothing is loaded then.
        stats_budget_s: Seconds ``stats`` may spend before it stops starting columns.
        name_single: False for an agent without Values: a group of one cell is counted (``single_cell_levels``) and not named, the value of a column
            that only one cell has is not told, and ``first_labels`` of the cells' columns, which nobody counted, are left out.

    Raises:
        DescribeError: The dataset cannot be read as AnnData.
    """
    path = str(dataset)
    is_remote = remote.is_remote_path(path)
    if layer and not gene:
        raise DescribeError("layer needs gene")
    try:
        structure = dataset_info.read_info(path, parts=("structure",), remote=is_remote)["structure"]
    except dataset_info.InfoError as exc:
        raise DescribeError(str(exc)) from exc
    except Exception as exc:
        raise DescribeError(f"Cannot read {label(os.path.basename(path.rstrip('/')))} as AnnData: {type(exc).__name__}") from exc
    uns = structure["uns"]
    log1p = any(child.get("name") == "log1p" for child in uns.get("children", []))
    fmt = "h5ad" if os.path.isfile(path) else (f"zarr{dataset_panel_sets._format_of(path) or 2}" if not is_remote else "zarr")
    try:
        panel_sets = _panel_sets(path)
    except Exception:
        panel_sets = {"present": False, "default": None, "sets": [], "note": "The panel sets cannot be read."}
    out: Dict[str, Any] = {
        "dataset": label(os.path.basename(path.rstrip("/"))), "format": fmt,
        "n_obs": structure["n_obs"], "n_vars": structure["n_vars"],
        "X": _matrix(structure["X"], "X", True, log1p),
        "layers": {"items": [_matrix(raw, raw["name"], False, log1p) for raw in structure["layers"]["items"]],
                   "total": structure["layers"]["total"], "listed": len(structure["layers"]["items"])},
        "obsm": _slot(structure["obsm"]), "varm": _slot(structure["varm"]),
        "obsp": _slot(structure["obsp"]), "varp": _slot(structure["varp"]),
        "obs": _table(structure["obs"]), "var": _table(structure["var"]),
        "uns": _uns(uns),
        "raw": ({"X": _matrix(structure["raw"].get("X"), "X", False, False),
                 "shown_in_plots": False} if structure.get("raw") else None),
        "panel_sets": panel_sets,
        "limits": _limits(config, config_path, structure["n_obs"]),
        "capped": structure.get("capped"),
        "caps": {"label_chars": LABEL_CHARS, "columns": structure["caps"]["columns"], "items": structure["caps"]["items"],
                 "category_labels": structure["caps"]["category_labels"]},
        "free_text": "included" if about else "left out; pass about to include the attribution and README",
    }
    if not name_single:
        for column in out["obs"]["columns"]:
            column.pop("first_labels", None)
        out["group_names"] = "in stats, for groups of two or more cells; pass stats. A column that is not read there tells none"
    if about:
        out["about"] = _about(path, is_remote)
    else:
        probe = dataset_info.read_info(path, parts=("about",), remote=is_remote)["about"]
        out["about_present"] = bool(probe.get("present")) or bool(probe.get("has_readme"))
    if stats:
        out["stats"] = _stats(path, structure, _raw_column_names(path, is_remote), float(stats_budget_s), name_single)
    if gene:
        try:
            out["gene"] = _gene(path, gene, layer, out)
        except Exception as exc:
            out["gene"] = {"query": label(gene), "found": None, "note": f"The column could not be read ({type(exc).__name__})."}
    return out


# ---- text ------------------------------------------------------------------------------------

def _q(value: Any) -> str:
    """A dataset string for the text form: always quoted, so it cannot read as part of our sentences."""
    import json
    return json.dumps(value, ensure_ascii=False)


def _shape(shape) -> str:
    return "x".join(str(d) for d in shape) if shape else "?"


def format_text(doc: Dict[str, Any]) -> str:
    """``doc`` (from ``describe_dataset``) as lines; every dataset string is in double quotes."""
    lines = [f"dataset {_q(doc['dataset'])}  {doc['format']}  {doc['n_obs']} cells x {doc['n_vars']} genes"]

    def matrix(m, prefix):
        if not m:
            return
        extra = f", density {m['density']:.3g}" if m.get("density") is not None else ""
        kind = f", {m['matrix_kind']} ({m['matrix_kind_basis']})" if m.get("matrix_kind") else ""
        lines.append(f"{prefix} {_q(m['name'])}: {_q(m['encoding'])} {_shape(m['shape'])} {_q(m['dtype'])}{extra}{kind}")
    matrix(doc["X"], "X")
    for item in doc["layers"]["items"]:
        matrix(item, "layer")
    for slot in ("obsm", "varm", "obsp", "varp"):
        for item in doc[slot]["items"]:
            lines.append(f"{slot} {_q(item['name'])}: {_q(item['encoding'])} {_shape(item['shape'])} {_q(item['dtype'])}")
    for axis in ("obs", "var"):
        t = doc[axis]
        lines.append(f"{axis} columns ({t['listed']} of {t['total']}):")
        for c in t["columns"]:
            more = ""
            if c["kind"] == "categorical":
                more = f", {c.get('categories')} categories"
                if c.get("first_labels"):
                    more += ", first " + ", ".join(_q(v) for v in c["first_labels"])
            lines.append(f"  {_q(c['name'])}: {c['kind']}{more}")
    ps = doc["panel_sets"]
    lines.append(f"panel sets: {len(ps['sets'])}" + (f", default {_q(ps['default'])}" if ps["default"] else ""))
    for s in ps["sets"]:
        lines.append(f"  {_q(s['name'])} (key {_q(s['key'])})" + (f" problem: {s['problem']}" if "problem" in s else ""))
    lim = doc["limits"]
    lines.append(f"limits: opens on a {lim['default_subset_cells']}-cell subset" if lim["opens_on_subset"]
                 else "limits: opens on every cell")
    lines.append("  " + ", ".join(f"{k}={v}" for k, v in lim.items() if k not in ("opens_on_subset", "default_subset_cells")))
    if "stats" in doc:
        st = doc["stats"]
        lines.append(f"stats ({st['seconds']} s of {st['budget_s']} s budget" + (", CAPPED" if st["capped"] else "") + "):")
        for axis in ("obs", "var"):
            for c in st[axis]:
                if "not_read" in c:
                    lines.append(f"  {axis} {_q(c['name'])}: not read ({c['not_read']})")
                elif "levels" in c:
                    lines.append(f"  {axis} {_q(c['name'])}: missing {c['missing']}; " +
                                 ", ".join(f"{_q(lv['level'])}={lv['cells']}" for lv in c["levels"]))
                else:
                    lines.append(f"  {axis} {_q(c['name'])}: min {c['min']}, max {c['max']}, missing {c['missing']}")
    if "gene" in doc:
        g = doc["gene"]
        if g.get("found"):
            lines.append(f"gene {_q(g['name'])} in {_q(g['layer'])}: min {g['min']}, max {g['max']}, "
                         f"fraction above zero {g['fraction_above_zero']}")
        else:
            lines.append(f"gene {_q(g['query'])}: not found" + (f" ({g['note']})" if g.get("note") else ""))
    if "about" in doc:
        for key, value in doc["about"]["fields"].items():
            lines.append(f"about {key}: {_q(value)}")
        if doc["about"]["readme"]["text"]:
            lines.append("readme: " + _q(doc["about"]["readme"]["text"]))
    return "\n".join(lines)

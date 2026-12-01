"""One row of an obsp matrix as the cells that have a value: ``(columns, values)``, read without a dense row.

A cell plot of 95.6 million cells coloured by an obsp row (the cells a cell is connected to) cannot ask for the
row as 95.6 million numbers: a dense reply is 380 MB and the reader refuses it. A kNN or connectivities matrix
holds a handful of entries per row, so the reply is those entries, and the browser fills the rest as "no value".

What a read costs depends on how the matrix is stored, and is sized from the metadata before anything is read:

    csr    the row's own stretch of ``indices`` and ``data``: its entries, whatever the cell count.
    csc    no stretch holds a row: every stored index is looked at, a block at a time (the memory is a block;
           the time is the stored entries). Refused once the stored entries are more than ``max_scan_entries``.
    dense  the row is every column: refused when one row is over server.max_read_mb.
"""
from __future__ import annotations

from typing import Optional, Tuple

import numpy as np

from . import cell_sources as cs
from . import cost_limits, read_guard
from .gene_score import ScoreError

#: Bytes a stored entry costs a reply: a column (int64) and a value (float64) as the JSON is built
ENTRY_BYTES = 16


def _refuse_scan(entries: int, name: str) -> None:
    most = cost_limits.get("obsp_row_scan_max_entries")
    if entries > most:
        raise ScoreError(422, "obsp_row_too_costly",
                         f"{name} is stored by column (csc), so one cell's row is found by looking at all "
                         f"{entries:,} stored entries; the limit is {most:,}. Rewrite it as csr, or use an obs "
                         "or obsm column.", entries=int(entries), limit=int(most))


def _too_large(name: str, entries: int, shape) -> read_guard.ReadTooLargeError:
    limit = read_guard.limit_bytes()
    need = int(entries) * ENTRY_BYTES
    return read_guard.ReadTooLargeError(
        f"One row of {name} would hold about {need / 2 ** 20:,.0f} MB in memory; the limit is "
        f"{limit / 2 ** 20:,.0f} MB (server.max_read_mb).", limit, need,
        [{"element": name, "shape": list(shape), "rows": 1, "estimated_mb": round(need / 2 ** 20, 1)}])


def read_row(reader, dataset_path: str, key: str, row: int) -> Tuple[np.ndarray, np.ndarray, int]:
    """``(columns, values, n_columns)`` of dataset row ``row`` of ``obsp/<key>``: the columns (dataset rows,
    ascending) that have a stored value and those values; ``n_columns`` is the matrix's width."""
    name = f"obsp/{key}"
    with cs.root(reader, dataset_path) as store:
        if "obsp" not in store or key not in store["obsp"]:
            raise cs._key_not_found(f"obsp '{key}'")
        node = store["obsp"][key]
        if not cs.is_group(node):
            return _dense(node, name, row)
        enc = str(node.attrs.get("encoding-type", ""))
        if enc not in ("csr_matrix", "csc_matrix"):
            raise ScoreError(422, "obsp_unsupported", f"{name} is not a matrix.")
        shape = node.attrs.get("shape")
        shape = tuple(int(v) for v in shape) if shape is not None else cs._describe(node)[0]
        if not 0 <= row < shape[0]:
            raise ScoreError(400, "row_invalid", f"Row {row} is outside the {shape[0]:,} rows of {name}.")
        if enc == "csr_matrix":
            return _csr(node, name, row, shape)
        return _csc(reader, node, name, row, shape)


def _dense(node, name: str, row: int):
    shape = tuple(int(v) for v in node.shape)
    if len(shape) != 2:
        raise ScoreError(422, "obsp_unsupported", f"{name} is not a matrix.")
    if not 0 <= row < shape[0]:
        raise ScoreError(400, "row_invalid", f"Row {row} is outside the {shape[0]:,} rows of {name}.")
    if shape[1] * ENTRY_BYTES > read_guard.limit_bytes():
        raise _too_large(name, shape[1], shape)
    values = np.asarray(node[row, :])
    return np.arange(shape[1], dtype=np.int64), values, shape[1]


def _csr(node, name: str, row: int, shape):
    indptr = node["indptr"]
    lo, hi = (int(v) for v in np.asarray(indptr[row:row + 2]))     # two entries of the pointer, not all of it
    if (hi - lo) * ENTRY_BYTES > read_guard.limit_bytes():
        raise _too_large(name, hi - lo, shape)
    columns = np.asarray(node["indices"][lo:hi], dtype=np.int64)
    values = np.asarray(node["data"][lo:hi])
    order = np.argsort(columns, kind="stable")
    return columns[order], values[order], shape[1]


def _csc(reader, node, name: str, row: int, shape):
    entries = int(node["indptr"][int(node["indptr"].shape[0]) - 1])
    _refuse_scan(entries, name)
    if not hasattr(reader, "_minor_axis_slice"):
        raise ScoreError(422, "obsp_row_too_costly",
                         f"{name} is stored by column (csc); a row of it is read only from a zarr store.")
    got = reader._minor_axis_slice(node, shape, [row], axis="row").tocoo()
    order = np.argsort(got.col, kind="stable")
    return got.col[order].astype(np.int64), np.asarray(got.data)[order], shape[1]

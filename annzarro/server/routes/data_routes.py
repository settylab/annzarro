"""
Data access routes for the Annzarro server.

This module contains routes for accessing AnnData matrix data,
including X, obs, var, obsm, varm, obsp, varp, etc.
"""

import contextlib
import errno
import os
import logging
import time
import numpy as np
from annzarro.utils import json_bounds
from functools import partial
from pathlib import Path
from flask import jsonify, request, current_app as app
import json
import re

from werkzeug.exceptions import RequestEntityTooLarge

from ...core.dataset_panel_sets import shared_set
from ...core import zarr_reader
from ...core.user_error import client_text, is_own, public_message
from annzarro.utils.host_words import hw
from ...core.zarr_reader import ZarrFormatError, UnsupportedEncodingError
from ...core import axis_marks
from ...core import process_file
from ...core import get_reader
from ...core import name_index
from ...core import name_repeats
from ...core import read_guard
from ...core.read_guard import ReadTooLargeError, ReadBusyError
from ...core.h5ad_write_flag import StaleWriteFlagError
from ...core import subset as cell_subset
from .. import access, atomic_store, axis_guard, confinement, panel_sets, permissions, session_quota, session_store
from .. import disk_looks, http_cache, listing_probes, path_display, request_body, storage_look
from . import compute_stream, dataset_folders, dataset_lookup
from ...core.array_response import wants_binary, wants_codes, numeric_json_text
from ...core import obsp_row
from ...core.gene_score import ScoreError
from ...core import categories as category_rules
from ...core import remote
from ...core.remote import is_remote_path, is_timeout, timeout_message
from ...data.scan import DEFAULT_MAX_ENTRIES as DEFAULT_SCAN_ENTRIES

logger = logging.getLogger(__name__)


# The listing's probe cache and its prober live in server/listing_probes.py; these names stay
# because the tests and the routes below reach them here (the same objects, not copies).
_LISTING_PROBE_CACHE = listing_probes.CACHE
_LISTING_PROBE_FAILURES = listing_probes.FAILURES

# Pause before the one retry of a first failure (chosen: long enough for a
# link swap or a writer's rename to land, short against a listing's cost).
_LISTING_RETRY_DELAY_S = 0.2

_LISTING_SIGNATURE_MEMBERS = listing_probes.SIGNATURE_MEMBERS
_listing_signature = listing_probes.signature
_probe_dataset_counts = listing_probes.probe_counts


def _listdir(path):
    """Entries of ``path``, or none when it cannot be read."""
    try:
        return sorted(os.listdir(path))
    except OSError as exc:
        logger.warning(f"Error listing directory {path}: {exc}")
        return []


def _category_rules_for(reader, dataset_path, entity, column_names, n_rows):
    """Apply core/categories.py to one obs/var request before it reads.

    Returns ``(n_categories, used_only, ranked)`` for a single requested
    column (None, False, False otherwise). No reply is refused for its
    labels: a compact one is streamed (core/array_response.py).
    """
    if not column_names or len(column_names) != 1:
        return None, False, False
    column = column_names[0]
    count = category_rules.category_count(reader.get_metadata(dataset_path), entity, column)
    wanted = (request.args.get("categories") or "").lower()
    if wanted == "ranked":
        return count, False, True
    return count, wanted == "used", False


def _category_labels_response(reader, dataset_path, entity, column_names):
    """``category_ranks=r1,r2,...`` with one column: the labels of those ranks
    of the column's whole-column ranking (the legend's names), or None when
    the request does not ask for them."""
    raw = request.args.get("category_ranks")
    if raw is None:
        return None
    if not column_names or len(column_names) != 1:
        raise DataRequestError(400, "bad_request", "category_ranks needs exactly one column")
    ranks = _parse_indices(raw) or []
    if len(ranks) > category_rules.MAX_RANK_LABELS:
        raise DataRequestError(400, "cap_exceeded",
                               f"at most {category_rules.MAX_RANK_LABELS} category_ranks per request")
    get_labels = getattr(reader, "get_category_labels", None)
    got = get_labels(entity=entity, dataset_path=dataset_path, column_name=column_names[0],
                     ranks=ranks, with_ids=True, with_stats=True) if get_labels else None
    if got is None:
        raise DataRequestError(400, "not_categorical", f"'{column_names[0]}' is not a categorical column")
    labels, ids, codes, counts = got
    # ids: each category's level id from its stored value (what a set's member names); a label is for display only,
    # and a number beyond 2**53 or a float32 does not survive JSON into JavaScript as the value it was
    return jsonify({"column": column_names[0], "ranks": ranks, "labels": labels, "ids": ids,
                    "codes": codes, "counts": counts})


def _axis_rows(reader, dataset_path, indices, axis):
    """Rows a request reads: those named, else the axis length."""
    if indices:
        return len(indices)
    shape = (reader.get_metadata(dataset_path) or {}).get("shape") or (0, 0)
    return int(shape[axis]) if len(shape) > axis else 0


def _stale_write_flag_response(exc):
    """An .h5ad file that a killed program left marked "open for writing": HDF5 refuses to open it, nobody holds it. The sentence
    says what the mark is and what to do (core/h5ad_write_flag.py); ``reason`` lets the desktop app offer to clear it."""
    return jsonify({"error": str(exc), "reason": "stale_write_flag", "exception": type(exc).__name__}), 409


def _reader_error_response(exc, dataset_path):
    """Turn a reader-construction failure into a response that names the CAUSE.

    Every data route used to answer a bare catch-all handler with
    ``{"error": "Cannot handle this file type"}, 400`` -- one sentence that was
    wrong for most of the exceptions reaching it. A dataset path that does not
    exist is not a file-type problem, and reporting it as one sends whoever
    reads that message to the wrong question. Measured live 2026-08-28:
    ``/api/v1/data/obs?dataset_path=/nope/nothing.zarr`` answered
    ``400 Cannot handle this file type``.

    ``reason`` is a machine-readable code the front end maps onto a coverage
    state (``static/js/utils/coverage.js``); ``error`` stays the human sentence.
    Both are additive, so a client reading only ``error`` is unaffected.

    Remote stores add two causes that are neither "not found" nor "bad type":
    the server's remote-store policy (or the store itself) refusing access,
    and the optional remote dependencies not being installed. The exception
    text is returned as-is for those because it names the fix (the config key,
    the pip extra); it never contains credentials, which are not accepted in
    URLs (``core/remote.py``).

    A remote store that stops answering is a 504: the failure is upstream of
    this server, and retrying later may well succeed, unlike a 500.
    """
    if isinstance(exc, atomic_store.LockTimeout):
        raise exc               # being written: 503 busy, by the app's handler
    if isinstance(exc, DataRequestError):
        return _data_request_error_response(exc)
    if isinstance(exc, ReadTooLargeError):
        return _read_too_large_response(exc)
    if isinstance(exc, ReadBusyError):
        return _read_busy_response(exc)
    if isinstance(exc, StaleWriteFlagError):
        return _stale_write_flag_response(exc)
    if isinstance(exc, KeyError):
        return jsonify({"error": client_text(exc, "Key not found"),
                        "reason": "key_not_found"}), 404
    exceeded = remote.find_deadline_exceeded(exc)
    if exceeded is not None:
        return _remote_deadline_response(exceeded)
    if is_timeout(exc):
        return jsonify({
            "error": (timeout_message(dataset_path) if is_remote_path(dataset_path)
                      else f"Timed out reading {dataset_path}"),
            "reason": "remote_timeout",
            "exception": type(exc).__name__,
        }), 504
    if isinstance(exc, PermissionError):
        return jsonify({
            "error": client_text(exc, f"{hw('Actor')} may not read this dataset"),
            "reason": "access_denied",
            "exception": type(exc).__name__,
        }), 403
    if isinstance(exc, ImportError):
        return jsonify({
            "error": client_text(exc, "A package that reading this dataset needs is missing"),
            "reason": "missing_dependency",
            "exception": type(exc).__name__,
        }), 501
    if isinstance(exc, FileNotFoundError):
        return jsonify({
            # A remote miss may also mean "needs credentials"; its text says so.
            "error": (client_text(exc, f"Dataset not found: {dataset_path}") if is_remote_path(dataset_path)
                      else f"Dataset not found: {access.spelled(dataset_path)}"),
            "reason": "not_found",
            "exception": type(exc).__name__,
        }), 404
    if isinstance(exc, ZarrFormatError):
        # The store's zarr format is one this server's zarr cannot read: the text
        # says what the store is and the two fixes. 400, as for every unreadable type.
        return jsonify({
            "error": str(exc),
            "reason": "unsupported_type",
            "exception": type(exc).__name__,
        }), 400
    if isinstance(exc, UnsupportedEncodingError):
        # One member of a readable dataset, not the dataset's type: the text
        # names the member and the encoding.
        return jsonify({
            "error": str(exc),
            "reason": "unsupported_type",
            "exception": type(exc).__name__,
        }), 400
    if isinstance(exc, ValueError):
        logger.warning("Unsupported dataset type for %s: %s", dataset_path, exc)
        return jsonify({
            "error": (f"Unsupported dataset type for {dataset_path}: {exc}" if is_own(exc)
                      else f"Unsupported dataset type for {dataset_path}"),
            "reason": "unsupported_type",
            "exception": type(exc).__name__,
        }), 400
    reason = getattr(exc, "reason", None)
    if reason == "stale_metadata":
        return jsonify({
            "error": str(exc),
            "reason": reason,
            "exception": type(exc).__name__,
        }), 500
    logger.exception("Unhandled error serving %s", dataset_path)
    return jsonify({
        "error": public_message(f"Failed to read {dataset_path}", exc),
        "reason": "read_failed",
        "exception": type(exc).__name__,
    }), 500


def _request_cap(name):
    """The ``max_cells``/``max_genes`` cap a client asked for, or None.

    It is the client's own guard against asking for more than it can draw
    (the frontend sends ui.defaults.max_cells/max_genes). It is not a server
    limit: a client can send any value. The server-side settings that used
    to provide its default (max_cells_per_request, max_genes_per_request)
    were removed for that reason.
    """
    raw = request.args.get(name)
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _cap_error_response(requested, limit, unit, axis_hint):
    """A cap rejection that says it IS a cap, in a field a client can branch on.

    The wording is unchanged so existing clients keep working; ``reason`` lets
    the UI render "truncated by a cap" instead of a generic read failure.
    """
    return jsonify({
        "error": f"Too many {unit} requested: {requested}. "
                 f"Maximum allowed is {limit}. {axis_hint}",
        "reason": "cap_exceeded",
        "requested": requested,
        "limit": limit,
        "unit": unit,
    }), 400

#: Fallback for ``max_response_elements`` when the config does not set it.
DEFAULT_MAX_RESPONSE_ELEMENTS = 10_000_000

#: Fallback for ``max_pairwise_response_elements``: the cap on a multi-row obsp/varp reply. Lower than the
#: general one because a pairwise row is as wide as the dataset: on a 1,296,799-cell matrix 7 rows fit under
#: 10M elements and their JSON reply held ~2 GB in the worker (measured, v0.8.2); 2M holds ~0.4 GB.
DEFAULT_MAX_PAIRWISE_RESPONSE_ELEMENTS = read_guard.DEFAULT_PAIRWISE_RESPONSE_ELEMENTS


def _matrix_shape(reader, dataset_path, kind, key=None):
    """(rows, cols) of the matrix a route would slice, from cached metadata.

    None when the shape cannot be known cheaply; the guard then stands aside
    rather than refusing a request it cannot size.
    """
    try:
        meta = reader.get_metadata(dataset_path)
    except Exception:
        return None
    shape = tuple(meta.get("shape") or ())
    if len(shape) < 2:
        return None
    n_obs, n_vars = int(shape[0]), int(shape[1])
    if kind == "X":
        return (n_obs, n_vars)
    if kind == "layer":
        info = (meta.get("layers_info") or {}).get(key) or {}
        layer_shape = tuple(info.get("shape") or ())
        return tuple(int(d) for d in layer_shape) if len(layer_shape) == 2 else (n_obs, n_vars)
    if kind == "obsp":
        return (n_obs, n_obs)
    if kind == "varp":
        return (n_vars, n_vars)
    if kind in ("obsm", "varm"):
        info = (meta.get(f"{kind}_info") or {}).get(key) or {}
        width = tuple(info.get("shape") or ())
        cols = int(width[1]) if len(width) == 2 else None
        return (n_obs if kind == "obsm" else n_vars, cols)
    return None


def _response_too_large(reader, dataset_path, kind, key, rows, cols, single_column=False):
    """A 413 when the slice would exceed ``max_response_elements`` (for obsp/varp also
    ``max_pairwise_response_elements``, whichever is lower), else None.

    One full row or column is always allowed: that is the unit every view in
    the client asks for (a gene column, a cell row, an embedding axis, a kNN
    row), and its size is fixed by the dataset, not by the request. The cap
    stops what no view needs -- whole matrices and multi-vector blocks, like
    the 838 MB ``/data/layer`` reply and the worker timeouts seen in
    production -- before anything is read.
    """
    shape = _matrix_shape(reader, dataset_path, kind, key)
    if shape is None:
        return None
    n_rows = len(rows) if rows is not None else shape[0]
    if single_column:
        n_cols = 1
    elif cols is not None:
        n_cols = len(cols)
    else:
        n_cols = shape[1]
    if n_cols is None or n_rows <= 1 or n_cols <= 1:
        return None
    limit = int(app.config.get("max_response_elements", DEFAULT_MAX_RESPONSE_ELEMENTS))
    setting = "max_response_elements"
    if kind in ("obsp", "varp"):
        pairwise = int(app.config.get("max_pairwise_response_elements", DEFAULT_MAX_PAIRWISE_RESPONSE_ELEMENTS))
        if pairwise < limit:
            limit, setting = pairwise, "max_pairwise_response_elements"
    requested = n_rows * n_cols
    if requested <= limit:
        return None
    return jsonify({
        "error": f"Response too large: {n_rows} x {n_cols} = {requested} elements requested "
                 f"from {kind}{'/' + key if key else ''}; the limit is {limit} "
                 f"({setting}). Request one row or column, or fewer of them.",
        "reason": "response_too_large",
        "requested": requested,
        "limit": limit,
        "shape": [n_rows, n_cols],
    }), 413


def _path_too_large(dataset_path, data_path, row_indices, col_indices):
    """A 413 (or the reader's error) when a ``path`` like ``obsp/key`` or
    ``X`` would be a response over max_response_elements, else None."""
    parts = (data_path or "X").strip("/").split("/")
    kind = {"X": "X", "layers": "layer", "obsm": "obsm", "varm": "varm",
            "obsp": "obsp", "varp": "varp"}.get(parts[0])
    if kind is None:
        return None
    if kind in ("obsp", "varp"):
        try:
            read_guard.require_rows(row_indices, data_path)
        except ReadTooLargeError as exc:      # RowsRequiredError
            return _read_too_large_response(exc)
    try:
        return _response_too_large(
            get_reader(dataset_path), dataset_path, kind,
            parts[1] if len(parts) > 1 else None, row_indices, col_indices,
            single_column=len(parts) == 3 and kind in ("obsm", "varm"))
    except Exception as exc:
        return _reader_error_response(exc, dataset_path)


class DataRequestError(Exception):
    """A request the dataset cannot answer: a key it does not have, an index
    outside an axis. Answered as ``status`` with a ``reason`` code instead of
    ``200`` and empty data, which looked like a dataset with nothing in it."""

    def __init__(self, status, reason, message):
        super().__init__(message)
        self.status, self.reason, self.message = status, reason, message


def _read_too_large_response(exc):
    """413 for a read over server.max_read_mb; ``elements`` names what to drop."""
    if isinstance(exc, read_guard.RowsRequiredError):
        return jsonify({"error": str(exc), "reason": exc.reason}), 400
    if isinstance(exc, read_guard.ResponseTooLargeError):
        return jsonify({"error": str(exc), "reason": exc.reason, "requested": exc.requested,
                        "limit": exc.limit, "shape": exc.shape}), 413
    return jsonify({
        "error": str(exc),
        "reason": "read_too_large",
        "limit_name": exc.limit_name,
        "limit_mb": round(exc.limit_bytes / 2 ** 20, 1),
        "requested_mb": round(exc.requested_bytes / 2 ** 20, 1),
        "elements": exc.elements,
    }), 413


def _remote_deadline_response(exc):
    """504 when one request used up server.remote_request_timeout_s on a remote store."""
    return jsonify({
        "error": str(exc),
        "reason": "remote_deadline",
        "limit_name": "remote_request_timeout_s",
        "limit_s": exc.seconds,
        "host": exc.host,
    }), 504


def _read_busy_response(exc):
    """503 + Retry-After when the pairwise reads in flight hold the budget."""
    reply = jsonify({"error": str(exc), "reason": "read_busy",
                     "retry_after_s": exc.retry_after_s})
    reply.status_code = 503
    reply.headers["Retry-After"] = str(exc.retry_after_s)
    return reply


def _quota_refused_response(exc):
    """409 when a panel set would pass the quotas (server.max_sessions*)."""
    return jsonify({"error": str(exc), "reason": exc.reason, "limit": exc.limit, "used": exc.used}), 409


def _data_request_error_response(exc):
    return jsonify({"error": exc.message, "reason": exc.reason}), exc.status


#: For each route: (metadata field holding its keys or None, row axis, col axis).
#: An axis is "obs" / "var" (length n_obs / n_vars), "key" (the second
#: dimension of the requested matrix) or None (no such index).
_SLOTS = {
    "X": (None, "obs", "var"),
    "layers": ("layers", "obs", "var"),
    "obs": (None, "obs", None),
    "var": (None, None, "var"),
    "obsm": ("obsm", "obs", "key"),
    "varm": ("varm", "var", "key"),
    "obsp": ("obsp", "obs", "obs"),
    "varp": ("varp", "var", "var"),
    "uns": ("uns", None, None),
}


def _check_request(dataset_path, reader, slot, key=None, rows=None, cols=None, columns=None):
    """Refuse what the dataset cannot answer, before reading anything.

    Raises DataRequestError: 404 ``key_not_found`` for a missing layer,
    obsm/varm/obsp/varp/uns key, obs/var column or X; 400
    ``index_out_of_range`` for an index at or beyond the axis length. Uses
    the (cached) metadata the routes already rely on; when the reader cannot
    say (no metadata), nothing is refused here.
    """
    metadata = reader.get_metadata(dataset_path)
    if not metadata:
        return
    field, row_axis, col_axis = _SLOTS[slot]
    if slot == "X" and metadata.get("has_X") is False:
        raise DataRequestError(404, "key_not_found", "This dataset has no X matrix.")
    if field and key is not None:
        keys = (metadata.get(field) or {}).get("keys")
        # A dataset WITHOUT the group (no obsp/varp/layers at all) lists no
        # keys rather than "unknown": every key is missing. It used to fall
        # through to the reader and answer 200 {"data": []}, which the client
        # must read as "listed but unreadable" and showed as "failed to read".
        if keys is None and metadata.get(f"has_{field}") is False:
            keys = []
        top = key.split("/", 1)[0] if slot == "uns" else key
        # layer 'X' is the X matrix when no layer has that name (readers' get_layer)
        x_as_layer = slot == "layers" and key == "X" and metadata.get("has_X") is not False
        if keys is not None and top not in keys and not x_as_layer:
            raise DataRequestError(404, "key_not_found", f"No {field} key '{key}' in this dataset.")
    if columns and slot in ("obs", "var"):
        known = metadata.get(f"{slot}_columns")
        missing = [c for c in columns if known is not None and c not in known and c != "_index"]        # the names, whatever their column is called
        if missing:
            # a group of columns asked for by its own name (an old link): say which names the dataset has
            hints = [", ".join(k for k in known if k.startswith(c + "/"))[:200] for c in missing]
            hint = "".join(f" '{c}' is a table of columns here: ask for {h}." for c, h in zip(missing, hints) if h)
            raise DataRequestError(404, "key_not_found",
                                   f"No {slot} column {', '.join(repr(c) for c in missing)} in this dataset.{hint}")
    shape = metadata.get("shape") or ()
    lengths = {"obs": shape[0] if len(shape) > 0 else None,
               "var": shape[1] if len(shape) > 1 else None}
    if field in ("obsm", "varm") and key is not None:
        key_shape = ((metadata.get(f"{field}_info") or {}).get(key) or {}).get("shape")
        lengths["key"] = key_shape[1] if key_shape and len(key_shape) > 1 else None
    row_length = lengths.get(row_axis) if row_axis else None
    if isinstance(reader, cell_subset.DatasetRowsView):
        # rows name dataset rows; columns stay positions among the cells shown
        row_length = reader.n_obs
    col_length = lengths.get(col_axis) if col_axis else None
    for name, indices, length in (("rows", rows, row_length), ("cols", cols, col_length)):
        if indices and length is not None:
            bad = [i for i in indices if i >= length]
            if bad:
                raise DataRequestError(
                    400, "index_out_of_range",
                    f"{name} index {bad[0]} is out of range: this axis has {length} entries (0-{length - 1}).")


def _key_refusal(dataset_path, slot, key):
    """The 404 ``key_not_found`` response for a slot key the dataset does not have, else None. For routes that read
    through the zarr reader directly, whose own answer to a missing key is an empty reply."""
    try:
        _check_request(dataset_path, get_reader(dataset_path), slot, key=key)
    except DataRequestError as exc:
        return _data_request_error_response(exc)
    except Exception:                      # the route's own handling names an unreadable dataset
        return None
    return None


#: The first part of a ``by_path`` path, and the slot whose keys it names.
_BY_PATH_SLOTS = {"layers": "layers", "obsm": "obsm", "varm": "varm", "obsp": "obsp", "varp": "varp"}


def _by_path_refusal(dataset_path, data_path):
    """400 ``bad_path`` for a path the route cannot read, 404 ``key_not_found`` for a key the dataset does not have."""
    parts = data_path.strip("/").split("/")
    if parts == ["X"]:
        return None
    if len(parts) < 2 or parts[0] not in _BY_PATH_SLOTS or not all(parts):
        return _data_request_error_response(DataRequestError(
            400, "bad_path", f"'{data_path}' is not a path this route reads: use X, or layers/<key>, obsm/<key>, "
                             "varm/<key>, obsp/<key>, varp/<key> (obsm and varm may add /<column>)."))
    return _key_refusal(dataset_path, _BY_PATH_SLOTS[parts[0]], parts[1])


def _reader_for(dataset_path, dataset_rows=False, subset_raw=None):
    """The reader for a cell-axis request: the dataset, or with a ``subset``
    parameter the subset of its cells (core/subset.py).

    With a subset, every cell position in the request and the response is a
    position in the subset, and whole-axis reads return the subset's cells,
    so obs, obsm, obsp, X and layers all describe the same cells. With
    ``dataset_rows`` the cells the request names are dataset rows instead
    (see _row_indices); everything else stays the subset's. ``subset_raw`` is
    the spec to apply in place of the request's (the pruned spec of a carry).
    """
    reader = get_reader(dataset_path)
    raw = request.args.get("subset") if subset_raw is None else subset_raw
    if raw is None:
        return reader
    try:
        # `client` (a page's id, sent with /data/subset) lets a newer request of
        # that page stop this subset's computation; `priority=low` is a
        # prefetch that any real request stops (core/subset.py claim)
        resolved = cell_subset.resolve(reader, dataset_path, raw, app.config,
                                       client=request.args.get("client"),
                                       low=request.args.get("priority") == "low")
    except cell_subset.SubsetError as exc:
        raise DataRequestError(exc.status, exc.reason, exc.message)
    if resolved is None:
        return reader
    view = cell_subset.SubsetView(reader, resolved)
    return view.at_dataset_rows() if dataset_rows else view


def _row_indices():
    """The cells a cell-axis read names: ``(indices, by_dataset_row)``.

    ``rows`` are positions among the cells shown (the subset's, when one
    is in effect). ``dataset_rows`` are rows of the dataset, so a cell the
    subset does not show (a focused cell from another part) can be read;
    without a subset the two are the same. They are separate names so the
    two index spaces never mix silently, and sending both is refused.
    """
    rows = _parse_indices(request.args.get("rows"))
    dataset_rows = _parse_indices(request.args.get("dataset_rows"))
    if dataset_rows is None:
        return rows, False
    if rows is not None:
        raise DataRequestError(400, "rows_conflict",
                               "Send rows (positions among the cells shown) or dataset_rows "
                               "(rows of the dataset), not both.")
    return dataset_rows, True


#: Cell-dependent routes that read the store directly and cannot apply a
#: subset. They refuse one rather than answer for every cell.
_SUBSET_UNAWARE_ENDPOINTS = ("get_paginated_data", "get_statistics", "get_data_by_path")

#: Routes that read cells by dataset row (``dataset_rows``). Any other route
#: refuses the parameter rather than ignore it and answer for every row.
_DATASET_ROWS_ENDPOINTS = ("get_data_X", "get_layer", "get_obs", "get_obsm", "get_obsp",
                           "locate_subset_rows")

#: What this server's cell-axis routes understand beyond rows=; the client
#: sends dataset_rows only to a server that lists it.
SUBSET_FEATURES = ["dataset_rows", "locate", "names_scope", "locate_parts", "carry"]

#: Rows one /data/subset/locate call translates.
MAX_LOCATE_ROWS = 1000


def register_data_routes(app, api_version):
    """
    Register data access routes with the Flask app.
    
    Args:
        app: Flask application instance
        api_version: API version string
    """
    name_index.configure(app.config.get("name_index_max_mb"), app.config.get("name_search_scan_names"),
                         app.config.get("name_search_max_regex_chars"), app.config.get("name_search_timeout_s"))
    read_guard.configure(app.config.get("max_read_mb"), app.config.get("read_budget_mb"),
                         app.config.get("read_wait_s", 5), app.config.get("read_user_share_percent"))
    read_guard.configure_pairwise(app.config.get("max_pairwise_response_elements"),
                                  app.config.get("max_response_elements"))
    compute_stream.configure(app.config.get("compute_budget_mb"), app.config.get("group_code_cache_mb"))
    axis_marks.configure(app.config.get("watch_names", True))
    # Sharing and the subset places exist for a server other people use. On a
    # single-user server (the desktop app, `annzarro start` on loopback without
    # login) its one user is everyone: they get the whole budget and every thread.
    shared = confinement.is_hosted(app.config)
    cell_subset.configure(app.config.get("subset_budget_mb") if shared else cell_subset.UNLIMITED_BUDGET // 2 ** 20,
                          app.config.get("subset_wait_s"), app.config.get("read_user_share_percent"))

    @app.before_request
    def _name_the_requester():
        # whose reads these are, for each one's share of the read budget, the
        # subset places and the subset cache: the logged-in user, else the
        # client address (the proxy's, with proxy_count; an IPv6 /64 is one).
        # A static file reads no data, and reading the session would make its reply `Vary: Cookie`
        # and so uncacheable for a shared cache (static_files.py).
        if request.endpoint == "static":
            read_guard.requester(None)
            return
        read_guard.requester((permissions.current_user()[0]
                              or read_guard.address_requester(request.remote_addr)) if shared else None)
    app.register_error_handler(ReadTooLargeError, _read_too_large_response)
    app.register_error_handler(ReadBusyError, _read_busy_response)
    app.register_error_handler(StaleWriteFlagError, _stale_write_flag_response)
    app.register_error_handler(remote.RemoteDeadlineExceeded, _remote_deadline_response)

    @app.before_request
    def _start_remote_deadline():
        # on every request: gthread workers reuse their threads
        remote.request_deadline(remote.get_remote_policy().request_timeout)

    @app.teardown_request
    def _end_remote_deadline(_exc):
        remote.request_deadline(None)
    dataset_folders.register_dataset_folder_routes(app, api_version)
    dataset_lookup.register_dataset_lookup_routes(app, api_version)
    from . import gene_score as gene_score_routes
    gene_score_routes.register_gene_score_routes(app, api_version)
    gene_score_routes.register_matrix_kind_route(app, api_version)
    from . import cell_groups as cell_groups_routes
    cell_groups_routes.register_cell_groups_routes(app, api_version)

    http_cache.install_gzip(app)
    # after the compression is registered, so it runs before it: a restricted user is shown display paths only
    path_display.install(app)

    app.register_error_handler(DataRequestError, _data_request_error_response)
    app.register_error_handler(session_quota.QuotaRefused, _quota_refused_response)

    @app.route(f"/api/{api_version}/data/info", methods=["GET"])
    @access.gate("dataset")
    def get_data_info():
        """
        Get information about a dataset.
        
        Query parameters:
            dataset_path: Path to the dataset.
        
        Returns:
            JSON response with dataset information
        """
        # Get dataset path
        dataset_path = request.args.get("dataset_path")
        
        # Handle legacy dataset_id parameter
        if not dataset_path:
            dataset_path = request.args.get("dataset_id")
        
        if not dataset_path:
            return jsonify({"error": "dataset_path parameter is required"}), 400
            
        # Use the direct access approach for stateless operation
        try:
            # h5ad files have their own reader; the zarr reader refuses them
            reader = get_reader(dataset_path)
            if reader is zarr_reader:
                _, metadata = zarr_reader.open_dataset_by_path(dataset_path, use_cache=True)
            else:
                metadata = reader.get_metadata(dataset_path)
            
            # Format basic info
            shape = metadata.get('shape', (0, 0))
            info = {
                "path": dataset_path,
                "name": Path(dataset_path).stem.replace("_", " ").title(),
                "shape": shape,
                "n_obs": shape[0] if len(shape) > 0 else 0,
                "n_vars": shape[1] if len(shape) > 1 else 0,
                "has_obs": metadata.get("has_obs", False),
                "has_var": metadata.get("has_var", False),
                "has_obsm": metadata.get("has_obsm", False),
                "has_varm": metadata.get("has_varm", False),
                "has_layers": metadata.get("has_layers", False),
                "has_uns": metadata.get("has_uns", False),
                "obs_columns": metadata.get("obs_columns", []),
                "var_columns": metadata.get("var_columns", []),
                "layers": metadata.get("layers", {}),
                "embeddings": metadata.get("embeddings", [])
            }
                
            return jsonify(info)
        except (PermissionError, ImportError, FileNotFoundError, TimeoutError) as e:
            return _reader_error_response(e, dataset_path)
        except Exception as e:
            if isinstance(e, (ZarrFormatError, StaleWriteFlagError, atomic_store.LockTimeout)):
                return _reader_error_response(e, dataset_path)
            logger.error(f"Error getting dataset info for path {dataset_path}: {e}")
            return jsonify({"error": public_message("Failed to get dataset info", e)}), 500
    
    @app.route(f"/api/{api_version}/data/fingerprint", methods=["GET"])
    @access.gate("dataset")
    def get_fingerprint():
        """
        The store's fingerprint (core/fingerprint.py), for a saved view.

        Query parameters:
            dataset_path: Path to the dataset.
            wait: seconds to wait for the cell and gene names to be hashed
                (default 0, at most 10). Until they are, ``status`` is
                ``pending`` and the fingerprint holds the metadata tier only.

        Also returns ``rel_path``, the path relative to the data directory
        when the store is inside it (what a saved view records, so it opens
        on another server with another data directory), and the server's
        AnnZarro version. A missing store is a 404 with reason ``not_found``.
        """
        from ...core import fingerprint
        from annzarro import __version__
        dataset_path = request.args.get("dataset_path")
        if not dataset_path:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        try:
            wait = min(max(float(request.args.get("wait", 0) or 0), 0.0), 10.0)
        except ValueError:
            return jsonify({"error": "wait must be a number of seconds"}), 400
        try:
            reader = get_reader(dataset_path)
            result = fingerprint.get(reader, dataset_path, wait=wait)
            if result["status"] != "ready":
                # the counts, from the metadata every route reads anyway
                if reader is zarr_reader:
                    counts = zarr_reader.get_basic_counts(dataset_path)
                    shape = (counts["cell_count"], counts["gene_count"])
                else:
                    shape = reader.get_metadata(dataset_path).get("shape", (None, None))
                result["fingerprint"]["n_obs"], result["fingerprint"]["n_var"] = int(shape[0]), int(shape[1])
        except Exception as exc:
            return _reader_error_response(exc, dataset_path)
        result["path"] = dataset_path
        # a restricted user is not told where the data directory is
        result["rel_path"] = None if access.is_restricted_requester() else _relative_to_data_dir(dataset_path)
        result["annzarro_version"] = __version__
        return jsonify(result)

    def _relative_to_data_dir(dataset_path):
        """``dataset_path`` relative to the data directory, or None when it
        is outside it (or remote). Compared without following symlinks: an
        entry of the data directory that links elsewhere is still named by
        its name there, as the dataset listing names it."""
        if not dataset_path or is_remote_path(dataset_path):
            return None
        data_dir = app.config.get("data_dir")
        if not data_dir:
            return None
        base = os.path.abspath(os.path.expanduser(data_dir))
        path = os.path.abspath(os.path.expanduser(dataset_path))
        if path == base or not path.startswith(base.rstrip(os.sep) + os.sep):
            return None
        return os.path.relpath(path, base).replace(os.sep, "/")

    @app.route(f"/api/{api_version}/data/dataset_structure", methods=["GET"])
    @access.gate("dataset")
    @http_cache.conditional
    def get_dataset_structure():
        """
        Get complete structure information about a dataset including available matrices, embeddings, etc.
        
        Query parameters:
            dataset_path: Path to the dataset.
            
        Returns:
            JSON response with complete dataset structure.
        """
        # Get dataset identification
        dataset_path_str = request.args.get("dataset_path")
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        try:
            return process_file.extract_metadata(dataset_path_str, _reader_for(dataset_path_str))
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)
    
    @app.route(f"/api/{api_version}/data/X", methods=["GET"])
    @access.gate("dataset")
    @http_cache.conditional
    def get_data_X():
        """
        Get data from the X matrix.
        
        Query parameters:
            dataset_path: Path to the dataset.
            rows: Comma-separated list of row indices to get.
            dataset_rows: Row indices of the dataset, also of cells the
                subset does not show. Not together with rows.
            cols: Comma-separated list of column indices to get.
            max_cells: Optional client-side cap on the cells requested; a request
                over it fails with reason cap_exceeded. No cap when omitted.
            
        Returns:
            JSON response with X matrix data
        """
        # Get dataset identification 
        dataset_path_str = request.args.get("dataset_path")
        
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        # Parse row and column indices
        cols = request.args.get("cols")
        
        # Parse max cells
        max_cells = _request_cap("max_cells")
        
        # Convert rows and cols to integer lists
        row_indices, by_dataset_row = _row_indices()
        col_indices = _parse_indices(cols)

        if max_cells is not None and row_indices and col_indices and len(row_indices) * len(col_indices) > max_cells:
            return _cap_error_response(
                len(row_indices) * len(col_indices), max_cells, "cells",
                "Please reduce the number of rows or columns."
            )

        try:
            reader = _reader_for(dataset_path_str, dataset_rows=by_dataset_row)
            _check_request(dataset_path_str, reader, "X", rows=row_indices, cols=col_indices)
            refusal = _response_too_large(reader, dataset_path_str, "X", None, row_indices, col_indices)
            if refusal is not None:
                return refusal
            return process_file.extract_X(dataset_path_str, row_indices, col_indices, reader,
                                          binary=wants_binary(request.args))
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)
    
    @app.route(f"/api/{api_version}/data/layer/<path:layer_name>", methods=["GET"])
    @access.gate("dataset")
    @http_cache.conditional
    def get_layer(layer_name: str):
        """
        Get data from a specific layer.
        
        Path parameters:
            layer_name: Name of the layer to get.
            
        Query parameters:
            dataset_path: Path to the dataset.
            rows: Comma-separated list of row indices to get.
            dataset_rows: Row indices of the dataset, also of cells the
                subset does not show. Not together with rows.
            cols: Comma-separated list of column indices to get.
            max_cells: Optional client-side cap on the cells requested; a request
                over it fails with reason cap_exceeded. No cap when omitted.
            
        Returns:
            JSON response with layer data
        """
        # Get dataset identification
        dataset_path_str = request.args.get("dataset_path")
        
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        # Parse row and column indices
        cols = request.args.get("cols")
        
        # Parse max cells
        max_cells = _request_cap("max_cells")
        
        # Convert rows and cols to integer lists
        row_indices, by_dataset_row = _row_indices()
        col_indices = _parse_indices(cols)

        if max_cells is not None and row_indices and col_indices and len(row_indices) * len(col_indices) > max_cells:
            return _cap_error_response(
                len(row_indices) * len(col_indices), max_cells, "cells",
                "Please reduce the number of rows or columns."
            )
        
        try:
            reader = _reader_for(dataset_path_str, dataset_rows=by_dataset_row)
            _check_request(dataset_path_str, reader, "layers", key=layer_name, rows=row_indices, cols=col_indices)
            refusal = _response_too_large(reader, dataset_path_str, "layer", layer_name, row_indices, col_indices)
            if refusal is not None:
                return refusal
            return process_file.extract_layer(dataset_path_str, layer_name, row_indices, col_indices, reader,
                                              binary=wants_binary(request.args))
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)
    
    @app.route(f"/api/{api_version}/data/obs", methods=["GET"])
    @access.gate("dataset")
    @http_cache.conditional
    def get_obs():
        """
        Get observation annotations.
        
        Query parameters:
            dataset_path: Path to the dataset.
            rows: Comma-separated list of row indices to get.
            dataset_rows: Row indices of the dataset, also of cells the
                subset does not show. Not together with rows.
            columns: Comma-separated list of column names to get.
            max_cells: Optional client-side cap on the cells requested; a request
                over it fails with reason cap_exceeded. No cap when omitted.
            format: "f32" for the binary encoding of one numeric column.
            categorical: "codes" (with format=f32) for one categorical column
                as integer codes plus its categories (core/array_response.py).
            categories: "used" (only the categories the rows use) or "ranked"
                (each row's category's rank over the whole column, no labels);
                core/categories.py.
            category_ranks: comma-separated ranks of that ranking: their labels,
                as {"labels": [...]} (the legend's names).
            
        Returns:
            JSON response with observation annotations
        """
        # Get dataset identification
        dataset_path_str = request.args.get("dataset_path")
        
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        # Parse row indices and column names
        columns = request.args.get("columns")
        
        # Parse max cells
        max_cells = _request_cap("max_cells")
        
        # Convert rows to integer list and columns to string list
        row_indices, by_dataset_row = _row_indices()
        column_names = _parse_strings(columns)
        
        # Check for too many cells
        if max_cells is not None and row_indices and len(row_indices) > max_cells:
            return _cap_error_response(
                len(row_indices), max_cells, "cells",
                "Please reduce the number of rows."
            )

        # Use direct zarr access for stateless operation
        include_categories = request.args.get("include_categories", "true").lower() not in ["false", "0", "no"]

        try:
            reader = _reader_for(dataset_path_str, dataset_rows=by_dataset_row)
            _check_request(dataset_path_str, reader, "obs", rows=row_indices, columns=column_names)
            labels = _category_labels_response(reader, dataset_path_str, "cells", column_names)
            if labels is not None:
                return labels
            n_categories, used_only, ranked = _category_rules_for(
                reader, dataset_path_str, "cells", column_names,
                _axis_rows(reader, dataset_path_str, row_indices, 0))
            if wants_codes(request.args) and column_names and len(column_names) == 1:
                coded = process_file.extract_obs_var_codes(dataset_path_str, reader, row_indices,
                                                           column_names[0], "cells", used_only, n_categories,
                                                           ranked)
                if coded is not None:
                    return coded
            return process_file.extract_obs_var(dataset_path_str, reader, row_indices, column_names, include_categories, "cells",
                                                binary=wants_binary(request.args))
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)
    
    @app.route(f"/api/{api_version}/data/var", methods=["GET"])
    @access.gate("dataset")
    @http_cache.conditional
    def get_var():
        """
        Get variable annotations.
        
        Query parameters:
            dataset_path: Path to the dataset.
            cols: Comma-separated list of column indices to get.
            columns: Comma-separated list of column names to get.
            max_genes: Optional client-side cap on the genes requested; a request
                over it fails with reason cap_exceeded. No cap when omitted.
            format: "f32" for the binary encoding of one numeric column.
            categorical: "codes" (with format=f32) for one categorical column
                as integer codes plus its categories (core/array_response.py).
            categories: "used" or "ranked", as on /data/obs.
            
        Returns:
            JSON response with variable annotations
        """
        # Get dataset identification
        dataset_path_str = request.args.get("dataset_path")
        
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        # Parse column indices and column names
        cols = request.args.get("cols")
        columns = request.args.get("columns")
        
        # Parse max genes
        max_genes = _request_cap("max_genes")
        
        # Convert cols to integer list and columns to string list
        col_indices = _parse_indices(cols)
        column_names = _parse_strings(columns)

        if max_genes is not None and col_indices and len(col_indices) > max_genes:
            return _cap_error_response(
                len(col_indices), max_genes, "genes",
                "Please reduce the number of columns."
            )

        # Use direct zarr access for stateless operation
        include_categories = request.args.get("include_categories", "true").lower() not in ["false", "0", "no"]

        try:
            reader = get_reader(dataset_path_str)
            _check_request(dataset_path_str, reader, "var", cols=col_indices, columns=column_names)
            labels = _category_labels_response(reader, dataset_path_str, "genes", column_names)
            if labels is not None:
                return labels
            n_categories, used_only, ranked = _category_rules_for(
                reader, dataset_path_str, "genes", column_names,
                _axis_rows(reader, dataset_path_str, col_indices, 1))
            if wants_codes(request.args) and column_names and len(column_names) == 1:
                coded = process_file.extract_obs_var_codes(dataset_path_str, reader, col_indices,
                                                           column_names[0], "genes", used_only, n_categories,
                                                           ranked)
                if coded is not None:
                    return coded
            return process_file.extract_obs_var(dataset_path_str, reader, col_indices, column_names, include_categories, "genes",
                                                binary=wants_binary(request.args))
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)
    
    @app.route(f"/api/{api_version}/data/obsm/<path:obsm_key>", methods=["GET"])
    @access.gate("dataset")
    @http_cache.conditional
    def get_obsm(obsm_key: str):
        """
        Get observation multidimensional data.
        
        Path parameters:
            obsm_key: Key in obsm to get.
            
        Query parameters:
            dataset_path: Path to the dataset.
            rows: Comma-separated list of row indices to get.
            dataset_rows: Row indices of the dataset, also of cells the
                subset does not show. Not together with rows.
            cols: Comma-separated list of column indices to get.
            max_cells: Optional client-side cap on the cells requested; a request
                over it fails with reason cap_exceeded. No cap when omitted.
            column_name: Optional column name for dataframe-encoded obsm matrices.
            
        Returns:
            JSON response with obsm data
        """
        # Get dataset identification
        dataset_path_str = request.args.get("dataset_path")
        
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        # Parse row and column indices
        cols = request.args.get("cols")
        
        # Get optional column name for dataframe-encoded matrices
        column_name = request.args.get("column_name")
        
        # Parse max cells
        max_cells = _request_cap("max_cells")
        
        # Convert rows and cols to integer lists
        row_indices, by_dataset_row = _row_indices()
        col_indices = _parse_indices(cols)

        # Check for too many genes
        if max_cells is not None and row_indices and len(row_indices) > max_cells:
            return _cap_error_response(
                len(row_indices), max_cells, "cells",
                "Please reduce the number of rows."
            )
        
        try:
            reader = _reader_for(dataset_path_str, dataset_rows=by_dataset_row)
            _check_request(dataset_path_str, reader, "obsm", key=obsm_key, rows=row_indices, cols=col_indices)
            refusal = _response_too_large(reader, dataset_path_str, "obsm", obsm_key, row_indices, col_indices,
                                          single_column=column_name is not None)
            if refusal is not None:
                return refusal
            return process_file.extract_obsm_varm(dataset_path_str, reader, obsm_key, row_indices, col_indices, column_name, "cells",
                                                  binary=wants_binary(request.args))
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)
        
    
    @app.route(f"/api/{api_version}/data/varm/<path:varm_key>", methods=["GET"])
    @access.gate("dataset")
    @http_cache.conditional
    def get_varm(varm_key: str):
        """
        Get variable multidimensional data.
        
        Path parameters:
            varm_key: Key in varm to get.
            
        Query parameters:
            dataset_path: Path to the dataset.
            rows: Comma-separated list of row indices to get.
            cols: Comma-separated list of column indices to get.
            max_genes: Optional client-side cap on the genes requested; a request
                over it fails with reason cap_exceeded. No cap when omitted.
            column_name: Optional column name for dataframe-encoded varm matrices.
            
        Returns:
            JSON response with varm data
        """
        # Get dataset identification
        dataset_path_str = request.args.get("dataset_path")
        
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        # Parse row and column indices
        rows = request.args.get("rows")
        cols = request.args.get("cols")
        
        # Get optional column name for dataframe-encoded matrices
        column_name = request.args.get("column_name")
        
        # Parse max genes
        max_genes = _request_cap("max_genes")
        
        # Convert rows and cols to integer lists
        row_indices = _parse_indices(rows)
        col_indices = _parse_indices(cols)

        # Check for too many genes
        if max_genes is not None and row_indices and len(row_indices) > max_genes:
            return _cap_error_response(
                len(row_indices), max_genes, "genes",
                "Please reduce the number of rows."
            )

        try:
            reader = get_reader(dataset_path_str)
            _check_request(dataset_path_str, reader, "varm", key=varm_key, rows=row_indices, cols=col_indices)
            refusal = _response_too_large(reader, dataset_path_str, "varm", varm_key, row_indices, col_indices,
                                          single_column=column_name is not None)
            if refusal is not None:
                return refusal
            return process_file.extract_obsm_varm(dataset_path_str, reader, varm_key, row_indices, col_indices, column_name, "genes",
                                                  binary=wants_binary(request.args))
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)
    
    @app.route(f"/api/{api_version}/data/obsp/<path:obsp_key>", methods=["GET"])
    @access.gate("dataset")
    @http_cache.conditional
    def get_obsp(obsp_key: str):
        """
        Get observation-observation matrices (cell-cell relationships).
        
        Path parameters:
            obsp_key: Key in obsp to get.
            
        Query parameters:
            dataset_path: Path to the dataset.
            rows: Comma-separated list of row indices to get.
            dataset_rows: Row indices of the dataset, also of cells the
                subset does not show. Not together with rows.
            cols: Comma-separated list of column indices to get.
            max_cells: Optional client-side cap on the cells requested; a request
                over it fails with reason cap_exceeded. No cap when omitted.
            
        Returns:
            JSON response with obsp data
        """
        # Get dataset identification
        dataset_path_str = request.args.get("dataset_path")
        
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        # Parse row and column indices
        cols = request.args.get("cols")
        
        # Parse max cells
        max_cells = _request_cap("max_cells")
        
        # Convert rows and cols to integer lists
        row_indices, by_dataset_row = _row_indices()
        col_indices = _parse_indices(cols)

        if (request.args.get("format") or "").lower() == "sparse":
            return _obsp_row_sparse(dataset_path_str, obsp_key, row_indices, by_dataset_row, col_indices)

        if max_cells is not None and row_indices and col_indices and len(row_indices) * len(col_indices) > max_cells:
            return _cap_error_response(
                len(row_indices) * len(col_indices), max_cells, "cells",
                "Please reduce the number of rows or columns."
            )

        try:
            reader = _reader_for(dataset_path_str, dataset_rows=by_dataset_row)
            read_guard.require_rows(row_indices, "obsp")
            _check_request(dataset_path_str, reader, "obsp", key=obsp_key, rows=row_indices, cols=col_indices)
            refusal = _response_too_large(reader, dataset_path_str, "obsp", obsp_key, row_indices, col_indices)
            if refusal is not None:
                return refusal
            return process_file.extract_obsp_varp(dataset_path_str, obsp_key, row_indices, col_indices, "cells", reader,
                                                  binary=wants_binary(request.args))
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)
    
    def _obsp_row_sparse(dataset_path_str, obsp_key, row_indices, by_dataset_row, col_indices):
        """``format=sparse``: one row of obsp as the cells that have a value, ``{"n", "columns", "data"}``.

        ``columns`` are positions among the cells shown (the subset's), ``n`` how many are shown; a cell that is
        not in ``columns`` has no stored value. Refused when the matrix's layout makes the row costly to read
        (core/obsp_row.py), and for ``cols`` (a row is asked for whole).
        """
        if col_indices is not None:
            return jsonify({"error": "format=sparse returns the whole row; cols cannot be combined with it.",
                            "reason": "cols_not_allowed"}), 400
        try:
            read_guard.require_rows(row_indices, "obsp")
            if len(row_indices) != 1:
                return jsonify({"error": "format=sparse reads one row: send one row or dataset_rows.",
                                "reason": "one_row_required"}), 400
            reader = _reader_for(dataset_path_str, dataset_rows=by_dataset_row)
            subset = getattr(reader, "subset", None)
            base = getattr(reader, "base", reader) if subset is not None else reader
            row = int(row_indices[0]) if (subset is None or by_dataset_row) else int(subset.to_rows(row_indices)[0])
            columns, values, width = obsp_row.read_row(base, dataset_path_str, obsp_key, row)
            if subset is not None:
                places = np.asarray(subset.to_positions(columns), dtype=np.int64)
                keep = places >= 0
                columns, values, width = places[keep], values[keep], len(subset)
            body = ('{"format":"sparse","n":%d,"columns":%s,"data":%s,"obsp_key":%s,"dataset_path":%s}'
                    % (width, numeric_json_text(np.asarray(columns, dtype=np.int64)),
                       numeric_json_text(np.asarray(values, dtype=np.float64)),
                       json.dumps(obsp_key), json.dumps(dataset_path_str)))
            return app.response_class(body, mimetype="application/json")
        except ScoreError as exc:
            return jsonify({"error": exc.message, "reason": exc.reason, **exc.extra}), exc.status
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)

    @app.route(f"/api/{api_version}/data/varp/<path:varp_key>", methods=["GET"])
    @access.gate("dataset")
    @http_cache.conditional
    def get_varp(varp_key: str):
        """
        Get variable-variable matrices (gene-gene relationships).
        
        Path parameters:
            varp_key: Key in varp to get.
            
        Query parameters:
            dataset_path: Path to the dataset.
            rows: Comma-separated list of row indices to get.
            cols: Comma-separated list of column indices to get.
            max_genes: Optional client-side cap on the genes requested; a request
                over it fails with reason cap_exceeded. No cap when omitted.
            
        Returns:
            JSON response with varp data
        """
        # Get dataset identification
        dataset_path_str = request.args.get("dataset_path")
        
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        # Parse row and column indices
        rows = request.args.get("rows")
        cols = request.args.get("cols")
        
        # Parse max genes
        max_genes = _request_cap("max_genes")
        
        # Convert rows and cols to integer lists
        row_indices = _parse_indices(rows)
        col_indices = _parse_indices(cols)

        if max_genes is not None and row_indices and col_indices and len(row_indices) * len(col_indices) > max_genes:
            return _cap_error_response(
                len(row_indices) * len(col_indices), max_genes, "genes",
                "Please reduce the number of rows or columns."
            )

        try:
            reader = get_reader(dataset_path_str)
            read_guard.require_rows(row_indices, "varp")
            _check_request(dataset_path_str, reader, "varp", key=varp_key, rows=row_indices, cols=col_indices)
            refusal = _response_too_large(reader, dataset_path_str, "varp", varp_key, row_indices, col_indices)
            if refusal is not None:
                return refusal
            return process_file.extract_obsp_varp(dataset_path_str, varp_key, row_indices, col_indices, "genes", reader,
                                                  binary=wants_binary(request.args))
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)
             
    @app.route(f"/api/{api_version}/data/uns/<path:uns_key>", methods=["GET"])
    @access.gate("dataset")
    @http_cache.conditional
    def get_uns(uns_key: str):
        """
        Get unstructured annotations.
        
        Path parameters:
            uns_key: Key in uns to get.
            
        Query parameters:
            dataset_path: Path to the dataset.
            
        Returns:
            JSON response with unstructured annotations
        """
        # Get dataset identification
        dataset_path_str = request.args.get("dataset_path")
        
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        try:
            reader = get_reader(dataset_path_str)
            _check_request(dataset_path_str, reader, "uns", key=uns_key)
            return process_file.extract_uns(uns_key, dataset_path_str, reader)
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)
        
    @app.route(f"/api/{api_version}/data/paginated", methods=["GET"])
    @access.gate("dataset")
    def get_paginated_data():
        """
        Get paginated data from any matrix type.
        
        Query parameters:
            dataset_path: Path to the dataset.
            matrix_type: Type of matrix to get ('X', 'layer', 'obsm', 'varm', 'obsp', 'varp').
            key: Key in matrix to get (required for all types except 'X').
            rows: Comma-separated list of row indices to get.
            cols: Optional comma-separated list of column indices to get.
            page: Page number (0-based).
            page_size: Number of items per page (max 1000).
            
        Returns:
            JSON response with paginated data and pagination metadata
        """
        # Get dataset identification
        dataset_path = request.args.get("dataset_path")
        
        if not dataset_path:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        # Get matrix type and key
        matrix_type = request.args.get("matrix_type")
        key = request.args.get("key")
        
        if not matrix_type:
            return jsonify({"error": "matrix_type parameter is required"}), 400
        
        if matrix_type not in ["X", "layer", "obsm", "varm", "obsp", "varp"]:
            return jsonify({"error": f"Invalid matrix_type: {matrix_type}"}), 400
        
        if matrix_type != "X" and not key:
            return jsonify({"error": f"key parameter is required for matrix_type {matrix_type}"}), 400
        
        # Parse row and column indices
        rows = request.args.get("rows")
        cols = request.args.get("cols")
        
        # Parse pagination parameters
        try:
            page = int(request.args.get("page", 0))
            page_size = min(int(request.args.get("page_size", 100)), 1000)
        except ValueError:
            return jsonify({"error": "Invalid pagination parameters"}), 400
        
        # Convert rows and cols to integer lists
        row_indices = _parse_indices(rows)
        col_indices = _parse_indices(cols)
        
        if matrix_type in ("obsp", "varp"):
            try:
                read_guard.require_rows(row_indices, f"{matrix_type}/{key}")
            except ReadTooLargeError as exc:      # RowsRequiredError
                return _read_too_large_response(exc)

        if not row_indices:
            return jsonify({"error": "rows parameter is required"}), 400

        try:
            kind = {"X": "X", "layer": "layer", "obsm": "obsm", "varm": "varm",
                    "obsp": "obsp", "varp": "varp"}[matrix_type]
            # The reader reads every row asked for and cuts the page after, so
            # the whole list is what is sized (the page alone let a page past
            # the end, which is empty, read the entire matrix).
            refusal = _response_too_large(get_reader(dataset_path), dataset_path, kind, key,
                                          row_indices, col_indices)
            if refusal is not None:
                return refusal
        except Exception as exc:
            return _reader_error_response(exc, dataset_path)

        try:
            # Get paginated data based on matrix type
            if matrix_type == "X":
                data, pagination = zarr_reader.get_X_paginated(dataset_path, row_indices, col_indices, page, page_size)
            elif matrix_type == "layer":
                data, pagination = zarr_reader.get_layer_paginated(dataset_path, key, row_indices, col_indices, page, page_size)
            elif matrix_type == "obsm":
                # Get optional column name for dataframe-encoded matrices
                column_name = request.args.get("column_name")
                data, pagination = zarr_reader.get_obsm_paginated(dataset_path, key, row_indices, col_indices, 
                                                              page, page_size, column_name=column_name)
            elif matrix_type == "varm":
                # Get optional column name for dataframe-encoded matrices
                column_name = request.args.get("column_name")
                data, pagination = zarr_reader.get_varm_paginated(dataset_path, key, row_indices, col_indices, 
                                                              page, page_size, column_name=column_name)
            elif matrix_type == "obsp":
                data, pagination = zarr_reader.get_obsp_paginated(dataset_path, key, row_indices, col_indices, page, page_size)
            elif matrix_type == "varp":
                data, pagination = zarr_reader.get_varp_paginated(dataset_path, key, row_indices, col_indices, page, page_size)
            
            # Convert NumPy arrays to Python lists for JSON serialization
            if hasattr(data, 'tolist'):
                # Direct conversion for simple ndarray
                serialized_data = data.tolist()
            elif isinstance(data, list) and data and hasattr(data[0], 'tolist'):
                # Handle list of ndarrays case
                serialized_data = [row.tolist() if hasattr(row, 'tolist') else row for row in data]
            else:
                # Already serializable or empty
                serialized_data = data
                
            logger.info(f"Successfully loaded paginated data: {type(data)}, shape: {getattr(data, 'shape', 'unknown')}")
            
            # Prepare response data
            response_data = {
                "data": serialized_data,
                "dataset_path": dataset_path,
                "pagination": pagination
            }
            
            # Add matrix key and column name if applicable
            if matrix_type != "X":
                response_data["key"] = key
                
                # Add column name for dataframe-encoded matrices
                if matrix_type in ["obsm", "varm"]:
                    column_name = request.args.get("column_name")
                    if column_name:
                        response_data["column_name"] = column_name
            
            # Add pagination headers
            response = jsonify(response_data)
            
            # Add pagination metadata to headers
            response.headers["X-Pagination-Page"] = pagination["page"]
            response.headers["X-Pagination-PageSize"] = pagination["page_size"]
            response.headers["X-Pagination-TotalRows"] = pagination["total_rows"]
            response.headers["X-Pagination-TotalPages"] = pagination["total_pages"]
            
            return response
        except ReadTooLargeError as e:
            return _read_too_large_response(e)
        except ReadBusyError as e:
            return _read_busy_response(e)
        except Exception as e:
            if isinstance(e, ZarrFormatError):
                return _reader_error_response(e, dataset_path)
            logger.error(f"Error getting paginated data for {dataset_path}: {e}")
            return jsonify({"error": public_message("Failed to get paginated data", e)}), 500
    
    @app.route(f"/api/{api_version}/data/genes", methods=["GET"])
    @access.gate("dataset")
    @http_cache.conditional
    def get_genes():
        """
        Get list of gene names.
        
        Query parameters:
            dataset_path: Path to the dataset.
            
        Returns:
            JSON response with gene names
        """
        # Get dataset identification
        dataset_path_str = request.args.get("dataset_path")
        
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        try:
            return process_file.extract_cells_genes(dataset_path_str, "genes", get_reader(dataset_path_str),
                                                    compress=http_cache.wants_gzip(app.config))
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)
    
    @app.route(f"/api/{api_version}/data/cells", methods=["GET"])
    @access.gate("dataset")
    @http_cache.conditional
    def get_cells():
        """
        Get list of cell names.
        
        Query parameters:
            dataset_path: Path to the dataset.
            
        Returns:
            JSON response with cell names
        """
        # Get dataset identification
        dataset_path_str = request.args.get("dataset_path")
        
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        try:
            return process_file.extract_cells_genes(dataset_path_str, "cells", _reader_for(dataset_path_str),
                                                    compress=http_cache.wants_gzip(app.config))
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)
    
    def _name_loader(reader, dataset_path_str, entity, searched):
        """A callable giving the names of one axis to name_index: a zarr
        store's a chunk at a time (with their number and a way to read them
        again, so the index can size itself first and a search can scan),
        else a list. ``searched``: the subset whose names are wanted, if any."""
        def load_names():
            # every name of the axis: read a zarr chunk at a time when the
            # reader can (no list of every name); a subset's names are few
            chunks_of = getattr(reader, "iter_cell_gene_name_chunks", None)
            if searched is None and chunks_of is not None:
                chunks = chunks_of(dataset_path_str, entity)
                if chunks is not None:
                    n_axis = None
                    if entity == "cells":
                        shape = (reader.get_metadata(dataset_path_str) or {}).get("shape") or ()
                        n_axis = int(shape[0]) if shape else None
                    return name_index.NameChunks(
                        chunks, n=n_axis, factory=lambda: chunks_of(dataset_path_str, entity))
            return reader.get_cell_gene_names(dataset_path_str, entity, use_cache=True)
        return load_names

    def _first_names(reader, dataset_path_str, entity, count):
        """(the first ``count`` names of an axis, how many names it has),
        read for those rows only; None when the reader cannot."""
        if isinstance(reader, cell_subset.SubsetView):
            reader = reader.base
        take = getattr(reader, "get_cell_gene_names_at", None)
        shape = (reader.get_metadata(dataset_path_str) or {}).get("shape") or ()
        at = 0 if entity == "cells" else 1
        if take is None or len(shape) <= at:
            return None
        n = int(shape[at])
        names = take(dataset_path_str, entity, list(range(min(count, n))))
        return [str(x) for x in names], n

    @app.route(f"/api/{api_version}/data/names/status", methods=["GET"])
    @access.gate("dataset")
    def names_index_status():
        """
        Whether a name search answers at once or waits for its index to be
        built (the first search of a large dataset; about 30 s at 95.6M
        cells). Never builds anything: the pickers ask while a search waits,
        to say "building name index" instead of "no match".

        Query parameters: dataset_path, entity, subset, scope, as for
        /data/names.

        Returns:
            {"state": "ready" | "building" | "absent" | "streaming"}; absent
            means the next search builds it, streaming that the dataset's
            names are too many for the memory budget
            (server.name_index_max_mb): searches scan them instead and
            may answer partially.
        """
        dataset_path_str = request.args.get("dataset_path")
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        entity = request.args.get("entity", "cells")
        if entity not in ("cells", "genes"):
            return jsonify({"error": "entity must be 'cells' or 'genes'"}), 400
        scope = request.args.get("scope", "subset")
        if scope not in ("subset", "dataset"):
            return jsonify({"error": "scope must be 'subset' or 'dataset'"}), 400
        try:
            reader = _reader_for(dataset_path_str)
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)
        subset = reader.subset if isinstance(reader, cell_subset.SubsetView) and entity == "cells" else None
        searched = subset if scope == "subset" else None
        index_key = entity if searched is None else f"cells@{cell_subset.kept_as(dataset_path_str, searched)}"
        load_names = _name_loader(reader.base if searched is None and isinstance(reader, cell_subset.SubsetView)
                                  else reader, dataset_path_str, entity, searched)
        return jsonify({"state": name_index.index_state(dataset_path_str, index_key, load_names)})

    @app.route(f"/api/{api_version}/data/names/duplicates", methods=["GET"])
    @access.gate("dataset")
    def names_duplicates():
        """
        Whether the dataset's cell names repeat (an AnnData obs index may hold the same name twice). Lookups by name take the FIRST
        cell of a name, so the browser says so when they do. Counted once for the whole obs index (not per subset), under the read
        budget, and kept on disk per dataset state (core/name_repeats.py).

        Query parameters: dataset_path.

        Returns:
            {"known": bool, "repeats": int or null, "n": int or null, "limit": int}; known false above `limit` cells.
        """
        dataset_path_str = request.args.get("dataset_path")
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        try:
            reader = _reader_for(dataset_path_str)
            whole = reader.base if isinstance(reader, cell_subset.SubsetView) else reader
            shape = (whole.get_metadata(dataset_path_str) or {}).get("shape") or ()
            return jsonify(name_repeats.repeats(dataset_path_str, _name_loader(whole, dataset_path_str, "cells", None),
                                                n_hint=int(shape[0]) if shape else None))
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)

    @app.route(f"/api/{api_version}/data/names", methods=["GET"])
    @access.gate("dataset")
    def search_names():
        """
        Search cell (obs) or gene (var) names; the typeahead behind the header
        pickers, so the browser never needs the full name list to pick one.

        Query parameters:
            dataset_path: Path to the dataset.
            entity: "cells" or "genes".
            q: Text to match (case-insensitive). Empty returns the first names.
            mode: "substring" (default: exact, then prefix, then contains),
                  "exact" or "regex".
            limit: Maximum matches (default 50, at most 500).
            subset: With entity=cells, the cells shown.
            scope: "subset" (default: only the cells shown are matched) or
                "dataset" (every cell of the dataset is; a cell the subset
                does not show has index null).

        Returns:
            {"matches": [{"name", "index", "row"}], "truncated": bool,
            "total": n} where index is the position among the cells shown,
            row the dataset row (the same as index without a subset), and
            total the number of names searched. A dataset whose names are
            too many for the memory budget (server.name_index_max_mb) is
            searched by scanning them, and the reply then also has
            "scanned" (names read), "partial" (true when the scan stopped
            before the end, so the answer may differ from a full search)
            and, if partial, "note" in words.
        """
        dataset_path_str = request.args.get("dataset_path")
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        entity = request.args.get("entity", "cells")
        if entity not in ("cells", "genes"):
            return jsonify({"error": "entity must be 'cells' or 'genes'"}), 400
        mode = request.args.get("mode", "substring")
        if mode not in ("substring", "exact", "regex"):
            return jsonify({"error": "mode must be 'substring', 'exact' or 'regex'"}), 400
        try:
            limit = int(request.args.get("limit", name_index.DEFAULT_LIMIT))
        except ValueError:
            return jsonify({"error": "limit must be an integer"}), 400
        query = request.args.get("q", "")
        scope = request.args.get("scope", "subset")
        if scope not in ("subset", "dataset"):
            return jsonify({"error": "scope must be 'subset' or 'dataset'"}), 400
        if mode == "regex":
            # before an index is built or a store is read for it
            try:
                name_index.check_regex(query)
            except name_index.RegexRefusedError as exc:
                return jsonify({"error": str(exc), "reason": exc.reason}), 400

        try:
            reader = _reader_for(dataset_path_str)
            subset = reader.subset if isinstance(reader, cell_subset.SubsetView) else None
            if entity != "cells":
                subset = None
            # A subset's cells are their own index: matches are subset
            # positions, and a cell outside the subset is not found. With
            # scope=dataset the dataset's index is searched (the one a
            # request without a subset uses), and positions are mapped.
            searched = subset if scope == "subset" else None
            if subset is not None and searched is None:
                reader = reader.base
            index_key = entity if searched is None else f"cells@{cell_subset.kept_as(dataset_path_str, searched)}"
            load_names = _name_loader(reader, dataset_path_str, entity, searched)

            # The first names ask for no index: a picker lists them as soon as
            # its box is focused, and an index of every cell for that (30 s at
            # 95.6M cells, 30 GB at 1B) is what a click should not build
            first = None
            if query == "" and mode != "exact" and searched is None:
                first = _first_names(reader, dataset_path_str, entity, max(1, min(limit, name_index.MAX_LIMIT)))

            stream_source = None
            try:
                if first is None:
                    index = name_index.get_index(dataset_path_str, index_key, load_names)
            except name_index.IndexOverBudget as exc:
                # too large to keep resident: answer by scanning the names
                stream_source = load_names()
                if not isinstance(stream_source, name_index.NameChunks) or stream_source.factory is None:
                    raise
                app.logger.info("Name index of %s (%s) over budget (%s); searching by scan",
                                dataset_path_str, index_key, exc)
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)

        try:
            if first is not None:
                names, n_axis = first
                result = {"matches": [{"name": nm, "index": i} for i, nm in enumerate(names)],
                          "truncated": n_axis > len(names), "total": n_axis}
            elif stream_source is not None:
                result = name_index.stream_search(stream_source, query, limit=limit, mode=mode)
                result["total"] = stream_source.n if stream_source.n is not None else result["scanned"]
            else:
                result = index.search(query, limit=limit, mode=mode)
                result["total"] = len(index)
        except re.error as exc:
            return jsonify({"error": f"Invalid regular expression: {exc}", "reason": "bad_regex"}), 400
        matches = result["matches"]
        found = [m["index"] for m in matches]
        if subset is None:
            rows, positions = found, found
        elif searched is not None:
            rows, positions = subset.to_rows(found), found
        else:
            rows, positions = found, [p if p >= 0 else None for p in subset.to_positions(found)]
        for match, row, position in zip(matches, rows, positions):
            match["index"], match["row"] = position, int(row)
        return jsonify(result)

    axis_guard.install(app, f"/api/{api_version}/data/")

    @app.before_request
    def _refuse_unapplied_subset():
        if "subset" in request.args and request.endpoint in _SUBSET_UNAWARE_ENDPOINTS:
            return jsonify({"error": "This route cannot apply a cell subset; "
                                     "request it without the subset parameter.",
                            "reason": "subset_unsupported"}), 400
        if ("dataset_rows" in request.args and f"/{api_version}/data/" in request.path
                and request.endpoint not in _DATASET_ROWS_ENDPOINTS):
            return jsonify({"error": "This route does not read cells by dataset row; "
                                     "request it without the dataset_rows parameter.",
                            "reason": "dataset_rows_unsupported"}), 400
        return None

    @app.route(f"/api/{api_version}/data/subset", methods=["GET"])
    @access.gate("dataset")
    def get_subset_info():
        """
        Resolve a cell subset and describe it.

        Query parameters:
            dataset_path: Path to the dataset.
            subset: The subset spec (JSON), "auto" for the server's default
                for this dataset's size, or "all".
            carry: "1" for a spec made on another dataset: the spec is pruned
                to what this dataset can apply (core/subset.py carry_spec)
                and the reply gains "carry": {"dropped": [{col, op, reason}],
                "missing_values": [{col, values, more}], "balance": null or
                {col, reason}, "empty", "kept"}. Without it a column this
                dataset lacks is a 404 key_not_found, as ever.

        Returns:
            {"subset": <canonical spec> or null, "key": <the spec as the
            subset parameter to send>, "n": cells in the subset, "n_total":
            cells in the dataset, "n_eligible": cells passing the filter,
            "groups": per-group counts when balanced, "defaults": the
            server's threshold/size/seed, "features": what the cell-axis
            routes understand beyond rows= (SUBSET_FEATURES)}. With no
            subset (all cells, or "auto" below the threshold) subset and
            key are null and n is n_total. "mark": what these cells and the
            genes are known by; sent back as ``mark=`` with each request that
            goes by their place (core/axis_marks.py).
        """
        dataset_path_str = request.args.get("dataset_path")
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        try:
            report, pruned = None, None
            if request.args.get("carry") == "1":
                # a spec made on another dataset: what this one can apply of it (core/subset.py carry_spec), then resolved as ever
                report = cell_subset.empty_carry()
                raw = (request.args.get("subset") or "").strip()
                if raw not in ("", "all", "null", "auto"):
                    try:
                        spec = cell_subset.parse_spec(raw)
                        if spec is not None:
                            carried, report = cell_subset.carry_spec(get_reader(dataset_path_str), dataset_path_str, spec)
                            pruned = carried.key()
                    except cell_subset.SubsetError as exc:
                        raise DataRequestError(exc.status, exc.reason, exc.message)
            asked = axis_guard.begin(dataset_path_str)
            reader = _reader_for(dataset_path_str, subset_raw=pruned)
            part = reader.subset if isinstance(reader, cell_subset.SubsetView) else None
            if part is not None:
                body = part.describe()
            else:
                shape = (reader.get_metadata(dataset_path_str) or {}).get("shape") or (0,)
                n_total = int(shape[0])
                body = {"subset": None, "key": None, "n": n_total, "n_total": n_total,
                        "n_eligible": n_total}
            body["defaults"] = cell_subset.defaults(app.config)
            body["features"] = list(SUBSET_FEATURES)
            if asked.now is not None:          # what the page sends with each number of these cells (core/axis_marks.py)
                body["mark"] = f"{asked.names}.{axis_marks.rows(part)}"
                axis_marks.reckon_soon(dataset_path_str, asked.now)
            if report is not None:
                body["carry"] = report
            # the spec, its key and the report repeat the condition as it was sent
            return jsonify({**body, **{name: path_display.own(body[name]) for name in ("subset", "key", "carry") if name in body}})
        except Exception as exc:
            if isinstance(exc, DataRequestError) and exc.reason == "subset_superseded":
                # Expected, not an error: the page asked for another part while
                # this one was computed. A 2xx keeps the browser from logging a
                # failed request; the client reads `superseded` and drops it.
                response = jsonify({"superseded": True, "reason": exc.reason, "error": exc.message})
                response.headers["Cache-Control"] = "no-store"
                return response
            return _reader_error_response(exc, dataset_path_str)

    @app.route(f"/api/{api_version}/data/subset/locate", methods=["GET"])
    @access.gate("dataset")
    def locate_subset_rows():
        """
        Translate cells between positions in a subset and dataset rows,
        without names: what a focused or locked cell is called in the next
        subset is its dataset row, recorded while it was shown.

        Query parameters:
            dataset_path: Path to the dataset.
            subset: The subset spec (as for every cell-axis route).
            rows: Positions in the subset, or
            dataset_rows: rows of the dataset (one of the two, at most
                1,000).

        Returns:
            {"dataset_rows": [...]} for rows, or {"rows": [position or -1,
            ...]} for dataset_rows, -1 for a row the subset does not show.
            With dataset_rows and parts=1 also {"parts": [part or null, ...]}:
            the part of the subset's partition that shows each row (null for
            a row its filter leaves out).
            Without a subset both are the same numbers.
        """
        dataset_path_str = request.args.get("dataset_path")
        if not dataset_path_str:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        indices, by_dataset_row = _row_indices()
        if indices is None:
            return jsonify({"error": "rows or dataset_rows is required", "reason": "bad_indices"}), 400
        if len(indices) > MAX_LOCATE_ROWS:
            return _cap_error_response(len(indices), MAX_LOCATE_ROWS, "rows",
                                       "Locate fewer cells per request.")
        try:
            reader = _reader_for(dataset_path_str, dataset_rows=by_dataset_row)
            _check_request(dataset_path_str, reader, "obs", rows=indices)
            if not isinstance(reader, cell_subset.SubsetView):
                return jsonify({"rows" if by_dataset_row else "dataset_rows": list(indices)})
            if by_dataset_row:
                out = {"rows": reader.subset.to_positions(indices)}
                if request.args.get("parts") == "1":
                    out["parts"] = cell_subset.locate_parts(get_reader(dataset_path_str), dataset_path_str,
                                                            reader.subset.spec, indices)
                return jsonify(out)
            return jsonify({"dataset_rows": reader.subset.to_rows(indices)})
        except Exception as exc:
            return _reader_error_response(exc, dataset_path_str)

    @app.route(f"/api/{api_version}/data/statistics", methods=["GET"])
    @access.gate("dataset")
    def get_statistics():
        """
        Get statistical analysis of expression data.
        
        Query parameters:
            dataset_path: Path to the dataset.
            rows: Comma-separated list of row indices to get.
            cols: Comma-separated list of column indices to get.
            data_path: Optional path to the data (e.g., "varm/matrix_name/column_name").
                      If not provided, uses X matrix.
            
        Returns:
            JSON response with statistics
        """
        # Get dataset identification
        dataset_path = request.args.get("dataset_path")
        
        if not dataset_path:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        # Parse row and column indices
        rows = request.args.get("rows")
        cols = request.args.get("cols")
        
        # Get optional data path
        data_path = request.args.get("data_path")
        
        # Convert rows and cols to integer lists
        row_indices = _parse_indices(rows)
        col_indices = _parse_indices(cols)
        
        # statistics hold the whole selection in memory: no whole X or pairwise matrix
        refusal = _path_too_large(dataset_path, data_path, row_indices, col_indices)
        if refusal is not None:
            return refusal

        try:
            # Use direct zarr access for stateless operation
            stats = zarr_reader.get_statistics(dataset_path, row_indices, col_indices, data_path)
            
            return jsonify({
                "statistics": stats,
                "dataset_path": dataset_path,
                "data_path": path_display.own(data_path)
            })
        except ReadTooLargeError as e:
            return _read_too_large_response(e)
        except ReadBusyError as e:
            return _read_busy_response(e)
        except Exception as e:
            if isinstance(e, ZarrFormatError):
                return _reader_error_response(e, dataset_path)
            logger.error(f"Error getting statistics for {dataset_path}: {e}")
            return jsonify({"error": public_message("Failed to get statistics", e)}), 500
            
    @app.route(f"/api/{api_version}/data/obsm_dataframe_columns", methods=["GET"])
    @access.gate("dataset")
    def get_obsm_dataframe_columns():
        """
        Get column names for a dataframe-encoded obsm matrix.
        
        Query parameters:
            dataset_path: Path to the dataset.
            key: Key in obsm to get columns for.
            
        Returns:
            JSON response with column names
        """
        # Get dataset identification
        dataset_path = request.args.get("dataset_path")
        
        if not dataset_path:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        # Get obsm key
        obsm_key = request.args.get("key")
        
        if not obsm_key:
            return jsonify({"error": "key parameter is required"}), 400

        refusal = _key_refusal(dataset_path, "obsm", obsm_key)
        if refusal is not None:
            return refusal
        try:
            # Use direct zarr access for stateless operation
            columns = zarr_reader.get_obsm_dataframe_columns(obsm_key, dataset_path=dataset_path)
            
            return jsonify({
                "columns": columns,
                "obsm_key": obsm_key,
                "dataset_path": dataset_path
            })
        except Exception as e:
            if isinstance(e, ZarrFormatError):
                return _reader_error_response(e, dataset_path)
            if access.missing_store(dataset_path):
                return access.not_found(dataset_path)
            logger.error(f"Error getting obsm dataframe columns for {obsm_key} in {dataset_path}: {e}")
            return jsonify({"error": public_message("Failed to get obsm dataframe columns", e)}), 500
            
    @app.route(f"/api/{api_version}/data/varm_dataframe_columns", methods=["GET"])
    @access.gate("dataset")
    def get_varm_dataframe_columns():
        """
        Get column names for a dataframe-encoded varm matrix.
        
        Query parameters:
            dataset_path: Path to the dataset.
            key: Key in varm to get columns for.
            
        Returns:
            JSON response with column names
        """
        # Get dataset identification
        dataset_path = request.args.get("dataset_path")
        
        if not dataset_path:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        # Get varm key
        varm_key = request.args.get("key")
        
        if not varm_key:
            return jsonify({"error": "key parameter is required"}), 400

        refusal = _key_refusal(dataset_path, "varm", varm_key)
        if refusal is not None:
            return refusal
        try:
            # Use direct zarr access for stateless operation
            columns = zarr_reader.get_varm_dataframe_columns(varm_key, dataset_path=dataset_path)
            
            return jsonify({
                "columns": columns,
                "varm_key": varm_key,
                "dataset_path": dataset_path
            })
        except Exception as e:
            if isinstance(e, ZarrFormatError):
                return _reader_error_response(e, dataset_path)
            if access.missing_store(dataset_path):
                return access.not_found(dataset_path)
            logger.error(f"Error getting varm dataframe columns for {varm_key} in {dataset_path}: {e}")
            return jsonify({"error": public_message("Failed to get varm dataframe columns", e)}), 500
            
    @app.route(f"/api/{api_version}/data/by_path", methods=["GET"])
    @access.gate("dataset")
    def get_data_by_path():
        """
        Get data using a path notation (e.g., "varm/matrix_name/column_name").
        
        This endpoint provides a unified way to access any data in the zarr file,
        including specific columns from dataframe-encoded matrices.
        
        Query parameters:
            dataset_path: Path to the dataset.
            path: Path to the data (e.g., "varm/matrix_name/column_name" or "obsm/matrix_name/column_name").
            rows: Optional comma-separated list of row indices to get.
            cols: Optional comma-separated list of column indices to get.
            
        Returns:
            JSON response with the requested data
        """
        # Get dataset identification
        dataset_path = request.args.get("dataset_path")
        
        if not dataset_path:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        
        # Get data path
        data_path = request.args.get("path")
        
        if not data_path:
            return jsonify({"error": "path parameter is required"}), 400
        
        # Parse row and column indices
        rows = request.args.get("rows")
        cols = request.args.get("cols")
        
        # Convert rows and cols to integer lists
        row_indices = _parse_indices(rows)
        col_indices = _parse_indices(cols)
        
        refusal = _by_path_refusal(dataset_path, data_path) or _path_too_large(dataset_path, data_path, row_indices, col_indices)
        if refusal is not None:
            return refusal

        try:
            # Use direct zarr access for stateless operation
            data = zarr_reader.get_data_by_path(data_path, dataset_path=dataset_path,  
                                             indices=row_indices, col_indices=col_indices)
            
            # Convert NumPy arrays to Python lists for JSON serialization
            if hasattr(data, 'tolist'):
                # Direct conversion for simple ndarray
                serialized_data = data.tolist()
            elif isinstance(data, list) and data and hasattr(data[0], 'tolist'):
                # Handle list of ndarrays case
                serialized_data = [row.tolist() if hasattr(row, 'tolist') else row for row in data]
            else:
                # Already serializable or empty
                serialized_data = data
                
            logger.info(f"Successfully loaded data from path {data_path}: {type(data)}, shape: {getattr(data, 'shape', 'unknown')}")
            
            return jsonify({
                "data": serialized_data,
                "path": data_path,
                "dataset_path": dataset_path
            })
        except ReadTooLargeError as e:
            return _read_too_large_response(e)
        except ReadBusyError as e:
            return _read_busy_response(e)
        except Exception as e:
            if isinstance(e, ZarrFormatError):
                return _reader_error_response(e, dataset_path)
            logger.error(f"Error getting data at path {data_path} in {dataset_path}: {e}")
            return jsonify({"error": public_message(f"Failed to get data at path {data_path}", e)}), 500
    
    @app.route(f"/api/{api_version}/directories/home", methods=["GET"])
    @access.gate("listing")
    def get_home_directory():
        """
        Get the home directory for data browsing.
        
        Returns:
            JSON response with home directory path
        """
        try:
            # Get data directory from config
            data_dir = app.config.get("data_dir")
            
            # A restricted user has no home: their root is the list of their grants
            if access.is_restricted_requester():
                return jsonify({"directory": None})
            return jsonify({
                "directory": data_dir
            })
        except Exception as e:
            logger.error(f"Error getting home directory: {e}")
            return jsonify({"error": public_message("Failed to get home directory", e)}), 500
    
    @app.route(f"/api/{api_version}/directories/list", methods=["GET"])
    @access.gate("listing")
    def list_directory():
        """
        List contents of a directory.
        
        Query parameters:
            path: Path to directory to list.
            
        Returns:
            JSON response with directory contents
        """
        # Get directory path
        directory_path = request.args.get("path")
        
        if not directory_path:
            return jsonify({"error": "path parameter is required"}), 400
        
        try:
            # Get data directory from config for validation
            data_dir = app.config.get("data_dir")
            
            # Verify the requested path is within the data directory or is an absolute path
            if not os.path.isabs(directory_path) and not directory_path.startswith(data_dir):
                directory_path = os.path.join(data_dir, directory_path)
            
            # Check if the directory exists
            if not os.path.exists(directory_path) or not os.path.isdir(directory_path):
                return jsonify({"error": f"Directory not found: {access.spelled(request.args.get('path'))}",
                                "reason": "not_found"}), 404
            
            # List directories and zarr stores separately
            directories = []
            zarr_stores = []
            
            # List the entries of the directory, up to dataset_scan_max_entries
            # (a directory of a million entries is one request's work)
            scan_limit = int(app.config.get("dataset_scan_max_entries") or DEFAULT_SCAN_ENTRIES)
            truncated = False
            restricted = access.restricted_user()
            with os.scandir(directory_path) as scan:
                names = []
                for found in scan:
                    if len(names) >= scan_limit:
                        truncated = True
                        break
                    names.append(found.name)
            skipped = panel_sets.state_folders_in(app.config, directory_path, names)
            stands = confinement.answering()
            for entry in sorted(set(names).difference(skipped)):
                entry_path = os.path.join(directory_path, entry)
                
                # Skip if its storage does not answer, or it is not a directory
                if not stands(entry_path) or not os.path.isdir(entry_path):
                    continue

                # A link a hosted server would refuse to open is not offered
                if not confinement.listable(app.config, entry_path):
                    continue

                # A restricted user's listing never opens what they may not read
                if restricted and not access.may_read(restricted, entry_path):
                    continue
                
                # Enhanced zarr store detection
                is_zarr = False
                
                # 1. Check for .zarr extension
                if entry.endswith(".zarr"):
                    is_zarr = True
                # 2. Check for .zgroup file (standard zarr marker)
                elif os.path.exists(os.path.join(entry_path, ".zgroup")):
                    is_zarr = True
                # 3. Check for .zarray file (used in some zarr stores)
                elif os.path.exists(os.path.join(entry_path, ".zarray")):
                    is_zarr = True
                # 4. Check for zarr subdir structure (X, obs, var, obsm, layers are common)
                elif any(os.path.exists(os.path.join(entry_path, subdir)) 
                        for subdir in ["X", "obs", "var", "obsm", "layers"]):
                    is_zarr = True
                
                if is_zarr:
                    # Try to get some basic info about the zarr store
                    # Opened again only when its stat signature changed (the
                    # /datasets listing's cache): a directory of many stores
                    # was opened store by store on every call
                    def _counts(path):
                        found = zarr_reader.get_basic_counts(path)
                        return found['cell_count'], found['gene_count']

                    probed = _probe_dataset_counts(entry_path, _counts)
                    if probed is None or isinstance(probed, Exception):
                        # Not a valid AnnData zarr store - skip and move to regular directories
                        continue
                    cells, genes = probed
                    
                    zarr_stores.append({
                        "name": entry,
                        "path": entry_path,
                        "is_link": os.path.islink(entry_path),
                        "cells": cells,
                        "genes": genes
                    })
                else:
                    # It's a regular directory
                    directories.append({
                        "name": entry,
                        "path": entry_path,
                        "is_link": os.path.islink(entry_path)
                    })
            
            # Sort zarr stores and directories by name
            zarr_stores = access.filter_entries(zarr_stores)
            directories = access.filter_entries(directories)
            zarr_stores.sort(key=lambda x: x["name"])
            directories.sort(key=lambda x: x["name"])
            
            reply = {
                "directories": directories,
                "zarr_stores": zarr_stores,
                "path": directory_path
            }
            if truncated:
                reply.update({"truncated": True, "reason": "scan_limit",
                              "note": f"The directory has more than {scan_limit:,} entries "
                                      "(server.dataset_scan_max_entries); only the first are listed."})
            return jsonify(reply)
        except PermissionError as e:
            logger.error(f"Error listing directory {directory_path}: {e}")
            return jsonify({"error": "Permission denied", "reason": "permission_denied"}), 403
        except Exception as e:
            logger.error(f"Error listing directory {directory_path}: {e}")
            return jsonify({"error": "Failed to list directory"}), 500
    
    @app.route(f"/api/{api_version}/datasets", methods=["GET"])
    @access.gate("listing")
    def list_all_datasets():
        """
        List available datasets.
        
        Returns:
            JSON response with available datasets
        """
        try:
            # Get data directory from config
            data_dir = app.config.get("data_dir")
            
            # The top level of data_dir AND its datasets/ subdirectory (the
            # desktop app creates one). Listing only datasets/ whenever it
            # existed hid every store placed directly in the data directory.
            datasets_dir = os.path.join(data_dir, "datasets")
            restricted = access.restricted_user()
            if not restricted and not disk_looks.stands(data_dir):
                return storage_look.does_not_answer()
            if restricted:
                # the first level of each granted folder, and each granted store: never the data directory
                search = dataset_folders.granted_sources(restricted)
            else:
                skipped = panel_sets.top_level_skip(app.config) + panel_sets.state_folders_in(app.config, data_dir)
                search = [(data_dir, entry) for entry in _listdir(data_dir)
                          if entry != "datasets" and entry not in skipped]
                if os.path.isdir(datasets_dir):
                    search += [(datasets_dir, entry) for entry in _listdir(datasets_dir)]
            
            def _list_one(source):
                """The listing entry of one name of the data directory, or None (one prober job)."""
                parent, entry = source
                entry_path = os.path.join(parent, entry)

                # Skip hidden files and directories
                if entry.startswith('.'):
                    return None

                if not disk_looks.stands(entry_path):
                    silent = dataset_folders.silent_entry(data_dir, parent, entry)
                    return silent if silent and silent["kind"] == "store" else None

                # A link a hosted server would refuse to open is not offered
                if not confinement.listable(app.config, entry_path):
                    return None

                # nor opened for a restricted user who may not read it
                if restricted and not access.may_read(restricted, entry_path):
                    return None

                # H5AD files are served directly by the h5ad reader (no zarr
                # conversion needed); list them alongside zarr stores so
                # plain .h5ad datasets are browsable. isfile() follows
                # symlinks, so symlinked .h5ad entries are picked up too.
                if entry.endswith(".h5ad") and os.path.isfile(entry_path):
                    def _h5ad_counts(path):
                        # get_metadata reads only the file's structure (not
                        # the matrices), and it is the cached metadata every
                        # route uses once the dataset is opened: get_reader
                        # returns the same reader the routes read through.
                        shape = get_reader(path).get_metadata(path).get("shape", (0, 0))
                        return int(shape[0]), int(shape[1])

                    counts = _probe_dataset_counts(entry_path, _h5ad_counts)
                    if counts is None or isinstance(counts, atomic_store.LockTimeout):
                        # Not a readable AnnData h5ad, or one that is being written: skip it.
                        return None
                    return {
                        "name": entry,
                        "path": entry_path,
                        "is_link": os.path.islink(entry_path),
                        "cells": counts[0],
                        "genes": counts[1],
                        "rel_path": dataset_folders.rel_path(entry_path, data_dir),
                        **dataset_folders.store_meta(entry_path)
                    }

                # Skip if not a directory
                if not os.path.isdir(entry_path):
                    return None

                # Enhanced zarr store detection
                is_zarr = (
                    entry.endswith(".zarr")                                             # 1. the .zarr extension
                    or os.path.exists(os.path.join(entry_path, ".zgroup"))               # 2. zarr's standard marker
                    or os.path.exists(os.path.join(entry_path, ".zarray"))               # 3. used in some zarr stores
                    # 4. zarr subdir structure (X, obs, var, obsm, layers are common)
                    or any(os.path.exists(os.path.join(entry_path, subdir))
                           for subdir in ["X", "obs", "var", "obsm", "layers"]))
                if not is_zarr:
                    return None

                # Try to get basic info about the zarr store
                def _zarr_counts(path):
                    # Use the fast method to get only cell and gene counts
                    c = zarr_reader.get_basic_counts(path)
                    return c['cell_count'], c['gene_count']

                counts = _probe_dataset_counts(entry_path, _zarr_counts)
                if counts is None:
                    # If we can't open the zarr store or it's not a valid AnnData structure, skip it
                    return None
                if isinstance(counts, ZarrFormatError):
                    cells, genes, error = None, None, {"error": str(counts)}
                else:
                    (cells, genes), error = counts, {}
                return {
                    "name": entry,
                    "path": entry_path,
                    "is_link": os.path.islink(entry_path),
                    "cells": cells,
                    "genes": genes,
                    **error,
                    "rel_path": dataset_folders.rel_path(entry_path, data_dir),
                    **dataset_folders.store_meta(entry_path)
                }

            # One job per name, in the prober's pool; the answers come back in the order of the names
            zarr_stores = []
            try:
                zarr_stores = [e for e in listing_probes.map_ordered(
                    _list_one, search, h5ad=lambda s: s[1].endswith(".h5ad")) if e]
            except Exception as e:
                logger.warning(f"Error listing directory {datasets_dir}: {e}")
            
            # Sort datasets by name
            zarr_stores = access.filter_entries(zarr_stores)
            zarr_stores.sort(key=lambda x: x["name"])
            
            return access.list_not_known(zarr_stores) or jsonify(zarr_stores)
        except Exception as e:
            logger.error(f"Error listing datasets: {e}")
            return jsonify({"error": "Failed to list datasets"}), 500

    def _get_sessions_dir():
        """
        Get the panel-sets directory path (panel_sets.py decides where) and ensure it exists.
        
        Returns:
            Path to the sessions directory.
        """
        return panel_sets.ensure(app.config)
        
    def _is_safe_session_path(file_path, sessions_dir=None):
        """
        Check if a file path is within the sessions directory.
        
        Args:
            file_path: Path to check.
            sessions_dir: Optional sessions directory path. If not provided, will be determined.
            
        Returns:
            Boolean indicating if the path is safe.
        """
        if sessions_dir is None:
            sessions_dir = _get_sessions_dir()

        # A string-prefix test is not containment: "/data/sessions_old/x.json"
        # starts with "/data/sessions". Resolve symlinks and require the file
        # to sit DIRECTLY in the sessions directory -- sessions are never
        # nested -- and to be a .json file, since delete honours a
        # caller-supplied ``file`` and must not remove anything else.
        sessions_dir = os.path.realpath(sessions_dir)
        file_path = os.path.realpath(file_path)
        return (os.path.dirname(file_path) == sessions_dir
                and file_path.endswith(".json"))
    
    def _sanitize_session_name(name):
        """
        Sanitize a session name to prevent path traversal attacks.
        
        Args:
            name: Session name to sanitize.
            
        Returns:
            Sanitized session name.
        """
        return session_store.sanitize_name(name)

    def _read_stored_session(file_path):
        """
        Read a stored panel set for a permission check.

        Returns None when the file does not exist (and raises where the disk
        does not say, session_store.is_there). A file that exists but
        cannot be parsed is returned as an empty dict: it has no recorded
        owner, so it is treated like a legacy set (admin-only), never as
        absent -- absent would let anyone overwrite it.
        """
        if not session_store.is_there(file_path):
            return None
        try:
            data = json.loads(_bytes_of(file_path))
            return data if isinstance(data, dict) else {}
        except Exception as e:
            logger.warning(f"Unreadable session file {file_path}: {e}")
            return {}

    #: Reply fields that spell out where the sessions directory is (inside the data directory).
    _LAYOUT_FIELDS = ("file", "old_file", "new_file", "source_file")

    def _hidden_from_requester(data):
        """Whether the stored panel set ``data`` exists but the (restricted) requester may not see it.

        A restricted user sees a set they own, or one whose datasets they can all read
        (server/access.py). Everyone else's replies are unchanged.
        """
        user = access.restricted_user()
        return bool(user) and data is not None and not access.panelset_visible(user, data)

    def _bytes_of(file_path):
        """What stands there, None where nothing does."""
        if session_store.is_there(file_path):
            with contextlib.suppress(FileNotFoundError), open(file_path, "rb") as f:       # it may go meanwhile
                return f.read()
        return None

    def _is_anothers(data):
        """Whether the stored panel set ``data`` is not the (restricted) requester's own. It asks no disk: what may be said of such a set is
        looked up once the lock of the sets is left, so that nobody waits for it."""
        user = access.restricted_user()
        return bool(user) and data is not None and data.get("owner") != user

    def _refused_for_its_datasets(data, sent=False, hidden=None):
        """The reply where the (restricted) requester may not read every dataset of the panel set ``data``, else None. ``hidden``: the reply for a set
        of another user, which is not there for them. That a disk does not answer is said only of what is given to them by its name."""
        user = access.restricted_user()
        if not user or data is None:
            return None
        unread = list(access.unreadable_datasets(user, data, sent=sent, answers=confinement.answering()))
        if not unread:
            return None
        grants = access.grants_of(user)
        if not any(known for _, _, known in unread) and all(grants.names(path) for _, path, _ in unread):
            return storage_look.does_not_answer()
        return hidden if hidden is not None and data.get("owner") != user else access.not_found(unread[0][0])

    @contextlib.contextmanager
    def _locked_as_looked_at(sessions_dir, file_path, look):
        """The lock of the panel sets, with the set that stands at ``file_path`` (None where none does) and what ``look(stored)`` said of that very set:
        it may wait for a disk, so it is asked before. The set is read again under the lock, and that is what is given; where it is another one by
        then, the look is made anew, and after three it is "busy"."""
        for _ in range(3):
            seen = _bytes_of(file_path)
            said = look(None if seen is None else json.loads(seen))
            with session_store.locked(sessions_dir):
                stored = _bytes_of(file_path)
                if stored == seen:
                    yield None if stored is None else json.loads(stored), said
                    return
        raise atomic_store.LockTimeout("this panel set is being changed")

    def _without_layout(payload):
        """``payload`` without the sessions directory's path when a restricted user asks."""
        if access.is_restricted_requester():
            for field in _LAYOUT_FIELDS:
                if field in payload:
                    payload[field] = None
        return payload

    def _name_taken():
        """A save over a set the requester cannot see: taken, and by whom is not told."""
        return jsonify({"error": "A panel set with that name already exists. Choose another name.",
                        "reason": "name_taken"}), 409

    def _autosaves_name():
        return jsonify({"error": "That name belongs to an autosave, which a save does not overwrite. Choose another name.", "reason": "autosave"}), 409

    def _write_session(file_path, session_data, sessions_dir):
        """Write a panel set, after the quotas (session_quota.py) allow it.

        The caller holds session_store.locked(sessions_dir) from its read of
        the set to this write. Raises session_quota.QuotaRefused, which the
        error handler answers 409.
        """
        body = json.dumps(session_data, indent=json_bounds.layout(session_data, 2))          # as it is written
        owner, _ = permissions.current_user()
        session_quota.check(app.config, sessions_dir, file_path, owner, len(body.encode("utf-8")))
        session_store.write(file_path, session_data)

    @app.errorhandler(session_store.Unsure)
    def _unsure(error):
        logger.error(f"Panel sets: {error} ({error.__cause__})")
        return jsonify({"error": "The server could not read whether a panel set of this name exists, so nothing was saved. Try again.",
                        "reason": "unsure"}), 503

    @app.errorhandler(panel_sets.NotKnown)
    def _sets_not_known(error):
        logger.error(f"Panel sets: {error}")
        return jsonify({"error": "The storage of the panel sets cannot be read now, so nothing was listed or changed. Try again.",
                        "reason": "unsure"}), 503

    def _text(value, otherwise=""):
        """``value`` where it is text, else ``otherwise``: a stored file may hold anything."""
        return value if isinstance(value, str) else otherwise

    def _given(data):
        """The fields of a sent panel set that the list shows as text, where it has them."""
        return [field for field in ("timestamp", "dataset", "datasetName") if data.get(field) is not None]

    def _not_text(data, *fields):
        """The refusal (400) that names the first of ``fields`` which is not text, or None."""
        for field in fields:
            if not isinstance(data[field], str):
                return jsonify({"error": f"{field} must be text"}), 400
        return None

    @app.route(f"/api/{api_version}/sessions/save", methods=["POST"])
    @access.gate("panelset")
    def save_session():
        """
        Save a session.
        
        Expected JSON input:
        {
            "name": "Session name",
            "dataset": "Dataset path",
            ...
        }

        A set of that name is replaced only when ``overwrite`` says so: the ``version`` a refusal named (that very
        state of the set), or ``true`` (whatever is there). Else 409 with ``reason`` "exists" and ``taken``.
        
        Returns:
            JSON response with save status
        """
        try:
            # Get session data from request
            session_data = request_body.json_object()
            
            if not session_data:
                return jsonify({"error": "No session data provided: send a JSON object."}), 400
            
            if "name" not in session_data:
                return jsonify({"error": "Session name is required"}), 400
            refusal = _not_text(session_data, "name")
            if refusal:
                return refusal
            
            # Sanitize session name to prevent path traversal
            original_name = session_data["name"]
            session_data["name"] = _sanitize_session_name(session_data["name"])
            
            # A saved set is never an autosave (those live in the browser and are not overwritten by a save)
            session_data.pop("isAutosave", None)
            overwrite = session_data.pop("overwrite", None)

            # Add timestamp if not present
            if session_data.get("timestamp") is None:
                from datetime import datetime
                session_data["timestamp"] = datetime.now().isoformat()
            
            # Get sessions directory
            sessions_dir = _get_sessions_dir()
            
            # Construct safe file path
            session_file = os.path.join(sessions_dir, f"{session_data['name']}.json")
            
            # Verify the file is within the sessions directory
            if not _is_safe_session_path(session_file, sessions_dir):
                return jsonify({"error": "Invalid session name"}), 400
            
            if access.is_restricted_requester():
                path_display.scrub_panel_set(session_data)     # no hint of where this server keeps the store, and no answer to one
            refusal = _refused_for_its_datasets(session_data, sent=True)
            if refusal is not None:
                return refusal
            refusal = _not_text(session_data, *_given(session_data))
            if refusal:
                return refusal
            if access.is_restricted_requester():
                path_display.stored_names(access.restricted_user(), session_data)

            with session_store.locked(sessions_dir):
                # Saving over an existing set replaces it: same rule as delete
                existing = _read_stored_session(session_file)
                anothers = _is_anothers(existing)
                if not anothers:
                    if existing is not None and existing.get("isAutosave") is True:
                        return _autosaves_name()
                    if not permissions.can_modify(existing):
                        return permissions.forbidden("overwrite", session_data["name"], existing)
                    version = session_store.version_of(session_file) if existing is not None else None
                    if version is not None and overwrite is not True and overwrite != version:
                        return jsonify({"error": f"A panel set named '{session_data['name']}' already exists and was not replaced: choose another name, "
                                                 "or reload the page and save again; a program that means to replace it sends the "
                                                 "version given here as \"overwrite\".",
                                        "reason": "exists",
                                        "taken": {"name": _text(existing.get("name"), session_data["name"]), "owner": existing.get("owner"), "version": version}}), 409
                    permissions.stamp_session(session_data, existing, texts_by=access.restricted_user())
            
                    # Save session file
                    _write_session(session_file, session_data, sessions_dir)

            if anothers:
                if _hidden_from_requester(existing):
                    return _name_taken()
                return _autosaves_name() if existing.get("isAutosave") is True else permissions.forbidden("overwrite", session_data["name"], existing)

            # Notice if sanitization changed the name
            message = f"Session saved as {session_data['name']}"
            if original_name != session_data["name"]:
                message += f" (original name '{path_display.own(original_name)}' was sanitized)"
            
            return jsonify(_without_layout({
                "status": "success",
                "message": message,
                "file": session_file,
                "sanitized_name": session_data["name"]
            }))
        except (RequestEntityTooLarge, session_quota.QuotaRefused, atomic_store.LockTimeout, request_body.NestedTooDeeply, session_store.Unsure):
            raise
        except OSError as e:
            logger.error(f"Error saving session: {e}")
            if e.errno == errno.ENOSPC:
                return jsonify({"error": "No space left on the server", "reason": "no_space"}), 507
            return jsonify({"error": "Failed to save session"}), 500
        except RecursionError:
            return jsonify({"error": "The panel set is nested too deeply"}), 400
        except Exception as e:
            logger.error(f"Error saving session: {e}")
            return jsonify({"error": "Failed to save session"}), 500
    
    @app.route(f"/api/{api_version}/sessions/list", methods=["GET"])
    @access.gate("panelset")
    def list_sessions():
        """
        List available sessions.
        
        Returns:
            JSON response with available sessions
        """
        try:
            # Get sessions directory
            sessions_dir = _get_sessions_dir()
            
            # List session files (parsed again only when one changed)
            sessions = []
            restricted, answers = access.restricted_user(), confinement.answering()
            for entry in sorted(os.listdir(sessions_dir)):
                if entry.endswith(".json"):
                    session_path = os.path.join(sessions_dir, entry)
                    
                    # Verify the file is within the sessions directory
                    if not _is_safe_session_path(session_path, sessions_dir):
                        logger.warning(f"Skipping file outside sessions directory: {session_path}")
                        continue
                    
                    stored = session_quota.summary(session_path)
                    if stored is None:
                        continue
                    session_data = stored.data
                    # A restricted user is listed their own sets and those on datasets they can read
                    unread = list(access.unreadable_datasets(restricted, session_data, answers=answers)) if restricted else ()
                    if unread and session_data.get("owner") != restricted:
                        continue
                    # Include basic information
                    item = {
                        "name": _text(session_data.get("name"), entry[:-len(".json")]),
                        "dataset": _text(session_data.get("dataset")),
                        "timestamp": _text(session_data.get("timestamp")),
                        "datasetName": _text(session_data.get("datasetName")),
                        "styleOnly": session_data.get("styleOnly") is True,
                        "file": session_path,
                        "owner": _text(session_data.get("owner"), None),
                        "created_at": _text(session_data.get("created_at"), None),
                        "modified_at": _text(session_data.get("modified_at"), None),
                        "can_modify": permissions.can_modify(session_data)
                    }
                    if restricted:
                        # their own set on a dataset they can no longer read stays listed, flagged; nothing is said while a disk does not tell
                        if not unread or any(known for _, _, known in unread):
                            item["dataset_available"] = not unread
                        _without_layout(item)
                    sessions.append((item, restricted is not None and stored.texts_by == restricted))
            
            # Sort sessions by timestamp (newest first)
            sessions.sort(key=lambda x: x[0]["timestamp"], reverse=True)
            for item, mine in sessions:
                if mine:
                    item.update({field: path_display.own(item[field]) for field in ("dataset", "timestamp", "datasetName")})
            
            return jsonify([item for item, _ in sessions])
        except session_store.Unsure:
            raise
        except Exception as e:
            logger.error(f"Error listing sessions: {e}")
            return jsonify({"error": "Failed to list sessions"}), 500
    
    @app.route(f"/api/{api_version}/sessions/load", methods=["GET"])
    @access.gate("panelset")
    def load_session():
        """
        Load a session.
        
        Query parameters:
            name: Session name to load.
            file: Optional path to session file.
            
        Returns:
            JSON response with session data
        """
        # Get session name
        session_name = request.args.get("name")
        session_file = request.args.get("file")
        
        if not session_name and not session_file:
            return jsonify({"error": "Either name or file parameter is required"}), 400
        
        try:
            # Get sessions directory
            sessions_dir = _get_sessions_dir()
            
            # Find session file
            if session_file:
                # Use provided file path but verify it's in the sessions directory
                file_path = session_file
                if access.is_restricted_requester():        # they are told no file's place, so every one reads as missing
                    return jsonify({"error": f"Session file not found: {os.path.basename(file_path)}"}), 404
                if not _is_safe_session_path(file_path, sessions_dir):
                    return jsonify({"error": "Invalid session file path"}), 400
            else:
                # Find by name
                sanitized_name = _sanitize_session_name(session_name)
                file_path = os.path.join(sessions_dir, f"{sanitized_name}.json")
            
            # Check if file exists (a set the requester may not see is the same 404)
            if not os.path.exists(file_path) or _hidden_from_requester(_read_stored_session(file_path)):
                return jsonify({"error": f"Session file not found: {sanitized_name if 'sanitized_name' in locals() else os.path.basename(file_path)}"}), 404
            
            # Load session data
            with open(file_path, 'r', encoding="utf-8") as f:
                session_data = json.load(f)
            return jsonify(path_display.set_shown(session_data))
        except session_store.Unsure:
            raise
        except Exception as e:
            logger.error(f"Error loading session: {e}")
            return jsonify({"error": "Failed to load session"}), 500
    
    @app.route(f"/api/{api_version}/sessions/delete", methods=["DELETE"])
    @access.gate("panelset")
    def delete_session():
        """
        Delete a session.
        
        Query parameters:
            name: Session name to delete.
            file: Optional path to session file.
            
        Returns:
            JSON response with deletion status
        """
        # Get session name
        session_name = request.args.get("name")
        session_file = request.args.get("file")
        
        if not session_name and not session_file:
            return jsonify({"error": "Either name or file parameter is required"}), 400
        
        try:
            # Get sessions directory
            sessions_dir = _get_sessions_dir()
            
            # Find session file
            if session_file:
                # Use provided file path but verify it's in the sessions directory
                file_path = session_file
                if access.is_restricted_requester():        # they are told no file's place, so every one reads as missing
                    return jsonify({"error": f"Session file not found: {os.path.basename(file_path)}"}), 404
                if not _is_safe_session_path(file_path, sessions_dir):
                    return jsonify({"error": "Invalid session file path"}), 400
            else:
                # Find by name
                sanitized_name = _sanitize_session_name(session_name)
                file_path = os.path.join(sessions_dir, f"{sanitized_name}.json")
            
            with session_store.locked(sessions_dir):
                existing = _read_stored_session(file_path) if os.path.exists(file_path) else None
                anothers = _is_anothers(existing)
                if existing is not None and not anothers:
                    # Verify again that file is within sessions directory (belt and suspenders)
                    if not _is_safe_session_path(file_path, sessions_dir):
                        return jsonify({"error": "Cannot delete file outside sessions directory"}), 403

                    if not permissions.can_modify(existing):
                        return permissions.forbidden("delete", session_name or os.path.basename(file_path)[:-len(".json")], existing)

                    # Delete the file
                    os.remove(file_path)

            # A set the requester may not see is the same 404
            if existing is None or anothers and _hidden_from_requester(existing):
                return jsonify({"error": f"Session file not found: {sanitized_name if 'sanitized_name' in locals() else os.path.basename(file_path)}"}), 404
            if anothers:
                return permissions.forbidden("delete", session_name or os.path.basename(file_path)[:-len(".json")], existing)

            return jsonify({
                "status": "success",
                "message": f"Session {path_display.own(session_name) or os.path.basename(file_path)} deleted successfully"
            })
        except (atomic_store.LockTimeout, session_store.Unsure):
            raise
        except Exception as e:
            logger.error(f"Error deleting session: {e}")
            return jsonify({"error": "Failed to delete session"}), 500
    
    @app.route(f"/api/{api_version}/sessions/export", methods=["GET"])
    @access.gate("panelset")
    def export_session():
        """
        Export a session for download.
        
        Query parameters:
            name: Session name to export.
            file: Optional path to session file.
            
        Returns:
            Session file as attachment for download
        """
        # Get session name
        session_name = request.args.get("name")
        session_file = request.args.get("file")
        
        if not session_name and not session_file:
            return jsonify({"error": "Either name or file parameter is required"}), 400
        
        try:
            # Get sessions directory
            sessions_dir = _get_sessions_dir()
            
            # Find session file
            if session_file:
                # Use provided file path but verify it's in the sessions directory
                file_path = session_file
                if access.is_restricted_requester():        # they are told no file's place, so every one reads as missing
                    return jsonify({"error": f"Session file not found: {os.path.basename(file_path)}"}), 404
                if not _is_safe_session_path(file_path, sessions_dir):
                    return jsonify({"error": "Invalid session file path"}), 400
            else:
                # Find by name
                sanitized_name = _sanitize_session_name(session_name)
                file_path = os.path.join(sessions_dir, f"{sanitized_name}.json")
            
            # Check if file exists (a set the requester may not see is the same 404)
            if not os.path.exists(file_path) or _hidden_from_requester(_read_stored_session(file_path)):
                return jsonify({"error": f"Session file not found: {sanitized_name if 'sanitized_name' in locals() else os.path.basename(file_path)}"}), 404
            
            # Verify again that file is within sessions directory
            if not _is_safe_session_path(file_path, sessions_dir):
                return jsonify({"error": "Cannot export file outside sessions directory"}), 403
            
            # Load session data to get the original name for download
            with open(file_path, 'r', encoding="utf-8") as f:
                session_data = json.load(f)
                download_name = session_data.get("name", os.path.basename(file_path))
            
            # a file is handed on: no absolute path, no field names (core/dataset_panel_sets.py shared_set)
            shown = shared_set(session_data)
            indent = json_bounds.layout(shown, 2)
            if access.is_restricted_requester():
                # and the stored file names the server that saved it; a restricted user is given the set without that
                shown = path_display.set_shown(shown, indent=indent)
            from flask import Response
            reply = Response(json.dumps(shown, indent=indent), mimetype='application/json')
            reply.headers.set("Content-Disposition", "attachment", filename=f"{download_name}.json")
            return reply
                
        except session_store.Unsure:
            raise
        except Exception as e:
            logger.error(f"Error exporting session: {e}")
            return jsonify({"error": "Failed to export session"}), 500
    
    @app.route(f"/api/{api_version}/sessions/exists", methods=["GET"])
    @access.gate("panelset")
    def check_session_exists():
        """
        Check if a session with the given name exists.
        
        Query parameters:
            name: Session name to check.
            
        Returns:
            JSON response with existence status
        """
        # Get session name
        session_name = request.args.get("name")
        
        if not session_name:
            return jsonify({"error": "Name parameter is required"}), 400
        
        try:
            # Get sessions directory
            sessions_dir = _get_sessions_dir()
            
            # Sanitize the session name
            sanitized_name = _sanitize_session_name(session_name)
            
            # Check if file exists
            file_path = os.path.join(sessions_dir, f"{sanitized_name}.json")
            existing = _read_stored_session(file_path)
            if _hidden_from_requester(existing):
                existing = None    # not theirs to know: a save over it answers 409 name_taken
            exists = existing is not None
            
            return jsonify({
                "exists": exists,
                "file": None if access.is_restricted_requester() else (file_path if exists else None),
                "sanitized_name": sanitized_name,
                "owner": existing.get("owner") if exists else None,
                "can_modify": permissions.can_modify(existing)
            })
        except session_store.Unsure:
            raise
        except Exception as e:
            logger.error(f"Error checking session existence: {e}")
            return jsonify({"error": "Failed to check session existence"}), 500
    
    @app.route(f"/api/{api_version}/sessions/rename", methods=["POST"])
    @access.gate("panelset")
    def rename_session():
        """
        Rename a session.
        
        Expected JSON input:
        {
            "old_name": "Current session name",
            "new_name": "New session name"
        }
        
        Returns:
            JSON response with rename status
        """
        try:
            # Get rename data from request
            rename_data = request_body.json_object()
            
            if not rename_data:
                return jsonify({"error": "No rename data provided: send a JSON object."}), 400
            
            if "old_name" not in rename_data or "new_name" not in rename_data:
                return jsonify({"error": "Both old_name and new_name are required"}), 400
            refusal = _not_text(rename_data, "old_name", "new_name")
            if refusal:
                return refusal
            
            old_name = rename_data["old_name"]
            new_name = rename_data["new_name"]
            
            # Get sessions directory
            sessions_dir = _get_sessions_dir()
            
            # Sanitize names to prevent path traversal
            sanitized_old_name = _sanitize_session_name(old_name)
            sanitized_new_name = _sanitize_session_name(new_name)
            
            # Find old session file
            old_file_path = os.path.join(sessions_dir, f"{sanitized_old_name}.json")
            
            # Verify the file is within the sessions directory
            if not _is_safe_session_path(old_file_path, sessions_dir):
                return jsonify({"error": "Invalid session file path"}), 400
            
            unseen = jsonify({"error": f"Session not found: {old_name}"}), 404
            with _locked_as_looked_at(sessions_dir, old_file_path, partial(_refused_for_its_datasets, hidden=unseen)) as (session_data, refusal):
                # Check if old file exists
                if session_data is None:
                    return unseen
                author = permissions.texts_writer(session_data)

                # A set the requester may not see is the same 404; one whose dataset they cannot read is not renamed
                if refusal is not None:
                    return refusal
                if access.is_restricted_requester():
                    path_display.scrub_panel_set(session_data)
            
                # Renaming removes the set from under its old name: same rule as delete
                if not permissions.can_modify(session_data):
                    return permissions.forbidden("rename", sanitized_old_name, session_data)
            
                # Update session name
                # Store the SANITIZED name: list_sessions hands "name" to a client
                # that renders it as HTML, and save/import already store it this way.
                session_data["name"] = sanitized_new_name
            
                # Create new file path
                new_file_path = os.path.join(sessions_dir, f"{sanitized_new_name}.json")
            
                # Verify the new file is within the sessions directory
                if not _is_safe_session_path(new_file_path, sessions_dir):
                    return jsonify({"error": "Invalid new session name"}), 400
            
                # Check if new file already exists
                if old_file_path != new_file_path and session_store.is_there(new_file_path):
                    return jsonify({
                        "status": "conflict",
                        "message": f"Session with name '{new_name}' already exists."
                    }), 409
            
                # Ownership and creation time travel with the set
                permissions.stamp_session(session_data, existing=dict(session_data), texts_by=author)
            
                # Write session data to new file
                session_store.write(new_file_path, session_data, like=old_file_path)
            
                # Delete old file if names are different
                if old_file_path != new_file_path:
                    os.remove(old_file_path)
            
            return jsonify(_without_layout({
                "status": "success",
                "message": f"Session renamed from '{path_display.own(old_name)}' to '{path_display.own(new_name)}'",
                "old_file": old_file_path,
                "new_file": new_file_path,
                "session": path_display.set_shown(session_data),
                "sanitized_old_name": sanitized_old_name,
                "sanitized_new_name": sanitized_new_name
            }))
        except (RequestEntityTooLarge, atomic_store.LockTimeout, request_body.NestedTooDeeply, session_store.Unsure):
            raise
        except Exception as e:
            logger.error(f"Error renaming session: {e}")
            return jsonify({"error": "Failed to rename session"}), 500
    
    @app.route(f"/api/{api_version}/sessions/owner", methods=["POST"])
    @access.gate("admin")
    def set_session_owner():
        """
        Assign a panel set to a user. Admins only.

        This is how a set saved before owners were recorded -- admin-only to
        change until then -- is handed back to the person who made it. It can
        also reassign any set, e.g. when someone leaves.

        Expected JSON input:
        {
            "name": "Session name",
            "owner": "existing username"
        }

        Returns:
            JSON response with the updated owner
        """
        if not permissions.auth_enabled():
            return jsonify({
                "error": "Owners only matter when login is enabled; this server runs without login.",
                "reason": "auth_disabled",
            }), 400
        _, is_admin = permissions.current_user()
        if not is_admin:
            return jsonify({
                "error": "Only an admin can assign a panel set's owner.",
                "reason": "admin_only",
            }), 403

        data = request_body.json_object()
        name = data.get("name")
        owner = data.get("owner")
        if not name or not owner:
            return jsonify({"error": "Both name and owner are required"}), 400
        refusal = _not_text(data, "name", "owner")
        if refusal:
            return refusal
        if app.auth_manager.get_user(owner) is None:
            return jsonify({"error": f"No such user: {owner}", "reason": "unknown_user"}), 400

        try:
            sessions_dir = _get_sessions_dir()
            sanitized_name = _sanitize_session_name(name)
            file_path = os.path.join(sessions_dir, f"{sanitized_name}.json")
            if not _is_safe_session_path(file_path, sessions_dir):
                return jsonify({"error": "Invalid session name"}), 400
            with session_store.locked(sessions_dir):
                try:
                    previous = session_store.assign_owner(file_path, owner)
                except FileNotFoundError:
                    return jsonify({"error": f"Session not found: {name}"}), 404
                except session_store.Unreadable:
                    return jsonify({"error": f"Session file for '{sanitized_name}' cannot be parsed"}), 400
            from ..admin import audit
            audit.record("panel_sets.reassign", owner, {"names": [sanitized_name], "from": [previous]})
            logger.info(f"Panel set '{sanitized_name}' owner changed from {previous!r} to {owner!r}")

            return jsonify({
                "status": "success",
                "message": f"Panel set '{sanitized_name}' now belongs to {owner}",
                "name": sanitized_name,
                "owner": owner,
                "previous_owner": previous,
            })
        except (RequestEntityTooLarge, atomic_store.LockTimeout, session_store.Unsure):
            raise
        except Exception as e:
            logger.error(f"Error assigning session owner: {e}")
            return jsonify({"error": "Failed to assign owner"}), 500

    @app.route(f"/api/{api_version}/sessions/duplicate", methods=["POST"])
    @access.gate("panelset")
    def duplicate_session():
        """
        Create a duplicate copy of a session.
        
        Expected JSON input:
        {
            "source_name": "Source session name",
            "new_name": "New session name"
        }
        
        Returns:
            JSON response with duplicate status
        """
        try:
            # Get duplicate data from request
            duplicate_data = request_body.json_object()
            
            if not duplicate_data:
                return jsonify({"error": "No duplicate data provided: send a JSON object."}), 400
            
            if "source_name" not in duplicate_data or "new_name" not in duplicate_data:
                return jsonify({"error": "Both source_name and new_name are required"}), 400
            refusal = _not_text(duplicate_data, "source_name", "new_name")
            if refusal:
                return refusal
            
            source_name = duplicate_data["source_name"]
            new_name = duplicate_data["new_name"]
            
            # Get sessions directory
            sessions_dir = _get_sessions_dir()
            
            # Sanitize names to prevent path traversal
            sanitized_source_name = _sanitize_session_name(source_name)
            sanitized_new_name = _sanitize_session_name(new_name)
            
            # Find source session file
            source_file_path = os.path.join(sessions_dir, f"{sanitized_source_name}.json")
            
            # Verify the source file is within the sessions directory
            if not _is_safe_session_path(source_file_path, sessions_dir):
                return jsonify({"error": "Invalid source session file path"}), 400
            
            unseen = jsonify({"error": f"Session not found: {source_name}"}), 404
            with _locked_as_looked_at(sessions_dir, source_file_path, partial(_refused_for_its_datasets, hidden=unseen)) as (session_data, refusal):
                # Check if source file exists
                if session_data is None:
                    return unseen
                author = permissions.texts_writer(session_data)

                # A set the requester may not see is the same 404; a copy needs its datasets readable
                if refusal is not None:
                    return refusal
                if access.is_restricted_requester():
                    path_display.scrub_panel_set(session_data)
            
                # Update session name and timestamp
                # Store the SANITIZED name: list_sessions hands "name" to a client
                # that renders it as HTML, and save/import already store it this way.
                session_data["name"] = sanitized_new_name
                from datetime import datetime
                session_data["timestamp"] = datetime.now().isoformat()
            
                # Create new file path
                new_file_path = os.path.join(sessions_dir, f"{sanitized_new_name}.json")
            
                # Verify the new file is within the sessions directory
                if not _is_safe_session_path(new_file_path, sessions_dir):
                    return jsonify({"error": "Invalid new session name"}), 400
            
                # Check if new file already exists
                if session_store.is_there(new_file_path):
                    return jsonify({
                        "status": "conflict",
                        "message": f"Session with name '{new_name}' already exists."
                    }), 409
            
                # A copy is a new set: it belongs to whoever made it, but its texts stay those of who wrote them
                permissions.stamp_session(session_data, existing=None, texts_by=author)
            
                # Write session data to new file
                _write_session(new_file_path, session_data, sessions_dir)
            
            return jsonify(_without_layout({
                "status": "success",
                "message": f"Session duplicated from '{path_display.own(source_name)}' to '{path_display.own(new_name)}'",
                "source_file": source_file_path,
                "new_file": new_file_path,
                "session": path_display.set_shown(session_data),
                "sanitized_source_name": sanitized_source_name,
                "sanitized_new_name": sanitized_new_name
            }))
        except (RequestEntityTooLarge, session_quota.QuotaRefused, atomic_store.LockTimeout, request_body.NestedTooDeeply, session_store.Unsure):
            raise
        except Exception as e:
            logger.error(f"Error duplicating session: {e}")
            return jsonify({"error": "Failed to duplicate session"}), 500
    
    @app.route(f"/api/{api_version}/sessions/import", methods=["POST"])
    @access.gate("panelset")
    def import_session():
        """
        Import a session from uploaded file.
        
        Form parameters:
            file: Session file to upload.
            overwrite: Optional boolean to overwrite existing session with the same name (default: false).
            
        Returns:
            JSON response with import status
        """
        try:
            # Check if file was uploaded
            if 'file' not in request.files:
                return jsonify({"error": "No file provided"}), 400
            
            file = request.files['file']
            
            # Check if file has a name
            if file.filename == '':
                return jsonify({"error": "No file selected"}), 400
            
            # Check if file has JSON extension
            if not file.filename.endswith('.json'):
                return jsonify({"error": "File must be a JSON file"}), 400
            
            # Get overwrite flag
            overwrite = request.form.get('overwrite', 'false').lower() == 'true'
            
            # Get sessions directory
            sessions_dir = _get_sessions_dir()
            
            # Load session data to validate and get name
            try:
                session_data = json.loads(file.read())
                file.seek(0)  # Reset file pointer after reading
                if json_bounds.too_deep(session_data):
                    raise RecursionError          # one answer with what Python itself does not read
            except (ValueError, RecursionError):    # broken JSON, bytes that are no text, or nested deeper than Python reads
                return jsonify({"error": "Invalid session file: not a valid JSON file"}), 400
            
            # Validate session data
            if not isinstance(session_data, dict):
                return jsonify({"error": "Invalid session file: it holds no panel set"}), 400
            if "name" not in session_data:
                return jsonify({"error": "Invalid session file: missing name property"}), 400
            if not isinstance(session_data["name"], str):
                return jsonify({"error": "Invalid session file: name must be text"}), 400
            for field in _given(session_data):
                if not isinstance(session_data[field], str):
                    return jsonify({"error": f"Invalid session file: {field} must be text"}), 400
            
            if access.is_restricted_requester():
                path_display.scrub_panel_set(session_data)
                path_display.stored_names(access.restricted_user(), session_data)

            # Get custom name from form if provided
            custom_name = request.form.get('name')
            
            # Sanitize the session name
            if custom_name:
                # Use custom provided name (from frontend)
                original_name = session_data["name"]
                session_data["name"] = _sanitize_session_name(custom_name)
            else:
                # Use the name from the file's JSON content
                original_name = session_data["name"]
                session_data["name"] = _sanitize_session_name(session_data["name"])
            
            # Construct safe file path
            file_path = os.path.join(sessions_dir, f"{session_data['name']}.json")
            
            # Verify the file is within the sessions directory
            if not _is_safe_session_path(file_path, sessions_dir):
                return jsonify({"error": "Invalid session name in imported file"}), 400
            
            def _not_to_import_over(existing):
                """Importing over an existing set replaces it: same rule as delete. Any owner recorded INSIDE the uploaded file is discarded."""
                if existing is not None and not overwrite:
                    return jsonify({
                        "status": "conflict",
                        "message": f"Session with name '{session_data['name']}' already exists.",
                        "exists": True
                    }), 409
                return None if permissions.can_modify(existing) else permissions.forbidden("overwrite", session_data["name"], existing)

            with session_store.locked(sessions_dir):
                # Check if session with this name already exists
                existing = _read_stored_session(file_path)
                anothers = _is_anothers(existing)
                if not anothers:
                    refusal = _not_to_import_over(existing)
                    if refusal is not None:
                        return refusal
                    # Add timestamp if not present
                    if session_data.get("timestamp") is None:
                        from datetime import datetime
                        session_data["timestamp"] = datetime.now().isoformat()
                    permissions.stamp_session(session_data, existing, texts_by=access.restricted_user())
            
                    # Write session data to file
                    _write_session(file_path, session_data, sessions_dir)

            if anothers:
                return (None if _hidden_from_requester(existing) else _not_to_import_over(existing)) or _name_taken()

            # Notice if sanitization changed the name
            message = f"Session imported as {session_data['name']}"
            if original_name != session_data["name"]:
                message += f" (original name '{path_display.own(original_name)}' was sanitized)"
            
            return jsonify(_without_layout({
                "status": "success",
                "message": message,
                "file": file_path,
                "session": path_display.set_shown(session_data),
                "sanitized_name": session_data["name"]
            }))
        except (RequestEntityTooLarge, session_quota.QuotaRefused, atomic_store.LockTimeout, session_store.Unsure):
            raise
        except RecursionError:
            return jsonify({"error": "Invalid session file: nested too deeply"}), 400
        except Exception as e:
            logger.error(f"Error importing session: {e}")
            return jsonify({"error": "Failed to import session"}), 500


def _parse_indices(indices_str):
    """
    Parse a comma-separated string of indices into a list of integers.
    
    Args:
        indices_str: Comma-separated string of indices.
        
    Returns:
        List of integers, or None if indices_str is None or empty.
    """
    if indices_str is None:
        return None

    # A present-but-unparseable parameter used to come back as None, which
    # every route reads as "all rows" / "all columns": `rows=` (what
    # `[undefined].join(',')` sends) or `cols=abc` asked for the WHOLE matrix.
    # That is refused now instead of being widened to everything.
    try:
        indices = [int(i) for i in indices_str.split(",")]
    except ValueError:
        try:
            parsed = json.loads(indices_str)
        except (ValueError, TypeError):
            parsed = None
        if not isinstance(parsed, list) or not all(
                isinstance(i, int) and not isinstance(i, bool) for i in parsed):
            raise _bad_indices(indices_str)
        indices = parsed
    if any(i < 0 for i in indices):
        # numpy would wrap -1 to the last entry; an index is a position, not an offset
        raise _bad_indices(indices_str)
    return indices


def _bad_indices(indices_str):
    """The one 400 ``bad_indices`` answer, for an unparseable, empty or
    negative index list alike."""
    return DataRequestError(
        400, "bad_indices",
        f"Indices must be comma-separated non-negative integers, got {indices_str[:80]!r}")

def _parse_strings(strings_str):
    """
    Parse a comma-separated string into a list of strings.
    
    Args:
        strings_str: Comma-separated string.
        
    Returns:
        List of strings, or None if strings_str is None or empty.
    """
    if not strings_str:
        return None
    
    try:
        # Handle case where the input might be JSON-encoded
        parsed = json.loads(strings_str)
        if isinstance(parsed, list):
            return parsed
    except (ValueError, TypeError):
        pass
    
    # Default to simple comma splitting
    return strings_str.split(",")
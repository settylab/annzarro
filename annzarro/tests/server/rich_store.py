"""
A store with every AnnData slot filled, built with zarr alone (either major version): fixture_small.zarr plus a dense layer, obsp/varp matrices
and uns entries of each common encoding (string scalar, numeric scalar,
nested dict, numeric and string arrays). Consolidated, like anndata writes.
"""
import os
import shutil

import numpy as np
import zarr

from annzarro.tests import zarr_compat

FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "data", "fixture_small.zarr")
N_OBS, N_VAR = 200, 20


def _new(group, name, **kw):
    """An array under either zarr major: zarr 2 calls it ``create_dataset``."""
    return (group.create_array if zarr_compat.ZARR_V3 else group.create_dataset)(name, **kw)


def _encode(node, kind, version="0.2.0"):
    node.attrs.update({"encoding-type": kind, "encoding-version": version})
    return node


def make_rich_store(path):
    """Write the store at ``path`` (replacing it) and return ``str(path)``."""
    path = str(path)
    shutil.rmtree(path, ignore_errors=True)
    shutil.copytree(FIXTURE, path)
    root = zarr.open_group(path, mode="a")
    _encode(_new(root["layers"], "counts", data=np.arange(N_OBS * N_VAR, dtype="float32").reshape(N_OBS, N_VAR)), "array")
    _encode(_new(root["obsp"], "conn", data=np.eye(N_OBS, dtype="float32")), "array")
    _encode(_new(root["varp"], "corr", data=np.eye(N_VAR, dtype="float32")), "array")

    uns = root["uns"]
    title = _new(uns, "title", shape=(), dtype=str)
    title[()] = "hello"
    _encode(title, "string")
    run = _encode(uns.create_group("run"), "dict", "0.1.0")
    n = _new(run, "n", shape=(), dtype="int64")
    n[()] = 7
    _encode(n, "numeric-scalar")
    when = _new(run, "when", shape=(), dtype=str)
    when[()] = "2026-10-02"
    _encode(when, "string")
    _encode(_new(uns, "vec", data=np.array([1.0, 2.0, 3.0])), "array")
    names = _new(uns, "names", shape=(2,), dtype=str)
    names[:] = np.array(["a", "b"])
    _encode(names, "string-array")

    zarr_compat.consolidate(path)
    return path

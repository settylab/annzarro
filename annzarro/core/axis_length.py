"""How many rows an obs or var table has, when it has no index to count.

AnnData names the rows of a table without an index "0" to "n-1" (``obs_names`` of a default frame). The readers
used to answer an empty list of names for such a store, and 0 cells in the listing, while ``/data/info`` (from
X's shape) said 12. Everything that names or counts an axis now takes the length from here when the index
member is missing, so the routes agree.

Works on zarr groups and h5py groups alike (duck typed); reads metadata only.
"""
from typing import Optional


def _shape_of(node) -> Optional[tuple]:
    shape = getattr(node, "shape", None)
    if shape is not None:
        return tuple(shape)
    attrs = getattr(node, "attrs", None)
    if attrs is not None and "shape" in attrs:        # a sparse matrix is a group with a shape attribute
        return tuple(int(v) for v in attrs["shape"])
    return None


def axis_length(root, obj: str) -> Optional[int]:
    """Length of the ``obs`` (rows of X) or ``var`` (columns of X) axis from X, else from a layer, else from a column
    of the table itself; None when nothing says."""
    axis = 1 if obj == "var" else 0
    candidates = []
    if "X" in root:
        candidates.append(root["X"])
    if "layers" in root:
        candidates.extend(root["layers"][k] for k in list(root["layers"].keys())[:1])
    for node in candidates:
        shape = _shape_of(node)
        if shape is not None and len(shape) == 2:
            return int(shape[axis])
    if obj in root:
        table = root[obj]
        index = table.attrs.get("_index", "_index") if hasattr(table, "attrs") else "_index"
        for name in table.keys():
            if name == index:
                continue
            node = table[name]
            shape = getattr(node, "shape", None)
            if shape is not None and len(shape) >= 1:
                return int(shape[0])
            for child in ("codes", "values"):          # a categorical or nullable column is a group
                if hasattr(node, "keys") and child in node:
                    return int(node[child].shape[0])
    return None


def positional_names(n: int):
    return [str(i) for i in range(int(n))]

"""How many rows an obs or var table has, when it has no index to count.

AnnData names the rows of a table without an index "0" to "n-1" (``obs_names`` of a default frame). The readers
used to answer an empty list of names for such a store, and 0 cells in the listing, while ``/data/info`` (from
X's shape) said 12. A table that names a column it does not have is read the same way. Everything that names or counts an axis now takes the length from here when the index
member is missing, so the routes agree.

Works on zarr groups and h5py groups alike (duck typed); reads metadata only.
"""
import os
from typing import Optional


def _shape_of(node) -> Optional[tuple]:
    shape = getattr(node, "shape", None)
    if shape is not None:
        return tuple(shape)
    attrs = getattr(node, "attrs", None)
    if attrs is not None and "shape" in attrs:        # a sparse matrix is a group with a shape attribute
        return tuple(int(v) for v in attrs["shape"])
    return None


#: What a list of genes is answered where the genes go by numbers: a number in it may be the name of another gene
NO_LIST = "This dataset has no gene names, so a list of genes finds none."


def names_missing(obj: str, column: str) -> Exception:
    """What is raised where a table says which column holds its names and that column is not there. anndata does not read such a table either."""
    from .zarr_reader import ZarrFormatError
    return ZarrFormatError(f"The names of the {'genes' if obj == 'var' else 'cells'} are not there: {obj} names its index column '{column}' and does not have it. "
                           "Write the dataset anew with its names.")


def numbered(table, obj: str) -> bool:
    """Whether the rows of ``table`` go by their position: it names no column of names, or one that is not there.

    Only what is known not to be there counts. A column that lies on the disk and is not listed raises
    :func:`names_missing`; a disk that does not say it raises its own error."""
    column = table.attrs.get("_index") if hasattr(table, "attrs") else None
    if isinstance(column, bytes):
        column = column.decode("utf-8")
    named, column = bool(column), column or "_index"
    if column in table:
        return False
    if not hasattr(table, "store"):         # an .h5ad table: what it holds is known
        return True
    past = getattr(table, "chunk_store", None)      # zarr 2: the store itself, behind its listing
    store = table.store if past is None else past
    import zarr
    kinds = tuple(getattr(zarr.storage, kind) for kind in ("LocalStore", "DirectoryStore") if hasattr(zarr.storage, kind))
    if isinstance(store, kinds):
        folder = os.path.join(str(getattr(store, "root", None) or store.path), table.path)
        os.stat(folder)                     # the table's own folder: does it not answer, nothing is known of what lies in it
        try:
            there = bool(os.lstat(os.path.join(folder, column)))
        except FileNotFoundError:
            there = False
    elif past is None:                      # not a folder on a disk: the store is asked past its listing
        there = column in zarr.open_group(table.store, path=table.path, mode="r", use_consolidated=False)
    else:
        there = any(f"{table.path}/{column}/{doc}" in past for doc in (".zarray", ".zgroup"))
    if there and named:
        raise names_missing(obj, column)
    return True


def numbered_axes(root) -> list:
    """Of "cells" and "genes", those that go by numbers. What the disk raises goes through: ask the reader's ``numbered``, which keeps no answer."""
    from .zarr_reader import ZarrFormatError
    out = []
    for obj, what in (("obs", "cells"), ("var", "genes")):
        try:
            if obj in root and numbered(root[obj], obj):
                out.append(what)
        except ZarrFormatError:             # not listed, but there: the names themselves are refused
            pass
    return out


def notice(axes) -> Optional[dict]:
    """What the page and the command say of a dataset whose ``axes`` go by numbers, or None."""
    if not axes:
        return None
    one = " or ".join(what[:-1] for what in axes)
    return {"axes": list(axes), "message": f"This dataset does not hold the names of its {' and '.join(axes)}: numbers stand in their place, counted from 0 "
                                           f"in the order of the file. A {one} chosen earlier, in a link, a panel set or another dataset, is found by its "
                                           "number alone and can be another one now."}


def axis_length(root, obj: str) -> Optional[int]:
    """The length; raises where the names are only not listed."""
    if obj in root:
        numbered(root[obj], obj)
    return length(root, obj)


def length(root, obj: str) -> Optional[int]:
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

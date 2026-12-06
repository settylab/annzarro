"""An obs/var member that is a group with no ``encoding-type``: a nested table some tools write (a score table stored as
one column, e.g. ``obs/module_score_B/Plasma_marker``). anndata itself does not write it, the readers cannot read the group as
one column, and before this module one such group made ``/data/obs`` answer ``unsupported_type`` for it (a view naming it
failed with "Unsupported AnnData encoding 'None'").

When every child is a 1-D array as long as the table (n_obs for obs, n_vars for var) the children are columns, named
``<group>/<child>`` (the member path, which both h5py and zarr resolve as a path, so a read by that name needs no special
case). Anything else stays one column and says why it cannot be read. Works on h5py and zarr groups alike (duck typed).
"""
from typing import List, Optional

SEPARATOR = "/"
#: anndata 0.7 kept the categories of its categorical columns in a group of this name in the table
LEGACY_CATEGORIES = "__categories"


def legacy_categories_ref(member):
    """The path (relative to the table) of the categories array a column of anndata 0.7 names in its ``categories``
    attribute, when ``member`` is such a column: an integer array with a string ``categories`` attribute (h5py wrote an
    object reference instead, which only the h5ad reader can follow; it counts here, and is returned as it is). None for any other column."""
    kind = getattr(getattr(member, "dtype", None), "kind", None)
    attrs = getattr(member, "attrs", None)
    ref = attrs.get("categories") if attrs is not None else None
    if kind in ("i", "u") and ((isinstance(ref, str) and ref) or type(ref).__name__ == "Reference"):
        return ref
    return None
ENCODED = ("categorical", "dataframe")


def _is_array(member) -> bool:
    return hasattr(member, "shape") and not hasattr(member, "keys")


def _encoding(group):
    value = group.attrs.get("encoding-type") if hasattr(group, "attrs") else None
    return value.decode("utf-8") if isinstance(value, bytes) else value


def is_unencoded_group(member) -> bool:
    """A group with no encoding-type that is not one of the layouts the readers know (categorical codes/categories,
    nullable values/mask, an array wrapped as child ``0``)."""
    if not hasattr(member, "keys") or _is_array(member):
        return False
    if _encoding(member):
        return False
    names = set(member.keys())
    if {"codes", "categories"} <= names or {"values", "mask"} <= names or "0" in names:
        return False
    return True


def unreadable_reason(member, length: int) -> Optional[str]:
    """None when the group's children can be columns, else why they cannot."""
    names = sorted(member.keys())
    if not names:
        return "a group with no encoding and no children"
    for name in names:
        child = member[name]
        if not _is_array(child):
            return "child '%s' is itself a group" % name
        shape = tuple(child.shape)
        if len(shape) != 1:
            return "child '%s' is not 1-D (shape %s)" % (name, shape)
        if shape[0] != length:
            return "child '%s' has %d values, the table has %d rows" % (name, shape[0], length)
    return None


def expand(group, names: List[str], length: int, skip=()) -> List[str]:
    """``names`` (the members of an obs/var group) with each readable unencoded group replaced by its children's paths."""
    out = []
    for name in names:
        if name in skip:
            out.append(name)
            continue
        member = group[name]
        if is_unencoded_group(member) and unreadable_reason(member, length) is None:
            out.extend(name + SEPARATOR + child for child in sorted(member.keys()))
        else:
            out.append(name)
    return out


def table_length(group) -> Optional[int]:
    """Rows of an obs/var group: the length of its index member (an array, or an encoded group with codes/values)."""
    attr = group.attrs.get("_index") if hasattr(group, "attrs") else None
    name = attr.decode("utf-8") if isinstance(attr, bytes) else (attr or "_index")
    try:
        index = group[name]
    except Exception:
        return None
    if _is_array(index):
        return int(index.shape[0])
    for child in ("codes", "values"):
        try:
            return int(index[child].shape[0])
        except Exception:
            continue
    return None


def columns_of(group, names: List[str]) -> List[str]:
    """``expand`` for a group whose own index gives the length (the index itself is never expanded).

    The member a table names as its index in the ``_index`` attribute is not a column: only the pseudo-column
    ``_index`` (the names, kept for old callers) is listed, as for a table whose index member is called ``_index``."""
    names = [n for n in names if n != LEGACY_CATEGORIES]     # categories of anndata 0.7, not a column
    attr = group.attrs.get("_index") if hasattr(group, "attrs") else None
    index = attr.decode("utf-8") if isinstance(attr, bytes) else (attr or "_index")
    if index != "_index":
        names = [n for n in names if n != index]
    length = table_length(group)
    if not length:
        return list(names)
    return expand(group, list(names), length, skip=(index,))


def children_hint(name: str, member) -> str:
    """For a group asked for by its own name although its children are the columns: which names to ask for."""
    kids = ", ".join(name + SEPARATOR + child for child in sorted(member.keys())[:6])
    return "its children are columns of their own: " + kids + (", ..." if len(list(member.keys())) > 6 else "")

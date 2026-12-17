"""The one place a cell's name is kept out of an answer (Q65 (a): without Values a cell's name is a data value).

:func:`redact` is a pure function over any JSON-able tree: every string that is, or contains, one of the ``names`` is written as a label
(:data:`CELL_LABEL`), dict keys included. :func:`cell_names` is where the names come from, and what it can and cannot cover is the point of this
module's docstring:

**The name set.** Without Values no reader is opened (the check looks up no cell either: ``DatasetFacts.names("cells")`` is read only with
Values), so the cell names of the dataset (the obs index) are NOT available and are not read here. What is available is every cell name the
*document* itself carries, found by where the schema says a cell's name stands:

* the keys that hold cell names (:data:`NAME_KEYS`: ``searchText``, ``focusedCell``...), every string under them;
* the ``column`` of a data reference to a slot indexed by cells (``obsp``; ``layer`` in a panel that works on genes), whatever its type;
* the values of a table criterion that does not resolve to a listed column other than the cell names (:func:`_on_listed_column`);
* the values of a subset condition on the cell names (the column ``_index``, or the obs index's own name, e.g. ``cell_id``), and everything a
  subset holds that is not of the type the server reads (a wrong-typed ``where``, ``balance``, ``part``, a key it does not know).

What it cannot cover: a cell name the document writes somewhere that is not one of these positions (it is a string like any other there), and
a name that comes from the dataset and not from the document (none does without Values: nothing is read). A name shorter than
:data:`CONTAINED_MIN` characters is replaced where a string IS the name, or holds it between characters that are not letters or digits;
a longer one wherever it stands inside a string.
"""
import re
from typing import Any, Dict, Iterable, Iterator, List, Optional, Set

__all__ = ["redact", "cell_names", "CELL_LABEL", "NAME_KEYS", "CONTAINED_MIN"]

CELL_LABEL = "<cell name>"
CONTAINED_MIN = 8                                   # chosen: a name at least this long is found inside any string; a shorter one only as a whole word
MAX_DEPTH = 300                                     # chosen: deeper than a document may nest (``setDepth``); below it a subtree is written as one label
NAME_KEYS = ("searchText", "currentEntries", "closedSelection", "subsettedCells", "focusedCell")    # the keys whose value is, or holds, cell names
_INDEX_TITLES = ("Cell ID", "_index")               # the titles the cell names' column goes by


# ------------------------------------------------------------------------------------------------ the redactor

def _pattern(names: Iterable[Any]) -> Optional["re.Pattern[str]"]:
    names = sorted({n for n in names if isinstance(n, str) and n}, key=lambda n: (-len(n), n))
    if not names:
        return None
    parts = [re.escape(n) for n in names if len(n) >= CONTAINED_MIN]
    short = [re.escape(n) for n in names if len(n) < CONTAINED_MIN]
    if short:
        parts.append("(?<![0-9A-Za-z])(?:" + "|".join(short) + ")(?![0-9A-Za-z])")
    return re.compile("|".join(parts))


def _keys_of(obj: Any, found: Dict[str, None], pattern: "re.Pattern[str]", exact: Set[str], depth: int = 0) -> None:
    """The dict keys of ``obj`` that redaction changes, in the order met (iterative: ``obj`` may be deep)."""
    stack = [(obj, 0)]
    while stack:
        item, d = stack.pop()
        if d > MAX_DEPTH:
            continue
        if isinstance(item, dict):
            for k, v in item.items():
                if isinstance(k, str) and (k in exact or pattern.search(k)) and k not in found:
                    found[k] = None
                if isinstance(v, (dict, list, tuple)):
                    stack.append((v, d + 1))
        elif isinstance(item, (list, tuple)):
            stack.extend((v, d + 1) for v in item if isinstance(v, (dict, list, tuple)))


def redact(obj: Any, names: Iterable[Any], *, label: str = CELL_LABEL) -> Any:
    """``obj`` with every string that is, or contains, one of ``names`` replaced by ``label``; keys included. Pure: ``obj`` is not changed.

    Two keys that come to the same text are told apart deterministically (the later one, in the order of the tree, gets ``#<n>``), and the same
    rewritten text stands for the same original everywhere: a key and the string that refers to it (``graph``, ``order``) stay equal. A subtree
    nested deeper than :data:`MAX_DEPTH` is written as the label. Tuples come back as lists; a value that is not JSON is passed through."""
    names = [n for n in names if isinstance(n, str) and n]
    pattern = _pattern(names)
    if pattern is None:
        return obj
    exact = set(names)

    def text(s: str) -> str:
        return label if s in exact else pattern.sub(label, s)

    changed: Dict[str, None] = {}
    _keys_of(obj, changed, pattern, exact)
    rename: Dict[str, str] = {}
    if changed:
        kept: Set[str] = set()                                               # the keys that do not change: a changed key may not take their text
        stack = [obj]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                kept.update(k for k in item if isinstance(k, str) and k not in changed)
                stack.extend(v for v in item.values() if isinstance(v, (dict, list, tuple)))
            elif isinstance(item, (list, tuple)):
                stack.extend(v for v in item if isinstance(v, (dict, list, tuple)))
        used = set(kept)
        for k in changed:
            base = new = text(k)
            n = 1
            while new in used:
                n += 1
                new = f"{base}#{n}"
            used.add(new)
            rename[k] = new

    def one(s: str) -> str:
        return rename[s] if s in rename else text(s)

    def walk(v: Any, depth: int) -> Any:
        if isinstance(v, str):
            return one(v)
        if depth > MAX_DEPTH and isinstance(v, (dict, list, tuple)):
            return label
        if isinstance(v, dict):
            out: Dict[Any, Any] = {}
            for pos, (k, x) in enumerate(v.items()):
                nk = one(k) if isinstance(k, str) else k
                while nk in out:                                             # a non-string key or an unchanged one met the same text
                    nk = f"{nk}#{pos}"
                out[nk] = walk(x, depth + 1)
            return out
        if isinstance(v, (list, tuple)):
            return [walk(x, depth + 1) for x in v]
        return v

    return walk(obj, 0)


# ------------------------------------------------------------------------------------------------ the name set

def _leaves(value: Any, limit: int = 100_000) -> Iterator[str]:
    """Every string in ``value``, a dict's keys included (iterative; at most ``limit`` containers)."""
    stack, seen = [value], 0
    while stack and seen < limit:
        item = stack.pop()
        seen += 1
        if isinstance(item, str):
            yield item
        elif isinstance(item, dict):
            for k, v in item.items():
                if isinstance(k, str):
                    yield k
                stack.append(v)
        elif isinstance(item, (list, tuple)):
            stack.extend(item)


def _title(ref: Dict[str, Any]) -> str:
    """The title of a listed column, as ``getColumnDisplayName`` writes it."""
    key, column = ref.get("key"), ref.get("column")
    if ref.get("type") in ("obsm", "varm"):
        return f"{key}:{column}"
    if ref.get("type") in ("obsp", "varp", "layer"):
        return f"{key}: {column}" if column else f"{key}"
    return f"{key}"


def _on_listed_column(c: Dict[str, Any], known: Set[Any], titles: Set[Any]) -> bool:
    """Whether the page can only match the criterion to a listed column that is not the cell names (its ``origData``, its ``data`` and every
    listed column's title, as ``reference/rows.py`` finds the column)."""
    orig, data = c.get("origData"), c.get("data")
    if not all(isinstance(x, str) for x in (orig, data) if x is not None) or orig == "_index" or data in _INDEX_TITLES:
        return False
    if orig is not None and orig not in known:
        return False
    if data is not None and data not in titles and orig is None:
        return False
    return orig is not None or data is not None


def _criteria(group: Any, known: Set[Any], titles: Set[Any], out: Set[str], depth: int = 0) -> None:
    """The names a search-builder group holds: the values of each criterion that is not on a listed column other than the cell names."""
    if not isinstance(group, dict) or depth > MAX_DEPTH:
        out.update(_leaves(group))
        return
    members = group.get("criteria")
    if not isinstance(members, list):
        return
    for c in members:
        if not isinstance(c, dict):
            out.update(_leaves(c))
        elif isinstance(c.get("criteria"), list):
            _criteria(c, known, titles, out, depth + 1)
        elif not _on_listed_column(c, known, titles):
            out.update(_leaves({k: v for k, v in c.items() if k not in ("condition", "data", "origData", "type", "logic")}))


def _subset_names(subset: Any, index_names: Set[str], out: Set[str]) -> None:
    """The names a subset holds: the values of a condition on the cell names, and whatever is not of the type the server reads."""
    if not isinstance(subset, dict):
        out.update(_leaves(subset))
        return
    for key, value in subset.items():
        if key == "where":
            _where_names(value, index_names, out, 0)
        elif key == "balance":
            if value is not None and not isinstance(value, str):
                out.update(_leaves(value))
        elif key == "part":
            if not isinstance(value, (int, float)):
                out.update(_leaves(value))
        elif key not in ("n", "seed"):
            out.update(_leaves({key: value}))
        elif isinstance(value, (list, dict)):
            out.update(_leaves(value))


def _where_names(where: Any, index_names: Set[str], out: Set[str], depth: int) -> None:
    if not isinstance(where, list) or depth > MAX_DEPTH:
        out.update(_leaves(where))
        return
    for entry in where:
        if not isinstance(entry, dict):
            out.update(_leaves(entry))
        elif "any" in entry or "all" in entry:
            for logic, members in entry.items():
                if logic in ("any", "all"):
                    _where_names(members, index_names, out, depth + 1)
                else:
                    out.update(_leaves(members))
        elif not isinstance(entry.get("col"), str) or entry["col"] in index_names:     # an unhashable col (a list) is not a column either
            out.update(_leaves({k: v for k, v in entry.items() if k not in ("col", "op")}))


def cell_names(document: Any, index_name: Optional[str] = None) -> Set[str]:
    """The cell names ``document`` carries (see the module docstring for where it looks and what that cannot cover).

    ``index_name`` is the obs index's own name (``DatasetFacts.structure["obs"]["index"]``): a subset condition on it is one on ``_index``."""
    from annzarro.agent.check import panel_type_of
    from annzarro.agent.plotspec import elements as el
    from annzarro.agent.plotspec.build import _panels
    from annzarro.agent.schema import panel_schema
    out: Set[str] = set()
    if not isinstance(document, dict):
        return out
    schema = panel_schema()
    index_names = {"_index"} | ({index_name} if isinstance(index_name, str) and index_name else set())

    def walk(root: Any, entity: Optional[str], owner: Optional[Dict[str, Any]]) -> None:
        stack = [(root, owner, 0)]
        while stack:
            item, own, d = stack.pop()
            if d > MAX_DEPTH:
                out.update(_leaves(item))
                continue
            if isinstance(item, list):
                stack.extend((v, own, d + 1) for v in item)
            elif isinstance(item, dict):
                if isinstance(item.get("type"), str) and "column" in item and el._names_a_cell(schema, item, entity):
                    out.update(_leaves(item["column"]))
                for key, value in item.items():
                    if key in NAME_KEYS:
                        out.update(_leaves(value))
                    elif key == "searchBuilderConfig":
                        listed = [r for r in ((own or {}).get("columns") or []) if isinstance(r, dict)] if isinstance(own, dict) else []
                        listed = [r for r in listed if r.get("key") not in index_names]
                        _criteria(value, {el.column_key(r) for r in listed}, {_title(r) for r in listed} - set(_INDEX_TITLES), out)
                    elif key == "panelConfigs" and own is None and entity is None:
                        continue                                                 # read panel by panel, with the panel's entity
                    elif key == "subset" and own is None:
                        _subset_names(value, index_names, out)
                    elif isinstance(value, (dict, list)):
                        stack.append((value, own, d + 1))

    walk(document, None, None)
    try:
        configs, ids = _panels(document)
    except Exception:                                            # a document the builder cannot read still gets what the walk found
        configs, ids = {}, []
    for pid in ids:
        cfg = configs.get(pid)
        if isinstance(cfg, dict):
            entry = schema["panelTypes"].get(panel_type_of(pid)) or {}
            walk(cfg, entry.get("entity"), cfg)
    return {n for n in out if n}

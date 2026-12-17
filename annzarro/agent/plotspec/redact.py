"""The one place a cell's name, or text a user wrote, is kept out of an answer (Q65 (a): without Values a cell's name is a data value).

:func:`redact` is a pure function over any JSON-able tree: every string that is, or contains, one of the ``names`` is written as a label, dict
keys included. Where the names come from is the caller's business (``check.check_document``):

* a dataset whose cell names the check reads: the names themselves, value-based, whatever position of the answer they stand at; they are used
  only to redact, nothing is derived from them;
* a dataset whose names cannot be read: :func:`free_text`, every string of the document that is not vocabulary, a dataset structure name or a
  builder-generated id, each with its own label (``<free text N>``).

**Matching** (the same for both). A name matches as a whole string, and, when it is at least :data:`SUBSTRING_MIN` (4) characters long, also as
a substring of any string, keys included; a shorter name matches whole strings only (inside a longer string it would match half the text).
Substring matches are leftmost-longest. There is no regular expression of the names (three million of them do not compile): the scan tries, at each
position, each distinct name length present in the set, longest first, and looks the slice up in a ``dict``; the cost is the string's length times
the number of distinct lengths. The cleaned forms the answer writes of a name (``describe.label``: whitespace collapsed, control characters
gone, cut at a limit with an ellipsis) match as well. A label is atomic: a string that is one, or the part of a string that is one, is never
scanned, so the redaction of a redacted tree is the tree.
"""
import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Set, Union

__all__ = ["redact", "free_text", "CELL_LABEL", "FREE_LABEL", "SUBSTRING_MIN"]

CELL_LABEL = "<cell name>"
FREE_LABEL = "<free text {}>"
SUBSTRING_MIN = 4                                   # chosen: a name of at least this many characters is found inside any string
MAX_DEPTH = 300                                     # chosen: deeper than a document may nest (``setDepth``); below it a subtree is written as one label
CUTS = (30, 64, 100, 200, 300, 400)                 # chosen: the cut lengths the code writes a string at (``describe.LABEL_CHARS``, ``answer.TEXT_CHARS``, the findings' 30 and 200...)
PREFIX = 32                                         # chosen: a free text longer than this is also found by its first PREFIX characters (a cut copy starts with them)
_LABEL_RE = re.compile(r"(<cell name>|<free text \d+>)")
_SHORT_OK = 3                                       # chosen: a string of at most this many digits, punctuation or spaces is not free text (``5``, ``#f``)
_HEX = re.compile(r"#[0-9A-Fa-f]{3,8}")


def _forms(name: str) -> Iterable[str]:
    """``name`` and the forms ``describe.label`` writes of it (a name that is already one line of at most LABEL_CHARS has no other)."""
    yield name
    joined = re.sub(r"\s+", "_", name.strip())                            # the form an element id writes a name with spaces in
    for form in (name.replace("~", "~0").replace("/", "~1"), joined):      # and the form a finding's JSON pointer writes it in
        if form != name:
            yield form
    pointer = joined.replace("~", "~0").replace("/", "~1")
    if pointer not in (name, joined):
        yield pointer
    if not (name.isprintable() and name == name.strip() and "  " not in name and len(name) <= 100):
        from annzarro.agent.describe import label
        for limit in (10 ** 6, 100):
            cleaned = label(name, limit)
            if cleaned and cleaned != name:
                yield cleaned


def _table(names: Union[Iterable[Any], Mapping[str, str]], label: str) -> Dict[str, str]:
    given = names.items() if isinstance(names, Mapping) else ((n, label) for n in names)
    table: Dict[str, str] = {}
    for n, lab in given:
        if isinstance(n, str) and n and not _LABEL_RE.fullmatch(n):
            for form in _forms(n):
                table.setdefault(form, lab)
    return table


def redact(obj: Any, names: Union[Iterable[Any], Mapping[str, str]], *, label: str = CELL_LABEL) -> Any:
    """``obj`` with every string that is, or contains, one of ``names`` replaced; keys included. Pure: ``obj`` is not changed.

    ``names`` is an iterable of strings (each is written as ``label``) or a mapping ``name -> label``. Matching: see the module docstring.
    Two keys that come to the same text are told apart deterministically (the later one, in the order of the tree, gets ``#<n>``), and the same
    original is the same text everywhere: a key and the string that refers to it (``graph``, ``order``) stay equal. A subtree nested deeper than
    :data:`MAX_DEPTH` is written as the label. Tuples come back as lists; a value that is not JSON is passed through."""
    table = _table(names, label)
    if not table:
        return obj
    lengths = sorted({len(n) for n in table if len(n) >= SUBSTRING_MIN}, reverse=True)
    cache: Dict[str, str] = {}

    def text(s: str) -> str:
        if s in cache:
            return cache[s]
        if s in table:
            out = table[s]
        elif _LABEL_RE.fullmatch(s) or not lengths or len(s) < SUBSTRING_MIN:
            out = s
        else:
            parts: List[str] = []
            for piece in _LABEL_RE.split(s):
                if _LABEL_RE.fullmatch(piece):
                    parts.append(piece)
                    continue
                i, start, n = 0, 0, len(piece)
                while i < n:
                    for size in lengths:
                        if i + size <= n and piece[i:i + size] in table:
                            parts.append(piece[start:i])
                            parts.append(table[piece[i:i + size]])
                            i += size
                            start = i
                            break
                    else:
                        i += 1
                parts.append(piece[start:])
            out = "".join(parts)
        cache[s] = out
        return out

    keys: Dict[str, None] = {}                                                    # every string key of the tree, in the order met
    stack = [(obj, 0)]
    while stack:
        item, d = stack.pop()
        if d > MAX_DEPTH:
            continue
        if isinstance(item, dict):
            for k, v in item.items():
                if isinstance(k, str):
                    keys.setdefault(k, None)
                if isinstance(v, (dict, list, tuple)):
                    stack.append((v, d + 1))
        elif isinstance(item, (list, tuple)):
            stack.extend((v, d + 1) for v in item if isinstance(v, (dict, list, tuple)))
    rename: Dict[str, str] = {}
    changed = [k for k in keys if text(k) != k]
    if changed:
        used = {k for k in keys if k not in set(changed)}                         # a changed key may not take the text of one that stays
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
                while nk in out:                                                  # a non-string key or an unchanged one met the same text
                    nk = f"{nk}#{pos}"
                out[nk] = walk(x, depth + 1)
            return out
        if isinstance(v, (list, tuple)):
            return [walk(x, depth + 1) for x in v]
        return v

    return walk(obj, 0)


# ------------------------------------------------------------------------------------------------ free text

_VOCAB: Optional[Set[str]] = None


def _vocabulary() -> Set[str]:
    """Every dict key and every string value of at most 64 characters of the panel schema (panel types, keys, enum values, codes)."""
    global _VOCAB
    if _VOCAB is None:
        from annzarro.agent.schema import panel_schema
        out: Set[str] = set()
        stack = [panel_schema()]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                out.update(k for k in item if isinstance(k, str))
                stack.extend(item.values())
            elif isinstance(item, (list, tuple)):
                stack.extend(item)
            elif isinstance(item, str) and len(item) <= 64:
                out.add(item)
        _VOCAB = out
    return _VOCAB


def _structure_names(facts: Any) -> Set[str]:
    """Every string under a key ``name`` or ``index`` of the dataset's structure (columns, slot items, layers)."""
    out: Set[str] = set()
    stack = [getattr(facts, "structure", None)]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            for k, v in item.items():
                if k in ("name", "index") and isinstance(v, str):
                    out.add(v)
                else:
                    stack.append(v)
        elif isinstance(item, list):
            stack.extend(item)
    return out


def free_text(document: Any, facts: Any = None) -> Dict[str, str]:
    """``string -> "<free text N>"`` for every string of ``document`` (keys and values, any depth) that is not allowed to stand in an answer: not
    schema vocabulary, not a dataset structure name (``facts.structure``), not a builder-generated panel id (a panel type, then ``-`` or ``_`` and
    digits only), not a hex colour, not a string of at most three digits, punctuation or spaces. N is the order of first appearance. A free text
    longer than :data:`PREFIX` characters also maps its first PREFIX characters and the cleaned forms, which a cut copy starts with."""
    from annzarro.agent.describe import label as clean_label
    vocab = _vocabulary()
    allowed = vocab | (_structure_names(facts) if facts is not None else set())
    types = sorted(_panel_types(), key=len, reverse=True)
    generated = re.compile(r"(?:%s)(?:[-_][0-9]+)?" % "|".join(re.escape(t) for t in types)) if types else None
    found: Dict[str, str] = {}

    def add(s: str) -> None:
        if s not in found and s not in allowed:
            if len(s) <= _SHORT_OK and not any(c.isalpha() for c in s):
                return
            if _HEX.fullmatch(s) or (generated is not None and generated.fullmatch(s)):
                return
            found[s] = FREE_LABEL.format(len(found) + 1)

    order: List[str] = []
    stack = [(document, 0)]
    while stack:
        item, d = stack.pop()
        if d > MAX_DEPTH:
            continue
        if isinstance(item, dict):
            children = []
            for k, v in item.items():
                if isinstance(k, str):
                    order.append(k)
                children.append(v)
            stack.extend((v, d + 1) for v in reversed(children))
        elif isinstance(item, (list, tuple)):
            stack.extend((v, d + 1) for v in reversed(item))
        elif isinstance(item, str):
            order.append(item)
    for s in order:
        add(s)
    for s, lab in list(found.items()):
        cuts = {f for n in CUTS if len(s) >= n for f in (clean_label(s, n), clean_label(s, n)[:-1], s[:n - 1])}      # a copy cut at a length the code uses
        for form in {clean_label(s, 10 ** 6), clean_label(s), s[:PREFIX], clean_label(s[:PREFIX])} | cuts:
            if form and form != s and form not in allowed:
                found.setdefault(form, lab)
    return found


def _panel_types() -> List[str]:
    from annzarro.agent.schema import panel_schema
    return [t for t in panel_schema()["panelTypes"] if isinstance(t, str)]

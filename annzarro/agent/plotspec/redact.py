"""The one place a cell's name, or text a user wrote, is kept out of an answer (Q65 (a): without Values a cell's name is a data value).

:func:`redact` is a pure function over any JSON-able tree: every string that is, or contains, one of the ``names`` is written as a label, dict
keys included. Where the names come from is the caller's business (``check.check_document``, and only for a set the dataset STORES, a
``dataset:<name>`` or the default set; a document the caller passes in is text the caller wrote, so no name is read for it and nothing in it is
redacted by name: echoing it tells the caller nothing, and redacting it would answer whether a guess is a cell name, a membership oracle):

* a dataset whose cell names the check reads: :func:`stored_table`. The table is built from the STORED document's own strings, keys and values at
  any depth, the set's name and its source: a string that is a name, or (for a name of :data:`SUBSTRING_MIN` characters or more) holds one, puts
  that name, its cleaned, pointer and underscore forms and the forms the code cuts it at into the table, and so does every string typed to FIND
  cells (a ``searchText``, the values of a table's ``criteria``, and the values of a ``where`` condition on the cell names, at any any/all depth;
  a short list fixed by the ruling, not a growing one). The table holds the names the document uses, a small set: no table of all the names is
  built, the names only answer "is this string one?". "Input side" means the table is read off the document before anything is cleaned or cut;
  the check itself still runs on the real document (a substring-redacted copy would change what it says of a column key that holds a name) and
  :func:`redact` then runs over the answer with that small table, which also finds the same text in what the code derives (a pointer, a
  joined list, a value cut at a length the code writes: a text that ends in ``…`` loses a trailing part of a name of :data:`MIN_PREFIX`
  characters or more);
* a dataset whose names cannot be read: :func:`free_text`, every string of the document that is not vocabulary, a dataset structure name (the
  cell annotation columns, the slots and the gene names the store lists) or a builder-generated id, each with its own label (``<free text N>``).

**The answer's own words stay.** :func:`redact` never rewrites the structure of the answer: a string that is one of its words (:func:`is_protected`: the
schema vocabulary, the finding levels and codes, the keys of the check's and the specification's answers, the status words, a rule id) is kept,
as key and as value. A cell named like one of them is shown as that word: it is the answer's own word, not the cell's data.

**Matching** (the same for both). A name matches as a whole string, and, when it is at least :data:`SUBSTRING_MIN` (4) characters long, also as
a substring of any string, keys included; a shorter name matches whole strings only (inside a longer string it would match half the text).
Substring matches are leftmost-longest. There is no regular expression of the names (three million of them do not compile): the scan tries, at each
position, each distinct name length present in the set, longest first, and looks the slice up in a ``dict``; the cost is the string's length times
the number of distinct lengths; for a set of more than :data:`PREFIX_INDEX_LENGTHS` lengths the lengths are tried only where the next four
characters start a name (:class:`LengthIndex`): the same matches, at a cost that does not grow with the lengths. The cleaned forms the answer
writes of a name (``describe.label``: whitespace collapsed, control characters gone, cut at a limit with an ellipsis) match as well. A label is atomic: a string that is one, or the part of a string that is one, is never
scanned, so the redaction of a redacted tree is the tree.
"""
import re
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Set, Union

__all__ = ["redact", "free_text", "stored_table", "is_protected", "CELL_LABEL", "FREE_LABEL", "SUBSTRING_MIN", "MIN_PREFIX"]

CELL_LABEL = "<cell name>"
FREE_LABEL = "<free text {}>"
SUBSTRING_MIN = 4                                   # chosen: a name of at least this many characters is found inside any string
MAX_DEPTH = 300                                     # chosen: deeper than a document may nest (``setDepth``); below it a subtree is written as one label
CUTS = (30, 40, 64, 100, 200, 300, 400)                # chosen: the cut lengths the code writes a string at (``describe.LABEL_CHARS``, ``answer.TEXT_CHARS``, the findings' 30 and 200...)
MIN_PREFIX = 8                                      # chosen: a text that ends in ``…`` loses its trailing part when that part (this long or longer) starts a matched name
PREFIX_MAX = 400                                    # the longest cut the code writes (``CUTS``): a trailing part of a name is never longer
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
        from annzarro.agent.describe import escaped, label
        for limit in (10 ** 6, 100):
            for cleaned in (label(name, limit), escaped(name, limit)):                 # one line, or with its control characters written as \\uXXXX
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


def _heads(table: Mapping[str, str]) -> Dict[str, List[Any]]:
    """The keys of ``table`` of more than :data:`MIN_PREFIX` characters (cut to :data:`PREFIX_MAX`) by their first MIN_PREFIX characters, each with
    its label; a key that starts another one of its bucket adds nothing and is left out."""
    heads: Dict[str, List[Any]] = {}
    for key in sorted((k for k in table if len(k) > MIN_PREFIX), key=len, reverse=True):
        head = key[:PREFIX_MAX]
        bucket = heads.setdefault(head[:MIN_PREFIX], [])
        if not any(h.startswith(head) for h, _ in bucket):
            bucket.append((head, table[key]))
    return heads


def _trim_cut(s: str, heads: Mapping[str, List[Any]]) -> str:
    """``s`` (a text that ends in ``…``) without the trailing part of a name: the longest tail of at least MIN_PREFIX characters that starts one of
    the ``heads`` is written as that name's label."""
    body = s[:-1]
    for i in range(max(0, len(body) - PREFIX_MAX), len(body) - MIN_PREFIX + 1):
        bucket = heads.get(body[i:i + MIN_PREFIX])
        if bucket:
            tail = body[i:]
            for head, lab in bucket:
                if head.startswith(tail):
                    return body[:i] + lab
    return s


PREFIX_KEY = SUBSTRING_MIN                          # a name's key in the prefix index: its first SUBSTRING_MIN characters
PREFIX_INDEX_LENGTHS = 64                           # chosen (measured: 60 lengths cost 0.6 s cold at 3,000,000 names without the index, 1.6 s with it; 300 lengths 7 s without, 0.9 s with): past this many distinct lengths the scan first asks whether the next characters start a name


class LengthIndex:
    """What a scan of strings for ``names`` needs of the set: the distinct lengths of its names of at least :data:`SUBSTRING_MIN` characters (longest
    first) and, when there are more than :data:`PREFIX_INDEX_LENGTHS` of them, ``heads``: the first :data:`PREFIX_KEY` characters of every name.
    At a position of the scanned string the scan then tries the lengths only if the next four characters are the head of some name (a name that
    starts there has its head there): the same matches as trying every length at every position, at a cost that does not grow with the number
    of distinct lengths except at the positions that start a head. Built in two C-speed passes over the set (about a second for 3,000,000
    names); memory: one string for each distinct head."""

    __slots__ = ("lengths", "heads")

    def __init__(self, names: Iterable[str]) -> None:
        self.lengths: List[int] = sorted((n for n in set(map(len, names)) if n >= SUBSTRING_MIN), reverse=True)
        self.heads: Optional[Set[str]] = {n[:PREFIX_KEY] for n in names} if len(self.lengths) > PREFIX_INDEX_LENGTHS else None

    def at(self, s: str, i: int) -> Iterable[int]:
        """The lengths a name that starts at ``i`` of ``s`` may have, longest first."""
        if self.heads is None or s[i:i + PREFIX_KEY] in self.heads:
            return self.lengths
        return ()


def scan(s: str, names: Any, index: LengthIndex) -> Iterable[Any]:
    """``(start, end)`` of each leftmost-longest match of a name of ``names`` of at least :data:`SUBSTRING_MIN` characters in ``s``, in order,
    not overlapping."""
    i, n = 0, len(s)
    while i < n:
        for size in index.at(s, i):
            if i + size <= n and s[i:i + size] in names:
                yield i, i + size
                i += size
                break
        else:
            i += 1


def redactor(names: Union[Iterable[Any], Mapping[str, str]], *, label: str = CELL_LABEL,
             protect: Optional[Callable[[str], bool]] = None) -> Callable[[Any], Any]:
    """:func:`redact` with ``names`` read once: the table, the distinct lengths and the heads of the cut names are built here, and the function
    returned (``obj -> redacted obj``) only walks the tree it is given. One per call of a tool; it may be applied to any number of trees.
    The function also remembers what it wrote for each string (the table is fixed, so a string is always written the same)."""
    table = _table(names, label)
    if not table:
        return lambda obj: obj
    index = LengthIndex(table)
    heads = _heads(table)
    cache: Dict[str, str] = {}

    def text(s: str) -> str:
        if s in cache:
            return cache[s]
        out = _text(s)
        if heads and out.endswith("…") and out not in table:
            out = _trim_cut(out, heads)
        cache[s] = out
        return out

    def _text(s: str) -> str:
        if protect is not None and protect(s):
            return s
        if s in table:
            out = table[s]
        elif _LABEL_RE.fullmatch(s) or not index.lengths or len(s) < SUBSTRING_MIN:
            out = s
        else:
            parts: List[str] = []
            for piece in _LABEL_RE.split(s):
                if _LABEL_RE.fullmatch(piece):
                    parts.append(piece)
                    continue
                start = 0
                for i, j in scan(piece, table, index):
                    parts.append(piece[start:i])
                    parts.append(table[piece[i:j]])
                    start = j
                parts.append(piece[start:])
            out = "".join(parts)
        return out

    def run(obj: Any) -> Any:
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

    return run


def redact(obj: Any, names: Union[Iterable[Any], Mapping[str, str]], *, label: str = CELL_LABEL,
           protect: Optional[Callable[[str], bool]] = None) -> Any:
    """``obj`` with every string that is, or contains, one of ``names`` replaced; keys included. Pure: ``obj`` is not changed.

    ``names`` is an iterable of strings (each is written as ``label``) or a mapping ``name -> label``. Matching: see the module docstring.
    Two keys that come to the same text are told apart deterministically (the later one, in the order of the tree, gets ``#<n>``), and the same
    original is the same text everywhere: a key and the string that refers to it (``graph``, ``order``) stay equal. A subtree nested deeper than
    :data:`MAX_DEPTH` is written as the label. Tuples come back as lists; a value that is not JSON is passed through.

    ``protect`` (a predicate on a string, :func:`is_protected` for an answer) names the strings that are never rewritten as a whole, key or value:
    the answer's own words. A text that ends in ``…`` and ends in the first :data:`MIN_PREFIX` characters or more of a name loses that part."""
    return redactor(names, label=label, protect=protect)(obj)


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


def free_text(document: Any, facts: Any = None, extra_allowed: Iterable[str] = ()) -> Dict[str, str]:
    """``string -> "<free text N>"`` for every string of ``document`` (keys and values, any depth) that is not allowed to stand in an answer: not
    schema vocabulary, not a dataset structure name (``facts.structure``), not a builder-generated panel id (a panel type, then ``-`` or ``_`` and
    digits only), not a hex colour, not a string of at most three digits, punctuation or spaces. N is the order of first appearance. A free text
    longer than :data:`PREFIX` characters also maps its first PREFIX characters and the cleaned forms, which a cut copy starts with.
    ``extra_allowed``: more strings that are dataset structure (the gene names a store lists, Q15)."""
    vocab = _vocabulary()
    allowed = vocab | (_structure_names(facts) if facts is not None else set()) | set(extra_allowed)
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
        for form in cut_forms(s):
            if form not in allowed:
                found.setdefault(form, lab)
    return found


def cut_forms(s: str) -> Set[str]:
    """The texts the code may write ``s`` as other than ``s``: cleaned (``describe.label``), cut at a length it uses (:data:`CUTS`), and its first
    :data:`PREFIX` characters (a cut copy starts with them)."""
    from annzarro.agent.describe import label as clean_label
    cuts = {f for n in CUTS if len(s) >= n for f in (clean_label(s, n), clean_label(s, n)[:-1], s[:n - 1])}      # a copy cut at a length the code uses
    return {f for f in {clean_label(s, 10 ** 6), clean_label(s), s[:PREFIX], clean_label(s[:PREFIX])} | cuts if f and f != s}


def _panel_types() -> List[str]:
    from annzarro.agent.schema import panel_schema
    return [t for t in panel_schema()["panelTypes"] if isinstance(t, str)]


# ------------------------------------------------------------------------------------------------ the answer's own words

#: Words of the answers that no single place of the code lists: the keys of the check's and of the specification's answers and of their parts,
#: and the values of a status, a reason or a kind. The finding codes and the levels are read off the code (:func:`_answer_words`); the schema's
#: vocabulary is :func:`_vocabulary`. ``test_redact_structure`` builds answers and fails when one holds a word that none of the three has.
ANSWER_WORDS = frozenset({
    # the check's answer
    "ok", "strict", "counts", "set", "name", "source", "tiers", "findings", "dataset", "panels", "render",
    "level", "code", "panel", "path", "message", "hint", "allowed", "allowed_truncated", "value", "suggest", "count",
    # the specification's answer
    "spec", "version", "annzarro", "document_sha256", "view", "nodes", "rules", "graph", "order", "cycles", "numbers", "status", "why",
    "truncated", "left_out", "errors_total", "n_obs", "n_var",
    # the elements (``build._node``): their fields, and the words of a status
    "panel", "aspect", "inputs", "steps", "source", "slot", "axis", "not_captured", "decided_at_open", "elements", "focus", "cell", "channel",
    "blocked", "cyclic", "not_allowed", "not_applied",
    # the codes that no table lists (``test_every_code_the_code_writes_is_protected`` finds them by their source)
    "loop", "not_specified", "subset_not_applied", "not_a_set", "reference_unreadable", "subset_ignored_in_add", "subset_value_dropped", "answer_truncated", "errors_not_listed",
})
_RULE_ID = re.compile(r"[a-z_.]+@\d+")
_WORDS: Optional[frozenset] = None


def _answer_words() -> frozenset:
    """Everything the code itself writes as a word of an answer: the schema vocabulary, :data:`ANSWER_WORDS`, the finding levels, the codes of
    the finding table (``check.FINDING_ROWS`` and ``check.OTHER_FINDINGS``) and the rule registry's own words."""
    global _WORDS
    if _WORDS is None:
        from annzarro.agent import check
        words = set(_vocabulary()) | set(ANSWER_WORDS) | set(check.LEVELS) | set(check.OTHER_FINDINGS)
        for row in check.FINDING_ROWS:
            words.update(row.codes)
        from annzarro.agent import facts
        stack = [facts.rules()]                                      # the rule registry the answer's ``rules`` copies: its keys and short strings
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                words.update(k for k in item if isinstance(k, str))
                stack.extend(item.values())
            elif isinstance(item, (list, tuple)):
                stack.extend(item)
            elif isinstance(item, str) and len(item) <= 200:
                words.add(item)
        _WORDS = frozenset(words)
    return _WORDS


def is_protected(s: str) -> bool:
    """Whether ``s`` is a word of the answer (it is never rewritten, key or value): the schema vocabulary, a finding level or code, a key of an
    answer, a status word, or a rule id (``table.filter@1``)."""
    return s in _answer_words() or bool(_RULE_ID.fullmatch(s))


# ------------------------------------------------------------------------------------------------ the names a stored document holds

_NAME_INDEX: Optional[Any] = None


def name_index(names: Any) -> LengthIndex:
    """The :class:`LengthIndex` of ``names``, built once for a set the names cache holds (``names_cache.index``, kept with the set) or, for any
    other set, once for the last one asked (one slot, keyed on the object and its length: the same set is asked again by every call)."""
    global _NAME_INDEX
    from annzarro.agent import names_cache
    kept = names_cache.index(names)
    if kept is not None:
        return kept
    held = _NAME_INDEX
    if held is not None and held[0] is names and held[1] == len(names):
        return held[2]
    index = LengthIndex(names)
    _NAME_INDEX = (names, len(names), index)
    return index


def document_strings(document: Any, extra: Iterable[str] = ()) -> List[str]:
    """Every string of ``document``, keys and values at any depth (iterative, to :data:`MAX_DEPTH`), then ``extra``; each once."""
    seen: Dict[str, None] = {}
    stack = [(document, 0)]
    while stack:
        item, d = stack.pop()
        if d > MAX_DEPTH:
            continue
        if isinstance(item, str):
            seen.setdefault(item, None)
        elif isinstance(item, dict):
            for k, v in item.items():
                if isinstance(k, str):
                    seen.setdefault(k, None)
                stack.append((v, d + 1))
        elif isinstance(item, (list, tuple)):
            stack.extend((v, d + 1) for v in item)
    for e in extra:
        if isinstance(e, str):
            seen.setdefault(e, None)
    return list(seen)


def find_names(strings: Iterable[str], names: Any) -> Set[str]:
    """The ``names`` that ``strings`` hold: a string that is one, or (a name of :data:`SUBSTRING_MIN` characters or more) leftmost-longest inside one.
    Cost: the strings' lengths (times the number of distinct lengths of the names when there are few, see :class:`LengthIndex`)."""
    index = name_index(names)
    hits: Set[str] = set()
    for s in strings:
        if s in names:
            hits.add(s)
        elif len(s) >= SUBSTRING_MIN and index.lengths and not _LABEL_RE.fullmatch(s):
            hits.update(s[i:j] for i, j in scan(s, names, index))
    return hits


_CRITERION_KEYS = ("condition", "data", "origData", "type", "logic")      # what a table criterion says besides the text it tests (kept: it names columns)


def typed_to_find(document: Any, index_names: Iterable[str] = ("_index",)) -> Set[str]:
    """The text a user typed to FIND cells (a short list, fixed by the ruling): every string at a ``searchText``; every string of a table criterion
    but its own fields (the values of ``criteria``, nested any depth); every string of a ``where`` condition (``value``, ``values``, ``searchText``...,
    any key but ``col`` and ``op``) whose ``col`` is one of ``index_names`` (``_index``, or the index's own name), at any any/all depth."""
    index = set(index_names)
    found: Set[str] = set()

    def strings(value: Any, skip: Iterable[str] = ()) -> None:
        stack = [(value, 0)]
        while stack:
            item, d = stack.pop()
            if d > MAX_DEPTH:
                continue
            if isinstance(item, str):
                found.add(item)
            elif isinstance(item, dict):
                stack.extend((v, d + 1) for k, v in item.items() if k not in skip)
            elif isinstance(item, (list, tuple)):
                stack.extend((v, d + 1) for v in item)

    def where(items: Any, depth: int) -> None:
        stack = [(items, depth)]
        while stack:
            group, d = stack.pop()
            if d > MAX_DEPTH or not isinstance(group, list):
                continue
            for c in group:
                if not isinstance(c, dict):
                    continue
                grouped = [c[k] for k in ("any", "all") if isinstance(c.get(k), list)]
                if grouped:
                    stack.extend((g, d + 1) for g in grouped)
                elif isinstance(c.get("col"), str) and c["col"] in index:
                    strings(c, skip=("col", "op"))

    stack = [(document, 0)]
    while stack:
        item, d = stack.pop()
        if d > MAX_DEPTH:
            continue
        if isinstance(item, dict):
            for k, v in item.items():
                if k == "searchText":
                    strings(v)
                elif k == "criteria" and isinstance(v, list):
                    for c in v:
                        if isinstance(c, dict):
                            strings(c, skip=_CRITERION_KEYS + ("criteria",))
                            stack.append((c, d + 1))                     # its own ``criteria``, nested
                elif k == "where":
                    where(v, d + 1)
                    stack.append((v, d + 1))
                else:
                    stack.append((v, d + 1))
        elif isinstance(item, (list, tuple)):
            stack.extend((v, d + 1) for v in item)
    return found


def stored_table(document: Any, names: Any, *, index_names: Iterable[str] = ("_index",), extra: Iterable[str] = ()) -> Dict[str, str]:
    """``name -> "<cell name>"`` for what a STORED document holds of the ``names``: the names its strings are or hold, and the text typed to find
    cells (:func:`typed_to_find`), each with the forms the code cuts it at. ``extra``: strings that stand beside the document (not the set's name and
    source). A word of the answer is never a name here (a cell named ``error`` is the answer's own word)."""
    strings = document_strings(document, extra)
    hits = find_names(strings, names) | typed_to_find(document, index_names)
    table: Dict[str, str] = {}
    for hit in hits:
        if hit and not is_protected(hit):
            table[hit] = CELL_LABEL
            for form in cut_forms(hit) | {"-".join(hit.split("-")[:-1])}:       # the last: the panel type a tile id encodes (``check.panel_type_of``)
                if form and not is_protected(form):
                    table.setdefault(form, CELL_LABEL)
    return table

"""The one place a cell's name, or text a user wrote, is kept out of an answer (Q65 (a): without Values a cell's name is a data value).

:func:`redact` is a pure function over any JSON-able tree: every string that is, or contains, one of the ``names`` is written as a label, dict
keys included. Where the names come from is the caller's business (``check.check_document``, and only for a set the dataset STORES, a
``dataset:<name>`` or the default set; a document the caller passes in is text the caller wrote, so no name is read for it and nothing in it is
redacted by name: echoing it tells the caller nothing, and redacting it would answer whether a guess is a cell name, a membership oracle):

* a dataset whose cell names the check reads: :func:`stored_table`. The table is built from the STORED document's own strings, keys and values at
  any depth: a string that is a name, or (for a name of :data:`SUBSTRING_MIN` characters or more) holds one, puts that name, its pointer and
  underscore forms and the panel type a tile id encodes into the table. The text typed to FIND cells (a ``searchText``, what a table's filter holds
  besides its words and columns, and the values of a ``where`` condition on the cell names, at any any/all depth: :func:`typed_to_find`, a short list
  fixed by the ruling) is written as a label wherever a string is exactly that text (``exact``). The table holds the names the document uses, a small set: no
  table of all the names is built, the names only answer "is this string one?".
* **The input side comes first.** The check and the plot specification redact each string of the stored document (the function ``redactor`` returns)
  BEFORE they clean it, cut it, join it with others or JSON-encode it, so a name is never cut in the middle, escaped into another text or left
  as a short prefix: there is no guessing of the forms a cut gives. Where server paths are cut (``describe.without_paths``) that comes before the names. Keys and the validation still see the real document. :func:`redact` then runs
  over the answer as a second line, for what the code derives (a pointer, an id), and never over the fields the code writes by position
  (``answer.keeping_structure``);
* a dataset whose names cannot be read: :func:`free_text`, every string of the document that is not vocabulary, a dataset structure name (the
  cell annotation columns, the slots and the gene names the store lists) or a builder-generated id, each with its own label (``<free text N>``).

**The answer's own words stay.** :func:`redact` never rewrites the structure of the answer: a string that is one of its words (:func:`is_protected`: the
schema vocabulary, the finding levels and codes, the keys of the check's and the specification's answers, the status words, a rule id the registry lists) is kept,
as key and as value. A cell named like one of them is shown as that word: it is the answer's own word, not the cell's data.

**Matching** (the same for both). A name matches as a whole string, and, when it is at least :data:`SUBSTRING_MIN` (4) characters long, also as
a substring of any string, keys included; a shorter name matches whole strings only (inside a longer string it would match half the text).
Substring matches are leftmost-longest. There is no regular expression of the names (three million of them do not compile): the scan tries, at each
position, each distinct name length present in the set, longest first, and looks the slice up in a ``dict``; the cost is the string's length times
the number of distinct lengths; for a set of more than :data:`PREFIX_INDEX_LENGTHS` lengths the lengths are tried only where the next four
characters start a name (:class:`LengthIndex`, a fixed 16 MB filter): the same matches, at a cost that does not grow with the lengths. The cleaned forms the answer
writes of a name (``describe.label``: whitespace collapsed, control characters gone) match as well. A label is atomic: a string that is one, or the part of a string that is one, is never
scanned, so the redaction of a redacted tree is the tree.
"""
import html
import itertools
import json
import operator
import re
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Set, Union
from urllib.parse import quote, unquote

import numpy as np

__all__ = ["redact", "free_text", "stored_table", "is_protected", "structure_names", "CELL_LABEL", "FREE_LABEL", "SUBSTRING_MIN"]

CELL_LABEL = "<cell name>"
FREE_LABEL = "<free text {}>"
SUBSTRING_MIN = 4                                   # chosen: a name of at least this many characters is found inside any string
MAX_DEPTH = 300                                     # chosen: deeper than a document may nest (``setDepth``); below it a subtree is written as one label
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
        from annzarro.agent.describe import escaped, plain_label
        for limit in (10 ** 6, 100):
            for cleaned in (plain_label(name, limit), escaped(name, limit)):                 # one line, or with its control characters written as \\uXXXX
                if cleaned and cleaned != name:
                    yield cleaned


def _spelled(name: str) -> Set[str]:
    """``name`` as the page writes it inside other text: in a formula's brackets, in a column's key, and quoted for JSON, HTML, a plot or an address."""
    from annzarro.agent.plotspec.elements import key_text
    out = {name, name.replace("]", "]]")}
    out |= {key_text(n) for n in out}
    return out | {html.escape(name), html.escape(name).replace("&#x27;", "&#39;"), name.replace("&", "&amp;").replace("<", "&lt;").replace("%{", "%\u200b{"),
                  json.dumps(name)[1:-1], json.dumps(name, ensure_ascii=False)[1:-1], quote(name, safe="!~*'()")}


READ_BACK_ROUNDS = 4                                # chosen: the page writes at most two spellings over each other (a formula's brackets in a column's key)
_KEY_CODE = re.compile("\u241e([0-9a-f]{1,6})\u241e")
_JSON_CODE = re.compile(r'\\(?:u([0-9a-fA-F]{4})|(["\\/bfnrt]))')
_JSON_MARKS = {"b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}


def _one_spelling_less(t: str) -> Iterable[str]:
    """``t`` with one of its spellings read: a key's codes, an address, HTML or a plot's text, JSON, brackets doubled any number of times."""
    if "\u241e" in t:
        yield _KEY_CODE.sub(lambda m: chr(min(int(m[1], 16), 0x10FFFF)), t)
    if "%" in t:
        yield from {unquote(t), unquote(t.replace("+", " "))}             # an address may write a space as ``+``
    if "&" in t or "%\u200b{" in t:
        yield html.unescape(t).replace("%\u200b{", "%{")
    if "\\" in t:
        read = _JSON_CODE.sub(lambda m: chr(int(m[1], 16)) if m[1] else _JSON_MARKS.get(m[2], m[2]), t)
        yield read.encode("utf-16", "surrogatepass").decode("utf-16", "replace")      # two halves of a sign are one
    while "]]" in t:
        t = t.replace("]]", "]")
        yield t


def _read_back(s: str) -> Optional[Set[str]]:
    """What ``s`` says once its spellings are read, also where one is written over another (a ``_`` and a ``+`` are read as a space too, as a key and an address write one);
    None for a text that is still not plain after :data:`READ_BACK_ROUNDS` rounds: nobody knows what it says, so it is withheld whole."""
    seen, new = {s}, {s}
    for _ in range(READ_BACK_ROUNDS):
        new = {r for t in new for r in _one_spelling_less(t)} - seen
        if not new:
            break
        seen |= new
    else:
        if any(r not in seen for t in new for r in _one_spelling_less(t)):
            return None
    seen |= {t.replace("+", " ") for t in seen}
    return (seen | {t.replace("_", " ") for t in seen}) - {s}


def _table(names: Union[Iterable[Any], Mapping[str, str]], label: str) -> Dict[str, str]:
    given = names.items() if isinstance(names, Mapping) else ((n, label) for n in names)
    table: Dict[str, str] = {}
    for n, lab in given:
        if isinstance(n, str) and n and not _LABEL_RE.fullmatch(n):
            for form in itertools.chain(_forms(n), sorted(_spelled(n))):
                table.setdefault(form, lab)
    return table


PREFIX_KEY = SUBSTRING_MIN                          # a name's key in the prefix index: its first SUBSTRING_MIN characters
PREFIX_INDEX_LENGTHS = 64                           # chosen (measured: 60 lengths cost 0.6 s cold at 3,000,000 names without the index, 1.6 s with it; 300 lengths 7 s without, 0.9 s with): past this many distinct lengths the scan first asks whether the next characters start a name


HEAD_BITS = 24                                      # chosen: 2**24 bytes (16 MB) for the head filter, whatever the number of heads (measured: 2.7 million distinct heads as a set were 245 MB)
_HEAD_MASK = (1 << HEAD_BITS) - 1
HEAD_BLOCK = 1 << 18                                # chosen: names hashed together while the filter is built (a block's hashes are 2 MB)


class LengthIndex:
    """What a scan of strings for ``names`` needs of the set: the distinct lengths of its names of at least :data:`SUBSTRING_MIN` characters (longest
    first) and, when there are more than :data:`PREFIX_INDEX_LENGTHS` of them, ``heads``: a fixed filter (a ``bytearray`` of :data:`HEAD_BITS` bits'
    worth of slots, 16 MB) marked at ``hash(head) & mask`` for the first :data:`PREFIX_KEY` characters of every name.
    At a position of the scanned string the scan then tries the lengths only if the filter has the next four characters marked (a name that
    starts there has its head marked): a collision only makes the scan try the lengths where no name starts, so the matches are the same as trying
    every length at every position, at a cost that does not grow with the number of distinct lengths except at the positions that start a head.
    Built in two passes over the set that make no collection of the heads (about a second for 3,000,000 names); the memory is the filter's, not
    one string for each distinct head."""

    __slots__ = ("lengths", "heads", "shared")

    def __init__(self, names: Iterable[str]) -> None:
        self.shared = hasattr(names, "all_lengths")                          # a ``name_set.NameSet``: it has the lengths and the filter already (always built)
        if self.shared:
            self.lengths, self.heads = names.lengths, names.heads
            return
        self.lengths: List[int] = sorted((n for n in set(map(len, names)) if n >= SUBSTRING_MIN), reverse=True)
        self.heads: Optional[bytearray] = None
        if len(self.lengths) > PREFIX_INDEX_LENGTHS:
            heads = self.heads = bytearray(1 << HEAD_BITS)
            marks = np.frombuffer(heads, dtype=np.uint8)                       # the same memory: the filter is marked a block of names at a time, in C
            head = operator.itemgetter(slice(0, PREFIX_KEY))
            source = iter(names)
            while True:
                block = np.fromiter(map(hash, map(head, itertools.islice(source, HEAD_BLOCK))), dtype=np.int64)
                if not block.size:
                    break
                marks[block & _HEAD_MASK] = 1

    def at(self, s: str, i: int) -> Iterable[int]:
        """The lengths a name that starts at ``i`` of ``s`` may have, longest first."""
        if self.heads is None or self.heads[hash(s[i:i + PREFIX_KEY]) & _HEAD_MASK]:
            return self.lengths
        return ()

    def nbytes(self) -> int:
        """The memory the index holds (the lengths and the filter)."""
        if self.shared:
            return 200                                                       # the set holds them and counts them
        return (len(self.heads) if self.heads is not None else 0) + 8 * len(self.lengths) + 200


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
             protect: Optional[Callable[[str], bool]] = None, exact: Iterable[str] = ()) -> Callable[[Any], Any]:
    """:func:`redact` with ``names`` read once: the table and the distinct lengths of its names are built here, and the function returned
    (``obj -> redacted obj``) only walks the tree it is given. One per call of a tool; it may be applied to any number of trees. The function
    also remembers what it wrote for each string (the table is fixed, so a string is always written the same).

    ``exact``: strings that are written as ``label`` only when a string, or a part of a JSON pointer, is, as a whole, one of them (never found inside
    another string).
    The function applies to any JSON-able value, so it is also the input side's: the check and the plot specification write each string of the
    stored document through it (a string, or a container of strings, keys included) BEFORE they clean, cut or join it. The server paths go from a
    string before its names are looked for (``describe.without_paths``): a name replaced inside a folder's name would hide the path."""
    from annzarro.agent.describe import cut_paths
    table = _table(names, label)
    whole = {form: label for n in exact if isinstance(n, str) and n and not _LABEL_RE.fullmatch(n) for form in _forms(n)}
    if not table and not whole:
        return cut_paths
    index = LengthIndex(table)
    cache: Dict[str, str] = {}

    def text(s: str) -> str:
        if s in cache:
            return cache[s]
        out = _text(s)
        if not (s in table or s in whole or _LABEL_RE.fullmatch(out) or (protect is not None and protect(out))):
            out = still_said(out) or out
        cache[s] = out
        return out

    def still_said(s: str) -> Optional[str]:
        """The label for a text that says a name in a spelling the table does not hold: it is written whole, for nobody knows where the name ends."""
        pieces = _LABEL_RE.split(s)
        for piece in pieces:
            back = _read_back(piece) if not _LABEL_RE.fullmatch(piece) else ()
            if back is None:
                return label
            for t in back:
                if len(pieces) == 1 and t in table:
                    return table[t]
                for i, j in scan(t, table, index):
                    return table[t[i:j]]
        return None

    def _text(s: str) -> str:
        s = cut_paths(s)
        if protect is not None and protect(s):
            return s
        if s in table:
            out = table[s]
        elif s in whole:
            out = whole[s]
        elif s.startswith("/") and any(part in whole for part in s.split("/")):                # a finding's pointer: a key on the way is one of them
            out = _text("/".join(whole.get(part, part) for part in s.split("/")))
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

    run.entries = {**whole, **table}                                                   # every string it finds, with what it writes for it
    return run


def redact(obj: Any, names: Union[Iterable[Any], Mapping[str, str]], *, label: str = CELL_LABEL,
           protect: Optional[Callable[[str], bool]] = None) -> Any:
    """``obj`` with every string that is, or contains, one of ``names`` replaced; keys included. Pure: ``obj`` is not changed.

    ``names`` is an iterable of strings (each is written as ``label``) or a mapping ``name -> label``. Matching: see the module docstring.
    Two keys that come to the same text are told apart deterministically (the later one, in the order of the tree, gets ``#<n>``), and the same
    original is the same text everywhere: a key and the string that refers to it (``graph``, ``order``) stay equal. A subtree nested deeper than
    :data:`MAX_DEPTH` is written as the label. Tuples come back as lists; a value that is not JSON is passed through.

    ``protect`` (a predicate on a string, :func:`is_protected` for an answer) names the strings that are never rewritten as a whole, key or value:
    the answer's own words."""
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


def structure_names(facts: Any) -> Set[str]:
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
    digits only), not a hex colour, not a string of at most three digits, punctuation or spaces. N is the order of first appearance.
    ``extra_allowed``: more strings that are dataset structure (the gene names a store lists, Q15)."""
    vocab = _vocabulary()
    allowed = vocab | (structure_names(facts) if facts is not None else set()) | set(extra_allowed)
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
    return found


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
    "panel", "aspect", "inputs", "steps", "source", "slot", "axis", "not_captured", "decided_at_open", "elements", "focus", "cell", "channel", "keeps",
    "blocked", "cyclic", "not_allowed", "not_applied",
    # the codes that no table lists (``test_every_code_the_code_writes_is_protected`` finds them by their source)
    "loop", "not_specified", "subset_not_applied", "not_a_set", "reference_unreadable", "subset_ignored_in_add", "answer_truncated", "errors_not_listed",
    "path_left", "path_left_out", "no_layer_named",
})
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
        words.update(f"{rid}@{info.get('version')}" for rid, info in facts.rules().items() if isinstance(info, dict))      # the ids the answer's ``rules`` lists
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
    answer, a status word, or an id the rule registry lists (``table.filter@3``; a string that only looks like one is not protected)."""
    return s in _answer_words()


# ------------------------------------------------------------------------------------------------ the names a stored document holds

_NAME_INDEX = None                                  # no longer a slot: an index of a set the names cache does not hold is built for the call and freed with it


def name_index(names: Any) -> LengthIndex:
    """The :class:`LengthIndex` of ``names``: the one the names cache keeps with a set it holds (``names_cache.index``, built once), or, for any
    other set (a store read each time, or a set larger than the cache's budget), a new one that the caller frees with the call: nothing is kept."""
    from annzarro.agent import names_cache
    kept = names_cache.index(names)
    return kept if kept is not None else LengthIndex(names)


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


#: The settings of a table panel that hold no text typed to find rows (one whose schema kind is a number or a yes/no holds typed text when it holds a
#: text). A setting that is not here counts as typed, its name too: a new one is withheld until it is listed (``test_redact_stored.py`` holds this
#: list to the schema). ``methods`` is left out: its words are the schema's, and any other is not known.
_TABLE_KEYS = frozenset((
    "id", "title", "controlsVisible", "isSelectionTile", "closedSelection", "columns", "currentEntries", "filteredCells", "filteredGenes", "filterFolded", "fixedHeader",
    "pageLength", "responsive", "scoreOptions", "searchBuilderEnabled", "searchCaseInsensitive", "searchRegex", "searchSmart"))
#: The words a table's filter is written with, each at its own field; ``data`` and ``origData`` hold the name of a column.
_FILTER_FIELDS = ("condition", "data", "origData", "type", "logic", "criteria", "value")
_COLUMN_TYPES = ("string", "html", "date", "num", "num-fmt", "html-num", "html-num-fmt", "az-num", "az-text")


def _tables() -> Dict[str, Dict[str, Any]]:
    """The panel types that have a filter, with their settings, from the panel schema."""
    from annzarro.agent.schema import panel_schema
    return {t: p["keys"] for t, p in panel_schema()["panelTypes"].items() if "searchBuilderConfig" in p.get("keys", {})}


def _columns_named(document: Any, structure: Iterable[str]) -> Set[str]:
    """What a condition may call a column: the keys and titles of the columns the document lists, the titles of its panels, and the dataset's own names."""
    from annzarro.agent.plotspec.elements import INDEX_KEY, INDEX_TITLES, column_key, column_title
    known = {INDEX_KEY, *INDEX_TITLES}
    for name in structure:
        known.update((name, column_key({"type": "obs", "key": name}), column_key({"type": "var", "key": name})))
    stack = [(document, 0)]
    while stack:
        item, d = stack.pop()
        if d > MAX_DEPTH:
            continue
        if isinstance(item, dict):
            if isinstance(item.get("id"), str) and isinstance(item.get("title"), str):
                known.add(item["title"])
            for ref in item["columns"] if isinstance(item.get("columns"), list) else ():
                if isinstance(ref, dict):
                    known.update(t for t in (column_key(ref), column_title(ref), ref.get("label")) if isinstance(t, str))
            stack.extend((v, d + 1) for v in item.values())
        elif isinstance(item, (list, tuple)):
            stack.extend((v, d + 1) for v in item)
    return known


def typed_to_find(document: Any, index_names: Iterable[str] = ("_index",), structure: Iterable[str] = ()) -> Set[str]:
    """The text a user typed to FIND cells (a short list, fixed by the ruling), keys and values: everything at a ``searchText``; everything in a
    table's filter, whatever its shape, but the words it is written with and the columns it names (``structure``: the dataset's own names);
    everything at a setting of a table panel that :data:`_TABLE_KEYS` does not know, and a text where a listed setting is a number or a yes/no; every
    string of a ``where`` condition (any key but ``col`` and ``op``) whose ``col`` is one of ``index_names`` (``_index``, or the index's own name), at
    any any/all depth."""
    from annzarro.agent.plotspec.reference.rows import CONDITIONS
    index = set(index_names)
    found: Set[str] = set()
    tables = _tables()
    columns = _columns_named(document, structure)
    words = {"condition": {c for family in CONDITIONS.values() for c in family}, "type": set(_COLUMN_TYPES), "logic": {"AND", "OR"}, "data": columns, "origData": columns}

    def strings(value: Any, skip: Iterable[str] = (), keys: bool = True, fields: Mapping[str, Set[str]] = {}) -> None:
        stack = [(value, 0)]
        while stack:
            item, d = stack.pop()
            if d > MAX_DEPTH:
                continue
            if isinstance(item, str):
                found.add(item)
            elif isinstance(item, dict):
                if keys:
                    found.update(k for k in item if isinstance(k, str) and not (fields and k in _FILTER_FIELDS))
                stack.extend((v, d + 1) for k, v in item.items() if k not in skip and not (isinstance(v, str) and v in fields.get(k, ())))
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
                    strings(c, skip=("col", "op"), keys=False)

    def table_of(name: Any) -> Optional[Dict[str, Any]]:
        return next((keys for t, keys in tables.items() if isinstance(name, str) and name.casefold().startswith(t)), None)

    def settings(config: Dict[str, Any], schema: Dict[str, Any]) -> None:
        for k, v in config.items():
            if k in ("searchText", "searchBuilderConfig"):
                continue                                                     # met wherever they stand, below
            if k not in _TABLE_KEYS:
                strings({k: v})
            elif schema.get(k, {}).get("kind") in ("boolean", "number"):
                strings(v)

    stack = [(document, None, 0)]                                            # a value, the key it stands at, its depth
    while stack:
        item, at, d = stack.pop()
        if d > MAX_DEPTH:
            continue
        if isinstance(item, dict):
            wraps = isinstance(item.get("config"), dict)                     # before 0.4, and in a list of panels: {type, config}
            schema = table_of(at) or table_of(item.get("id")) or (table_of(item.get("type")) if wraps else None)
            if schema is not None and wraps:
                settings({k: v for k, v in item.items() if k not in ("type", "config")}, schema)
                settings(item["config"], schema)
            elif schema is not None:
                settings(item, schema)
            for k, v in item.items():
                if k == "searchText":
                    strings(v)
                elif k == "searchBuilderConfig":
                    strings(v, fields=words)
                elif k == "criteria":
                    strings({k: v}, fields=words)
                else:
                    if k == "where":
                        where(v, d + 1)
                    stack.append((v, k if at != "sessionStyles" else None, d + 1))        # a style stands at the name of its panel type
        elif isinstance(item, (list, tuple)):
            stack.extend((v, None, d + 1) for v in item)
    return found


def stored_table(document: Any, names: Any, *, extra: Iterable[str] = (), structure: Any = frozenset()) -> Dict[str, str]:
    """``name -> "<cell name>"`` for the ``names`` a STORED document holds: the strings of its keys and values that are, or hold, one. ``extra``:
    strings that stand beside the document. A word of the answer is never a name here (a cell named ``error`` is the answer's own word). The text
    typed to find cells (:func:`typed_to_find`) is not a name of the set and is not in this table: it is written where it stands, whole.
    ``structure``: the names the dataset lists itself (columns, layers: :func:`structure_names`). A cell named like one is shown in clear in every
    place, as a word of the answer is: rewritten in some places and not in others it would tell which is which."""
    strings = document_strings(document, extra)
    hits = find_names(strings, names)
    read = {s: _read_back(s) for s in strings if s not in structure and not is_protected(s)}
    table: Dict[str, str] = {s: CELL_LABEL for s, back in read.items() if back is None}
    columns = {t for c in structure for t in (c, *(_read_back(c) or ()))}
    for hit in find_names({t for back in read.values() for t in back or ()}, names):
        # a column that reads like a cell's name, or holds what does, stays: the name is left out where only a spelling says it
        if hit not in columns and not (len(hit) >= SUBSTRING_MIN and any(hit in c for c in columns)):
            hits.add(hit)
    for hit in hits:
        if hit and not is_protected(hit) and hit not in structure:
            table[hit] = CELL_LABEL
            form = "-".join(hit.split("-")[:-1])                                   # the panel type a tile id encodes (``check.panel_type_of``)
            if form and not is_protected(form) and form not in structure:
                table.setdefault(form, CELL_LABEL)
    return table

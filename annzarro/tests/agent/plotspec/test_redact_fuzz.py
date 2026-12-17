"""Without Values no cell name and no free text stands in an answer, wherever a document writes it (a seeded fuzz).

A document is generated at random (panels, a subset with any/all chains, table criteria, data references, junk at unknown keys), then a generic
planter writes strings at positions drawn uniformly over EVERY string slot of the generated tree (each string value and each dict key), and also
inserts into random containers, wraps a leaf in a one-key object or a list, embeds a string inside a longer one, and renames keys. No position
list stands anywhere in this file: what the redactor protects is not what a test author thought of.

Every document is written into the store as the dataset's own set first (``store.store_set``) and asked for as ``dataset:<name>``: since ruling
J4b-r2 only a stored set is redacted, by name or as free text. A document the caller passes is returned as written and no name is read for it
(``test_a_document_the_caller_passes_is_returned_as_written``).

* ``test_names_under_the_cap``: the dataset's cell names are read (``DatasetFacts.names("cells")``, patched to a set of mixed length with odd
  characters). A planted name of ``CONTAINED_MIN`` characters or more must not stand as a substring of any string or key of the answer, one
  shorter must not stand as a whole string or key, and no ``PREFIX_LEN``-character prefix of a planted name of ``PREFIX_FROM`` or more stands
  anywhere (a name cut at a length the code writes), in ``plot_spec(values=False)`` and in ``check_panel_set(values=False).as_dict()``.
* ``test_names_forced_none``: ``names("cells")`` is None (patched to None, or ``NAMES_CAP`` forced to 0), and planted free text (tokens and
  sentences, by construction no vocabulary of the schema nor a name of the dataset) must not survive anywhere; the answer carries exactly one
  ``free_text_withheld`` note.
* ``test_very_deep_any_all_chains``: any/all chains 1,500 to 3,000 deep in ``subset.where``: nothing raises (a RecursionError counts), the answer
  is bounded and holds no planted string.
* ``test_the_harness_sees_a_leak_when_the_redactor_is_the_identity`` and ``..._when_the_fallback_withholds_nothing``: controls that the leak
  detectors (of the names, and of the free text alone) do detect.

Every case is within a few hundred kilobytes (the wide lists are bounded by ``BUDGET``). The failure message names the seed and the case; rerun one
with ``dump_case``. Synthetic data only.
"""
import json
import logging
import random

import pytest

from annzarro.agent import check as check_module
from annzarro.headless.errors import InputError
from annzarro.agent.plotspec import answer as answer_module
from annzarro.agent.plotspec import redact as redact_module
from annzarro.agent.plotspec.redact import is_protected
from annzarro.agent.plotspec.answer import MAX_ANSWER_BYTES, plot_spec
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module

SEED = 20261217                         # chosen: the day after the earlier fuzzes' seed (20261216); one seed for every test of this file
CASES = 300                             # chosen: cases of each of the two main tests (each stores its set first: about 0.7 s a case; the first 300 of the earlier 500)
DEEP_CASES = 24                         # chosen: at least 20 chains of the very deep kind
DEEP_RANGE = (1500, 3000)               # chosen: from the depth where the check's walk raised RecursionError to twice the nesting a page may hold
PREFIX_LEN, PREFIX_FROM = 12, 20        # chosen: no 12-character prefix of a planted name of 20 characters or more may stand anywhere (a cut copy starts with one)
CONTAINED_MIN = 4                       # the rule under test (redact.py): a name this long or longer is found inside any string
BUDGET = 2500                           # chosen: strings in one document's wide lists stop growing past this (keeps a case within a few hundred KB)
CELL_LABEL = "<cell name>"
WITHHELD = "free_text_withheld"
ODD = ["\t", "\n", " ", '"', "\\", "'", "é", "世", "/", "<", "{", "%", "#"]
LETTERS = "ZQXJWK7319-_"


# ------------------------------------------------------------------------------------------------ names and free text

def make_names(rng, n=400):
    """Cell names of mixed length: 1 to 3 characters, 4 to 40, odd characters among them; none that is a word of the answer (those are kept: ``is_protected``)."""
    names = set()
    while len(names) < n:
        length = rng.choice([1, 2, 3, 3, 4, 4, 5, 8, 16, 30, 40])
        chars = [rng.choice(LETTERS) for _ in range(length)]
        chars[0] = rng.choice("ZQXJWK")                                  # an upper-case letter first: never a word of the schema
        if length > 1 and rng.random() < 0.3:
            chars[rng.randrange(1, length)] = rng.choice(ODD)       # never the first character: a name of one is a letter
        name = "".join(chars)
        if name.strip() and not is_protected(name):                      # a name equal to a word of the answer (``Z``, a label of the schema) is shown as that word
            names.add(name)
    return sorted(names)


def make_token(rng, counter):
    """Free text with no schema word in it: a token of 8 to 20 characters, or a sentence with spaces."""
    base = f"zq7kw3-{counter}"
    if rng.random() < 0.6:
        pad = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(max(0, rng.randrange(8, 21) - len(base))))
        return base + pad
    return f"{base} sample {''.join(rng.choice('xyz') for _ in range(5))} was run twice, then stored; see note {counter}"


# ------------------------------------------------------------------------------------------------ the generated document

class Gen:
    """A random panel-set document with no planted string: every name it holds is neutral (``group_a``)."""

    def __init__(self, rng):
        self.rng, self.size = rng, 0

    def cut(self, sizes):
        return self.rng.choice(sizes if self.size < BUDGET else sizes[:2])

    def junk(self, depth=0):
        r = self.rng.random()
        if depth > 3 or r < 0.3:
            self.size += 1
            return self.rng.choice([None, True, 3, 2.5, "", "text", "group_a", "a longer plain string"])
        if r < 0.65:
            return [self.junk(depth + 1) for _ in range(self.rng.choice([0, 1, 3, 8]))]
        return {self.rng.choice(["kq", "extra", "note", f"k{i}"]) + str(i): self.junk(depth + 1) for i in range(self.rng.choice([0, 1, 4]))}

    def condition(self):
        col = self.rng.choice(["_index", "cell_id", "population", "measure", 7, None, ["_index"], {"c": 1}])
        out = {"col": col, "op": self.rng.choice(["in", "contains", "=", "startswith", "bogus"])}
        out[self.rng.choice(["values", "value", "other"])] = [f"group_{self.rng.choice('abc')}" for _ in range(self.cut([1, 3, 40, 300]))]
        self.size += len(out)
        return out

    def group(self, depth=0):
        members = []
        for _ in range(self.rng.choice([0, 1, 2, 5, 20] if depth < 2 else [1, 2])):
            if depth < self.rng.choice([2, 6, 60]) and self.rng.random() < 0.4:
                members.append({self.rng.choice(["any", "all", "any", "all", "or"]): self.group(depth + 1)})
            else:
                members.append(self.condition())
        if self.rng.random() < 0.1:
            members.append(self.junk())
        return members

    def subset(self):
        subset = {}
        if self.rng.random() < 0.9:
            subset["where"] = self.group() if self.rng.random() < 0.9 else self.junk()
        if self.rng.random() < 0.6:
            subset["n"] = self.rng.choice([100, 3000, 3000.5, 1e9, 10 ** 30, True, "3000", None])
        if self.rng.random() < 0.5:
            subset["seed"] = self.rng.choice([1, 1.5, "x", None])
        if self.rng.random() < 0.3:
            subset["balance"] = self.rng.choice(["population", None, 3, ["group_a"]])
        if self.rng.random() < 0.3:
            subset["part"] = self.rng.choice([0.5, 2, "half", ["group_a"]])
        if self.rng.random() < 0.3:
            subset["extra"] = self.junk()
        return subset if self.rng.random() < 0.95 else self.junk()

    def criterion(self, depth=0):
        if depth < self.rng.choice([1, 3, 20]) and self.rng.random() < 0.3:
            return {"logic": self.rng.choice(["AND", "OR"]), "criteria": [self.criterion(depth + 1) for _ in range(self.rng.choice([0, 1, 3, 20]))]}
        data, orig = self.rng.choice([("Cell ID", "_index"), ("Cell ID", None), (None, "_index"), ("population", "obs_population_main"), ("population", None),
                                      ("nothing listed", "obs_nothing_main"), (7, 8), ("Cell ID", ["_index"])])
        self.size += 5
        return {"condition": self.rng.choice(["=", "contains", "starts"]), "data": data, "origData": orig, "type": "string",
                self.rng.choice(["value", "values"]): [f"group_{self.rng.choice('abc')}" for _ in range(self.cut([1, 2, 30]))]}

    def table(self, gene):
        out = {"id": "gene-table-a" if gene else "cell-table-a"}
        if self.rng.random() < 0.7:
            out["columns"] = [{"type": "obs", "key": self.rng.choice(["population", "measure"])} for _ in range(self.rng.choice([0, 2, 20]))]
        if self.rng.random() < 0.8:
            out["searchBuilderConfig"] = {"logic": "AND", "criteria": [self.criterion() for _ in range(self.rng.choice([1, 1, 4, 100]))]}
        for key in ("searchText", "currentEntries", "closedSelection", "focusedCell", "subsettedCells"):
            if self.rng.random() < 0.6:
                out[key] = self.rng.choice(["group_a", ["group_a", "group_b"], self.junk()])
        return out

    def ref(self, gene):
        slot = {"type": self.rng.choice(["obsp", "layer", "obs", "obsm", "varp", "gene"]), "key": self.rng.choice(["L", "counts", "population"])}
        if self.rng.random() < 0.9:
            slot["column"] = self.rng.choice(["group_a", "gene_01", "0", self.junk()])
        return slot

    def plot(self, pid):
        gene = pid.startswith("gene")
        out = {"id": pid, **case_module.umap()}
        for key, p in (("color", 0.8), ("x", 0.3)):
            if self.rng.random() < p:
                out[key] = self.ref(gene)
        if self.rng.random() < 0.3:
            out["title"] = self.rng.choice(["t", "t" * 7000])
        if self.rng.random() < 0.4:
            out["focusedCell"] = self.rng.choice(["group_a", self.junk()])
        if self.rng.random() < 0.3:
            out[self.rng.choice(["extra", "notes"])] = self.junk()
        return out

    def document(self):
        configs = {}
        for pid in self.rng.sample(["cell-plot-a", "cell-plot-b", "gene-plot-a", "cell-table-a", "gene-table-a"], self.rng.randrange(1, 5)):
            configs[pid] = self.table(pid.startswith("gene")) if "table" in pid else self.plot(pid)
        doc = case_module.panel_set(self.rng.choice(["s", "s" * 3000]), configs, subset=self.subset() if self.rng.random() < 0.85 else None)
        if self.rng.random() < 0.3:
            doc["view"]["layout"]["controlState"] = {self.rng.choice(["subsettedCells", "focusedCell", "searchText", "other"]): self.junk()}
        if self.rng.random() < 0.3:
            doc[self.rng.choice(["notes", "meta", "extra"])] = self.junk()
        return doc


# ------------------------------------------------------------------------------------------------ the generic planter

def string_slots(tree):
    """Every string of ``tree`` as ``(container, key_or_index, 'val' | 'key')``, and every container (iterative: ``tree`` may be 3,000 deep)."""
    slots, containers, stack = [], [], [tree]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            containers.append(item)
            for k, v in item.items():
                if isinstance(k, str):
                    slots.append((item, k, "key"))
                if isinstance(v, str):
                    slots.append((item, k, "val"))
                elif isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(item, list):
            containers.append(item)
            for i, v in enumerate(item):
                if isinstance(v, str):
                    slots.append((item, i, "val"))
                elif isinstance(v, (dict, list)):
                    stack.append(v)
    return slots, containers


def _rekey(container, old, new):
    items = list(container.items())
    container.clear()
    for k, v in items:
        container[new if k == old else k] = v


def plant(rng, tree, strings):
    """Write ``strings`` into ``tree`` (changed in place), each at a position drawn uniformly over the string slots (values and keys) of the tree
    as it stood before planting, or into a random container. Returns the strings that were written (each one, whole, somewhere in the tree)."""
    slots, containers = string_slots(tree)
    written = []
    for s in strings:
        done = False
        for _ in range(8):
            r = rng.random()
            if r < 0.15 and containers:                                                         # an insertion into a random container
                c = rng.choice(containers)
                if isinstance(c, dict) and s not in c:
                    c[s if rng.random() < 0.5 else f"{s}"] = s if rng.random() < 0.7 else [s]
                    done = True
                elif isinstance(c, list):
                    c.insert(rng.randrange(len(c) + 1), s if rng.random() < 0.7 else {"x": s})
                    done = True
            elif slots:
                c, k, kind = rng.choice(slots)
                if kind == "key":
                    if isinstance(c, dict) and k in c and s not in c:
                        if rng.random() < 0.8:
                            _rekey(c, k, s)
                        else:                                                                    # a key that stays, and the string a key beside it
                            c[s] = c[k] if isinstance(c[k], (str, int, float, bool, type(None))) else [c[k]]
                        done = True
                else:
                    if isinstance(c, dict) and k not in c or isinstance(c, list) and not 0 <= k < len(c) or not isinstance(c[k], str):
                        continue
                    old, op = c[k], rng.random()
                    if op < 0.4:
                        c[k] = s
                    elif op < 0.55:
                        c[k] = f"{rng.choice(['', 'pre ', 'x/', '(', 'a:'])}{s}{rng.choice(['', ' post', '/y', ')', ' and ' + old[:20]])}"
                    elif op < 0.7:
                        c[k] = {s: old}
                    elif op < 0.8:
                        c[k] = {old[:12] or "k": s}
                    elif op < 0.9:
                        c[k] = [s, old]
                    else:
                        c[k] = {"any": [{"col": "_index", "op": "in", "values": [s]}]}
                    done = True
            if done:
                break
        if done:
            written.append(s)
    return written


# ------------------------------------------------------------------------------------------------ what an answer holds

def strings_of(answer):
    """Every string and every key of ``answer`` (iterative)."""
    out, stack = [], [answer]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            out.append(item)
        elif isinstance(item, dict):
            for k, v in item.items():
                if isinstance(k, str):
                    out.append(k)
                stack.append(v)
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
    return out


def count_notes(answer, code):
    n, stack = 0, [answer]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            n += item.get("code") == code
            stack.extend(v for v in item.values() if isinstance(v, (dict, list)))
        elif isinstance(item, list):
            stack.extend(v for v in item if isinstance(v, (dict, list)))
    return n


def leaks(names, answer):
    """The strings of ``names`` that stand in ``answer``: one of ``CONTAINED_MIN`` characters or more inside any string, key or the serialised
    text (raw and JSON-escaped), a shorter one as a whole string or key, and the first ``PREFIX_LEN`` characters of one of ``PREFIX_FROM`` or more."""
    held = strings_of(answer)
    text = json.dumps(answer, ensure_ascii=False)
    joined = "\x00".join(held)
    whole = set(held)
    found = []
    for n in set(names):
        if len(n) >= CONTAINED_MIN:
            if n in joined or n in text or json.dumps(n, ensure_ascii=False)[1:-1] in text:
                found.append(n)
            elif len(n) >= PREFIX_FROM and (n[:PREFIX_LEN] in joined or json.dumps(n[:PREFIX_LEN], ensure_ascii=False)[1:-1] in text):
                found.append(n)                                  # a cut copy: the name's first characters stand without the rest
        elif n in whole:
            found.append(n)
    return found


def bounded(answer):
    return answer_module._size(answer) <= MAX_ANSWER_BYTES and len(json.dumps(answer, ensure_ascii=False).encode()) <= MAX_ANSWER_BYTES * 2


# ------------------------------------------------------------------------------------------------ the runs

@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("redactfuzz") / "plot.zarr")


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


def _patch_names(monkeypatch, cells):
    """``DatasetFacts.names("cells")`` answers ``cells`` (a set, or None for an axis that is not read); genes are read as ever."""
    original = check_module.DatasetFacts.names

    def names(self, entity):
        if entity == "cells":
            if cells is None:
                self.skipped_names.add("cells")
            return None if cells is None else set(cells)
        return original(self, entity)
    monkeypatch.setattr(check_module.DatasetFacts, "names", names)


def _answers(store, document, numbers):
    """The answers for ``document`` stored in the dataset (raises ``InputError`` when the store refuses to hold it)."""
    try:
        ref = store_module.store_set(store, document)
    except Exception as error:                                    # a set the store refuses (too large, not a set): there is no answer to check
        raise InputError("the store holds no such set") from error
    return {"plot_spec": plot_spec(store, ref, numbers=numbers, values=False),
            "check": check_module.check_panel_set(store, ref, values=False).as_dict()}


def _document_and_strings(rng, pool):
    """A document, and ``pool``'s strings planted in it. Returns (document, written)."""
    document = Gen(rng).document()
    k = rng.choice([1, 2, 3, 5, 8, 15])
    written = plant(rng, document, [pool(rng) for _ in range(k)])
    return document, written


def name_failures(store, monkeypatch, cases, seed=SEED):
    """The failures of ``cases`` random documents with cell names planted (names under the cap)."""
    rng = random.Random(seed)
    names = make_names(rng)
    failures, planted, stored = [], 0, 0
    with monkeypatch.context() as m:
        _patch_names(m, names)
        for index in range(cases):
            where = f"seed {seed}, case {index}"
            document, written = _document_and_strings(rng, lambda r: r.choice(names))
            planted += bool(written)
            try:
                answers = _answers(store, document, rng.random() < 0.5)
            except InputError as error:                      # a planted string replaced the view: the set is refused, in words that hold none of the strings
                if leaks(written, str(error)):
                    failures.append(f"{where}: the refusal holds a planted string")
                continue
            except BaseException as error:                   # a RecursionError is a failure, not an escape of the test
                failures.append(f"{where}: {type(error).__name__}: {str(error)[:150]}")
                continue
            stored += 1
            for kind, answer in answers.items():
                try:
                    found, ok = leaks(written, answer), bounded(answer)
                except BaseException as error:
                    failures.append(f"{where}: {kind} cannot be read: {type(error).__name__}")
                    continue
                if found:
                    failures.append(f"{where}: {kind} holds {[f[:30] for f in sorted(found)[:2]]}")
                if not ok:
                    failures.append(f"{where}: {kind} over the bound")
    assert planted >= cases * 0.9, "too few cases planted a name: the test checks nothing"
    assert stored >= cases * 0.8, "too few documents were stored: the test checks nothing"
    return failures


def test_names_under_the_cap_no_planted_cell_name_stands_in_an_answer(store, monkeypatch):
    failures = name_failures(store, monkeypatch, CASES)
    assert failures == [], f"{len(failures)} failures, first: {failures[:5]}"


def free_text_failures(store, monkeypatch, cases, seed=SEED + 1):
    """The failures of ``cases`` random documents with free text planted (the cell names unreadable)."""
    rng = random.Random(seed)
    failures, counter, stored = [], 0, 0
    for index in range(cases):
        where = f"seed {seed}, case {index}"
        counter_box = [counter]

        def free_text(r):
            counter_box[0] += 1
            return make_token(r, counter_box[0])
        document, written = _document_and_strings(rng, free_text)
        counter = counter_box[0]
        with monkeypatch.context() as m:
            if index % 2:
                m.setattr(check_module, "NAMES_CAP", 0)                       # the axis is over the cap
            else:
                _patch_names(m, None)                                         # unreadable
            try:
                answers = _answers(store, document, rng.random() < 0.5)
            except InputError as error:
                if leaks(written, str(error)):
                    failures.append(f"{where}: the refusal holds a planted string")
                continue
            except BaseException as error:
                failures.append(f"{where}: {type(error).__name__}: {str(error)[:150]}")
                continue
        stored += 1
        for kind, answer in answers.items():
            try:
                found, ok, notes = leaks(written, answer), bounded(answer), count_notes(answer, WITHHELD)
            except BaseException as error:
                failures.append(f"{where}: {kind} cannot be read: {type(error).__name__}")
                continue
            if found:
                failures.append(f"{where}: {kind} holds {[f[:30] for f in sorted(found)[:2]]}")
            if not ok:
                failures.append(f"{where}: {kind} over the bound")
            if written and notes != 1:
                failures.append(f"{where}: {kind} has {notes} {WITHHELD} notes")
    assert stored >= cases * 0.8, "too few documents were stored: the test checks nothing"
    return failures


def test_names_forced_none_no_planted_free_text_stands_in_an_answer(store, monkeypatch):
    failures = free_text_failures(store, monkeypatch, CASES)
    assert failures == [], f"{len(failures)} failures, first: {failures[:5]}"


def test_a_document_the_caller_passes_is_returned_as_written(store, monkeypatch):
    """A dict document (the caller's own text) is not redacted whatever it holds, and no name is read for it: its answer equals the one given
    by a redactor that does nothing, no label stands in it and the planted names stand as written."""
    rng = random.Random(SEED + 3)
    names = make_names(rng)
    reads, planted = [], 0
    original = check_module.DatasetFacts.names
    monkeypatch.setattr(check_module.DatasetFacts, "names", lambda self, entity: reads.append(entity) or original(self, entity))
    for index in range(40):
        document, written = _document_and_strings(rng, lambda r: r.choice(names))
        planted += bool(written)
        try:
            got = {"plot_spec": plot_spec(store, document, numbers=False, values=False), "check": check_module.check_panel_set(store, document, values=False).as_dict()}
        except InputError:
            continue
        for kind, answer in got.items():
            text = json.dumps(answer, ensure_ascii=False)
            assert CELL_LABEL not in text and "<free text" not in text and WITHHELD not in text, f"case {index}: {kind} holds a label"
        with monkeypatch.context() as m:
            m.setattr(redact_module, "redact", lambda obj, names, **kw: obj)
            same = plot_spec(store, document, numbers=False, values=False)
        assert json.dumps(got["plot_spec"], sort_keys=True) == json.dumps(same, sort_keys=True), f"case {index}: a redactor that does nothing gives another answer"
    assert planted >= 36 and "cells" not in reads and "genes" not in reads, (planted, reads[:3])


def deep_where(rng, depth, leaf):
    node = [{"col": "_index", "op": "in", "values": [leaf]}]
    for _ in range(depth):
        node = [{rng.choice(["any", "all"]): node}]
    return node


STORED_DEPTH = (10, 24)                 # chosen: a stored set may nest 64 levels (``dataset_panel_sets.MAX_DEPTH``); a where chain costs two levels a step


def test_very_deep_any_all_chains(store, monkeypatch):
    """A chain 1,500 to 3,000 deep in ``subset.where`` is a document the caller passes (a dataset refuses to store one): nothing raises and the
    answer is bounded; it is not redacted (ruling J4b-r2). A chain at the deepest a stored set may nest is stored and redacted as any set: no
    planted string stands in its answer."""
    rng = random.Random(SEED + 2)
    names = make_names(rng)
    failures = []
    for index in range(DEEP_CASES):
        depth = rng.randint(*DEEP_RANGE)
        for mode in ("names", "none"):
            leaf = rng.choice(names) if mode == "names" else make_token(rng, index)
            document = case_module.panel_set("s", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap()}}, subset={"where": deep_where(rng, depth, leaf)})
            where = f"seed {SEED + 2}, case {index}, {mode}, depth {depth}"
            with monkeypatch.context() as m:
                _patch_names(m, names if mode == "names" else None)
                try:
                    answers = {"plot_spec": plot_spec(store, document, numbers=False, values=False),
                               "check": check_module.check_panel_set(store, document, values=False).as_dict()}
                except BaseException as error:
                    failures.append(f"{where}: {type(error).__name__}")
                    continue
            for kind, answer in answers.items():
                if not bounded(answer):
                    failures.append(f"{where}: {kind} over the bound")
            shallow = rng.randint(*STORED_DEPTH)
            document = case_module.panel_set("s", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap()}}, subset={"where": deep_where(rng, shallow, leaf)})
            where = f"seed {SEED + 2}, case {index}, {mode}, stored depth {shallow}"
            with monkeypatch.context() as m:
                _patch_names(m, names if mode == "names" else None)
                try:
                    answers = _answers(store, document, False)
                except BaseException as error:
                    failures.append(f"{where}: {type(error).__name__}")
                    continue
            for kind, answer in answers.items():
                if leaks([leaf], answer):
                    failures.append(f"{where}: {kind} holds the planted string")
                if not bounded(answer):
                    failures.append(f"{where}: {kind} over the bound")
    assert failures == [], f"{len(failures)} failures, first: {failures[:5]}"


def test_the_harness_sees_a_leak_when_the_redactor_is_the_identity(store, monkeypatch):
    """Control: with the redactor replaced by the identity the same run reports leaks in most cases (so a pass above means something)."""
    def identity(obj, names, **kw):
        return obj
    for module in (answer_module, redact_module, check_module):
        if hasattr(module, "redact"):
            monkeypatch.setattr(module, "redact", identity)
    monkeypatch.setattr(redact_module, "redactor", lambda names, **kw: (lambda obj: obj))      # the check builds one redactor for a call (``redact.redactor``)
    failures = name_failures(store, monkeypatch, 60)
    leaking = [f for f in failures if "holds" in f]
    assert len(leaking) >= 30, f"only {len(leaking)} leaks reported for 60 cases of two answers each: the detector is blind"


def dump_case(index, seed=SEED):
    """The document and the strings planted of case ``index`` of ``test_names_under_the_cap_...`` (it replays the generator)."""
    rng = random.Random(seed)
    names = make_names(rng)
    for _ in range(index + 1):
        document, written = _document_and_strings(rng, lambda r: r.choice(names))
        rng.random()
    return document, written


def test_the_harness_sees_a_leak_when_the_fallback_withholds_nothing(store, monkeypatch):
    """Control for the free-text detector alone: a fallback whose mapping is empty (nothing is withheld) is reported as leaking in most cases."""
    monkeypatch.setattr(redact_module, "free_text", lambda document, facts=None, extra_allowed=(): {})
    failures = free_text_failures(store, monkeypatch, 40)
    leaking = [f for f in failures if "holds" in f]
    assert len(leaking) >= 30, f"only {len(leaking)} leaks reported for 40 cases of two answers each: the fallback detector is blind"


CUT_CASES = 80                          # chosen: cases of the cut-name test and of its control


def cut_failures(store, monkeypatch, cases, seed=SEED + 4):
    """The failures of ``cases`` documents that put long cell names where the code cuts them: the values of a condition on a column (each cut at 30
    and the list at 100), a wrong-typed value (JSON cut at 100), the ``searchText`` of a table. Every name is 31 to 80 characters (chosen), so
    every one is cut somewhere; the detector is the prefix rule of ``leaks``."""
    rng = random.Random(seed)
    names = make_names(rng) + ["".join(rng.choice(LETTERS) for _ in range(rng.randrange(31, 81))) for _ in range(60)]
    names = [n if n[0] in "ZQXJWK" else "Z" + n for n in names]
    failures = []
    with monkeypatch.context() as m:
        _patch_names(m, names)
        for index in range(cases):
            where = f"seed {seed}, case {index}"
            document = Gen(rng).document()
            long = rng.sample([n for n in names if len(n) >= PREFIX_FROM + 11], rng.choice([1, 2, 6]))
            shape = rng.choice(["values", "wrong_typed", "search"])
            if shape == "values":
                document["view"]["subset"] = {"where": [{"col": "population", "op": "in", "values": long}]}
            elif shape == "wrong_typed":
                configs = document["view"]["layout"]["panelConfigs"]
                for config in configs.values():
                    config["title"] = ["x" * rng.randrange(40, 90) + " " + long[0]]
            else:
                document["view"]["layout"]["panelConfigs"]["cell-table-z"] = {"id": "cell-table-z", "searchText": "".join(long)}
            try:
                answers = _answers(store, document, False)
            except InputError:
                continue
            for kind, answer in answers.items():
                found = leaks(long, answer)
                if found:
                    failures.append(f"{where}: {kind} holds {[f[:30] for f in sorted(found)[:2]]}")
    return failures


def test_a_name_cut_at_a_length_the_code_writes_leaves_no_prefix(store, monkeypatch):
    failures = cut_failures(store, monkeypatch, CUT_CASES)
    assert failures == [], f"{len(failures)} failures, first: {failures[:5]}"


def blind_input_side(monkeypatch):
    """The mutation of the cut controls: the redactor still withholds every whole name (the output pass), but its input-side face (``.deep``, what
    the check and the specification write each value through BEFORE they clean and cut it) is the identity."""
    real = redact_module.redactor

    def redactor(*args, **kwargs):
        run = real(*args, **kwargs)

        def again(obj):
            return run(obj)
        again.text, again.deep = run.text, (lambda value: value)
        return again
    monkeypatch.setattr(redact_module, "redactor", redactor)


def test_the_harness_sees_a_cut_name_when_the_input_side_is_not_redacted(store, monkeypatch):
    """Control for the prefix detector alone: without the input-side redaction every whole name is still withheld, so a leak reported is a name
    cut at a length the code writes (a ``PREFIX_LEN``-character prefix of a planted name). Replaces
    test_the_harness_sees_a_cut_name_when_the_trailing_part_and_the_cut_forms_are_not_withheld (the guessing of cut forms is gone)."""
    blind_input_side(monkeypatch)
    failures = cut_failures(store, monkeypatch, CUT_CASES)
    assert len(failures) >= 10, f"only {len(failures)} cut names reported for {CUT_CASES} cases: the prefix detector is blind"

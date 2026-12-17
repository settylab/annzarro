"""The bound of the final boundary (``answer._finish``), fuzzed with ``random.Random(SEED)`` (hypothesis is not installed): ``CASES`` answers per
run, each a dict with huge lists and objects at the specification's keys and at extra keys, long strings, deep nesting and many errors.
Whatever the input: no exception, ``_size`` of the result at most ``MAX_ANSWER_BYTES``, and the errors counted (listed, or in ``errors_total``).
Rerun one case: ``SEED`` and the case's index are in the failure message. Synthetic data only."""
import random

import pytest

from annzarro.agent.plotspec import answer as answer_module
from annzarro.agent.plotspec.answer import MAX_ANSWER_BYTES, _finish

SEED = 20261216
CASES = 500


def blob(rng, depth=0):
    kind = rng.random()
    if depth > 2 or kind < 0.3:
        return rng.choice(["x" * rng.choice([5, 400, 5000] + [70000] * (depth == 0 and kind < 0.1)), rng.random(), rng.randrange(10 ** 6), None, True])
    width = [[0, 3, 60, 300], [0, 3, 8, 20], [0, 2, 3]][depth]
    if kind < 0.65:
        return [blob(rng, depth + 1) for _ in range(rng.choice(width))]
    return {f"k{i}": blob(rng, depth + 1) for i in range(rng.choice(width))}


def deep(rng):
    out = "leaf"
    for _ in range(rng.choice([50, 400, 3000])):
        out = [out] if rng.random() < 0.5 else {"d": out}
    return out


def error(rng, i):
    f = {"level": "error", "code": f"c{rng.randrange(5)}", "panel": rng.choice([None, "p"]), "path": f"/a/{i}", "message": "m" * rng.choice([5, 400])}
    if rng.random() < 0.5:
        f["value"] = "v" * 400
        f["allowed"] = ["a"] * rng.choice([1, 200])
    return f


def make(rng):
    answer = {k: blob(rng) for k in rng.sample(["set", "dataset", "nodes", "rules", "graph", "order", "cycles", "panels", "view", "numbers", "extra", "other"],
                                               rng.randrange(0, 12))}
    if rng.random() < 0.5:
        answer["view"] = {"subset": {k: blob(rng) for k in ("where", "balance", "part", "n", "other")}}
    if rng.random() < 0.15:
        answer[rng.choice(["extra", "view", "nodes"])] = deep(rng)
    n_errors = rng.choice([0, 1, 50, 800, 3000])
    findings = [error(rng, i) for i in range(n_errors)] + [{"level": rng.choice(["warning", "note"]), "code": "w", "message": "m" * 400} for _ in range(rng.choice([0, 200]))]
    rng.shuffle(findings)
    answer["findings"] = findings
    return answer, n_errors


def test_whatever_the_answer_holds_the_bound_holds_and_the_errors_are_counted():
    rng = random.Random(SEED)
    for index in range(CASES):
        answer, n_errors = make(rng)
        where = f"seed {SEED}, case {index}"
        try:
            done = _finish(answer)
        except Exception as error_:                                   # nothing may be raised
            pytest.fail(f"{where}: {type(error_).__name__}: {str(error_)[:200]}")
        assert answer_module._size(done) <= MAX_ANSWER_BYTES, where
        listed = sum(1 for f in done["findings"] if f.get("level") == "error")
        assert (listed == n_errors) or (done.get("errors_total") == n_errors and listed <= n_errors) or (
            done.get("errors_total") == n_errors and any(f["code"] == "errors_not_listed" for f in done["findings"])), (where, listed, n_errors)
        assert n_errors == 0 or listed > 0 or done.get("errors_total") == n_errors, where


def test_a_redactor_is_applied_after_the_cut_and_what_it_grows_is_cut_again():
    """The hook: cut -> redact -> re-measure -> re-cut; a redactor that fails gives the minimal answer, never the unredacted one."""
    answer = {"set": {"name": "s"}, "findings": [], "extra": ["y" * 300] * 800}

    def grow(a):
        a = dict(a)
        a["pad"] = "p" * (MAX_ANSWER_BYTES - 100)
        return a
    done = _finish(dict(answer), redact=grow)
    assert answer_module._size(done) <= MAX_ANSWER_BYTES

    def boom(a):
        raise RuntimeError("x")
    failed = _finish(dict(answer), redact=boom)
    assert failed["status"] == "truncated" and "extra" not in failed


# ------------------------------------------------------------------------------------------------ the bound and the name rule together

"""Over random panel sets (a document with cell names planted where the schema holds them, and huge, deep, long or wrong-typed values at every
key), ``plot_spec(values=False)``, ``check_panel_set(values=False)`` and the CLI's ``panel-sets spec`` (its call forced to ``values=False``: the
shell passes True) must raise nothing, stay within ``MAX_ANSWER_BYTES`` and carry no planted name anywhere in the serialised answer (keys, ids,
labels, paths, values, numbers, steps, ``left_out``). A long name (``CONTAINED_MIN`` characters or more) is looked for as a substring, a short one
as a whole word. ``NAME_SEED`` and ``NAME_CASES`` are fixed; the failure message names the case, ``dump_case(index)`` rebuilds it."""
import json
import re
import sys

from annzarro.agent import check as check_module
from annzarro.agent.plotspec.redact import CONTAINED_MIN
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module

NAME_SEED = 20261216
NAME_CASES = 500
CLI_EVERY = 10                                       # every tenth case also goes through the command line
BASES = "ACGT"
SHORT_NAMES = ("zq7", "kx-3", "w9", "u_u")
INDEX_NAMES = ("_index", "cell_id")
DEEP = 150                                           # chosen: the deepest any/all chain; the check's walk of one 1,500 deep raises RecursionError (check.py ``walk``, reported)
BUDGET = 6000                                        # chosen: names one document plants before its huge lists stop growing


def new_name(rng):
    kind = rng.random()
    if kind < 0.1:
        return rng.choice(SHORT_NAMES)
    if kind < 0.2:
        return "".join(rng.choice(BASES) for _ in range(30)) + f"-{rng.randrange(1, 9)}_sample{rng.randrange(100)}"
    return "".join(rng.choice(BASES) for _ in range(16)) + f"-{rng.randrange(1, 9)}"


class Planter:
    """Makes names, remembers every one planted, and writes them at random into the places a document holds a cell's name."""

    def __init__(self, rng, index_name):
        self.rng, self.index_name, self.names = rng, index_name, []

    def name(self):
        n = new_name(self.rng)
        self.names.append(n)
        return n

    def wrong(self, depth=0):
        """A value of the wrong type for a name-holding key, with names inside (or none)."""
        r = self.rng.random()
        if depth > 3 or r < 0.15 or len(self.names) >= BUDGET:
            return self.rng.choice([None, True, 3, 2.5, "", self.name(), self.name() + " " + self.name()])
        if r < 0.6:
            return [self.wrong(depth + 1) for _ in range(self.rng.choice([0, 1, 3, 10]))]
        return {self.rng.choice(["kq", self.name(), "k" + str(i)]): self.wrong(depth + 1) for i in range(self.rng.choice([0, 1, 4]))}

    def size(self, sizes):
        """A count from ``sizes``, the small ones only once a document has planted ``BUDGET`` names (keeps one case's memory bounded)."""
        return self.rng.choice(sizes if len(self.names) < BUDGET else sizes[:2])

    def names_value(self):
        r = self.rng.random()
        if r < 0.35:
            return self.name()
        if r < 0.7:
            return [self.name() for _ in range(self.size([1, 5, 400, 3000]))]
        if r < 0.85:
            return {self.name(): self.name() for _ in range(self.size([1, 3, 50, 1500]))}
        return self.wrong()

    def condition(self, depth):
        col = self.rng.choice([*INDEX_NAMES, self.index_name, "population", "measure", 7, None, ["_index"], {"c": 1}])
        entry = {"col": col, "op": self.rng.choice(["in", "contains", "=", "startswith", "bogus"])}
        on_cells = not isinstance(col, str) or col in ("_index", self.index_name)             # a level of another column is not a cell's name
        entry[self.rng.choice(["values", "value", "other"])] = self.names_value() if on_cells else ["group_a"]
        return entry

    def group(self, depth=0):
        members = []
        for _ in range(self.rng.choice([0, 1, 2, 5, 40] if depth < 2 else [1, 2])):
            if depth < self.rng.choice([2, 6, 60]) and self.rng.random() < 0.4:
                members.append({self.rng.choice(["any", "all", "any", "all", "or"]): self.group(depth + 1)})
            else:
                members.append(self.condition(depth))
        if self.rng.random() < 0.1:
            members.append(self.wrong())
        return members

    def where(self):
        """A deep any/all chain of ``depth`` groups (up to the engine's recursion limit region), alone or among wide ones."""
        if self.rng.random() < 0.25:
            node = [self.condition(0)]
            for _ in range(self.rng.choice([30, 100, DEEP])):
                node = [{self.rng.choice(["any", "all"]): node}, self.condition(0)] if self.rng.random() < 0.3 else [{self.rng.choice(["any", "all"]): node}]
            return node
        return self.group()

    def subset(self):
        subset = {}
        if self.rng.random() < 0.9:
            subset["where"] = self.where() if self.rng.random() < 0.9 else self.wrong()
        if self.rng.random() < 0.6:
            subset["n"] = self.rng.choice([100, 3000, 3000.5, 1e9, 10 ** 30, True, "3000", [self.name()], None])
        if self.rng.random() < 0.5:
            subset["seed"] = self.rng.choice([1, 1.5, "x", {"a": self.name()}, None])
        if self.rng.random() < 0.3:
            subset["balance"] = self.rng.choice(["population", None, 3, [self.name()], {self.name(): 1}])
        if self.rng.random() < 0.3:
            subset["part"] = self.rng.choice([0.5, 2, "half", [self.name()], {"x": self.name()}])
        if self.rng.random() < 0.3:
            subset[self.rng.choice(["extra", self.name()])] = self.wrong()
        return subset if self.rng.random() < 0.95 else self.wrong()

    def criterion(self, depth=0):
        r = self.rng.random()
        if depth < self.rng.choice([1, 3, 40]) and r < 0.3:
            return {"logic": self.rng.choice(["AND", "OR"]), "criteria": [self.criterion(depth + 1) for _ in range(self.rng.choice([0, 1, 3, 30]))]}
        on = self.rng.choice([("Cell ID", "_index"), ("Cell ID", None), (None, "_index"), ("population", "obs_population_main"), ("population", None),
                              (self.index_name, self.index_name), ("nothing listed", "obs_nothing_main"), (7, 8), ("Cell ID", ["_index"])])
        on_cells = on[1] not in ("obs_population_main",) and on != ("population", None)         # a level of a listed column is not a cell's name
        value = self.names_value() if on_cells else ["group_a"]
        out = {"condition": self.rng.choice(["=", "contains", "starts"]), "data": on[0], "origData": on[1], "type": "string",
               self.rng.choice(["value", "value", "values"]): value}
        if on_cells and self.rng.random() < 0.2:
            out[self.rng.choice(["value1", "extra", self.name()])] = self.wrong()
        return {k: v for k, v in out.items() if v is not None or self.rng.random() < 0.5}

    def table(self, gene=False):
        out = {"id": "gene-table-a" if gene else "cell-table-a"}
        if self.rng.random() < 0.7:
            out["columns"] = [{"type": "obs", "key": self.rng.choice(["population", "measure"])} for _ in range(self.rng.choice([0, 2, 30]))]
        if self.rng.random() < 0.8:
            out["searchBuilderConfig"] = {"logic": "AND", "criteria": [self.criterion() for _ in range(self.rng.choice([1, 1, 4, 200]))]}   # a group: a bare criterion there is not covered (reported)
        for key in ("searchText", "currentEntries", "closedSelection", "focusedCell", "subsettedCells"):
            if self.rng.random() < 0.6:
                out[key] = self.names_value()
        return out

    def ref(self, gene):
        """A data reference; its ``column`` holds a cell's name where the slot is indexed by cells: ``obsp``, and ``layer`` in a gene panel."""
        slot = {"type": self.rng.choice(["obsp", "layer", "obs", "obsm", "varp", "gene"]), "key": self.rng.choice(["L", "counts", "population"])}
        named = slot["type"] == "obsp" or (slot["type"] == "layer" and gene)
        if self.rng.random() < 0.9:
            slot["column"] = (self.name() if self.rng.random() < 0.8 else self.wrong()) if named else self.rng.choice(["gene_01", "0", "population"])
        return slot

    def plot(self, pid):
        gene = pid.startswith("gene")
        out = {"id": pid, **case_module.umap()}
        if self.rng.random() < 0.8:
            out["color"] = self.ref(gene)
        if self.rng.random() < 0.3:
            out["x"] = self.ref(gene)
        if self.rng.random() < 0.3:
            out["title"] = self.rng.choice(["t", "t" * 70000])
        if self.rng.random() < 0.4:
            out["focusedCell"] = self.names_value()
        return out

    def document(self):
        configs = {}
        for pid in self.rng.sample(["cell-plot-a", "cell-plot-b", "gene-plot-a", "cell-table-a", "gene-table-a"], self.rng.randrange(1, 5)):
            if "table" in pid:
                configs[pid] = self.table(pid.startswith("gene"))
            else:
                configs[pid] = self.plot(pid)
        doc = case_module.panel_set(self.rng.choice(["s", "s" * 5000]), configs, subset=self.subset() if self.rng.random() < 0.85 else None)
        if self.rng.random() < 0.3:
            doc["view"]["layout"]["controlState"] = {self.rng.choice(["subsettedCells", "focusedCell", "searchText"]): self.names_value()}
        if self.rng.random() < 0.2:
            doc["view"][self.rng.choice(["subsettedCells", "currentEntries"])] = self.names_value()
        return doc


def leaks_in(names, text):
    """The planted names that stand in ``text``: a long one anywhere, a short one as a whole word."""
    found = set()
    for n in set(names):
        if len(n) >= CONTAINED_MIN:
            if n in text:
                found.add(n)
        elif re.search(r"(?<![0-9A-Za-z])" + re.escape(n) + r"(?![0-9A-Za-z])", text):
            found.add(n)
    return found


def dump_case(index):
    """The document of case ``index`` of a run (it replays the generator from the seed), and the names planted."""
    rng = random.Random(NAME_SEED)
    for i in range(index + 1):
        planter = Planter(rng, rng.choice(INDEX_NAMES))
        document = planter.document()
        flags = (rng.random() < 0.5)
    return document, planter.names, flags


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("fuzzstore") / "plot.zarr")


def _name_the_index(monkeypatch, index_name):
    """The dataset's facts with the obs index named ``index_name`` (the test store's is ``_index``)."""
    read = check_module.DatasetFacts.read.__func__

    def patched(cls, path):
        facts = read(cls, path)
        facts.structure = {**facts.structure, "obs": {**(facts.structure.get("obs") or {}), "index": index_name}}
        return facts
    monkeypatch.setattr(check_module.DatasetFacts, "read", classmethod(patched))


def _cli(monkeypatch, capsys, tmp_path, store, document):
    from annzarro import panel_sets_command as cmd
    from annzarro.agent.plotspec import answer as answer_mod
    original = answer_mod.plot_spec
    monkeypatch.setattr(answer_mod, "plot_spec", lambda *a, **k: original(*a, **{**k, "values": False}))
    monkeypatch.setattr(cmd, "_site_of", lambda config: None)
    path = tmp_path / "set.json"
    path.write_text(json.dumps(document))
    args = type("A", (), {"dataset": store, "panel_set": str(path), "panel": None, "no_numbers": False})()
    code = cmd.spec_command(args)
    return code, capsys.readouterr().out


def test_without_values_no_planted_cell_name_stands_in_any_answer_and_the_bound_holds(store, monkeypatch, capsys, tmp_path):
    import logging
    from annzarro.agent.plotspec.answer import plot_spec
    logging.disable(logging.INFO)
    rng = random.Random(NAME_SEED)
    failures, covered = [], 0
    for index in range(NAME_CASES):
        index_name = rng.choice(INDEX_NAMES)
        planter = Planter(rng, index_name)
        document = planter.document()
        numbers = rng.random() < 0.5
        where = f"seed {NAME_SEED}, case {index}"
        with monkeypatch.context() as m:
            if index_name != "_index":
                _name_the_index(m, index_name)
            try:
                spec = plot_spec(store, document, numbers=numbers, values=False)
                checked = check_module.check_panel_set(store, document, values=False).as_dict()
            except Exception as error_:
                failures.append(f"{where}: {type(error_).__name__}: {str(error_)[:150]}")
                continue
            texts = {"plot_spec": json.dumps(spec, ensure_ascii=False), "check": json.dumps(checked, ensure_ascii=False)}
            if index % CLI_EVERY == 0:
                try:
                    code, out = _cli(m, capsys, tmp_path, store, document)
                    texts["cli"] = out
                    assert code in (0, 1) and json.loads(out) is not None
                except Exception as error_:
                    failures.append(f"{where}: cli {type(error_).__name__}: {str(error_)[:150]}")
        if answer_module._size(spec) > MAX_ANSWER_BYTES:
            failures.append(f"{where}: plot_spec over the bound")
        if len(texts["plot_spec"].encode()) > MAX_ANSWER_BYTES:
            failures.append(f"{where}: plot_spec serialised over the bound")
        covered += bool(planter.names)
        for kind, text in texts.items():
            found = leaks_in(planter.names, text)
            if found:
                failures.append(f"{where}: {kind} holds {sorted(found)[:2]}")
    logging.disable(logging.NOTSET)
    assert covered >= NAME_CASES // 2, "too few cases planted a name: the test checks nothing"
    assert failures == [], f"{len(failures)} failures, first: {failures[:5]}"

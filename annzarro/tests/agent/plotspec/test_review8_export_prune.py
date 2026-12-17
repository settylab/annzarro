"""Review round 8, area prune: ``_cut_to_rules`` (export.py:745-753) writes each NEEDS/ADAPTERS value with ``ast.unparse`` (R7-P2), and
counts.py:217 looks ``set_regions`` up directly (R7-P3).

The claims under test: unparse changes no value's meaning (the tree is the same), the cut script stays ASCII, compiled, deterministic and
under the limit, and a cut script computes and says what the whole one does over specifications that reach the round-8 adapter lines
(a stored null or list mode, values the page drops, falsy parts and balances, obsm/layer/X colours). A ``test_finding_*`` test holds the RIGHT
behaviour; a failure is a finding. Synthetic data only.
"""
import ast
import json

import pytest

from annzarro.agent.plotspec import adapters, export
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as C
from annzarro.tests.agent.plotspec.test_export import needs_run, run
from annzarro.tests.agent.plotspec.test_review7_export_prune import DS, EXTRA, NO_LIMIT, _said, cc, store_path, whole_and_cut  # noqa: F401

O, S, UP = C.obs, C.source, C.UP


def _dicts(text):
    """(name, ast.Dict) of the module-level NEEDS and ADAPTERS assignments."""
    return [(n.targets[0].id, n.value) for n in ast.parse(text).body
            if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in ("NEEDS", "ADAPTERS")]


MODULES = {m: export._without_product_word(t) for m, t in sorted(adapters.adapter_modules().items())}


# --- 1: unparse changes no value of any adapter module ------------------------------------------------------------------------------------

def test_every_needs_and_adapters_value_is_the_same_tree_after_unparse_and_is_a_name_or_a_tuple_of_text():
    seen = 0
    for module, text in MODULES.items():
        for which, node in _dicts(text):
            for k, v in zip(node.keys, node.values):
                assert isinstance(k, ast.Constant) and isinstance(k.value, str), (module, which)
                back = ast.parse(ast.unparse(v), mode="eval").body
                assert ast.dump(back) == ast.dump(v), (module, which, k.value)
                if which == "ADAPTERS":
                    assert isinstance(v, ast.Name), (module, k.value)
                else:
                    assert isinstance(v, ast.Tuple) and all(isinstance(e, ast.Constant) and isinstance(e.value, str) and e.value.isascii() for e in v.elts)
                seen += 1
    assert seen == 120          # 60 rules (bins 6, counts 6, groups 3, page 5, rows 2, scores 7, stats 31), each in NEEDS and ADAPTERS


@pytest.mark.parametrize("module", sorted(MODULES))
def test_a_module_cut_to_all_its_rules_is_the_whole_module_as_a_tree(module):
    text = MODULES[module]
    rules = {k.value for which, node in _dicts(text) for k in node.keys}
    cut = export._cut_to_rules(text, rules)
    assert ast.dump(ast.parse(cut)) == ast.dump(ast.parse(text))
    assert cut.isascii() == text.isascii()
    one, two = {}, {}
    exec(compile(cut, module, "exec"), one)
    exec(compile(text, module, "exec"), two)
    assert one["NEEDS"] == two["NEEDS"]
    assert {r: f.__name__ for r, f in one["ADAPTERS"].items()} == {r: f.__name__ for r, f in two["ADAPTERS"].items()}


#: Value texts an adapter author might write; each must come out of the cut as the same tree.
VALUES = {
    "double space": '_make("x  y")',
    "escapes": r'_make("a\n\t\x00\\b\"q\'")',
    "f-string": 'f"{_one!r:>{_w}} {_two}"',
    "lambda with a default": 'lambda f, v, s, i, c, k="a  b": _one(f, v, s, i, c)',
    "generator": '_pick(x for x in (_one, _two))',
    "tuple": '(_one, _two)',
    "set and starred": '_pick({_one}, *(_two,), **{"k": 1})',
    "numbers": '_pick(-0.0, 1e400, 1j, 0x10, 1_000)',
    "bytes": "_pick(b'\\xff\\x00')",
    "conditional": '_one if _flag else _two',
    "walrus": '(_y := _one)',
    "multi-line with a comment": '_pick(_one,  # first\n          _two)',
    "subscript and attribute": '_table["a  b"].attr',
}


@pytest.mark.parametrize("value", list(VALUES.values()), ids=list(VALUES))
def test_a_cut_value_is_the_same_tree_as_the_written_one(value):
    body = 'NEEDS = {"a@1": (), "b@1": ()}\nADAPTERS = {\n    "a@1": %s,\n    "b@1": _z,\n}\n' % value
    want = dict(_dicts(body))["ADAPTERS"].values[0]
    got = dict(_dicts(export._cut_to_rules(body, {"a@1"})))["ADAPTERS"]
    assert len(got.values) == 1 and ast.dump(got.values[0]) == ast.dump(want)


def test_finding_a_cut_keeps_an_escaped_non_ascii_text_of_an_adapter_value_ascii():
    """repr() of a str leaves printable non-ASCII as is: "\\u00e9" written escaped in the module comes out of the cut as a literal e-acute,
    so a script that was ASCII before the cut is not after it (latent: no value holds a string today)."""
    body = 'NEEDS = {"a@1": (), "b@1": ()}\nADAPTERS = {\n    "a@1": _make("caf\\u00e9"),\n    "b@1": _z,\n}\n'
    assert body.isascii()
    assert export._cut_to_rules(body, {"a@1"}).isascii()


@needs_run
def test_finding_an_escaped_non_ascii_text_in_an_adapter_value_leaves_the_exported_script_ascii(monkeypatch):
    """End to end: the bins module's value for bin.equal_width written as ``{"\\u00e9": _bin}["\\u00e9"]`` (the same function). The
    whole script is ASCII; the cut one is the same program but not ASCII."""
    modules = adapters.adapter_modules()
    old = '    "bin.equal_width@1": _bin,\n'
    assert old in modules["bins"]
    bad = dict(modules, bins=modules["bins"].replace(old, '    "bin.equal_width@1": {"\\u00e9": _bin}["\\u00e9"],\n', 1))
    assert bad["bins"].isascii()
    monkeypatch.setattr(adapters, "adapter_modules", lambda: bad)
    spec = build(C.panel_set("hist", {"cell-count-a": cc("cell-count-a", "histogram", x=S("measure", method="equal_width", bins=4))}), dataset=DS)
    whole, cut = whole_and_cut(spec, monkeypatch)
    monkeypatch.setattr(adapters, "adapter_modules", lambda: bad)
    assert "bin.equal_width@1" in cut and whole.isascii()
    compile(cut, "cut", "exec")
    assert cut.isascii()


# --- 2: cut and whole compute the same over the round-8 lines ----------------------------------------------------------------------------

def _plot(color, **kw):
    return {"cell-plot-a": {"id": "cell-plot-a", **C.umap(color=color), **kw}}


BAR = {"x": S("population"), "split": S("rare")}
EXTRA8 = {
    "mode_null": {"cell-count-a": cc("cell-count-a", None, **BAR)},
    "mode_list": {"cell-count-a": cc("cell-count-a", ["heatmap"], x=S("population"), y=S("rare"))},
    "mode_unknown_text": {"cell-count-a": cc("cell-count-a", "bogus", **BAR, value={"kind": "share", "of": "x"})},
    "value_text": {"cell-count-a": cc("cell-count-a", "bar", **BAR, value="share")},
    "value_unknown_kind": {"cell-count-a": cc("cell-count-a", "bar", **BAR, value={"kind": "bogus"})},
    "value_count_bare": {"cell-count-a": cc("cell-count-a", "bar", **BAR, value={"kind": "count"})},
    "value_top_level_no_factor": {"cell-count-a": cc("cell-count-a", "heatmap", x=S("population"), y=S("rare"), value={"kind": "top_level"})},
    "value_top_level_factor_number": {"cell-count-a": cc("cell-count-a", "heatmap", x=S("population"), y=S("rare"),
                                                         value={"kind": "top_level", "factor": 5})},
    "value_top_level_in_a_bar": {"cell-count-a": cc("cell-count-a", "bar", **BAR, value={"kind": "top_level", "factor": S("with_na")})},
    "value_share_hist2d_split": {"cell-count-a": cc("cell-count-a", "hist2d", x=S("measure", method="equal_width", bins=3),
                                                    y=S("weights", method="equal_width", bins=3), split=S("rare"), value={"kind": "share", "of": "x"})},
    "colour_obsm": _plot({"type": "obsm", "key": "X_umap", "column": "0"}, sortByColor=True, hideOutliers=True),
    "colour_layer": _plot({"type": "layer", "key": "counts", "column": UP[0]}, sortByColor=True),
    "colour_x": _plot({"type": "layer", "key": "X", "column": UP[1]}, colorMax=1.5),
    "colour_obs_numeric": _plot(O("measure"), sortByColor=True),
}
SUBSETS8 = {
    "part_false": {"n": 500, "seed": 3, "part": False},
    "part_empty_text": {"n": 500, "seed": 3, "part": ""},
    "part_empty_list": {"n": 500, "seed": 3, "part": []},
    "part_empty_object": {"n": 500, "seed": 3, "part": {}},
    "part_zero": {"n": 500, "seed": 3, "part": 0},
    "part_without_n": {"n": None, "seed": 0, "part": 1},
    "balance_empty_object": {"n": 500, "seed": 3, "balance": {}},
    "balance_empty_list": {"n": 500, "seed": 3, "balance": []},
    "balance_empty_list_without_n": {"seed": 3, "balance": []},
    "balance_true": {"n": 500, "seed": 3, "balance": True},
}
DOCS8 = {k: C.panel_set(k, v) for k, v in EXTRA8.items()}
DOCS8.update({k: C.panel_set(k, {**EXTRA["bar_sorted_fill"], **_plot(O("measure"))}, v) for k, v in SUBSETS8.items()})
DOCS8["colour_obsm_subset"] = C.panel_set("colour_obsm_subset", EXTRA8["colour_obsm"], {"n": 1000, "seed": 5})


def spec8(name):
    return build(DOCS8[name], dataset=DS)


@needs_run
@pytest.mark.parametrize("name", sorted(DOCS8))
def test_finding_a_cut_script_computes_and_says_what_the_whole_one_does_on_the_round_8_lines(name, store_path, tmp_path, monkeypatch):
    spec = spec8(name)
    whole, cut = whole_and_cut(spec, monkeypatch)
    assert len(cut) <= len(whole)
    a, b = tmp_path / "cut", tmp_path / "whole"
    a.mkdir(), b.mkdir()
    done_cut, numbers_cut, _ = run(cut, a, "--numbers", "x", store=store_path)
    done_whole, numbers_whole, _ = run(whole, b, "--numbers", "x", store=store_path)
    assert "NameError" not in done_cut.stderr and "KeyError" not in done_cut.stderr, done_cut.stderr[-2000:]
    assert _said(done_cut, a) == _said(done_whole, b), (done_cut.stderr[-1500:], done_whole.stderr[-1500:])
    assert json.dumps(numbers_cut, sort_keys=True) == json.dumps(numbers_whole, sort_keys=True)


# --- 4: script safety: the 13 cases and the round-8 specifications --------------------------------------------------------------------------

def _case_spec(name):
    case = next(c for c in C.CASES if c["name"] == name)
    return build(case["document"], dataset=DS)


SAFETY = [("case", c["name"]) for c in C.CASES] + [("r8", n) for n in sorted(DOCS8)]


@pytest.mark.parametrize("kind, name", SAFETY, ids=["%s:%s" % s for s in SAFETY])
def test_a_cut_script_is_ascii_compiles_is_the_same_twice_and_within_the_limit(kind, name):
    make = _case_spec if kind == "case" else spec8
    one = adapters.full_script(make(name))
    assert one == adapters.full_script(make(name))
    assert one.isascii()
    compile(one, name, "exec")
    assert len(one.encode("utf-8")) <= export.MAX_SCRIPT_BYTES


# --- 3: the set_regions lookup -------------------------------------------------------------------------------------------------------------

def test_the_reference_module_of_order_levels_keeps_set_regions_whenever_the_cut_keeps_order_levels():
    """export.py:931-937: ``named`` holds every text constant of the cut adapters; the level_order module is pruned to its name plus ``named``."""
    cut = export._pruned(export._cut_to_rules(MODULES["counts"], {"order.levels@1"}), {"ADAPTERS", "NEEDS"})
    named = {c.value for c in ast.walk(ast.parse(cut)) if isinstance(c, ast.Constant) and isinstance(c.value, str)}
    assert "set_regions" in named
    by_rule, source_of = export._checked_modules(adapters.reference_modules())
    body = export._pruned(source_of[by_rule["order.levels@1"]], {by_rule["order.levels@1"]} | named)
    assert any(isinstance(n, ast.FunctionDef) and n.name == "set_regions" for n in ast.parse(body).body)


@pytest.mark.parametrize("name", ["gene_box", "gene_violin_sorted"])
def test_an_exported_script_whose_code_runs_order_levels_holds_set_regions(name):
    """Through ``export.script`` itself (its ``named``): order.levels is code here (the groups branch), so its module keeps set_regions."""
    from annzarro.tests.agent.plotspec.test_review7_export_prune import spec_of
    text = adapters.full_script(spec_of(name))
    assert '"order.levels@1": _bind(' in text
    assert "def set_regions(" in text


def test_no_refs_lookup_of_an_adapter_sits_in_a_try_that_catches_a_missing_name():
    """A ``try`` around ``ctx["refs"][x]`` whose handler catches KeyError (or LookupError, Exception, bare) would turn a pruned helper back
    into a silent fallback; the refs-lookup test of round 7 does not see one."""
    catching = {"KeyError", "LookupError", "Exception", "BaseException"}
    for module, text in MODULES.items():
        for t in ast.walk(ast.parse(text)):
            if not isinstance(t, ast.Try):
                continue
            looks = any(isinstance(n, ast.Subscript) and isinstance(n.value, ast.Subscript) and isinstance(n.value.slice, ast.Constant)
                        and n.value.slice.value == "refs" for s in t.body for n in ast.walk(s))
            if not looks:
                continue
            for h in t.handlers:
                names = {n.id for n in ast.walk(h.type) if isinstance(n, ast.Name)} if h.type is not None else {"BaseException"}
                assert not names & catching, (module, t.lineno, names)

"""Review round 7, area prune: the export cuts NEEDS and ADAPTERS to the rules its code nodes use (export.py ``_cut_to_rules``) before ``_pruned``.

The claim under test: a script cut so computes what the whole script (``export._CUT_ADAPTERS = False``) computes, for every specification the
builder makes. The thirteen cases of ``cases.py`` reach 18 of the 70 adapter rules; the specifications here reach more (bin.manual,
bin.categories, order.levels through a grouping, the four other score methods, a share colour range, a where and balance subset,
``edges_within: kept``). Each is exported twice, run on the fixture store, and the numbers, the stop lines and the exit status compared.
A static test cuts every adapter module to each of its rules alone and walks every global name the adapter's code can load.
A ``test_finding_*`` test holds the RIGHT behaviour; a failure is a finding.
"""
import ast
import builtins
import dis
import json
import types

import pytest

from annzarro.agent.plotspec import adapters, export
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as C
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run, run

O, S = C.obs, C.source
UP, DOWN = C.UP, C.DOWN
DS = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}
NO_LIMIT = 10 ** 8


def cc(pid, mode, **kw):
    return {"id": pid, "version": 1, "mode": mode, **kw}


def grouping(pid, parts, **kw):
    return {"id": pid, "version": 1, "partitionings": parts, **kw}


def gene(pid, mode, **kw):
    return {"id": pid, "version": 1, "mode": mode, "cellAxis": {"type": "cell-group", "key": "cell-grouping-g"},
            "sections": [{"source": "gene-signature-up", "rows": "genes"}], **kw}


SETS = [{"source": O("population"), "member": {"levels": ["c:group_a"]}}, {"source": O("rare"), "member": {"levels": ["c:group_b"]}},
        {"source": O("measure"), "member": {"op": ">", "value": 50}}]
G = {"cell-grouping-g": grouping("cell-grouping-g", [{"source": O("population")}]), "gene-signature-up": C.signature("gene-signature-up", UP[:3])}

#: Panel sets beyond the thirteen cases. Comments name the rules that are code in each (the rest are pseudocode in a built specification:
#: a Count draw holds venn.fit, a Plot draw point.auto_size, neither with a reference; count.top_level and cellgene.boxes lack an input).
EXTRA = {
    "upset_by_size": {"cell-count-a": cc("cell-count-a", "upset", sets=SETS, setOrder={"by": "size", "reverse": True}, sort="degree",
                                         sortReverse=True, top=5, minSize=2)},                                       # sets: several sources
    "venn": {"cell-count-a": cc("cell-count-a", "venn", sets=SETS[:2], setOrder={"by": "size"})},
    "bar_sorted_fill": {"cell-count-a": cc("cell-count-a", "bar", x=S("population"), split=S("with_na"), arrangement="fill", sort="height",
                                           reverse=True)},                                                           # grid.counts
    "bar_measure_sorted": {"cell-count-a": cc("cell-count-a", "bar", x=S("rare"), value={"kind": "measure"},
                                              measure={"source": O("measure"), "stat": "mean"}, sort="height")},
    "hist2d_top_level": {"cell-count-a": cc("cell-count-a", "hist2d", x=S("measure", method="equal_width", bins=3),
                                            y=S("weights", method="manual", thresholds=[300, 900]),
                                            value={"kind": "top_level", "factor": S("population")})},               # bin.manual
    "heatmap_top_level": {"cell-count-a": cc("cell-count-a", "heatmap", x=S("population"), y=S("rare"),
                                             value={"kind": "top_level", "factor": S("with_na")})},
    "density": {"cell-count-a": cc("cell-count-a", "density", x=S("measure"), adjust=0.5)},
    "density2d": {"cell-count-a": cc("cell-count-a", "density2d", x=S("measure"), y=S("weights"))},
    "bar_categories": {"cell-count-a": cc("cell-count-a", "bar", x=S("ties", method="categories"), value={"kind": "count"})},   # bin.categories
    "pie_manual_zero": {"cell-count-a": cc("cell-count-a", "pie", x=S("measure", method="manual", thresholds=[10, 50], zero_bin=True))},
    "heatmap_share_range": {"cell-count-a": cc("cell-count-a", "heatmap", x=S("population"), y=S("with_na"), value={"kind": "share", "of": "row"},
                                               color={"min": 0.1, "max": 0.9})},                                     # count.share:row, count.range
    "plot_sorted_colour": {"cell-plot-a": {"id": "cell-plot-a", **C.umap(color={"type": "obs", "key": "measure"}), "sortByColor": True,
                                           "hideOutliers": True, "colorMax": 80}},                                   # color.domain, points.drop
    "plot_text_colour": {"cell-plot-a": {"id": "cell-plot-a", **C.umap(color={"type": "obs", "key": "population"}), "sortByColor": True}},
    "gene_box": {**G, "cell-gene-a": gene("cell-gene-a", "box", boxes="gene_groups")},                            # order.levels (groups path)
    "gene_violin_sorted": {**G, "cell-gene-a": gene("cell-gene-a", "violin", boxes="group_cells", sortGroups=True)},
    "dots_sorted_limits": {**G, "cell-gene-a": gene("cell-gene-a", "dots", sortGroups=True, limits=[0, 1])},
    "scores_other": {"gene-signature-a": C.signature("gene-signature-a", UP, DOWN, method="mean"),
                     "gene-signature-b": C.signature("gene-signature-b", UP, method="sum"),
                     "gene-signature-c": C.signature("gene-signature-c", UP, method="fraction_of_genes"),
                     "gene-signature-d": C.signature("gene-signature-d", UP, method="fraction_of_total")},          # score.mean/sum/fraction_*
    "grouping_manual_collect": {"cell-grouping-a": grouping("cell-grouping-a", [{"source": O("rare")},
                                                            {"source": O("weights"), "binning": {"method": "manual", "thresholds": [300]}}],
                                                            small={"threshold": 2000, "mode": "collect"})},
    "grouping_within_kept": {"cell-grouping-a": grouping("cell-grouping-a", [{"source": O("rare")},
                                                         {"source": O("measure"), "binning": {"method": "equal_width", "bins": 3, "edges_within": "kept"}}])},
    "grouping_within_kept_excluded": {"cell-grouping-a": grouping("cell-grouping-a", [{"source": O("rare"), "levels": ["c:group_a"], "rest": "exclude"},
                                                                  {"source": O("measure"), "binning": {"method": "equal_width", "bins": 3,
                                                                                                       "edges_within": "kept"}}])},
    "grouping_edges_from_all": {"cell-grouping-a": grouping("cell-grouping-a", [{"source": O("measure"), "binning": {"method": "equal_count", "bins": 4,
                                                                                                                      "edges_from": "all"}}])},
}
SUBSETS = {
    "subset_where_balance": {"n": 500, "seed": 3, "where": [{"type": "obs", "key": "population", "levels": ["c:group_a", "c:group_b"]}],
                             "balance": "population"},
    "subset_part": {"n": 2000, "seed": 5, "part": 1},
}
DOCS = {k: C.panel_set(k, v) for k, v in EXTRA.items()}
DOCS.update({k: C.panel_set(k, EXTRA["bar_sorted_fill"], v) for k, v in SUBSETS.items()})
DOCS.update({k: C.panel_set(k, {**EXTRA["grouping_manual_collect"], **EXTRA["bar_categories"]}, v) for k, v in [("subset_grouping", {"n": 4000, "seed": 9})]})


def spec_of(name):
    return build(DOCS[name], dataset=DS)


def whole_and_cut(spec, monkeypatch):
    cut = adapters.full_script(spec, limit=NO_LIMIT)
    monkeypatch.setattr(export, "_CUT_ADAPTERS", False)
    whole = adapters.full_script(spec, limit=NO_LIMIT)
    monkeypatch.undo()
    return whole, cut


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("prune_store") / "plot.zarr"))


def _said(done, folder):
    """What a run says, with its own folder taken out: exit status and the stderr lines."""
    return done.returncode, [line.replace(str(folder), "<dir>") for line in done.stderr.splitlines()]


# --- 4: pruned and whole compute the same, beyond the thirteen cases ----------------------------------------------------------------------

@needs_run
@pytest.mark.parametrize("name", sorted(DOCS))
def test_finding_a_cut_script_computes_and_says_what_the_whole_one_does(name, store_path, tmp_path, monkeypatch):
    spec = spec_of(name)
    whole, cut = whole_and_cut(spec, monkeypatch)
    assert len(cut) <= len(whole)
    a, b = tmp_path / "cut", tmp_path / "whole"
    a.mkdir(), b.mkdir()
    done_cut, numbers_cut, _ = run(cut, a, "--numbers", "x", store=store_path)
    done_whole, numbers_whole, _ = run(whole, b, "--numbers", "x", store=store_path)
    assert numbers_whole is not None, done_whole.stderr[-2000:]
    assert "NameError" not in done_cut.stderr and "KeyError" not in done_cut.stderr, done_cut.stderr[-2000:]
    assert _said(done_cut, a) == _said(done_whole, b), (done_cut.stderr[-1500:], done_whole.stderr[-1500:])
    assert json.dumps(numbers_cut, sort_keys=True) == json.dumps(numbers_whole, sort_keys=True)


# --- 5: the script stays compiled, ASCII, deterministic and within the limit ----------------------------------------------------------------

@pytest.mark.parametrize("name", sorted(DOCS))
def test_a_cut_script_compiles_is_ascii_within_the_limit_and_the_same_twice(name):
    spec = spec_of(name)
    one = adapters.full_script(spec)
    two = adapters.full_script(spec_of(name))
    assert one == two
    assert one.isascii()
    compile(one, name, "exec")
    assert len(one.encode("utf-8")) <= export.MAX_SCRIPT_BYTES


def test_rules_of_needs_and_adapters_are_compared_on_the_whole_module_before_the_cut(monkeypatch):
    """A disagreement in a rule the specification never uses (and the cut would drop) is still refused."""
    modules = adapters.adapter_modules()
    assert "density.kde@1" in modules["counts"]
    bad = dict(modules, counts=modules["counts"].replace('    "density.kde@1": ("factor",),\n', '    "density.kde@1": ("factor",),\n    "zz.only_needs@1": (),\n', 1))
    assert bad["counts"] != modules["counts"]
    monkeypatch.setattr(adapters, "adapter_modules", lambda: bad)
    spec = build(C.d1(False)["document"], dataset=DS)                 # uses subset.rank and table.filter only: no counts rule
    with pytest.raises(ValueError, match="must be the same"):
        adapters.full_script(spec)


# --- 1: every name an adapter cut to its rule can reach is defined ------------------------------------------------------------------------

def _rules_of(text):
    node = next(n for n in ast.parse(text).body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "ADAPTERS")
    return [k.value for k in node.value.keys]


RULES = [(m, r) for m, text in sorted(adapters.adapter_modules().items()) for r in _rules_of(text)]


def _globals_reached(function, space):
    """Every global name the code of ``function`` loads, followed through the module's functions and classes it reaches; the names missing."""
    missing, seen, todo = set(), set(), [function.__code__]
    while todo:
        code = todo.pop()
        if code in seen:
            continue
        seen.add(code)
        todo += [c for c in code.co_consts if isinstance(c, types.CodeType)]
        for ins in dis.get_instructions(code):
            if ins.opname not in ("LOAD_GLOBAL", "LOAD_NAME"):
                continue
            name = ins.argval
            if name in space:
                target = space[name]
                if isinstance(target, types.FunctionType) and target.__code__ not in seen:
                    todo.append(target.__code__)
                elif isinstance(target, dict):
                    todo += [v.__code__ for v in target.values() if isinstance(v, types.FunctionType)]
            elif not hasattr(builtins, name):
                missing.add(name)
    return missing


@pytest.mark.parametrize("module, rule", RULES, ids=["%s:%s" % mr for mr in RULES])
def test_a_module_cut_to_one_rule_defines_every_global_its_adapter_can_load(module, rule):
    text = export._without_product_word(adapters.adapter_modules()[module])
    body = export._pruned(export._cut_to_rules(text, {rule}), {"ADAPTERS", "NEEDS"})
    space, whole = {}, {}
    exec(compile(body, module, "exec"), space)
    exec(compile(text, module, "exec"), whole)
    assert list(space["ADAPTERS"]) == [rule] and space["ADAPTERS"][rule].__name__ == whole["ADAPTERS"][rule].__name__
    assert _globals_reached(space["ADAPTERS"][rule], space) == set()


def test_every_refs_lookup_of_an_adapter_names_its_function_as_a_constant_in_the_same_top_level_function():
    """``named`` (export.py:938) keeps a reference helper only when a string of a kept adapter names it; ``ctx["refs"][x]`` and
    ``x in ctx["refs"]`` must therefore name ``x`` as a constant inside the function that looks it up (a computed name would be pruned silently,
    and counts.py's ``"set_regions" in ctx["refs"]`` would then fall back to no sizes at exit 0)."""
    found = []
    for module, text in sorted(adapters.adapter_modules().items()):
        for top in ast.parse(text).body:
            for n in ast.walk(top):
                refs = None
                if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Subscript) and isinstance(n.value.slice, ast.Constant) and n.value.slice.value == "refs":
                    refs = n.slice
                elif isinstance(n, ast.Compare) and any(isinstance(c, ast.Subscript) and isinstance(c.slice, ast.Constant) and c.slice.value == "refs"
                                                        for c in n.comparators):
                    refs = n.left
                if refs is None:
                    continue
                found.append((module, getattr(top, "name", None), getattr(refs, "value", None)))
                assert isinstance(top, ast.FunctionDef) and isinstance(refs, ast.Constant) and isinstance(refs.value, str), (module, ast.dump(refs))
    assert sorted(found) == [("bins", "_bin", "bin_index"), ("counts", "order_levels_adapter", "set_regions"),
                             ("counts", "order_levels_adapter", "set_regions"), ("stats", "_scaling", "pooled_reference")], found


# --- 2: what the cut does to a value that is not a bare name -----------------------------------------------------------------------------

def _cut_value(body, rule):
    tree = ast.parse(export._cut_to_rules(body, {rule}))
    node = next(n for n in tree.body if isinstance(n, ast.Assign) and n.targets[0].id == "ADAPTERS")
    return ast.unparse(node.value)


def test_finding_a_cut_keeps_the_text_of_a_string_inside_an_adapter_value():
    body = 'NEEDS = {"a@1": (), "b@1": ()}\nADAPTERS = {\n    "a@1": _make("x  y"),\n    "b@1": _make("z"),\n}\n'
    assert _cut_value(body, "a@1") == "{'a@1': _make('x  y')}"


def test_a_comment_inside_a_value_is_no_silent_change_after_the_cut():
    body = 'NEEDS = {"a@1": (), "b@1": ()}\nADAPTERS = {\n    "a@1": _pick(_one,  # the first\n                 _two),\n    "b@1": _three,\n}\n'
    try:
        got = _cut_value(body, "a@1")
    except SyntaxError:
        return                                   # loud: an export would raise, never print another script
    assert got == "{'a@1': _pick(_one, _two)}"

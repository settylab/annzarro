"""Review probes (round 6, safety family) of the export: the round-6 inputs (a hostile subset balance and where, a group key with every
control character in a stored ``visible`` and in the data, hostile thresholds and stored levels, a text colour of ``Infinity``) keep the script
printable ASCII, deterministic and spec text inside the data literals; what a run prints and writes stays ASCII and names stops by class only.
A failure is a finding."""
import json

import numpy as np
import pandas as pd
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run, run
from annzarro.tests.agent.plotspec.test_export_script_safety import MARK, leaks

DATASET = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}
NASTY = MARK + '"\'\n\r  \x00\x01\x1f\x7f\\"""\'\'\'#{x}%s); import os #\\'
CONTROL = "".join(chr(i) for i in range(1, 32)) + "\x7f "
CTRL_KEY = "c:" + MARK + CONTROL
MASKED = cm.embedding_masked()["document"]["view"]["layout"]["panelConfigs"]
B = "cell-grouping-b"


def not_ascii(text):
    return [(n, hex(ord(ch))) for n, line in enumerate(text.split("\n"), 1) for ch in line if not (" " <= ch <= "~")]


def gid(value):
    return "g:" + json.dumps([value], separators=(",", ":"), ensure_ascii=False)


def _visible_ctrl():
    configs = dict(MASKED)
    configs[B] = dict(MASKED[B], visible={"mode": "except", "keys": [[gid(CTRL_KEY)], [CTRL_KEY]]})
    return configs


VARIANTS = {
    "subset_balance": (MASKED, {"n": 500, "seed": 3, "balance": NASTY}),
    "subset_balance_null_n": (MASKED, {"n": None, "seed": 3, "balance": NASTY}),
    "subset_where": (MASKED, {"n": 500, "seed": 3, "where": [{"column": NASTY, "op": "=", "value": NASTY}]}),
    "visible_control_key": (_visible_ctrl(), None),
    "thresholds": ({"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "histogram",
                                     "x": cm.source("measure", method="manual", thresholds=[1, NASTY, 1e308, 10 ** 400, -0.0])}}, None),
    "stored_levels": ({"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "bar",
                                        "x": {"source": cm.obs("with_na"), "levels": [CTRL_KEY, "c:" + NASTY], "rest": "other"}}}, None),
}


def spec_and_text(name):
    configs, subset = VARIANTS[name]
    spec = build(cm.panel_set("r6" + name, configs, subset), dataset=DATASET)
    return spec, adapters.full_script(spec, limit=10 ** 8)


@pytest.mark.parametrize("name", sorted(VARIANTS))
def test_round6_hostile_spec_values_stay_in_the_literals_and_the_script_is_ascii_and_stable(name):
    spec, first = spec_and_text(name)
    _, second = spec_and_text(name)
    assert first == second
    assert not_ascii(first) == []
    compile(first, name, "exec")
    assert leaks(first, spec) == []
    assert MARK in "".join(line for line in first.split("\n") if line.startswith(("SPEC = json.loads(", "VIRTUAL = json.loads(")))


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("review6_safety") / "plot.zarr"))


@needs_run
@pytest.mark.parametrize("name", sorted(VARIANTS))
def test_round6_hostile_spec_values_print_nothing_but_ascii_and_never_the_spec_text(name, tmp_path, store_path):
    spec, text = spec_and_text(name)
    done, numbers, _ = run(text, tmp_path, "--numbers", "x", store=store_path)
    assert done.returncode == 0, done.stderr[-2000:]
    assert not_ascii(done.stdout) == [] and not_ascii(done.stderr) == [], (done.stdout[-300:], done.stderr[-600:])
    assert MARK not in done.stdout and MARK not in done.stderr, done.stderr[-600:]
    raw = (tmp_path / "o" / "numbers.json").read_bytes()
    assert all(0x20 <= b <= 0x7e or b == 0x0a for b in raw)


def _store(root, columns):
    import anndata
    import scipy.sparse as sp
    data = st.make_data(st.SEED)
    obs = pd.DataFrame(columns, index=[f"cell_{i:04d}" for i in range(st.N_OBS)])
    a = anndata.AnnData(X=sp.csr_matrix((st.N_OBS, 3), dtype=np.float32), obs=obs, obsm={"X_umap": data.obsm["X_umap"]})
    path = str(root / "r6.zarr")
    a.write_zarr(path)
    return path


CTRL_VALUES = ["ok"] + [MARK + chr(i) for i in range(1, 32)] + [MARK + "\x7f ", MARK + CONTROL]


@pytest.fixture(scope="module")
def ctrl_store(tmp_path_factory):
    codes = np.arange(st.N_OBS) % len(CTRL_VALUES)
    return _store(tmp_path_factory.mktemp("review6_ctrl"), {"hostile": pd.Categorical.from_codes(codes, categories=CTRL_VALUES)}), codes


def _outer(count):
    C = "cell-grouping-c"
    out = {"cell-grouping-h": {"id": "cell-grouping-h", "version": 1, "partitionings": [{"source": cm.obs("hostile")}]},
           C: {"id": C, "version": 1, "partitionings": [{"source": {"type": "cell-group", "key": "cell-grouping-h"}}]}}
    if count:
        out["cell-count-a"] = {"id": "cell-count-a", "version": 1, "mode": "bar", "x": {"source": {"type": "cell-group", "key": C}}}
    else:
        out["cell-plot-a"] = {"id": "cell-plot-a", **cm.umap(color={"type": "cell-group", "key": C})}
    return out


@needs_run
@pytest.mark.parametrize("count", [False, True], ids=["plot", "count"])
def test_every_control_character_in_a_group_key_has_the_page_id_and_is_written_as_ascii_escapes(count, tmp_path, ctrl_store):
    """N3: the id is computed at run time (_group_level_id, json.dumps ensure_ascii=False) and reaches only numbers.json, whose json.dump
    escapes it to ASCII; nothing printed holds the key."""
    path, codes = ctrl_store
    text = adapters.full_script(build(cm.panel_set("r6ctrl", _outer(count)), dataset=DATASET), limit=10 ** 8)
    assert MARK not in text and not_ascii(text) == []
    done, numbers, _ = run(text, tmp_path, "--numbers", "x", "--strict", store=path)
    assert done.returncode == 0, done.stderr[-2000:]
    assert not_ascii(done.stdout) == [] and not_ascii(done.stderr) == [] and MARK not in done.stdout + done.stderr
    raw = (tmp_path / "o" / "numbers.json").read_bytes()
    assert all(0x20 <= b <= 0x7e or b == 0x0a for b in raw)
    groups = numbers["cell-grouping-c#groups"]["groups"]
    assert sorted(groups) == sorted(gid("c:" + v) for v in CTRL_VALUES)
    if count:
        assert sorted(numbers["cell-count-a#counts"]["counts"]) == sorted(int((codes == i).sum()) for i in range(len(CTRL_VALUES)))


def _no_constant(name):
    raise ValueError("a bare JSON constant: " + name)


#: Text colours as the page reads them with parseFloat (a prefix: "Infinity12" is Infinity). Every value is distinct, so anndata keeps the
#: column as text and does not write it as a categorical (strings_to_categoricals converts a column with repeated values).
INF_TEXT = {"all_infinity": lambda i: ("Infinity", "-Infinity", "+Infinity", " Infinity")[i % 4] + str(i),
            "half": lambda i: ("Infinity" if i % 2 else "w") + str(i),
            "inf_nan_words": lambda i: ("inf", "nan", "-inf", "NaN", "infinity")[i % 5] + str(i)}


@needs_run
@pytest.mark.parametrize("kind", sorted(INF_TEXT))
def test_a_text_colour_of_infinity_words_is_a_named_stop_or_categories_and_everything_written_is_ascii(kind, tmp_path_factory):
    values = INF_TEXT[kind]
    column = np.array([values(i) for i in range(st.N_OBS)], dtype=object)
    folder = tmp_path_factory.mktemp("review6_inf_" + kind)
    path = _store(folder, {"txt": column})
    text = adapters.full_script(build(cm.panel_set("r6inf", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(color=cm.obs("txt"))}}),
                                      dataset=DATASET), limit=10 ** 8)
    done, numbers, _ = run(text, folder, "--numbers", "x", store=path)
    assert done.returncode == 0, done.stderr[-2000:]
    assert not_ascii(done.stdout) == [] and not_ascii(done.stderr) == []
    raw = (folder / "o" / "numbers.json").read_bytes()
    assert all(0x20 <= b <= 0x7e or b == 0x0a for b in raw)
    json.loads(raw, parse_constant=_no_constant)          # strict JSON: no bare Infinity or NaN (the script dumps with allow_nan=False)
    stopped = [line for line in done.stderr.splitlines() if line.startswith("not computed: ")]
    if kind == "all_infinity":
        assert any("TextColourReadAsNumbers" in line for line in stopped), done.stderr[-800:]
        assert numbers["cell-plot-a#mask"] is None
    else:
        assert not any("TextColourReadAsNumbers" in line for line in stopped), done.stderr[-800:]
        assert numbers["cell-plot-a#mask"] is not None and numbers["cell-plot-a#mask"]["drawn"] == st.N_OBS


def test_finding_no_docstring_of_an_embedded_adapter_function_is_a_fragment():
    """a2b086977 cut docstrings at their first colon, not their first sentence: a docstring copied into the script that ends in ':' or leaves a
    parenthesis or a pair of double backticks open is a fragment. Lists them by module and function."""
    import ast
    broken = []
    for module, text in sorted(adapters.adapter_modules().items()):
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.FunctionDef) and ast.get_docstring(node) is not None:
                doc = ast.get_docstring(node).strip()
                if doc.endswith(":") or doc.count("(") != doc.count(")") or doc.count("``") % 2:
                    broken.append(module + "." + node.name)
    assert broken == [], broken

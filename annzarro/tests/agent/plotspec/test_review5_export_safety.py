"""Review probes (round 5, safety family) of the export: the outer grouping's ``g:`` ids (export.py ``_group_level_id``, json.dumps with
ensure_ascii=False) and hostile category text. The script must stay printable ASCII and deterministic, its printed lines and numbers.json
ASCII, and a key it cannot write is the named stop GroupKeyNotCarried with no data in what is printed. A failure is a finding."""
import json

import numpy as np
import pandas as pd
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run, run

DATASET = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}
B, C = "cell-grouping-b", "cell-grouping-c"
# values a category may hold: quotes, a triple quote, a backslash, '#', DEL, a BOM, U+2028, an emoji, a non-ASCII letter
HOSTILE = ['\u00e9t\u00e9', '"""', 'a"b\'c', 'back\\slash', '#x', 'del\x7f', '\ufeffbom', 'ls\u2028x', 'smile\U0001F600', "'''", "plain"]
BAD = "line\nbreak"


def gid(value):
    return "g:" + json.dumps(["c:" + value], separators=(",", ":"), ensure_ascii=False)


def make_store(root, values):
    import anndata
    import scipy.sparse as sp
    data = st.make_data(st.SEED)
    codes = np.arange(st.N_OBS) % len(values)
    obs = pd.DataFrame({"hostile": pd.Categorical.from_codes(codes, categories=values)}, index=[f"cell_{i:04d}" for i in range(st.N_OBS)])
    a = anndata.AnnData(X=sp.csr_matrix((st.N_OBS, 3), dtype=np.float32), obs=obs, obsm={"X_umap": data.obsm["X_umap"]})
    path = str(root / "hostile.zarr")
    a.write_zarr(path)
    return path, codes


@pytest.fixture(scope="module")
def hostile_store(tmp_path_factory):
    return make_store(tmp_path_factory.mktemp("review5_hostile"), HOSTILE)


@pytest.fixture(scope="module")
def bad_store(tmp_path_factory):
    return make_store(tmp_path_factory.mktemp("review5_bad"), ["ok", BAD])


def not_ascii(text):
    return [(n, hex(ord(ch))) for n, line in enumerate(text.split("\n"), 1) for ch in line if not (" " <= ch <= "~")]


def grp(gid_, parts, **extra):
    return {"id": gid_, "version": 1, "partitionings": [{"source": s} for s in parts], **extra}


def configs(visible=None, count=False):
    outer = grp(C, [{"type": "cell-group", "key": B}], **({"visible": visible} if visible else {}))
    out = {B: grp(B, [{"type": "obs", "key": "hostile"}]), C: outer}
    if count:
        out["cell-count-a"] = {"id": "cell-count-a", "version": 1, "mode": "bar", "x": {"source": {"type": "cell-group", "key": C}}}
    else:
        out["cell-plot-a"] = {"id": "cell-plot-a", **cm.umap(color={"type": "cell-group", "key": C})}
    return out


def script_of(cfg):
    return adapters.full_script(build(cm.panel_set("r5", cfg), dataset=DATASET), limit=10 ** 8)


VIS = {"mode": "except", "keys": [[gid(v)] for v in HOSTILE[:9]]}


@pytest.mark.parametrize("visible", [None, VIS], ids=["plain", "hostile-visible"])
def test_the_script_of_unicode_and_hostile_group_keys_is_printable_ascii_and_byte_identical(visible):
    first, second = script_of(configs(visible)), script_of(configs(visible))
    assert first == second
    assert not_ascii(first) == []
    compile(first, "export.py", "exec")
    plain = script_of(configs()).split("\n")
    changed = [line[:12] for line, base in zip(first.split("\n"), plain) if line != base]
    assert len(first.split("\n")) == len(plain) and set(changed) <= {"# document h", "SPEC = json."}, changed


def runtime():
    """GroupKeyNotCarried and _group_level_id as the script defines them (they live in the generated runtime)."""
    import ast
    tree = ast.parse(script_of(configs()))
    keep = [n for n in tree.body if getattr(n, "name", None) in ("GroupKeyNotCarried", "_group_level_id")]
    assert len(keep) == 2
    ns = {"json": json}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "rt", "exec"), ns)
    return ns


def test_the_stop_text_of_a_key_that_has_no_id_holds_no_data():
    ns = runtime()
    with pytest.raises(ns["GroupKeyNotCarried"]) as caught:
        ns["_group_level_id"](["c:line\ud800break"])
    assert "line" not in str(caught.value) and "break" not in str(caught.value)
    for key in (["c:\ud800"], [5], "c:a", [["c:a"]], [None]):
        with pytest.raises(ns["GroupKeyNotCarried"]):
            ns["_group_level_id"](key)
    assert ns["_group_level_id"](["c:\u2028\x7f\ufeff\U0001F600\"\\"]) == 'g:["c:\u2028\x7f\ufeff\U0001F600\\"\\\\"]'


@needs_run
@pytest.mark.parametrize("count", [False, True], ids=["plot", "count"])
def test_unicode_group_ids_are_the_products_and_everything_printed_is_ascii(tmp_path, hostile_store, count):
    path, codes = hostile_store
    done, numbers, _ = run(script_of(configs(VIS, count=count)), tmp_path, "--numbers", "x", store=path)
    assert done.returncode == 0, done.stderr[-2000:]
    assert not_ascii(done.stdout) == [] and not_ascii(done.stderr) == [], (done.stdout[-300:], done.stderr[-600:])
    raw = (tmp_path / "o" / "numbers.json").read_bytes()
    assert all(0x20 <= b <= 0x7e or b == 0x0a for b in raw)
    groups = numbers[C + "#groups"]
    assert groups is not None, done.stderr[-600:]
    assert sorted(groups["groups"]) == sorted(gid(v) for v in HOSTILE), groups["groups"]
    kept = [v for v in HOSTILE[9:]]
    if count:
        got = numbers["cell-count-a#counts"]["counts"]
        assert sorted(got) == sorted(int((codes == HOSTILE.index(v)).sum()) for v in kept), got
    else:
        assert numbers["cell-plot-a#mask"]["drawn"] == sum(int((codes == HOSTILE.index(v)).sum()) for v in kept)


@needs_run
def test_a_key_with_a_control_character_is_carried_with_the_page_id_and_everything_printed_is_ascii(tmp_path, bad_store):
    """Round 6 (N3): a control character is escaped alike by JSON.stringify and json.dumps, so the key is carried, not stopped; only a lone
    surrogate is the stop GroupKeyNotCarried (test_the_stop_text_of_a_key_that_has_no_id_holds_no_data)."""
    path, codes = bad_store
    done, numbers, _ = run(script_of(configs()), tmp_path, "--numbers", "x", store=path)
    assert done.returncode == 0, done.stderr[-2000:]
    assert "GroupKeyNotCarried" not in done.stderr, done.stderr[-800:]
    assert not_ascii(done.stdout) == [] and not_ascii(done.stderr) == []
    assert numbers["cell-plot-a#mask"]["drawn"] == st.N_OBS
    assert sorted(numbers[C + "#groups"]["groups"]) == sorted(gid(v) for v in ["ok", BAD])


def test_finding_a_key_with_a_control_character_has_the_page_id():
    """level-id.js groupLevelId is ``g:`` + JSON.stringify(key); node prints ``["c:line\\nbreak\\u0001"]`` and json.dumps writes the same
    escapes (\\b \\f \\n \\r \\t, lowercase \\u00xx), so a control character is carried (only a lone surrogate differs: JSON.stringify
    escapes it, json.dumps with ensure_ascii=False does not, and stays the stop GroupKeyNotCarried)."""
    ns = runtime()
    assert ns["_group_level_id"](["c:line\nbreak\x01"]) == 'g:["c:line\\nbreak\\u0001"]'

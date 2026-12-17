"""Review probes (tool round 8, area D: the bound on what is sent, the error count, the changed tests) at bed56333c. A test named
``test_defect_*`` asserts the correct behaviour and FAILS on the defect it names; ``test_holds_*`` records a property that was checked and held.
Synthetic data only (the plot-spec test store; names like SAMPLE03_PATIENT12_AAACCTGAGAAACCAT-1)."""
import json
import logging
import os
import random
import threading
from types import SimpleNamespace

import pytest

from annzarro.agent.plotspec import answer as answer_module
from annzarro.agent.plotspec.answer import MAX_ANSWER_BYTES, plot_spec
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module

ASTRAL = "\U0001d4c1"


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory):
    """A data directory holding the fixture store as ``a.zarr`` and a link to it under a long astral name (a dataset as the page names it)."""
    base = tmp_path_factory.mktemp("probe_tool8_wire") / "data"
    base.mkdir()
    real = store_module.make_store(base / "a.zarr")
    link = "SAMPLE03_" + ASTRAL * 60 + ".zarr"                 # 9 + 240 + 5 = 254 bytes: one file name
    os.symlink(real, base / link)
    return str(base), os.path.realpath(str(real)), link


def _tool(monkeypatch, config, grant, real, dataset):
    from annzarro.server.agent import datasets, tools
    monkeypatch.setattr(tools, "_need_allowed", lambda ctx: None)
    monkeypatch.setattr(tools, "_in_scope", lambda ctx, args: real)
    monkeypatch.setattr(tools, "_log", lambda *a, **k: None)
    monkeypatch.setattr(datasets, "values_allowed", lambda *a: True)
    return SimpleNamespace(config=config, grant=grant, dataset=dataset, user_name=None, user="u")


def _keyed(n, key):
    return case_module.panel_set("p", {f"cell-plot-{i}": {"id": f"cell-plot-{i}", **case_module.umap(color={"type": "obs", "key": key})}
                                       for i in range(n)})


# ---- (6) the measure is taken before ``datasets.for_agent`` --------------------------------------------------------------------

def test_defect_for_agent_grows_the_body_past_the_bound(data_dir, monkeypatch):
    """tools.py:337 measures with ``mcp.wire_size`` BEFORE mcp.py:57 rewrites server paths (``for_agent``). A real path of a dataset is
    rewritten to the agent's name of it; a link with a long name to a dataset at a short real path makes that name longer than the path,
    so the body grows after it was measured. Every n below gives an answer the cut left whole or cut; each body must be at most the bound."""
    from annzarro.server.agent import datasets, mcp, tools
    base, real, link = data_dir
    config = {"data_dir": base}
    grant = {"id": "g", "datasets": [link], "scopes": {}}
    assert datasets.names(config, None, grant)[link] == link                       # control: the agent's name is the link's long name
    ctx = _tool(monkeypatch, config, grant, real, link)
    over = []
    for n in range(4, 40, 3):                                                          # chosen: from small answers to ones the cut shortens
        answer = tools.plot_spec(ctx, {"set": _keyed(n, real), "numbers": False})
        measured = mcp.wire_size(answer)
        assert measured <= MAX_ANSWER_BYTES                                           # control: the measure the cut used holds
        body = mcp._tool_result(1, json.loads(json.dumps(answer)), ctx=ctx).get_data()
        if len(body) > MAX_ANSWER_BYTES:
            over.append((n, measured, len(body)))
    assert over == [], f"(n, wire_size measured, body sent) over {MAX_ANSWER_BYTES}: {over}"


# ---- (6) the id is outside the measure ----------------------------------------------------------------------------------------

def _handle(monkeypatch, message, payload):
    """``mcp.handle`` for ``message`` with the tool answering ``payload`` (the grant and its context stood in: no grant, so no rewrite)."""
    import flask
    from annzarro.server.agent import mcp
    monkeypatch.setattr(mcp, "_context", lambda: SimpleNamespace(grant=None, config={}))
    monkeypatch.setattr(mcp.tools, "call", lambda ctx, name, args: payload)
    app = flask.Flask("probe_tool8")
    with app.test_request_context("/mcp", method="POST", data=json.dumps(message, ensure_ascii=False).encode("utf-8"),
                                  content_type="application/json"):
        return mcp.handle()


@pytest.mark.parametrize("rid", ["i" * 300000, ASTRAL * 30000], ids=["ascii-300000", "astral-30000"])
def test_defect_a_long_jsonrpc_id_puts_the_body_past_the_bound(data_dir, monkeypatch, rid):
    """mcp.py:86-88 accepts any string id (the request may be 1 MiB); ``wire_size`` (mcp.py:48-52) counts it as WIRE_MARGIN (256) bytes.
    An astral id is 4 bytes a character in the request and 12 in the reply (ensure_ascii). The answer is one the cut fit as measured."""
    from annzarro.server.agent import mcp
    _, real, _ = data_dir
    answer = plot_spec(real, _keyed(400, "population"), numbers=False, measure=mcp.wire_size)
    assert mcp.wire_size(answer) <= MAX_ANSWER_BYTES                                  # control
    reply = _handle(monkeypatch, {"jsonrpc": "2.0", "id": rid, "method": "tools/call", "params": {"name": "plot_spec", "arguments": {}}}, answer)
    body = reply.get_data()
    assert reply.status_code == 200 and json.loads(body)["id"] == rid                 # the id was accepted and is echoed
    assert len(body) <= MAX_ANSWER_BYTES, f"body {len(body)} for an id of {len(rid)} characters (measured {mcp.wire_size(answer)})"


# ---- (7) part as ``_whole`` ---------------------------------------------------------------------------------------------------

def _strict(text):
    def refuse(constant):
        raise ValueError(f"not JSON: {constant}")
    return json.loads(text, parse_constant=refuse)


@pytest.mark.parametrize("key", ["part", "n"])
@pytest.mark.parametrize("value", [float("nan"), float("inf")], ids=["nan", "inf"])
def test_defect_a_non_finite_subset_value_makes_the_reply_not_json(data_dir, monkeypatch, key, value):
    """build.py:183 (``part = _whole(part)``) keeps a float that is not whole as given; ``_whole`` (build.py:151) keeps NaN and infinity, and
    ``mcp._body`` (mcp.py:36) writes them as ``NaN``/``Infinity``: not JSON (RFC 8259; a JavaScript client's JSON.parse throws). At 71fe222e0
    ``part`` NaN was dropped with ``subset_value_dropped``; ``n`` NaN is older. The JSON-RPC request carries NaN: Python's json.loads reads it."""
    from annzarro.server.agent import mcp
    base, real, link = data_dir
    ctx = _tool(monkeypatch, {"data_dir": base}, {"id": "g", "datasets": [link], "scopes": {}}, real, link)
    from annzarro.server.agent import tools
    document = case_module.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap()}}, subset={"n": 3000, "seed": 7, key: value})
    request = json.loads(json.dumps({"set": document}))                                # NaN survives the request's parse
    answer = tools.plot_spec(ctx, {"set": request["set"], "numbers": False})
    body = mcp._tool_result(1, answer).get_data()
    try:
        _strict(body)
    except ValueError as error:
        pytest.fail(f"the reply for subset {key}={value!r} is not JSON: {error}")


@pytest.mark.parametrize("value", [False, None, "", [], {}], ids=["false", "null", "empty-string", "empty-list", "empty-object"])
def test_defect_a_falsy_part_the_server_refuses_is_dropped_silently(data_dir, value):
    """build.py:182 ``if part:`` skips every falsy part. The server (core/subset.py:317, ``_int(raw.get("part", 0), ...)``) refuses these
    five, so the answer says the default part while the page shows an error; ``n`` and ``seed`` are kept as given (``_whole``)."""
    from annzarro.core.subset import SubsetError, parse_spec
    _, real, _ = data_dir
    subset = {"n": 3000, "seed": 7, "part": value}
    with pytest.raises(SubsetError):
        parse_spec(subset)                                                             # control: the server refuses this subset
    answer = plot_spec(real, case_module.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap()}}, subset=subset), numbers=False)
    written = answer["view"]["subset"]
    marked = [f for f in answer["findings"] if f.get("code") == "subset_value_dropped" or "part" in str(f.get("message", ""))]
    assert "part" in written or marked, f"part={value!r}: the answer's subset is {written} with no finding"


# ---- (7) errors_total through every cut -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("scale", [1, 16, 32, 100, 300, 1000])
def test_holds_errors_total_is_1000_at_every_cut_level(data_dir, scale):
    """1,000 panels each with a missing column: the check lists 25 and notes 975. Measures scaled to force every cut level down to the
    minimal answer: the count of errors the answer gives is 1,000 at each."""
    _, real, _ = data_dir
    document = case_module.panel_set("p", {f"cell-plot-{i}": {"id": f"cell-plot-{i}", **case_module.umap(color={"type": "obs", "key": f"no_such_{i}"})}
                                           for i in range(1000)})
    answer = plot_spec(real, document, numbers=False, measure=lambda a: answer_module._size(a) * scale)
    assert answer_module._size(answer) * scale <= MAX_ANSWER_BYTES or answer.get("left_out") == ["answer"]       # the minimal answer is fixed in size
    assert answer_module._error_count(answer) == 1000, (scale, answer.get("errors_total"), answer.get("left_out"))
    if answer.get("left_out") and "findings" in answer["left_out"]:
        assert answer["errors_total"] == 1000


# ---- (6) the measure is per call --------------------------------------------------------------------------------------------------

def test_holds_the_measure_is_reset_after_a_raise_and_not_seen_by_another_thread(data_dir):
    _, real, _ = data_dir
    seen = []

    def measure(answer):
        seen.append(answer_module._MEASURE.get() is measure)
        raise KeyError("probe")                                                          # not one of _MEASURE_ERRORS: it escapes
    with pytest.raises(KeyError):
        plot_spec(real, _keyed(1, "population"), numbers=False, measure=measure)
    assert seen and all(seen) and answer_module._MEASURE.get() is answer_module._size
    other = []
    gate = threading.Event()

    def slow(answer):
        other.append(answer_module._MEASURE.get() is slow)
        gate.wait(5)
        return answer_module._size(answer)
    worker = threading.Thread(target=lambda: plot_spec(real, _keyed(1, "population"), numbers=False, measure=slow))
    worker.start()
    for _ in range(200):
        if other:
            break
        threading.Event().wait(0.05)
    assert answer_module._MEASURE.get() is answer_module._size                         # this thread does not see the worker's measure
    gate.set()
    worker.join(30)
    assert other and other[0]


# ---- (8) the changed tests ------------------------------------------------------------------------------------------------------

def test_holds_most_name_fuzz_cases_are_stored():
    """``name_failures`` (test_redact_fuzz.py) skips a case the store refuses (``_answers`` raises InputError -> ``continue``) and asserts
    only how many PLANTED a name, not how many were stored. Replays its random sequence for CASES and counts the stored ones."""
    from annzarro.tests.agent.plotspec import test_redact_fuzz as fuzz
    import tempfile
    rng = random.Random(fuzz.SEED)
    names = fuzz.make_names(rng)
    stored = planted_and_stored = 0
    with tempfile.TemporaryDirectory() as tmp:
        path = store_module.make_store(os.path.join(tmp, "plot.zarr"))
        for _ in range(fuzz.CASES):
            document, written = fuzz._document_and_strings(rng, lambda r: r.choice(names))
            rng.random()
            try:
                store_module.store_set(path, document)
            except Exception:
                continue
            stored += 1
            planted_and_stored += bool(written)
    print(f"name fuzz: {stored} of {fuzz.CASES} stored, {planted_and_stored} stored with a planted name")
    assert planted_and_stored >= fuzz.CASES * 0.8, (stored, planted_and_stored)


def test_holds_the_prefix_control_bites_on_the_prefix_rule(monkeypatch):
    """The cut control (``..when_the_trailing_part_and_the_cut_forms_are_not_withheld``) must report leaks BECAUSE of the prefix rule: with the
    rule degenerate (PREFIX_LEN past every name: a prefix is the whole name) the same mutated run reports (almost) none."""
    from annzarro.agent.plotspec import redact as redact_module
    from annzarro.tests.agent.plotspec import test_redact_fuzz as fuzz
    import tempfile
    monkeypatch.setattr(redact_module, "_trim_cut", lambda s, heads: s)
    monkeypatch.setattr(redact_module, "cut_forms", lambda s: set())
    with tempfile.TemporaryDirectory() as tmp:
        path = store_module.make_store(os.path.join(tmp, "plot.zarr"))
        with_rule = fuzz.cut_failures(path, monkeypatch, fuzz.CUT_CASES)
        monkeypatch.setattr(fuzz, "PREFIX_LEN", 10 ** 6)
        without_rule = fuzz.cut_failures(path, monkeypatch, fuzz.CUT_CASES)
    print(f"cut control: {len(with_rule)} with the prefix rule, {len(without_rule)} without")
    assert len(with_rule) >= 10 and len(without_rule) <= len(with_rule) // 4, (len(with_rule), len(without_rule), without_rule[:3])

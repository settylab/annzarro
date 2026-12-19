"""Review probes (tool round 9, area D: the wire bound after ``for_agent``, the id cap, non-finite numbers, the name budget) at 9067ab435.
A test named ``test_defect_*`` asserts the correct behaviour and FAILS on the defect it names; ``test_holds_*`` records a property that was
checked and held. Synthetic data only (the plot-spec test store; names like SAMPLE03_PATIENT12_...)."""
import copy
import json
import math
import os

import pytest

from annzarro.agent.plotspec.answer import MAX_ANSWER_BYTES, plot_spec
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module
from annzarro.tests.agent.plotspec.test_review_probe_tool8_wire import ASTRAL, _handle, _keyed, _quiet, _strict, _tool  # noqa: F401


@pytest.fixture(scope="module")
def dirs(tmp_path_factory):
    """``a.zarr``; a link to it under one long astral file name; a link two folders deep under long astral names (the agent's name of the
    dataset is about 500 bytes, its real path much shorter)."""
    base = tmp_path_factory.mktemp("probe_tool9_wire") / "data"
    base.mkdir()
    real = os.path.realpath(str(store_module.make_store(base / "a.zarr")))
    link = "SAMPLE03_" + ASTRAL * 60 + ".zarr"
    os.symlink(real, base / link)
    deep_dir = base / ("PATIENT12_" + ASTRAL * 60)
    deep_dir.mkdir()
    os.symlink(real, deep_dir / link)
    deep = os.path.join(deep_dir.name, link)
    return str(base), real, link, deep


def _variant(kind, n, real):
    """A set of ``n`` panels that writes the real path of the dataset in the place ``kind`` names."""
    if kind == "colour-key":                                                    # round 8's input
        return _keyed(n, real)
    configs = {}
    for i in range(n):
        c = {"id": f"cell-plot-{i}", **case_module.umap(color={"type": "obs", "key": real + f"/obs/k{i}"})}
        c["title"] = f"{real} title {i}"                                       # free text
        c[real + f"/k{i}"] = 1                                                 # a key that holds the path (unknown key: a finding names it)
        c["hideNaN"] = real                                                    # a wrong-typed value: the finding's value is the path
        configs[f"cell-plot-{i}"] = c
    doc = case_module.panel_set(real, configs)
    return doc


@pytest.mark.parametrize("kind, who", [("colour-key", "link"), ("colour-key", "deep"), ("everywhere", "link"), ("everywhere", "deep")])
def test_holds_the_body_sent_is_within_the_bound_after_for_agent(dirs, monkeypatch, kind, who):
    """mcp.py:60 ``wire_size(payload, ctx)`` applies ``_for_agent`` as mcp.py:64 does. Across n from small answers to ones the cut shortens,
    the body sent (id of 256 ASCII characters, the most MAX_ID allows) is at most the bound."""
    from annzarro.server.agent import datasets, mcp, tools
    base, real, link, deep = dirs
    name = link if who == "link" else deep
    config = {"data_dir": base}
    grant = {"id": "g", "datasets": [name], "scopes": {}}
    assert len(datasets.names(config, None, grant)[name].encode()) > len(real.encode())    # control: the agent's name is longer than the path
    ctx = _tool(monkeypatch, config, grant, real, name)
    over, cut, rewritten = [], 0, 0
    for n in range(4, 64, 3):
        answer = tools.plot_spec(ctx, {"set": _variant(kind, n, real), "numbers": False})
        cut += bool(answer.get("truncated") or answer.get("left_out"))
        sent = json.loads(json.dumps(answer))
        body = mcp._tool_result("i" * 256, sent, ctx=ctx).get_data()
        rewritten += real.encode() not in body and json.dumps(real)[1:-1].encode() not in body
        if len(body) > MAX_ANSWER_BYTES:
            over.append((n, mcp.wire_size(answer, ctx), len(body)))
    assert cut >= 3, f"control: only {cut} answers were cut, the boundary is not reached"
    assert rewritten >= 15, f"control: the path was rewritten in only {rewritten} replies"
    assert over == [], f"(n, wire_size, body) over {MAX_ANSWER_BYTES}: {over}"


# ---- the id cap counts characters; the reply writes bytes (ensure_ascii) ---------------------------------------------------------

def _padded():
    """A payload whose ``wire_size`` is exactly the bound: what the final cut may return."""
    from annzarro.server.agent import mcp
    k = (MAX_ANSWER_BYTES - mcp.wire_size({"pad": ""})) // 2             # the payload is written twice (text and structuredContent)
    payload = {"pad": "x" * k}
    assert MAX_ANSWER_BYTES - 2 < mcp.wire_size(payload) <= MAX_ANSWER_BYTES
    return payload


@pytest.mark.parametrize("rid", ["i" * 256, 10 ** 255, -(10 ** 254), '"' * 129, "\\" * 129],
                         ids=["ascii-256", "int-256-digits", "negative-int-256", "quote-129", "backslash-129"])
def test_defect_an_id_within_max_id_characters_puts_the_body_past_the_bound(dirs, monkeypatch, rid):
    """mcp.py:103 caps ``len(str(rid))`` at MAX_ID=256 CHARACTERS; mcp.py:37 writes the id ``ensure_ascii`` (an astral character 12 bytes, a quote
    or backslash 2, a control character 6); wire_size (mcp.py:60) reserves WIRE_MARGIN=256 bytes + the 4 of ``null``. The docstring (mcp.py:58-59)
    says the measure never under-counts for an id MAX_ID allows."""
    payload = _padded()
    reply = _handle(monkeypatch, {"jsonrpc": "2.0", "id": rid, "method": "tools/call", "params": {"name": "x", "arguments": {}}}, payload)
    body = reply.get_data()
    assert reply.status_code == 200, "control: the id is accepted"
    assert len(body) <= MAX_ANSWER_BYTES, f"body {len(body)} > {MAX_ANSWER_BYTES} (+{len(body) - MAX_ANSWER_BYTES}) for an id of {len(str(rid))} characters"


def test_defect_an_astral_id_and_a_real_cut_answer_put_the_body_past_the_bound(dirs, monkeypatch):
    """The same with a plot_spec answer the cut fit by ``wire_size``: one whose measure is within 2,800 bytes of the bound. (Replaced in round 10: the
    id is now capped by its written length, so the astral id of the round 9 probe is refused and the id of 129 quotes (260 bytes written), the longest written one the cap
    allows, is the test: see the next test for the refusal.)"""
    from annzarro.server.agent import mcp
    _, real, _, _ = dirs
    found = None
    for n in range(380, 700, 7):
        answer = plot_spec(real, _keyed(n, "population"), numbers=False, measure=mcp.wire_size)
        if 0 <= MAX_ANSWER_BYTES - mcp.wire_size(answer) < 2800:
            found = (n, answer)
            break
    assert found is not None, "control: no answer measured within 2,800 bytes of the bound"
    n, answer = found
    reply = _handle(monkeypatch, {"jsonrpc": "2.0", "id": '"' * 129, "method": "tools/call", "params": {"name": "plot_spec", "arguments": {}}}, answer)
    body = reply.get_data()
    assert reply.status_code == 200
    assert len(body) <= MAX_ANSWER_BYTES, f"n={n}: measured {mcp.wire_size(answer)}, body {len(body)} (+{len(body) - MAX_ANSWER_BYTES})"


@pytest.mark.parametrize("rid", [ASTRAL * 256, ASTRAL * 22, "\x01" * 256, "\x01" * 44, "\u00e9" * 256, '"' * 130],
                         ids=["astral-256", "astral-22", "control-256", "control-44", "e-acute-256", "quote-130"])
def test_an_id_that_is_written_longer_than_the_margin_allows_is_refused(monkeypatch, rid):
    """The cap counts the id as the reply writes it (``json.dumps``, ASCII: an astral character 12 bytes, a control character or ``é`` 6, a quote 2):
    WIRE_MARGIN + 4 bytes, the room ``wire_size`` keeps (the replacement of a request's id by ``null`` in the measure is the 4). An id over it gets no
    tool reply, so no body is sent that the measure could under-count. (Replaces the round 9 probe's acceptance of these ids: the cap is by written length.)"""
    import flask
    from annzarro.server.agent import mcp
    assert len(json.dumps(rid)) > mcp.WIRE_MARGIN + 4, "control: the id is written over the margin"
    app = flask.Flask("probe_tool10")
    with app.test_request_context("/mcp", method="POST", data=json.dumps({"jsonrpc": "2.0", "id": rid, "method": "ping"}), content_type="application/json"):
        reply = mcp.handle()
    assert reply.status_code == 400, (reply.status_code, reply.get_data()[:200])
    _strict(reply.get_data())


@pytest.mark.parametrize("raw, status", [(b'{"jsonrpc":"2.0","id":' + b"9" * 5000 + b',"method":"ping"}', 400),
                                         (b'{"jsonrpc":"2.0","id":1.5,"method":"ping"}', 400),
                                         (b'{"jsonrpc":"2.0","id":1e400,"method":"ping"}', 400),
                                         (b'{"jsonrpc":"2.0","id":NaN,"method":"ping"}', 400),
                                         (b'{"jsonrpc":"2.0","id":true,"method":"ping"}', 400),
                                         (b'{"jsonrpc":"2.0","id":' + b"9" * 256 + b',"method":"ping"}', 200),
                                         (b'{"jsonrpc":"2.0","id":' + b"9" * 257 + b',"method":"ping"}', 400)],
                         ids=["int-5000-digits", "float", "float-inf", "nan", "bool", "int-256", "int-257"])
def test_holds_other_id_forms_are_answered_or_refused_cleanly(raw, status):
    import flask
    from annzarro.server.agent import mcp
    app = flask.Flask("probe_tool9")
    with app.test_request_context("/mcp", method="POST", data=raw, content_type="application/json"):
        reply = mcp.handle()
    reply = flask.make_response(reply) if not hasattr(reply, "status_code") else reply
    assert reply.status_code == status, (reply.status_code, reply.get_data()[:200])
    _strict(reply.get_data())


# ---- NaN and infinity elsewhere than n, seed, part ------------------------------------------------------------------------------

def _set(doc, path, value):
    holder = doc
    for p in path[:-1]:
        holder = holder[p]
    holder[path[-1]] = value


POSITIONS = {
    "set-name (finding value)": ("name",),
    "panel hideNaN (finding value)": ("view", "layout", "panelConfigs", "cell-plot-a", "hideNaN"),
    "colour key (node source)": ("view", "layout", "panelConfigs", "cell-plot-a", "color", "key"),
    "colorMin (node step)": ("view", "layout", "panelConfigs", "cell-plot-a", "colorMin"),
    "subset where values": ("view", "subset", "where"),
}


def _nan_doc(position, value):
    doc = case_module.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap(color={"type": "obs", "key": "population"})}},
                                subset={"n": 3000, "seed": 7})
    path = POSITIONS[position]
    _set(doc, path, [{"col": "population", "op": "in", "values": [value]}] if path[-1] == "where" else value)
    return doc


def _non_finite(value, at=""):
    if isinstance(value, float) and not math.isfinite(value):
        return [at]
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in _non_finite(v, f"{at}/{k}")]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in _non_finite(v, f"{at}[{i}]")]
    return []


@pytest.mark.parametrize("stored", [False, True], ids=["passed", "stored"])
@pytest.mark.parametrize("values", [True, False], ids=["values", "no-values"])
@pytest.mark.parametrize("position", list(POSITIONS))
def test_defect_a_non_finite_number_elsewhere_in_the_set_makes_the_reply_not_json(dirs, monkeypatch, tmp_path, position, values, stored):
    """Round 9 marks NaN/inf in subset n, seed and part only (build.py:155-161). mcp.py:37 and :46 ``json.dumps`` allow NaN, so any other
    non-finite number the answer copies (a finding's ``value``, a node's fields, ``where`` values) is written ``NaN``: not JSON (RFC 8259)."""
    from annzarro.server.agent import datasets, mcp, tools
    base, real, link, _ = dirs
    ctx = _tool(monkeypatch, {"data_dir": base}, {"id": "g", "datasets": [link], "scopes": {}}, real, link)
    monkeypatch.setattr(datasets, "values_allowed", lambda *a: values)
    doc = json.loads(json.dumps(_nan_doc(position, float("nan"))))          # NaN survives a request's parse
    if stored:
        copy_path = os.path.realpath(str(store_module.make_store(tmp_path / "s.zarr")))
        monkeypatch.setattr(tools, "_in_scope", lambda ctx, args: copy_path)
        doc = store_module.store_set(copy_path, doc)[len("dataset:"):]       # the tool takes the bare name
    try:
        answer = tools.plot_spec(ctx, {"set": doc, "numbers": False})
    except tools.ToolError as refusal:
        # round 10: a stored set holding NaN is refused when it is read (``dataset_panel_sets._parse`` refuses the constant: "Not a panel set"), so it
        # never reaches an answer; the tool's refusal is the reply, and it is JSON too. (The round 9 probe did not catch the refusal.)
        assert stored and position != "set-name (finding value)", f"{position}: refused although the set is readable: {refusal.code}"
        answer = {"error": refusal.code, "message": refusal.message, **refusal.data}
    body = mcp._tool_result(1, answer, ctx=ctx).get_data()
    try:
        _strict(body)
    except ValueError as error:
        pytest.fail(f"{position}: the reply is not JSON ({error}); non-finite at {_non_finite(answer)[:4]}")


def test_defect_the_check_tool_reply_with_a_nan_is_not_json(dirs, monkeypatch):
    from annzarro.server.agent import mcp, tools
    base, real, link, _ = dirs
    ctx = _tool(monkeypatch, {"data_dir": base}, {"id": "g", "datasets": [link], "scopes": {}}, real, link)
    result = tools.check_panel_set(ctx, {"set": json.loads(json.dumps(_nan_doc("set-name (finding value)", float("nan"))))})
    body = mcp._tool_result(1, result, ctx=ctx).get_data()
    try:
        _strict(body)
    except ValueError as error:
        pytest.fail(f"check_panel_set reply is not JSON ({error}); non-finite at {_non_finite(result)[:4]}")


# ---- the name budget: the cached names and the indices together ------------------------------------------------------------------

@pytest.fixture
def clean_caches():
    from annzarro.agent import names_cache
    from annzarro.core import name_index
    names_cache.clear()
    name_index.clear()
    name_index.configure(None, None)
    yield
    names_cache.clear()
    name_index.clear()
    name_index.configure(None, None)


def test_defect_the_cached_names_and_the_indices_together_exceed_the_one_budget(dirs, tmp_path, clean_caches):
    """names_cache.py:6-11 ('Memory: one budget'); name_index.py:808-810: the names cache yields to the indices only when IT makes room; the
    indices' eviction (name_index.py:842-852) counts the indices only. A set kept first and indices built after it hold more than the budget.
    test_name_index_budget.py's fixture now clears the names cache (9067ab435), so its ``cached_bytes() <= budget_bytes()`` (line 165) no longer
    sees a set another test kept."""
    from annzarro.agent import names_cache
    from annzarro.core import name_index
    from annzarro.core.name_index import NameIndex
    from annzarro.tests.core.test_name_index_budget import _build
    one = NameIndex([f"cell_{i:06d}" for i in range(20_000)]).nbytes()
    name_index.configure(budget_mb=(2.5 * one) / 2 ** 20)
    store = os.path.realpath(str(store_module.make_store(tmp_path / "n.zarr")))
    kept = names_cache.names_of(store, "obs", lambda: {f"SAMPLE03_PATIENT12_{i:06d}" for i in range(2_000)})
    assert kept is not None and names_cache.nbytes() > 0, "control: the set is kept"
    assert name_index.cached_bytes() <= name_index.budget_bytes(), "control: within the budget before the indices"
    for k in range(4):
        d = tmp_path / f"s{k}.zarr"
        d.mkdir()
        _build(str(d), [f"cell_{i:06d}" for i in range(20_000)])
    assert name_index.cached_bytes() <= name_index.budget_bytes(), (
        f"indices {name_index.indices_bytes()} + names {names_cache.nbytes()} = {name_index.cached_bytes()} > budget {name_index.budget_bytes()}")

"""static/js/agents/contract.json is what the server says to the page: written by ``python -m annzarro.server.agent.contract``, held current
here, and every word in it held to the module that owns it (design 0.10.0, one source, section 6 and check 1)."""
import argparse
import inspect
import json
import math
import os
import re

import pytest

from annzarro.agent.bridge import command as bridge_command
from annzarro.server.agent import contract, guide_routes, page_routes, proposal_routes, render_routes, renders, request_routes
from annzarro.server.agent.shape import Shape, WHOLE

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
MODULES = (page_routes, request_routes, proposal_routes, guide_routes, render_routes)
VOCABULARY = {"type", "enum", "minLength", "maxLength", "pattern", "minimum", "maximum", "exclusiveMinimum", "minItems", "maxItems", "items",
              "default"}


def test_contract_json_is_current():
    with open(os.path.join(ROOT, contract.RELPATH), encoding="utf-8") as fh:
        assert fh.read() == contract.text(), "contract.json is stale: run `python -m annzarro.server.agent.contract`"


class _Recorder:
    """Stands in for the blueprint: what ``add_to`` registers, as (endpoint, methods, rule)."""

    def __init__(self):
        self.rules = []

    def add_url_rule(self, rule, endpoint, view, methods):
        self.rules.append((endpoint, tuple(methods), rule))

    def after_request(self, fn):
        return fn


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__.rsplit(".", 1)[1])
def test_every_page_route_is_one_the_contract_lists(module):
    """A route added by hand beside the table would be a route the page's contract does not know."""
    recorder = _Recorder()
    module.add_to(recorder)
    made = {(endpoint, methods, rule) for endpoint, methods, rule in recorder.rules}
    listed = {(r.endpoint, (r.method,), f"{module.BASE}/{r.path}") for r in module.ROUTES}
    assert made == listed
    published = contract.build()["routes"]
    for route in module.ROUTES:
        assert published[route.endpoint]["method"] == route.method and published[route.endpoint]["path"] == route.path


def test_the_contract_lists_each_route_once():
    endpoints = [route.endpoint for module in MODULES for route in module.ROUTES]
    assert len(endpoints) == len(set(endpoints)) == len(contract.build()["routes"])


def test_a_route_with_a_body_publishes_its_shape():
    routes = contract.build()["routes"]
    taking = {route.endpoint for module in MODULES for route in module.ROUTES if route.body is not None}
    assert taking == {name for name, row in routes.items() if row["body"] is not None}
    assert {"grant_level", "view_put", "proposal_accept"} <= taking
    for name in taking:
        assert json.loads(json.dumps(routes[name]["body"])) == routes[name]["body"]


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__.rsplit(".", 1)[1])
def test_shapes_use_only_the_vocabulary_of_the_tool_table(module):
    for route in module.ROUTES:
        for key, spec in (route.body.properties if route.body else {}).items():
            assert set(spec) <= VOCABULARY, f"{route.endpoint}.{key} uses {sorted(set(spec) - VOCABULARY)}"
            for part in (spec.get("items"),):
                assert part is None or set(part) <= VOCABULARY


def _dollars(pattern):
    """The unescaped ``$`` of a pattern: its positions (a ``$`` after an odd run of backslashes is a literal, one inside a class is too)."""
    found, in_class, i = [], False, 0
    while i < len(pattern):
        char = pattern[i]
        if char == "\\":
            i += 2
            continue
        if char == "[":
            in_class = True
        elif char == "]":
            in_class = False
        elif char == "$" and not in_class:
            found.append(i)
        i += 1
    return found


def _declared_patterns():
    for module in MODULES:
        for route in module.ROUTES:
            for shape in [route.body, *(route.forms or {}).values()]:
                for key, spec in (shape.properties if shape else {}).items():
                    for part in (spec, spec.get("items") or {}):
                        if "pattern" in part:
                            yield f"{route.endpoint}.{key}", part["pattern"]


def test_a_declared_pattern_has_a_dollar_only_at_its_end():
    """The one reading of a pattern turns a final ``$`` into the end of the text, and no other: a ``$`` elsewhere would still stop before a
    final newline in Python and not in the page's RegExp, which no vector would show."""
    seen = list(_declared_patterns())
    assert seen, "no declared pattern was found"
    for where, pattern in seen:
        assert _dollars(pattern) in ([], [len(pattern) - 1]), f"{where}: a $ that is not the last character of {pattern}"


def test_the_dollar_finder_sees_a_dollar_inside_a_group():
    assert _dollars(r"^(?:[0-9a-f]{16}$)") == [len(r"^(?:[0-9a-f]{16}")] and _dollars(r"^a\$$") == [4] and _dollars(r"[$]x") == []


@pytest.mark.parametrize("word", sorted(contract.COMMANDS.values()))
def test_each_command_the_page_prints_parses(word):
    """The page tells the user (and an agent) to run these words: the parser that owns them must take them."""
    parser = argparse.ArgumentParser(prog="annzarro")
    bridge_command.add_parsers(parser.add_subparsers(dest="command"))
    needs = {"check": ["http://127.0.0.1:1", "--instance", "0" * 32], "connect": ["http://127.0.0.1:1", "--instance", "0" * 32],
             "unlock": []}
    words = word.split()
    assert words[0] == "annzarro"
    parsed = parser.parse_args(words[1:] + needs[words[-1]])
    assert parsed.agent_command == words[-1]


def test_the_page_runs_what_the_limits_say_about_each_other():
    """The relations the page's own constants lean on: a lease outlives its renewals, a resend comes before the server forgets."""
    limits = contract.build()["limits"]
    assert limits["levelLeaseS"] >= 3 * limits["levelRenewS"]
    assert limits["drawLeaseS"] > limits["drawHeartbeatS"] * 3
    assert limits["viewResendS"] < limits["viewKeptS"]


# ---- the shape and its validator -------------------------------------------------------------------------------------------------

S = Shape({"n": {"type": "integer", "minimum": 0, "maximum": 5, "default": 1}, "s": {"type": "string", "minLength": 1, "maxLength": 3},
           "p": {"type": ["object", "null"], "default": None}, "b": {"type": "boolean"}}, required=("s",))


def test_a_closed_shape_refuses_an_unknown_key_and_names_none():
    assert S.refusal({"s": "a", "x": 1}) == WHOLE and S.refusal([]) == WHOLE and S.refusal(None) == WHOLE


def test_a_refusal_names_the_first_key_in_order_and_a_missing_required_one():
    assert S.refusal({}) == "s"
    assert S.refusal({"s": "", "n": 9}) == "n"          # properties are read in the order declared: n before s
    assert S.refusal({"s": "abcd"}) == "s"
    assert S.refusal({"s": "abc", "b": 1}) == "b"


def test_a_bool_is_no_integer_and_a_null_is_a_value():
    assert S.refusal({"s": "a", "n": True}) == "n"
    assert S.refusal({"s": "a", "n": None}) == "n"
    assert S.refusal({"s": "a", "p": None}) is None and S.refusal({"s": "a", "p": 3}) == "p"
    assert S.refusal({"s": "a", "n": 1.0}) == "n"


def test_the_bounds_hold_at_the_edge_and_one_past():
    from annzarro.server.agent.shape import violation
    for value, ok in ((0, True), (5, True), (-1, False), (6, False)):
        assert (S.refusal({"s": "a", "n": value}) is None) is ok
    assert violation({"type": "number", "minimum": 0}, math.nan) and violation({"type": "number", "exclusiveMinimum": 0}, 0)


def test_clean_fills_defaults_and_drops_the_rest():
    assert S.clean({"s": "a"}) == {"n": 1, "s": "a", "p": None}
    open_shape = Shape({"s": {"type": "string"}}, closed=False)
    assert open_shape.refusal({"s": "a", "x": 1}) is None and open_shape.clean({"s": "a", "x": 1}) == {"s": "a"}


def test_a_required_key_must_have_a_property():
    with pytest.raises(ValueError):
        Shape({"a": {}}, required=("b",))



# ---- the vectors the page's copy of the validator is held to ------------------------------------------------------------------------

VECTORS = os.path.join(ROOT, "annzarro", "tests", "data", "agent_shape_vectors.json")
_SAMPLES = {"^[0-9a-f]{16}$": "0123456789abcdef", "^[0-9a-f]{64}$": "a" * 64, "^[0-9a-f]{32}$": "b" * 32}
_WRONG = (None, True, 0, 1.5, "", "x", [], {})


def _valid(spec):
    """A value the property accepts."""
    if "enum" in spec:
        return spec["enum"][0]
    kind = spec.get("type") or "string"
    kind = next((k for k in kind if k != "null"), "null") if isinstance(kind, list) else kind
    if kind == "string":
        return _SAMPLES[spec["pattern"]] if "pattern" in spec else "x" * max(spec.get("minLength", 1), 1)
    if kind == "integer":
        return spec.get("minimum", 0)
    if kind == "boolean":
        return False
    if kind == "array":
        return [_valid(spec.get("items", {}))] * spec.get("minItems", 0)
    return {}


def _edges(spec):
    """Values at and one past each bound of the property."""
    out = []
    if "maxLength" in spec and "pattern" not in spec:
        out += ["x" * spec["maxLength"], "x" * (spec["maxLength"] + 1)]
    if spec.get("minLength", 0) > 0 and "pattern" not in spec:
        out += ["x" * spec["minLength"], "x" * (spec["minLength"] - 1)]
    for bound, step in (("minimum", -1), ("maximum", 1)):
        if bound in spec:
            out += [spec[bound], spec[bound] + step]
    if "maxItems" in spec:
        out += [[_valid(spec.get("items", {}))] * n for n in (spec["maxItems"], spec["maxItems"] + 1)]
    if spec.get("minItems", 0) > 0:
        out += [[_valid(spec.get("items", {}))] * n for n in (spec["minItems"], spec["minItems"] - 1)]
    if "pattern" in spec:
        # a pattern ends where the text ends: a final newline is no part of an id (Python's ``$`` alone would take it)
        out += [_valid(spec)[:-1], _valid(spec) + "0", _valid(spec).upper(), "g" * len(_valid(spec)), _valid(spec) + "\n"]
    if "enum" in spec:
        out += [1, "nope"]
    if "items" in spec:
        out += [[_valid(spec["items"]), None], [1]]
    return out


def _bodies_of(route):
    """``{name: Shape}`` of what a route takes: its body, or each of its forms as ``endpoint/form``."""
    if route.body:
        return {route.endpoint: route.body}
    return {f"{route.endpoint}/{form}": shape for form, shape in (route.forms or {}).items()}


def _probe(shape):
    """The bodies that probe every property and bound of one shape, each with the server's verdict."""
    base = {key: _valid(spec) for key, spec in shape.properties.items() if key in shape.required}
    bodies = [base, {**base, "unknown_key": 1}, {}, None, [], "x", 1]
    for key, spec in shape.properties.items():
        bodies.append({k: v for k, v in base.items() if k != key})
        bodies.append({**base, key: _valid(spec)})
        bodies += [{**base, key: wrong} for wrong in (*_WRONG, *_edges(spec))]
    seen, rows = set(), []
    for body in bodies:
        text = json.dumps(body, sort_keys=True)
        if text not in seen:
            seen.add(text)
            rows.append({"body": body, "refusal": shape.refusal(body)})
    return rows


def vectors():
    """Per route body (and each form of a route with several): the bodies that probe every property and bound, with the server's verdict."""
    return {name: _probe(shape) for module in MODULES for route in module.ROUTES for name, shape in _bodies_of(route).items()}


def test_shape_vectors_are_current():
    """annzarro/tests/data/agent_shape_vectors.json is what the server's shapes say of these bodies; the page's validator is held to it
    (annzarro/tests/js/agents-contract.test.mjs). Write it with `python annzarro/tests/static/test_agent_contract.py --write`."""
    with open(VECTORS, encoding="utf-8") as fh:
        assert json.load(fh) == json.loads(json.dumps(vectors())), "run: python annzarro/tests/static/test_agent_contract.py --write"


def test_the_vectors_reach_every_key_and_both_verdicts():
    rows = vectors()
    for module in MODULES:
        for route in module.ROUTES:
            for name, shape in _bodies_of(route).items():
                verdicts = {row["refusal"] for row in rows[name]}
                assert None in verdicts, f"{name}: no body is accepted"
                held = {key for key, spec in shape.properties.items() if spec}          # a property with no bound takes anything
                assert held <= verdicts, f"{name}: {sorted(held - verdicts)} is never the one refused"


# ---- one validator ---------------------------------------------------------------------------------------------------------------

def test_the_shape_and_the_tool_gate_are_one_validator(monkeypatch):
    """``Shape.refusal`` and the tool table's gate both ask ``shape.violation``: a bound is read in one place."""
    from annzarro.server.agent import shape as shape_module, tools
    seen = []
    real = shape_module.violation
    monkeypatch.setattr(shape_module, "violation", lambda spec, value: seen.append("shape") or real(spec, value))
    monkeypatch.setattr(tools, "violation", lambda spec, value: seen.append("tools") or real(spec, value), raising=False)
    Shape({"a": {"type": "string"}}).refusal({"a": "x"})
    tools._fits("a", {"type": "string"}, "x")
    assert seen == ["shape", "tools"]


@pytest.mark.parametrize("value, ok", [("0123456789abcdef", True), ("0123456789abcdef\n", False), ("0123456789abcdef\n\n", False), ("x0123456789abcdef", False)])
def test_a_pattern_ends_where_the_text_ends_in_a_route_and_in_a_tool_argument(value, ok):
    from annzarro.server.agent import tools
    from annzarro.server.agent.shape import PAGE_ID, violation
    spec = {"type": "string", "pattern": PAGE_ID}
    assert (violation(spec, value) is None) is ok
    if ok:
        tools._fits("id", spec, value)
    else:
        with pytest.raises(tools.ToolError):
            tools._fits("id", spec, value)


def test_a_pattern_that_is_not_anchored_at_its_end_is_still_a_search():
    from annzarro.server.agent.shape import violation
    assert violation({"type": "string", "pattern": "ab"}, "xaby\n") is None
    assert violation({"type": "string", "pattern": r"^a\$"}, "a$") is None and violation({"type": "string", "pattern": r"^a\$"}, "a$\n") is None


def test_violation_names_the_bound_a_value_breaks():
    from annzarro.server.agent.shape import violation
    spec = {"type": "string", "enum": ["ab", "abc", "x\ny\nz"], "minLength": 2, "maxLength": 3, "maxLines": 2}
    assert [violation(spec, v) for v in (5, "no", "abc", "x\ny\nz")] == ["type", "enum", None, "maxLength"]
    assert violation({"type": "integer", "maximum": 3}, 4) == "maximum" and violation({"type": "array", "items": {"type": "integer"}}, [1, "a"]) == "items"
    assert violation({"type": "string", "maxLines": 2}, "a\nb\nc") == "maxLines"
    assert violation({"type": ["object", "null"]}, None) is None


# ---- what a route publishes -----------------------------------------------------------------------------------------------------

def test_a_route_that_takes_one_of_several_bodies_publishes_each_form():
    """``grant_scope`` takes eight bodies, chosen by key: the contract says so instead of describing one of them."""
    row = contract.build()["routes"]["grant_scope"]
    assert row["body"] is None and sorted(row["forms"]) == ["add", "add_several", "every_images", "images", "keep_out", "let_back", "remove", "see_view"]
    assert row["forms"]["add"]["required"] == ["dataset", "add"] and row["forms"]["see_view"]["required"] == ["see_view"]
    assert row["forms"]["images"]["required"] == ["dataset"]


def test_the_levels_are_the_registry_s_and_not_a_second_list():
    from annzarro.server.agent import levels
    from annzarro.server.policy import agents as settings
    assert list(levels.LEVELS) == list(settings.LEVELS)


def test_every_status_a_drawing_is_shown_with_is_published():
    from annzarro.server.agent import renders
    published = set(contract.build()["enums"]["renderActive"]) | set(contract.build()["enums"]["renderFinal"])
    assert set(renders.ACTIVE) | set(renders.FINAL) == published
    assert set(renders.CLAIMABLE) <= set(renders.ACTIVE)
    text = open(os.path.join(ROOT, "annzarro", "server", "agent", "renders.py"), encoding="utf-8").read()
    import re
    said = set(re.findall(r'status = "([a-z_]+)"', text)) - {"claimed"}
    assert said <= published, f"a status renders.shown can say that the contract does not publish: {sorted(said - published)}"


if __name__ == "__main__":   # pragma: no cover
    import sys
    if "--write" in sys.argv:
        with open(VECTORS, "w", encoding="utf-8") as out:
            out.write(json.dumps(vectors(), indent=1, sort_keys=True) + "\n")
        print(VECTORS)


def test_the_reasons_the_panel_tells_of_are_the_servers():
    """static/js/agents/ended.js knows a drawing's end by the server's sentence: each it names is one the server says."""
    with open(os.path.join(ROOT, "static", "js", "agents", "ended.js"), encoding="utf-8") as fh:
        named = re.findall(r"^    '(The [^']+\.|Images [^']+\.)':", fh.read(), re.M)
    source = inspect.getsource(renders)
    assert len(named) == 4 and not [sentence for sentence in named if f'"{sentence}"' not in source], named

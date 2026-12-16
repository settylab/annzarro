"""Check 10 of ``design-0100-one-source.md`` (``tool-declared``): a tool is declared once, in its entry of ``tools.TOOLS``, and everything
the entry says is held to what the tool does.

* every tool says its budget (a name of ``limits.COUNTS``, or ``None`` written);
* every code an entry lists, every code a bound names and every code a tool module raises is in ``errors.ERRORS``;
* every bound a property declares is refused by ``_shape`` before the handler runs, and every limit the handlers enforce is declared;
* ``returns`` holds the keys a live call answers (a key no walk reaches is named, with its reason, in ``NOT_REACHED``).

A limit of the live walk (returns): it sees only the answers its calls reach, so a key added to an answer that no call of the walk reaches
(a ``status: invalid`` of ``render``, say) is not found; ``NOT_REACHED`` names the keys known to be out of reach.

Each part is a function that returns the failures as sentences; the tests assert none, and a negative control per part hands it a table
with exactly that defect and asserts the sentence.
"""
import ast
import math
from pathlib import Path

import pytest

from annzarro.server.agent import errors, limits, proposal_form, proposal_tools, render_images, render_tools, renders, tools  # noqa: F401
from annzarro.tests.server.test_docs_mcp import walk_every_tool

AGENT = Path(tools.__file__).parent
KNOWN = {"type", "description", "enum", "minimum", "exclusiveMinimum", "maximum", "minLength", "maxLength", "maxLines", "pattern", "minItems",
         "maxItems", "items", "on"}
BOUNDS = ("enum", "minimum", "exclusiveMinimum", "maximum", "minLength", "maxLength", "maxLines", "pattern", "minItems", "maxItems")

#: Every limit a handler or a store enforces on an argument, as a value just past it: ``(tool, argument, value, the bound that refuses it)``.
#: These numbers come from the constants the handlers use, so a limit that changes there and is not declared fails here.
HANDLER_LIMITS = [
    ("render", "width", render_images.MAX_SIDE + 1, "maximum"), ("render", "width", 0, "exclusiveMinimum"),
    ("render", "height", render_images.MAX_SIDE + 1, "maximum"), ("render", "height", 0, "exclusiveMinimum"),
    ("render", "scale", renders.MAX_SCALE + 1, "maximum"), ("render", "scale", 0, "exclusiveMinimum"),
    ("render", "purpose", "nothing", "enum"),
    ("render", "formats", [], "minItems"), ("render", "formats", ["png"] * (renders.MAX_FORMATS + 1), "maxItems"),
    ("render", "formats", ["gif"], "enum"),
    ("render", "dataset", "", "minLength"),
    *[(tool, "id", value, bound) for tool in ("get_render", "wait_for_render", "cancel_render")
      for value, bound in (("", "minLength"), ("x" * (tools.MAX_ID + 1), "maxLength"))],
    *[(tool, "proposal", value, bound) for tool in ("get_proposal", "wait_for_decision", "withdraw_proposal")
      for value, bound in (("", "minLength"), ("x" * (tools.MAX_ID + 1), "maxLength"))],
    ("propose_view", "mode", "merge", "enum"), ("propose_view", "render", "zz", "pattern"),
    ("propose_view", "description", "x" * (proposal_form.DESCRIPTION_CHARS + 1), "maxLength"),
    ("propose_view", "reason", "x" * (proposal_form.REASON_CHARS + 1), "maxLength"),
    ("propose_view", "description", "a\n" * proposal_form.DESCRIPTION_LINES + "a", "maxLines"),
    ("propose_view", "description", "", "minLength"), ("propose_view", "reason", "", "minLength"),
    ("describe_dataset", "dataset", "", "minLength"), ("list_panel_sets", "dataset", "", "minLength"),
    ("check_panel_set", "dataset", "", "minLength"),
]

#: Keys of a ``returns`` that the walk of every tool does not reach, each with the reason (the other way, a key answered and not
#: listed, is always a failure).
NOT_REACHED = {
    "pair": {"transport_reason": "only behind an undeclared proxy", "transport_note": "only over plain HTTP"},
    "render": {"findings": "only for a set with errors (``test_agent_render_tools``)"},
    "get_render": {"results": "only once a page has drawn", "layout": "only once a page has drawn a layout",
                   "next": "only once a page has drawn, or while the server is busy"},
    "wait_for_render": {"layout": "only once a page has drawn a layout", "next": "only once a page has drawn, or while the server is busy"},
    "cancel_render": {"next": "only on the answer that follows a render"},
}


def _bad(spec, bound):
    """A value that breaks ``bound`` of ``spec``, or None when this vocabulary has none to make."""
    kind = spec.get("type")
    if bound == "enum":
        return "\x00not in the enum"
    if bound == "pattern":
        return "\x00\x00"
    if bound == "maxLength":
        return "x" * (spec["maxLength"] + 1)
    if bound == "minLength":
        return "x" * (spec["minLength"] - 1)
    if bound == "maxLines":
        return "\n".join("x" * (spec["maxLines"] + 1))          # one line more than allowed
    if bound == "maxItems":
        return [(spec.get("items") or {}).get("enum", ["x"])[0]] * (spec["maxItems"] + 1)
    if bound == "minItems":
        return [(spec.get("items") or {}).get("enum", ["x"])[0]] * (spec["minItems"] - 1)
    if bound == "maximum":
        return spec["maximum"] + 1
    if bound == "exclusiveMinimum":
        return spec["exclusiveMinimum"]
    if bound == "minimum":
        return spec["minimum"] - 1
    return None


def _fit(spec):
    """Some value that every bound of ``spec`` lets through."""
    if "enum" in spec:
        return spec["enum"][0]
    if spec.get("type") == "string" or "pattern" in spec:
        return "0" * 16 if "pattern" in spec else "x" * max(1, spec.get("minLength", 0))
    return {"integer": 1, "number": 1, "array": [], "boolean": True}.get(spec.get("type"), "x")


def _refused(name, entry, key, value):
    """The ToolError ``_shape`` raises for ``key: value`` (the other required arguments given something fit), or None."""
    args = {k: _fit(entry.arguments[k]) for k in entry.required}
    args[key] = value
    try:
        tools._shape(name, entry, args)
    except tools.ToolError as error:
        return error
    return None


def undeclared_or_unenforced(table):
    """Part 1: every limit a handler enforces is declared and refused by ``_shape``; every declared bound is refused by it."""
    failures = []
    for name, key, value, bound in HANDLER_LIMITS:
        entry = table.get(name)
        if entry is None or _refused(name, entry, key, value) is None:
            failures.append(f"{name}: `{key}` {value if not isinstance(value, (str, list)) or len(value) < 12 else str(type(value).__name__) + ' of ' + str(len(value))!r} "
                            f"reached the handler: put `{bound}` on the property")
    for name, entry in table.items():
        for key, top in entry.arguments.items():
            # the property itself, and what it declares for the items of an array (a typo there is as silent as one at the top)
            for spec, wrap in ((top, lambda v: v), *(((top["items"], lambda v: [v]),) if isinstance(top.get("items"), dict) else ())):
                where = f"`{key}`" if spec is top else f"`{key}` items"
                for unknown in sorted(set(spec) - KNOWN):
                    failures.append(f"{name}: {where} has the key `{unknown}`, which is no bound `_shape` knows (a typo?)")
                for bound in (b for b in BOUNDS if b in spec):
                    value = wrap(_bad(spec, bound))
                    refusal = _refused(name, entry, key, value)
                    if refusal is None:
                        failures.append(f"{name}: {where} declares `{bound}` and `_shape` let {value!r:.40} through")
                        continue
                    named = (spec.get("on") or {}).get(bound)
                    code = named[0] if isinstance(named, tuple) else (named or "bad_arguments")
                    if refusal.code != code:
                        failures.append(f"{name}: {where} `{bound}` is refused as `{refusal.code}`, its `on` says `{code}`")
                for bound in spec.get("on") or {}:
                    if bound not in spec and bound != "type":
                        failures.append(f"{name}: {where} names a refusal for `{bound}` and declares no such bound")
    return failures


def budgets_and_codes(table):
    """Part 2: a budget written for every tool, and every code of an entry or of a bound is in the registry and listed by the tool."""
    failures = []
    for name, entry in table.items():
        for budget in (entry.budget, entry.stats_budget):
            if budget is not None and budget not in limits.COUNTS:
                failures.append(f"{name}: budget `{budget}` is not one of limits.COUNTS ({', '.join(limits.COUNTS)}); write a name or None")
        listed = set(entry.errors) | set(errors.COMMON)
        for code in entry.errors:
            if code not in errors.ERRORS:
                failures.append(f"{name}: lists the code `{code}`, which is not in errors.ERRORS (annzarro/server/agent/errors.py)")
        for key, spec in entry.arguments.items():
            for named in (spec.get("on") or {}).values():
                code = named[0] if isinstance(named, tuple) else named
                if code not in listed:
                    failures.append(f"{name}: `{key}` refuses with `{code}`, which the entry's `errors` does not list")
        if not entry.returns or not all(isinstance(v, str) and v.strip() for v in entry.returns.values()):
            failures.append(f"{name}: `returns` must give every top-level key of the answer one sentence")
    return failures


def _literal_codes(tree, in_functions=None):
    """``[(line, code)]`` of the string codes raised as ``ToolError("x")``, ``ToolRefusal("x")``, ``FormError("x")``, ``RenderError("x")``."""
    found = []

    def strings(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value
        elif isinstance(node, ast.IfExp):
            yield from strings(node.body)
            yield from strings(node.orelse)
        elif isinstance(node, ast.JoinedStr) and node.values and isinstance(node.values[0], ast.Constant) and node.values[0].value == "bad_":
            yield from ("bad_width", "bad_height")          # f"bad_{name}" of the two sides
    for fn in ast.walk(tree):
        if in_functions is not None and not (isinstance(fn, ast.FunctionDef) and fn.name in in_functions):
            continue
        for node in ast.walk(fn):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) in (
                    "ToolError", "ToolRefusal", "FormError", "RenderError", "ProposalError") and node.args:
                found.extend((node.lineno, code) for code in strings(node.args[0]))
    return sorted(set(found))


HANDLERS = {"pair": ("tools", "pair"), "whoami": ("tools", "whoami"), "describe_dataset": ("tools", "describe_dataset"),
            "panel_schema": ("tools", "panel_schema"), "list_panel_sets": ("tools", "list_panel_sets"), "check_panel_set": ("tools", "check_panel_set"),
            "get_view": ("tools", "get_view"), "render": ("tools", "_render"), "get_render": ("tools", "_get_render"),
            "wait_for_render": ("tools", "_wait_for_render"), "cancel_render": ("tools", "_cancel_render"),
            "propose_view": ("proposal_tools", "propose_view"), "get_proposal": ("proposal_tools", "get_proposal"),
            "wait_for_decision": ("proposal_tools", "wait_for_decision"), "withdraw_proposal": ("proposal_tools", "withdraw_proposal")}
#: a call on a parameter of this name goes to this module (``tools._drawing`` hands the drawing module to its functions as ``module``)
PARAMETER_MODULES = {"module": "render_tools"}
RAISES = ("ToolError", "ToolRefusal", "FormError", "RenderError", "ProposalError")
#: ``(tool, code)`` a handler reaches and never tells the agent as such, with why
CAUGHT = {("propose_view", "not_found"): "``renders.find`` is caught by ``_render_failed``, which tells it as ``render_mismatch``"}


def _functions(root):
    """``{(module, function): (the literal codes it raises, the (module, function) it calls)}`` over every module of the agent package."""
    table, trees = {}, {}
    for path in sorted(root.glob("*.py")):
        trees[path.stem] = ast.parse(path.read_text(encoding="utf-8"))
    for module, tree in trees.items():
        aliases = {}
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module is None:
                aliases.update({(a.asname or a.name): a.name for a in node.names if a.name in trees})
        for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
            codes, calls = set(), set()
            for node in ast.walk(fn):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                if getattr(func, "attr", getattr(func, "id", "")) in RAISES and node.args:
                    codes.update(code for _, code in _literal_codes(ast.Module([ast.Expr(node)], []), None))
                elif isinstance(func, ast.Name):
                    calls.add((module, func.id))
                elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
                    target = aliases.get(func.value.id) or PARAMETER_MODULES.get(func.value.id)
                    if target:
                        calls.add((target, func.attr))
            table[(module, fn.name)] = (codes, calls)
    return table


def raised_under_handlers(table, root=AGENT):
    """Part 4: every literal code raised in what a tool's handler reaches (by name, through the package's own functions) is in that tool's
    ``errors`` or ``errors.COMMON``: the page lists what an agent can be told."""
    functions = _functions(root)
    failures = []
    for name, entry in table.items():
        if name not in HANDLERS:
            continue
        seen, todo, found = set(), [HANDLERS[name]], {}
        while todo:
            key = todo.pop()
            if key in seen or key not in functions:
                continue
            seen.add(key)
            codes, calls = functions[key]
            found.update({code: key for code in codes})
            todo.extend(calls)
        for code, where in sorted(found.items()):
            if code not in set(entry.errors) | set(errors.COMMON) and (name, code) not in CAUGHT:
                failures.append(f"{name}: raises `{code}` (in {where[0]}.{where[1]}) and its `errors` does not list it: add it to the entry")
    return failures


RAISED_IN = {"tools.py": None, "render_tools.py": None, "proposal_tools.py": None, "proposal_form.py": None,
             "renders.py": {"create", "select_panels", "find", "hand_out", "image_path", "cancel_by_agent"}}


def raised_codes(root=AGENT):
    failures = []
    for module, only in RAISED_IN.items():
        for line, code in _literal_codes(ast.parse((root / module).read_text(encoding="utf-8")), only):
            if code not in errors.ERRORS:
                failures.append(f"{module}:{line} raises `{code}`: add it to errors.ERRORS (annzarro/server/agent/errors.py)")
    return failures


def returns_not_answered(table, seen):
    """Part 3: ``returns`` holds every key a live call answered, and every key it holds was answered or is named in NOT_REACHED."""
    failures = []
    for name, entry in table.items():
        answered = seen.get(name, set())
        for key in sorted(answered - set(entry.returns)):
            failures.append(f"{name}: answers `{key}` and `returns` does not list it: add a sentence for it to the entry")
        for key in sorted(answered & set(NOT_REACHED.get(name, {}))):
            failures.append(f"{name}: NOT_REACHED lists `{key}` and a live call answered it: remove it from NOT_REACHED")
        for key in sorted(set(entry.returns) - answered - set(NOT_REACHED.get(name, {}))):
            failures.append(f"{name}: `returns` lists `{key}` and no live call answered it: remove it, or name it in NOT_REACHED with its reason")
    return failures


# ---- the checks ------------------------------------------------------------------------------------------------------------------

def test_every_limit_a_handler_enforces_is_declared_and_refused_before_the_handler():
    assert undeclared_or_unenforced(tools.TOOLS) == []


def test_every_tool_says_its_budget_and_every_code_is_registered():
    assert budgets_and_codes(tools.TOOLS) == []
    assert raised_codes() == []


def test_every_code_a_handler_raises_is_listed_by_its_tool():
    assert raised_under_handlers(tools.TOOLS) == []


def test_the_budgets_are_what_the_entries_say():
    held = {name: [t.split(":")[0] for t in budget.tools] for name, budget in limits.BUDGETS.items()}
    for name, entry in tools.TOOLS.items():
        for budget in {entry.budget, entry.stats_budget} - {None}:
            assert name in held[budget], (name, budget)
        assert entry.budget is not None or all(name not in tools_ for tools_ in held.values()) or entry.stats_budget, name
    assert {t for tools_ in held.values() for t in tools_} <= set(tools.TOOLS) | {"resources/read"}


def test_returns_hold_what_a_live_call_answers(tmp_path, monkeypatch):
    seen = walk_every_tool(tmp_path, monkeypatch, lambda *a: None)
    assert returns_not_answered(tools.TOOLS, seen) == []


def test_the_sentence_of_too_many_plots_names_the_limit_the_renderer_holds():
    assert f" {renders.MAX_PLOTS} plots" in errors.ERRORS["too_many_plots"].sentence
    assert f" {renders.MAX_PLOTS} plots" in errors.ERRORS["too_many_plots"].meaning


# ---- fail-first: each part sees the defect it is for -------------------------------------------------------------------------------

def _without(name, key, *drop):
    entry = tools.TOOLS[name]
    arguments = {**entry.arguments, key: {k: v for k, v in entry.arguments[key].items() if k not in drop}}
    return {**tools.TOOLS, name: entry._replace(arguments=arguments)}


def test_control_an_undeclared_bound_is_found():
    found = undeclared_or_unenforced(_without("render", "width", "maximum"))
    assert "render: `width` 8193 reached the handler: put `maximum` on the property" in found


def test_control_a_bound_of_a_typo_is_found():
    entry = tools.TOOLS["render"]
    table = {**tools.TOOLS, "render": entry._replace(arguments={**entry.arguments, "width": {**entry.arguments["width"], "maxLenght": 3}})}
    assert any("`maxLenght`" in line for line in undeclared_or_unenforced(table))


def test_control_a_missing_return_an_unregistered_code_and_a_bad_budget_are_found():
    entry = tools.TOOLS["get_proposal"]
    table = {**tools.TOOLS, "get_proposal": entry._replace(returns={k: v for k, v in entry.returns.items() if k != "why"},
                                                           errors=entry.errors + ("made_up_code",), budget="nonsense")}
    seen = {"get_proposal": set(entry.returns)}
    assert "get_proposal: answers `why` and `returns` does not list it: add a sentence for it to the entry" in returns_not_answered(table, seen)
    found = budgets_and_codes(table)
    assert any("`made_up_code`" in line for line in found) and any("budget `nonsense`" in line for line in found)
    assert not any("`returns` must give" in line for line in found), "a tool that lists returns is not told to"
    bare = {**tools.TOOLS, "get_proposal": entry._replace(returns={})}
    assert any("get_proposal: `returns` must give" in line for line in budgets_and_codes(bare))


def test_control_a_listed_key_nobody_answers_is_found():
    entry = tools.TOOLS["whoami"]
    table = {**tools.TOOLS, "whoami": entry._replace(returns={**entry.returns, "ghost": "A key nothing answers."})}
    assert any("`ghost`" in line for line in returns_not_answered(table, {"whoami": set(entry.returns)}))


def test_control_a_raised_code_that_is_not_registered_is_found(tmp_path):
    for module in RAISED_IN:
        (tmp_path / module).write_text("def create():\n    raise ToolError('made_up_code')\n", encoding="utf-8")
    found = raised_codes(tmp_path)
    assert len(found) == len(RAISED_IN) and all("raises `made_up_code`" in line for line in found)


def test_control_a_code_a_tool_raises_and_does_not_list_is_found():
    entry = tools.TOOLS["propose_view"]
    table = {**tools.TOOLS, "propose_view": entry._replace(errors=tuple(c for c in entry.errors if c != "store_full"))}
    assert any("propose_view: raises `store_full`" in line for line in raised_under_handlers(table))


def test_control_a_typo_inside_items_is_found():
    entry = tools.TOOLS["render"]
    items = {**entry.arguments["formats"]["items"], "maxLenght": 3}
    table = {**tools.TOOLS, "render": entry._replace(arguments={**entry.arguments, "formats": {**entry.arguments["formats"], "items": items}})}
    assert any("`formats` items has the key `maxLenght`" in line for line in undeclared_or_unenforced(table))

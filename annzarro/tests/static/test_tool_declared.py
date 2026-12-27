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

from annzarro.server.agent import errors, guide_tools, guides, limits, proposal_form, proposal_tools, render_images, render_tools, renders, tools  # noqa: F401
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
    ("plot_spec", "dataset", "", "minLength"), ("plot_spec", "panel", "", "minLength"),
    ("plot_spec", "panel", "x" * (tools.MAX_ID + 1), "maxLength"),
    ("propose_guide", "controls", ["agents.allow"], "enum"), ("propose_guide", "controls", [], "minItems"),
    ("propose_guide", "controls", ["plot.3d"] * (guides.STEPS_MAX + 1), "maxItems"),
    ("propose_guide", "texts", ["x" * (guides.TEXT_CHARS + 1)], "maxLength"), ("propose_guide", "texts", ["a\n" * guides.TEXT_LINES + "a"], "maxLines"),
    ("propose_guide", "title", "x" * (guides.TITLE_CHARS + 1), "maxLength"), ("propose_guide", "panels", ['"]'], "pattern"),
    ("get_guide", "guide", "", "minLength"), ("get_guide", "guide", "x" * (tools.MAX_ID + 1), "maxLength"),
]

#: Keys of a ``returns`` that the walk of every tool does not reach, each with the reason (the other way, a key answered and not
#: listed, is always a failure).
NOT_REACHED = {
    "pair": {"transport_reason": "only behind an undeclared proxy", "transport_note": "only over plain HTTP"},
    "whoami": {"unusable": "only where a dataset of the grant cannot be used (``test_agent_dataset_refused``)",
               **dict.fromkeys(("more", "complete", "note"), "only where the user lets the agent read every dataset (``test_agent_every_dataset``)")},
    "get_view": {"added": "only where the user added a plot from this agent's drawing (``test_agent_render_tools``)"},
    "render": {"findings": "only for a set with errors (``test_agent_render_tools``)", "not_drawn": "only for a set that opens a panel that is no plot (``test_agent_render_tools``)"},
    "get_render": {"results": "only once a page has drawn", "layout": "only once a page has drawn a layout",
                   "next": "only once a page has drawn, or while the server is busy", "not_drawn": "as for ``render``"},
    "wait_for_render": {"layout": "only once a page has drawn a layout", "next": "only once a page has drawn, or while the server is busy",
                        "not_drawn": "as for ``render``"},
    "cancel_render": {"next": "only on the answer that follows a render", "not_drawn": "as for ``render``"},
    "plot_spec": {"panels": "only when the answer was cut to fit the size limit (``plotspec/test_plot_spec.py`` cuts one)",
                  "left_out": "only when a cut answer is still over the limit (``plotspec/test_plot_spec_round4.py`` cuts one)"},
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


RAISES = ("ToolError", "ToolRefusal", "FormError", "RenderError", "ProposalError", "GrantError")


def _loop_names(fn):
    """``{name: the literal strings it takes}`` for the ``for a, b in ((x, "w"), ...)`` loops of a function (what an f-string reads)."""
    names = {}
    for loop in (n for n in ast.walk(fn) if isinstance(n, ast.For)):
        if isinstance(loop.target, ast.Tuple) and isinstance(loop.iter, ast.Tuple):
            for i, target in enumerate(loop.target.elts):
                for row in loop.iter.elts:
                    if (isinstance(target, ast.Name) and isinstance(row, ast.Tuple) and i < len(row.elts)
                            and isinstance(row.elts[i], ast.Constant) and isinstance(row.elts[i].value, str)):
                        names.setdefault(target.id, set()).add(row.elts[i].value)
    return names


def _strings(node, names):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, ast.IfExp):
        yield from _strings(node.body, names)
        yield from _strings(node.orelse, names)
    elif isinstance(node, ast.JoinedStr):          # f"bad_{name}": one code for each string the loop gives the name
        parts = [[v.value] if isinstance(v, ast.Constant) else sorted(names.get(getattr(v.value, "id", ""), ())) for v in node.values]
        if all(parts):
            codes = [""]
            for options in parts:
                codes = [c + o for c in codes for o in options]
            yield from codes


def _raised(node, names):
    """The literal codes of one raising call (``ToolError("x")``, ``_refused("x", ...)``, ``RenderError(f"bad_{name}")``), or ()."""
    func = node.func
    if getattr(func, "attr", getattr(func, "id", "")) in RAISES and node.args:
        return tuple(_strings(node.args[0], names))
    return ()


def _verdicts(fn):
    """The literal codes of the ``_refused("x", ...)`` verdicts a function makes (a verdict is returned, not raised)."""
    return {code for node in ast.walk(fn) if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_refused" and node.args
            for code in _strings(node.args[0], {})}


def _passes_verdict(fn):
    """Whether a function raises a code it reads off a verdict (``ToolRefusal(verdict.code, ...)``): the codes of the verdicts then reach the agent."""
    return any(isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) in RAISES and node.args
               and any(isinstance(x, ast.Attribute) and x.attr == "code" and getattr(x.value, "id", "") == "verdict" for x in ast.walk(node.args[0])) for node in ast.walk(fn))


#: a verdict code that is told to the agent as another: none now
TOLD_AS = {}


def _literal_codes(tree, in_functions=None):
    """``[(line, code)]`` of the literal codes raised in a module (in the named functions only, when given)."""
    found = []
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef) or (in_functions is not None and fn.name not in in_functions):
            continue
        names = _loop_names(fn)
        found.extend((node.lineno, code) for node in ast.walk(fn) if isinstance(node, ast.Call) for code in _raised(node, names))
    return sorted(set(found))


HANDLERS = {"pair": ("tools", "pair"), "whoami": ("tools", "whoami"), "describe_dataset": ("tools", "describe_dataset"),
            "panel_schema": ("tools", "panel_schema"), "list_panel_sets": ("tools", "list_panel_sets"), "check_panel_set": ("tools", "check_panel_set"),
            "get_view": ("tools", "get_view"), "render": ("tools", "_render"), "get_render": ("tools", "_get_render"),
            "wait_for_render": ("tools", "_wait_for_render"), "cancel_render": ("tools", "_cancel_render"),
            "propose_view": ("proposal_tools", "propose_view"), "get_proposal": ("proposal_tools", "get_proposal"),
            "wait_for_decision": ("proposal_tools", "wait_for_decision"), "withdraw_proposal": ("proposal_tools", "withdraw_proposal"),
            "propose_guide": ("guide_tools", "propose_guide"), "get_guide": ("guide_tools", "get_guide")}
#: a call on a parameter of this name goes to this module (``tools._drawing`` hands the drawing module to its functions as ``module``)
PARAMETER_MODULES = {"module": "render_tools"}
#: ``(tool, code)`` a handler reaches and never tells the agent as such, with why
CAUGHT = {("render", "images_off"): "``renders.create`` lets the request through with images off: the drawing is made and held back (``may_draw``)",
          ("propose_view", "not_found"): "``renders.find`` is caught by ``_render_failed``, which tells it as ``render_mismatch``"}


#: a function the walk cannot find under its name: the drawing module's ``resolve_set`` is ``tools.resolve_set``, put there when it registers
ALIASED = {("render_tools", "resolve_set"): ("tools", "resolve_set")}
#: ``(tool, code)`` the tool answers through a code held in a variable (``verdict.code``, ``failure``, ``error.code``), which no walk reads:
#: each is listed by the tool's entry, and this table says where it comes from. THE LIMIT OF THE WALK: a code that no call names as a literal
#: is not found, so it is written here by hand and held only in the direction "listed".
DYNAMIC = {
    ("get_render", "images_off"): "``renders.may_draw`` verdicts, raised by ``render_tools._need_may_draw`` as ``ToolRefusal(verdict.code)``",
    ("wait_for_render", "images_off"): "the same verdicts",
    ("pair", "invalid_code"): "``pair.redeem`` failures, raised by ``tools.pair`` as ``ToolError(failure)``",
    ("propose_guide", "guide_running"): "``guides.create``, raised by ``guide_tools.propose_guide`` as ``ToolError(error.code)``",
    ("get_guide", "not_found"): "``guides.find``, raised by ``guide_tools.get_guide`` the same way",
    ("pair", "too_many_agents"): "``grants.GrantError`` through ``pair.redeem`` and ``tools.pair``",
}


def _functions(root):
    """``{(module, function): (the literal codes it raises, the (module, function) it calls)}`` over every module of the agent package.

    Calls are followed by name: a function of the same module, ``module.f`` of a module imported with ``from . import module`` (at the top
    or inside a function), ``f`` imported with ``from .module import f``, and the drawing module's functions handed in as ``module``."""
    table, trees = {}, {}
    for path in sorted(root.glob("*.py")):
        trees[path.stem] = ast.parse(path.read_text(encoding="utf-8"))
    for module, tree in trees.items():
        modules, names = dict(), dict()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 1:
                for a in node.names:
                    if node.module is None and a.name in trees:
                        modules[a.asname or a.name] = a.name
                    elif node.module in trees:
                        names[a.asname or a.name] = (node.module, a.name)
        for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
            codes, calls, loops = set(), set(), _loop_names(fn)
            verdicts = _verdicts(fn)
            for node in ast.walk(fn):
                if not isinstance(node, ast.Call):
                    continue
                codes.update(_raised(node, loops))
                func = node.func
                if isinstance(func, ast.Name):
                    calls.add(names.get(func.id, (module, func.id)))
                elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
                    target = modules.get(func.value.id) or PARAMETER_MODULES.get(func.value.id)
                    if target:
                        calls.add((target, func.attr))
            table[(module, fn.name)] = (codes, {ALIASED.get(c, c) for c in calls}, verdicts, _passes_verdict(fn))
    return table


def raised_under_handlers(table, root=AGENT):
    """Part 4: every code raised in what a tool's handler reaches is in that tool's ``errors`` or ``errors.COMMON``: the page lists what an
    agent can be told. The walk follows calls by name through the package (a function of the module, ``module.f`` and ``from .module import f``,
    at the top of a module or inside a function), reads the literal first argument of the raising constructors (``RAISES``; an f-string from
    the literals of its loop), takes the codes of ``_refused`` verdicts where a function raises ``verdict.code``, and names the handler of a
    tool by hand (``HANDLERS``).

    LIMITS. A code held in any other variable (``failure``, ``error.code``) is not read: ``DYNAMIC`` writes those by hand and holds them in
    one direction only (listed). The walk finds what a handler can raise, not what it surely does: a code the old page listed for a tool
    whose handler has no literal raise of it (``get_render``: ``images_not_offered``, ``values_scope_needed``; ``cancel_render``:
    ``not_in_scope``; ``render``: ``not_found``) is not held in the direction "raised", so the check cannot take it out of an entry."""
    functions = _functions(root)
    failures = []
    for name, entry in table.items():
        if name not in HANDLERS:
            continue
        seen, todo, found, passed = set(), [HANDLERS[name]], {}, set()
        while todo:
            key = todo.pop()
            if key in seen or key not in functions:
                continue
            seen.add(key)
            codes, calls, verdicts, passes = functions[key]
            found.update({code: key for code in codes})
            if passes:
                passed.add(key)
            todo.extend(calls)
        if passed:          # what ``ToolRefusal(verdict.code)`` can say is every code of the verdicts the handler reaches
            for key in seen:
                found.update({TOLD_AS.get(code, code): key for code in functions[key][2]})
        for code, where in sorted(found.items()):
            if code not in set(entry.errors) | set(errors.COMMON) and (name, code) not in CAUGHT:
                failures.append(f"{name}: raises `{code}` (in {where[0]}.{where[1]}) and its `errors` does not list it: add it to the entry")
    for (name, code), why in DYNAMIC.items():
        if name in table and code not in set(table[name].errors) | set(errors.COMMON):
            failures.append(f"{name}: raises `{code}` (dynamic: {why}) and its `errors` does not list it: add it to the entry")
    return failures


RAISED_IN = {"guide_tools.py": None, "tools.py": None, "render_tools.py": None, "proposal_tools.py": None, "proposal_form.py": None,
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


#: codes the first walk missed when an entry dropped them: each is raised by a tool through a verdict, a variable, an alias or an f-string
WAS_MISSED = [("get_render", "images_off"), ("wait_for_render", "images_off"), ("pair", "invalid_code"), ("pair", "too_many_agents"),
              ("render", "source_refused"), ("render", "bad_scale"), ("render", "bad_width"), ("render", "bad_height"),
              ("render", "not_in_scope"), ("render", "values_scope_needed"), ("render", "images_not_offered")]


@pytest.mark.parametrize("name,code", WAS_MISSED)
def test_control_a_code_the_first_walk_missed_is_found_when_an_entry_drops_it(name, code):
    entry = tools.TOOLS[name]
    assert code in entry.errors, "the entry no longer lists it: take it out of WAS_MISSED"
    table = {**tools.TOOLS, name: entry._replace(errors=tuple(c for c in entry.errors if c != code))}
    assert any(f"{name}: raises `{code}`" in line for line in raised_under_handlers(table))

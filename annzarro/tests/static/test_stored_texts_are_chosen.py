"""Every way an agent is answered, and whether the answer can hold a text of a STORED drawing or proposal. Those that can go through the one choice
(``told.choose``); a new tool, MCP method or agent route that is not in the table fails here until somebody says which it is."""
import ast
import inspect
from pathlib import Path

import pytest

AGENT = Path(__file__).resolve().parents[2] / "server" / "agent"
CHOOSES, NONE = "goes through told.choose", "holds no stored drawing or proposal"
#: name -> whether its answer can tell a text of a stored record, and the function that answers
TOOLS = {"render": ("render_tools", "render"), "get_render": ("render_tools", "get_render"), "wait_for_render": ("render_tools", "wait_for_render"),
         "cancel_render": ("render_tools", "cancel_render"), "propose_view": ("proposal_tools", "propose_view"),
         "get_proposal": ("proposal_tools", "get_proposal"), "wait_for_decision": ("proposal_tools", "wait_for_decision"),
         **dict.fromkeys(("pair", "whoami", "describe_dataset", "panel_schema", "list_panel_sets", "check_panel_set", "plot_spec", "get_view"), NONE),
         "withdraw_proposal": NONE,          # an id and a status of the server's own
         "propose_guide": NONE, "get_guide": NONE}          # the same: ``guides.told``, which holds no text of the guide
METHODS = {"ping": NONE, "initialize": NONE, "tools/list": NONE, "tools/call": "the tools above", "resources/read": ("render_tools", "read_resource")}
ROUTES = {("mcp.py", "handle"): "the methods above", ("mcp.py", "end_session"): NONE, ("pair.py", "pair"): NONE, ("guide.py", "_view"): NONE}
#: who may ask the setting: the calls that check a set NOW, the choice itself (of the texts, an SVG drawn before and the
#: page's numbers, by one question), the user's view, which is no stored set, and the description of a dataset (its groups of one cell)
ASKS_VALUES = {("told.py", "choose"), ("tools.py", "get_view"), ("tools.py", "describe_dataset"), ("render_tools.py", "render"), ("proposal_tools.py", "propose_view"), ("tools.py", "check_panel_set"), ("tools.py", "plot_spec")}


def _called(node):
    func = node.func
    return func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""


def _functions(module):
    tree = ast.parse((AGENT / f"{module}.py").read_text(encoding="utf-8"))
    return {n.name: {_called(c) for c in ast.walk(n) if isinstance(c, ast.Call)} for n in tree.body if isinstance(n, ast.FunctionDef)}


def reaches_the_choice(module, name):
    """Whether ``name`` calls ``told.choose``, itself or through functions of its module."""
    functions, seen, todo = _functions(module), set(), [name]
    while todo:
        calls = functions.get(todo[-1], set()) if todo[-1] not in seen else set()
        seen.add(todo.pop())
        if "choose" in calls:
            return True
        todo += [c for c in calls if c in functions and c not in seen]
    return False


def unlisted(names, table, what):
    return [f"{what} `{n}` is not in this table: say whether its answer can hold a text of a stored drawing or proposal" for n in names if n not in table]


def listed_tools():
    from annzarro.server.agent import guide_tools, proposal_tools, render_tools, tools  # noqa: F401  (they register their tools)
    return [t["name"] for t in tools.listing()]


def mcp_methods():
    tree = ast.parse((AGENT / "mcp.py").read_text(encoding="utf-8"))
    return [c.value for n in ast.walk(tree) if isinstance(n, ast.Compare) and isinstance(n.left, ast.Name) and n.left.id == "method"
            for c in n.comparators if isinstance(c, ast.Constant)]


def agent_routes():
    """``(file, view)`` of every ``agent_guard(view, ...)`` in the package."""
    return [(path.name, node.args[0].id) for path in sorted(AGENT.glob("*.py")) for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(node, ast.Call) and _called(node) == "agent_guard" and node.args and isinstance(node.args[0], ast.Name)]


def test_every_tool_method_and_agent_route_is_in_the_table_and_no_entry_is_stale():
    tools, methods, routes = listed_tools(), mcp_methods(), agent_routes()
    assert not unlisted(tools, TOOLS, "tool") + unlisted(methods, METHODS, "MCP method") + unlisted(routes, ROUTES, "agent route")
    assert set(TOOLS) == set(tools) and set(METHODS) == set(methods) and set(ROUTES) == set(routes)


@pytest.mark.parametrize("name,where", [(n, w) for n, w in {**TOOLS, **METHODS}.items() if isinstance(w, tuple)])
def test_an_answer_that_can_hold_a_stored_text_goes_through_the_choice(name, where):
    if name == "propose_view":          # its own answer is the proposal's id, hash and times: written out here, so a new key is looked at
        source = inspect.getsource(__import__("annzarro.server.agent.proposal_tools", fromlist=["x"]).propose_view)
        returned = [n.value for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Return) and isinstance(n.value, ast.Dict)]
        keys = {k.value for d in returned for k in d.keys if isinstance(k, ast.Constant)}
        assert returned and not keys & {"document", "panels", "result", "findings_text", "withheld", "titles"}, keys
        return
    assert reaches_the_choice(*where), f"{name}: {where[0]}.{where[1]} answers a stored record without told.choose"


def test_nothing_else_asks_whether_values_are_allowed():
    asked = set()
    for path in AGENT.glob("*.py"):
        for fn in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(fn, ast.FunctionDef) and any(isinstance(c, ast.Call) and _called(c) == "values_allowed" for c in ast.walk(fn)):
                asked.add((path.name, fn.name))
    assert asked - {("datasets.py", "values_allowed")} == ASKS_VALUES


def test_a_planted_tool_and_a_function_that_does_not_choose_are_found(monkeypatch):
    from annzarro.server.agent import tools
    monkeypatch.setattr(tools, "TOOLS", dict(tools.TOOLS))
    monkeypatch.setattr(tools, "_declare_budgets", lambda: None)
    tools.register("planted_tool", lambda ctx, args: {}, "Planted.", {}, budget=None, returns={})
    found = unlisted(listed_tools(), TOOLS, "tool")
    assert len(found) == 1 and "planted_tool" in found[0]
    assert not reaches_the_choice("proposal_tools", "withdraw_proposal"), "a function that answers without the choice is seen as one"

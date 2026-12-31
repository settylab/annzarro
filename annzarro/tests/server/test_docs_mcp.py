"""The agent docs against the server: the ``/mcp`` tool reference is generated from the tool table and must describe what the tools
answer; the HTTP API page names every agent route; the layouts an agent is told to copy check clean."""
import importlib.util
import json
import types
from pathlib import Path

import pytest

from annzarro.server.agent import guide_tools, limits, proposal_tools, tools  # noqa: F401  (guide_tools and proposal_tools register their tools)
from annzarro.tests.server.agent_helpers import Page, make_world
from annzarro.tests.server.test_agent_mcp import allowed, call, new_session, on_disk
from annzarro.tests.server.test_agent_proposals import doc

ROOT = Path(__file__).resolve().parents[3]
DOCS = ROOT / "docs"


def page_module():
    source = DOCS / "_tools" / "mcp_page.py"
    assert source.exists(), "the generator of the /mcp tool reference is missing"
    spec = importlib.util.spec_from_file_location("mcp_page", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def section(text, name):
    return text.split(f"\n## `{name}`\n", 1)[1].split("\n## ", 1)[0]


def test_the_reference_has_every_tool_with_every_argument_of_its_input_schema():
    module = page_module()
    text = module.render()
    for tool in tools.listing():
        part = section(text, tool["name"])
        schema = tool["inputSchema"]
        for name in schema["properties"]:
            need = "yes" if name in schema["required"] else "no"
            assert f"| `{name}` |" in part and f"| `{name}` | " in part, (tool["name"], name)
            assert any(line.startswith(f"| `{name}` |") and f"| {need} |" in line for line in part.splitlines()), (tool["name"], name)
        if not schema["properties"]:
            assert "Takes no arguments." in part, tool["name"]
        for key in tools.TOOLS[tool["name"]].returns:
            assert f"| `{key}` |" in part, (tool["name"], key)


def test_the_bounds_column_says_one_character_and_one_item_in_the_singular():
    text = page_module().render()
    assert "at least 1 character;" in text or "at least 1 character " in text or "at least 1 character|" in text
    assert "1 characters" not in text and "1 items" not in text and "1 lines" not in text


def test_every_error_code_of_a_tool_has_a_meaning():
    from annzarro.server.agent import errors
    named = {code for entry in tools.TOOLS.values() for code in entry.errors}
    assert named <= set(errors.ERRORS), named - set(errors.ERRORS)
    assert all(errors.ERRORS[code].meaning for code in errors.ERRORS)


def test_the_call_budgets_are_read_from_the_server():
    module = page_module()
    table = types.SimpleNamespace(BUDGETS={"read": limits.collections.namedtuple("B", "per_minute tools")(61, ("whoami",))},
                                  WAITS_PER_USER=2)
    assert "| `read` | 61 | `whoami` |" in module.budget_text(table)


def test_the_reference_states_the_hourly_drawing_limit_and_what_panel_schema_cannot_read():
    from annzarro.server.agent import renders
    from annzarro.server.policy import agents
    text = page_module().render()
    hourly = agents.setting({}, "agent.renders_per_hour")
    assert f"{hourly} drawing requests and {hourly * renders.PLOTS_PER_REQUEST_FACTOR} plots an hour" in text
    assert "| `cannot_read` | the panel schema cannot be read on this server |" in section(text, "panel_schema")


def test_the_http_api_page_names_the_desktop_apps_route():
    from annzarro.server.agent import desktop
    assert f"| `GET {desktop.ROUTE}` |" in (DOCS / "reference" / "http-api.md").read_text(encoding="utf-8")


def walk_every_tool(tmp_path, monkeypatch, on_answer):
    """Call every tool at least once on a world of its own (the refusals each tool lists, too), telling ``on_answer(name, payload,
    is_error)`` of each answer; returns ``{tool: the union of the keys it answered}``. Also the walk of ``test_tool_declared``."""
    monkeypatch.setattr(limits, "take", lambda *a, **k: None)          # no call is refused for its count here: ``take`` says "go"
    app = make_world(tmp_path, auth=False, agent={"connections": True, "guides": True})
    page, client = Page(app, "alice"), app.test_client()
    token, gid = allowed(page, datasets=("a.zarr",), see_view=True)
    seen = {}

    def ask(name, args, by=token, session=None):
        payload, is_error = call(client, by, name, args, session=session)
        on_answer(name, payload, is_error)
        if not is_error:
            seen.setdefault(name, set()).update(set(payload) - {"_inline"})
        return payload

    session = new_session(client)
    ask("pair", {"code": page.post("pairing").get_json()["code"], "name": "Claude"}, by=None, session=session)
    ask("pair", {"code": "AAAA-AAAA", "name": "x"}, by=None, session=new_session(client))
    ask("whoami", {})
    ask("describe_dataset", {"dataset": "a.zarr", "stats": True})
    ask("describe_dataset", {"dataset": "not-given.zarr"})
    ask("panel_schema", {})
    ask("panel_schema", {"panel_type": "cell-plot"})
    ask("panel_schema", {"panel_type": "no-such"})
    ask("list_panel_sets", {"dataset": "a.zarr"})
    ask("check_panel_set", {"dataset": "a.zarr", "set": doc()})
    ask("check_panel_set", {"dataset": "a.zarr", "set": "no such set"})
    ask("check_panel_set", {"dataset": "a.zarr", "set": "https://example.org/x.json"})
    ask("plot_spec", {"dataset": "a.zarr", "set": doc()})
    ask("plot_spec", {"dataset": "a.zarr", "set": doc(), "panel": "cell-plot-nothing"})          # no_such_panel
    ask("plot_spec", {"dataset": "a.zarr", "set": "no such set"})                                # set_not_found
    ask("plot_spec", {"dataset": "a.zarr", "set": "https://example.org/x.json"})                 # source_refused
    ask("get_view", {})
    drawn = ask("render", {"dataset": "a.zarr", "set": doc(), "purpose": "check"})
    ask("get_render", {"id": drawn["id"]})
    ask("cancel_render", {"id": drawn["id"]})
    ask("wait_for_render", {"id": drawn["id"]})
    ask("get_render", {"id": "nothing"})
    assert page.post(f"grants/{gid}/scope", {"dataset": on_disk(app, "a.zarr"), "images": "off"}).status_code == 200
    ask("get_render", {"id": drawn["id"]})          # the user took drawings away after the request
    ask("wait_for_render", {"id": drawn["id"]})
    made = ask("propose_view", {"dataset": "a.zarr", "set": doc(), "mode": "replace", "description": "Two.", "reason": "To see."})
    ask("get_proposal", {"proposal": made["proposal"]})
    monkeypatch.setattr(proposal_tools, "WAIT_MAX_S", 0)
    ask("wait_for_decision", {"proposal": made["proposal"]})
    ask("withdraw_proposal", {"proposal": made["proposal"]})
    ask("get_proposal", {"proposal": "nothing"})
    guide = ask("propose_guide", {"dataset": "a.zarr", "title": "Colors", "controls": ["plot.options"], "texts": ["Open it."]})
    ask("get_guide", {"guide": guide["guide"]})
    ask("get_guide", {"guide": "nothing"})
    return seen


def test_the_tools_answer_with_the_fields_and_errors_the_reference_names(tmp_path, monkeypatch):
    from annzarro.server.agent import errors

    def check(name, payload, is_error):
        entry = tools.TOOLS[name]
        if is_error:
            assert payload["error"] in entry.errors + errors.COMMON, (name, payload)
        else:
            assert set(payload) - {"_inline"} <= set(entry.returns), (name, sorted(set(payload) - set(entry.returns)))
    seen = walk_every_tool(tmp_path, monkeypatch, check)
    assert set(seen) == set(tools.TOOLS), set(tools.TOOLS) - set(seen)      # every tool answered at least once


def test_the_http_api_page_names_every_agent_route(tmp_path):
    text = (DOCS / "reference" / "http-api.md").read_text(encoding="utf-8")
    from annzarro.server.agent import cannot_start
    missing = [] if f"| `GET {cannot_start.ROUTE}` |" in text else [f"GET {cannot_start.ROUTE}"]
    for auth in (False, True):
        app = make_world(tmp_path / str(auth), auth=auth, agent={"connections": True, "visitors": not auth})
        for rule in app.url_map.iter_rules():
            if not rule.endpoint.startswith(("agent.", "admin_agents.")):
                continue
            shown = rule.rule.replace("<", "{").replace(">", "}")
            for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
                if f"| `{method} {shown}` |" not in text:
                    missing.append(f"{method} {shown}")
    assert not missing, sorted(set(missing))


def test_the_reference_is_in_the_contents_and_not_tracked():
    assert "\nmcp-tools\n" in (DOCS / "reference" / "index.md").read_text(encoding="utf-8")
    assert "reference/mcp-tools.md" in (DOCS / ".gitignore").read_text(encoding="utf-8").split()


@pytest.mark.parametrize("name", sorted(p.name for p in (DOCS / "_snippets" / "agents").glob("*.json") if p.name != "with-slips.json"))
def test_a_layout_to_copy_checks_clean(name):
    from annzarro.agent.check import check_panel_set
    result = check_panel_set(str(ROOT / "annzarro" / "tests" / "data" / "fixture_small.zarr"),
                             json.loads((DOCS / "_snippets" / "agents" / name).read_text(encoding="utf-8"))).as_dict()
    assert [f for f in result["findings"] if f["level"] != "note"] == []


def flat(path):
    return " ".join((DOCS / path).read_text(encoding="utf-8").split())


def test_the_personal_server_page_says_a_loopback_server_is_open_to_every_user_of_the_machine():
    text = flat("deployment/personal-server.md")
    assert "needs no login" not in text
    assert "any user of that machine can open any dataset path that the account running the server can read" in text
    assert "annzarro agent unlock" in text


def test_the_sign_in_cookie_on_a_shared_host_without_https_is_written_down():
    assert "## Sign-in cookies on a shared host without HTTPS" in (DOCS / "deployment" / "hosting-checklist.md").read_text(encoding="utf-8")


def test_the_agents_page_shows_the_first_line_of_unlock_and_says_where_errors_come_first():
    text = flat("agents.md")
    assert "Unlock key (one use, valid for a few minutes): <key>" in text
    assert "`as_dict()` and `--json` list errors first" in text

"""Call budgets (M2-CONTRACT 3i): one number for each kind of call, counted for the whole server, and told to the agent.

A second "worker" is the module's memory emptied on one state directory: what refuses then is the file.
"""
import os
import re
from pathlib import Path

import pytest

from annzarro.server import atomic_store
from annzarro.server.agent import activity, grants, limits, owner, tools
from annzarro.tests.server.agent_helpers import Page, make_world
from annzarro.tests.server.test_agent_mcp import allowed, call, drawing, new_session, rpc  # noqa: F401  (a fixture)

REPO = Path(__file__).resolve().parents[3]
CHECK = {"dataset": "a.zarr"}


@pytest.fixture(autouse=True)
def _fresh():
    limits.reset()
    tools._REFUSED.clear()
    yield
    limits.reset()


@pytest.fixture
def agent(tmp_path, monkeypatch):
    """A world with one allowed agent and a clock that moves only by hand (``agent.at``)."""
    class Agent:
        app = make_world(tmp_path, workers=4, threads=4)
        page = Page(app)
        client = app.test_client()
        token, gid = allowed(page)
        at = [limits.clock()]

        def call(self, name, args=None):
            return call(self.client, self.token, name, args)

        def error(self, name, args=None):
            """The stable code of the answer, None for a served call."""
            got = self.call(name, args)
            payload = got[0] if isinstance(got, tuple) else got.get_json()["result"]["structuredContent"]
            return payload.get("error")
    monkeypatch.setattr(limits, "clock", lambda: Agent.at[0])
    return Agent()


def _refusal(reply):
    assert not isinstance(reply, tuple) and reply.status_code == 429, reply
    result = reply.get_json()["result"]
    assert result["isError"] and result["structuredContent"]["error"] == "rate_limited"
    return result["structuredContent"]


def test_the_table_of_budgets_is_the_contracts():
    assert {name: b.per_minute for name, b in limits.BUDGETS.items()} == {
        "read": 60, "work": 12, "wait": 20, "draw": 6, "propose": 6, "figures": 40}
    assert not hasattr(limits, "STATS_COST") and not hasattr(limits, "PER_MINUTE")


def test_sixty_reads_pass_the_next_is_refused_in_the_other_worker_and_the_other_budgets_stay(agent, drawing):  # noqa: F811
    for n in range(60):
        assert agent.error("panel_schema") is None, n
    limits.reset()
    assert _refusal(agent.call("panel_schema"))["budget"] == "read"
    assert agent.error("check_panel_set", CHECK) != "rate_limited"
    assert agent.error("render", {"dataset": "a.zarr", "purpose": "check"}) != "rate_limited"
    assert agent.error("wait_for_render", {"id": "r1"}) != "rate_limited"


def test_twelve_work_calls_then_the_thirteenth_is_refused_while_reads_pass(agent):
    for n in range(6):
        assert agent.error("check_panel_set", CHECK) != "rate_limited", n
        assert agent.error("describe_dataset", {"dataset": "a.zarr", "stats": True}) is None, n
    limits.reset()
    assert _refusal(agent.call("check_panel_set", CHECK))["budget"] == "work"
    assert _refusal(agent.call("describe_dataset", {"dataset": "a.zarr", "stats": True}))["budget"] == "work"
    assert agent.error("whoami") is None and agent.error("describe_dataset", {"dataset": "a.zarr", "stats": False}) is None


def test_six_drawings_asked_then_the_seventh_is_refused_while_reads_pass(agent, drawing):  # noqa: F811
    for n in range(6):
        assert agent.error("render", {"dataset": "a.zarr"}) is None, n
    assert _refusal(agent.call("render", {"dataset": "a.zarr"}))["budget"] == "draw"
    assert agent.error("get_render", {"id": "r1"}) is None


def test_six_proposals_then_the_seventh_is_refused_while_reads_pass(agent):
    for n in range(6):
        assert agent.error("propose_view", {"dataset": "a.zarr", "set": {}, "mode": "replace", "description": "d", "reason": "r"}) \
            != "rate_limited", n
    assert _refusal(agent.call("propose_view", {"dataset": "a.zarr", "set": {}, "mode": "replace", "description": "d",
                                                "reason": "r"}))["budget"] == "propose"
    assert agent.error("panel_schema") is None


def test_twenty_waits_that_return_at_once_then_the_twenty_first_is_refused(agent, drawing):  # noqa: F811
    for n in range(20):
        assert agent.error("wait_for_render", {"id": "r1"}) is None, n
    assert _refusal(agent.call("wait_for_render", {"id": "r1"}))["budget"] == "wait"


def test_the_loop_of_a_careful_agent_twice_over_is_never_refused(agent, drawing):  # noqa: F811
    loop = [("whoami", {}), ("describe_dataset", CHECK), ("describe_dataset", {**CHECK, "stats": True}), ("panel_schema", {}),
            ("list_panel_sets", CHECK), ("check_panel_set", CHECK), ("render", CHECK), ("wait_for_render", {"id": "r1"}),
            ("get_render", {"id": "r1"})]
    for name, args in loop * 2:
        assert agent.error(name, args) != "rate_limited", name


def _used(agent, budget):
    import json
    path = owner.run_dir(agent.app.config) / limits.FILE
    rows = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return len(rows.get(budget, {}).get(agent.gid, []))


@pytest.mark.parametrize("name,args", [("render", {"dataset": "a.zarr", "path": "/x"}), ("render", {"purpose": "check"}),
                                       ("check_panel_set", {"dataset": 7}), ("describe_dataset", {"dataset": "a.zarr", "stats": "yes"}),
                                       ("no_such_tool", {}), ("panel_schema", [1])])
def test_a_call_that_does_not_fit_the_tools_shape_costs_one_read_whatever_tool_it_named(agent, name, args):
    assert agent.error(name, args) in ("bad_arguments", "unknown_tool")
    assert (_used(agent, "read"), _used(agent, "draw"), _used(agent, "work")) == (1, 0, 0)


def test_the_sixty_first_malformed_call_is_rate_limited(agent):
    for _ in range(60):
        assert agent.error("render", {"nope": 1}) == "bad_arguments"
    assert _refusal(agent.call("render", {"nope": 1}))["budget"] == "read"
    assert _refusal(agent.call("no_such_tool"))["budget"] == "read"


def test_the_budget_is_spent_before_the_grant_is_asked(agent, drawing):  # noqa: F811
    """A mutant that asks ``allowed`` first leaves a paused agent's calls uncounted."""
    assert agent.page.post(f"grants/{agent.gid}/pause").status_code == 200
    for n in range(60):
        assert agent.error("get_render", {"id": "r1"}) == "paused", n
    assert _refusal(agent.call("get_render", {"id": "r1"}))["budget"] == "read"


def test_an_out_of_scope_call_and_a_pending_grants_call_spend(agent):
    assert agent.error("describe_dataset", {"dataset": "other.zarr"}) == "not_in_scope"
    assert _used(agent, "read") == 1
    token, gid = agent.page.pair(name="pending")
    assert call(agent.client, token, "panel_schema")[0]["error"] == "not_allowed"
    assert call(agent.client, token, "whoami")[1] is False
    agent.gid = gid
    assert _used(agent, "read") == 2


def test_a_refused_call_spends_nothing_and_writes_nothing(agent, monkeypatch):
    start = agent.at[0]
    for _ in range(60):
        agent.call("panel_schema")
    writes = []
    real = atomic_store.write_json
    monkeypatch.setattr(atomic_store, "write_json", lambda path, *a, **k: (writes.append(os.path.basename(path)), real(path, *a, **k))[1])
    agent.at[0] = start + 30
    for n in range(100):
        if n % 2:
            limits.reset()                  # another worker, which has only the file
        assert agent.call("panel_schema").status_code == 429
    assert writes.count(limits.FILE) == 0
    agent.at[0] = start + 60
    assert agent.error("panel_schema") is None, "early retries did not push the end of the wait back"


def test_the_refusal_says_the_budget_the_number_and_the_seconds_until_the_call_fits(agent):
    start = agent.at[0]
    for n in range(60):
        agent.at[0] = start + n * 0.1
        agent.call("panel_schema")
    agent.at[0] = start + 46.5
    reply = agent.call("panel_schema")
    told = _refusal(reply)
    assert (told["budget"], told["per_minute"], told["retry_after_s"]) == ("read", 60, 14)
    assert reply.headers["Retry-After"] == "14"
    assert told["message"] == ("Too many read calls this minute (60 allowed). Wait 14 seconds, then call again. "
                               "The refused call was not counted.")
    agent.at[0] += 13
    assert agent.call("panel_schema").status_code == 429
    limits.reset()
    assert agent.call("panel_schema").status_code == 429
    agent.at[0] += 1
    assert agent.error("panel_schema") is None


def test_the_second_wait_says_how_long_the_first_ones_mark_has_left(agent, drawing):  # noqa: F811
    drawing.get_render = lambda config, user, grant, rid: {"id": rid, "status": "queued", "done": 0}
    assert limits.begin_wait(agent.app.config, agent.gid, "someone") == "given"
    agent.at[0] += 10
    reply = agent.call("wait_for_render", {"id": "r1"})
    told = _refusal(reply)
    assert (told["budget"], told["retry_after_s"], reply.headers["Retry-After"]) == ("wait", 20, "20")


def _records(agent):
    user = grants.user_key(None)
    return len([r for r in activity.of(agent.app.config, user, limit=1000)[0] if "was not given" in r["text"]])


def test_sixty_refused_names_leave_six_records_and_one_name_leaves_one(agent):
    for n in range(60):
        assert agent.error("describe_dataset", {"dataset": f"no{n}.zarr"}) == "not_in_scope"
    assert _records(agent) == 6
    agent.at[0] += 61
    for _ in range(60):
        agent.call("describe_dataset", {"dataset": "other.zarr"})
    assert _records(agent) == 7


def test_whoami_lists_the_limits_from_the_table(agent):
    told = agent.call("whoami")[0]["limits"]
    assert told == {"per_minute": {n: b.per_minute for n, b in limits.BUDGETS.items()}, "waits_at_once": 1, "proposals_waiting": 3, "renders_waiting": 1,
                    "renders_per_hour": told["renders_per_hour"],
                    "note": "A refused call says how long to wait and is not counted."}
    assert told["renders_per_hour"] > 0


def test_every_tool_is_in_exactly_one_budget_and_its_description_ends_with_it(agent):
    listed = rpc(agent.client, "tools/list").get_json()["result"]["tools"]
    assert {t["name"] for t in listed} == set(tools.TOOLS)
    for tool in listed:
        name = tool["name"]
        held = [b for b, row in limits.BUDGETS.items() if name in row.tools]
        if name == "pair":
            assert not held and "Budget:" not in tool["description"]
            continue
        assert len(held) == 1, f"{name} must be in exactly one budget, not in {held}"
        sentence = f"Budget: {held[0]}, {limits.BUDGETS[held[0]].per_minute} calls a minute."
        if name == "describe_dataset":
            sentence = sentence[:-1] + "; with stats: work, 12 calls a minute."
        assert tool["description"].endswith(sentence), tool["description"]
    named = {t.split(":")[0] for row in limits.BUDGETS.values() for t in row.tools}
    assert named == set(tools.TOOLS) - {"pair"} | {"resources/read"}


def test_initialize_says_that_calls_are_limited(agent):
    told = rpc(agent.client, "initialize", {"protocolVersion": "2025-06-18"}).get_json()["result"]["instructions"]
    assert "Calls are limited per minute by kind; whoami lists the limits." in told


def test_the_agents_page_has_the_table_of_budgets():
    # the page prints the table with the {call-budgets} directive of docs/_tools/one_source.py; its text is what a reader gets
    source = (REPO / "docs" / "agents.md").read_text(encoding="utf-8")
    assert "```{call-budgets}" in source and not re.search(r"^\| `read` \|", source, re.M), "the budgets are typed on the page again"
    import importlib.util
    spec = importlib.util.spec_from_file_location("one_source", REPO / "docs" / "_tools" / "one_source.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    page = module.budgets_table_md()
    rows = {m[1]: (int(m[2]), sorted(re.findall(r"`([^`]+)`", m[3])))
            for m in re.finditer(r"^\| `(read|work|wait|draw|propose|figures)` \| (\d+) \| ([^|]+) \|$", page, re.M)}
    wanted = {name: (b.per_minute, sorted(t.replace(":stats", " with stats") for t in b.tools)) for name, b in limits.BUDGETS.items()}
    assert rows == wanted


def test_the_table_of_budgets_is_right_in_a_fresh_process():
    """The page builds it with nothing imported before: a Calls cell may not depend on who imported the tool modules first."""
    import subprocess
    import sys
    code = ("import sys; sys.path.insert(0, 'docs/_tools'); import one_source; print(one_source.budgets_table_md())")
    out = subprocess.run([sys.executable, "-c", code], cwd=str(REPO), stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, encoding="utf-8", timeout=100)
    assert out.returncode == 0, out.stderr[-400:]
    for tool in ("propose_view", "get_proposal", "wait_for_decision", "withdraw_proposal", "render", "whoami", "describe_dataset with stats"):
        assert f"`{tool}`" in out.stdout, (tool, out.stdout)


def test_a_count_that_cannot_be_written_refuses_and_does_not_say_too_many(agent, monkeypatch):
    real = atomic_store.write_json

    def broken(path, *a, **k):
        if os.path.basename(path) == limits.FILE:
            raise OSError("read-only")
        return real(path, *a, **k)
    monkeypatch.setattr(atomic_store, "write_json", broken)
    told = _refusal(agent.call("panel_schema"))
    assert "could not be counted" in told["message"] and "Too many" not in told["message"]


def _read(agent):
    return rpc(agent.client, "resources/read", {"uri": "annzarro-render://0/x.png"}, agent.token).get_json()["error"]


def test_a_figure_read_over_its_budget_says_how_long_to_wait(agent):
    for n in range(40):
        assert _read(agent)["message"] != "rate_limited", n
    agent.at[0] += 46.5
    assert _read(agent) == {"code": -32002, "message": "rate_limited",
                            "data": {"budget": "figures", "per_minute": 40, "retry_after_s": 14}}


def test_a_paused_agents_figure_reads_are_counted_before_the_grant_is_asked(agent):
    assert agent.page.post(f"grants/{agent.gid}/pause").status_code == 200
    for n in range(40):
        assert _read(agent) == {"code": -32002, "message": "paused"}, n
    assert _read(agent)["message"] == "rate_limited"

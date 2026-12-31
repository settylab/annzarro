"""Review probes for M3b lane 11 (not for merge): the Values gate with the Q33 default, no explicit agent.values."""
import json
import types

import pytest

from annzarro.agent.plotspec import answer as answer_module
from annzarro.server.agent import limits, tools
from annzarro.tests.server.agent_helpers import Page, make_world
from annzarro.tests.server.test_agent_mcp import allowed, call, on_disk
from annzarro.tests.server.test_agent_plot_spec import ASK


@pytest.fixture(autouse=True)
def _fresh():
    limits.reset()
    tools._REFUSED.clear()
    yield
    limits.reset()


from annzarro.tests.server.test_agent_plot_spec import evaluator  # noqa: E402,F401  the stand-in that answers by the gates it is asked with


def shut(calls):
    """True when no call was made with a gate open."""
    return not any(c["values_setting"] or c["grant_tick"] for c in calls)


@pytest.mark.parametrize("auth", [False, True])
def test_probe_default_values(tmp_path, evaluator, auth):
    app = make_world(tmp_path, auth=auth, agent={"connections": True})
    page, client = Page(app, "alice") if auth else Page(app), app.test_client()
    token, gid = allowed(page)
    state = page.get("state").get_json() if page.get("state").status_code == 200 else {}
    print(f"PROBE auth={auth} policy.values={state.get('policy', {}).get('values')}")
    grant_scope = None
    answer, err = call(client, token, "plot_spec", ASK)
    print(f"PROBE auth={auth} untick status={answer['numbers']} evaluator_calls={len(evaluator)}")
    assert answer["numbers"]["status"] == "not_allowed" and shut(evaluator)
    reply = page.post(f"grants/{gid}/scope", {"dataset": on_disk(app, "a.zarr"), "values": True})
    print(f"PROBE auth={auth} tick reply={reply.status_code} {reply.get_json()}")
    answer, err = call(client, token, "plot_spec", ASK)
    print(f"PROBE auth={auth} after tick status={answer['numbers']} evaluator_calls={len(evaluator)}")
    if auth:
        assert reply.status_code == 403 and answer["numbers"]["status"] == "not_allowed" and shut(evaluator)
    else:
        assert reply.status_code == 200 and answer["numbers"]["status"] == "ok" and len(evaluator) == 2 and not shut(evaluator)
    rows = [r["text"] for r in page.get("activity").get_json()["records"]]
    mine = [t for t in rows if "specified the plots" in t]
    print(f"PROBE auth={auth} audit={mine}")
    assert len(mine) == 2 and sum("with their numbers" in t for t in mine) == (0 if auth else 1)


def test_probe_root_admin_login_cannot_tick_without_setting(tmp_path, evaluator):
    app = make_world(tmp_path, auth=True, agent={"connections": True})
    page, client = Page(app, "root"), app.test_client()
    token, gid = allowed(page)
    reply = page.post(f"grants/{gid}/scope", {"dataset": on_disk(app, "a.zarr"), "values": True})
    answer, _ = call(client, token, "plot_spec", ASK)
    print(f"PROBE admin tick={reply.status_code} status={answer['numbers']}")
    assert reply.status_code == 403 and answer["numbers"]["status"] == "not_allowed" and shut(evaluator)

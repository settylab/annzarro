"""The administrator's switch "No agents" in real pages: a page that is open loses the button and says why, once; on again, its agents are paused."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_agents_levels import World, _agent_name, _open_panel, browser, login_server  # noqa: E402,F401

SWITCH = "#policy-no-agents"


@pytest.fixture
def world(login_server, browser, request, tmp_path):  # noqa: F811
    w = World(login_server, browser, _agent_name(request), tmp_path)
    yield w
    w.close()


def _settings(world):
    page = world._signed_in().new_page()
    page.goto(world.root + "/admin#settings")
    page.wait_for_selector(SWITCH)
    return page


def _turn(admin, on):
    with admin.expect_response(lambda r: r.url.endswith("/api/v1/admin/policy") and r.request.method == "PUT") as done:
        admin.locator(SWITCH).set_checked(on)
    assert done.value.status == 200


@pytest.mark.parametrize("size", [(1440, 900), (390, 800)])
def test_an_open_page_loses_its_agents_at_once_and_finds_them_paused(world, size):
    page = world.page()
    page.set_viewport_size({"width": size[0], "height": size[1]})
    _open_panel(page)
    world.propose(9)
    admin = _settings(world)
    admin.set_viewport_size({"width": size[0], "height": size[1]})
    assert admin.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
    _turn(admin, True)
    try:
        page.wait_for_selector("#btn-agents", state="hidden", timeout=15000)
        assert page.get_by_text("An administrator has turned agents off here.").count() == 1
        assert not page.locator("#agents-panel").is_visible()
        fresh = world._signed_in().new_page()
        fresh.goto(world.root + "/")
        assert "js/agents" not in fresh.content()
        with pytest.raises(Exception):
            world.agent.tool("whoami")
        page.wait_for_selector(".notification[data-stays='1']:has-text('An administrator has turned agents off here.')", timeout=1000)
    finally:
        _turn(admin, False)
    page.wait_for_selector("#btn-agents:not([hidden])", timeout=45000)
    page.get_by_text("Yours are paused: open Agents and press Resume all agents to go on.").wait_for()
    assert page.get_by_text("An administrator has turned agents off here.").count() == 0
    state = world.state()
    assert state["paused"] and not [p for p in state["proposals"] if p["status"] == "pending"]
    page.locator("#btn-agents").click()
    with page.expect_response(lambda r: "pause-all" in r.url) as resumed:
        page.get_by_role("button", name="Resume all agents").click()
    assert resumed.value.status == 200 and not world.state()["paused"]
    assert world.agent.tool("whoami")["isError"] is False

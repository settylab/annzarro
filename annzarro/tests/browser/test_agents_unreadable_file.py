"""A file of the agents' state is damaged while a page is open: the button says that agents cannot work, and why; whole again, the page goes on."""
import os

import pytest

playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_agents_levels import World, _agent_name, _open_panel, _serve, browser  # noqa: E402,F401


@pytest.fixture(scope="module", params=[False, True], ids=["the owner", "an administrator"])
def server(request, tmp_path_factory):
    yield from _serve(tmp_path_factory, request.param)


@pytest.fixture
def world(server, browser, request, tmp_path):  # noqa: F811
    w = World(server, browser, _agent_name(request), tmp_path)
    yield w
    w.close()


@pytest.mark.parametrize("size", [(1440, 900), (390, 800)])
def test_the_page_says_why_no_agent_works_and_goes_on_by_itself(world, size):
    page = world.page()
    page.set_viewport_size({"width": size[0], "height": size[1]})
    _open_panel(page)
    path = os.path.join(world.state_dir, "agents.json")
    with open(path, encoding="utf-8") as f:
        whole = f.read()
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(whole[: len(whole) // 2])
        page.wait_for_selector("#btn-agents[data-state='cannot-start']", timeout=15000)
        assert page.locator("#btn-agents").get_attribute("aria-label") == "Agents: a file cannot be read"
        assert not page.locator("#agents-panel").is_visible()
        page.locator("#btn-agents").click()
        dialog = page.locator(".modal.show")
        dialog.wait_for()
        said = dialog.inner_text()
        assert "Agents cannot work now." in said and "restart AnnZarro" not in said
        assert path in said, "both may read paths of this computer; whoever may not is told none (test_agent_unreadable_file.py)"
        assert dialog.evaluate("(d) => { const c = d.querySelector('.modal-content'); return c.scrollWidth <= c.clientWidth + 1; }")
    finally:
        with open(path, "w", encoding="utf-8") as f:
            f.write(whole)
    page.keyboard.press("Escape")
    page.wait_for_selector("#btn-agents:not([data-state='cannot-start'])", timeout=45000)
    assert world.state()["grants"]


def test_a_long_path_is_read_whole_in_a_narrow_window(world):
    page = world.page()
    page.set_viewport_size({"width": 390, "height": 800})
    path = "/srv/" + "a_folder_with_a_long_name_and_no_place_to_break/" * 3 + "agents.json"
    page.route("**/api/v1/agent/state*", lambda route: route.fulfill(status=503, json={
        "error": "state_unreadable", "message": "", "reason": f"AnnZarro cannot read {path}", "advice": "Put back a copy"}))
    page.wait_for_selector("#btn-agents[data-state='cannot-start']", timeout=45000)
    page.locator("#btn-agents").click()
    dialog = page.locator(".modal.show .modal-body")
    dialog.get_by_text(path).wait_for()
    assert dialog.evaluate("(d) => d.scrollWidth <= d.clientWidth"), "the path runs out of the dialog"

"""A data directory given by a relative path (``annzarro start --data-dir data``): the dataset the page has open can be given to an agent,
which reads it by the name it is told, and a proposal for it opens. Against the real routes, with a page and an agent.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

from annzarro.tests.browser.test_agents_levels import World, _agent_name, _open_panel, _size_is, browser  # noqa: F401  (a fixture)
from annzarro.tests.browser.test_agents_proposals import P1
from annzarro.tests.browser.test_agents_same_name import OPEN, SHORT, SUBSET, _card, _is_report, counted_with_values_only, serve
from annzarro.tests.browser.test_what_will_change import plot, view_of


@pytest.fixture(scope="module", params=["", "./"], ids=["data", "./data"])
def server(request, tmp_path_factory):
    yield from serve(tmp_path_factory, request.param)


@pytest.fixture
def world(server, browser, request, tmp_path):  # noqa: F811
    w = World(server, browser, _agent_name(request), tmp_path)
    yield w
    w.close()


def test_the_open_dataset_is_given_read_and_proposed_for(world):
    page = world.page(SHORT)
    assert not os.path.isabs(page.evaluate("() => window.annzarro.getDataset().path")), "the page has it by the relative path"
    _open_panel(page, "Agents")
    page.click("#agents-panel button:has-text('Add this dataset')")
    with page.expect_response(lambda r: "/scope" in r.url) as added:
        page.click(".session-card-ask button:has-text('Add it')")
    assert added.value.status == 200, added.value.text()
    given = world.grant()["datasets"]
    assert len(given) == 2 and os.path.samefile(given[1], world.b)
    assert SHORT in world.tool("whoami")["datasets"]
    assert str(OPEN) in str(world.tool("describe_dataset", dataset=SHORT))
    made = world.tool("propose_view", dataset=SHORT, set={"view": view_of({P1: plot(P1, pointSize=9, autoPointSize=False)}, subset=SUBSET)},
                      mode="replace", description="larger points", reason="to look")
    accept = f"{_card(page, made)} button:text-is('Accept')"
    with page.expect_response(_is_report, timeout=45000):
        page.click(accept, timeout=30000)
    _size_is(page, 9)
    assert world.status(made)["status"] == "accepted"
    counted_with_values_only(world, given[1], made, OPEN)

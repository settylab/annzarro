"""From the press on a stop nothing of the agent is applied without a press, whenever the server answers (static/js/agents/api.js, ``stopping``): a real
server, an agent that may change the view, and the stop's answer held on its way.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import socket
import ssl
from urllib.parse import urlsplit

import pytest

from annzarro.agent import wire
from annzarro.tests.browser.test_agents_levels import P1, _open_panel, _set_level, _size, _size_is, browser, owner_server, plot, view_of, world  # noqa: F401
from annzarro.tests.browser.waits import card_stood, expect_stays

STOPS = {"Pause": ("pause-{}", "**/grants/*/pause*"), "Pause all": ("pause-all", "**/pause-all*")}


def _open(world):  # noqa: F811
    """A page whose agent may change the view, and the requests it sends to accept a change."""
    page = world.page()
    _set_level(world, page, "change")
    accepts = []
    page.on("request", lambda request: accepts.append(request.url) if "/proposals/" in request.url and "/accept" in request.url else None)
    return page, accepts


def _press(world, page, stop="Pause"):  # noqa: F811
    """The stop is pressed and its request held, with the panel shut again: what waits."""
    key, url = STOPS[stop]
    held = []
    page.route(url, lambda route: held.append(route))
    _open_panel(page)
    found = page.locator(f"[data-focus-key='{key.format(world.gid)}']")
    found.wait_for(timeout=20000)
    card_stood(page)
    found.click()
    page.wait_for_function("() => document.querySelector('.agents-stopping').textContent === 'Pausing…'", timeout=2000)
    page.evaluate("() => document.querySelector('#agents-panel .btn-close').click()")
    return held


def _asks_and_ends(world):  # noqa: F811
    """The agent's request leaves, and the agent is gone before an answer."""
    agent, context = world.agent, ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    context.load_cert_chain(agent.certificate)
    host = urlsplit(agent.address).hostname
    text = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "propose_view", "arguments": {
        "dataset": world.a, "set": {"view": view_of({P1: plot(P1, pointSize=9, autoPointSize=False)})}, "mode": "replace", "description": "points of size 9", "reason": "to look"}}}).encode()
    with context.wrap_socket(socket.create_connection((host, agent.port), timeout=40)) as sock:
        sock.sendall(f"POST {wire.MCP_PATH} HTTP/1.1\r\nHost: {host}\r\nContent-Type: application/json\r\nContent-Length: {len(text)}\r\n\r\n".encode() + text)


@pytest.mark.parametrize("ended", [False, True], ids=["the agent stays", "the agent has ended"])
@pytest.mark.parametrize("stop", STOPS)
def test_a_change_that_comes_after_the_press_is_not_applied(world, stop, ended):  # noqa: F811
    page, accepts = _open(world)
    held = _press(world, page, stop)
    label = "() => document.querySelector('#btn-agents').getAttribute('aria-label')"
    before = page.evaluate(label)
    _asks_and_ends(world) if ended else world.propose(9)
    page.wait_for_function(f"(before) => {{ const now = ({label})(); return now !== before && / waiting/.test(now); }}", arg=before, timeout=20000)      # the page has heard of it
    expect_stays(lambda: _size(page) == 3 and not accepts, "nothing opens, and nothing is accepted", page=page, seconds=4.0)
    assert held
    held[0].continue_()
    expect_stays(lambda: _size(page) == 3 and not accepts, "nor once the server has answered", page=page, seconds=4.0)


@pytest.mark.parametrize("at", ["it is read", "it is accepted"])
def test_a_change_under_way_ends_at_the_press(world, at):  # noqa: F811
    """The page reads a proposal, then asks the server to accept it: a stop pressed meanwhile keeps it from the screen."""
    page, accepts = _open(world)
    waits = []
    ours = (lambda url: "/proposals/" in url and "/accept" in url) if at == "it is accepted" else (lambda url: url.split("?")[0].rsplit("/", 2)[-2] == "proposals")
    page.route(ours, lambda route: waits.append(route))
    with page.expect_request(lambda request: ours(request.url), timeout=20000):      # the page is at it
        proposed = world.propose(9)
    expect_stays(lambda: _size(page) == 3, "the change waits for its answer", page=page, seconds=1.0)
    assert waits
    _press(world, page)
    for route in waits:
        route.continue_()
    expect_stays(lambda: _size(page) == 3, "it does not come", page=page, seconds=4.0)
    assert bool(accepts) == (at == "it is accepted")
    assert world.status(proposed)["applied"] is None


def test_a_stop_that_was_refused_stops_nothing(world):  # noqa: F811
    page, _accepts = _open(world)
    held = _press(world, page)
    held[0].fulfill(status=409, content_type="application/json", body='{"error": "bad_status", "message": "refused"}')
    page.wait_for_function("() => !document.querySelector('.agents-stopping').textContent", timeout=5000)
    world.propose(9)
    _size_is(page, 9)


def test_a_stop_the_server_could_not_keep_is_said_as_that(world):  # noqa: F811
    page, _accepts = _open(world)
    held = _press(world, page)
    held[0].fulfill(status=503, content_type="application/json", body='{"error": "AnnZarro is busy. Try again in a moment.", "reason": "busy"}')
    page.wait_for_function("() => document.getElementById('agents-panel').textContent.includes('This was not kept. Try again.')", timeout=5000)


def test_an_answer_of_a_proxy_is_none_of_the_servers(world):  # noqa: F811
    """The Pause may still wait in AnnZarro, whose state says "not paused" until then."""
    page, accepts = _open(world)
    held = _press(world, page)
    held[0].fulfill(status=504, content_type="text/html", body="<h1>Gateway Time-out</h1>")
    page.wait_for_function("() => !document.querySelector('.agents-stopping').textContent", timeout=5000)
    assert "may or may not have arrived" in page.evaluate("() => document.getElementById('agents-panel').textContent")
    assert not world.grant()["paused"]
    world.propose(9)
    expect_stays(lambda: _size(page) == 3 and not accepts, "nothing opens, and nothing is accepted", page=page, seconds=6.0)


SAYS = "A stop you pressed had no answer, so this waits for you. Press the stop again."


@pytest.mark.parametrize("how", ["it has no answer yet", "a proxy answers"])
def test_the_card_says_that_a_stop_had_no_answer_until_one_has(world, how):  # noqa: F811
    page, _accepts = _open(world)
    held = _press(world, page)
    if how == "a proxy answers":
        held[0].fulfill(status=504, content_type="text/html", body="<h1>Gateway Time-out</h1>")
    card = f"[data-proposal='{world.propose(9)['proposal']}'] .agents-why-waits"
    _open_panel(page, "For you")
    page.locator(card, has_text=SAYS).wait_for(timeout=20000)
    assert _size(page) == 3
    if how == "a proxy answers":
        page.unroute("**/grants/*/pause*")
        _open_panel(page)
        card_stood(page)
        page.click(f"[data-focus-key='pause-{world.gid}']")
        _open_panel(page, "For you")
    else:
        held[0].continue_()
    page.locator(card, has_text="This agent is paused.").wait_for(timeout=20000)
    assert world.grant()["paused"]

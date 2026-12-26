"""The page a share link leads to, in a real browser: the token leaves the address before anything is asked, and is sent only at the press."""
import json

import pytest

playwright = pytest.importorskip("playwright.sync_api")

from annzarro.server import share_routes  # noqa: E402
from annzarro.tests.browser.test_agents_levels import World, _agent_name, browser, login_server  # noqa: E402,F401

BUTTON = "#share-open"


@pytest.fixture
def world(login_server, browser, request, tmp_path):  # noqa: F811
    w = World(login_server, browser, _agent_name(request), tmp_path)
    yield w
    w.close()


@pytest.fixture
def token(world):
    return world.user("POST", "/api/v1/share/links?dataset_path=a.zarr", {"for": "Jane"})["token"]


def _guest(world, link, size=(1440, 900)):
    """A browser without an account at the link's page, and every request it makes: (method, address, body)."""
    context = world.browser.new_context(viewport={"width": size[0], "height": size[1]})
    world.contexts.append(context)
    page, asked = context.new_page(), []
    page.on("request", lambda r: asked.append((r.method, r.url, r.post_data)))
    page.goto(f"{world.root}/share#{link}")
    page.wait_for_selector(BUTTON)
    page.wait_for_function("() => !location.hash")
    return page, asked


@pytest.mark.parametrize("size", [(1440, 900), (390, 800)])
def test_the_token_leaves_the_address_and_is_sent_once_at_the_press(world, token, size):
    page, asked = _guest(world, token, size)
    assert token not in page.url and token not in page.content()
    assert not [a for a in asked if a[0] != "GET" or token in a[1]]        # nothing is told before the press
    assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
    with page.expect_request(lambda r: r.is_navigation_request() and "dataset_path=" in r.url) as opened:
        page.click(BUTTON)
    assert opened.value.url == f"{world.root}/?dataset_path=a.zarr"
    told = [a for a in asked if token in a[1] or token in (a[2] or "")]
    assert [(method, url, json.loads(body)) for method, url, body in told] == [("POST", f"{world.root}/api/v1/share/open", {"token": token})]
    reply = page.context.request.get(f"{world.root}/api/v1/data/fingerprint?dataset_path=a.zarr")
    assert reply.status == 200
    page.wait_for_url(f"{world.root}/?dataset_path=**")          # the page that comes, not the one that is leaving
    page.go_back()
    assert token not in page.url


def test_a_used_link_says_so_and_the_button_can_be_pressed_again(world, token):
    first, _ = _guest(world, token)
    with first.expect_response(lambda r: r.url.endswith("/share/open")) as done:
        first.click(BUTTON)
    assert done.value.status == 200
    second, _ = _guest(world, token)
    second.click(BUTTON)
    second.get_by_text(share_routes.NOT_OPEN).wait_for()
    assert second.locator(BUTTON).is_enabled() and second.url.startswith(f"{world.root}/share")


def test_somebody_signed_in_is_told_to_take_a_private_window(world, token):
    page = world._signed_in().new_page()
    page.goto(f"{world.root}/share#{token}")
    page.wait_for_function("() => !location.hash")
    with page.expect_response(lambda r: r.url.endswith("/share/open")) as done:
        page.click(BUTTON)
    page.wait_for_function("() => document.getElementById('share-said').textContent")
    assert page.inner_text("#share-said") == "You are signed in here. Open the link in a private window."
    assert done.value.status == 409 and page.locator(BUTTON).is_enabled()
    guest, _ = _guest(world, token)
    with guest.expect_response(lambda r: r.url.endswith("/share/open")) as opened:
        guest.click(BUTTON)
    assert opened.value.status == 200, "it was not used up"


def test_a_second_link_says_that_it_closes_the_first_and_opens_at_the_next_press(world, token):
    page, _ = _guest(world, token)
    page.click(BUTTON)
    page.wait_for_url(f"{world.root}/?dataset_path=**")
    page.goto(f"{world.root}/share#{token}")
    page.click(BUTTON)              # the same link again: nothing to ask
    page.wait_for_url(f"{world.root}/?dataset_path=**")
    second = world.user("POST", "/api/v1/share/links?dataset_path=a.zarr", {"for": "Jane"})["token"]
    page.goto(f"{world.root}/share#{second}")
    page.click(BUTTON)
    page.get_by_text("This browser has another shared dataset open. Opening this one closes it; you may need a new link for it.").wait_for()
    assert page.inner_text(BUTTON) == "Open this one instead" and page.url.startswith(f"{world.root}/share")
    with page.expect_request(lambda r: r.is_navigation_request() and "dataset_path=" in r.url):
        page.click(BUTTON)


PRESSING = """
window.sent = [];
window.fetch = async (url, init) => {
    window.sent.push({ at: performance.now(), body: JSON.parse(init.body) });
    if (window.sent.length > 1) return new Promise(() => {});
    return new Response(JSON.stringify({ error: 'Another one is open.', reason: 'another_open' }), { status: 409 });
};
setInterval(() => {
    const button = document.getElementById('share-open');
    if (!button) return;
    window.since ??= performance.now();
    button.click();
}, 10);
"""


def test_a_press_meant_for_the_page_before_opens_nothing(world, token):
    """Somebody who presses all the time: neither the button that has just come nor the one that has just changed takes it."""
    context = world.browser.new_context()
    world.contexts.append(context)
    page = context.new_page()
    page.add_init_script(PRESSING)
    page.goto(f"{world.root}/share#{token}")
    page.wait_for_function("() => window.sent.length === 2")
    since, sent = page.evaluate("() => [window.since, window.sent]")
    assert [one["body"] for one in sent] == [{"token": token}, {"token": token, "instead": True}]
    gaps = [sent[0]["at"] - since, sent[1]["at"] - sent[0]["at"]]
    assert min(gaps) >= 590, gaps


@pytest.mark.parametrize("told", ["document.dispatchEvent(new Event('visibilitychange'))", "window.dispatchEvent(new Event('focus'))"],
                         ids=["back in sight", "a window over it closed"])
def test_the_button_takes_no_press_when_the_page_comes_back(world, token, told):
    page, _ = _guest(world, token)
    playwright.expect(page.locator(BUTTON)).to_be_enabled()
    page.focus(BUTTON)
    assert page.evaluate(f"(at) => {{ {told}; return document.querySelector(at).disabled; }}", BUTTON)
    playwright.expect(page.locator(BUTTON)).to_be_enabled()
    playwright.expect(page.locator(BUTTON)).to_be_focused()


def test_a_server_that_does_not_answer_is_said(world, token):
    page, _ = _guest(world, token)
    page.route("**/api/v1/share/open", lambda route: route.abort())
    page.click(BUTTON)
    page.get_by_text("AnnZarro did not answer. Try again.").wait_for()
    assert page.locator(BUTTON).is_enabled()

"""The administrator revokes two agents while the first answer is out: the second goes, and each row says its own.

The page and its server are the product's; the two agent routes are answered here, so that one answer can be held back.
"""
import json
from types import SimpleNamespace

import pytest

playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_admin_limits import _sign_in, browser, server  # noqa: E402,F401 (the fixtures)
from annzarro.tests.server.admin_helpers import ADMIN, USER  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402

GA, GB = "[data-grant=gA]", "[data-grant=gB]"


def _grant(gid, name, status):
    return {"id": gid, "user": USER, "name": name, "status": status, "created": "2026-12-11T14:00:00Z", "last_used": None,
            "last_address": None, "datasets": ["a.zarr"], "paused": False}


@pytest.fixture
def admin(browser, server):
    """The administrator's page on the Users table, with two agents of one user, A and B; A's Revoke is not answered until the test does."""
    url, _ = server
    context = browser.new_context(viewport={"width": 1300, "height": 1000})
    page = context.new_page()
    errors, sent, held = [], [], []
    status = {"gA": "allowed", "gB": "allowed"}
    page.on("pageerror", lambda e: errors.append(str(e)))
    _sign_in(page, url, ADMIN)

    def the_page(route):
        reply = route.fetch()
        body = reply.text()
        if 'name="annzarro-agents"' not in body:
            body = body.replace("<title>", '<meta name="annzarro-agents" content="1"><title>')
        route.fulfill(response=reply, body=body)

    def agents(route):
        rows = [_grant("gA", "Agent A", status["gA"]), _grant("gB", "Agent B", status["gB"])]
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"agents": rows}))

    def revoke(route):
        gid = route.request.url.rstrip("/").split("/")[-2]
        sent.append(gid)
        if gid == "gA":
            held.append(route)                  # no answer, for as long as the test says
            return
        status[gid] = "revoked"
        route.fulfill(status=200, content_type="application/json", body="{}")

    page.route(url + "/admin", the_page)
    page.route("**/api/v1/admin/agents", agents)
    page.route("**/api/v1/admin/agents/*/revoke", revoke)
    page.goto(url + "/admin#users")
    page.locator('[data-action="agents"]').click()
    yield SimpleNamespace(page=page, panel=page.locator("#user-agents"), sent=sent, held=held, status=status)
    wait_for_late_errors(page)
    assert not errors, errors
    context.close()


LATE = "Agent A: AnnZarro has not answered, so it is not known whether the agent is revoked. Stopping AnnZarro stops the agent; after starting it again, look here whether it is revoked."


def _revoke_a(admin):
    admin.panel.locator(f'{GA} [data-action="revoke-agent"]').click()
    admin.panel.locator('[data-action="confirm-revoke-agent"]').dblclick()
    playwright.expect(admin.panel.locator(GA)).to_contain_text("Revoking…")


def _answer_a(admin):
    admin.status["gA"] = "revoked"
    admin.held[0].fulfill(status=200, content_type="application/json", body="{}")


def test_a_revoke_without_an_answer_holds_no_other_revoke(admin):
    page, panel = admin.page, admin.panel
    _revoke_a(admin)
    panel.locator(f'{GB} [data-action="revoke-agent"]').click()
    playwright.expect(panel.locator("#agents-revoke-ask")).to_contain_text("Agent B")
    panel.locator('[data-action="confirm-revoke-agent"]').click()
    playwright.expect(page.locator("#user-agents " + GB)).to_contain_text("revoked")
    playwright.expect(page.locator("#agents-late")).to_have_text(LATE, timeout=10000)
    assert admin.sent == ["gA", "gB"], admin.sent
    _answer_a(admin)
    playwright.expect(page.locator("#user-agents " + GA)).to_contain_text("revoked")
    playwright.expect(page.locator("#agents-late")).to_have_text("")


@pytest.mark.parametrize("meanwhile", ["nothing", "its 2 s are over", "its answer comes"])
def test_a_press_held_while_the_other_revoke_moves_on_is_not_lost(admin, meanwhile):
    page, panel = admin.page, admin.panel
    _revoke_a(admin)
    late = page.locator("#agents-late")
    if meanwhile == "nothing":
        playwright.expect(late).to_have_text(LATE, timeout=10000)
    panel.locator(f'{GB} [data-action="revoke-agent"]').click()
    yes = panel.locator('[data-action="confirm-revoke-agent"]')
    box = yes.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    if meanwhile == "its 2 s are over":
        playwright.expect(late).to_have_text(LATE, timeout=10000)
    elif meanwhile == "its answer comes":
        with page.expect_response("**/api/v1/admin/agents"):
            _answer_a(admin)
    waits.expect_stays(lambda: yes.bounding_box() == box, "the button under the pointer stays where it is", page=page)
    page.mouse.up()
    playwright.expect(page.locator("#user-agents " + GB)).to_contain_text("revoked")
    assert admin.sent == ["gA", "gB"], admin.sent

import json, time
import pytest
from annzarro.tests.browser.test_agents_page import *  # noqa
from annzarro.tests.browser.test_agents_page import _open, _ready, _crafted_link


@pytest.mark.asks_before_links
def test_diag(on_server, browser):
    root, _ = on_server
    mock = AgentMock()
    mock.grants = [grant("g1", see_view=True, last_used=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))]
    ctx, page = _open(browser, root, mock, path=_crafted_link())
    logs = []
    page.on("console", lambda m: logs.append(m.text[:200]))
    _ready(page)
    page.wait_for_selector("#open-link-modal.show", timeout=60000)
    page.click("#open-link-cancel")
    page.wait_for_selector("#open-link-modal.show", state="hidden")
    page.wait_for_timeout(1500)
    a = page.evaluate("() => ({href: location.href.slice(0,120), hash: location.hash.length, ss: JSON.stringify(Object.entries(sessionStorage)).slice(0,600), nav: performance.getEntriesByType('navigation')[0].type})")
    page.reload()
    page.wait_for_timeout(6000)
    b = page.evaluate("() => ({href: location.href.slice(0,120), hash: location.hash.length, ss: JSON.stringify(Object.entries(sessionStorage)).slice(0,600), nav: performance.getEntriesByType('navigation')[0].type, modal: !!document.querySelector('#open-link-modal.show')})")
    assert False, json.dumps({"after_cancel": a, "after_reload": b, "logs": logs[-15:]}, indent=1)

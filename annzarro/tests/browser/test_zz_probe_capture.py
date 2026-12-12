import json
from annzarro.tests.browser.test_what_will_change import *  # noqa


def test_probe(server, browser):
    same = {P1: plot(P1, color={"type": "obs", "key": "grp", "column": ""}), T1: table(T1)}
    page, seen = open_page(browser, link(server, DATA["store"], same))
    page.wait_for_selector(f".tile[data-tile-id='{T1}']", timeout=60000)
    v = page.evaluate("async () => { const m = await import('/static/js/session-manager.js'); return m.SessionManager.captureView(); }")
    print("PROBE", json.dumps({"layout": v["layout"]["hierarchy"], "cfg": v["layout"]["panelConfigs"]}, sort_keys=True))
    print("PROBELINK", json.dumps(view_of(same), sort_keys=True))

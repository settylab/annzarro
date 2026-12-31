"""What the owner of a dataset is promised about a share link, asked as a program asks it: by requests alone, without the page, with the real settings.
And what is kept of the guest's machine: nothing, in the links' file and in the list; the audit log has the address."""
import re
import threading

import pytest

from annzarro.server import share_links
from annzarro.server.admin import audit, state_dir
from annzarro.tests.server.share_browser import Browser
from annzarro.tests.server.test_share_rights import site     # noqa: F401
from annzarro.tests.server.test_share_routes import API, made
from annzarro.tests.server.test_share_switch import listed, read

FAR, WORDS = "198.51.100.23", "Mozilla/5.0 (Quaint Machine 7) Oddbrowser/1.2"


def _make(who, own):
    reply = who.post(f"{API}/links", {}, query_string={"dataset_path": own})
    return reply.status_code, reply.get_json().get("reason")


def test_an_account_without_the_right_makes_no_link_whatever_it_sends(site):     # noqa: F811
    assert _make(Browser(site.app, "bob"), site.own) == (403, "may_not_share")
    site.tick(False)
    assert _make(site.alice, site.own) == (403, "may_not_share")
    site.tick(True)
    site.mode("admins")
    assert _make(site.alice, site.own) == (403, "may_not_share")
    with site.app.app_context():
        assert share_links.read(site.config) == {}


def test_the_address_copied_from_the_browser_that_opened_the_link_opens_nothing_elsewhere(site):     # noqa: F811
    used, jane, _ = site.links()
    other = Browser(site.app)
    assert read(jane, site.own) == (200, None) and read(other, site.own) == (401, "login_required")
    page = other.get("/", query_string={"dataset_path": "a.zarr"})
    assert page.status_code == 302 and "/login" in page.headers["Location"]
    assert other.post(f"{API}/open", {"token": used["token"]}).status_code == 404


def test_of_several_browsers_that_press_at_once_one_reads_the_dataset(site):     # noqa: F811
    token, browsers = made(site.alice, site.own)["token"], [Browser(site.app) for _ in range(6)]
    start, codes = threading.Barrier(len(browsers)), []

    def press(browser):
        start.wait()
        codes.append(browser.post(f"{API}/open", {"token": token}).status_code)
    threads = [threading.Thread(target=press, args=(browser,)) for browser in browsers]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert sorted(codes) == [200] + [404] * 5
    assert sorted(read(browser, site.own)[0] for browser in browsers) == [200] + [401] * 5


@pytest.mark.parametrize("who", ["alice", "root"])
def test_nothing_of_the_guests_machine_is_kept_or_told_but_in_the_audit_log(site, monkeypatch, who):     # noqa: F811
    monkeypatch.setattr("annzarro.server.share_policy.plain_http", lambda config: True)
    link, far = made(site.alice, site.own), Browser(site.app, address=FAR)
    assert far.post(f"{API}/open", {"token": link["token"]}, headers={"User-Agent": WORDS}).status_code == 200
    now = share_links.clock()
    monkeypatch.setattr(share_links, "clock", lambda: now + 3600)
    assert read(far, site.own) == (200, None)
    with open(share_links._path(site.config), encoding="utf-8") as handle:
        kept = handle.read()
    told = (site.alice if who == "alice" else site.root).get(f"{API}/links").get_data(as_text=True)
    assert "browsers" in kept and link["id"] in told
    assert [(name, word) for name, text in (("file", kept), ("list", told)) for word in (FAR, "Quaint", "Oddbrowser") if word in text] == []
    row = listed(site.root, link["id"])
    assert re.fullmatch(r"\d{4}-\d\d-\d\d", row["last"]) and row["opened"] == 1, "the day and no more"
    with site.app.app_context():
        with open(state_dir(site.config) + "/" + audit.FILE_NAME, encoding="utf-8") as handle:
            assert any("share.opened" in line and FAR in line for line in handle)

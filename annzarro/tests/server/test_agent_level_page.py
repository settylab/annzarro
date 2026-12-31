"""A level given to an agent ends with the page it was given in: the server draws nothing by it for another load of a page, and a page that was
loaded anew has none. What the user pressed for, and Always, are every page's."""
import pytest

from annzarro.server import atomic_store
from annzarro.server.agent import grants, levels
from annzarro.tests.server.agent_keys import Tab
from annzarro.tests.server.test_agent_level_images import _fresh_limits, no_kept_walk, site  # noqa: F401
from annzarro.utils import host_words


def anew(site, load="c"):
    """The agent's page, loaded once more."""
    return Tab(site.app, "a", site.a.user, load=load)


def told(tab, rid):
    """Whether ``tab`` is told that the drawing waits for a press."""
    return next(r["consent_needed"] for r in tab.poll()["renders"] if r["id"] == rid)


def refused(reply):
    return (reply.status_code, reply.get_json().get("error")) == (409, "needs_consent")


def level(site):
    return levels.of(site.app.config, {"id": site.gid})["level"]


def gives_back(site, tab):
    """What ``tab`` says of its level as it closes."""
    return tab.post(f"grants/{site.gid}/level", {"level": "ask", "page": tab.load, "renew": True})


def keep(site, tab, seconds):
    """``tab`` keeps the level it holds and asks for its state, as an open page does, for ``seconds``."""
    for _ in range(seconds // 30):
        site.clock.on(30)
        tab.poll()
        levels.renew(site.app.config, grants.user_key(tab.user), site.gid, "change", tab.load)


@pytest.mark.parametrize("closes", ["without a word", "with a word"])
@pytest.mark.parametrize("after", [2, 60, 140])
def test_a_page_loaded_anew_asks(site, closes, after):
    assert site.let("change").status_code == 200
    if closes == "with a word":
        assert site.a.bye().status_code == 200
    page = anew(site)
    site.clock.on(after)
    page.poll()
    assert level(site) == "ask"
    rid = site.drawing()
    assert told(page, rid) is True and refused(site.claim(rid, page))


def test_what_waits_as_the_page_is_loaded_anew_asks_in_it(site):
    assert site.let("change").status_code == 200
    rid = site.drawing()
    page = anew(site)
    assert refused(site.claim(rid, page)), "before the new load has said a word"
    assert told(page, rid) is True and refused(site.claim(rid, page))
    assert page.post(f"renders/{rid}/consent").status_code == 200
    assert told(page, rid) is False and site.claim(rid, page).status_code == 200, "a press is a press"


def test_the_page_that_holds_the_level_goes_on(site):
    assert site.let("change").status_code == 200
    keep(site, site.a, 600)
    site.b.poll()
    rid = site.drawing()
    assert told(site.a, rid) is False and site.claim(rid).status_code == 200


def test_another_tab_ends_no_level_and_takes_no_drawing_by_it(site):
    assert site.let("change").status_code == 200
    copied = Tab(site.app, "d", site.a.user)
    copied.poll()
    rid = site.drawing()
    for tab in (site.b, copied):
        assert refused(site.claim(rid, tab))
    assert level(site) == "change" and site.claim(rid).status_code == 200


def test_the_older_load_does_not_get_its_level_back(site):
    assert site.let("change").status_code == 200
    anew(site).poll()
    rid = site.drawing()
    assert told(site.a, rid) is True and refused(site.claim(rid))


def test_a_page_that_slept_draws_while_its_level_lives_and_asks_after(site):
    assert site.let("change").status_code == 200
    site.clock.on(levels.LEASE_S - 5)
    site.a.poll()                    # it wakes, and has not kept its level meanwhile
    rid = site.drawing()
    assert told(site.a, rid) is False
    site.clock.on(10)
    assert told(site.a, rid) is True and refused(site.claim(rid))


def test_a_level_given_in_the_new_load_is_the_new_loads(site):
    assert site.let("change").status_code == 200
    page = anew(site)
    page.poll()
    assert site.let("change", tab=page).status_code == 200
    site.a.poll()
    rid = site.drawing()
    assert level(site) == "change" and refused(site.claim(rid)) and site.claim(rid, page).status_code == 200


@pytest.mark.parametrize("word", ["its state", "its goodbye", "its goodbye and its state", "its level"])
def test_a_late_word_of_the_load_before_takes_nothing_from_the_new_one(site, word):
    assert site.let("change").status_code == 200
    page = anew(site)
    page.poll()
    assert site.let("change", tab=page).status_code == 200
    if "its goodbye" in word:
        assert site.a.bye().status_code == 200
    if "its state" in word:
        site.a.poll()
    if word == "its level":
        assert gives_back(site, site.a).status_code == 200
    rid = site.drawing()
    assert level(site) == "change" and told(page, rid) is False
    assert told(site.a, rid) is True and refused(site.claim(rid)) and site.claim(rid, page).status_code == 200


def test_a_page_that_closes_gives_back_its_own_level_and_a_stop_ends_any(site):
    assert site.let("change").status_code == 200
    assert gives_back(site, site.b).status_code == 200 and level(site) == "change"
    assert gives_back(site, site.a).status_code == 200 and level(site) == "ask"
    assert site.let("change").status_code == 200
    assert site.b.post(f"grants/{site.gid}/level", {"level": "ask", "page": site.b.load}).status_code == 200
    assert level(site) == "ask", "a stop the user presses counts from every tab"


def test_after_a_start_every_page_asks(site):
    assert site.let("change").status_code == 200
    rid = site.drawing()
    levels.drop_all(site.app.config)
    for tab in (site.a, anew(site)):
        assert told(tab, rid) is True and refused(site.claim(rid, tab))


def test_always_needs_no_level_and_goes_on_in_a_page_loaded_anew(site):
    assert site.images("on").status_code == 200
    page = anew(site)
    rid = site.drawing()
    assert told(page, rid) is False and site.claim(rid, page).status_code == 200


def test_a_page_that_does_not_say_its_load_asks(site, monkeypatch):
    assert site.let("change").status_code == 200
    rid = site.drawing()
    assert refused(site.a.post(f"renders/{rid}/claim", {"kind": "same"}))
    monkeypatch.setattr(host_words, "is_desktop", lambda: True)       # there the app's own window draws for its page, and has no load
    assert site.a.post(f"renders/{rid}/claim", {"kind": "same"}).status_code == 200


def test_what_could_not_be_ended_at_the_first_word_of_the_new_load_ends_at_the_next(site, monkeypatch):
    assert site.let("change").status_code == 200
    page, own, met = anew(site), levels._update, []

    def busy(*said):
        met.append(said)
        raise atomic_store.LockTimeout("held by another")
    monkeypatch.setattr(levels, "_update", busy)
    assert page.state().status_code == 503 and met
    monkeypatch.setattr(levels, "_update", own)
    assert level(site) == "change"
    page.poll()
    assert level(site) == "ask"


def test_a_drawing_in_hand_as_the_page_is_loaded_anew_is_not_kept(site):
    assert site.let("change").status_code == 200
    rid = site.drawing()
    token = site.claim(rid).get_json()["claim"]
    anew(site).poll()
    site.put(rid, token)
    assert site.row(rid)["status"] not in ("claimed", "done", "partial") and site.files(rid) == []
    assert site.fetch(rid)[1] != "served"


def test_a_press_goes_through_in_a_page_that_does_not_say_its_load(site):
    """A page of before an update, still open: it is asked, and its press counts."""
    assert site.let("change").status_code == 200
    rid = site.drawing()
    assert refused(site.a.post(f"renders/{rid}/claim", {"kind": "same"}))
    assert site.a.post(f"renders/{rid}/consent").status_code == 200
    assert site.a.post(f"renders/{rid}/claim", {"kind": "same"}).status_code == 200

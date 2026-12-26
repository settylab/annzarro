"""An answer that is sent block by block, the calculations among them, runs after its request is over: a link's end and its one place hold there too."""
import os

import pytest

from annzarro.server import csrf, share_limits, share_links
from annzarro.tests.server.test_share_guest import guest, site     # noqa: F401
from annzarro.tests.server.test_share_limits import second_browser

GROUPS = "/api/v1/data/cell_groups"
BODY = {"shape": "grouping", "partitionings": [{"source": {"type": "obs", "key": "leiden"}}]}


@pytest.fixture
def world(site, monkeypatch):     # noqa: F811
    """``begin(client)``: the answer of a real calculation of which nothing has been taken yet."""
    app, data = site
    own, open_ones = os.path.join(data, "a.zarr"), []
    now = [share_links.clock()]
    monkeypatch.setattr(share_links, "clock", lambda: now[0])
    monkeypatch.setattr(share_limits, "steps", lambda: now[0])

    def begin(client):
        cookie = share_links.cookie_name(app.config)
        with app.test_request_context(headers={"Cookie": f"{cookie}={client.get_cookie(cookie).value}"}):
            token = share_links.csrf_token()
        reply = client.post(GROUPS, query_string={"dataset_path": own}, json=BODY, headers={csrf.CSRF_HEADER: token, "Origin": "http://localhost"})
        open_ones.append(reply)
        return reply
    yield app, own, begin, now
    for reply in open_ones:
        reply.close()


def test_the_answer_comes_whole(world):
    app, own, begin, _ = world
    reply = begin(guest(app, own)[1])
    assert reply.status_code == 200, reply.get_data()
    assert reply.is_streamed and b'"type": "result"' in reply.get_data().replace(b'":"', b'": "')


def test_the_place_is_held_until_the_last_block_and_free_when_the_browser_leaves(world):
    app, own, begin, _ = world
    _, client = guest(app, own)
    other = second_browser(app, client)
    first = begin(client)
    next(first.response)
    assert begin(other).status_code == 503
    first.close()
    second = begin(other)
    assert second.status_code == 200, second.get_data()
    second.get_data()
    again = begin(client)
    assert again.status_code == 200, again.get_data()


def test_an_answer_nobody_began_to_take_frees_its_place(world):
    app, own, begin, _ = world
    _, client = guest(app, own)
    begin(client).close()
    again = begin(client)
    assert again.status_code == 200, again.get_data()


@pytest.mark.parametrize("what", ["ended", "replaced"])
def test_nothing_more_is_sent_when_the_link_ends_or_waits(world, what):
    app, own, begin, now = world
    lid, client = guest(app, own)
    reply = begin(client)
    first = next(reply.response)
    with app.app_context():
        share_links.end(app.config, lid) if what == "ended" else share_links.hold(app.config, lid, "replaced")
    now[0] += 2
    assert first and list(reply.response) == []


def test_an_answer_that_is_taken_back_leaves_no_calculation_behind(world, monkeypatch):
    app, own, begin, _ = world
    lid, client = guest(app, own)
    closed, view = [], app.view_functions["cell_groups_route"]

    def ends_meanwhile(*a, **k):
        reply = app.make_response(view(*a, **k))
        reply.call_on_close(lambda: closed.append(True))
        share_links.end(app.config, lid)
        return reply
    ends_meanwhile.__dict__.update(view.__dict__)
    monkeypatch.setitem(app.view_functions, "cell_groups_route", ends_meanwhile)
    assert begin(client).status_code == 401 and closed == [True]
    with app.app_context():
        assert share_limits._places().taken == {}

"""What guests may ask of the server at once: so many requests a minute for each link, one calculation of each link and two of all guests."""
import os
import threading

import pytest

from annzarro.server import share_limits, share_links
from annzarro.tests.server.test_share_guest import guest, site     # noqa: F401

GROUPS = "/api/v1/data/cell_groups"


@pytest.fixture
def held(site, monkeypatch):     # noqa: F811
    """``start(client)`` begins a calculation that stands until ``go`` is set."""
    app, data = site
    own, go, threads = os.path.join(data, "a.zarr"), threading.Event(), []
    view = app.view_functions["cell_groups_route"]
    entered = threading.Semaphore(0)

    def slow(*a, **k):
        entered.release()
        assert go.wait(20)
        return "done"
    monkeypatch.setitem(app.view_functions, "cell_groups_route", slow)
    slow.__dict__.update(view.__dict__)

    def ask(client, lid):
        with app.test_request_context(headers={"Cookie": f"{share_links.cookie_name(app.config)}={client.get_cookie(share_links.cookie_name(app.config)).value}"}):
            token = share_links.csrf_token()
        return client.post(GROUPS, query_string={"dataset_path": own}, json={}, headers={"X-AnnZarro-CSRF": token})

    def start(client, lid):
        threads.append(threading.Thread(target=ask, args=(client, lid)))
        threads[-1].start()
        assert entered.acquire(timeout=20)
    yield app, own, start, ask, go
    go.set()
    for thread in threads:
        thread.join(20)


def second_browser(app, client):
    other = app.test_client()
    name = share_links.cookie_name(app.config)
    other.set_cookie(name, client.get_cookie(name).value)
    return other


def test_one_calculation_of_a_link_at_a_time_and_reading_goes_on(held):
    app, own, start, ask, go = held
    lid, client = guest(app, own)
    start(client, lid)
    other = second_browser(app, client)
    refused = ask(other, lid)
    assert (refused.status_code, refused.get_json()["reason"]) == (503, "busy") and int(refused.headers["Retry-After"]) >= 1
    assert other.get("/api/v1/data/obs", query_string={"dataset_path": own}).status_code == 200


def test_two_calculations_of_all_guests_together(held):
    app, own, start, ask, go = held
    links = [guest(app, own) for _ in range(3)]
    for lid, client in links[:2]:
        start(client, lid)
    assert ask(links[2][1], links[2][0]).status_code == 503


def test_the_place_is_free_again_when_the_calculation_ends_or_fails(site, monkeypatch):     # noqa: F811
    app, data = site
    own = os.path.join(data, "a.zarr")
    lid, client = guest(app, own)
    app.config["PROPAGATE_EXCEPTIONS"] = False
    view = app.view_functions["cell_groups_route"]

    def fails(*a, **k):
        raise RuntimeError("no")
    fails.__dict__.update(view.__dict__)
    monkeypatch.setitem(app.view_functions, "cell_groups_route", fails)
    with app.test_request_context(headers={"Cookie": f"{share_links.cookie_name(app.config)}={client.get_cookie(share_links.cookie_name(app.config)).value}"}):
        token = share_links.csrf_token()
    codes = [client.post(GROUPS, query_string={"dataset_path": own}, json={}, headers={"X-AnnZarro-CSRF": token}).status_code for _ in range(3)]
    assert codes == [500, 500, 500]


def test_requests_are_counted_for_each_link(site, monkeypatch):     # noqa: F811
    app, data = site
    own = os.path.join(data, "a.zarr")
    monkeypatch.setattr(share_limits, "REQUESTS", 3)
    (_, one), (_, two) = guest(app, own), guest(app, own)
    read = lambda c: c.get("/api/v1/data/info", query_string={"dataset_path": own})     # noqa: E731
    replies = [read(one) for _ in range(5)]
    assert [r.status_code for r in replies][:3] == [200] * 3 and replies[-1].status_code == 429 and "Retry-After" in replies[-1].headers
    assert read(two).status_code == 200

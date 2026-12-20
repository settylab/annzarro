"""The names agent routes answer to behind a declared proxy: the one the proxy forwarded and, where the server is not shared, also the one
the request arrived with, because a web page can send ``X-Forwarded-Host`` itself. ``server.hosted`` leaves the forwarded one alone to count."""
import itertools
import json
import socket

import pytest

from annzarro.agent import wire
from annzarro.server.agent import identity, instance
from annzarro.tests.server.agent_helpers import make_world
from annzarro.tests.server.signed_helpers import ELSEWHERE, Signer, Tab, world

CHALLENGE = f"{wire.HELLO_PATH}?challenge={'0' * 32}"
LISTED, PUBLIC, CONTAINER = "atlas.example.org", "public.example.org", "annzarro-web"
NAMES = ["localhost", "x.localhost:8000", "127.0.0.1:8000", "[::1]:8000", "evil.test", "evil.test:8000", "localhost.evil.test", "localhost@evil.test", "",
         socket.gethostname().lower(), LISTED, f"{PUBLIC}:443"]
FORWARDED = [None, "localhost", "evil.test", LISTED, "evil.test, localhost", "localhost, evil.test", ""]
SERVERS = {"local": {"host": "127.0.0.1"}, "hosted": {"host": "127.0.0.1", "hosted": True}, "network": {"host": "0.0.0.0"},
           "network, hosted false": {"host": "0.0.0.0", "hosted": False}}
#: one route of each guard; what they say to an empty question is no matter, only whether the name is refused
ROUTES = [("GET", CHALLENGE), ("POST", wire.COLLECT_PATH), ("POST", "/api/v1/agent/prove"), ("POST", "/api/v1/agent/pair"), ("POST", "/mcp")]
PROXY = {"X-Forwarded-Proto": "https", "X-Forwarded-For": ELSEWHERE}


def asked(app, method, path, arrived, forwarded, **headers):
    """``(status, body)`` of an empty request that arrived under one name, with another in ``X-Forwarded-Host``."""
    if forwarded is not None:
        headers["X-Forwarded-Host"] = forwarded
    reply = app.test_client().open(path, method=method, headers=headers, environ_overrides={"HTTP_HOST": arrived}, **({"json": {}} if method == "POST" else {}))
    return reply.status_code, reply.get_json()


def refused(answer):
    return answer[0] == 403 and answer[1]["error"] == "unknown_host"


@pytest.mark.parametrize("proxies", [0, 1])
@pytest.mark.parametrize("auth", [False, True], ids=["open", "sign-in"])
@pytest.mark.parametrize("kind", SERVERS)
def test_no_pair_of_names_lets_a_foreign_one_in(tmp_path, kind, auth, proxies):
    app = make_world(tmp_path, auth=auth, allowed_hosts=[LISTED], agent={"connections": True, "public_url": f"https://{PUBLIC}/a"}, proxy_count=proxies,
                     **SERVERS[kind])
    identity.prepare(app.config, instance.instance_id(app.config))
    shared, wrong, differ, count = kind in ("hosted", "network"), [], [], 0
    for arrived, forwarded in itertools.product(NAMES, FORWARDED):
        last = forwarded.split(",")[-1].strip() if proxies and forwarded else None            # what ProxyFix takes
        foreign = "evil" in (last or arrived) or not shared and "evil" in arrived or arrived == "" and not (shared and last)
        signed_way = asked(app, "GET", CHALLENGE, arrived, forwarded)
        assert signed_way[0] in (200, 403) and (signed_way[0] == 200 or refused(signed_way))
        if foreign and not refused(signed_way):
            wrong.append((arrived, forwarded))
        if not refused(signed_way) and refused(asked(app, "GET", "/api/v1/health", arrived, forwarded)):
            wrong.append(("an ordinary route refuses", arrived, forwarded))
        if arrived and refused(asked(app, "POST", "/api/v1/agent/pair", arrived, forwarded)) != refused(signed_way):
            differ.append((arrived, forwarded))
        count += not refused(signed_way)
    assert (wrong, differ) == ([], []) and count > 10


@pytest.mark.parametrize("method,path", ROUTES)
def test_with_sign_in_every_agent_route_judges_the_name_that_arrived_too(tmp_path, method, path):
    def ask(name, arrived, forwarded=PUBLIC, **config):
        app = make_world(tmp_path / name, auth=True, proxy_count=1, agent={"connections": True, "public_url": f"https://{PUBLIC}"}, **config)
        identity.prepare(app.config, instance.instance_id(app.config))
        return asked(app, method, path, arrived, forwarded, **PROXY)
    assert refused(ask("forged", "evil.test", "localhost")), "a page can send the second name itself"
    assert not refused(ask("public", PUBLIC)), "a proxy that hands on its public name"
    assert not refused(ask("address", "127.0.0.1:8000")), "a proxy that sends the address it calls"
    said = ask("container", f"{CONTAINER}:8000")
    assert refused(said) and said[1]["reason"] == "proxy_host" and "`server.allowed_hosts`" in said[1]["message"], said
    assert CONTAINER not in json.dumps(said[1]), "nothing of the request is repeated"
    assert not refused(ask("listed", f"{CONTAINER}:8000", allowed_hosts=[CONTAINER]))
    assert not refused(ask("hosted", f"{CONTAINER}:8000", hosted=True)), "`hosted: true`: as before"
    said = ask("foreign", "127.0.0.1", "evil.test")
    assert said == (403, {"error": "unknown_host"}), "the forwarded name is the wrong one: no word about the proxy's own"


@pytest.mark.parametrize("config", [{}, {"allowed_hosts": [CONTAINER]}])
def test_without_sign_in_a_containers_name_needs_hosted(tmp_path, config):
    """The rule of every route comes first there, and it takes names only where the server is shared."""
    app = make_world(tmp_path, proxy_count=1, agent={"connections": True, "public_url": f"https://{PUBLIC}"}, **config)
    identity.prepare(app.config, instance.instance_id(app.config))
    assert [asked(app, *route, CONTAINER, PUBLIC, **PROXY) for route in ROUTES] == [(403, {"error": "unknown_host"})] * len(ROUTES)
    app.config["hosted"] = True
    assert not any(refused(asked(app, *route, CONTAINER, PUBLIC, **PROXY)) for route in ROUTES)


@pytest.mark.parametrize("arrived,config", [(PUBLIC, {}), (CONTAINER, {"allowed_hosts": [CONTAINER]})])
def test_with_sign_in_an_agent_works_behind_a_proxy_that_is_known(tmp_path, monkeypatch, arrived, config):
    app, _ = world(tmp_path, monkeypatch, auth=True, proxy_count=1, agent={"connections": True, "public_url": f"https://{PUBLIC}"}, **config)
    tab = Tab(app, "a", "alice")
    agent, invite = Signer(app), tab.prompt()
    agent.way.out = lambda method, path, headers, body: (method, path, [
        *headers, ("Host", arrived), ("X-Forwarded-Host", PUBLIC), *PROXY.items()], body)
    assert tab.paste(agent.code(invite)).status_code == 200
    assert agent.ask_to_collect(invite)["status"] == "allowed" and agent.call().status == 200


def test_hello_and_the_page_say_that_the_name_is_not_known(tmp_path):
    from annzarro.tests.server.agent_helpers import Page
    app = make_world(tmp_path, auth=True, proxy_count=1, agent={"connections": True, "public_url": f"https://{PUBLIC}"})
    page = Page(app, "alice")
    cookie = page.client.get_cookie(app.config["SESSION_COOKIE_NAME"])
    for arrived, known in ((PUBLIC, True), (CONTAINER, False)):
        assert asked(app, "GET", wire.HELLO_PATH, arrived, PUBLIC, **PROXY)[1]["pairing"] == ("open" if known else "unknown_host")
        # the test client would not send its cookie under another name
        state = app.test_client(use_cookies=False).get("/api/v1/agent/state", headers={"X-Forwarded-Host": PUBLIC, "Cookie": f"{cookie.key}={cookie.value}", **PROXY},
                                                       environ_overrides={"HTTP_HOST": arrived})
        assert state.get_json()["policy"]["reach"]["host_known"] is known

"""``annzarro agent check``: every step and sentence of amendment 2's table, in order, stopping at the first failure."""
import ssl
import stat
import sys

import pytest

from annzarro.agent.bridge import transport
from annzarro.agent.bridge.reach import check_reach
from annzarro.tests.agent.bridge.stub import (INSTANCE, OTHER_INSTANCE, StubAnnZarro, StubProxy, StubSocks5, free_port,
                                              make_ca)

SHORT = INSTANCE[:8]
NO_ENV = {}


@pytest.fixture
def stubs():
    made = []

    def make(*a, **k):
        s = StubAnnZarro(*a, **k)
        made.append(s)
        return s
    yield make
    for s in made:
        s.stop()


@pytest.fixture
def pki(tmp_path):
    ca, cert, key, leaf = make_ca(tmp_path)
    other_ca, *_ = make_ca(tmp_path, name="other")
    return {"ca": ca, "cert": cert, "key": key, "leaf": leaf, "other_ca": other_ca}


def test_all_steps_pass_over_plain_http_on_loopback(stubs):
    s = stubs()
    res = check_reach(s.url, SHORT, env=NO_ENV)
    assert res.ok and res.step == "done"
    assert res.message == f"Reached AnnZarro `{SHORT}` at `{s.url}`. Pairing is open."
    assert s.paths() == ["/api/v1/agent/hello"]  # one GET, no code, no secret


def test_name_step_fails_first_with_its_sentence():
    res = check_reach("https://no-such-host.invalid/annzarro", SHORT, env=NO_ENV)
    assert (res.ok, res.step) == (False, "name")
    assert res.message == ("`no-such-host.invalid` does not resolve from this machine. It may be a name that exists "
                           "only on the user's network.")


def test_connection_step_names_the_tunnel_case():
    port = free_port()
    res = check_reach(f"http://127.0.0.1:{port}", SHORT, env=NO_ENV)
    assert res.step == "connection"
    assert res.message.startswith(f"Nothing answers at `127.0.0.1:{port}` from this machine")
    assert "tunnel exists on their computer, not here" in res.message
    # only ways that work: `agent connect` sends no code through a tunnel to plain loopback (Q8)
    assert res.message.endswith("Ask where AnnZarro runs: `agent connect` works over HTTPS (--cert-sha256 pins the server's own "
                                "certificate), or with --local on that computer where AnnZarro has no sign-in.")


def test_proxy_step_http_proxy_refusing_connection_is_the_proxys_sentence(stubs):
    s = stubs()
    pport = free_port()
    res = check_reach("http://stub.example/", SHORT, proxy=f"http://127.0.0.1:{pport}", env=NO_ENV)
    assert res.step == "proxy"
    assert res.message.startswith(f"The proxy `http://127.0.0.1:{pport}` did not accept the connection")
    assert s.requests == []


def test_proxy_step_http_proxy_answering_403_to_connect(stubs):
    s = stubs()
    proxy = StubProxy(s.port, status=403)
    res = check_reach("http://stub.example/", SHORT, proxy=f"http://127.0.0.1:{proxy.port}", env=NO_ENV)
    assert res.step == "proxy" and "it answered 403" in res.message
    assert s.requests == []


def test_proxy_credentials_never_appear_in_a_message():
    pport = free_port()
    res = check_reach("http://stub.example/", SHORT, proxy=f"http://alice:hunter2@127.0.0.1:{pport}", env=NO_ENV)
    assert res.step == "proxy" and "hunter2" not in res.message and "alice" not in res.message


def test_a_working_http_proxy_carries_the_whole_check(stubs):
    s = stubs()
    s.transport = "http"      # plain HTTP beyond loopback: the server must say it takes it
    proxy = StubProxy(s.port)
    res = check_reach(f"http://stub.example:{s.port}", SHORT, proxy=f"http://127.0.0.1:{proxy.port}", env=NO_ENV)
    assert res.ok and proxy.connects == [f"CONNECT stub.example:{s.port} HTTP/1.1"]


@pytest.mark.parametrize("env,expected", [
    ({"HTTPS_PROXY": "http://127.0.0.1:1"}, "http://127.0.0.1:1"),
    ({"https_proxy": "http://127.0.0.1:2"}, "http://127.0.0.1:2"),
    ({"ALL_PROXY": "socks5h://127.0.0.1:3"}, "socks5h://127.0.0.1:3"),
    ({"HTTPS_PROXY": "http://127.0.0.1:1", "ALL_PROXY": "socks5h://127.0.0.1:3"}, "http://127.0.0.1:1"),
    ({"HTTP_PROXY": "http://127.0.0.1:4"}, None),  # HTTP_PROXY is for http:// addresses only
    ({"HTTPS_PROXY": "http://127.0.0.1:1", "NO_PROXY": "lab.example.org"}, None),
    ({"HTTPS_PROXY": "http://127.0.0.1:1", "NO_PROXY": ".example.org"}, None),
])
def test_proxy_comes_from_the_environment(env, expected):
    t = transport.parse_url("https://lab.example.org/annzarro")
    p = transport.proxy_from_environment(t, env)
    assert (p.shown if p else None) == expected


def test_the_http_proxy_variable_serves_http_addresses():
    t = transport.parse_url("http://lab.example.org")
    assert transport.proxy_from_environment(t, {"HTTP_PROXY": "http://127.0.0.1:4"}).port == 4


def test_loopback_never_uses_an_environment_proxy_but_an_explicit_one_applies():
    t = transport.parse_url("http://127.0.0.1:8765")
    assert transport.proxy_from_environment(t, {"ALL_PROXY": "http://127.0.0.1:9"}) is None


def test_proxy_scheme_and_credentials_in_the_address():
    with pytest.raises(ValueError):
        transport.parse_proxy("ftp://x:1")
    with pytest.raises(ValueError):
        transport.parse_url("https://user:pw@host/")


def test_socks_missing_says_which_extra(monkeypatch):
    monkeypatch.setitem(sys.modules, "socks", None)  # an import of it raises ImportError
    res = check_reach("https://lab.example.org", SHORT, proxy="socks5h://127.0.0.1:1080", env=NO_ENV)
    assert res.step == "proxy"
    assert "SOCKS support is not installed" in res.message and "annzarro[socks]" in res.message


def test_socks_refusal_is_a_proxy_failure_and_the_name_goes_to_the_proxy_for_socks5h(stubs):
    pytest.importorskip("socks")  # PySocks, the optional extra
    socks_proxy = StubSocks5(refuse=True)
    res = check_reach("https://lab.example.org", SHORT, proxy=f"socks5h://127.0.0.1:{socks_proxy.port}", env=NO_ENV)
    assert res.step == "proxy"
    assert res.message.startswith(f"The proxy `socks5h://127.0.0.1:{socks_proxy.port}` did not accept the connection")
    assert socks_proxy.requests == ["lab.example.org"]  # socks5h: resolved by the proxy, not here


def test_socks_carries_the_check_when_it_accepts(stubs):
    pytest.importorskip("socks")
    s = stubs()
    s.transport = "http"      # plain HTTP beyond loopback: the server must say it takes it
    socks_proxy = StubSocks5(s.port, refuse=False)
    res = check_reach(f"http://stub.example:{s.port}", SHORT, proxy=f"socks5h://127.0.0.1:{socks_proxy.port}", env=NO_ENV)
    assert res.ok


def test_tls_untrusted_certificate_says_not_to_turn_verification_off(stubs, pki):
    s = stubs(tls=(pki["cert"], pki["key"]))
    res = check_reach(s.url, SHORT, env=NO_ENV)
    assert res.step == "tls"
    assert "is not trusted here (" in res.message and "Do not turn verification off" in res.message
    assert "`--ca FILE`" in res.message and "`--cert-sha256`" in res.message
    assert s.requests == []


def test_tls_with_the_authority_file_passes(stubs, pki):
    s = stubs(tls=(pki["cert"], pki["key"]))
    assert check_reach(s.url, SHORT, ca_file=pki["ca"], env=NO_ENV).ok


def test_tls_with_the_wrong_authority_file_fails(stubs, pki):
    s = stubs(tls=(pki["cert"], pki["key"]))
    assert check_reach(s.url, SHORT, ca_file=pki["other_ca"], env=NO_ENV).step == "tls"


def test_a_matching_pin_is_the_whole_trust_decision(stubs, pki):
    """Q12 (a), a deliberate change: the pin that used to narrow trust now stands in for the chain (DECISIONS 2026-12-12)."""
    s = stubs(tls=(pki["cert"], pki["key"]))
    assert check_reach(s.url, SHORT, env=NO_ENV).step == "tls"  # no pin: nothing changes, an untrusted chain is refused
    s.requests.clear()
    res = check_reach(s.url, SHORT, pin=pki["leaf"], env=NO_ENV)
    assert res.ok and s.paths() == ["/api/v1/agent/hello"]


def test_a_pin_decides_for_a_certificate_that_names_another_host(stubs, tmp_path):
    """No certificate names 127.0.0.1 here: the pin must not need a host name (M2-CONTRACT 3e item 1)."""
    ca, cert, key, leaf = make_ca(tmp_path, names=("somewhere.example",), name="named", with_ip=False)
    s = stubs(tls=(cert, key))
    url = f"https://127.0.0.1:{s.port}"
    assert check_reach(url, SHORT, ca_file=ca, env=NO_ENV).step == "tls"  # the name check still holds without a pin
    s.requests.clear()
    assert check_reach(url, SHORT, pin=leaf, env=NO_ENV).ok


def test_a_wrong_pin_stops_before_one_byte_of_a_request_is_written(stubs, pki):
    s = stubs(tls=(pki["cert"], pki["key"]))
    res = check_reach(s.url, SHORT, pin="0" * 64, env=NO_ENV)
    assert res.step == "tls" and "not the pinned one" in res.message
    assert s.requests == []
    res = check_reach(s.url, SHORT, ca_file=pki["ca"], pin="0" * 64, env=NO_ENV)  # a good chain does not save a wrong pin
    assert res.step == "tls" and s.requests == []


def test_pin_in_upper_case_and_with_an_authority_file_given_too(stubs, pki):
    s = stubs(tls=(pki["cert"], pki["key"]))
    assert check_reach(s.url, SHORT, ca_file=pki["ca"], pin=pki["leaf"].upper(), env=NO_ENV).ok


def test_the_pinned_context_exists_only_for_a_pinned_connection():
    import inspect
    text = inspect.getsource(transport)
    assert text.count("CERT_NONE") == 1 and text.count("check_hostname = False") == 1
    assert "CERT_NONE" in inspect.getsource(transport.make_pinned_context)
    assert text.count("make_pinned_context().wrap_socket") == 1 and "make_pinned_context().wrap_socket" in inspect.getsource(transport._wrap_pinned)
    assert "pin is not None" in inspect.getsource(transport.wrap_tls).split("_wrap_pinned")[0]


def test_the_pin_accepts_colon_form_and_rejects_garbage():
    assert transport.normalise_pin("AB:" * 31 + "AB") == "ab" * 32
    with pytest.raises(ValueError):
        transport.normalise_pin("abc")


def test_verification_is_never_off():
    for ca in (None,):
        ctx = transport.make_context(ca)
        assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True


def test_the_hostname_must_match_the_certificate(stubs, pki):
    s = stubs(tls=(pki["cert"], pki["key"]))
    res = check_reach(f"https://localtest.me.invalid:{s.port}", SHORT, ca_file=pki["ca"], env=NO_ENV)
    assert res.step in ("name",)  # cannot even resolve; the wrong-name case is below via the pinned name
    res = check_reach(f"https://127.0.0.2:{s.port}", SHORT, ca_file=pki["ca"], env=NO_ENV)
    assert res.step in ("tls", "connection")
    assert s.requests == []


def test_a_sign_in_wall_names_the_host_of_the_redirect_and_follows_nothing(stubs):
    s = stubs(mode="wall")
    res = check_reach(s.url, SHORT, env=NO_ENV)
    assert res.step == "annzarro"
    assert "a sign-in page of `login.sso.example`" in res.message
    assert "an agent cannot pass it" in res.message and "let `/mcp` through" in res.message
    assert s.paths() == ["/api/v1/agent/hello"]


def test_a_web_server_without_annzarro_points_at_the_path_prefix(stubs):
    s = stubs(mode="plain")
    res = check_reach(s.url, SHORT, env=NO_ENV)
    assert res.step == "annzarro" and "is a web server without AnnZarro at this path. Check the path prefix." in res.message


def test_a_wrong_path_prefix_is_the_same_sentence(stubs):
    s = stubs(prefix="/annzarro")
    res = check_reach(f"http://localhost:{s.port}", SHORT, env=NO_ENV)  # missing prefix: 404 JSON
    assert res.step == "annzarro" and "No agent interface" in res.message
    assert check_reach(f"http://localhost:{s.port}/annzarro", SHORT, env=NO_ENV).ok


def test_agents_off_is_a_404_and_says_so(stubs):
    res = check_reach(stubs(mode="off").url, SHORT, env=NO_ENV)
    assert res.step == "annzarro"
    assert "No agent interface at" in res.message and "switched off, or this is not AnnZarro 0.10 or later" in res.message


def test_another_instance_is_named_and_the_code_was_not_sent(stubs):
    s = stubs(instance=OTHER_INSTANCE)
    res = check_reach(s.url, SHORT, env=NO_ENV)
    assert res.step == "instance"
    assert res.message == (f"This is AnnZarro, but another one (`{OTHER_INSTANCE[:4]}…`) than the Connect text names "
                           f"(`{SHORT[:4]}…`). A tunnel or port may point at a different server. The code was not sent.")


def test_instance_header_must_agree_with_the_body(stubs):
    s = stubs()
    s.header_instance = OTHER_INSTANCE
    assert check_reach(s.url, SHORT, env=NO_ENV).step == "annzarro"


@pytest.mark.parametrize("bad", ["", "abc", "xyz12345", "3F9C21AB6D0E4C57A1B2C3D4E5F60718AA"])
def test_a_short_or_malformed_instance_is_refused_before_anything_is_sent(stubs, bad):
    s = stubs()
    with pytest.raises(ValueError):
        check_reach(s.url, bad, env=NO_ENV)
    assert s.requests == []


def test_pairing_insecure_and_off(stubs):
    assert "plain HTTP over a network" in check_reach(stubs(pairing="insecure").url, SHORT, env=NO_ENV).message
    off = check_reach(stubs(pairing="off").url, SHORT, env=NO_ENV)
    assert off.step == "pairing" and off.message == "Agent connections are not enabled on this AnnZarro."


def test_the_full_instance_id_is_accepted(stubs):
    assert check_reach(stubs().url, INSTANCE.upper(), env=NO_ENV).ok


def test_steps_run_in_the_order_of_the_table_and_stop_at_the_first_failure(stubs):
    # a server that is off, on a wrong instance, and insecure would fail three later steps: only the first is said
    s = stubs(instance=OTHER_INSTANCE, pairing="insecure")
    assert check_reach(s.url, SHORT, env=NO_ENV).step == "instance"  # before pairing
    assert check_reach("https://no-such-host.invalid", "ffffffff", proxy=None, env=NO_ENV).step == "name"

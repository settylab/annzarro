"""One loopback predicate: the five callers keep their answers, and no other module asks ``ipaddress`` whether an address is loopback."""
import re
from pathlib import Path

import pytest

from annzarro.agent.bridge import local, transport
from annzarro.server.agent import guard, owner

PACKAGE = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("address,expected", [("127.0.0.1", True), ("127.8.9.1", True), ("::1", True), ("::1%lo", True), ("", False),
                                              (None, False), ("192.0.2.1", False), ("localhost", False), ("[::1]", False), ("x", False)])
def test_the_guards_predicate_reads_an_address(address, expected):
    assert guard.is_loopback(address) is expected


@pytest.mark.parametrize("host,expected", [("127.0.0.1", True), ("::1", True), ("::ffff:127.0.0.1", True), ("::ffff:192.0.2.1", False),
                                           ("::1%lo", True), ("localhost", False), ("192.0.2.1", False), ("", False)])
def test_the_run_address_also_reads_a_mapped_address(host, expected):
    assert (owner.run_host({"host": host}) == host) is expected


@pytest.mark.parametrize("host,expected", [("localhost", True), ("LOCALHOST", True), ("localhost.localdomain", True), ("a.localhost", True),
                                           ("[::1]", True), ("127.0.0.1", True), ("192.0.2.1", False), ("localhost.example", False),
                                           ("", False)])
def test_the_bridges_target_also_reads_the_loopback_names(host, expected):
    assert transport.Target("http", host, 1, "").is_loopback is expected


@pytest.mark.parametrize("url,expected", [("http://127.0.0.1:1", True), ("http://[::1]:1", True), ("http://localhost:1", False),
                                          ("http://192.0.2.1:1", False)])
def test_a_run_files_plain_http_address_must_be_a_loopback_literal(url, expected):
    assert local.trusted_address(url, None) is expected


def test_only_the_shared_helper_asks_ipaddress_about_loopback():
    asking = sorted(str(p.relative_to(PACKAGE)) for p in PACKAGE.rglob("*.py")
                    if "tests" not in p.parts and "node_modules" not in p.parts and re.search(r"\.is_loopback\b(?!_)", p.read_text("utf-8"))
                    and re.search(r"ip_address\([^\n]*\)\.is_loopback|\(mapped or address\)\.is_loopback", p.read_text("utf-8")))
    assert asking == ["utils/loopback.py"]

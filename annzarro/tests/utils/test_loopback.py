"""One loopback predicate: the five callers keep their answers, and no other module asks ``ipaddress`` whether an address is loopback."""
import re
from pathlib import Path

import pytest

from annzarro.agent.bridge import local, transport
from annzarro.server.agent import guard, owner
from annzarro.server.server import create_app

PACKAGE = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("address,expected", [("127.0.0.1", True), ("127.8.9.1", True), ("::1", True), ("::1%lo", True), ("", False),
                                              (None, False), ("192.0.2.1", False), ("localhost", False), ("[::1]", False), ("x", False),
                                              ("127.0.0.1%x", True), ("::1%", True)])
def test_the_guards_predicate_reads_an_address(address, expected):
    assert guard.is_loopback(address) is expected


@pytest.mark.parametrize("host,expected", [("127.0.0.1", True), ("::1", True), ("::ffff:127.0.0.1", True), ("::ffff:192.0.2.1", False),
                                           ("::1%lo", True), ("localhost", False), ("192.0.2.1", False), ("", False),
                                           ("127.0.0.1%x", True), ("::1%", True)])
def test_the_run_address_also_reads_a_mapped_address(host, expected):
    assert (owner.run_host({"host": host}) == host) is expected


def test_a_run_address_that_is_not_set_is_the_default_loopback_literal():
    assert owner.run_host({"host": None}) == "127.0.0.1"


@pytest.mark.parametrize("host,expected", [("localhost", True), ("LOCALHOST", True), ("localhost.localdomain", True), ("a.localhost", True),
                                           ("[::1]", True), ("127.0.0.1", True), ("192.0.2.1", False), ("localhost.example", False),
                                           ("", False), ("::1%lo", True), ("127.0.0.1%25lo", True), ("fe80::1%lo", False),
                                           ("127.0.0.1%x", True), ("::1%", True), (None, False)])
def test_the_bridges_target_also_reads_the_loopback_names(host, expected):
    assert transport.Target("http", host, 1, "").is_loopback is expected


KEY = "AZS1-EBRL-UUL3-9SJ2-UK5Z-Z35W-3MWS-QK62-3XDQ-MM7E-Y2YV-EV"


@pytest.mark.parametrize("url,expected", [("https://127.0.0.1:1", True), ("https://[::1]:1", True), ("https://localhost:1", False),
                                          ("https://192.0.2.1:1", False), ("https://[::1%25lo]:1", True),
                                          ("https://[fe80::1%25lo]:1", False),
                                          ("https://127.0.0.1%x:1", True), ("https://[::1%25]:1", True), ("https://:1", False)])
def test_a_run_files_entrance_must_be_a_loopback_literal(url, expected):
    assert local.trusted_entrance(url, KEY) is expected


@pytest.mark.parametrize("address,expected", [("127.0.0.1", True), ("::1%lo", True), ("fe80::1%lo", False), ("192.0.2.1", False),
                                              ("127.0.0.1%x", True), ("::1%", True), (None, False)])
def test_only_a_browser_on_this_computer_is_told_its_memory(tmp_path, address, expected):
    client = create_app({"TESTING": True, "data_dir": str(tmp_path), "state_dir": str(tmp_path / "state")}).test_client()
    memory = (client.get("/api/v1/config", environ_base={"REMOTE_ADDR": address}).get_json().get("ui") or {}).get("memory") or {}
    assert ("host_memory_bytes" in memory) is expected


def test_only_the_shared_helper_asks_ipaddress_about_loopback():
    asking = sorted(str(p.relative_to(PACKAGE)) for p in PACKAGE.rglob("*.py")
                    if "tests" not in p.relative_to(PACKAGE).parts and "node_modules" not in p.parts
                    and re.search(r"\bip_address\(", p.read_text("utf-8")) and re.search(r"\.is_loopback\b", p.read_text("utf-8")))
    assert asking == ["utils/loopback.py"]

"""Shared fixtures of the server tests."""
import pytest


@pytest.fixture(autouse=True)
def _fresh_process_counts():
    """A worker keeps counts in memory (M2-CONTRACT 3j item 2): one server per process in use, many per process here, so each test
    starts with its own."""
    from annzarro.server.agent import limits
    limits.reset()
    yield


@pytest.fixture
def one_minute(monkeypatch):
    """Hold the limiter's clock still: a count "a minute" is per clock minute, and a test that happened to cross one got a second window."""
    from annzarro.server.agent import limits
    now = limits.clock()
    monkeypatch.setattr(limits, "clock", lambda: now)


@pytest.fixture(autouse=True)
def _every_part_of_the_agents_store_is_named(monkeypatch):
    """Whatever a test makes the server keep: a part of agents.json that test_agent_store_parts.py does not name fails the write."""
    from annzarro.server import atomic_store
    from annzarro.server.agent import store
    from annzarro.tests.server.test_agent_store_parts import PARTS
    write = atomic_store.write_json

    def looked_at(path, data, *args, **kwargs):
        if str(path).endswith(store.FILE):
            assert set(data) <= set(PARTS), f"say in test_agent_store_parts.py who takes {set(data) - set(PARTS)} away when a user is gone"
        return write(path, data, *args, **kwargs)
    monkeypatch.setattr(atomic_store, "write_json", looked_at)

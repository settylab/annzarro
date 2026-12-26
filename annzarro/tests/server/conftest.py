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

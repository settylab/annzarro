"""Shared fixtures of the server tests."""
import pytest


@pytest.fixture(autouse=True)
def _fresh_unproven_limits():
    """The counters for callers who have not proved themselves live in the process (M2-CONTRACT 3h item 7): one server per process in use,
    many per process here, so each test starts with its own."""
    from annzarro.server.agent import limits
    limits.reset()
    yield

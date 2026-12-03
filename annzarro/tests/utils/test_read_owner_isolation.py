"""One test must not start as the requester of the one before it (conftest ``_no_read_owner_from_an_earlier_test``)."""
from annzarro.core import read_guard


def test_a_test_may_name_a_requester():
    assert read_guard.current_requester() is None
    read_guard.requester("someone")
    assert read_guard.current_requester() == "someone"


def test_the_next_test_starts_with_nobody_named():
    assert read_guard.current_requester() is None

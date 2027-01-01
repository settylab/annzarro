"""`annzarro export` says where a view was saved before its dataset's names were known: it does not look like one that was compared."""
import pytest

from annzarro.export import compare, names_note

WITH = {"v": 1, "n_obs": 3, "n_var": 2, "meta": "m", "data": "d"}
WITHOUT = {key: value for key, value in WITH.items() if key != "data"}


@pytest.mark.parametrize("saved, current, said", [
    (WITH, WITH, False), (WITHOUT, WITH, True), (WITHOUT, {**WITH, "meta": "other"}, True),
    (WITHOUT, {**WITH, "n_obs": 4}, False),      # refused as another dataset
    (None, WITH, False)])                        # said to hold no fingerprint at all
def test_a_view_without_the_names_is_said_to_be_one(saved, current, said):
    assert bool(names_note(saved, compare(saved, current))) is said

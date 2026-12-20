"""The protection versions as both sides say them (annzarro/agent/versions.py; contract 0.10.0, 8.2)."""
import itertools

import pytest

from annzarro.agent import version1, versions


@pytest.mark.parametrize("text,found", [("1", (1,)), ("1,9", (1, 9)), ("2,10,999", (2, 10, 999))])
def test_a_list_is_read_as_it_was_written(text, found):
    assert versions.read(text) == found and versions.written(found) == text


@pytest.mark.parametrize("text", [
    "", None, 1, b"1", "0", "01", "+1", "-1", "1.0", "1000", "9,1", "1,1", "1,9,9", "1,", ",1", "1,,9", "1, 9", " 1", "1 ", "1\n", "1;9", "1 9", "one",
    "١", "1,٩", "²", "1\0", ",".join(map(str, range(1, 18)))])
def test_anything_else_is_no_list(text):
    with pytest.raises(ValueError):
        versions.read(text)


def test_this_release_has_version_1_alone():
    assert versions.KNOWN == (1,) and version1.NUMBER == 1 and versions.HEADER == "X-AnnZarro-Versions"


def test_a_better_version_is_one_both_have_and_never_a_lower_one():
    lists = [c for n in range(4) for c in itertools.combinations((1, 2, 9), n)]
    for used, mine, theirs in itertools.product((1, 2, 9), lists, lists):
        both = [v for v in (1, 2, 9) if v in mine and v in theirs and v > used]
        assert versions.better(used, mine, theirs) == (both[-1] if both else None)

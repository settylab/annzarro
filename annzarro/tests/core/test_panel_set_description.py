"""The optional ``description`` of a panel set (design 0.10.0, "Words for the story"): plain text, at most 2,000 characters,
kept and capped by ``clean_set`` whether the set is read from a dataset, a link or a file."""
import pytest

from annzarro.core import dataset_panel_sets as ps
from annzarro.tests.core.panel_sets_store import KINDS, make_store, sample_set

INJECTION = '<img src=x onerror="alert(1)"><script>window.pwned=1</script> **not bold** [a](javascript:alert(1))'


@pytest.fixture(params=KINDS)
def kind(request):
    return request.param


def test_the_limit_is_declared_and_listed():
    assert ps.MAX_DESCRIPTION_CHARS == 2000 and ps.LIMITS["description_chars"] == 2000
    assert "description" in ps.SET_KEYS


def test_clean_set_keeps_a_description():
    kept = ps.clean_set(sample_set(description="Where CD3E is expressed.\nTwo panels."), "k")
    assert kept["description"] == "Where CD3E is expressed.\nTwo panels."
    assert list(kept)[:2] == ["name", "description"], "the order of SET_KEYS"


def test_clean_set_caps_a_long_description_at_2000_characters():
    kept = ps.clean_set(sample_set(description="é" * 2500))
    assert kept["description"] == "é" * 2000


def test_clean_set_removes_control_characters_but_not_line_breaks():
    kept = ps.clean_set(sample_set(description="a\x00b\x07c\tD\nE\r\nF\x1b[31m"))
    assert kept["description"] == "abc\tD\nE\r\nF[31m"


@pytest.mark.parametrize("value", [None, 12, ["a"], {"text": "a"}, True, "", "   \n\t ", "\x00\x07"])
def test_clean_set_drops_what_is_not_text_or_is_empty(value):
    assert "description" not in ps.clean_set(sample_set(description=value))


def test_a_set_without_a_description_has_none():
    assert "description" not in ps.clean_set(sample_set())


def test_html_is_kept_as_text_not_run_not_altered():
    """Cleaning neither parses nor escapes markup: the value is the characters the author wrote, and every place that shows
    it sets it as text (the browser tests render this exact string and look for elements)."""
    kept = ps.clean_set(sample_set(description=INJECTION))
    assert kept["description"] == INJECTION


def test_a_description_in_a_dataset_is_read_back_cleaned(kind, tmp_path):
    path = make_store(kind, tmp_path, {"Story": sample_set("Story", description="x" * 2600 + "\x00")})
    read = ps.clean_set(ps.read_set(path, "Story")["set"], "Story")
    assert read["description"] == "x" * 2000

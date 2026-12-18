"""The exported script is ASCII: the cut of an adapter table writes a non-ASCII string constant as an escape, refuses a value it cannot escape
(a non-ASCII name), and ``script`` refuses any text that is not ASCII."""
import ast

import pytest

from annzarro.agent.plotspec import export


def _value(text):
    return ast.parse(text, mode="eval").body


@pytest.mark.parametrize("text", ['_make("caf\\u00e9")', '_make("caf\u00e9", b"x")', '_pick("\\U0001f600", "a")', 'f"{_one} \u00e9"', '{"\u00e9": _one}["\u00e9"]'])
def test_a_string_constant_is_written_as_an_escape_and_is_the_same_tree(text):
    node = _value(text)
    got = export._ascii_expression(node)
    assert got.isascii()
    assert ast.dump(ast.parse(got, mode="eval").body) == ast.dump(node)


def test_a_non_ascii_name_cannot_be_written_as_ascii():
    with pytest.raises(ValueError, match="ASCII"):
        export._ascii_expression(_value("_caf\u00e9(1)"))


def test_a_cut_with_a_non_ascii_constant_is_ascii_and_compiles():
    body = 'NEEDS = {"a@1": (), "b@1": ()}\nADAPTERS = {\n    "a@1": _make("caf\u00e9"),\n    "b@1": _z,\n}\n'
    cut = export._cut_to_rules(body, {"a@1"})
    assert cut.isascii()
    compile(cut, "cut", "exec")

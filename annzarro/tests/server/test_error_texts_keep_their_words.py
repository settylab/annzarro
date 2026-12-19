"""
Our own error texts reach a restricted user with their words. path_display replaces a text that may hold a full path as a whole,
and takes any word that starts with a slash (``/datasets/...``) for one. The rule itself is run over the texts in the code.
"""
import ast
from pathlib import Path

import pytest

import annzarro
from annzarro.server import path_display
from annzarro.tests.server.test_no_server_paths import hosted, login  # noqa: F401  (hosted is a fixture)

HERE = Path(annzarro.__file__).parent
#: Raised when the server starts, so never in a reply.
AT_START = ("server.url_prefix must be a path such as ",)
FIELDS = ("error", "message", "detail", "note")


def _text(node):
    """The text ``node`` makes; what is only known when it runs is ``x``, and the address of the request a path."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        return "".join(_text(part) or "x" for part in node.values)
    if isinstance(node, ast.Attribute) and node.attr in ("path", "full_path") and ast.unparse(node.value) == "request":
        return "/api/v1/x"
    if isinstance(node, ast.FormattedValue):
        return _text(node.value) or "x"
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        left = _text(node.left)
        return left and left + ((_text(node.right) or "x") if isinstance(node.op, ast.Add) else "")
    return None


def _said(tree):
    """The nodes that make an error text: a field of a reply, an argument of an exception or of an error helper."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            yield from (value for key, value in zip(node.keys, node.values) if isinstance(key, ast.Constant) and key.value in FIELDS)
        elif isinstance(node, ast.Call):
            yield from (word.value for word in node.keywords if word.arg in FIELDS)
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if "error" in name.lower() and ast.unparse(node.func) != "logger.error" or name in ("public_message", "_refuse", "refuse"):
                yield from node.args
        elif isinstance(node, ast.Return) and isinstance(node.value, ast.Tuple):
            yield from node.value.elts


def _lost(source):
    """``(how many texts, [(line, text)] of those a restricted user would not get)``"""
    texts = {(node.lineno, text) for node in _said(ast.parse(source)) for part in ast.walk(node) if (text := _text(part)) and " " in text}
    return len(texts), sorted((line, text) for line, text in texts if path_display._holds_a_path(text) and not text.startswith(AT_START))


def test_no_error_text_of_ours_is_taken_for_a_path():
    count, lost = 0, []
    for file in sorted([*(HERE / "server").rglob("*.py"), *(HERE / "core").rglob("*.py")]):
        found, gone = _lost(file.read_text(encoding="utf-8"))
        count += found
        lost += [f"{file.relative_to(HERE)}:{line}: {text}" for line, text in gone]
    assert count > 300 and not lost, "a word that starts with a slash; say it without:\n" + "\n".join(lost)


@pytest.mark.parametrize("source", [
    'jsonify({"error": "Not found. /datasets/<path> is relative"})', 'jsonify({"error": f"{request.path} cannot do it"})',
    '_error(400, "bad", "ask " "/data/info first")', 'raise UserFacingError("see /etc/x")', 'jsonify(error="see " + "/etc/x")'])
def test_a_text_that_would_be_lost_is_found(source):
    assert len(_lost(source)[1]) >= 1


@pytest.mark.parametrize("hosted", ["above"], indirect=True)
def test_a_restricted_user_reads_the_reason(hosted):  # noqa: F811
    bob = login(hosted, "bob")
    for url, query, words in (
            ("/api/v1/datasets/nope.zarr/info", {}, "relative to the server's data directory"),
            ("/api/v1/data/uns", {"dataset_path": "in.zarr", "dataset_rows": "1"}, "does not read cells by dataset row"),
            ("/api/v1/data/by_path", {"dataset_path": "in.zarr", "subset": "auto"}, "cannot apply a cell subset")):
        reply = bob.get(url, query_string=query)
        assert reply.status_code in (400, 404) and words in reply.get_json()["error"], (url, reply.get_json())

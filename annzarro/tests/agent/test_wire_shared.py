"""``annzarro.agent.wire`` holds each value both ends of the agent wire share, once: both sides read it from there, and no module of
the bridge or of the server's agent package types it again. The literals below are the independent oracle: they are typed here on purpose."""
import ast
import importlib
from pathlib import Path

import pytest

from annzarro.agent import wire

ROOT = Path(wire.__file__).resolve().parent.parent
SIDES = [ROOT / "agent" / "bridge", ROOT / "server" / "agent"]

# (wire name, oracle value, [(module, attribute) that must hold the wire value])
SHARED = [
    ("PROOF_MESSAGE", b"annzarro server proof v1", [("annzarro.agent.bridge.mcp_stdio", "PROOF_MESSAGE"), ("annzarro.server.agent.grants", "PROOF_MESSAGE")]),
    ("MCP_PATH", "/mcp", [("annzarro.agent.bridge.mcp_stdio", "MCP_PATH")]),
    ("PROVE_PATH", "/api/v1/agent/prove", [("annzarro.agent.bridge.mcp_stdio", "PROVE_PATH")]),
    ("HELLO_PATH", "/api/v1/agent/hello", [("annzarro.agent.bridge.reach", "HELLO_PATH")]),
    ("PAIR_PATH", "/api/v1/agent/pair", [("annzarro.agent.bridge.connect", "PAIR_PATH")]),
    ("API", "/api/v1/agent", [("annzarro.server.agent", "API"), ("annzarro.server.agent.pair", "BASE")]),
    ("LOCAL_HELLO_PATH", "/api/v1/agent/local/hello", []),
    ("LOCAL_UNLOCK_PATH", "/api/v1/agent/local/unlock", []),
    ("LOCAL_CONNECT_PATH", "/api/v1/agent/local/connect", []),
    ("INSTANCE_HEADER", "X-AnnZarro-Instance", [("annzarro.server.agent.instance", "HEADER")]),
    ("OWNER_HEADER", "X-AnnZarro-Owner", [("annzarro.server.agent.owner", "HEADER")]),
    ("PAIRING_ALPHABET", "ABCDEFGHJKLMNPQRSTUVWXYZ23456789", [("annzarro.server.agent.pairing", "ALPHABET")]),
    ("PAIRING_LENGTH", 16, [("annzarro.server.agent.pairing", "LENGTH")]),
    ("PAIRING_TTL_S", 600, [("annzarro.server.agent.pairing", "TTL_S"), ("annzarro.agent.bridge.code_file", "CODE_LIFE_S")]),
    ("HEX32_PATTERN", r"^[0-9a-f]{32}$", []),
    ("HEX64_PATTERN", r"^[0-9a-f]{64}$", []),
    ("FIELD_SEP", "\0", []),
    ("LABEL_SERVER", "server", []),
    ("LABEL_CLIENT", "client", []),
    ("PURPOSE_UNLOCK", "unlock", []),
    ("PURPOSE_CONNECT", "connect", []),
]

# Compiled patterns: both sides compile the wire's pattern.
PATTERNS = [("annzarro.agent.bridge.tokens", "_INSTANCE", "HEX32_PATTERN"), ("annzarro.agent.bridge.local", "_INSTANCE", "HEX32_PATTERN"),
            ("annzarro.agent.bridge.local", "_HEX64", "HEX64_PATTERN"), ("annzarro.server.agent.owner", "_HEX32", "HEX32_PATTERN"),
            ("annzarro.server.agent.owner", "_HEX64", "HEX64_PATTERN"), ("annzarro.server.agent.instance", "_VALID", "HEX32_PATTERN"),
            ("annzarro.server.agent.prove", "NONCE", "HEX32_PATTERN")]

# Occurrences that stay, with the reason. Key: (file name, wire name).
ALLOWED = {
    ("shape.py", "HEX32_PATTERN"): "the tool-shape table's own id vocabulary (INSTANCE_ID), a JSON-schema pattern for a tool argument, "
                                   "owned by the contract lane; it should read wire.HEX32_PATTERN once that lane merges",
    ("shape.py", "HEX64_PATTERN"): "the same table's SHA256 pattern, a tool argument's form, not the run-file secret or the pin",
}

# The four handshake words are short and common (``via="server"``, a ``connect`` sub-command), so they are checked as call arguments
# below, not as bare constants. Nothing else is allow-listed: a docstring is not scanned, and no other occurrence stays.
SCANNED = ["PROOF_MESSAGE", "MCP_PATH", "PROVE_PATH", "HELLO_PATH", "PAIR_PATH", "LOCAL_HELLO_PATH", "LOCAL_UNLOCK_PATH",
           "LOCAL_CONNECT_PATH", "INSTANCE_HEADER", "OWNER_HEADER", "PAIRING_ALPHABET", "HEX32_PATTERN", "HEX64_PATTERN"]


@pytest.mark.parametrize("name,value,homes", SHARED, ids=[s[0] for s in SHARED])
def test_both_sides_hold_the_wire_value(name, value, homes):
    assert getattr(wire, name) == value, f"wire.{name} changed: the oracle here is the value both ends agreed on"
    for module, attr in homes:
        assert getattr(importlib.import_module(module), attr) == getattr(wire, name), f"{module}.{attr}"
        if isinstance(value, (bytes, str)):
            assert getattr(importlib.import_module(module), attr) is getattr(wire, name), f"{module}.{attr} is a copy, not the wire's own"


@pytest.mark.parametrize("module,attr,pattern", PATTERNS)
def test_compiled_patterns_come_from_the_wire(module, attr, pattern):
    assert getattr(importlib.import_module(module), attr).pattern == getattr(wire, pattern)


def _string_constants(path):
    tree = ast.parse(path.read_text())
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docstrings.add(id(first.value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)) and id(node) not in docstrings:
            yield node.value, node.lineno


def _files():
    for side in SIDES:
        for path in sorted(side.glob("*.py")):
            if path.name != "wire.py":
                yield path


@pytest.mark.parametrize("name", SCANNED)
def test_no_module_of_either_side_types_a_shared_value_again(name):
    value = getattr(wire, name)
    hits = []
    for path in _files():
        for text, line in _string_constants(path):
            if text == value and (path.name, name) not in ALLOWED:
                hits.append(f"{path.relative_to(ROOT.parent)}:{line}")
    assert not hits, f"typed again instead of ``wire.{name}``: {hits}"


def test_handshake_labels_are_not_passed_as_literals():
    """``proof(..., "server", ...)`` / ``mac(run, "client", ...)`` / ``_client_request(path, "unlock")``: a call whose argument is a handshake word."""
    words = {wire.LABEL_SERVER, wire.LABEL_CLIENT, wire.PURPOSE_UNLOCK, wire.PURPOSE_CONNECT}
    hits = []
    for path in _files():
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call):
                fn = getattr(node.func, "attr", getattr(node.func, "id", ""))
                if fn in ("proof", "mac", "_client_request", "client_proof_ok"):
                    hits += [f"{path.name}:{a.lineno}" for a in node.args if isinstance(a, ast.Constant) and a.value in words]
    assert not hits, hits


def test_the_wire_module_imports_nothing_of_the_two_sides():
    tree = ast.parse(Path(wire.__file__).read_text())
    assert not [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))], "wire.py is constants only"

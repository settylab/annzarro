"""Check 9 (`words-follow-shape`) for the MCP tools' arguments (design-0100-one-source.md, section 9).

Source: only the published JSON Schema of ``tools/list``. Per ``<tool>.<argument>`` the committed snapshot
(``tool_words.snapshot.json``) holds a hash of the argument's shape (its schema without ``description``, plus whether it
is required) and a hash of its words (the ``description``). A shape that changed while its sentence did not fails, until
the sentence is changed or the shape is confirmed: the snapshot is the memory.

    python annzarro/tests/static/test_tool_words_follow_shape.py --write            # after a sentence changed
    python annzarro/tests/static/test_tool_words_follow_shape.py --confirm <key>...  # the sentence is still true
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

SNAPSHOT = Path(__file__).with_name("tool_words.snapshot.json")
_STALE = "tool-words snapshot is stale: run `python annzarro/tests/static/test_tool_words_follow_shape.py --write`"
_DRIFT = ("{key} changed shape and its sentence did not. Read the sentence; change it, or confirm it: "
          "`python annzarro/tests/static/test_tool_words_follow_shape.py --confirm {key}`")


def _hash(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:12]


def _split(node, found):
    """``node`` without any ``description`` at any depth; the descriptions go to ``found`` in walk order."""
    if isinstance(node, dict):
        return {k: _split(v, found) for k, v in node.items() if k != "description" or found.append(v)}
    if isinstance(node, list):
        return [_split(v, found) for v in node]
    return node


def current_words() -> dict:
    """``{"<tool>.<argument>": {"shape", "words"}}`` from the published ``tools/list`` schemas, and ``"<tool>"`` for the set of
    a tool's arguments (shape: their names and which are required; the tool's own description holds budget numbers and is left out)."""
    from annzarro.server.agent import guide_tools, proposal_tools, tools  # noqa: F401  (they register their tools)
    listing = tools.listing()
    out = {"tools": {"shape": _hash(sorted(tool["name"] for tool in listing)), "words": _hash([])}}
    for tool in listing:
        schema = tool["inputSchema"]
        required = schema.get("required", [])
        out[tool["name"]] = {"shape": _hash([sorted(schema["properties"]), sorted(required)]), "words": _hash([])}
        for name, prop in schema["properties"].items():
            sentences = []
            bare = _split(prop, sentences)
            out[f"{tool['name']}.{name}"] = {"shape": _hash([bare, name in required]), "words": _hash(sentences)}
    return out


def drift_message(key: str, current: dict) -> str:
    text = _DRIFT.format(key=key)
    if "." not in key:  # a tool (its argument list) or `tools` (the set of tools): they have no sentence of their own
        return (f"{key} changed shape (its argument list, or for `tools` the set of tools): check the tool's description, then confirm it: "
                f"`python annzarro/tests/static/test_tool_words_follow_shape.py --confirm {key}`")
    if "." in key and current[key]["words"] == _hash([]):
        text += " (the argument has no sentence: add a description to it)"
    return text


def shape_drift(snapshot: dict, current: dict) -> list:
    """The keys whose shape differs from the snapshot (the sentence is judged by the staleness test)."""
    return sorted(k for k in current if k in snapshot and current[k]["shape"] != snapshot[k]["shape"])


def updated(previous: dict, current: dict) -> dict:
    """The new snapshot: new keys recorded, removed keys dropped, a words change takes the new shape too, a shape-only
    change keeps the OLD shape hash so the failure persists."""
    out = {}
    for key, now in current.items():
        old = previous.get(key)
        out[key] = dict(now) if old is None or old["words"] != now["words"] else {"shape": old["shape"], "words": now["words"]}
    return dict(sorted(out.items()))


def confirmed(snapshot: dict, current: dict, key: str) -> dict:
    """The snapshot with the current shape of one key recorded."""
    out = {k: dict(v) for k, v in snapshot.items()}
    out[key] = {"shape": current[key]["shape"], "words": snapshot[key]["words"]}
    return dict(sorted(out.items()))


def _dump(snapshot: dict) -> str:
    return json.dumps(snapshot, indent=2, sort_keys=True) + "\n"


def test_snapshot_is_current():
    snapshot, current = json.loads(SNAPSHOT.read_text()), current_words()
    stale = (set(snapshot) ^ set(current)) | {k for k in current if k in snapshot and snapshot[k]["words"] != current[k]["words"]}
    assert not stale, f"{_STALE} ({sorted(stale)})"


def test_no_shape_changed_without_its_sentence():
    drift = shape_drift(json.loads(SNAPSHOT.read_text()), current_words())
    assert not drift, "\n".join(drift_message(k, current_words()) for k in drift)


def _rec(shape, words):
    return {"shape": shape, "words": words}


def test_shape_only_change_is_kept_and_fails():
    previous, now = {"t.a": _rec("s1", "w1")}, {"t.a": _rec("s2", "w1")}
    assert updated(previous, now) == previous
    assert shape_drift(updated(previous, now), now) == ["t.a"]


def test_words_change_updates_both():
    assert updated({"t.a": _rec("s1", "w1")}, {"t.a": _rec("s2", "w2")}) == {"t.a": _rec("s2", "w2")}
    assert shape_drift(updated({"t.a": _rec("s1", "w1")}, {"t.a": _rec("s2", "w2")}), {"t.a": _rec("s2", "w2")}) == []


def test_confirmed_records_the_shape():
    previous, now = {"t.a": _rec("s1", "w1")}, {"t.a": _rec("s2", "w1")}
    assert confirmed(previous, now, "t.a") == now


def test_new_key_records_and_removed_key_drops():
    assert updated({"t.gone": _rec("s", "w")}, {"t.new": _rec("s2", "w2")}) == {"t.new": _rec("s2", "w2")}


def _patched_listing(monkeypatch, edit):
    """The real ``tools/list`` with ``edit`` applied to a deep copy (the registry itself is left alone)."""
    import copy
    from annzarro.server.agent import tools
    listing = copy.deepcopy(tools.listing())
    edit({tool["name"]: tool["inputSchema"] for tool in listing})
    monkeypatch.setattr(tools, "listing", lambda: listing)


def test_a_removed_argument_makes_its_tool_fail_after_a_regeneration(monkeypatch):
    before = current_words()
    _patched_listing(monkeypatch, lambda schemas: schemas["render"]["properties"].pop("width"))
    after = current_words()
    assert "render" in shape_drift(updated(before, after), after), "removing render.width went unnoticed after --write"


def test_a_nested_description_is_words_not_shape(monkeypatch):
    before = current_words()

    def describe(schemas):
        for schema in schemas.values():
            for prop in schema["properties"].values():
                if isinstance(prop.get("items"), dict):
                    prop["items"]["description"] = "A nested sentence."
                    return
        raise AssertionError("no tool argument has `items`")

    _patched_listing(monkeypatch, describe)
    after = current_words()
    changed = [k for k in after if after[k]["words"] != before[k]["words"]]
    assert changed, "a nested description is not part of the words"
    assert shape_drift(before, after) == [], "a nested description counted as a shape change"


def test_the_message_asks_for_a_description_when_the_argument_has_none():
    import sys
    me = sys.modules[__name__]
    empty, said = _hash([]), _hash(["A sentence."])
    message = getattr(me, "drift_message", None)
    assert message is not None, "drift_message(key, current) does not exist"
    assert "add a description" in message("t.a", {"t.a": {"shape": "s", "words": empty}})
    assert "add a description" not in message("t.a", {"t.a": {"shape": "s", "words": said}})


def test_a_whole_tool_removed_fails_at_the_root(monkeypatch):
    before = current_words()
    from annzarro.server.agent import tools
    kept = [t for t in tools.listing() if t["name"] != "render"]
    monkeypatch.setattr(tools, "listing", lambda: kept)
    after = current_words()
    assert "tools" in shape_drift(updated(before, after), after), "removing the render tool went unnoticed after --write"


def test_the_message_of_a_tool_entry_does_not_speak_of_its_sentence():
    import sys
    message = getattr(sys.modules[__name__], "drift_message")
    text = message("render", {"render": {"shape": "s", "words": _hash([])}})
    assert "its sentence did not" not in text and "--confirm render" in text, text


def main(argv) -> int:
    current = current_words()
    previous = json.loads(SNAPSHOT.read_text()) if SNAPSHOT.exists() else {}
    if argv == ["--write"]:
        SNAPSHOT.write_text(_dump(updated(previous, current)))
    elif len(argv) >= 2 and argv[0] == "--confirm":
        unknown = [k for k in argv[1:] if k not in current or k not in previous]
        if unknown:
            print(f"unknown key(s) {unknown!r}", file=sys.stderr)
            return 2
        for key in argv[1:]:
            previous = confirmed(previous, current, key)
        SNAPSHOT.write_text(_dump(previous))
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

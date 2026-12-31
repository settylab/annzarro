"""An id, a label's `for` or a focus key in the Agents interface is made of the server's ids and of fixed words. A name in it goes through `keyOf`
(dom.js), which gives no two names one key; and nowhere in the page is a name made safe by one sign for many, but where it is said why."""
import re
from pathlib import Path

JS = Path(__file__).resolve().parents[3] / "static" / "js"
KEY = re.compile(r"(?:(?:\b(?:id|for|htmlFor|focusKey|key(?=:))|'aria-(?:labelledby|controls|describedby)')\s*(?::|=(?!=))|\bscopeKey = \([^)]*\) =>)\s*`([^`]*)`")
#: an id of the server's, a place in a list, or a word of the program's own
FIXED = re.compile(r"^(?:(?:\w+\.)?id|\w+\.(?:render|line)|i|\+\+seq|part|panel|level|key|waits \? 'w-' : ''|(?:dataset === null \? ':every' : )?keyOf\(\w+\))$")
#: a name as it is, behind the grant's id, or a whole key with a word before it: a focus key alone, which is compared and is no id
RAW = {"take-${grant.id}-${dataset}", "back-${grant.id}-${d}", "to-${focusKey}",
       # which of the things that wait the notice tells of: a fixed word and the server's id, and the time of a connection (cameLine)
       "${kind} ${item.id}", "came ${cameLine(g)}"}
#: many signs to one: `file: why no two controls meet by it`
FLATTENS = {"agents/dom.js": "keyOf: a dot alone, all else by its code", "utils/escape-html.js": "a taken id gets a number",
            "admin/policy-widgets.js": "the settings' own names", "admin/site-settings.js": "the settings' own names",
            "utils/search-builder.js": "a number read from a shown text", "main.js": "a file's name", "session-manager.js": "a file's name", "panels/cell-count.js": "a file's name", "panels/cell-gene/options.js": "a file's name"}
FLATTEN = re.compile(r"\.replace\(/\[\^[^/]*\]\+?/g, *(?:'[_-]?'|\()")


def names_in_keys(text):
    return [key for key in KEY.findall(text) if key not in RAW and any(not FIXED.match(part.strip()) for part in re.findall(r"\$\{([^}]*)\}", key))]


def test_no_key_of_the_agents_interface_is_made_from_a_name_otherwise():
    found = {path.name: keys for path in sorted((JS / "agents").glob("*.js")) if (keys := names_in_keys(path.read_text(encoding="utf-8")))}
    assert not found


def test_no_name_is_made_safe_by_one_sign_for_many():
    found = {path.relative_to(JS).as_posix() for path in JS.rglob("*.js") if FLATTEN.search(path.read_text(encoding="utf-8"))}
    assert found == set(FLATTENS)


def test_the_two_rules_find_what_they_are_for():
    old = "const id = `agents-scope-${grant.id}-${dataset}`.replace(/[^A-Za-z0-9_-]/g, '_');"
    assert names_in_keys(old) and FLATTEN.search(old)
    assert names_in_keys("{ focusKey: `x-${grant.name}` }") and not names_in_keys("{ focusKey: `x-${grant.id}-${keyOf(dataset)}` }")

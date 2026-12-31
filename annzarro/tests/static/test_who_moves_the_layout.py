"""Who may start a view transition: while one plays, a press by mouse may not reach what lies under the pointer. ``utils/view-motion.js`` alone
starts one and asks first whether it may; the layout's own ``animate`` alone goes there, from the user's own presses listed here."""
import re
from pathlib import Path

JS = Path(__file__).resolve().parents[3] / "static" / "js"
SOURCES = {path.relative_to(JS).as_posix(): path.read_text(encoding="utf-8") for path in JS.rglob("*.js")}
#: file: how often it calls the layout's `animate` (the X of a panel and Close in its menu, a split; the X of a chooser)
CALLERS = {"panel-manager.js": 3, "selection-tile.js": 1}


def _with(pattern):
    found = {name: len(re.findall(pattern, text)) for name, text in SOURCES.items()}
    return {name: n for name, n in found.items() if n}


def test_one_place_starts_a_view_transition_and_asks_first():
    assert _with(r"document\.startViewTransition\(") == {"utils/view-motion.js": 1}
    text = SOURCES["utils/view-motion.js"]
    morph = text[text.index("export function morph("):]
    assert morph.index("if (!supported())") < morph.index("document.startViewTransition(")


def test_only_the_layout_moves_and_only_for_the_users_own_presses():
    assert _with(r"from '[^']*view-motion\.js'") == {"layout-manager.js": 1}
    assert _with(r"\b(?:LayoutManager|lm)\.animate\(") == CALLERS, "a new caller: add it here"

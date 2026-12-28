"""A button of the agents' part whose word takes something away says so with `data-stops`, for press-guard.js knows a stop by that alone: it counts at once,
and no drawing of its row takes its press. One without the mark has its reason here."""
import re
from pathlib import Path

AGENTS = Path(__file__).resolve().parents[3] / "static" / "js" / "agents"
STOPS = re.compile(r"(Cancel|Decline|Deny|Discard|Dismiss|End|Lock|Pause|Remove|Revoke|Stop|Take)\b")
DIALOG = "closes a dialog, and nothing was given yet; it stands as long as the dialog"
WITHOUT = {
    ("allow-dialog.js", "Cancel"): DIALOG,
    ("paste-dialog.js", "Cancel"): DIALOG,
    ("unlock-dialog.js", "Cancel"): DIALOG,
    ("proposal-bar.js", "Discard"): "outside the panel; the bar is built when a preview begins or is stuck, and by no answer of the server",
    ("guide-callout.js", "End guide"): "outside the panel; its box is built once for a guide",
    ("panel-requests.js", "Dismiss"): "of a request that ended: only the page's own line goes",
    ("panel-waiting.js", "Dismiss"): "of what ended: only the page's own line goes",
}


def _calls(text):
    """Each `button(…)` call as it is written, to its closing bracket."""
    for found in re.finditer(r"(?<![\w.])button\(", text):
        depth, at = 1, found.end()
        while depth:
            depth += {"(": 1, ")": -1}.get(text[at], 0)
            at += 1
        yield text[found.end():at - 1]


def _stops():
    for path in sorted(AGENTS.rglob("*.js")):
        text = path.read_text(encoding="utf-8")
        for call in _calls(text):
            word = re.match(r"'([^']*)'|([A-Z_]+)\b", call)
            if not word:
                continue
            said = word[1] or (re.search(rf"const {word[2]} = '([^']*)'", text) or ["", ""])[1]
            if STOPS.match(said):
                yield path.name, said, "'data-stops'" in call


def test_a_button_that_takes_away_has_the_mark_or_a_reason():
    stops = list(_stops())
    assert len(stops) >= 20, "the buttons are found"
    assert sorted({(name, said) for name, said, marked in stops if not marked}) == sorted(WITHOUT)
    # "Dismiss" stands twice in one file: the one that asks the server has the mark
    assert ("panel-requests.js", "Dismiss", True) in stops


def test_a_stop_that_is_made_by_a_helper_has_the_mark():
    assert re.search(r"press\('Only the ones I name', .*'data-stops'", (AGENTS / "every-dataset.js").read_text(encoding="utf-8"))


def test_the_pause_button_has_the_mark_while_it_pauses():
    assert re.search(r"if \(!paused\) el\.dataset\.stops = ''", (AGENTS / "pause-button.js").read_text(encoding="utf-8"))

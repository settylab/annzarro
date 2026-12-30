"""A button of the agents' part whose word takes something away says so with `data-stops`, for press-guard.js knows a stop by that alone: it counts at once,
and no drawing of its row takes its press. One without the mark has its reason here."""
import re
from pathlib import Path

AGENTS = Path(__file__).resolve().parents[3] / "static" / "js" / "agents"
STOPS = re.compile(r"(Cancel|Decline|Deny|Discard|Dismiss|End|Lock|New key|Pause|Remove|Revoke|Stop|Take)\b")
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


#: a decision of the user's that takes nothing from an agent, by its name in api.js; any other that is sent has to be told as a stop
GIVES = {
    "exchangeKey", "makeVisitor", "makePairing", "makePrompt", "allow", "paste", "usePage", "resume", "addDataset", "addDatasets", "letBack", "consent",
    "acceptProposal", "startGuide",
    # not a press on an agent: what the page tells the server of itself, and the notice's Later
    "bye", "endGuide", "proposalResult", "putView", "later", "endLater",
}


def _sent():
    """What api.js sends to the server to change something: name -> its text."""
    text = (AGENTS / "api.js").read_text(encoding="utf-8")
    body = text[text.index("    return {\n        instance:"):]
    names = list(re.finditer(r"^        (?:async )?(\w+)(?=: |\()", body, re.M))
    found = {m[1]: body[m.start():after.start() if after else len(body)] for m, after in zip(names, [*names[1:], None])}
    return {name: said for name, said in found.items() if re.search(r"\b(post|decide)\(|call\('(POST|PUT|DELETE)'", said)}


def test_every_route_that_ends_or_takes_something_is_told_as_a_stop():
    sent = _sent()
    assert len(sent) >= 30, "the client's calls are found"
    assert sorted(name for name, said in sent.items() if not re.search(r"\bstop(If)?\(", said)) == sorted(GIVES)


def test_the_question_before_a_stop_is_a_stop_itself():
    """Its yes counts at once then, and no drawing takes its press."""
    stops = {name for name, said in _sent().items() if re.search(r"\bstop\(", said)}
    asked = []
    for path in sorted(AGENTS.rglob("*.js")):
        text = path.read_text(encoding="utf-8")
        for found in re.finditer(r"await askInCard\(", text):
            depth, at = 1, found.end()
            while depth:
                depth += {"(": 1, ")": -1}.get(text[at], 0)
                at += 1
            call = re.search(r"\b(?:api|a|ctx\.api)\.(\w+)\(", text[at:at + 400])
            if call and call[1] in stops:
                asked.append((path.name, call[1], text[found.end():at - 1].endswith(", true")))
    assert sorted(asked) == [("controller.js", "revokeAll", True), ("every-dataset.js", "takeAway", True), ("panel-agents.js", "revoke", True), ("panel.js", "newKey", True), ("panel.js", "revokeVisitors", True)]


def test_the_page_scrolls_the_panel_in_one_place():
    """So one look tells what moves the list under the user's hand (panel-sight.js)."""
    scrolls = re.compile(r"\.scrollIntoView\w*\(|\.scroll(?:To|By)?\(|\.scrollTop\s*[-+*/]?=(?!=)|\.focus\((?!\{ preventScroll: true \}\))")
    found = {path.name: [" ".join(line.split()) for line in path.read_text(encoding="utf-8").splitlines() if scrolls.search(line)] for path in sorted(AGENTS.rglob("*.js"))}
    assert {name: len(lines) for name, lines in found.items() if lines} == {
        "panel-sight.js": 1,
        "press-guard.js": 1,           # its own sentence: it looks anew itself
        "panel-below.js": 2,           # within the lines at the foot, as a sentence comes on top of them: they go to its beginning, and the drawings to the one that was pressed: the list stays
        "panel-rows.js": 1,            # within the text of one row, to what has the focus there: the list stays
        "panel.js": 2,                 # Show, and the focus back to what opened the panel: the user's own presses
        "guide-run.js": 1, "unlock-dialog.js": 1,          # outside the panel
    }, found

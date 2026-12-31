"""Guard: every place in the page that opens a view or a dataset, or steps in the history, is known as an act of the user's or as the page's own.

What the user opens and still waits for the server goes on unless they did something since (static/js/app/users-acts.js, whose head holds the table
in words). A new place that is not counted lets an older press win over a newer one; the page's own counted as the user's ends what they opened.
So each stands here, by file and call, with how many there are and which of the two it is. A new one fails until it is entered: decide it, then
count it once, at the press (``userOpens``, ``userSteps``, or the ``counted``, ``step`` and ``unasked`` options). What this cannot see: whether the
reason given is true (test_users_act_wins.py presses them), and a call made under another name.
"""
import collections
import pathlib
import re

JS_ROOT = pathlib.Path(__file__).resolve().parents[3] / "static" / "js"
COMMENT = re.compile(r"^\s*(?://|/?\*)")
OPENS = re.compile(r"\bhistory\.(?:go|back|forward)\(|\bDatasetState\.open\(|(?<!function )(?<![\w$'])(?:_?applyView|applyLink|_applyDeepLink|_?openLink|_?openProposal|_?openReturning|_openDataset|_applyPanelSet)\b(?!')")
COUNTS = re.compile(r"(?<!function )\b(userOpens|userSteps)\(\)(?!\s*\{)")

USER, PAGE, BOTH, PASSED = "the user's", "the page's own", "either, told by an option", "handed on, no call"
#: (file, call): how many lines, whose they are, and where that is counted or why it is not
PLACES = {
    ("app/history-apply.js", "applyLink"): (1, PAGE, "the view of a step: the step has counted"),
    ("app/open-view.js", "applyView"): (1, PAGE, "`counted`: openLink and openProposal have"),
    ("app/open-view.js", "openLink"): (2, USER, "the Retry of a link, counted in openLink"),
    ("app/open-view.js", "openProposal"): (1, PASSED, ""),
    ("app/preview-entry.js", "history.go"): (2, PAGE, "the step out of a proposal"),
    ("app/proposal-host.js", "DatasetState.open"): (1, USER, "the dataset a proposal asks for, by a press on its card: _openDataset"),
    ("app/proposal-host.js", "applyView"): (1, PAGE, "`counted`: the view before a proposal comes back"),
    ("app/proposal-host.js", "history.back"): (1, USER, "Undo in the notice of a change that opened unasked, as it lands"),
    ("app/proposal-host.js", "history.go"): (1, PAGE, "the step out of a proposal"),
    ("app/step-ledger.js", "history.go"): (1, PAGE, "the step back from an opening that failed: `wayBackTo`"),
    ("app/view-history.js", "history.back"): (1, USER, "Undo, as it lands"),
    ("app/view-history.js", "history.forward"): (1, USER, "a step the page adds to the user's, as it lands"),
    ("app/view-history.js", "history.go"): (3, USER, "Redo, and steps the page adds to the user's, as they land"),
    ("main.js", "DatasetState.open"): (8, BOTH, "by `source`, in _openDataset: `user` and `external` count; `default`, `view` and `refresh` do not"),
    ("main.js", "_applyDeepLink"): (2, BOTH, "the address at the start: nothing waits yet; a step: `step`"),
    ("main.js", "_applyPanelSet"): (4, USER, "three hand it on; the Retry of a panel set. Counted in it, once it replaces the view"),
    ("main.js", "_applyView"): (9, BOTH, "counted in it, but for `step` and `counted`; two hand it on"),
    ("main.js", "_openDataset"): (2, BOTH, "the opener of DatasetState, and itself once a proposal has been left: `asked`, counted before"),
    ("main.js", "_openLink"): (4, USER, "counted in openLink; two hand it on"),
    ("main.js", "_openReturning"): (1, PAGE, "`counted`: what comes of the dataset chosen"),
    ("main.js", "applyLink"): (1, PASSED, ""),
    ("main.js", "applyView"): (2, PASSED, ""),
    ("main.js", "openLink"): (2, PASSED, "one opens the dialog alone"),
    ("main.js", "openProposal"): (1, PASSED, ""),
    ("session-manager.js", "DatasetState.open"): (1, PAGE, "the autosave, at the start"),
    ("session-manager.js", "_applyPanelSet"): (2, BOTH, "a Load button; the autosave, at the start: nothing waits yet"),
    ("utils/subset-ask.js", "history.go"): (1, USER, "the Retry of a step, as it lands"),
}
#: (file, counter): how many lines count an act
COUNTED = {
    ("app/open-view.js", "userOpens"): 2,           # a link; a proposal, unless `unasked`
    ("app/proposal-host.js", "userSteps"): 1,       # a step that lands, unless it is the page's own
    ("main.js", "userOpens"): 4,                    # Cancel; a view; a panel set; a dataset
}


def _found(pattern):
    found = collections.Counter()
    for path in sorted(JS_ROOT.rglob("*.js")):
        if "vendor" in path.parts:
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if not COMMENT.match(line):
                for name in set(pattern.findall(line)):
                    found[path.relative_to(JS_ROOT).as_posix(), name.rstrip('(')] += 1
    return found


def test_every_place_that_opens_or_steps_is_known_as_the_users_or_the_pages_own():
    listed = {place: number for place, (number, _, _) in PLACES.items()}
    assert dict(_found(OPENS)) == listed, "decide whose act it is, count it once (static/js/app/users-acts.js), then enter it in PLACES and in that file's table"
    assert all(why for _, whose, why in PLACES.values() if whose != PASSED), "say where it is counted, or why not"


def test_each_act_is_counted_where_the_table_says():
    assert dict(_found(COUNTS)) == COUNTED, "one act counts once, at the press: enter the new place here and in the table of static/js/app/users-acts.js"


def test_the_way_back_out_of_a_proposal_has_one_caller_which_gives_it_all_it_needs():
    """`back` of app/proposal-host.js returns to a view of the user's: without that view and its entry it would stand still, or step where nobody asked."""
    calls = [(path.relative_to(JS_ROOT).as_posix(), *re.findall(r"\bhost\(\)\.(back|undo)\(([^)]*)\)", line)[0])
             for path in sorted((JS_ROOT / "agents").rglob("*.js")) for line in path.read_text(encoding="utf-8").splitlines() if re.search(r"\bhost\(\)\.(?:back|undo)\(", line)]
    assert calls == [("agents/proposal-apply.js", "back", "position, before, changed, stood"), ("agents/proposal-auto.js", "undo", "change.position")]


def test_the_search_sees_a_new_place():
    seen = ["await DatasetState.open(path, {})", "window.history.go(-1);", "return _applyView(target);", "retry: () => openLink(handle)", "x.setViewApplier(_applyPanelSet);"]
    assert [OPENS.findall(line) != [] for line in seen] == [True] * len(seen)
    assert not OPENS.findall("async function _applyView(target) {") and COUNTS.findall("if (now) userOpens();") == ["userOpens"]

"""Guard: whatever saves or copies what a panel shows first asks whether the panel shows the present state.

``refuseSave`` and ``refuseFile`` (static/js/utils/save-guard.js) refuse a figure or a file made of numbers from before a change, and
say why. A button that makes its file without them saves old numbers without a word. So every ``static/js`` file that names one of the
ways to make a download or a copy (``MAKERS``) stands in one of two lists here, each with how many lines name one:

* ``ASKS``: it saves what a panel shows, so it must call one of the questions (``QUESTION``);
* ``OTHER``: it saves something else, or it is a helper whose callers are counted; the reason is given.

The number makes a new button in a file that already asks for its other buttons fail too. What this cannot see: whether the question
comes before the file is made (test_panel_says_previous_numbers.py presses the buttons), and a file made in a way ``MAKERS`` does not name.
"""
import pathlib
import re

JS_ROOT = pathlib.Path(__file__).resolve().parents[3] / "static" / "js"

MAKERS = re.compile(r"\b(?:createObjectURL|saveBlob|saveTextFile|exportImage|exportImageData|snapshotImage|fullImage|ClipboardItem"
                    r"|copyText|copyTextWith|downloadImage|toImage)\b|\bclipboard\.write|execCommand\(\s*['\"]copy")
QUESTION = re.compile(r"\b(?:refuseSave|refuseFile|saveRefusal)\(")
COMMENT = re.compile(r"^\s*(?://|/?\*)")

ASKS = {
    "app/headless.js": 3,
    "main.js": 5,                                           # the picture of a plot as shown; the others copy a link or a path
    "panels/cell-count.js": 2,
    "panels/cell-gene/options.js": 2,
    "panels/cell-grouping/group-grid.js": 1,
    "panels/gene-set.js": 4,                                # also an image shown in the panel and the ids the person typed
    "panels/plot-utilities/plot-aesthetics-menu.js": 10,
}
OTHER = {
    "admin/users.js": (3, "a password"),
    "dataset-sets-section.js": (2, "a panel set"),
    "session-manager.js": (1, "a panel set"),
    "panels/cell-gene.js": (1, "calls the plot menu's export, which asks"),
    "panels/plot-utilities/options-popover.js": (2, "calls the plot menu's export, which asks"),
    "utils/clipboard.js": (6, "the helper"),
    "utils/dataset-info.js": (2, "the citation of the dataset"),
    "utils/download-file.js": (2, "the helper"),
    "utils/gene-paste-preview.js": (2, "the names that were pasted and not found"),
    "utils/hover-copy.js": (3, "the hover text of the one point under the pointer, as it stands on the screen"),
    "utils/panel-surface.js": (5, "the names a notice lists; Plotly's own camera button, taken out; the camera's default, which plot-aesthetics-menu.js replaces"),
    "utils/plot-export.js": (10, "the helper"),
}


def made_in(text):
    """How many lines of code name a way to make a download or a copy."""
    return sum(1 for line in text.splitlines() if not COMMENT.match(line) and MAKERS.search(line))


def problems(files):
    """What is wrong in ``{path below static/js: source}``, one sentence a file."""
    out = []
    for rel, text in sorted(files.items()):
        n = made_in(text)
        listed = ASKS.get(rel, OTHER.get(rel, (0,))[0])
        if n != listed:
            out.append(f"{rel}: {n} lines make a download or a copy, {listed} are listed. If it saves what a panel shows, ask "
                       "refuseSave or refuseFile first (utils/save-guard.js); then correct the number in test_saving_asks.py.")
        if rel in ASKS and not QUESTION.search(text):
            out.append(f"{rel}: saves what a panel shows and asks neither refuseSave nor refuseFile.")
    return out


def _files():
    return {p.relative_to(JS_ROOT).as_posix(): p.read_text(encoding="utf-8") for p in JS_ROOT.rglob("*.js")}


def test_every_file_that_saves_what_a_panel_shows_asks_first():
    files = _files()
    assert not set(ASKS) & set(OTHER)
    assert {*ASKS, *OTHER} <= set(files), "a listed file is gone"
    assert problems(files) == []


def test_a_new_button_that_does_not_ask_is_caught():
    files = _files()
    button = "\nbutton.addEventListener('click', () => { a.href = URL.createObjectURL(new Blob([csv()])); a.click(); });\n"
    for rel in ("panels/cell-plot.js", "panels/cell-count.js"):        # a file that saved nothing yet, and one that asks for its other button
        found = problems({**files, rel: files[rel] + button})
        assert len(found) == 1 and found[0].startswith(f"{rel}: "), found
    renamed = "\nimport { copyText as put } from '../utils/clipboard.js';\nput(numbers());\n"
    assert len(problems({**files, "panels/new-panel.js": renamed})) == 1
    silent = files["panels/cell-count.js"].replace("refuseSave(", "mayBeSaved(")
    assert problems({**files, "panels/cell-count.js": silent}) == ["panels/cell-count.js: saves what a panel shows and asks neither refuseSave nor refuseFile."]

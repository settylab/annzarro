"""Guard: whatever saves or copies what a panel shows first asks whether the panel shows the present state.

``refuseSave`` (static/js/panels/plot-utilities/plot-aesthetics-menu.js) and ``refuseFile`` (static/js/utils/load-scope.js) refuse a
figure or a file while a value or a drawing is still on its way (``notFinal``, the list of work under way), and say why. A button that makes its file without them saves old numbers without a word. So every ``static/js`` file that names one of the
ways to make a download or a copy (``MAKERS``) stands in one of two lists here, each with how many lines name one:

* ``ASKS``: it saves what a panel shows, so it must call one of the questions (``QUESTION``);
* ``OTHER``: it saves something else, or it is a helper whose callers are counted; the reason is given.

The number makes a new button in a file that already asks for its other buttons fail too. What this cannot see: whether the question
comes before the file is made (test_computed_from_the_present_state.py presses the buttons), and a file made in a way ``MAKERS`` does not name.
"""
import functools
import pathlib
import re

import pytest

JS_ROOT = pathlib.Path(__file__).resolve().parents[3] / "static" / "js"

MAKERS = re.compile(r"\b(?:createObjectURL|saveBlob|saveTextFile|exportImage|exportImageData|snapshotImage|fullImage|ClipboardItem"
                    r"|copyText|copyTextWith|downloadImage|toImage)\b|\bclipboard\.write|execCommand\(\s*['\"]copy"
                    r"|\bdownload\(|\bdownload\s+as\b|\bdownload-file\.js"                            # a panel's own helper, also under a new name
                    r"|\.download\s*=(?!=)|\bhref\b.*\bdownload:|setAttribute\(\s*['\"]download"         # a link that saves
                    r"|\bbuttons-csv\b|\bextend:\s*['\"](?:csv|excel|copy|pdf)")                         # the buttons of DataTables
QUESTION = re.compile(r"\b(?:refuseSave|refuseFile|notFinal|workUnderWay)\(")
COMMENT = re.compile(r"^\s*(?://|/?\*)")

ASKS = {
    "app/headless.js": 3,
    "main.js": 5,                                           # the picture of a plot as shown; the others copy a link or a path
    "panels/cell-count.js": 3,
    "panels/cell-gene/options.js": 3,
    "panels/cell-grouping/cell-export.js": 1,
    "panels/cell-grouping/group-grid.js": 5,
    "panels/gene-set.js": 8,                                # also an image shown in the panel and the ids the person typed
    "panels/plot-utilities/plot-aesthetics-menu.js": 10,
    "panels/table-utilities/table-data.js": 2,              # the CSV button of DataTables, pressed by the page
    "utils/python-script.js": 4,                            # Copy/Save Python of a plot; the short file also draws the export's
                                                            # copy off screen (fullImage) for its point size, and saves no image
}
OTHER = {
    "share-dialog.js": (2, "the address of a share link"),
    "admin/users.js": (3, "a password"),
    "agents/drawn-section.js": (2, "an image that was drawn for an agent and is kept on the server"),
    "agents/panel-connect.js": (2, "the text that connects an agent"),
    "agents/panel-give.js": (2, "a text for an agent"),
    "agents/proposal-card.js": (1, "a picture shown on a card, not saved"),
    "dataset-sets-section.js": (2, "a panel set"),
    "session-manager.js": (2, "a panel set"),
    "panels/cell-gene.js": (1, "calls the plot menu's export, which asks"),
    "panels/plot-utilities/options-popover.js": (2, "calls the plot menu's export, which asks"),
    "utils/clipboard.js": (10, "the helper"),
    "utils/dataset-info.js": (2, "the citation of the dataset"),
    "utils/download-file.js": (3, "the helper"),
    "utils/gene-paste-preview.js": (2, "the names that were pasted and not found"),
    "utils/hover-copy.js": (3, "the hover text of the one point under the pointer, as it stands on the screen"),
    "utils/last-session-card.js": (1, "a panel set"),
    "utils/panel-surface.js": (5, "the names a notice lists; Plotly's own camera button, taken out; the camera's default, which plot-aesthetics-menu.js replaces"),
    "utils/plot-export.js": (11, "the helper"),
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
                       "refuseSave or refuseFile first (utils/load-scope.js notFinal); then correct the number in test_saving_asks.py.")
        if rel in ASKS and not QUESTION.search(text):
            out.append(f"{rel}: saves what a panel shows and asks neither refuseSave nor refuseFile.")
    return out


@functools.lru_cache(maxsize=1)
def _files():
    return {p.relative_to(JS_ROOT).as_posix(): p.read_text(encoding="utf-8") for p in JS_ROOT.rglob("*.js")}


def test_every_file_that_saves_what_a_panel_shows_asks_first():
    files = _files()
    assert not set(ASKS) & set(OTHER)
    assert {*ASKS, *OTHER} <= set(files), "a listed file is gone"
    assert problems(files) == []


NEW_HELPER = "export function handOver(text) { const a = document.createElement('a'); a.href = `data:text/csv,${text}`; a.download = 'x.csv'; a.click(); }\n"
#: the faults planted: {file: what becomes of its source}, and the file that must be named
PLANTS = {
    "a second button in the group grid": ({"panels/cell-grouping/group-grid.js": lambda s: s + "\nbutton.onclick = () => download('more.csv', csv());\n"}, "panels/cell-grouping/group-grid.js"),
    "a second button in the gene set panel": ({"panels/gene-set.js": lambda s: s + "\nbutton.onclick = () => download('more.csv', blob());\n"}, "panels/gene-set.js"),
    "no question before the cells of the groups": ({"panels/cell-grouping/cell-export.js": lambda s: s.replace("refuseFile(", "never(")}, "panels/cell-grouping/cell-export.js"),
    "no question before the CSV of a table": ({"panels/table-utilities/table-data.js": lambda s: s.replace("refuseFile(", "never(")}, "panels/table-utilities/table-data.js"),
    "a data link": ({"panels/cell-plot.js": lambda s: s + "\na.href = `data:text/csv,${csv()}`; a.download = 'x.csv'; a.click();\n"}, "panels/cell-plot.js"),
    "a known helper under a new name": ({"panels/cell-plot.js": lambda s: s + "\nimport { download as put } from './cell-grouping/group-grid.js';\nput('x.csv', csv());\n"}, "panels/cell-plot.js"),
    "a new helper": ({"utils/hand-over.js": lambda s: NEW_HELPER, "panels/cell-plot.js": lambda s: s + "\nimport { handOver } from '../utils/hand-over.js';\nhandOver(csv());\n"}, "utils/hand-over.js"),
    "a link made with its attributes": ({"panels/cell-plot.js": lambda s: s + "\nel('a', { href: `data:text/csv,${csv()}`, download: 'x.csv' }).click();\n"}, "panels/cell-plot.js"),
    "a blob in a file that saved nothing": ({"panels/cell-plot.js": lambda s: s + "\na.href = URL.createObjectURL(new Blob([csv()]));\n"}, "panels/cell-plot.js"),
    "no question before the CSV of a count plot": ({"panels/cell-count.js": lambda s: s.replace("refuseSave(", "never(")}, "panels/cell-count.js"),
}


@pytest.mark.parametrize("plant", PLANTS)
def test_a_planted_fault_is_caught(plant):
    files = _files()
    changes, named = PLANTS[plant]
    planted = {rel: change(files.get(rel, "")) for rel, change in changes.items()}
    assert all(planted[rel] != files.get(rel) for rel in planted), "nothing was planted"
    found = problems({**files, **planted})
    assert len(found) == 1 and found[0].startswith(f"{named}: "), found

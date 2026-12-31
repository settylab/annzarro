"""Where the page compares two datasets by the name an address gives them. One dataset has several there (its whole path, the name in the data directory, none), so
such an answer may cost a load or an entry more; it never says whose an entry of the history is: the write knows that (static/js/app/preview-entry.js ``stateFor``)."""
import re
from pathlib import Path

JS = Path(__file__).resolve().parents[3] / "static" / "js"
NAMED = r"(?:datasetIn|(?:host\.)?labelOf|_labelOf|_currentPath)\((?:[^()]|\([^()]*\))*\)|[\w.]*\bget\('dataset_path'\)|\w*[lL]ink\.datasetPath"
COMPARED = re.compile(rf"(?:{NAMED})\s*[!=]==|[!=]==\s*(?:{NAMED})")

KNOWN = {
    "app/preview-entry.js": 1,      # an entry's mark with the address of the same entry: both are written in one act
    "app/history-apply.js": 2,      # a step: another name opens the dataset again
    "app/view-history.js": 1,       # a switch: both named in one moment by one function
}


def _compared(root):
    found = {}
    for part in ("app", "agents"):
        for path in sorted((root / part).glob("*.js")):
            lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if COMPARED.search(line.split("//")[0])]
            if lines:
                found[f"{part}/{path.name}"] = lines
    return found


def test_datasets_are_compared_by_their_address_only_where_it_decides_nothing_about_an_entry():
    found = _compared(JS)
    assert {name: len(lines) for name, lines in found.items()} == KNOWN, found

"""The controls a guide may point at (design 0.10.0, F5): the server's list, the page's and the docs' are one and the same, no name outside
it is taken, and no code of a guide presses, types, chooses or changes the view."""
import json
import re
from pathlib import Path

import pytest

from annzarro.server.agent import guide_controls, guide_tools, tools  # noqa: F401  (guide_tools registers its tools)

ROOT = Path(__file__).resolve().parents[3]
JS = ROOT / "static" / "js"
NAMES = set(guide_controls.CONTROLS)
MODULES = sorted((JS / "agents").glob("guide-*.js"))

#: what must never be pointed at: words of a name, of its label, or of the element that carries it
FORBIDDEN = re.compile(r"agent|allow|accept|proposal|sign|log.?in|password|unlock|setting|save|delete|clear|remove|close|confirm|export|csv|download|"
                       r"python|share|link|undo|redo|load|refresh|consent|run|gene.set|apply", re.I)
#: names of the list that hold such a word and are not it
FINE = {"add.gene-signature", "signature.search", "signature.add-from", "signature.up-down"}


def marks():
    """``[(name, file, the line)]`` of every ``data-guide`` the page's sources set."""
    found = []
    for path in [ROOT / "templates" / "index.html", *JS.rglob("*.js")]:
        if path in MODULES or path.name.endswith(".test.mjs"):
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            for pattern in (r'data-guide="([a-z.0-9-]+)"', r"data: \{[^}]*\bguide: '([^']+)'", r"dataset\.guide = '([^']+)'"):
                found += [(name, path, line) for name in re.findall(pattern, line)]
    ui = (JS / "panels" / "plot-utilities" / "panel-ui-make.js").read_text(encoding="utf-8")
    found += [(name, JS / "panels" / "plot-utilities" / "panel-ui-make.js", "") for name in re.findall(r"'(points\.[a-z]+)'", ui)]
    parts = JS / "panels" / "cell-gene" / "controls.js"
    loop = re.search(r"for \(const \[part, name\] of \[(.*?)\]\) part\.dataset\.guide = name;", parts.read_text(encoding="utf-8"))
    found += [(name, parts, "") for name in re.findall(r"'([^']+)'", loop.group(1))]
    grid = re.search(r"dataset\.type = panel\.type;.*?if \(panel\.type !== 'gene-set'\) option\.dataset\.guide = `add\.\$\{panel\.type\}`;",
                     (JS / "selection-tile.js").read_text(encoding="utf-8"), re.S)
    assert grid, "the chooser names its entries another way: read it here again"
    types = [t["type"] for t in json.loads((JS / "panels" / "panel-types.json").read_text(encoding="utf-8")) if not t.get("reserved")]
    found += [(f"add.{t}", JS / "selection-tile.js", "") for t in types if t != "gene-set"]
    return found


def test_the_list_has_forty_controls_and_the_page_marks_exactly_those():
    assert len(NAMES) == 40
    assert {name for name, _, _ in marks()} == NAMES


def test_the_page_reads_the_servers_list():
    held = json.loads((JS / "agents" / "contract.json").read_text(encoding="utf-8"))["guideControls"]
    assert held == guide_controls.published()


def test_the_docs_list_the_same_controls():
    text = (ROOT / "docs" / "agents.md").read_text(encoding="utf-8").split("(agents-guides)=", 1)[1].split("\n## Many datasets", 1)[0]
    rows = re.findall(r"^\| `([^`]+)` \| ([^|]+) \|", text, re.M)
    assert dict(rows) == {name: c.words for name, c in guide_controls.CONTROLS.items()} and len(rows) == 40


def test_the_tool_takes_the_list_and_nothing_else():
    assert set(tools.TOOLS["propose_guide"].arguments["controls"]["items"]["enum"]) == NAMES


def test_no_name_label_or_marked_element_is_a_forbidden_one():
    for name, control in guide_controls.CONTROLS.items():
        assert name in FINE or not FORBIDDEN.search(f"{name} {control.words}"), name
    for name, path, line in marks():
        tag = re.search(r'<[a-z]+[^>]*data-guide="[^>]*>', line)
        if tag and name not in FINE:
            said = " ".join(re.findall(r'(?:id|title|aria-label)="([^"$]*)', tag.group(0)))
            assert not FORBIDDEN.search(said), (name, path.name, said)


#: what a guide's code never does. ``focus`` is allowed on the guide's own box and on the Agents button alone (below)
ACTS = {"presses": r"\.click\(|dispatchEvent|requestSubmit|\.submit\(|new (?:Mouse|Pointer|Keyboard|Input)?Event\(",
        "types or chooses": r"\.value\s*=[^=]|\.checked\s*=[^=]|\.selected\w*\s*=[^=]|execCommand|setRangeText",
        "changes the view": r"SessionManager|PanelManager|DataManager|history\.|location|applyView|proposalHost|LayoutManager|\.open\(",
        "makes markup": r"innerHTML|insertAdjacentHTML|outerHTML|document\.write"}


def acts_of(text):
    code = re.sub(r"/\*.*?\*/|(?<!:)//[^\n]*", "", text, flags=re.S)
    return [what for what, pattern in ACTS.items() if re.search(pattern, code)]


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_no_code_of_a_guide_presses_types_chooses_or_changes_the_view(path):
    text = path.read_text(encoding="utf-8")
    assert acts_of(text) == []
    focused = set(re.findall(r"(\w+)\.focus\(", text))
    assert focused <= {"box", "callout", "button"}, focused


def test_control_each_act_is_found():
    assert acts_of("el.click()") == ["presses"] and acts_of("el.value = 1") == ["types or chooses"]
    assert acts_of("history.back()") == ["changes the view"] and acts_of("a.innerHTML = b") == ["makes markup"]
    assert acts_of("// el.click()\nconst a = b.value === 1;") == []


def test_there_are_modules_to_read():
    assert [p.name for p in MODULES] == ["guide-callout.js", "guide-card.js", "guide-find.js", "guide-run.js"]

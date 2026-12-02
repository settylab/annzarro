"""The palette menus have one vocabulary (palette-unify-083.md section 5): the first option of every menu says what is drawn
("Dataset colors", "Grouping colors" or "Default colors"), and the old "As stored in adata.uns" is gone. The words live in
static/js/utils/vocabulary.js (the `palette` block); no other file of the page holds one as a string."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[3]
VOCABULARY = "static/js/utils/vocabulary.js"
# a string literal that is, or starts with, one of the words (comment lines are not code and are skipped)
WORD = re.compile(r"""['"`](Default colors|Dataset colors|Grouping colors|Classic|Colorblind-safe|More palettes|Evenly spaced hues)\b""")
OLD = re.compile(r"adata\.uns|As stored in|The grouping's colors|Viridis \(default\)")


def _files():
    for base, pattern in (("docs", "*.md"), ("static/js", "*.js")):
        for path in (ROOT / base).rglob(pattern):
            rel = path.relative_to(ROOT).as_posix()
            if "/vendor/" in rel or "_build" in rel:
                continue
            yield rel, path


def test_no_file_outside_the_vocabulary_holds_a_palette_word_as_a_string():
    found = []
    for rel, path in _files():
        if rel == VOCABULARY or not rel.startswith("static/js"):
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.lstrip().startswith(("*", "//", "/*")) and WORD.search(line):
                found.append(f"{rel}:{number}: {line.strip()[:100]}")
    assert not found, "\n".join(found)


def test_the_old_palette_words_are_gone_from_the_page():
    found = []
    for rel, path in _files():
        if not rel.startswith("static/js"):
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if OLD.search(line):
                found.append(f"{rel}:{number}: {line.strip()[:100]}")
    assert not found, "\n".join(found)

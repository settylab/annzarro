"""The page's sentences that write a string of the set BARE (no quotes around it), told without Values: the string is withheld in each of them, however short it
is, whatever word or number it is and whatever characters it holds. Each sentence stands here with the file and the code it is made by, which the first test
looks up: a sentence that is reworded there fails here until ``told._BARE`` knows its new words. Synthetic names only."""
import re
from pathlib import Path

import pytest

import annzarro
from annzarro.server.agent import told

ROOT = Path(annzarro.__file__).resolve().parents[1]
LABEL = "<cell name>"
VOCABULARY = "static/js/utils/vocabulary.js"
BINNING = "static/js/utils/vocabulary-binning.js"
LARGE = "static/js/panels/plot-utilities/large-plot.js"
#: (file, the code that makes it, the sentence with {} for the string)
SENTENCES = [
    ("static/js/panels/plot-utilities/plot-update.js", "The focused cell${cellAfterWords(name)} is not among the cells shown.", "The focused cell {} is not among the cells shown."),
    ("static/js/main.js", "The focused cell ${cell} is in no part: the subset's filter leaves it out.", "The focused cell {} is in no part: the subset's filter leaves it out."),
    ("static/js/utils/notice-rules.js", "${cell} is not among the cells shown, so it is not focused. ", "{} is not among the cells shown, so it is not focused. "),
    ("static/js/utils/cell-in-words.js", "`the ${kind} \"${name}\"`", 'the cell "{}" is not in this dataset'),
    ("static/js/utils/coverage.js", "`${entityInWords('cell', cell.name)} is not among the cells shown, and", 'the cell "{}" is not among the cells shown, and a drawing cannot read a cell outside the subset'),
    # utils/coverage.js lines(): `${g.source}: `, then the words of the gap and ` -- ${g.detail}`
    ("static/js/panels/plot-utilities/plot-make.js", "`${series.type}.${series.key}` + (series.column ? `.${series.column}` : '')", "obs.{}: not drawn (12 cells)"),
    ("static/js/panels/plot-utilities/plot-make.js", "`${series.type}.${series.key}` + (series.column ? `.${series.column}` : '')", "layer.counts.{}: not drawn (12 cells)"),
    ("static/js/panels/plot-utilities/plot-make.js", "`${series.type}.${series.key}` + (series.column ? `.${series.column}` : '')", "obsp.distances.{}: not drawn (12 cells)"),
    ("static/js/panels/plot-utilities/plot-make.js", "Hover labels of ${slot}.${key} (", "Hover labels of obs.{} (12,000) not read: too many."),
    ("static/js/utils/cell-group-source.js", "`${W.grouping} ${groupingTitle(setting)}`", "grouping {}: stopped -- it failed"),
    ("static/js/utils/score-source.js", "`gene score ${title}`", "gene score {}: stopped -- it failed"),
    ("static/js/utils/cell-table-source.js", "`cell table ${title}`", "cell table {}: stopped -- it failed"),
    (BINNING, "without a value for ${name}", "without a value for {}"),
    (BINNING, "without a value for ${name}", "obs.age: empty (12 cells) -- without a value for {}"),
    (BINNING, "at or below 0, with no log-spaced bin of ${name}", "at or below 0, with no log-spaced bin of {}"),
    (BINNING, "outside the range of ${name}", "outside the range of {}"),
    (BINNING, "in levels of ${name} left out", "in levels of {} left out"),
    (LARGE, "not drawn: no value in obsp.${settings[axis].key} for ${series.cell}", "not drawn: no value in obsp.distances for {}"),
    (LARGE, "not drawn: no value in obsp.${settings[axis].key} for ${series.cell}", "not drawn: no value in obsp.{} for cell_0007"),
    (LARGE, "obsm.${s.key}.${s.column} is not numeric", "obsm.{}.1 is not numeric"),
    (LARGE, "gene ${s.column} is not in this dataset", "gene {} is not in this dataset"),
    (LARGE, "layer ${s.key} is not numeric", "layer {} is not numeric"),
    (LARGE, "obs.${s.key} is a categorical column and cannot be the ${axis} axis", "obs.{} is a categorical column and cannot be the x axis of a plot of this size: turn on a subset"),
    (LARGE, "obs.${s.key} is neither categorical nor numeric", "obs.{} is neither categorical nor numeric"),
    (LARGE, "obsp.${s.key} has ${row.n} cells shown, the plot ${total}", "obsp.{} has 12 cells shown, the plot 34"),
    ("static/js/data-manager.js", "did not send obsp.${obspKey} as a sparse row", "The server did not send obsp.{} as a sparse row: update it, or turn on a subset"),
    ("annzarro/core/obsp_row.py", 'name = f"obsp/{key}"', "obsp/{} is not a matrix."),
    ("annzarro/core/obsp_row.py", "rows of {name}.", "Row 12 is outside the 10 rows of obsp/{}."),
    (VOCABULARY, "`Order: ${title}`", "Order: {}"),
    (VOCABULARY, "`Order: ${title}, reversed`", "Order: {}, reversed"),
    (VOCABULARY, "`Order: clustered within ${factor}`", "Order: clustered within {}"),
    (VOCABULARY, "`Not clustered: ${title} has ${fmt(n)} rows; clustering stops at ${fmt(limit)}.`", "Not clustered: {} has 12,000 rows; clustering stops at 5,000."),
    (VOCABULARY, "`${name} has ${fmt(n)} ${plural.level}; ${mode} shows up to ${fmt(max)}.`", "{} has 300 levels; Bar shows up to 200."),
    (VOCABULARY, "`${name} has ${fmt(n)} bins; ${mode} shows up to ${fmt(max)}.`", "{} has 300 bins; Bar shows up to 200."),
    (VOCABULARY, "`Color by ${name} has ${fmt(n)} ${plural.level}; ${mode} colors up to ${fmt(max)}.`", "Color by {} has 300 levels; Bar colors up to 200."),
    (VOCABULARY, "`${names[0]} × ${names[1]} is ${fmt(counts[0])} × ${fmt(counts[1])}; ", "{} × depth is 300 × 20; Heatmap shows up to 200 × 200."),
    (VOCABULARY, "`${names[0]} × ${names[1]} is ${fmt(counts[0])} × ${fmt(counts[1])}; ", "depth × {} is 300 × 20; Heatmap shows up to 200 × 200."),
    (VOCABULARY, "`${layer} is stored by cell (CSR), so ${genes} ", "{} is stored by cell (CSR), so 3 genes mean reading the whole matrix: up to 2 minutes."),
    (VOCABULARY, "`Waiting for ${title} to finish.`", "Waiting for {} to finish."),
    (VOCABULARY, "`${group}: ${Number(n).toLocaleString('en-US')} cells \\u00b7 rest: ", "{}: 1,200 cells \u00b7 rest: 3,400 cells"),
    ("static/js/utils/level-limit-words.js", "`${name} has ${n(count)} levels. More than ", "{} has 300 levels. More than 200 can't be drawn; choose a subset."),
    ("static/js/utils/level-limit-words.js", "`${n(ticked)} ${ticked === 1 ? 'level' : 'levels'} of ${name} ", "12 levels of {} are ticked; at most 8 can be drawn. Untick some."),
    ("static/js/app/headless.js", "`Panel ${id} is not a closed panel.`", "Panel {} is not a closed panel."),
    ("static/js/app/headless.js", "`Panel ${id} has no plot`", "Panel {} has no plot"),
]
TEMPLATES = list(dict.fromkeys(s for _, _, s in SENTENCES))
#: one to four characters, letters, digits and both; page words; numbers; characters a regular expression gives a meaning
NAMES = ["B", "7", "A1", "12", "B12", "T-1", "a b", "AB12", "1234", "0.5", "1,234", "cell", "cells", "The", "is", "of", "all",
         "a.b", "C*", "[x]", "(1)", "^a$", "a|b", "\\d", "\\1", "a+?", "{2}", ".", "$", ".*"]


@pytest.mark.parametrize("file, code", list(dict.fromkeys((f, c) for f, c, _ in SENTENCES)))
def test_the_page_still_makes_the_sentence(file, code):
    assert code in (ROOT / file).read_text(encoding="utf-8"), f"{file} no longer makes this sentence: correct it here and in told._BARE"


@pytest.mark.parametrize("sentence", TEMPLATES)
def test_a_name_the_page_writes_bare_is_withheld_whatever_it_is(sentence):
    wrong = {name: got for name in NAMES if (got := told.teller({name: LABEL})(sentence.format(name))) != sentence.format(LABEL)}
    assert not wrong, f"{len(wrong)} of {len(NAMES)} names"


@pytest.mark.parametrize("sentence", ["The focused cell is not among the cells shown.", "the cell in focus is not in this dataset", "the cell in focus not shown",
                                      "layer.X \u00b7 the cell in focus", "obsp.near \u00b7 one cell"])
def test_a_sentence_that_names_no_cell_stays_as_it_is(sentence):
    assert told.teller({"c5": LABEL, "cell_0007": LABEL})(sentence) == sentence


def _where_it_stands(sentence, word):
    """What the sentence may become when its string is ``word``, a word of the sentence too: withheld where the string stands, the word or the label elsewhere."""
    either = f"(?:{re.escape(word)}|{re.escape(LABEL)})"
    parts = [re.sub(rf"(?<!\w){re.escape(re.escape(word))}(?!\w)", lambda _: either, re.escape(part)) for part in sentence.split("{}")]
    return re.compile(re.escape(LABEL).join(parts))


@pytest.mark.parametrize("sentence", TEMPLATES)
def test_a_name_that_is_a_word_of_the_sentence_is_withheld_where_the_name_stands(sentence):
    words = list(dict.fromkeys(re.findall(r"[A-Za-z]+|\d+(?:,\d{3})*", sentence)))
    assert words
    wrong = {word: got for word in words if not _where_it_stands(sentence, word).fullmatch(got := told.teller({word: LABEL})(sentence.format(word)))}
    assert not wrong, wrong


@pytest.mark.parametrize("name", ["cells", "cell", "of", "3", "12", "not", "is", "levels", "a", "B"])
@pytest.mark.parametrize("text", ["3 of 12 cells shown", "12 cells are not shown: the filter is on", "No cell is focused.", "Order: by height, reversed", "30 × 12 = 360 cells of the matrix",
                                  "obsm.X_umap.12 is not numeric", "The plot shows 3 levels; 12 are hidden."])
def test_control_the_pages_own_words_and_numbers_stay(text, name):
    assert told.teller({name: LABEL})(text) == text


def test_control_the_start_of_a_longer_name_is_not_the_name():
    """``B1`` is a string of the set and the page names another cell."""
    assert told.teller({"B1": LABEL})("The focused cell B12 is not among the cells shown.") == "The focused cell B12 is not among the cells shown."


def test_what_stands_before_a_name_is_looked_for_once_in_a_text(monkeypatch):
    """Not once for each place a short name may stand: a page could send a text of nothing else."""
    looks, real = [], getattr(told, "_bare", dict)
    monkeypatch.setattr(told, "_bare", lambda text: (looks.append(text), real(text))[1], raising=False)
    text = "obs.a " * 600
    assert told.teller({"a": LABEL})(text) == f"obs.{LABEL} " * 600 and looks == [text]

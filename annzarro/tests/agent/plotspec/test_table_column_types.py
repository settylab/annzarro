"""The type the page's DataTables gives a column of a Cell Table (``evaluators/_table_columns.py``): ``column_type``, the emulation of the number
detectors under it (held to node and to the vendored file), and the stop of a condition whose column the builder's record does not decide.

What the filter makes of these types is in ``test_numbers_table_types.py`` and ``test_table_criterion_columns.py``. All names here are synthetic.
"""
import json
import math
import pathlib
import shutil
import subprocess

import pytest

from annzarro.agent.plotspec.evaluators import _table_columns as T


def typed(cells):
    return T.column_type("obs", list(cells), "string")


# --- the type of a column (Chromium and WebKit agree on each) ------------------------------------------------------------------------------

@pytest.mark.parametrize("day", ["2024-02-30", "2024-02-31", "2023-02-29", "2024-04-31", "2100-02-29"])
def test_an_impossible_calendar_day_is_a_stop_because_the_engines_type_it_differently(day):
    """Chromium reads such a day as a date (``Date.parse`` rolls it over) and WebKit does not: the page's type depends on the browser, so no number."""
    assert typed(["2024-01-05", day, "", "2024-03-01"]) is None


def test_a_column_whose_type_the_page_may_read_as_a_date_has_no_known_type():
    """A shape DataTables may type ``date`` whose parse is not known here (a two-digit year)."""
    assert typed(["24-01-05", "24-02-10", "24-03-01", ""]) is None


@pytest.mark.parametrize("day", ["2024-02-29", "2000-02-29", "2024-01-31", "2024-04-30", "2024-01-05 10:30", "2024-01-05T10:30:59"])
def test_a_real_calendar_day_is_a_date_in_both_engines(day):
    assert typed(["2024-01-05", day, ""]) == "date"


NUMBER_COLUMNS = [
    (["0", "1", "2", "3"], "num"), (["0", "1", "2", ""], "num"), (["", "1", "2", "3"], "num"), (["0", None, "2", "3"], "num"),
    (["-1", "2.5", "0", "10"], "num"), ([" 5", "6", "7", "8"], "num"), (["1e3", "2", "3", "4"], "num"), (["1.", ".5", "+5", "007"], "num"),
    (["5", "", "", ""], "num"), (["", "", "", "5"], "num"),
    (["", "", "", ""], "num"), ([None, None, None, None], "num"), (["", None, "", None], "num"),
    (["a", "b", "c", "d"], "string"), (["a", "b", "c", ""], "html"), (["a", "b", "c", None], "html"), (["", "b", "c", "d"], "string"),
    (["a", "", "", ""], "html"), (["", "", "", "a"], "string"), (["gene1", "gene2", "b3", "b4"], "string"), (["gene1", "gene2", "b3", ""], "html"),
    (["<b>a</b>", "b", "c", "d"], "html"), (["a", "<b>x</b>", "c", "d"], "html"),
    (["a", "1", "2", "3"], "string"), (["1", "2", "3", "a"], "string"), (["1", "a", "2", ""], "html"),
    (["5px", "6", "7", "8"], "string"), (["Infinity", "1", "2", "3"], "string"), (["1e400", "1", "2", "3"], "string"), (["NaN", "1", "2", "3"], "string"),
    (["5", "2024-01-05", "6", "7"], "string"), (["2024-01-05", "2024-01-06", "2024-01-07", "5"], "string"),
]


@pytest.mark.parametrize("cells,expected", NUMBER_COLUMNS, ids=[f"{i}" for i in range(len(NUMBER_COLUMNS))])
def test_the_type_of_a_text_column_is_the_one_the_page_reads_in_both_engines(cells, expected):
    assert typed(cells) == expected


@pytest.mark.parametrize("cells", [["1,000", "2", "3", "4"], ["$5", "6", "7", "8"], ["1k", "2", "3", "4"], ["<b>5</b>", "6", "7", "8"],
                                   ["<i>5</i>", "6", "7", "8"], ["0x10", "2", "3", "4"], ["0b11", "2", "3", "4"], ["-", "1", "2", "3"],
                                   ["-", "-", "-", "-"], ["5%", "6", "7", "8"]])
def test_a_column_a_formatted_number_or_tag_detector_may_take_is_a_stop(cells):
    """The page types these ``num-fmt``, ``html-num`` or ``num``, which is not decided shape by shape: not known."""
    assert typed(cells) is None


RADIX_COLUMNS = [["0xa", "1"], ["0xA"], ["0xc", "0xd"], ["1", "0xdead"], ["0xa,", "1"], ["0b1", "0o7"], [" 0xa\n", "1"],
                 ["0xdead,beef", "1"], ["0x1,a", "1"], ["0'xa", "1"], ["r0xa", "1"], ["0kxa", "1"], ["0\u00a0xa", "1"], ["0$xa", "1"], ["0x%a", "1"]]


@pytest.mark.parametrize("cells", RADIX_COLUMNS)
def test_a_column_of_hex_binary_or_octal_cells_is_a_stop_because_the_page_reads_it_as_numbers(cells):
    """JS ``Number("0xa")`` is 10, so DataTables types the column ``num`` or ``num-fmt`` in both engines, whatever the letters after ``0x`` and
    whichever formatted-number character sits inside the cell (the page removes them before it reads the number)."""
    assert typed(cells) is None


def test_a_column_of_labels_with_letters_and_digits_is_still_a_string_column():
    assert typed(["cd4", "ab1"]) == "string"


@pytest.mark.parametrize("slot", ["obs", "layer", "obsp", "varp"])
def test_a_layer_or_pairwise_column_is_a_dataset_column_for_the_table_filter(slot):
    assert T.column_type(slot, ["a", "b"], "string") == "string"


def test_a_score_column_is_a_typed_number_and_never_words():
    assert T.column_type("gene-score", [], "num") == "az-num"
    assert T.column_type("gene-score", ["a", "b"], "string") is None


def test_a_column_over_the_list_maximum_has_a_typed_box():
    assert T.VALUE_LIST_MAX == 10000
    assert T.column_type("obs", list(range(10001)), "num") == "az-num" and T.column_type("obs", list(range(10000)), "num") == "num"
    labels = [f"cell_{i}" for i in range(10001)]
    assert typed(labels) == "az-text" and typed(labels[1:]) == "string"


def test_a_filter_whose_record_is_missing_or_undecided_is_a_stop_that_says_why():
    """No column is looked up here: a criterion with no record is a stop, never every row."""
    conditions = {"logic": "AND", "criteria": [{"condition": "=", "data": "population", "origData": "obs_population_main", "type": "string", "value": ["group_b"]}]}
    for record, why in ((None, "was not decided"), ([{"path": [0], "is": "undecided", "why": "its title is not known"}], "its title is not known")):
        with pytest.raises(T.CriterionStop, match=why):
            T.bound_columns({"conditions": conditions, "criteria": record}, lambda name: pytest.fail("a column was read"))


#: Every probed column with the type the page gave it (Chromium and WebKit gave the same
#: type for each): the rule must give that type or stop.
PAGE_TYPES = {
    "r12_neg": (["-1", "-2.5", "3", "-0"], "num"),
    "r12_signed": (["+1", "-1", "+0.5", "2"], "num"),
    "r12_spaces": (["5 ", " 6", "7 ", " 8 "], "num"),
    "r12_tab": (["5\t", "6", "\n7", "8"], "num"),
    "r12_nan": (["NaN", "1", "2", "3"], "string"),
    "r12_nan_only": (["NaN", "NaN"], "string"),
    "r12_inf": (["Infinity", "-Infinity"], "string"),
    "r12_dot": (["1.", "2.", "3", "4"], "num"),
    "r12_lead_dot": ([".5", "-.5", "2", "3"], "num"),
    "r12_neg_zero": (["-0", "0", "1", "2"], "num"),
    "r12_exp": (["1e5", "2E-3", "3", "4"], "num"),
    "r12_exp_big": (["1e400", "1"], "string"),
    "r12_udigit": (["\u0663", "\u0664"], "string"),
    "r12_fwdigit": (["\uff15", "\uff16"], "string"),
    "r12_udigit_mix": (["5\u0663", "6"], "string"),
    "r12_nbsp": (["\u00a05", "6"], "num"),
    "r12_one_num": (["5"], "num"),
    "r12_one_text": (["a"], "string"),
    "r12_one_date": (["2024-01-05"], "date"),
    "r12_one_empty": ([""], "num"),
    "r12_one_null": ([None], "num"),
    "r12_mix_empty": (["1", "", "2", None, "3"], "num"),
    "r12_mix_empty_last": (["1", "2", ""], "num"),
    "r12_text_last_empty": (["a", "b", ""], "html"),
    "r12_text_last_null": (["a", "b", None], "html"),
    "r12_tag": (["<b>a</b>", "c"], "html"),
    "r12_tag_num_last_empty": (["a", "<i>1</i>", ""], "html"),
    "r12_tag_first": (["<b>5</b>", "a"], "html"),
    "r12_hex_a": (["0xa", "1"], "num"),
    "r12_hex_A": (["0xA"], "num"),
    "r12_hex_cd": (["0xc", "0xd"], "num"),
    "r12_hex_1f": (["0x1f", "2"], "num"),
    "r12_hex_comma": (["0xa,", "1"], "num-fmt"),
    "r12_hex_dead": (["1", "0xdead"], "num"),
    "r12_dash_last": (["a", "-"], "html"),
    "r12_dash_mid_num": (["1", "-", "2"], "num"),
    "r12_dash_text": (["a", "-", "b"], "string"),
    "r12_y0050": (["0050-01-05", "2024-01-05"], "date"),
    "r12_y0000": (["0000-02-29"], "date"),
    "r12_y1900": (["1900-02-29"], "string"),
    "r12_y2000": (["2000-02-29"], "date"),
    "r12_y0100": (["0100-02-29"], "string"),
    "r12_y1600": (["1600-02-29"], "date"),
    "r12_y2100": (["2100-02-29"], "string"),
    "r12_dt_secs": (["2024-02-29T23:59:59", "2024-03-01 00:00"], "date"),
    "r12_date_last_empty": (["2024-01-05", ""], "date"),
    "r12_date_dash": (["2024-01-05", "-"], "html"),
    "r12_num_date_last_empty": (["5", "2024-01-05", ""], "html"),
    "r12_apples": (["5 apples", "6"], "string"),
    "r12_e_only": (["e5", "1"], "string"),
    "r12_trail_e": (["1e", "2"], "string"),
    "r12_underscore": (["1_000", "2"], "string"),
    "r12_levels_num": (["0", "3", "5", "7", "9", "2", "6", "1"], "num"),
    "r12_levels_mixed": (["1", "a", "2", "10"], "string"),
    "r12_bool_words": (["Yes", "No", None], "html"),
    "r13_hex_a": (["0xa", "1"], "num"),
    "r13_hex_A": (["0xA"], "num"),
    "r13_hex_cd": (["0xc", "0xd"], "num"),
    "r13_hex_dead": (["1", "0xdead"], "num"),
    "r13_hex_comma": (["0xa,", "1"], "num-fmt"),
    "r13_labels": (["cd4", "ab1"], "string"),
    "r13_bo": (["0b1", "0o7"], "num"),
    "r13_ws": ([" 0xa\n", "1"], "num"),
    "r13_comma_mid": (["0xdead,beef", "1"], "num-fmt"),
    "r13_comma_mid2": (["0x1,a", "1"], "num-fmt"),
    "r13_apos_pre": (["0'xa", "1"], "num-fmt"),
    "r13_r_pre": (["r0xa", "1"], "num-fmt"),
    "r13_k_mid": (["0kxa", "1"], "num-fmt"),
    "r13_nbsp_mid": (["0\u00a0xa", "1"], "num-fmt"),
    "r13_dollar_mid": (["0$xa", "1"], "num-fmt"),
    "r13_pct_mid": (["0x%a", "1"], "num-fmt"),
    "r13_neg": (["-0xa", "1"], "string"),
    "r13_plus": (["+0xa", "1"], "string"),
    "r13_X_digits": ([" 0X10 ", "1"], "num"),
    "r13_ideo_ws": (["\u30000xa", "1"], "num"),
    "r13_bom": (["\ufeff0xa", "1"], "num"),
    "r13_mix_empty": (["0xa", "", "1"], "num"),
    "r13_mix_null_last": (["1", "0xa", None], "num"),
    "r13_bar": (["0bar", "1"], "string"),
    "r13_g": (["0xg", "1"], "string"),
    "r13_ff_fmt": (["0xff", "$1"], "string"),
    "r14_tag_digits": (["<b>a1</b>", "c"], "html"),
    "r14_space_in": (["1 2", "3"], "string"),
    "r14_ff_dollar": (["0xff", "$1"], "string"),
    "r14_tag_fmt": (["<b>1,5</b>", "2"], "html-num-fmt"),
    "r14_mongol": (["\u180e5", "6"], "string"),
    "r14_zwsp": (["\u200b5", "6"], "string"),
    "r14_num_tag": (["1e5", "<b>2</b>"], "html-num"),
    "r14_empty_tag": (["<b></b>", "x"], "html"),
    "r14_dash_tag": (["<b>-</b>", "1"], "html-num"),
    "r14_bar_c": (["1\u0180", "2"], "num-fmt"),
    "r14_kelvin": (["1\u212a", "2"], "string"),
    "r14_hex_dollar": (["0xdead", "$1"], "num-fmt"),
    "r14_tag_num": (["<b>5</b>", "6"], "html-num"),
    "r14_tag_num_last_empty": (["<b>5</b>", "6", ""], "html-num"),
    "r14_fmt_k": (["5k", "6"], "num-fmt"),
    "r14_fmt_k_mix": (["5k", "6", "a"], "string"),
    "r14_nl_tag": (["<b\n>5", "6"], "html"),
    "r14_ls": (["5\u2028", "6"], "num"),
    "r14_neg_inf": (["-Infinity", "1"], "string"),
    "r14_big_hex": (["0xffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff", "1"], "string"),
}
#: Of those, the columns whose type the rule is expected to give (not stop): a stop here would be a computation lost.
COMPUTED = {k for k in PAGE_TYPES if k not in {"r12_nbsp", "r12_hex_a", "r12_hex_A", "r12_hex_cd", "r12_hex_1f", "r12_hex_comma", "r12_hex_dead", "r12_dash_last",
                                               "r12_dash_mid_num", "r12_y1900", "r12_y0100", "r12_y2100", "r12_date_dash"} and not k.startswith("r13_hex_")
            and k not in {"r13_bo", "r13_ws", "r13_comma_mid", "r13_comma_mid2", "r13_apos_pre", "r13_r_pre", "r13_k_mid", "r13_nbsp_mid", "r13_dollar_mid",
                          "r13_pct_mid", "r13_X_digits", "r13_ideo_ws", "r13_bom", "r13_mix_empty", "r13_mix_null_last", "r13_ff_fmt"}
            and not (k.startswith("r14_") and (PAGE_TYPES[k][1] not in ("string", "html") or k == "r14_ff_dollar"))}


@pytest.mark.parametrize("name", list(PAGE_TYPES))
def test_the_type_of_a_probed_column_is_the_pages_or_a_stop(name):
    cells, page = PAGE_TYPES[name]
    got = typed(cells)
    assert got in (page, None), (name, got, page)
    if name in COMPUTED:
        assert got == page, (name, got, page)


def test_the_probed_columns_the_page_types_string_are_computed_since_no_number_detector_takes_them():
    """``-0xa``, ``+0xa``, ``0bar`` and ``0xg`` are no number in JS (a sign before a radix prefix, letters that are no digit): the old rule stopped on them."""
    for name in ("r13_neg", "r13_plus", "r13_bar", "r13_g", "r12_e_only", "r12_trail_e", "r12_underscore", "r12_udigit_mix", "r12_exp_big"):
        assert typed(PAGE_TYPES[name][0]) == "string", name


# --- the emulation of the page's number detectors (``js_number``, ``js_parse_float``, ``detects``), checked against node ---------------------------

NAN = float("nan")
#: (text, JS ``Number(text)``, JS ``parseFloat(text)``); NaN as NAN. Every row was read from node.
JS_TABLE = [
    ("", 0.0, NAN), (" ", 0.0, NAN), ("\u00a0\ufeff\u3000", 0.0, NAN), ("5", 5.0, 5.0), (" 5 ", 5.0, 5.0), ("\u00a05\u2003", 5.0, 5.0),
    ("\u180e5", NAN, NAN), ("\u00855", NAN, NAN), ("\u200b5", NAN, NAN), ("+5", 5.0, 5.0), ("-5", -5.0, -5.0), ("+-5", NAN, NAN),
    ("5.", 5.0, 5.0), (".5", 0.5, 0.5), (".", NAN, NAN), ("-.5", -0.5, -0.5), ("1e3", 1000.0, 1000.0), ("1E-3", 0.001, 0.001),
    ("1e", NAN, 1.0), ("1e+", NAN, 1.0), ("e5", NAN, NAN), (".e5", NAN, NAN), ("1.e2", 100.0, 100.0), ("5px", NAN, 5.0), ("5 6", NAN, 5.0),
    ("1,000", NAN, 1.0), ("1_000", NAN, 1.0), ("Infinity", math.inf, math.inf), ("-Infinity", -math.inf, -math.inf), ("+Infinity", math.inf, math.inf),
    ("infinity", NAN, NAN), ("Infinityx", NAN, math.inf), ("1e999", math.inf, math.inf), ("NaN", NAN, NAN), ("0x10", 16.0, 0.0), ("0X1f", 31.0, 0.0),
    ("0b11", 3.0, 0.0), ("0B1", 1.0, 0.0), ("0o17", 15.0, 0.0), ("0O7", 7.0, 0.0), ("-0x10", NAN, -0.0), ("+0x10", NAN, 0.0), ("0x", NAN, 0.0),
    ("0xg", NAN, 0.0), ("0b2", NAN, 0.0), ("0o8", NAN, 0.0), ("0x1.8", NAN, 0.0), (" 0x10 ", 16.0, 0.0), ("0x" + "f" * 300, math.inf, 0.0),
    ("\u0663", NAN, NAN), ("\uff15", NAN, NAN), ("0 x10", NAN, 0.0), ("00012", 12.0, 12.0), ("1e1000", math.inf, math.inf),
]


def same_number(a, b):
    return (a != a and b != b) or a == b


@pytest.mark.parametrize("text,number,parsed", JS_TABLE, ids=[f"{i}" for i in range(len(JS_TABLE))])
def test_the_js_number_and_parse_float_emulation_gives_the_tabled_value(text, number, parsed):
    assert same_number(T.js_number(text), number), (text, T.js_number(text), number)
    assert same_number(T.js_parse_float(text), parsed), (text, T.js_parse_float(text), parsed)


#: (text, num, num-fmt, html-num, html-num-fmt): the four detectors of DataTables 1.13.4.
DETECT_TABLE = [
    ("5", True, True, True, True), ("a", False, False, False, False), ("cd4", False, False, False, False), ("ab1", False, False, False, False),
    ("1,000", False, True, False, True), ("$5", False, True, False, True), ("5%", False, True, False, True), ("1k", False, True, False, True),
    ("0xa", True, True, True, True), ("0xdead,beef", False, True, False, True), ("0'xa", False, True, False, True), ("r0xa", False, True, False, True),
    ("0x%a", False, True, False, True), ("0xg", False, False, False, False), ("0bar", False, False, False, False), ("0xff", True, False, True, False),
    ("0xff$1", False, True, False, True), ("<b>5</b>", False, False, True, True), ("<b>1,5</b>", False, False, False, True), ("<b></b>", False, False, True, True),
    ("<b>-</b>", False, False, True, True), ("<b>a</b>", False, False, False, False), ("<i\n>5", False, False, False, False), ("Infinity", False, False, False, False),
    ("1e400", False, False, False, False), ("1 2", False, False, False, False), (" 5 ", True, True, True, True),
]


@pytest.mark.parametrize("row", DETECT_TABLE, ids=[f"{i}" for i in range(len(DETECT_TABLE))])
def test_the_four_number_detectors_answer_as_the_page_does_for_one_cell(row):
    assert T.detects(row[0]) == row[1:], row


NODE_DETECTORS = r"""
const q = /['\u00A0,$£€¥%\u2009\u202F\u20BD\u20a9\u20BArfkɃΞ]/gi, V = /<.*?>/g;
const h = function (t) { return !t || true === t || "-" === t; };
function l(t, e, n) { var a = typeof t, r = "string" == a; return "number" == a || "bigint" == a || !!h(t) || (n && r && (t = t.replace(q, "")), !isNaN(parseFloat(t)) && isFinite(t)); }
function a(t, e, n) { var a; return !!h(t) || (h(a = t) || "string" == typeof a) && !!l(t.replace(V, ""), e, n) || null; }
const show = (x) => (Number.isNaN(x) ? "NaN" : x === Infinity ? "Infinity" : x === -Infinity ? "-Infinity" : String(x));
let text = ""; process.stdin.on("data", (c) => { text += c; }).on("end", () => {
  const out = JSON.parse(text).map((s) => [show(Number(s)), show(parseFloat(s)), !!l(s, ".", false), !!l(s, ".", true), !!a(s, ".", false), !!a(s, ".", true)]);
  process.stdout.write(JSON.stringify(out));
});
"""
VENDORED = pathlib.Path(__file__).resolve().parents[4] / "static" / "vendor" / "js" / "jquery.dataTables.min.js"
#: Pieces the generated strings are built from (chosen here: every kind of piece the emulation treats on its own).
PIECES = (["0", "1", "5", "9", "00", "12", "255", ".", "e", "E", "+", "-", "0x", "0X", "0b", "0B", "0o", "0O", "Infinity", "infinity", "NaN", "a", "d", "f", "g", "k",
           "r", "x", "b", "o", "cd", "<b>", "</b>", "<", ">", "<i\n>", "-", "", "1e5", "1e", "1_0", "\u0663", "\uff15", "\u212a", "\u017f", "\u0180", "\u03be", "\u0243", "\u039e"]
          + list("'\u00a0,$£€¥%\u2009\u202f\u20bd\u20a9\u20ba") + list("\t\n\u000b\u000c\r \u00a0\u1680\u2000\u200a\u2028\u2029\u202f\u205f\u3000\ufeff")
          + list("\u180e\u0085\u200b\u2060\u00ad"))


def generated_strings(count=3000, seed=20261218):
    """A reproducible corpus (the seed is chosen): 1 to 7 pieces joined, plus every table text above."""
    import random
    rng = random.Random(seed)
    corpus = [row[0] for row in JS_TABLE] + [row[0] for row in DETECT_TABLE]
    while len(corpus) < count:
        corpus.append("".join(rng.choice(PIECES) for _ in range(rng.randint(1, 7))))
    return corpus


def test_the_js_emulation_agrees_with_node_on_a_generated_corpus_of_strings():
    """``Number``, ``parseFloat`` and the four detectors, for 3000 strings of formatted characters, radix prefixes, spaces of every kind, signs,
    exponents and letters, against the node the gate runs."""
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    corpus = generated_strings()
    assert len(corpus) >= 2000 and len(set(corpus)) >= 2000
    done = subprocess.run(["node", "-e", NODE_DETECTORS], input=json.dumps(corpus), capture_output=True, text=True, encoding="utf-8", timeout=120, check=True)
    answers = json.loads(done.stdout)
    assert len(answers) == len(corpus)
    wrong = []
    for text, (number, parsed, *flags) in zip(corpus, answers):
        mine = [T.js_number(text), T.js_parse_float(text)]
        if not (same_number(mine[0], float(number.replace("Infinity", "inf"))) and same_number(mine[1], float(parsed.replace("Infinity", "inf"))) and list(T.detects(text)) == flags):
            wrong.append((text, number, parsed, flags, mine, T.detects(text)))
    assert not wrong, wrong[:10]


def test_the_quoted_detector_source_is_in_the_vendored_page_file():
    """The functions the emulation and the node check quote are those of the vendored file (skipped where the file is not provisioned)."""
    if not VENDORED.exists():
        pytest.skip("the vendored DataTables file is not provisioned")
    text = VENDORED.read_text(encoding="utf-8")
    for quoted in ('q=/[\'\\u00A0,$£€¥%\\u2009\\u202F\\u20BD\\u20a9\\u20BArfkɃΞ]/gi', "V=/<.*?>/g", 'h=function(t){return!t||!0===t||"-"===t}',
                   '!isNaN(parseFloat(t))&&isFinite(t))}', 'return!!h(t)||(h(a=t)||"string"==typeof a)&&!!l(t.replace(V,""),e,n)||null}'):
        assert quoted in text, quoted

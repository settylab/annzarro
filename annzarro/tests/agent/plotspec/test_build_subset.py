"""The stored subset of a document, held to the page's own code (``static/js/utils/subset.js``, run under node) and the server's parser.

``build._subset`` writes the step and ``evaluators/subset.py`` asks the product for it. For each of a fixed, seeded set of subsets (mixes of ``n``,
``seed``, ``balance``, ``part`` and ``where``, each from a pool of valid values and of the forms the page or the server refuses) the page either
sends a request or drops the subset; the server's ``parse_spec`` takes the request or refuses it. The evaluator's request must then mean the same
cells, and be refused where the page drops the subset or the server refuses it (the page and the evaluator both go on with the site's default).
The seed (20261216) fixes the generated cases. Skipped only when ``node`` is missing.
"""
import json
import pathlib
import random
import shutil
import subprocess

import pytest

from annzarro.agent import filter_intent
from annzarro.agent.check import check_document
from annzarro.agent.plotspec.build import _subset as build_subset, build
from annzarro.agent.plotspec.evaluators import subset as evaluator
from annzarro.core.subset import SubsetError, parse_spec
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st

SUBSET_JS = pathlib.Path(__file__).resolve().parents[4] / "static" / "js" / "utils" / "subset.js"
SITE = {"subset_threshold": 1000, "subset_size": 500, "large_plot_points": 1_000_000}
BIG = {"n_obs": st.N_OBS}
ABSENT = object()
SEED = 20261216
N_POOL = ["null", "-0.0", "1", "2", "100", "3000", "3000.0", "100.0", "1e3", "3000.5", "0", "-1", "-5", '"3000"', '"100"', "true", "false", str(2 ** 62),
          str(2 ** 62 + 1), str(2 ** 70), str(10 ** 400), "1e400", "-1e400", "1e300", '"<list of 1000>"', '"<object of 2>"', "[1]", "{}"]
SEED_POOL = ["0", "-0.0", "7", "7.0", "2147483648.0", str(2 ** 32 - 1), str(2 ** 32), str(2 ** 33), str(2 ** 64), "-1", "1.5", '"7"', "true", "null", "1e400",
             '"<list of 3>"', ABSENT]
BALANCE_POOL = [ABSENT, "null", '"population"', '""', "5", "true", "false", "{}", "[]", '[""]', "0", "-0.0", "[null]", "[[]]", '[[""]]', '["population"]', "[null, null]"]
PART_POOL = [ABSENT, "-0.0", "null", "0", "1", "2", "1.0", "1.5", "-1", '"1"', "true", "1e400", str(2 ** 62), str(2 ** 62 - 256), str(2 ** 62 - 257), str(2 ** 70),
             "false", '""', "[]", "{}"]
VALUES_190 = "[" + ", ".join('"v%04d"' % i for i in range(190)) + "]"
WHERE_POOL = [ABSENT, "null", "[]", "{}", '"population"', '[{"col": "population", "op": "in", "values": ["a"]}]', '{"col": "population", "op": "in", "values": ["a"]}',
              '[{"col": "population", "op": "like", "value": "a"}]', '[{"any": []}]', '[{"op": "in", "values": ["a"]}]',
              '[{"col": "population", "op": "in", "values": %s}]' % VALUES_190]


def _where(*conditions):
    return json.dumps([{"col": "population", **c} if isinstance(c, dict) and not {"any", "all", "col"} & set(c) else c for c in conditions])


_EMPTY = {"col": "population", "op": "empty"}
#: filters written by hand whose values are of another type than the page writes, and what the page refuses
WHERE_BY_HAND = [_where(c) for c in (
    {"op": ">", "value": "3"}, {"op": ">", "value": " 0x10 "}, {"op": ">", "value": "1e400"}, {"op": ">", "value": "three"}, {"op": ">", "value": " "},
    {"op": "<=", "value": "2.50"}, {"op": "==", "value": True}, {"op": "==", "value": [3]}, {"op": "==", "value": []}, {"op": "==", "value": [1, 2]},
    {"op": "!=", "value": {}}, {"op": "!=", "value": None}, {"op": "!="}, {"op": "<", "value": 3.0}, {"op": "<", "value": -0.0}, {"op": "<", "value": 2 ** 62},
    {"op": "<", "value": 1e300}, {"op": "between", "value": ["1", "2"]}, {"op": "between", "value": ["2", 1]}, {"op": "between", "value": [1, " "]},
    {"op": "between", "value": [1, None]}, {"op": "between", "value": [False, [7]]}, {"op": "between", "value": [1, "x"]}, {"op": "between", "value": "12"},
    {"op": "between", "value": [1, 2, 3]}, {"op": "contains", "value": 5}, {"op": "contains", "value": True}, {"op": "contains", "value": ["a", None]},
    {"op": "contains", "value": 0}, {"op": "contains", "value": ""}, {"op": "starts_with", "value": None}, {"op": "ends_with", "value": "x" * 200},
    {"op": "ends_with", "value": "x" * 201}, {"op": "ends_with", "value": "\U0001f600" * 101}, {"op": "in", "values": [None]}, {"op": "in", "values": [None, True, 1, 1.0, "b", "a", "b"]},
    {"op": "not_in", "values": [[1, 2], {}]}, {"op": "in", "values": "ab"}, {"op": "in", "values": 5}, {"op": "in", "values": 0}, {"op": "in", "values": []},
    {"op": "in", "values": {"a": 1}}, {"op": "in", "values": ["a"] * 201}, {"op": "in", "values": list(range(200))}, {"op": "in", "values": list(range(201))},
    {"op": "in", "values": ["\u00e9" * 9 + str(i) for i in range(100)]}, {"op": "in", "values": ["a" * 30 + str(i) for i in range(100)]},
    {"op": "empty", "value": 3, "values": 4}, {"op": ["in"], "values": ["a"]}, {"op": "IN", "values": ["a"]}, {"values": ["a"]},
    {"col": 5, "op": "empty"}, {"col": "", "op": "empty"}, {"col": ["population"], "op": "empty"}, None, 5, "population", [_EMPTY],
    {"any": [_EMPTY], "x": 1}, {"any": [_EMPTY], "all": []}, {"any": [_EMPTY], "all": [{"col": "ghost", "op": "empty"}]}, {"any": 5, "all": [_EMPTY]},
    {"any": [], "all": [_EMPTY]}, {"any": 5}, {"any": [_EMPTY], "col": "population", "op": ">", "value": "3"}, {"any": [{"col": "population", "op": ">", "value": "3"}, 5]},
    {"any": [{"all": [{"col": "population", "op": ">", "value": "3"}]}]}, {"any": [{"all": [{"any": [_EMPTY]}]}]})]
WHERE_BY_HAND += [_where(*[_EMPTY] * 16), _where(*[_EMPTY] * 17), _where({"any": [_EMPTY] * 9}, {"all": [_EMPTY] * 8})]
WHERE_POOL += WHERE_BY_HAND
#: whole specs that are no object (build's side: "all" is every cell, anything else the page drops)
NON_OBJECT = ['"all"', '"auto"', '"ALL"', "null", "[]", "[1, 2]", "5", "true", '""']


def subset_texts():
    """The generated subsets as JSON text, in a fixed order: one pool varied at a time, then seeded random mixes of all four."""
    def text(n, seed, balance, part, where=ABSENT):
        fields = [("n", n), ("seed", seed), ("balance", balance), ("part", part), ("where", where)]
        return "{" + ", ".join('"%s": %s' % (k, v) for k, v in fields if v is not ABSENT) + "}"

    out = [text(n, "0", ABSENT, ABSENT) for n in N_POOL]
    out += [text("100", s, ABSENT, ABSENT) for s in SEED_POOL] + [text("null", s, ABSENT, ABSENT) for s in SEED_POOL]
    for n in ("100", "null"):
        out += [text(n, "0", b, ABSENT) for b in BALANCE_POOL] + [text(n, "0", ABSENT, p) for p in PART_POOL]
    out += [text(n, "0", ABSENT, ABSENT, w) for n in ("100", "null") for w in WHERE_POOL]
    rng = random.Random(SEED)
    for _ in range(300):
        out.append(text(rng.choice(N_POOL), rng.choice(SEED_POOL), rng.choice(BALANCE_POOL), rng.choice(PART_POOL), rng.choice(WHERE_POOL)))
    return list(dict.fromkeys(out))


NODE = """
import { normalizeViewSubset, subsetParam } from %s;
const texts = JSON.parse(await new Promise(r => { let s = ''; process.stdin.on('data', d => s += d).on('end', () => r(s)); }));
console.log(JSON.stringify(texts.map(t => { const v = normalizeViewSubset(JSON.parse(t)); return v === undefined ? {dropped: true} : {param: subsetParam(v)}; })));
"""


def page_says(texts):
    """What the page sends for each stored subset text: ``{"dropped": True}`` or ``{"param": <the JSON text of the request>}``."""
    if shutil.which("node") is None:
        pytest.skip("node is not installed: the page's subset.js cannot run")
    done = subprocess.run(["node", "--input-type=module", "-e", NODE % json.dumps(SUBSET_JS.as_uri())], input=json.dumps(texts), capture_output=True,
                          text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    answers = json.loads(done.stdout)
    assert len(answers) == len(texts)
    return answers


def meant(request):
    """The cells a request means, as the server reads it: ``None`` where it refuses (a balance column the dataset lacks too), else the parsed subset with
    every ``n`` from the cell count on as every cell."""
    try:
        spec = parse_spec(request)
    except SubsetError:
        return None
    if spec is None:
        return "every cell"
    if spec.balance not in (None, "population"):                         # a column the dataset does not have ("5", "true", "[object Object]")
        return None
    n = None if spec.n is None or spec.n >= st.N_OBS else spec.n
    if spec.part > 0 and (n is None or spec.part * n >= st.N_OBS):       # the selection's refusal: these cells form one part, or fewer parts than that
        return None
    where = json.dumps(json.loads(request).get("where") or [], sort_keys=True)
    return "every cell" if (n, where, spec.balance) == (None, "[]", None) else (n, spec.seed, spec.part, spec.balance, where)


def step_of(given):
    return build_subset(given, True, BIG, SITE)


def evaluated(given):
    """The cells the evaluator's own request for the built step means."""
    return meant(evaluator.subset_text(evaluator._body(step_of(given))))


# ------------------------------------------------------------------------------------------------ the page, the server and the evaluator

#: forms the page never writes itself, but a document written by hand may hold: what they mean on the page
BY_HAND = {
    "a null seed": ('{"n": 100, "seed": null}', "dropped"),
    "a part that is false": ('{"n": 100, "seed": 0, "part": false}', "dropped"),
    "a part that is empty text": ('{"n": 100, "seed": 0, "part": ""}', "dropped"),
    "an n of 2**62": ('{"n": 4611686018427387904, "seed": 0}', "refused"),      # sent as the rounded 4611686018427388000, which the server refuses
    "a balance that is a list of one name": ('{"n": 100, "seed": 0, "balance": ["population"]}', (100, 0, 0, "population", "[]")),
    "a condition that is no object": ('{"n": 100, "seed": 0, "where": [5]}', "dropped"),
}


@pytest.mark.parametrize("name", list(BY_HAND))
def test_a_stored_form_the_page_never_writes_means_the_same_cells(name):
    text, means = BY_HAND[name]
    page, = page_says([text])
    assert ("dropped" in page) == (means == "dropped")
    if means != "dropped":
        assert meant(page["param"]) == (None if means == "refused" else means)
    assert evaluated(json.loads(text)) == (None if isinstance(means, str) else means)


@pytest.mark.parametrize("name", list(BY_HAND))
def test_the_check_says_in_words_what_the_page_or_the_server_refuses_of_a_subset(name):
    text, means = BY_HAND[name]
    document = cm.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap()}})
    document["view"]["subset"] = json.loads(text)
    said = [f["message"] for f in check_document(document).findings if f["code"] == "bad_subset"]
    word = {"a null seed": "seed must be an integer", "an n of 2**62": "n must be between 1 and 4611686018427387904",
            "a condition that is no object": "every condition needs a column"}.get(name, "part must be an integer")
    assert len(said) == isinstance(means, str) and all(word in m for m in said), said


def test_a_filter_written_by_hand_is_sent_as_the_page_sends_it_or_refused_in_words():
    """The conditions of the step are the very ones of the page's request; where the page drops the subset, or the server refuses that request, the
    evaluator is refused and the check says why, without a text of the document."""
    texts = ['{"n": 100, "seed": 0, "where": %s}' % w for w in WHERE_BY_HAND]
    wrong, sent = [], 0
    for text, page in zip(texts, page_says(texts)):
        given, means = json.loads(text), None if "dropped" in page else meant(page["param"])
        words = filter_intent.subset_refused(given)
        if means is None:
            fine = evaluated(given) is None and words and not any(t in words for t in ("population", "ghost", "xxx", "aaa", "three"))
        else:
            sent += 1
            fine = words is None and step_of(given)["where"] == json.loads(page["param"])["where"] and evaluated(given) == means
        if not fine:
            wrong.append((text[:150], str(page)[:150], str(evaluated(given))[:150], words))
    assert 25 <= sent <= len(texts) - 25, (sent, len(texts))
    assert wrong == [], (len(wrong), wrong)


@pytest.mark.parametrize("read_as, kept", [("number", True), ("text", False), (None, False), (5, False)])
def test_a_number_condition_keeps_as_number_and_nothing_else_there(read_as, kept):
    """The page writes ``as`` on a number condition only as ``"number"`` and leaves any other value out; the server refuses any other."""
    leaf = {"col": "population", "op": ">", "value": 3}
    step = step_of({"n": 100, "seed": 0, "where": [{"any": [{**leaf, "as": read_as}]}, {**leaf, "as": read_as}]})
    want = {**leaf, "as": "number"} if kept else leaf
    assert step["where"] == [{"any": [want]}, want]


def test_the_evaluator_asks_for_the_cells_the_page_asks_for():
    texts = subset_texts()
    answers = page_says(texts)
    wrong, same, refused = [], 0, 0
    for text, answer in zip(texts, answers):
        page = None if "dropped" in answer else meant(answer["param"])
        got = evaluated(json.loads(text))
        if got != page:
            wrong.append((text, answer, page, got))
        same, refused = same + (page is not None), refused + (page is None)
    assert len(texts) >= 300 and same >= 40 and refused >= 100, (len(texts), same, refused)
    assert wrong == [], (len(wrong), wrong[:12])


def test_a_subset_that_is_no_object_is_every_cell_or_the_default_as_the_page_reads_it():
    """``"all"`` and null are every cell (written explicitly); what the page drops (a list, a number, "auto", ...) opens the site default."""
    for text, answer in zip(NON_OBJECT, page_says(NON_OBJECT)):
        step = step_of(json.loads(text))
        if "dropped" in answer:
            assert step["default"] is True and step["n"] == SITE["subset_size"], (text, answer, step)
        else:
            assert answer["param"] == "all" and step["n"] is None and step["default"] is False, (text, answer, step)


def test_all_and_null_build_the_same_step():
    for dataset in ({"n_obs": 500}, {"n_obs": 5_000_000}, None):
        assert build_subset("all", True, dataset, SITE) == build_subset(None, True, dataset, SITE)
        assert build_subset("all", True, dataset, SITE)["default"] is False


@pytest.mark.parametrize("subset,warned", [("all", False), (None, False), ("ALL", True), (" all", True), ("", True), ([], True), ("auto", True)],
                         ids=["all", "null", "ALL", "space all", "empty text", "empty list", "auto"])
def test_check_bad_subset_warns_exactly_where_the_page_drops_the_subset(subset, warned):
    document = cm.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap()}})
    document["view"]["subset"] = subset                  # set explicitly: panel_set(subset=None) would leave the key out
    codes = [f["code"] for f in check_document(document).findings]
    assert ("bad_subset" in codes) == warned, codes


# ------------------------------------------------------------------------------------------------ a balance

def test_a_stored_subset_is_canonicalised_twice_and_the_second_pass_drops_an_empty_balance():
    """[] with n: the first pass keeps balance "" (String([])), the second drops it. Without the second pass the server would refuse ""."""
    assert page_says(['{"n": 100, "seed": 0, "balance": []}'])[0] == {"param": '{"n":100,"seed":0}'}
    with pytest.raises(SubsetError):
        parse_spec('{"n":100,"seed":0,"balance":""}')           # what one pass alone would send


@pytest.mark.parametrize("balance", ["[]", '[""]', "[null]", "[[]]", '[[""]]', "0", "-0.0", "false", '""'])
def test_a_balance_the_page_ignores_is_no_balance_in_the_step(balance):
    text = '{"n": 100, "seed": 0, "balance": %s}' % balance
    assert page_says([text]) == [{"param": '{"n":100,"seed":0}'}]
    assert step_of(json.loads(text))["balance"] is None


@pytest.mark.parametrize("balance", ["5", "true", "{}", "[1.5, null, [true, [], [[2]]]]", "4611686018427387904", "1e21", "1e-7", '["a", "b"]', "[" * 500 + "3" + "]" * 500],
                         ids=lambda b: b[:12])
def test_a_balance_that_is_no_text_is_the_text_the_page_makes_of_it(balance):
    text = '{"n": 100, "seed": 0, "balance": %s}' % balance
    assert step_of(json.loads(text))["balance"] == json.loads(page_says([text])[0]["param"])["balance"]


@pytest.mark.parametrize("balance", ['"population"', "[]", "{}", "true"])
def test_a_balance_without_a_number_of_cells_is_a_subset_the_page_drops_and_the_evaluator_is_refused(balance):
    text = '{"n": null, "seed": 0, "balance": %s}' % balance
    assert page_says([text]) == [{"dropped": True}]
    assert step_of(json.loads(text))["balance"] is not None and evaluated(json.loads(text)) is None


# ------------------------------------------------------------------------------------------------ a part

@pytest.mark.parametrize("part", [0, 0.0, -0.0, None], ids=["0", "0.0", "-0.0", "null"])
def test_a_numeric_zero_part_is_no_part_in_the_step_and_in_the_request(part):
    with_part = page_says([json.dumps({"n": 100, "seed": 0, "part": part})])[0]
    assert with_part == page_says([json.dumps({"n": 100, "seed": 0})])[0] == {"param": '{"n":100,"seed":0}'}
    assert "part" not in step_of({"n": 100, "seed": 0, "part": part})


@pytest.mark.parametrize("part", [False, True, "", "0", [], {}, [1], 1.5, -1], ids=["false", "true", "empty text", "text 0", "[]", "{}", "[1]", "1.5", "-1"])
def test_every_non_numeric_or_bad_part_is_written_and_the_page_drops_it(part):
    """A list or an object is written as a marker, never copied."""
    assert page_says([json.dumps({"n": 100, "seed": 0, "part": part})]) == [{"dropped": True}]
    assert step_of({"n": 100, "seed": 0, "part": part})["part"] == (f"<{type(part).__name__} of {len(part)}>" if isinstance(part, (list, dict)) else part)


@pytest.mark.parametrize("given, kept", [({"n": 3000, "seed": 7, "part": 2}, 2), ({"n": 3000, "seed": 7, "part": 0}, None), ({"n": 3000, "seed": 7}, None)])
def test_the_builder_carries_a_stored_part_of_the_subset_and_writes_none_for_part_zero(given, kept):
    spec = build(cm.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(color={"type": "obs", "key": "signed"})}}, subset=given), dataset=nh.DATASET)
    assert spec["view"]["subset"].get("part") == kept
    assert ("part" in spec["view"]["subset"]) == (kept is not None)

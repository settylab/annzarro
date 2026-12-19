"""Review round 8 of the export, area subset (S1 part, S2 balance, the stop names, as fixed at 48f3ddc35). Probes, not lane tests.

What the page does with a stored subset was read off the real code and run under node: deeplink.js:390 ``normalizeViewSubset`` (first
``canonicalSubset``) when the set or link opens, main.js:1058-1063 hands that canonical view.subset to ``DataManager.setSubsetRequest``, and
data-manager.js:640 ``subsetParam`` (second ``canonicalSubset``) makes the request text. A throw in the first pass drops the subset; a server
refusal opens the site's default (data-manager.js:651-657). The server side is core/subset.py ``parse_spec`` on that exact text.

``test_finding_*`` fail at 48f3ddc35 where they name a defect.
"""
import json

import numpy as np
import pytest

from annzarro.agent.plotspec.build import _subset as build_subset
from annzarro.core.subset import SubsetError, parse_spec
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec import test_export_subset_differential as differential
from annzarro.tests.agent.plotspec.adapter_util import load, make_ctx, ref_module
from annzarro.tests.agent.plotspec.test_export import needs_run
from annzarro.tests.agent.plotspec.test_review6_export_subset import DEFAULT_ROWS, LARGE, ok, outcome, store_path  # noqa: F401 (fixture)
from annzarro.tests.agent.plotspec.test_review7_export_subset import PLAIN_100, export_rows, page_says, product_rows

#: every balance form of the brief, as stored JSON text (NaN is not JSON for the page: JSON.parse throws, so it is left out)
BALANCES = ["null", "false", "0", "0.0", "-0.0", '""', "[]", "{}", '[""]', "[null]", "[[]]", "[0]", '["population"]', '[["population"]]', '{"a": 1}',
            "true", "5", '"population"', '[[""]]', "[null, null]"]
PARTS = ["false", '""', "[]", "{}", '"0"', '"1"', "true", "0", "0.0", "-0.0", "-0", "1e-400", "1.0", "1.5", "-1", "null", "[1]", "1"]
#: list balances whose String() is "": the first pass sends balance "", the second pass drops it (the page shows the plain n cells)
EMPTY_TEXT_LISTS = ['[""]', "[null]", "[[]]", '[[""]]']


def _texts():
    out = []
    for n in ("100", "null"):
        out += ['{"n": %s, "seed": 0, "balance": %s}' % (n, b) for b in BALANCES]
        for p in PARTS:
            out += ['{"n": %s, "seed": 0, "part": %s}' % (n, p), '{"n": %s, "part": %s}' % (n, p), '{"n": %s, "seed": 0, "part": %s, "balance": ""}' % (n, p),
                    '{"n": %s, "seed": 0, "part": %s, "where": []}' % (n, p)]
    return out


def _stop_message(text):
    step = build_subset(json.loads(text), True, {"n_obs": st.N_OBS}, LARGE)
    ctx = make_ctx(ref_module("bins"), aspects=["column"])
    try:
        load("bins").ADAPTERS["subset.rank@1"](lambda *a, **k: np.arange(st.N_OBS), np.zeros(st.N_OBS), step, [], ctx)
    except Exception as error:
        return type(error).__name__, str(error)
    return None


# ------------------------------------------------------------------------------------------------ the two passes

def test_check_a_stored_subset_is_canonicalised_twice_and_the_second_pass_drops_an_empty_balance():
    """[] with n: the first pass keeps balance "" (String([])), the second drops it. Without the second pass the server would refuse ""."""
    first = page_says(['{"n": 100, "seed": 0, "balance": []}'])[0]
    assert first == {"param": '{"n":100,"seed":0}'}
    with pytest.raises(SubsetError):
        parse_spec('{"n":100,"seed":0,"balance":""}')           # what one pass alone would send


# ------------------------------------------------------------------------------------------------ 1 and 2: no number the page would not show

def test_check_no_balance_or_part_form_computes_a_number_the_page_does_not_show():
    """Adapter with the real reference over 20 balance forms and 18 part forms (with and without n, seed, balance "", where []): where the
    export computes, the rows equal the product's rows; everything else is a named stop or no number."""
    texts = _texts()
    wrong, stops_where_page_shows = [], []
    for text, answer in zip(texts, page_says(texts)):
        page, got = product_rows(answer), export_rows(text)
        if isinstance(got, str):
            assert got in ("none", "stop SubsetValueDropped", "stop PartRefused"), (text, got)
            if got != "none" and page is not None:
                stops_where_page_shows.append(text)
            continue
        if page is None or not np.array_equal(page, got):
            wrong.append((text, answer, got.size))
    assert len(texts) >= 180
    assert wrong == []


@pytest.mark.parametrize("part", [0, 0.0, -0.0, None], ids=["0", "0.0", "-0.0", "null"])
def test_check_a_numeric_zero_part_is_no_part_in_the_step_and_in_the_request(part):
    with_part = page_says([json.dumps({"n": 100, "seed": 0, "part": part})])[0]
    assert with_part == page_says([json.dumps({"n": 100, "seed": 0})])[0] == {"param": '{"n":100,"seed":0}'}
    assert "part" not in build_subset({"n": 100, "seed": 0, "part": part}, True, {"n_obs": st.N_OBS}, LARGE)


@pytest.mark.parametrize("part", [False, True, "", "0", [], {}, [1], 1.5, -1], ids=["false", "true", "empty text", "text 0", "[]", "{}", "[1]", "1.5", "-1"])
def test_check_every_non_numeric_or_bad_part_is_written_and_the_page_drops_it(part):
    """A list or an object is written as a marker, never copied."""
    assert page_says([json.dumps({"n": 100, "seed": 0, "part": part})]) == [{"dropped": True}]
    assert build_subset({"n": 100, "seed": 0, "part": part}, True, {"n_obs": st.N_OBS}, LARGE)["part"] == (f"<{type(part).__name__} of {len(part)}>" if isinstance(part, (list, dict)) else part)


# ------------------------------------------------------------------------------------------------ script level

@needs_run
@pytest.mark.parametrize("subset,expected", [({"n": 100, "seed": 0, "balance": [], "part": 0}, "plain"), ({"n": 100, "seed": 0, "part": -0.0, "balance": ""}, "plain"),
                                             ({"n": None, "seed": 0, "balance": []}, "default"), ({"n": 100, "seed": 0, "balance": ["population"]}, "stop"),
                                             ({"n": 100, "seed": 0, "part": False, "where": []}, "default"), ({"n": None, "seed": 0, "part": 1.0}, "default")],
                         ids=["[] with n and part 0", "-0.0 part with empty balance", "[] without n", "list naming a column", "false part with where []",
                              "part 1.0 without n"])
def test_check_the_script_on_the_new_forms(subset, expected, tmp_path, store_path):
    got = outcome(subset, tmp_path, store_path, PLAIN_100 if expected == "plain" else DEFAULT_ROWS)
    if expected == "plain":
        assert got == "page", got
    else:
        assert got.startswith("stop ") and ok(got), got


@needs_run
@pytest.mark.parametrize("balance", EMPTY_TEXT_LISTS)
def test_finding_a_list_balance_whose_text_is_empty_stops_though_the_page_shows_the_plain_subset(balance, tmp_path, store_path):
    """String([""]) is "" as String([]) is: the first pass keeps balance "", the second drops it, the page asks for {"n":100,"seed":0}. bins.py
    ``_js_truthy`` (:193-198) maps only [] to no balance, so these stop SubsetValueDropped where the page shows 100 cells (too broad, minor)."""
    assert page_says(['{"n": 100, "seed": 0, "balance": %s}' % balance]) == [{"param": '{"n":100,"seed":0}'}]
    got = outcome({"n": 100, "seed": 0, "balance": json.loads(balance)}, tmp_path, store_path, PLAIN_100)
    assert got == "page", got


# ------------------------------------------------------------------------------------------------ 6: names and messages

@pytest.mark.parametrize("text", ['{"n": null, "seed": 0, "balance": "population"}', '{"n": null, "seed": 0, "balance": []}',
                                  '{"n": null, "seed": 0, "balance": {}}', '{"n": null, "seed": 0, "balance": true}'],
                         ids=["text", "[]", "{}", "true"])
def test_finding_a_balance_without_n_is_a_subset_the_page_drops_not_one_the_server_refuses(text):
    """subset.js:159 throws in the first pass (normalizeViewSubset returns undefined, deeplink.js:390): the request never reaches the server.
    bins.py:215 and :217 say "the server refuses"; the module text (:17-18) and round 7's message said the page drops it."""
    assert page_says([text]) == [{"dropped": True}]
    name, message = _stop_message(text)
    assert name == "SubsetValueDropped"
    assert "server refuses" not in message, message


def test_check_a_part_without_n_is_refused_by_the_server_and_named_part_refused():
    assert page_says(['{"n": null, "seed": 0, "part": 1}']) == [{"param": '{"n":null,"seed":0,"part":1}'}]
    assert _stop_message('{"n": null, "seed": 0, "part": 1}')[0] == "PartRefused"


# ------------------------------------------------------------------------------------------------ 5: the differential's carve-out

@pytest.mark.parametrize("balance", EMPTY_TEXT_LISTS)
def test_the_differentials_by_design_is_the_pages_answer_and_exempts_no_balance_the_page_ignores(balance):
    """The differential exempts a stop as "by design" only where the page's own param holds a balance (it sends String(balance)), not from a
    model of JS truthiness of its own. For these lists the page sends no balance, so nothing is exempted: the adapter must compute them."""
    given = {"n": 100, "seed": 0, "balance": json.loads(balance)}
    answer = page_says([json.dumps(given)])[0]
    assert not differential.server_refuses({"param": answer["param"]})
    by_design = "balance" in json.loads(answer["param"]) and not isinstance(given["balance"], str)
    assert not by_design, "a stop on %s is exempted though the page sends %s" % (balance, answer["param"])
    assert not hasattr(differential, "js_truthy")

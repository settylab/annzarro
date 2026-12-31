"""Review probes (tool round 5: the answer's bound) of ``plot_spec`` at 114efc61f. Each P test asserts the correct behaviour and FAILS on the
defect it names; a fix makes it pass. ``_fit``'s own ``assert`` is caught and turned into the probe's failure, so a failure reads as the defect,
never as setup. C tests are controls and pass at 114efc61f."""
import argparse
import io
import json
import logging
from collections import Counter
from contextlib import redirect_stdout

import pytest

from annzarro.agent.check import EXIT_ERRORS, MAX_FINDINGS_PER_CODE
from annzarro.agent.plotspec import answer as answer_module
from annzarro.agent.plotspec.answer import MAX_ANSWER_BYTES, plot_spec
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("probe_tool5_bound") / "plot.zarr")


def missing_refs(n):
    """One Cell Grouping whose ``n`` partitionings each read a table the set does not hold. 3,000 of them is a 140 KB document, under the
    1 MiB ``setBytes`` a dataset keeps; the threshold at 114efc61f is about 2,515."""
    return case_module.panel_set("p", {"cell-grouping-b": {"id": "cell-grouping-b", "version": 1, "partitionings": [
        {"source": {"type": "table", "key": f"t{i}"}} for i in range(n)]}})


def answer_of(dataset, document, **kw):
    try:
        return plot_spec(dataset, document, **kw)
    except AssertionError as error:
        pytest.fail(f"_fit's assert fired on a reachable input: {error}")


def cli(dataset, path):
    """``annzarro panel-sets spec DATASET FILE --no-numbers``: its exit code and its stdout."""
    from annzarro.panel_sets_command import _spec_command
    args = argparse.Namespace(dataset=str(dataset), panel_set=str(path), panel=None, no_numbers=True, config=None)
    out = io.StringIO()
    try:
        with redirect_stdout(out):
            code = _spec_command(args)
    except AssertionError as error:
        pytest.fail(f"the CLI died on _fit's assert (a traceback, no JSON): {error}")
    return code, out.getvalue()


# ------------------------------------------------------------------------------------------------ P1: the builder's errors are not capped

def test_P1_a_set_with_thousands_of_missing_references_still_fits(store):
    """build.py:223 (``_reference_edges``) adds one ``reference_missing`` error per reference with no cap (the check caps 25 per code,
    check.py:247). ``_fit`` keeps every error to the end; its last resort (answer.py:246-248) slims each to level/code/panel/path, about
    105 bytes, so 2,515 errors are over 256 KiB and the assert at answer.py:249 fires. Under ``python -O`` the answer is returned at
    313,451 bytes (3,000 references)."""
    answer = answer_of(store, missing_refs(3000), numbers=False)
    assert answer_module._size(answer) <= MAX_ANSWER_BYTES


def test_P1_b_the_cli_on_such_a_set_exits_with_errors_and_bounded_json(store, tmp_path):
    """The CLI path: panel_sets_command.py:147 does not catch AssertionError, so the command dies with a traceback and prints no JSON."""
    path = tmp_path / "set.json"
    path.write_text(json.dumps(missing_refs(3000)))
    code, out = cli(store, path)
    answer = json.loads(out)
    assert code == EXIT_ERRORS and answer_module._size(answer) <= MAX_ANSWER_BYTES


def test_P1_c_the_builder_does_not_list_what_the_check_says_it_left_out(store):
    """Honesty, below the bound (200 references, 82 KB, fits): the check lists 25 ``reference_missing`` and a ``findings_truncated`` note
    saying 175 more are not listed, and the builder then lists all 200 again under the same code (225 errors). The cap's note is false, and
    the cap is what keeps the findings bounded."""
    answer = answer_of(store, missing_refs(200), numbers=False)
    count = Counter(f["code"] for f in answer["findings"] if f.get("level") == "error")
    assert count["reference_missing"] <= MAX_FINDINGS_PER_CODE, (count, [f for f in answer["findings"] if f["code"] == "findings_truncated"])


# ------------------------------------------------------------------------------------------------ P2: a huge int (library path only)

def test_P2_a_library_document_with_a_huge_int_subset_n_is_not_a_crash(store):
    """Library path only (a JSON file or tool body cannot carry it: ``json.loads`` refuses past 4,300 digits and the file path gives
    InputError). The check turns ``json.dumps``'s ValueError into ``not_json``, but build._subset keeps the int (``_whole``) and
    ``_size`` at answer.py:295 raises ValueError out of ``plot_spec``."""
    document = case_module.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap()}}, subset={"n": 10 ** 5000})
    try:
        answer = answer_of(store, document, numbers=False)
    except ValueError as error:
        pytest.fail(f"plot_spec raised on a document the check calls not_json: {error}")
    assert any(f.get("level") == "error" for f in answer["findings"])


# ------------------------------------------------------------------------------------------------ controls

def test_C1_a_set_under_the_threshold_fits_and_keeps_its_errors(store):
    answer = answer_of(store, missing_refs(2000), numbers=False)
    assert answer_module._size(answer) <= MAX_ANSWER_BYTES and answer["truncated"]
    assert any(f.get("level") == "error" for f in answer["findings"])


def test_C2_the_cli_on_a_small_broken_set_exits_with_errors(store, tmp_path):
    path = tmp_path / "set.json"
    path.write_text(json.dumps(missing_refs(20)))
    code, out = cli(store, path)
    assert code == EXIT_ERRORS and answer_module._size(json.loads(out)) <= MAX_ANSWER_BYTES

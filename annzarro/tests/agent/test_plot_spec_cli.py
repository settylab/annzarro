"""``annzarro panel-sets spec DATASET SET [--panel ID] [--no-numbers]`` (design-0100-plot-spec.md section 2; the function is tested in
``plotspec/test_plot_spec.py``): the answer is JSON on stdout, exit 0, 1 when a finding is an error (the specification is printed too), 2 for a
dataset, set or panel that cannot be used (the message on stderr, nothing on stdout)."""
import json
import logging

import pytest

from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module

LINKED = case_module.CASES[[c["name"] for c in case_module.CASES].index("linked_panels")]["document"]


@pytest.fixture(autouse=True)
def _quiet_readers():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("spec_cli") / "plot.zarr")


@pytest.fixture
def files(tmp_path):
    good, bad = tmp_path / "good.json", tmp_path / "bad.json"
    good.write_text(json.dumps(LINKED))
    broken = json.loads(json.dumps(LINKED))
    broken["view"]["layout"]["panelConfigs"]["cell-plot-c"]["pointSize"] = -1
    bad.write_text(json.dumps(broken))
    return str(good), str(bad)


def run(args, capsys):
    from annzarro.cli import main
    try:
        rc = main(["panel-sets", "spec"] + args)
    except SystemExit as e:
        rc = e.code
    out = capsys.readouterr()
    return rc, out.out, out.err


def test_a_clean_set_prints_its_specification_as_json_and_exits_0(store, files, capsys):
    """Mutation: the answer printed with a prefix line, or the exit status taken from warnings."""
    rc, out, err = run([store, files[0]], capsys)
    answer = json.loads(out)
    assert rc == 0 and err == ""
    assert answer["spec"] == "annzarro.plot-spec" and len(answer["nodes"]) > 3 and answer["graph"] and answer["order"]
    assert answer["numbers"]["status"] == "ok", "the shell user owns the data: numbers are given, as the holder `shell`"
    assert not [f for f in answer["findings"] if f["level"] == "error"]


def test_an_error_finding_exits_1_and_the_specification_is_still_printed(store, files, capsys):
    """Mutation: the exit status 0 for an answer with an error, or nothing printed when there is one."""
    rc, out, err = run([store, files[1]], capsys)
    answer = json.loads(out)
    assert rc == 1
    assert answer["findings"][0]["level"] == "error" and len(answer["nodes"]) > 3


@pytest.mark.parametrize("which", ["dataset", "set"])
def test_a_dataset_or_set_that_cannot_be_used_exits_2_with_the_message_on_stderr(store, files, tmp_path, capsys, which):
    """Mutation: an InputError let out as a traceback, or printed on stdout."""
    args = [str(tmp_path / "nothing.zarr"), files[0]] if which == "dataset" else [store, str(tmp_path / "nothing.json")]
    rc, out, err = run(args, capsys)
    assert rc == 2 and out == "" and err.startswith("Error: ")


def test_an_unknown_panel_exits_2(store, files, capsys):
    """Mutation: NoSuchPanel not caught as an InputError (exit 1 or a traceback), or an empty answer printed."""
    rc, out, err = run([store, files[0], "--panel", "cell-plot-zzz"], capsys)
    assert rc == 2 and out == "" and err.startswith("Error: ")


def test_no_numbers_says_off_and_panel_narrows(store, files, capsys):
    """Mutation: `--no-numbers` not passed on (`unavailable`), or `--panel` not passed on (the whole set)."""
    rc, out, _ = run([store, files[0], "--no-numbers"], capsys)
    whole = json.loads(out)
    assert rc == 0 and whole["numbers"]["status"] == "off"
    rc, out, _ = run([store, files[0], "--panel", "cell-table-a"], capsys)
    part = json.loads(out)
    assert rc == 0 and part["nodes"] and set(part["nodes"]) < set(whole["nodes"])
    assert {n["panel"] for n in part["nodes"].values()} == {"cell-table-a"}

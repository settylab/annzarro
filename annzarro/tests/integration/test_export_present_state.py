"""``annzarro export`` writes a figure of the present state, or no figure.

The rule: a panel is "ready" when every panel shows data computed from the present state and nothing is on its way; where that cannot be established
in time, the export ends with an error and writes NO file. A figure with the numbers of an earlier state looks like any other, so each figure here is
read (figure_numbers.py: bars, slices, texts, the colour of every point, all labels AND numbers) and compared with numpy on the store's own arrays (present_state.py).

The command and the server are the real ones; the server's answers come late, in an order the test chooses (held_answers/sitecustomize.py), so that nothing
depends on luck. The runs are made side by side: each has a server, a browser and a folder of its own.

Needs a browser; skipped without one unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import fcntl
import os
import pickle
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from annzarro.tests.headless.need_browser import require_browser

require_browser()

from annzarro.tests.integration import present_state as ps  # noqa: E402
from annzarro.tests.integration.figure_numbers import Figure  # noqa: E402

AT_ONCE = 8                                        # chosen: exports side by side; a run mostly waits for the late answers (a gate job has 6 CPUs)

#: the rows and columns a table is made of come late, so a panel behind it may ask before the table has its rows; what is asked with the rows comes later still
TABLE_LATE = [{"path": "/data/(obs|var|by_path|paginated)", "delay": 1.5}, {**ps.DECIDES, "delay": 3}]
#: the check of what a new question would cost comes late: the panel has not even asked for its numbers yet
CHECK_LATE = [{**ps.CHECKS, "delay": 4}]
#: the first answer to each question is held longest: a page that asks before it has read its table gets that answer last
FIRST_LATE = [{"path": "/data/(obs|var|by_path|paginated)", "delay": 1.5}, {**ps.COMPUTES, "last": 1, "delay": 5}]
ORDERS = {"table-late": TABLE_LATE, "first-answer-late": FIRST_LATE, "check-late": CHECK_LATE, "columns-late-alone": ps.COLUMNS_LATE, "table-late-alone": ps.ROWS_LATE}
NEVER = [{**ps.DECIDES, "hang": True}]
FAILS = [{**ps.DECIDES, "status": 500}]
REFUSED = [{**ps.DECIDES, "status": 413}]


class Runs:
    """The runs of this file, each made once, however many pytest workers share the tests: a run belongs to the worker that makes its folder first,
    and at most AT_ONCE exports are open in all workers together (a lock file for each place)."""

    def __init__(self, work):
        self.work, self.pool, self.mine = work, ThreadPoolExecutor(AT_ONCE), {}
        (work / "runs").mkdir(parents=True, exist_ok=True)
        with open(work / "store.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not (work / "store.done").exists():
                ps.write_store(work / "cells.zarr")
                (work / "store.done").touch()

    def start(self, name, case, rules, **options):
        if name not in self.mine:
            self.mine[name] = self.pool.submit(self._run, name, case, rules, options)
        return self.mine[name]

    def _run(self, name, case, rules, options):
        done = self.work / "runs" / f"{name}.done"
        place = self._place()
        try:
            try:
                (self.work / "runs" / f"{name}.claimed").touch(exist_ok=False)
            except FileExistsError:
                pass
            else:
                document, panel, _ = ps.CASES[case]
                try:
                    result = ps.Export(self.work, self.work / "cells.zarr", name, document, panel, rules, **options)
                except Exception as error:  # noqa: BLE001 - the worker that waits for this run must hear of it
                    result = error
                part = done.with_suffix(".part")
                part.write_bytes(pickle.dumps(result))
                part.rename(done)
        finally:
            place.close()
        end = time.monotonic() + 600
        while not done.exists():
            assert time.monotonic() < end, f"another worker never finished the run {name}"
            time.sleep(0.2)
        result = pickle.loads(done.read_bytes())
        if isinstance(result, Exception):
            raise result
        return result

    def _place(self):
        while True:
            for i in range(AT_ONCE):
                lock = open(self.work / f"place.{i}", "w")
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return lock
                except BlockingIOError:
                    lock.close()
            time.sleep(0.1)


@pytest.fixture(scope="module")
def export(tmp_path_factory):
    """``export(name, case, rules, **options)``: the run of that name, a future."""
    base = tmp_path_factory.getbasetemp()
    runs = Runs((base.parent if os.environ.get("PYTEST_XDIST_WORKER") else base) / "present_state")
    yield runs.start
    runs.pool.shutdown(cancel_futures=True)


@pytest.fixture(scope="module", autouse=True)
def all_at_once(request, export):
    """Every run the selected tests will ask for is started now; each test then waits for its own."""
    for item in request.session.items:
        plan = getattr(item, "callspec", None) and item.callspec.params.get("plan")
        if item.path == request.path and plan:
            export(plan[0], *plan[1:3], **plan[3])


#: what every run makes; the rest is marked slow
SHORT = ("near-0-table-late", "-500-table-late", "-800-table-late", "-1100-table-late", "-table-late-alone", "-held", "-answered", "-checked", "answer-fails", "answer-refused")
def late(case, order):
    """The rules of this case in this order, or [] where it would be no test of its own: nothing to hold, or (without a question) the same run as table-late."""
    if (order == "first-answer-late" and case in ps.NO_QUESTION) or (case.startswith("count-heatmap-near") and order != "table-late"):
        return []
    return ps.rules_for(case, ORDERS[order])


def plans(*those):
    assert len({p[0] for p in those}) == len(those), "two tests of one name would share one run"
    return pytest.mark.parametrize("plan", [pytest.param(p, id=p[0], marks=[] if p[0].endswith(SHORT) else [pytest.mark.slow]) for p in those])


@plans(*[(f"{case}-{order}", case, late(case, order), {}) for order in ORDERS for case in ps.CASES if late(case, order)])
def test_the_numbers_in_the_figure_are_those_of_the_store(export, plan):
    run = export(*plan[:3], **plan[3]).result()
    ps.CASES[plan[1]][2](Figure(run.svg))
    ps.was_held(run.requests(), plan[2])


# --- no figure where the present state cannot be established ------------------------------------------------------------------------------------

LATE = TABLE_LATE[:1]
UNSETTLED = [
    ("never-answered", "count-bar", LATE + NEVER, {"timeout": 25}),
    ("never-checked", "count-bar", LATE + [{**ps.ANY, "hang": True}], {"timeout": 25}),       # the check of the cost where one is asked, else the question itself
    ("answer-fails", "count-bar", LATE + FAILS, {"timeout": 25}),
    ("answer-refused", "count-bar", LATE + REFUSED, {"timeout": 25}),
    ("points-never-answered", "count-density2d-points-only", [{"path": "/data/obs$", "hang": True}], {"timeout": 25}),
]


@plans(*UNSETTLED)
def test_an_export_that_cannot_know_the_present_numbers_fails_and_writes_no_file(export, plan):
    """The question about the present rows is held, not the second one: an export that asks only once must not slip through."""
    run = export(*plan[:3], **plan[3]).result()
    if run.files:
        ps.CASES[plan[1]][2](Figure(run.svg))      # a figure: its numbers first, so that a wrong one is named as such
    assert run.held(), "the test held nothing back, so it shows nothing"
    ps.was_held(run.requests(), plan[2])
    assert run.files == [], f"a figure was written (exit {run.rc}) though the present numbers never came"
    assert run.rc != 0 and run.said.strip(), "no error was said"


#: every edit counts as too dear to follow at once, as it does on a large dataset: what a person would be asked to update by a button
HELD = "limits:\n  live_update_s: 0\n"


@plans(*[(f"{case}-held", case, LATE, {"config": HELD, "timeout": 25}) for case in ("count-bar", "venn", "cell-grouping", "chain-two-tables-count")])
def test_an_update_that_waits_for_a_person_is_not_exported_as_it_was(export, plan):
    run = export(*plan[:3], **plan[3]).result()
    ps.CASES[plan[1]][2](Figure(run.svg))
    ps.was_held(run.requests(), plan[2])

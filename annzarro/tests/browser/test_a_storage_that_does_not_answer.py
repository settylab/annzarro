"""The storage of a dataset does not answer for a while: a disk that has to wake, a drive that is not connected.

The page says that it waits, asks again by itself for a minute, and then says that the storage does not answer; it stays usable all the while. `annzarro export`
waits for it too. The disk of a real
server is made to wait from outside: every look below one folder waits as long as the row holds the lock of a file beside the data.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

import pytest

fcntl = pytest.importorskip("fcntl", reason="the disk is made to wait by a file's lock")

from annzarro.core import dataset_panel_sets
from annzarro.tests.browser.loading_helpers import FIXTURE, REPO, make_link, start_server
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import _dialog, page  # noqa: F401  (page: a fixture, one for each engine)
from annzarro.tests.browser.test_image_and_its_recipe import _quiet
from annzarro.tests.browser.test_save_in_dataset import COUNTS, GO, _dialog as save_dialog, _ready
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.integration.test_export_headless import split_recipe
from annzarro.tests.ui_helpers import dataset_state, wait_for_open, wait_until_settled

WAITS, WORDS = "Waiting for the storage of this dataset.", "The storage of this dataset does not answer. Try again in a moment."
SAID = "() => [...document.querySelectorAll('.notification')].filter((n) => n.offsetParent).map((n) => n.innerText.replace(/\\s+/g, ' ').trim())"
CELLS = "async () => (await import('/static/js/data-manager.js')).DataManager.getCells()?.length || 0"
POINTS = "() => { const gd = document.querySelector('.js-plotly-plot'); return gd && gd.data ? gd.data.reduce((n, t) => n + (t.customdata ? t.x.length : 0), 0) : 0; }"
PLOT = {"id": "cell-plot-A", "title": "A", "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None}
VIEW = {"v": 1, "layout": {"v": 1, "controlState": {"cell-plot-A": True}, "panelConfigs": {"cell-plot-A": PLOT}, "hierarchy": [{"type": "tile", "id": "cell-plot-A", "controlsVisible": True}]}}
#: taken in by the server's Python as it starts: whatever is asked below $SLOW waits while $SLOW.waits is there
SLOW = '''
import builtins, os, sys
PLACE = os.environ.get("ROW_SLOW")
if PLACE and "export" not in sys.orig_argv:         # the command's own look at its argument is not asked here: its server is
    import fcntl
    real_open, real_link = open, os.readlink
    def leads(path, last):          # where the system goes for it, through the links on the way
        at, names = "", os.path.abspath(path).split(os.sep)[1:]
        for i, name in enumerate(names):
            at += os.sep + name
            if at != PLACE and not at.startswith(PLACE + os.sep) and (last or i < len(names) - 1):
                try:
                    at = os.path.join(os.path.dirname(at), real_link(at))
                except OSError:
                    pass
        return at
    def wrap(real):
        def ask(path=".", *args, **kwargs):
            if isinstance(path, (str, os.PathLike)) and (leads(os.fspath(path), real.__name__ not in ("lstat", "readlink")) + os.sep).startswith(PLACE + os.sep):
                with real_open(PLACE + ".waits") as held:
                    fcntl.flock(held, fcntl.LOCK_SH)
            return real(path, *args, **kwargs)
        return ask
    for name in ("stat", "lstat", "readlink", "listdir", "scandir", "open"):
        setattr(os, name, wrap(getattr(os, name)))
    builtins.open = wrap(builtins.open)
'''


class Slow:
    """The folder whose disk waits, and the dataset in it."""

    def __init__(self, data):
        self.place, self.store, self.held = str(data / "slow"), str(data / "slow" / "sleeps.zarr"), None
        with open(self.place + ".waits", "w"):
            pass

    def waits(self, seconds=None):
        self.held = open(self.place + ".waits", "r+")
        fcntl.flock(self.held, fcntl.LOCK_EX)
        if seconds is not None:
            threading.Timer(seconds, self.answers).start()

    def answers(self):
        held, self.held = self.held, None
        if held is not None:
            held.close()


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    taken = tmp_path_factory.mktemp("startup")
    (taken / "sitecustomize.py").write_text(SLOW)

    def prepare(data):
        (data / "slow").mkdir()
        (data / "slow.waits").touch()
        for name in ("sleeps.zarr", "too.zarr"):
            shutil.copytree(FIXTURE, data / "slow" / name)
        os.environ.update(ROW_SLOW=str(data / "slow"), PYTHONPATH=os.pathsep.join([str(taken), before or ""]).rstrip(os.pathsep))
    before = os.environ.get("PYTHONPATH")
    try:
        root, proc, data = start_server(tmp_path_factory, extra_args=("--allow-dataset-writes",), prepare=prepare)
    finally:
        os.environ.pop("ROW_SLOW", None)
        if before is None:
            os.environ.pop("PYTHONPATH", None)
        else:
            os.environ["PYTHONPATH"] = before
    held = Slow(data)
    yield root, str(data / "fixture_small.zarr"), held, str(taken)
    held.answers()
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def slow(server):
    server[2].answers()
    yield server[2]
    server[2].answers()


@pytest.fixture
def asked(page):  # noqa: F811
    """Of each answer of the server for the slow dataset: when it came, its status, its address."""
    found = []
    page.on("response", lambda reply: found.append((time.monotonic(), reply.status, reply.url)) if "sleeps.zarr" in reply.url and "/api/" in reply.url else None)
    return found


def _sets(store):
    """The names of the panel sets that lie in ``store``."""
    return [one["name"] for one in dataset_panel_sets.read_listing(store)["sets"]]


def _said(page):  # noqa: F811
    return " | ".join(page.evaluate(SAID))


def _open_sound(page, server):  # noqa: F811
    page.goto(make_link(server[0], server[1], ids=("cell-plot-A",)))
    wait_for_open(page, server[1])
    _wait(page, lambda: page.evaluate(POINTS) > 0, "the case: the sound dataset is drawn")


@pytest.mark.parametrize("seconds", [8, 15, 25])
def test_a_disk_that_has_to_wake_opens_without_a_press(page, server, slow, asked, seconds):  # noqa: F811
    """A link is opened, and the disk it lies on has to wake."""
    slow.waits()
    began, asks = time.monotonic(), []

    def from_now_on(reply):
        if reply.status == 503:
            print("503:", round(time.monotonic() - began, 1), reply.url)
        if reply.status == 503 and "sleeps.zarr" in reply.url and not asks:         # asked 3 s ago
            asks.append(threading.Timer(seconds - 3, slow.answers).start())
    page.on("response", from_now_on)
    page.goto(make_link(server[0], slow.store, ids=("cell-plot-A",)))
    _wait(page, lambda: WAITS in _said(page), "the page says what it waits for")
    _wait(page, lambda: page.evaluate(POINTS) > 0, "it is drawn", 60)
    print(f"OPEN after {time.monotonic() - began:.1f} s; answers:", [(round(at - began, 1), status, url.split('/api/v1')[1].split('?')[0]) for at, status, url in asked][:12])
    assert 503 in [status for _, status, _ in asked], "the case: the disk did not answer in time"
    _wait(page, lambda: WAITS not in _said(page), "and says it no longer")


@pytest.mark.parametrize("before", ["a sound one", "one that waits too"])
def test_a_dataset_chosen_after_another_opens_as_its_disk_wakes(page, server, slow, asked, before):  # noqa: F811
    """The user stands on a sound dataset and chooses this one, or has just chosen another on the same disk: what is asked of this one waits on."""
    _open_sound(page, server)
    slow.waits()
    if before != "a sound one":
        page.evaluate("(path) => { window.annzarro.openDataset(path); }", slow.store.replace("sleeps", "too"))
        _wait(page, lambda: WAITS in _said(page), "the case: the page waits for the one before")
    page.evaluate("(path) => { window.annzarro.openDataset(path); }", slow.store)
    _wait(page, lambda: 503 in [status for _, status, _ in asked], "the case: this one did not answer in time")
    _wait(page, lambda: WAITS in _said(page), "the page says what it waits for")
    threading.Timer(5, slow.answers).start()
    _wait(page, lambda: (now := dataset_state(page)) and (now["path"], now["status"]) == (slow.store, "open"), "it opens without another press", 60)
    _wait(page, lambda: page.evaluate(POINTS) > 0 and WAITS not in _said(page), "it is drawn, and the page waits no longer", 30)


def test_a_disk_that_does_not_come_back_is_said_in_its_own_words(page, server, slow, asked):  # noqa: F811
    """The user stands on another dataset and chooses this one. It stays usable, and once the disk is back the dataset opens as it is chosen again."""
    _open_sound(page, server)
    slow.waits()
    page.evaluate("(path) => { window.annzarro.openDataset(path); }", slow.store)
    _wait(page, lambda: WAITS in _said(page), "the page says what it waits for")
    _wait(page, lambda: WORDS in page.inner_text("body"), "the page says that the storage does not answer", 90)
    print("SAYS", _said(page), "| STATE", dataset_state(page))
    assert "Failed to" not in _said(page)
    _wait(page, lambda: WAITS not in _said(page), "it waits no longer", 2)
    urllib.request.urlopen(f"{server[0]}/api/v1/data/info?dataset_path={server[1]}", timeout=2).read()
    slow.answers()
    page.evaluate("(path) => { window.annzarro.openDataset(path); }", slow.store)
    # not wait_for_open(): it gives up at the refusal of before, which the page still knows
    _wait(page, lambda: (now := dataset_state(page)) and (now["path"], now["status"]) == (slow.store, "open"), "with the disk back it opens as it is chosen again", 60)


@pytest.mark.parametrize("how", ["Cancel", "another dataset", "another dataset, and a question that nobody can end"])
def test_an_opening_that_is_given_up_meanwhile_asks_nothing_more(page, server, slow, asked, how):  # noqa: F811
    """Without panels the line of the opening has a Cancel; over open panels the user chooses another dataset, here the one that stood."""
    _open_sound(page, server)
    if how == "Cancel":
        page.click("#btn-close-all")
        page.locator(".notification button[data-action='close']").click()
        _wait(page, lambda: page.locator(".js-plotly-plot").count() == 0, "the case: no panel stands")
    slow.waits()
    page.evaluate("(path) => { window.annzarro.openDataset(path); }", slow.store)
    _wait(page, lambda: WAITS in _said(page), "the case: the page waits to ask again")
    if how.endswith("nobody can end"):      # one without a signal
        with page.expect_response(lambda reply: "columns=batch" in reply.url and reply.status == 503, timeout=20000):
            page.evaluate("(path) => { fetch('/api/v1/data/obs?columns=batch&dataset_path=' + encodeURIComponent(path)).catch(() => {}); }", slow.store)
    if how == "Cancel":
        page.locator("#load-progress button").filter(has_text="Cancel").click()
    else:
        page.evaluate("(path) => { window.annzarro.openDataset(path); }", server[1])
    _wait(page, lambda: WAITS not in _said(page), "it waits no longer", 2)
    n = len(asked)
    expect_stays(lambda: len(asked) == n, "nothing more is asked: a request that never comes cannot be waited for", page=page, seconds=9)
    if how == "Cancel":
        assert "fixture_small.zarr is still open." in _said(page)
    else:
        wait_for_open(page, server[1])
        assert page.evaluate(POINTS) > 0
    assert WORDS not in _said(page)         # the list of the datasets says it beside its name, as it should


@pytest.mark.parametrize("meanwhile", ["nothing", "another dataset that does not open"])
def test_a_plot_that_waits_goes_on_after_another_dataset_did_not_open(page, server, slow, asked, meanwhile):  # noqa: F811
    """The disk goes silent as another gene is typed. A dataset that is not there is asked for, and this one stands again: as the disk wakes its plot shows that gene."""
    gene = {"type": "layer", "key": "X", "column": "GENE004", "locked": False}
    view = {"v": 1, "constants": {"focusedGene": "GENE004"}, "layout": {**VIEW["layout"], "panelConfigs": {"cell-plot-A": {**PLOT, "color": gene}}}}
    page.goto(f"{server[0]}/?dataset_path={urllib.parse.quote(slow.store, safe='/')}#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("="))
    wait_for_open(page, slow.store)
    bar = "() => { const g = document.querySelector('.js-plotly-plot'); return g ? [...g.querySelectorAll('.infolayer text')].map((t) => t.textContent).join(' ') : ''; }"
    _wait(page, lambda: page.evaluate(POINTS) > 0 and "GENE004" in page.evaluate(bar), "the case: it is drawn")
    wait_until_settled(page)
    slow.waits()
    page.fill("#focused-gene", "GENE005")
    page.press("#focused-gene", "Enter")
    _wait(page, lambda: WAITS in _said(page), "the case: the plot waits")
    if meanwhile != "nothing":
        page.evaluate("(path) => { window.annzarro.openDataset(path); }", server[1] + "x")
        _wait(page, lambda: "fixture_small.zarrx" in _said(page) and (now := dataset_state(page)) and now["path"] == slow.store, "the case: it did not open, and this one stands again")
    print("SAID", _said(page), "| STATE", dataset_state(page))
    slow.answers()
    try:
        _wait(page, lambda: "GENE005" in page.evaluate(bar) and page.evaluate(POINTS) > 0, "the plot shows the gene", 40)
    finally:
        print("AFTER", page.evaluate(bar), page.evaluate(POINTS), "| SAID", _said(page), "| PANEL", page.inner_text(".tile[data-tile-id='cell-plot-A']")[-300:].replace("\n", " / "))
    _wait(page, lambda: WAITS not in _said(page), "and the page waits no longer")


def test_a_plot_is_exported_while_the_disk_is_silent(page, server, slow):  # noqa: F811
    """A large store is opened and its names are still being read; the disk goes silent as Export is pressed. The picture is the one on screen, so it
    comes without the names, a second press makes another, and with the disk back a figure carries the names."""
    asked = []

    def not_yet(route):         # as the server says it of a large store
        body = route.fetch().json()
        body["status"] = "pending"
        (body.get("fingerprint") or {}).pop("data", None)
        route.fulfill(json=body)
    page.route("**/data/fingerprint?**", not_yet)
    page.goto(make_link(server[0], slow.store, ids=("cell-plot-A",)))
    wait_for_open(page, slow.store)
    _wait(page, lambda: page.evaluate(POINTS) > 0, "the case: it is drawn")
    wait_until_settled(page)
    page.unroute("**/data/fingerprint?**")
    page.on("response", lambda reply: asked.append(reply.status) if "/data/fingerprint" in reply.url else None)
    names = lambda figure: split_recipe(figure, "png")[1]["panel_set"]["view"]["store"]["fp"].get("data")  # noqa: E731
    slow.waits()
    for turn in ("first", "second"):
        began = time.monotonic()
        figure = _quiet(page, "cell-plot-A")
        print("FIGURE", turn, round(time.monotonic() - began, 1), "s, names", names(figure), "| asked", asked, "| SAID", _said(page))
        assert slow.held is not None and not names(figure), "the disk is silent, and the figure says no names"
    assert 503 in asked and WAITS in _said(page), "the case: the names were asked for, and the page says what it waits for"
    slow.answers()
    _wait(page, lambda: WAITS not in _said(page), "it waits no longer")
    assert names(_quiet(page, "cell-plot-A")), "with the disk back the figure carries them"


def test_a_disk_that_goes_silent_under_an_open_dataset(page, server, slow, asked):  # noqa: F811
    """What stands stays; a change of cells is canceled in the wait, another is told, and with the disk back the same press works."""
    page.goto(make_link(server[0], slow.store, ids=("cell-plot-A",)))
    wait_for_open(page, slow.store)
    _wait(page, lambda: page.evaluate(POINTS) > 0, "the case: it is drawn")
    wait_until_settled(page)
    cells, points = page.evaluate(CELLS), page.evaluate(POINTS)
    slow.waits()
    _dialog(page, 50)
    page.click("#subset-apply")
    _wait(page, lambda: WAITS in _said(page), "the case: the page waits to ask again")
    page.locator('.ps-tag[data-tag="wait"]').filter(visible=True).first.click()
    page.locator(".ps-pop button").filter(has_text="Cancel").filter(visible=True).first.click()
    # client=: what the press asks for; the dialog's count of the choice beside it shows nothing by now
    n = len([1 for _, _, url in asked if "/data/subset" in url and "client=" in url])
    expect_stays(lambda: len([1 for _, _, url in asked if "/data/subset" in url and "client=" in url]) == n, "the cells are not asked for again: that cannot be waited for", page=page, seconds=9)
    assert (page.evaluate(CELLS), page.evaluate(POINTS)) == (cells, points)
    _dialog(page, 50)
    page.click("#subset-apply")
    _wait(page, lambda: WORDS in page.inner_text("body"), "the page says that the storage does not answer", 90)
    print("SAYS", _said(page), "| STATE", dataset_state(page))
    assert (page.evaluate(CELLS), page.evaluate(POINTS)) == (cells, points)
    slow.answers()
    _dialog(page, 50)
    page.click("#subset-apply")
    _wait(page, lambda: (page.evaluate(CELLS), page.evaluate(POINTS)) == (50, 50), "with the disk back the same press works")


def test_a_panel_set_is_not_called_saved_that_was_not(page, server, slow, asked):  # noqa: F811
    """Saving into the dataset as its disk goes silent: said, nothing is written, the name still stands, and the same press saves it later."""
    page.goto(make_link(server[0], slow.store, ids=("cell-plot-A",)))
    wait_for_open(page, slow.store)
    wait_until_settled(page)
    save_dialog(page)
    _ready(page)
    page.fill("#session-name", "Kept")
    page.click("#btn-confirm-session")
    page.wait_for_selector(GO)
    page.wait_for_function(COUNTS)
    slow.waits()
    sent = []
    page.on("request", lambda one: sent.append(one.url) if one.method == "POST" and "/panel-sets/" in one.url else None)
    page.click(GO)
    _wait(page, lambda: WORDS in page.inner_text("body"), "the page says that the storage does not answer", 90)
    print("SAYS", _said(page), "| DIALOG", page.inner_text(".modal.show")[:600])
    assert "saved" not in _said(page).lower() and page.input_value("#session-name") == "Kept"
    slow.answers()
    expect_stays(lambda: len(sent) == 1 and "Kept" not in _sets(slow.store), "it is not sent again by itself: that cannot be waited for", page=page, seconds=9)
    page.click("#btn-confirm-session")
    page.wait_for_selector(GO)
    page.wait_for_function(COUNTS)
    page.click(GO)
    _wait(page, lambda: "Kept" in _sets(slow.store), "with the disk back the same press saves it")


def test_an_older_change_does_not_come_after_a_newer_one(page, server, slow, asked):  # noqa: F811
    """A set is made the default as the disk goes silent, and is refused; the disk wakes, and the user makes another one the default: that one stands."""
    page.goto(make_link(server[0], slow.store, ids=("cell-plot-A",)))
    wait_for_open(page, slow.store)
    wait_until_settled(page)
    ask = """async ([what, path, body]) => { const { createDatasetSetsClient } = await import('/static/js/utils/dataset-sets.js'), said = await createDatasetSetsClient()[what](path, ...body); return said.ok ? 'done' : said.message; }"""
    keys = [dataset_panel_sets.save_set(slow.store, name, {"name": name, "view": VIEW})["key"] for name in ("A", "B")]
    slow.waits()
    sent = []
    page.on("request", lambda one: sent.append(one.url) if one.method == "POST" and "/panel-sets/" in one.url else None)
    refused = [page.evaluate(ask, [what, slow.store, [keys[0]]]) for what in ("setDefault", "remove")]
    print("REFUSED", refused)
    slow.answers()
    assert all(WORDS in one for one in refused)
    assert page.evaluate(ask, ["setDefault", slow.store, [keys[1]]]) == "done"
    expect_stays(lambda: dataset_panel_sets.read_listing(slow.store)["default"] == keys[1] and {"A", "B"} <= set(_sets(slow.store)), "nothing older comes after it: that cannot be waited for", page=page, seconds=9)
    assert len(sent) == 3, "each press is sent once"


@pytest.mark.parametrize("seconds", [15, 25, None])
def test_the_command_waits_for_it_too(server, slow, tmp_path, seconds):
    """`annzarro export`: nobody could press again. With a disk that never answers it ends with an error that names the storage, and writes nothing."""
    (tmp_path / "set.json").write_text(json.dumps({"name": "s", "view": VIEW}))
    env = dict(os.environ, ROW_SLOW=slow.place, PYTHONPATH=os.pathsep.join([server[3], REPO, os.environ.get("PYTHONPATH", "")]))
    slow.waits(seconds)
    began = time.monotonic()
    done = subprocess.run([sys.executable, "-m", "annzarro.cli", "export", slow.store, "--panel-set", str(tmp_path / "set.json"), "--format", "png", "--out", str(tmp_path / "out"),
                           "--timeout", "120" if seconds else "20", "--verbose"], cwd=str(tmp_path), env=env, capture_output=True, text=True, timeout=300)
    files = os.listdir(tmp_path / "out") if (tmp_path / "out").is_dir() else []
    asks = done.stderr.count("GET /api/v1/data/fingerprint")
    print("EXPORT", seconds, "asked", asks, done.returncode, files, f"{time.monotonic() - began:.1f} s", done.stderr[-700:])
    if seconds:
        assert done.returncode == 0 and len(files) == 1 and time.monotonic() - began > seconds, "it waited, and drew"
    else:
        assert done.returncode != 0 and not files and "storage of this dataset does not answer" in done.stderr

"""No plot on the page shows the numbers of an earlier state without a word in its own panel.

The rules, for each kind of plot, opened by a link and edited afterwards, with answers that come fast, late, in the wrong order or never:

- at rest the plot shows the numbers of the store (the same numpy checks as for the exported figures, present_state.py), and while it does not, its OWN panel says so;
- an answer that never comes is no reason to be silent;
- a change that waits for a press of Update is said in the plot's panel, and pressing what is offered ends with the right numbers;
- what is saved or copied then is right, or nothing is saved and the user is told;
- opening a link never counts the cells of a table that has not been read.

An edit goes from another filter TO the filter of present_state.py, so one set of right numbers serves both. The server is the real one; each page
has its own rules for late answers (held_answers/sitecustomize.py). The pages are driven side by side, each with a browser of its own.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import copy
import fcntl
import io
import json
import os
import pickle
import re
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.integration import present_state as ps  # noqa: E402
from annzarro.tests.integration.figure_numbers import Figure  # noqa: E402

AT_ONCE = 5                                        # chosen: pages side by side (a gate job has 6 CPUs)
SILENT_S = 2.5                                     # chosen: how long a plot may show old numbers before its panel says so (the page waits 0.35 s before it acts on an edit)
REST_S = 1.5                                       # chosen: nothing on its way for so long is "at rest"
#: what a panel says of numbers that are not the present ones
SAYS = re.compile(r"not applied|previous (numbers|'|groups|scores|values)|out of date|updating|counting [\d,]+ cells|computing|grouping [\d,]+ cells|could not be|has no color|loading cell locations", re.I)

FAST = []
LATE = [{"path": "/data/(obs|var|by_path|paginated)", "delay": 1}, {**ps.DECIDES, "delay": 3}]
CHECK_LATE = [{**ps.ESTIMATES, "delay": 4}]
#: the first answer to each question is held longest: a page that asks before it has read its table gets that answer last
FIRST_LATE = [{"path": "/data/(obs|var|by_path|paginated)", "delay": 1}, {**ps.COMPUTES, "last": 1, "delay": 5}]
#: after an edit the table is there, so only the answer about it can be late
EDIT_LATE = [{**ps.DECIDES, "delay": 3}]
#: the answer to the first of two edits arrives after the answer to the second
OLDER_LAST = [{**ps.COMPUTES, "last": 1, "delay": 5}]
NO_ANSWER = [{**ps.DECIDES, "hang": True}]
NO_CHECK = [{**ps.CHECKS, "hang": True}]
NO_POINTS = [{"path": "/data/obs$", "hang": True}]

#: the other filter each edited document is opened with: criterion value in the document -> before the edit
BEFORE = {"group_b": "group_c", "low": "high", "run_1": "run_2", "1.5": "0.5"}
#: a value set on the way to it: its answer is still held when the last edit is made
BETWEEN = {"group_b": "group_a", "low": "none"}

PLOT_SVG = """async (id) => {
    const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    if (!gd || !gd._fullLayout || !(gd.data || []).length) return null;
    const uri = await window.Plotly.toImage({ data: gd.data, layout: gd.layout }, { format: 'svg', width: 900, height: 600 });
    return decodeURIComponent(uri.slice(uri.indexOf(',') + 1));
}"""
#: what the panel says and the figure it shows, read in one step: the picture takes a while, and words read after it belong to another moment
LOOK = """async (id) => {
    const t = document.querySelector(`.tile[data-tile-id="${id}"]`);
    const said = !t ? '' : [...t.querySelectorAll('*')].filter((n) => n.children.length === 0 && n.offsetParent && !n.closest('select, .js-plotly-plot')).map((n) => n.textContent.trim()).filter(Boolean).join('\\n') + '\\n' + t.innerText;
    return [said, await (%s)(id)]; }""" % PLOT_SVG
#: the picture in the clipboard, and the plot on screen drawn in the same size: 900 x 600 for a panel that has this export size, else the size it has on screen
COPIED = """async (id) => {
    const item = (await navigator.clipboard.read()).find((i) => i.types.includes('image/png'));
    const copied = await new Promise((done) => { item.getType('image/png').then((blob) => { const r = new FileReader(); r.onload = () => done(r.result); r.readAsDataURL(blob); }); });
    const size = await createImageBitmap(await (await fetch(copied)).blob());
    const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    const [width, height] = Math.abs(size.width / size.height - 1.5) < 0.01 ? [900, 600] : [gd._fullLayout.width, gd._fullLayout.height];
    const drawn = await window.Plotly.toImage({ data: gd.data, layout: gd.layout }, { format: 'png', width, height, scale: size.width / width });
    return [copied, drawn].map((uri) => uri.slice(uri.indexOf(',') + 1)); }"""
#: a link may ask first, or open at once
OPENED = """(id) => { const ask = document.getElementById('open-link-open');
    return !!document.querySelector(`.tile[data-tile-id="${id}"]`) || !!(ask && ask.offsetParent && !ask.disabled); }"""
EDIT = """([tile, value]) => {
    const box = document.querySelector(`.tile[data-tile-id="${tile}"] .dtsb-criteria`);
    const field = box && box.querySelector('.dtsb-value');
    if (!field) return false;
    if (field.tagName === 'SELECT') {
        const option = [...field.options].find((o) => o.textContent.trim() === value);
        if (!option) return false;
        field.value = option.value; window.$(field).trigger('change');
    } else { field.value = value; window.$(field).trigger('input').trigger('change'); }
    return true;
}"""
#: press an Update, the one in the plot's own panel first
UPDATE = """(plot) => { const b = [...document.querySelectorAll('.tile button')].filter((x) => /^Update\\b/.test(x.textContent.trim()) && x.offsetParent && !x.disabled);
    const own = (x) => x.closest('.tile').dataset.tileId === plot; b.sort((x, y) => own(y) - own(x));
    if (!b.length) return null; const name = `${b[0].closest('.tile').dataset.tileId}: ${b[0].textContent.trim()}`; b[0].click(); return name; }"""
OPTIONS = {ps.COUNT: f'.tile[data-tile-id="{ps.COUNT}"] .ccnt-options-btn', ps.DOTS: f'.tile[data-tile-id="{ps.DOTS}"] .cgene-options-btn',
           ps.CELLS: f"#aesthetics-menu-btn-{ps.CELLS}", ps.GENE: f"#aesthetics-menu-btn-{ps.GENE}"}


def criteria_of(config):
    return (config.get("searchBuilderConfig") or {}).get("criteria") or []


def before_the_edit(document):
    """(the document with the other value in its first filter, the table, the value the edit sets), or None for a document without a table."""
    document = copy.deepcopy(document)
    for tile, config in document["view"]["layout"]["panelConfigs"].items():
        for criterion in criteria_of(config):
            wanted = criterion["value"][0]
            criterion["value"] = [BEFORE[wanted]]
            return document, tile, wanted
    return None


class Server:
    def __init__(self, work, name, config):
        self.hold, home = work / f"hold-{name}", work / f"home-{name}"
        self.hold.mkdir(parents=True, exist_ok=True)
        home.mkdir(exist_ok=True)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        more = []
        if config:
            (home / "site.yaml").write_text(config)
            more = ["--config", str(home / "site.yaml")]
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([ps.HOLD, ps.REPO, os.environ.get("PYTHONPATH", "")]), AZ_HOLD=str(self.hold), ANNZARRO_HOME=str(home))
        self.log = open(home / "server.log", "w")
        self.process = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", *more, "--host", "127.0.0.1", "--port", str(port), "--data-dir", str(work),
                                         "--no-browser", "--auth-disabled"], cwd=home, env=env, stdout=self.log, stderr=subprocess.STDOUT)
        self.root = f"http://127.0.0.1:{port}"
        end = time.monotonic() + 120
        while True:
            try:
                urllib.request.urlopen(self.root + "/api/v1/config", timeout=5).read()
                return
            except OSError:
                assert self.process.poll() is None and time.monotonic() < end, (home / "server.log").read_text()[-2000:]
                time.sleep(0.2)

    def close(self):
        self.process.kill()
        self.process.wait(30)
        self.log.close()


def picture_off(copied, drawn):
    """'' when two PNGs show the same plot. The edges of marks and letters fall on other pixels from one drawing to the next (up to 6 % of what is drawn), and a
    height may be rounded up or down; an empty picture is 100 % off."""
    from PIL import Image
    pictures = [Image.open(io.BytesIO(data)).convert("RGBA") for data in (copied, drawn)]
    copied, drawn = [np.asarray(Image.alpha_composite(Image.new("RGBA", p.size, "white"), p).convert("RGB")).astype(int) for p in pictures]
    if max(abs(a - b) for a, b in zip(copied.shape, drawn.shape)) > 2:
        return f"the copied picture has the size {copied.shape}, not {drawn.shape}"
    high, wide = (min(a, b) for a, b in zip(copied.shape[:2], drawn.shape[:2]))
    copied, drawn = copied[:high, :wide], drawn[:high, :wide]
    ink = (np.abs(drawn - 255).max(axis=2) > 64).sum()
    off = float((np.abs(copied - drawn).max(axis=2) > 64).sum() / max(ink, 1))
    return "" if ink and off < 0.1 else f"the copied picture is not what the plot shows: {off:.1%} of the {ink} drawn pixels differ"


class NoBrowser(Exception):
    """Playwright is here and its Chromium is not."""


class Visit:
    """One page: a panel set opened by a link, maybe edited, watched until it is at rest. Everything a test asks about is kept as plain values."""

    def __init__(self, server, store, name, case, rules, edit=False, press=False, save=False, twice=False, rest_most=40, hangs=False):
        document, self.panel, self.check = {**ps.CASES, **ps.SLOW}[case]
        self.name, self.watched, self.pressed, self.saved, self.released = name, [], [], {}, None
        hold, change, self.older = server.hold, None, None
        if edit:
            document, *change = before_the_edit(document)
        (hold / f"{name}.json").write_text(json.dumps([] if edit else rules))
        self.out, self.last = set(), time.monotonic()
        with playwright.sync_playwright() as p:
            try:
                chromium = p.chromium.launch()
            except playwright.Error as error:
                raise NoBrowser(str(error)[:500]) from None
            context = chromium.new_context(viewport={"width": 1800, "height": 2600}, accept_downloads=True, extra_http_headers={"X-Held-Run": name},
                                           permissions=["clipboard-read", "clipboard-write"])
            self.page = page = context.new_page()
            page.set_default_timeout(45000)
            page.on("request", lambda r: self._moved(r, True))
            page.on("requestfinished", lambda r: self._moved(r, False))
            page.on("requestfailed", lambda r: self._moved(r, False))
            page.goto(self._link(server.root, store, document, self.panel))
            try:
                page.wait_for_function(OPENED, arg=self.panel)
                if page.is_visible("#open-link-open"):
                    page.click("#open-link-open")
                    page.wait_for_selector(f".tile[data-tile-id='{self.panel}']")
            except playwright.TimeoutError:
                raise RuntimeError(f"the link was not opened; the page shows: {page.evaluate('() => document.body.innerText')[:1500]}") from None
            self.last = time.monotonic()
            if edit:
                self._rest(rest_most)
                (hold / f"{name}.json").write_text(json.dumps(rules))
                if twice:
                    assert page.evaluate(EDIT, [change[0], BETWEEN[change[1]]])
                    self._until_held(hold / f"{name}.jsonl")
                    (hold / f"{name}.json").write_text("[]")           # only the question of the first edit is held, none of the second
                    self.older = hold / f"{name}.jsonl"
                assert page.evaluate(EDIT, change), f"the filter of {change[0]} could not be set to {change[1]}"
                self.last = time.monotonic()
            self.watched = self._watch(rest_most, hangs)
            self.rest = self.watched[-1]
            if save:
                self.saved = {"export": self._export(), "copy": self._copy()}
            if press:
                self._press(rest_most)
            if hangs:
                (hold / f"{name}.released").touch()
                self.last = time.monotonic()
                self.released = self._watch(rest_most, False)[-1]
                if self.released[1]:
                    self._press(rest_most)
            chromium.close()
        log = hold / f"{name}.jsonl"
        self.requests = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        del self.page, self.out, self.check, self.unseen, self.older

    def _until_held(self, log):
        """Until the question that a rule holds has arrived at the server."""
        end = time.monotonic() + 20
        while not any(json.loads(line).get("held") and re.search(ps.COMPUTES["path"], json.loads(line)["path"]) for line in log.read_text().splitlines()):
            assert time.monotonic() < end, "no question of the first edit was held"
            self.page.wait_for_timeout(50)

    def _older_to_come(self):
        """Whether the held answer about the first of two edits is still to be given. A page that dropped its question is at rest long before."""
        lines = [json.loads(line) for line in self.older.read_text().splitlines()] if self.older else []
        return bool({r["number"] for r in lines if r.get("held")} - {r["number"] for r in lines if r["at"] != "asked"})

    def _moved(self, request, began):
        if "/api/" in request.url:
            (self.out.add if began else self.out.discard)(request)
            self.last = time.monotonic()

    @staticmethod
    def _link(root, store, document, plot):
        """The plot has a row of its own: in a narrow tile it cuts the names of its groups, and two groups then read the same.
        It is the first row, and the window is tall: a plot that is not on screen is not computed."""
        view = copy.deepcopy(document["view"])

        def tree(nodes):
            if len(nodes) == 1:
                return nodes[0]
            return {"type": "split", "direction": "horizontal", "panes": [{"percentage": 100 // len(nodes)}, {"percentage": 100 - 100 // len(nodes)}], "children": [nodes[0], tree(nodes[1:])]}
        tiles = {k: {"type": "tile", "id": k, "controlsVisible": True} for k in view["layout"]["panelConfigs"]}
        mine, others = tiles.pop(plot), list(tiles.values())
        view["layout"]["hierarchy"] = [{"type": "split", "direction": "vertical", "panes": [{"percentage": 50}, {"percentage": 50}], "children": [mine, tree(others)]} if others else mine]
        packed = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
        return f"{root}/?dataset_path={urllib.parse.quote(str(store), safe='/')}#view={packed}"

    def _rest(self, most, hangs=False):
        """Until nothing was on its way for REST_S."""
        end = time.monotonic() + most
        while time.monotonic() < end and ((self.out and not hangs) or time.monotonic() - self.last < REST_S):
            self.page.wait_for_timeout(100)

    def _look(self):
        """(when, what is wrong with the drawn numbers or '' or None for no plot, what the plot's own panel says of it)."""
        text, svg = self.page.evaluate(LOOK, self.panel)
        self.unseen = "Not on screen" in text      # also for a moment while a link opens, until the browser has told the page where the plot is
        said = sorted({line.strip() for line in text.split("\n") if SAYS.search(line)})
        return time.monotonic(), None if svg is None else self._wrong(svg), said

    def _wrong(self, svg):
        try:
            self.check(Figure(svg))
        except Exception as error:  # noqa: BLE001 - a figure that cannot be read is not the right one
            return f"{type(error).__name__}: {error}"[:600]
        return ""

    def _watch(self, most, hangs):
        """Looks until the page is at rest: nothing was on its way for REST_S, or for four times as long where an answer hangs, the plot is wrong or its
        panel still says something (an update may go on for seconds between two requests)."""
        seen, end = [], time.monotonic() + most
        while True:
            older = self._older_to_come()                  # asked before the look, so the plot is looked at once more after that answer
            seen.append(self._look())
            still = time.monotonic() - self.last
            _, wrong, said = seen[-1]
            if time.monotonic() > end or not older and (still > 4 * REST_S if hangs else not self.out and still > (4 * REST_S if wrong or said or self.unseen else REST_S)):
                if self.unseen:
                    raise RuntimeError("at rest the plot is not on screen, so the page does not compute it: the window of this test is too small")
                return seen
            self.page.wait_for_timeout(150)

    def _press(self, most):
        """Every Update the page offers, one after the other, and how the plot is at rest after each."""
        for _ in range(8):
            pressed = self.page.evaluate(UPDATE, self.panel)
            if pressed is None:
                return
            self.last = time.monotonic()
            self.pressed.append((pressed, self._watch(most, False)[-1]))

    def _menu(self):
        if not self.page.locator("[data-popover='plot-options'] .az-pop-export-btn").count():
            self.page.click(OPTIONS[self.panel])
        self.page.wait_for_selector("[data-popover='plot-options'] .az-pop-export-btn", state="attached")

    def _export(self):
        """The Export button, SVG: what is wrong with the saved numbers ('' when right), or None when nothing was saved, and what the page says."""
        self._menu()
        told = set(self._page_text())
        try:
            with self.page.expect_download(timeout=8000) as made:
                self.page.evaluate("(s) => document.querySelector(s).click()", "[data-popover='plot-options'] .az-pop-export-btn[data-format='svg'][data-how='full']")
        except playwright.TimeoutError:
            return None, sorted(set(self._page_text()) - told)
        with open(made.value.path(), encoding="utf-8") as f:
            return self._wrong(f.read()), []

    def _copy(self):
        """Copy to the clipboard: the figure the picture is made of, read at the moment it is drawn; None when nothing was copied."""
        self._menu()
        told = set(self._page_text())
        before = self.page.evaluate("async () => { await navigator.clipboard.writeText('nothing copied'); return true; }")
        assert before
        self.page.evaluate("""() => [...document.querySelectorAll("[data-popover='plot-options'] button")].find((b) => /^Copy at export size/.test(b.textContent.trim())).click()""")
        svg = self.page.evaluate(PLOT_SVG, self.panel)
        end = time.monotonic() + 8
        while time.monotonic() < end:
            kinds = self.page.evaluate("async () => (await navigator.clipboard.read()).flatMap((i) => i.types)")
            if "image/png" in kinds:
                return self._wrong(svg) or self._other_picture(), []
            self.page.wait_for_timeout(200)
        return None, sorted(set(self._page_text()) - told)

    def _other_picture(self):
        """'' when the copied picture is the plot on screen, drawn at the same size; else how far it is from it, as a part of what is drawn and not of the
        picture: most of a plot of thirty points is empty, and so is an empty picture."""
        return picture_off(*[base64.b64decode(data) for data in self.page.evaluate(COPIED, self.panel)])

    def _page_text(self):
        return [line.strip() for line in self.page.evaluate("() => document.body.innerText").split("\n") if line.strip()]


class Visits:
    """The pages of this file, each visited once, however many pytest workers share the tests (as the runs of test_export_present_state.py)."""

    def __init__(self, work):
        self.work, self.pool, self.mine, self.servers = work, ThreadPoolExecutor(AT_ONCE), {}, {}
        work.mkdir(parents=True, exist_ok=True)
        with open(work / "store.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not (work / "store.done").exists():
                ps.write_store(work / "cells.zarr")
                ps.write_store(work / "wide.zarr", wide=True)
                (work / "store.done").touch()

    def server(self, config):
        if config not in self.servers:
            self.servers[config] = Server(self.work, f"{os.getpid()}-{len(self.servers)}", config)
        return self.servers[config]

    def start(self, name, case, rules, config="", **options):
        if name not in self.mine:
            self.mine[name] = self.pool.submit(self._visit, self.server(config), name, case, rules, options)
        return self.mine[name]

    def _visit(self, server, name, case, rules, options):
        done = self.work / f"{name}.done"
        place = self._place()
        try:
            try:
                (self.work / f"{name}.claimed").touch(exist_ok=False)
            except FileExistsError:
                pass
            else:
                try:
                    result = Visit(server, self.work / ("wide.zarr" if case in ps.SLOW else "cells.zarr"), name, case, rules, **options)
                except NoBrowser as error:
                    result = error
                except Exception as error:  # noqa: BLE001 - the worker that waits for this page must hear of it
                    result = RuntimeError(f"{type(error).__name__}: {error}"[:3000])
                part = done.with_suffix(".part")
                part.write_bytes(pickle.dumps(result))
                part.rename(done)
        finally:
            place.close()
        end = time.monotonic() + 600
        while not done.exists():
            assert time.monotonic() < end, f"another worker never finished the page {name}"
            time.sleep(0.2)
        result = pickle.loads(done.read_bytes())
        if isinstance(result, NoBrowser) and os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
            pytest.skip(f"Chromium cannot start: {result}")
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

    def close(self):
        self.pool.shutdown(cancel_futures=True)
        for server in self.servers.values():
            server.close()


@pytest.fixture(scope="module")
def visit(tmp_path_factory):
    base = tmp_path_factory.getbasetemp()
    visits = Visits((base.parent if os.environ.get("PYTEST_XDIST_WORKER") else base) / "page_present_state")
    yield visits.start
    visits.close()


@pytest.fixture(scope="module", autouse=True)
def all_at_once(request, visit):
    """Every page the selected tests will ask for is opened as soon as there is a place; each test then waits for its own."""
    for item in request.session.items:
        plan = getattr(item, "callspec", None) and item.callspec.params.get("plan")
        if item.path == request.path and plan:
            visit(*plan[:3], **plan[3])


#: what every run makes; the rest is marked slow
SHORT = re.compile("^open-.*-table-late-alone$|^edit-.*-(older-last|no-answer|held)$")


def plans(*those):
    assert len({p[0] for p in those}) == len(those), "two tests of one name would share one run"
    return pytest.mark.parametrize("plan", [pytest.param(p, id=p[0], marks=[] if SHORT.search(p[0]) else [pytest.mark.slow]) for p in those])


def silent_for(watched):
    """The longest time, in seconds, that the plot showed wrong numbers while its panel said nothing, and what was wrong."""
    longest, why, since = 0.0, "", None
    for when, wrong, said in watched:
        if wrong and not said:
            since = when if since is None else since
            if when - since >= longest:
                longest, why = when - since, wrong
        else:
            since = None
    return longest, why


def not_silent(watched, what):
    seconds, why = silent_for(watched)
    assert seconds < SILENT_S, f"{what}: for {seconds:.1f} s the plot showed numbers that are not the present ones, and its panel said nothing: {why}"


EDITS = {"fast": FAST, "late": EDIT_LATE, "check-late": CHECK_LATE, "older-last": OLDER_LAST}
#: the table itself late, and nothing else: only when a link is opened, for an edit finds the table there
OPENING = {"fast": FAST, "late": LATE, "first-answer-late": FIRST_LATE, "check-late": CHECK_LATE, "columns-late-alone": ps.COLUMNS_LATE, "table-late-alone": ps.ROWS_LATE}
EDITABLE = [case for case in ps.CASES if before_the_edit(ps.CASES[case][0])]
#: one of each kind of plot that reads a table, directly or through a grouping or a score
KINDS = ["count-bar", "count-density2d", "venn", "venn-of-a-group", "upset", "cell-grouping", "cell-mask", "chain-gene-table-score-table-mask", "gene-group-stat", "gene-table-stat",
         "cellgene-heatmap", "cellgene-dots", "chain-two-tables-count"]
#: every change counts as too dear to follow at once, as on a large dataset
HELD = "limits:\n  live_update_s: 0\n"


def opened(*orders):
    """The links that are opened in these orders: every case, or one of each kind; none where there is nothing to hold."""
    out = []
    for order in orders:
        for case in KINDS if order in ("first-answer-late", "check-late") else ps.CASES:
            rules = ps.rules_for(case, OPENING[order])
            if (rules or order == "fast") and not (order == "first-answer-late" and case in ps.NO_QUESTION) and not (case.startswith("count-heatmap-near") and order != "late"):
                out.append((f"open-{case}-{order}", case, rules, {}))
    return out


@plans(*opened(*OPENING))
def test_a_link_opens_with_the_numbers_of_the_store(visit, plan):
    page = visit(*plan[:3], **plan[3]).result()
    assert page.rest[1] == "", f"at rest the plot is wrong, and its panel says {page.rest[2]}: {page.rest[1]}"
    assert not page.rest[2], f"the plot is right and its panel still says {page.rest[2]}"
    not_silent(page.watched, "after the link was opened")
    ps.was_held(page.requests, plan[2])


@plans(*[(f"edit-{case}-{order}", case, rules, {"edit": True, "twice": order == "older-last"}) for order, rules in EDITS.items()
         for case in (EDITABLE if order == "fast" else KINDS) if order == "fast" or case not in ps.NO_QUESTION])
def test_a_plot_follows_an_edit_of_the_table(visit, plan):
    page = visit(*plan[:3], **plan[3]).result()
    assert page.rest[1] == "", f"at rest after the edit the plot is wrong, and its panel says {page.rest[2]}: {page.rest[1]}"
    assert not page.rest[2], f"the plot is right and its panel still says {page.rest[2]}"
    not_silent(page.watched, "after the edit")
    ps.was_held(page.requests, plan[2])
    if plan[3]["twice"]:
        assert ps.overtaken(page.requests), "no answer came after a later one, so the test shows nothing"


#: opening a link may ask no check of the cost, so there the check or, where there is none, the question itself is held
MISSING = {("open", "no-answer"): NO_ANSWER, ("open", "no-check"): [{**ps.ANY, "hang": True}], ("edit", "no-answer"): NO_ANSWER, ("edit", "no-check"): NO_CHECK}
#: a mask by a table is made in the browser: there is no question to hold
ASKED = [case for case in KINDS if case != "cell-mask"]


@plans(*[(f"{how}-{case}-{order}", case, rules, {"edit": how == "edit", "hangs": True, "save": True}) for (how, order), rules in MISSING.items() for case in ASKED],
       ("open-count-density2d-points-only-no-points", "count-density2d-points-only", NO_POINTS, {"hangs": True, "save": True}))
def test_an_answer_that_never_comes_is_said_and_nothing_old_is_saved(visit, plan):
    page = visit(*plan[:3], **plan[3]).result()
    ps.was_held(page.requests, plan[2])
    not_silent(page.watched, "while an answer is missing")
    nothing_old_was_saved(page)
    _, wrong, said = page.released
    assert wrong is not None, f"the answer came in the end, and there is no plot; its panel says {said}"
    assert bool(wrong) == bool(said), f"the answer came in the end; what is wrong with the plot: {wrong or 'nothing'}; its panel says {said}"
    if wrong:
        assert page.pressed, f"the plot is wrong, its panel says {said}, and there is no Update to press"
        pressed, (_, still, says) = page.pressed[0]
        assert pressed.startswith(page.panel + ":"), f"the plot's own panel has no Update, only {pressed}"
        assert still == "", f"one press of Update in the plot's own panel does not make it right: {still}"
        assert not says, f"after Update the plot is right and its panel still says {says}"


@plans(*[(f"{how}-{case}-held", case, FAST, {"edit": how == "edit", "config": HELD, "press": True, "save": True}) for how in ("open", "edit") for case in KINDS],
       *[(f"{how}-count-bar-slow-default-limit", "count-bar-slow", FAST, {"edit": how == "edit", "press": True, "save": True}) for how in ("open", "edit")])
def test_a_change_that_waits_for_update_is_said_in_the_plots_own_panel(visit, plan):
    page = visit(*plan[:3], **plan[3]).result()
    not_silent(page.watched, "while a change waits for Update")
    nothing_old_was_saved(page)
    right_after_update(page, page.rest)


def right_after_update(page, before):
    """Every press of Update leaves a plot that is right or says that it is not, and after the last one it is right."""
    for pressed, (_, wrong, said) in page.pressed:
        assert not wrong or said, f"after {pressed} the plot is wrong and its panel says nothing: {wrong}"
    last = page.pressed[-1][1] if page.pressed else before
    assert last[1] == "", f"nothing is left to press ({[p for p, _ in page.pressed]}) and the plot is wrong, its panel says {last[2]}: {last[1]}"
    assert not last[2], f"the plot is right and its panel still says {last[2]}"


def nothing_old_was_saved(page):
    for way, (wrong, told) in page.saved.items():
        assert wrong in ("", None), f"{way}: a figure was saved with numbers that are not the present ones: {wrong}"
        if wrong is None and page.rest[1]:
            assert told, f"{way}: nothing was saved, and the user was not told why"
        assert wrong is not None or page.rest[1] != "" or page.rest[2], f"{way}: the plot is right, and nothing was saved; the page says {told}"


def cells_in(packed):
    return sum(bin(byte).count("1") for byte in base64.b64decode(packed["data"])) if packed.get("encoding") == "bitset-base64" else None


@plans(*[p for p in opened("fast", "late") if before_the_edit(ps.CASES[p[1]][0])])
def test_opening_a_link_never_counts_a_table_that_is_not_read(visit, plan):
    """Every table here keeps some of its rows, so a question about none of them was asked before the table had its rows."""
    asked = [json.loads(r["body"]) for r in visit(*plan[:3], **plan[3]).result().requests if r["at"] == "asked" and re.search(ps.COMPUTES["path"], r["path"])]
    empty = [{k: v for k, v in body.items() if k != "sets"} for body in asked if any(cells_in(s) == 0 for s in (body.get("sets") or {}).values())]
    assert not empty, f"{len(empty)} of {len(asked)} questions were about an empty table; the first: {json.dumps(empty[0])[:400]}"

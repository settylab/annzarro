"""S2: the collectors on tiny fixtures, each run as an inner pytest session so the real plugin hooks are exercised.

Browser: coverage is attributed to the right test across ``goto``, ``reload`` and ``close``. Server: two tests that
share one module-scoped subprocess get separate contexts. In-process and Node: records from synthetic and tiny real
runs. Off: with no switch set the plugin changes nothing.
"""
import json
import os
import subprocess
import sys
import textwrap

import pytest

from annzarro.tests.layers import cov_format, cov_python

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def _write(root, files):
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(text).lstrip("\n"))


def _inner(root, args, env=None, timeout=240, ok=(0,)):
    full = dict(os.environ, PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""), PYTEST_ADDOPTS="")
    full.pop("PYTEST_XDIST_WORKER", None)
    for k in [k for k in full if k.startswith("ANNZARRO_COV_") or k.startswith("COVERAGE_")]:
        del full[k]
    full.update(env or {})
    proc = subprocess.run([sys.executable, "-m", "pytest", "-p", "annzarro.tests.layers.cov_plugin",
                           "-p", "no:cacheprovider", "-q", "--rootdir", str(root), "-c", os.devnull] + args,
                          cwd=str(root), env=full, capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    assert proc.returncode in ok, proc.stdout[-3000:] + proc.stderr[-2000:]
    return proc


def _records(out):
    return {r["test"].split("::", 1)[1]: r for r in cov_format.load_records(str(out)) if "::" in r["test"]}


def _lines(rec, which, path):
    return cov_format.to_sets(rec, which).get(path, set())


# ---------------------------------------------------------------- browser

BROWSER_FILES = {
    "static/js/one.js": """
        function a() {
          return 1;
        }
        function unused() {
          return 2;
        }
        window.ranOne = a();
        """,
    "static/js/two.js": """
        function b() {
          return 1;
        }
        function unusedTwo() {
          return 2;
        }
        window.ranTwo = b();
        """,
    "static/js/click.js": """
        document.getElementById('b').addEventListener('click', function () {
          window.clicked = 1;
        });
        """,
    "p1.html": '<html><body><script src="/static/js/one.js"></script></body></html>',
    "p2.html": '<html><body><script src="/static/js/two.js"></script></body></html>',
    "p3.html": '<html><body><button id="b">x</button><script src="/static/js/click.js"></script></body></html>',
    "test_pages.py": """
        import functools
        import http.server
        import threading

        import pytest
        from playwright.sync_api import sync_playwright

        ROOT = __import__("os").getcwd()


        @pytest.fixture(scope="module")
        def base():
            handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
            handler.log_message = lambda *a, **k: None
            httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            yield "http://127.0.0.1:%d" % httpd.server_address[1]
            httpd.shutdown()


        def test_two_documents(base):
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page()
                page.goto(base + "/p1.html")
                page.wait_for_function("window.ranOne === 1")
                page.goto(base + "/p2.html")
                page.wait_for_function("window.ranTwo === 1")
                browser.close()


        def test_second_page_only(base):
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page()
                page.goto(base + "/p2.html")
                page.wait_for_function("window.ranTwo === 1")


        def test_click_then_reload(base):
            with sync_playwright() as p:
                browser = p.chromium.launch()
                context = browser.new_context()
                page = context.new_page()
                page.goto(base + "/p3.html")
                page.click("#b")
                page.wait_for_function("window.clicked === 1")
                page.reload()
                page.wait_for_selector("#b")
                context.close()
                browser.close()


        def test_no_browser_at_all():
            pass
        """,
}


@pytest.fixture(scope="module")
def browser_run(tmp_path_factory):
    pytest.importorskip("playwright.sync_api")
    root = tmp_path_factory.mktemp("cov_browser")
    _write(root, BROWSER_FILES)
    out = root / "out"
    _inner(root, ["test_pages.py"], {"ANNZARRO_COV_OUT": str(out), "ANNZARRO_COV_JS": "1",
                                     "ANNZARRO_COV_REPO": str(root)})
    return _records(out)


def test_browser_coverage_survives_a_goto_to_another_document(browser_run):
    rec = browser_run["test_two_documents"]
    assert _lines(rec, "js", "static/js/one.js") == {1, 2, 3, 7}        # the first document, gone after goto
    assert _lines(rec, "js", "static/js/two.js") == {1, 2, 3, 7}        # unused() and unusedTwo() stay holes


def test_a_test_gets_only_its_own_scripts(browser_run):
    rec = browser_run["test_second_page_only"]
    assert _lines(rec, "js", "static/js/two.js") == {1, 2, 3, 7}
    assert "static/js/one.js" not in rec["js"]


def test_a_handler_run_before_a_reload_is_not_lost(browser_run):
    rec = browser_run["test_click_then_reload"]
    assert _lines(rec, "js", "static/js/click.js") == {1, 2, 3}         # line 2 ran once, in the document reload replaced


def test_a_browser_test_records_its_outcome(browser_run):
    assert {r["outcome"] for r in browser_run.values()} == {"passed"}


def test_a_test_that_opens_no_page_has_an_empty_record(browser_run):
    rec = browser_run["test_no_browser_at_all"]
    assert rec["js"] == {} and rec["kind"] in ("python", "browser")


def test_throttle_is_applied_without_coverage_and_off_by_default(tmp_path):
    pytest.importorskip("playwright.sync_api")
    _write(tmp_path, {"test_calls.py": """
        from playwright.sync_api import CDPSession, sync_playwright
        calls = []
        orig = CDPSession.send


        def send(self, method, params=None):
            calls.append((method, params))
            return orig(self, method, params)


        CDPSession.send = send


        def test_calls(request):
            with sync_playwright() as p:
                browser = p.chromium.launch()
                browser.new_page().goto("about:blank")
                browser.close()
            rate = request.config.getoption("--cpu-throttle")
            throttled = [c for c in calls if c[0] == "Emulation.setCPUThrottlingRate"]
            assert not [c for c in calls if c[0].startswith("Profiler")]
            assert throttled == ([("Emulation.setCPUThrottlingRate", {"rate": rate})] if rate > 1 else [])
        """})
    _inner(tmp_path, ["test_calls.py"], {})
    _inner(tmp_path, ["test_calls.py", "--cpu-throttle", "4"], {})


# ---------------------------------------------------------------- navigations the page makes itself, popups

NAV_FILES = {
    "static/js/one.js": """
        function a() {
          return 1;
        }
        window.ranOne = a();
        document.getElementById('go').addEventListener('click', function () {
          location.href = '/p2.html';
        });
        document.getElementById('pop').addEventListener('click', function () {
          window.open('/p2.html');
        });
        """,
    "static/js/two.js": BROWSER_FILES["static/js/two.js"],
    "p1.html": '<html><body><a id="go" href="#">go</a><a id="hash" href="#x">h</a><button id="pop">p</button>'
               '<script src="/static/js/one.js"></script></body></html>',
    "p2.html": BROWSER_FILES["p2.html"],
    "test_nav.py": textwrap.dedent(BROWSER_FILES["test_pages.py"].split("def test_two_documents")[0]) + """
def open_p1(p, base):
    browser = p.chromium.launch()
    page = browser.new_page()
    page.goto(base + "/p1.html")
    page.wait_for_function("window.ranOne === 1")
    return browser, page


def test_goto_only(base):
    with sync_playwright() as p:
        browser, page = open_p1(p, base)
        page.goto(base + "/p2.html")
        page.wait_for_function("window.ranTwo === 1")
        page.go_back()
        page.wait_for_function("window.ranOne === 1")
        page.reload()


def test_a_hash_link_is_not_a_document_change(base):
    with sync_playwright() as p:
        browser, page = open_p1(p, base)
        page.click("#hash")
        page.wait_for_function("location.hash === '#x'")


def test_the_app_navigates_itself(base):
    with sync_playwright() as p:
        browser, page = open_p1(p, base)
        page.click("#go")
        page.wait_for_function("window.ranTwo === 1")


def test_the_app_reloads_itself(base):
    with sync_playwright() as p:
        browser, page = open_p1(p, base)
        page.evaluate("window.mark = 1")
        page.evaluate("setTimeout(() => location.reload(), 0)")
        page.wait_for_function("window.mark === undefined && window.ranOne === 1")


def test_a_second_page_does_not_wipe_the_first_ones_counts(base):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context()           # one context, one site: the pages can share a renderer
        page = context.new_page()
        page.goto(base + "/p1.html")
        page.wait_for_function("window.ranOne === 1")
        other = context.new_page()
        other.goto(base + "/p2.html")
        other.wait_for_function("window.ranTwo === 1")


def test_a_popup_is_tracked(base):
    with sync_playwright() as p:
        browser, page = open_p1(p, base)
        with page.expect_popup() as pop:
            page.click("#pop")
        pop.value.wait_for_function("window.ranTwo === 1")
""",
}


@pytest.fixture(scope="module")
def nav_run(tmp_path_factory):
    pytest.importorskip("playwright.sync_api")
    root = tmp_path_factory.mktemp("cov_nav")
    _write(root, NAV_FILES)
    out = root / "out"
    _inner(root, ["test_nav.py"], {"ANNZARRO_COV_OUT": str(out), "ANNZARRO_COV_JS": "1", "ANNZARRO_COV_REPO": str(root)})
    return _records(out)


def test_hooked_navigations_and_hash_links_leave_the_test_complete(nav_run):
    assert "incomplete" not in nav_run["test_goto_only"]
    assert "incomplete" not in nav_run["test_a_hash_link_is_not_a_document_change"]


def test_a_navigation_the_app_makes_itself_marks_the_test_incomplete(nav_run):
    assert nav_run["test_the_app_navigates_itself"]["incomplete"] == ["navigation"]
    assert nav_run["test_the_app_reloads_itself"]["incomplete"] == ["navigation"]
    assert _lines(nav_run["test_the_app_navigates_itself"], "js", "static/js/two.js") == {1, 2, 3, 7}    # the new document is kept


def test_a_second_page_keeps_what_the_first_ran_before_it_opened(nav_run):
    rec = nav_run["test_a_second_page_does_not_wipe_the_first_ones_counts"]
    assert _lines(rec, "js", "static/js/one.js") >= {1, 2, 3, 4}
    assert _lines(rec, "js", "static/js/two.js") == {1, 2, 3, 7}
    assert "incomplete" not in rec


def test_a_popup_marks_the_test_incomplete_and_the_opener_is_still_recorded(nav_run):
    rec = nav_run["test_a_popup_is_tracked"]
    assert "popup" in rec["incomplete"]
    assert _lines(rec, "js", "static/js/one.js") >= {1, 2, 3, 4}


# ---------------------------------------------------------------- server

SERVER_FILES = {
    "annzarro/served.py": """
        STARTED = True


        def fa():
            return "a"


        def fb():
            return "b"
        """,
    "srv.py": """
        import importlib.util, os, sys
        spec = importlib.util.spec_from_file_location("served", os.path.join(os.path.dirname(os.path.abspath(__file__)), "annzarro", "served.py"))
        served = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(served)
        print("ready", flush=True)
        for line in sys.stdin:
            getattr(served, "f" + line.strip())()
            print("ok", flush=True)
        """,
    "test_srv.py": """
        import os
        import subprocess
        import sys

        import pytest


        def start():
            p = subprocess.Popen([sys.executable, "srv.py"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                 env=os.environ.copy())
            assert p.stdout.readline().strip() == "ready"
            return p


        def call(p, what):
            p.stdin.write(what + "\\n")
            p.stdin.flush()
            assert p.stdout.readline().strip() == "ok"


        @pytest.fixture(scope="module")
        def server():
            p = start()
            yield p
            p.terminate()
            p.wait(30)


        def test_a(server):
            call(server, "a")


        def test_b(server):
            call(server, "b")


        def test_own_server(server):
            p = start()
            call(p, "b")
            p.terminate()
            p.wait(30)


        def test_no_server_use(server):
            pass
        """,
}


@pytest.fixture(scope="module")
def server_run(tmp_path_factory):
    root = tmp_path_factory.mktemp("cov_server")
    _write(root, SERVER_FILES)
    out = root / "out"
    _inner(root, ["test_srv.py"], {"ANNZARRO_COV_OUT": str(out), "ANNZARRO_COV_PY": "1",
                                   "ANNZARRO_COV_REPO": str(root)})
    return _records(out)


SERVED = "annzarro/served.py"
STARTUP, FA, FB = {1}, {5}, {9}      # module body, fa's return, fb's return (def lines are start-up)


def test_two_tests_of_one_module_server_get_separate_contexts(server_run):
    a, b = _lines(server_run["test_a"], "py", SERVED), _lines(server_run["test_b"], "py", SERVED)
    assert FA <= a and not FB & a
    assert FB <= b and not FA & b


def test_the_start_up_lines_belong_to_every_test_that_ran_with_the_server(server_run):
    for name in ("test_a", "test_b", "test_no_server_use"):
        assert STARTUP <= _lines(server_run[name], "py", SERVED), name
    assert not (FA | FB) & _lines(server_run["test_no_server_use"], "py", SERVED)


def test_a_server_a_test_starts_itself_is_attributed_to_that_test(server_run):
    own = _lines(server_run["test_own_server"], "py", SERVED)
    assert FB <= own and STARTUP <= own and not FA & own


# ---------------------------------------------------------------- in-process Python and Node

def test_in_process_contexts_are_merged_by_stripping_the_phase(tmp_path):
    from coverage import Coverage
    src = tmp_path / "annzarro"
    (src / "tests").mkdir(parents=True)
    mod = src / "m.py"
    mod.write_text("def f():\n    return 1\n\n\ndef g():\n    return 2\n")
    (src / "tests" / "helper.py").write_text("x = 1\n")
    cov = Coverage(data_file=str(tmp_path / ".coverage"), config_file=False, source=[str(src)])
    cov.start()
    ns = {}
    exec(compile(mod.read_text(), str(mod), "exec"), ns)
    cov.switch_context("t.py::one|setup")
    cov.switch_context("t.py::one|run")
    ns["f"]()
    cov.switch_context("t.py::one|teardown")
    cov.switch_context("t.py::two|run")
    ns["g"]()
    cov.switch_context("t.py::idle|run")
    cov.stop()
    cov.save()
    out = str(tmp_path / "out")
    assert cov_python.harvest(str(tmp_path / ".coverage"), out, str(tmp_path), known=["t.py::idle"]) == 3
    got = {r["test"]: cov_format.to_sets(r, "py") for r in cov_format.load_records(out)}
    assert sorted(got) == ["t.py::idle", "t.py::one", "t.py::two"]
    assert got["t.py::idle"] == {}
    assert got["t.py::one"] == {"annzarro/m.py": {1, 2, 5}}         # f's body plus the import-time def lines
    assert got["t.py::two"] == {"annzarro/m.py": {1, 5, 6}}
    assert not any("helper" in p for r in got.values() for p in r)


def test_node_suites_get_one_record_each_with_the_lines_they_ran(tmp_path):
    from annzarro.tests.layers import cov_node
    _write(tmp_path, {
        "static/js/m.js": """
            export function used() {
              return 1;
            }
            export function unused() {
              return 2;
            }
            """,
        "annzarro/tests/js/a.test.mjs": """
            import { test } from 'node:test';
            import { used } from '../../../static/js/m.js';
            test('a', () => { used(); });
            """,
        "annzarro/tests/js/b.test.mjs": """
            import { test } from 'node:test';
            import { unused } from '../../../static/js/m.js';
            test('b', () => { unused(); });
            """,
    })
    out = str(tmp_path / "out")
    codes = cov_node.run_suites([str(tmp_path / "annzarro/tests/js/a.test.mjs"),
                                 str(tmp_path / "annzarro/tests/js/b.test.mjs")], out, str(tmp_path), concurrency=2)
    assert set(codes.values()) == {0}
    recs = {r["test"]: r for r in cov_format.load_records(out)}
    assert sorted(recs) == ["annzarro/tests/js/a.test.mjs", "annzarro/tests/js/b.test.mjs"]
    assert recs["annzarro/tests/js/a.test.mjs"]["kind"] == "node-suite"
    a = cov_format.to_sets(recs["annzarro/tests/js/a.test.mjs"], "js")["static/js/m.js"]
    b = cov_format.to_sets(recs["annzarro/tests/js/b.test.mjs"], "js")["static/js/m.js"]
    assert {2, 3} <= a and not {5, 6} & a       # used()'s body, not unused()'s
    assert {5, 6} <= b and not {2, 3} & b


def test_a_failed_node_suite_is_named_with_what_it_said_and_still_has_its_record(tmp_path, capsys, monkeypatch):
    """CI printed "368 suites, 1 failed" and nothing else (2026-12-02): the failing suite and its error are now in the output."""
    from annzarro.tests.layers import cov_cli, cov_node
    _write(tmp_path, {
        "static/js/m.js": "export const x = 1;\n",
        "annzarro/tests/js/good.test.mjs": """
            import { test } from 'node:test';
            import { x } from '../../../static/js/m.js';
            test('good', () => { if (x !== 1) throw new Error('no'); });
            """,
        "annzarro/tests/js/bad.test.mjs": """
            import { test } from 'node:test';
            import assert from 'node:assert/strict';
            test('it breaks', () => { assert.equal(1, 2, 'a message that says why'); });
            """,
    })
    out = str(tmp_path / "out")
    reports = {}
    suites = [str(tmp_path / "annzarro/tests/js/good.test.mjs"), str(tmp_path / "annzarro/tests/js/bad.test.mjs")]
    codes = cov_node.run_suites(suites, out, str(tmp_path), concurrency=2, reports=reports)
    assert codes[suites[0]] == 0 and codes[suites[1]] != 0
    assert list(reports) == [suites[1]] and "a message that says why" in reports[suites[1]]
    assert sorted(r["test"] for r in cov_format.load_records(out)) == ["annzarro/tests/js/bad.test.mjs", "annzarro/tests/js/good.test.mjs"]
    monkeypatch.setenv("ANNZARRO_COV_REPO", str(tmp_path))
    capsys.readouterr()
    assert cov_cli.main(["node", str(tmp_path / "out2")] + suites) == 1      # the command line prints the same report
    text = capsys.readouterr().out
    assert "FAILED " in text and "bad.test.mjs (exit" in text and "a message that says why" in text
    assert "2 suites, 1 failed: bad.test.mjs" in text


# ---------------------------------------------------------------- outcomes

def test_outcome_mode_gives_every_test_a_record_with_its_outcome(tmp_path):
    _write(tmp_path, {"test_o.py": """
        import pytest


        @pytest.fixture
        def broken():
            raise RuntimeError("setup")


        @pytest.fixture
        def bad_teardown():
            yield
            raise RuntimeError("teardown")


        def test_pass():
            pass


        def test_fail():
            assert 0


        @pytest.mark.skip(reason="r")
        def test_skip():
            pass


        @pytest.mark.xfail
        def test_xfail():
            assert 0


        def test_setup_error(broken):
            pass


        def test_teardown_error(bad_teardown):
            pass


        @pytest.mark.parametrize("x", [1, 2])
        def test_param(x):
            assert x == 1
        """})
    out = tmp_path / "out"
    _inner(tmp_path, ["test_o.py"], {"ANNZARRO_COV_OUT": str(out), "ANNZARRO_COV_OUTCOMES": "1"}, ok=(1,))
    got = {k: v["outcome"] for k, v in _records(out).items()}
    assert got == {"test_pass": "passed", "test_fail": "failed", "test_skip": "skipped", "test_xfail": "skipped",
                   "test_setup_error": "failed", "test_teardown_error": "failed", "test_param[1]": "passed",
                   "test_param[2]": "failed"}


def test_outcomes_are_not_written_when_nothing_is_switched_on(tmp_path):
    _write(tmp_path, {"test_p.py": "def test_a():\n    pass\n"})
    out = tmp_path / "out"
    _inner(tmp_path, ["test_p.py"], {"ANNZARRO_COV_OUT": str(out)})
    assert not out.exists()


def test_the_in_process_command_carries_the_plugin_coverage_and_the_callers_arguments():
    cmd = cov_python.command("OUT", ["--", "annzarro/tests/core", "-n", "3"])
    assert cmd[1:3] == ["-m", "pytest"] and "annzarro.tests.layers.cov_plugin" in cmd
    assert "--cov=annzarro" in cmd and "--cov-context=test" in cmd and "--cov-report=" in cmd
    assert cmd[-3:] == ["annzarro/tests/core", "-n", "3"] and "--" not in cmd


# ---------------------------------------------------------------- off

def test_with_the_switches_off_the_plugin_changes_nothing(tmp_path):
    pytest.importorskip("playwright.sync_api")
    out = tmp_path / "out"
    _write(tmp_path, {"test_off.py": """
        import os
        from playwright.sync_api import Browser, BrowserContext, Page, Playwright


        def test_nothing_is_patched():
            assert Page.goto.__qualname__ == "Page.goto"
            assert Page.reload.__qualname__ == "Page.reload"
            assert Browser.new_page.__qualname__ == "Browser.new_page"
            assert BrowserContext.close.__qualname__ == "BrowserContext.close"
            assert Playwright.stop.__qualname__ == "Playwright.stop"
            assert not any(k.startswith(("COVERAGE_", "ANNZARRO_COV_DIR")) for k in os.environ)
        """})
    _inner(tmp_path, ["test_off.py"], {"ANNZARRO_COV_OUT": str(out)})          # OUT alone switches nothing on
    assert not out.exists()
    _inner(tmp_path, ["test_off.py"], {})
    assert not out.exists()

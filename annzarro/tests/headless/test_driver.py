"""The calls of headless/driver.py against a stand-in page: what is sent, and how the page's answers become errors."""
import json

import pytest

from annzarro.headless import browsers, cdp, driver as D
from annzarro.headless.errors import ExportError, ExportTimeout, NoBrowserError


class Page:
    def __init__(self, answers):
        self.answers, self.sent = answers, []

    def evaluate(self, expression, timeout=60, **kwargs):
        self.sent.append((expression, timeout))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def page_errors(self):
        return ["Error: x"]


def make(answers, timeout=10):
    d = D.Driver(browsers.BrowserInfo("/x/chrome", "installed", "Chrome"), "http://127.0.0.1:1", "tok", timeout=timeout)
    d.page = Page(answers)
    d.product = "Chrome/131.0.1.2"
    return d


def sent_args(d, index=0):
    expression = d.page.sent[index][0]
    return json.loads("[" + expression[expression.index("(") + 1:expression.rindex(")")] + "]")


def test_open_sends_the_document_the_dataset_the_switches_and_the_browser_and_reads_the_answer():
    d = make([{"status": "success", "webgl": {"ok": True, "renderer": "SwiftShader"}, "store": None}])
    result = d.open_set({"name": "S", "view": {}}, "/data/s.zarr", allow_other_store=True, yes=True)
    assert (result.status, result.webgl["renderer"]) == ("success", "SwiftShader")
    document, options = sent_args(d)
    assert document == {"name": "S", "view": {}}
    assert options == {"dataset": "/data/s.zarr", "allowOtherStore": True, "answerYes": True,
                       "browser": "Chrome/131.0.1.2", "staged": False, "timeoutMs": 10000}
    assert d.page.sent[0][0].startswith("window.annzarroHeadless.open(")
    assert d.page.sent[0][1] == 40, "the call outlasts the page's own deadline, so the page speaks first"


def test_open_that_timed_out_in_the_page_names_what_it_was_waiting_for():
    d = make([{"status": "timeout", "message": "", "waiting": [{"panel": "cell-plot-1", "why": "not drawn yet"},
                                                              {"panel": None, "why": "2 loads in flight"}]}])
    with pytest.raises(ExportTimeout, match=r"within 10 s \(cell-plot-1: not drawn yet; the page: 2 loads in flight\)"):
        d.open_set({}, "/d")


def test_open_with_no_answer_is_an_error_status_not_a_crash():
    assert make([None]).open_set({}, "/d").status == "error"


def test_settle_returns_the_panels_states_and_sends_the_ids_and_a_deadline():
    panels = {"a-1": {"state": "ready", "message": ""}, "b-1": {"state": "question", "message": "Load all?"}}
    d = make([{"ok": True, "panels": panels, "waiting": [], "questions": []}])
    assert d.settle(["a-1", "b-1"]) == panels
    ids, options = sent_args(d)
    assert ids == ["a-1", "b-1"] and options == {"timeoutMs": 10000}


def test_settle_past_the_pages_deadline_is_a_timeout_that_says_who_waits():
    d = make([{"ok": False, "waiting": [{"panel": "gene-plot-1", "why": "its automatic size or opacity is pending"}]}])
    with pytest.raises(ExportTimeout, match="gene-plot-1: its automatic size or opacity is pending"):
        d.settle(["gene-plot-1"])


def test_a_call_the_watchdog_ended_is_a_timeout_and_a_closed_browser_is_a_browser_error():
    with pytest.raises(ExportTimeout, match="did not answer within 40 s"):
        make([cdp.CdpTimeout("x")]).settle(["a"])
    with pytest.raises(NoBrowserError, match="closed unexpectedly"):
        make([cdp.CdpClosed("x")]).settle(["a"])


def test_a_script_error_in_the_page_is_an_export_error_with_its_text():
    with pytest.raises(ExportError, match="The page failed: TypeError: nope"):
        make([cdp.CdpError("TypeError: nope")]).reopen("a-1")


def test_reopen_and_export_send_their_arguments():
    d = make([{"status": "success"}, {"png": "data:image/png;base64,AA=="}, {"refused": "too big"}])
    d.reopen("cell-plot-3")
    assert sent_args(d) == ["cell-plot-3"]
    assert d.export("cell-plot-3", ["png"], {"width": 800, "transparent": True}) == {"png": "data:image/png;base64,AA=="}
    assert sent_args(d, 1) == ["cell-plot-3", {"formats": ["png"], "width": 800, "transparent": True}]
    assert d.export("x-1", ["svg"], {}) == {"refused": "too big"}


def test_reopen_of_a_panel_that_is_not_closed_is_an_error_with_the_pages_text():
    with pytest.raises(ExportError, match="is not a closed panel"):
        make([{"status": "error", "message": "Panel a-1 is not a closed panel."}]).reopen("a-1")


def test_page_errors_are_passed_on():
    assert make([]).page_errors() == ["Error: x"]


def test_image_bytes_decode_a_data_url_and_encode_svg_text():
    assert D.image_bytes("data:image/png;base64,AAEC", "png") == b"\x00\x01\x02"
    assert D.image_bytes("<svg/>", "svg") == b"<svg/>"


def test_open_staged_is_sent_and_the_plots_come_back():
    d = make([{"status": "success", "webgl": {"ok": True}, "plots": [{"id": "cell-plot-1", "open": True, "uses": ["cell-table-1"]}]}])
    result = d.open_set({}, "/d", staged=True)
    assert sent_args(d)[1]["staged"] is True and result.plots[0]["uses"] == ["cell-table-1"]


def test_stage_unstage_and_clear_cache_send_their_calls():
    d = make([{"status": "success"}, {"status": "success", "waiting": []}, {"before": 5, "after": 0}])
    assert d.stage("cell-plot-1") == {"status": "success"}
    d.unstage("cell-plot-1")
    assert d.clear_cache() == {"before": 5, "after": 0}
    assert [e[0].split("(")[0] for e in d.page.sent] == ["window.annzarroHeadless.stage", "window.annzarroHeadless.unstage",
                                                          "window.annzarroHeadless.clearCache"]
    assert sent_args(d, 1) == ["cell-plot-1", {"timeoutMs": 10000}]


def test_a_page_that_does_not_go_quiet_after_a_close_is_a_timeout_that_says_why():
    d = make([{"status": "timeout", "waiting": [{"panel": None, "why": "1 load in flight"}]}])
    with pytest.raises(ExportTimeout, match="after cell-plot-1 was closed .the page: 1 load in flight"):
        d.unstage("cell-plot-1")


# --- run: the page's loop, and its two calls back into this process ---------------

class Client:
    """The events a running page would raise: its calls to the driver, queued for the thread that serves them."""

    def __init__(self, calls):
        self.queue = [{"name": "__azCall", "payload": json.dumps(c)} for c in calls]

    def take_event(self, method, timeout, session=None):
        assert method == "Runtime.bindingCalled"
        return self.queue.pop(0) if self.queue else None


class RunPage:
    session = "s1"

    def __init__(self, calls, answer):
        self.client, self.answer, self.sent, self.added = Client(calls), answer, [], []

    def call(self, method, params=None, **kwargs):
        self.added.append((method, params))
        return {}

    def evaluate(self, expression, timeout=60, **kwargs):
        self.sent.append(expression)
        if expression.startswith("window.annzarroHeadless.run("):
            # the page does not answer until its calls were served, as the real one waits on each reply
            for _ in range(200):
                if not self.client.queue and len([e for e in self.sent if "__azReply" in e]) >= self.expected:
                    break
                import time
                time.sleep(0.01)
            return self.answer
        return None


def replies(d):
    return [e for e in d.page.sent if e.startswith("window.__azReply(")]


def make_run(calls, answer):
    d = make([])
    d.page = RunPage(calls, answer)
    d.page.expected = len(calls)
    d.set_window = lambda w, h: d.windows.append((w, h))
    d.windows = []
    return d


def test_run_sends_the_ids_formats_overrides_and_the_deadline_and_serves_the_pages_calls():
    record = {"panel": "a-1", "ok": True, "images": {"png": "data:image/png;base64,AA=="}}
    d = make_run([{"id": 1, "kind": "resize", "args": [900, 600]}, {"id": 2, "kind": "progress", "args": [record]}],
                 {"status": "success", "panels": [{"panel": "a-1", "ok": True}]})
    got = []
    result = d.run(["a-1"], ["png"], {"width": 900}, progress=lambda r: got.append(r))
    assert result.panels == [{"panel": "a-1", "ok": True}] and got == [record] and d.windows == [(900, 600)]
    expression = next(e for e in d.page.sent if e.startswith("window.annzarroHeadless.run("))
    options = json.loads(expression[len("window.annzarroHeadless.run(null, "):expression.index(", (() =>")])
    assert options == {"ids": ["a-1"], "formats": ["png"], "timeoutMs": 10000, "width": 900}
    assert d.page.added == [("Runtime.addBinding", {"name": "__azCall"})]
    assert replies(d) == ["window.__azReply(1, true)", "window.__azReply(2, true)"], "every call is answered, so the page goes on"


def test_a_progress_that_answers_false_tells_the_page_to_stop_and_an_error_in_it_is_raised_after_the_run():
    d = make_run([{"id": 1, "kind": "progress", "args": [{"panel": "a-1"}]}], {"status": "success", "panels": []})
    d.run(["a-1", "b-1"], ["png"], {}, progress=lambda r: False)
    assert replies(d) == ["window.__azReply(1, false)"]

    def boom(record):
        raise OSError("disk full")
    d = make_run([{"id": 1, "kind": "progress", "args": [{"panel": "a-1"}]}], {"status": "success", "panels": []})
    with pytest.raises(OSError, match="disk full"):
        d.run(["a-1"], ["png"], {}, progress=boom)
    assert replies(d) == ["window.__azReply(1, false)"]


def test_a_run_that_timed_out_on_the_page_names_the_plot_and_what_it_waited_for():
    d = make_run([], {"status": "timeout", "panels": [], "timeout": {
        "phase": "settle", "panel": "a-1", "waiting": [{"panel": "a-1", "why": "not drawn yet"}]}})
    with pytest.raises(ExportTimeout, match=r"figures did not finish drawing within 10 s \(a-1: not drawn yet\)"):
        d.run(["a-1"], ["png"], {})
    d = make_run([], {"status": "timeout", "panels": [], "timeout": {
        "phase": "unstage", "panel": "a-1", "waiting": [{"panel": None, "why": "1 load in flight"}]}})
    with pytest.raises(ExportTimeout, match=r"did not go quiet within 10 s after a-1 was closed .the page: 1 load in flight"):
        d.run(["a-1"], ["png"], {})

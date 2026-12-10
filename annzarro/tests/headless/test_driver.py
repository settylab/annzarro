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

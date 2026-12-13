"""``annzarro mcp --connect`` fetches the figures a tool's answer names into a local folder and adds their paths (amendment 3)."""
import base64
import json
import os
import stat

import pytest

from annzarro.agent.bridge import connect, figures, mcp_stdio, tokens
from annzarro.tests.agent.bridge.stub import CODE, INSTANCE, StubAnnZarro
from annzarro.tests.agent.bridge.test_mcp_stdio import NO_ENV, run_lines

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
RID = "0123456789abcdef"


@pytest.fixture(autouse=True)
def proof_on_plain_loopback(monkeypatch):
    """These tests pair by code with a stub on plain loopback: they answer Q8 (a) with the one switch, as test_connect.py
    does (under Q8 (b), the default, the code is not sent there: DECISIONS 2026-12-12)."""
    monkeypatch.setattr(mcp_stdio, "PROVE_ON_LOOPBACK", True)


@pytest.fixture
def stub():
    s = StubAnnZarro()
    yield s
    s.stop()


@pytest.fixture
def record(stub, tmp_path):
    connect.connect_with_code(stub.url, INSTANCE[:8], CODE, "Claude", home=str(tmp_path), env=NO_ENV)
    stub.requests.clear()
    return tokens.load(INSTANCE, str(tmp_path))


def _serve(stub, record, tmp_path, structured, files=None, refusal=None):
    """The server answers get_render with ``structured`` (as structuredContent and as a JSON text block) and resources/read from ``files``."""
    files = {f"annzarro-render://{RID}/cell-plot-a.png": PNG} if files is None else files
    seen = []

    def mcp(msg):
        if msg["method"] == "tools/call":
            return {"result": {"structuredContent": structured, "content": [{"type": "text", "text": json.dumps(structured)}]}}
        if msg["method"] == "resources/read":
            seen.append(msg["params"]["uri"])
            data = files.get(msg["params"]["uri"])
            if data is None:
                return {"error": refusal or {"code": -32002, "message": "not found"}}
            return {"result": {"contents": [{"uri": msg["params"]["uri"], "mimeType": "image/png", "blob": base64.b64encode(data).decode()}]}}
    stub.mcp = mcp
    out = []
    import io
    sink = io.StringIO()
    mcp_stdio.serve(record, io.StringIO(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_render"}}) + "\n"),
                    sink, env=NO_ENV, home=str(tmp_path))
    out = [json.loads(line) for line in sink.getvalue().splitlines()]
    return out[0]["result"], seen


def test_a_figure_reference_becomes_a_file_with_its_path(stub, record, tmp_path):
    structured = {"status": "done", "results": [{"panel": "cell-plot-a", "images": [{"format": "png", "uri": f"annzarro-render://{RID}/cell-plot-a.png"}]}]}
    result, seen = _serve(stub, record, tmp_path, structured)
    image = result["structuredContent"]["results"][0]["images"][0]
    path = image["path"]
    assert open(path, "rb").read() == PNG and path.startswith(str(tmp_path / "figures" / INSTANCE / RID))
    assert json.loads(result["content"][0]["text"])["results"][0]["images"][0]["path"] == path, "the text block says it too"
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600 and stat.S_IMODE(os.stat(os.path.dirname(path)).st_mode) == 0o700
    assert seen == [f"annzarro-render://{RID}/cell-plot-a.png"]
    assert all(r["headers"]["Authorization"] == f"Bearer {stub.token}" for r in stub.requests if r["path"] == "/mcp"), "the same token, the same door"


@pytest.mark.parametrize("uri", [f"annzarro-render://{RID}/../../x.png", f"annzarro-render://{RID}/a/b.png", "annzarro-render://ZZ/a.png",
                                 f"annzarro-render://{RID}/a.exe", f"annzarro-render://{RID}/.png", f"annzarro-render://{RID}//etc/passwd.png"])
def test_a_reference_whose_name_is_not_plain_is_never_written(stub, record, tmp_path, uri):
    structured = {"results": [{"images": [{"uri": uri}]}]}
    result, seen = _serve(stub, record, tmp_path, structured, files={uri: PNG})
    item = result["structuredContent"]["results"][0]["images"][0]
    assert "path" not in item and item["fetch_error"] == "Not a drawing reference."
    assert seen == [] and not (tmp_path / "figures").exists()


def test_a_figure_the_server_does_not_have_is_an_error_beside_the_reference_and_nothing_is_written(stub, record, tmp_path):
    structured = {"results": [{"images": [{"uri": f"annzarro-render://{RID}/cell-plot-a.png"}]}]}
    result, _ = _serve(stub, record, tmp_path, structured, files={})
    item = result["structuredContent"]["results"][0]["images"][0]
    assert "path" not in item and "did not return" in item["fetch_error"]


@pytest.mark.parametrize("data,told", [
    ({"budget": "figures", "per_minute": 40, "retry_after_s": 14}, "Call get_render again in 14 seconds."),
    ({"retry_after_s": "rm -rf"}, "Call get_render again in a minute."), ({"retry_after_s": 10 ** 9}, "Call get_render again in a minute."),
    ({"retry_after_s": True}, "Call get_render again in a minute."), (None, "Call get_render again in a minute.")])
def test_a_figure_over_the_servers_limit_says_when_to_ask_again(stub, record, tmp_path, data, told):
    structured = {"results": [{"images": [{"uri": f"annzarro-render://{RID}/cell-plot-a.png"}]}]}
    refusal = {"code": -32002, "message": "rate_limited", **({"data": data} if data is not None else {})}
    result, _ = _serve(stub, record, tmp_path, structured, files={}, refusal=refusal)
    item = result["structuredContent"]["results"][0]["images"][0]
    assert item["fetch_error"] == "The server's limit of figure reads was reached. " + told and "path" not in item


def test_an_answer_without_a_reference_fetches_nothing(stub, record, tmp_path):
    result, seen = _serve(stub, record, tmp_path, {"status": "queued"})
    assert result["structuredContent"] == {"status": "queued"} and seen == []


def test_no_more_than_forty_figures_are_fetched_from_one_answer(stub, record, tmp_path):
    uris = {f"annzarro-render://{RID}/p{i}.png": PNG for i in range(figures.MAX_FIGURES + 3)}
    structured = {"results": [{"images": [{"uri": u}]} for u in uris]}
    result, seen = _serve(stub, record, tmp_path, structured, files=uris)
    assert len(seen) == figures.MAX_FIGURES
    assert "Too many figures" in result["structuredContent"]["results"][-1]["images"][0]["fetch_error"]


def test_a_figure_name_up_to_the_servers_panel_id_limit_is_a_reference(tmp_path):
    """The server allows a panel id of 128 characters (3h item 2); the bridge's reference pattern takes the same (it took 80)."""
    from annzarro.agent.bridge import figures
    name = "a" + "b" * 127
    assert figures._REFERENCE.match(f"annzarro-render://{'0' * 32}/{name}.png")
    assert not figures._REFERENCE.match(f"annzarro-render://{'0' * 32}/{name}b.png")

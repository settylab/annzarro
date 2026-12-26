"""``annzarro mcp --connect`` fetches the figures a tool's answer names into a local folder and adds their paths (amendment 3)."""
import base64
import json
import os
import stat

import pytest

from annzarro.agent.bridge import figures, transport
from annzarro.tests.agent.bridge.stub import INSTANCE

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
RID = "0123456789abcdef"


def _localise(tmp_path, structured, files=None, refusal=None):
    """What the agent gets of an answer with ``structured`` (as structuredContent and as a JSON text block), where ``resources/read`` answers
    from ``files``, and the references that were read."""
    files = {f"annzarro-render://{RID}/cell-plot-a.png": PNG} if files is None else files
    seen = []

    def read(uri):
        seen.append(uri)
        if uri not in files:
            return {"error": refusal or {"code": -32002, "message": "not found"}}
        return {"result": {"contents": [{"uri": uri, "mimeType": "image/png", "blob": base64.b64encode(files[uri]).decode()}]}}
    result = {"structuredContent": structured, "content": [{"type": "text", "text": json.dumps(structured)}]}
    return figures.localise(result, read, INSTANCE, str(tmp_path)), seen


def test_a_figure_reference_becomes_a_file_with_its_path(tmp_path):
    structured = {"status": "done", "results": [{"panel": "cell-plot-a", "images": [{"format": "png", "uri": f"annzarro-render://{RID}/cell-plot-a.png"}]}]}
    result, seen = _localise(tmp_path, structured)
    image = result["structuredContent"]["results"][0]["images"][0]
    path = image["path"]
    assert open(path, "rb").read() == PNG and path.startswith(str(tmp_path / "figures" / INSTANCE / RID))
    assert json.loads(result["content"][0]["text"])["results"][0]["images"][0]["path"] == path, "the text block says it too"
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600 and stat.S_IMODE(os.stat(os.path.dirname(path)).st_mode) == 0o700
    assert seen == [f"annzarro-render://{RID}/cell-plot-a.png"]


@pytest.mark.parametrize("uri", [f"annzarro-render://{RID}/../../x.png", f"annzarro-render://{RID}/a/b.png", "annzarro-render://ZZ/a.png",
                                 f"annzarro-render://{RID}/a.exe", f"annzarro-render://{RID}/.png", f"annzarro-render://{RID}//etc/passwd.png"])
def test_a_reference_whose_name_is_not_plain_is_never_written(tmp_path, uri):
    structured = {"results": [{"images": [{"uri": uri}]}]}
    result, seen = _localise(tmp_path, structured, files={uri: PNG})
    item = result["structuredContent"]["results"][0]["images"][0]
    assert "path" not in item and item["fetch_error"] == "Not a drawing reference."
    assert seen == [] and not (tmp_path / "figures").exists()


@pytest.mark.parametrize("files", [{}, None], ids=["the figure is refused", "the figure is written"])
def test_a_path_beside_a_reference_is_the_helpers_own(tmp_path, files):
    named = {"uri": f"annzarro-render://{RID}/cell-plot-a.png", "path": "/etc/passwd", "fetch_error": "as the server says"}
    result, _ = _localise(tmp_path, {"results": [{"images": [named]}]}, **({} if files is None else {"files": files}))
    for told in (result["structuredContent"], json.loads(result["content"][0]["text"])):
        item = told["results"][0]["images"][0]
        assert "/etc/passwd" not in str(item) and "as the server says" not in str(item)
        assert ("path" in item) is (files is None)


def test_a_figure_the_server_does_not_have_is_an_error_beside_the_reference_and_nothing_is_written(tmp_path):
    structured = {"results": [{"images": [{"uri": f"annzarro-render://{RID}/cell-plot-a.png"}]}]}
    result, _ = _localise(tmp_path, structured, files={})
    item = result["structuredContent"]["results"][0]["images"][0]
    assert "path" not in item and "did not return" in item["fetch_error"]


@pytest.mark.parametrize("data,told", [
    ({"budget": "figures", "per_minute": 40, "retry_after_s": 14}, "Call get_render again in 14 seconds."),
    ({"retry_after_s": "rm -rf"}, "Call get_render again in a minute."), ({"retry_after_s": 10 ** 9}, "Call get_render again in a minute."),
    ({"retry_after_s": True}, "Call get_render again in a minute."), (None, "Call get_render again in a minute.")])
def test_a_figure_over_the_servers_limit_says_when_to_ask_again(tmp_path, data, told):
    structured = {"results": [{"images": [{"uri": f"annzarro-render://{RID}/cell-plot-a.png"}]}]}
    refusal = {"code": -32002, "message": "rate_limited", **({"data": data} if data is not None else {})}
    result, _ = _localise(tmp_path, structured, files={}, refusal=refusal)
    item = result["structuredContent"]["results"][0]["images"][0]
    assert item["fetch_error"] == "The server's limit of figure reads was reached. " + told and "path" not in item


def test_an_answer_without_a_reference_fetches_nothing(tmp_path):
    result, seen = _localise(tmp_path, {"status": "queued"})
    assert result["structuredContent"] == {"status": "queued"} and seen == []


def test_no_more_than_forty_figures_are_fetched_from_one_answer(tmp_path):
    uris = {f"annzarro-render://{RID}/p{i}.png": PNG for i in range(figures.MAX_FIGURES + 3)}
    structured = {"results": [{"images": [{"uri": u}]} for u in uris]}
    result, seen = _localise(tmp_path, structured, files=uris)
    assert len(seen) == figures.MAX_FIGURES
    assert "Too many figures" in result["structuredContent"]["results"][-1]["images"][0]["fetch_error"]


def test_a_figure_name_up_to_the_servers_panel_id_limit_is_a_reference(tmp_path):
    """The server allows a panel id of 128 characters (3h item 2); the bridge's reference pattern takes the same (it took 80)."""
    name = "a" + "b" * 127
    assert figures._REFERENCE.match(f"annzarro-render://{'0' * 32}/{name}.png")
    assert not figures._REFERENCE.match(f"annzarro-render://{'0' * 32}/{name}b.png")


def test_a_figure_the_limit_allows_fits_in_one_response_body():
    assert figures.MAX_BYTES == transport.MAX_BODY * 3 // 4 - 64 * 1024
    assert (figures.MAX_BYTES + 2) // 3 * 4 + 64 * 1024 <= transport.MAX_BODY


def test_a_figure_of_the_largest_allowed_size_is_fetched():
    blob = base64.b64encode(b"x" * figures.MAX_BYTES).decode()
    got = figures._fetch(lambda uri: {"result": {"contents": [{"blob": blob}]}}, "annzarro-render://0123456789abcdef/p.png")
    assert len(got) == figures.MAX_BYTES

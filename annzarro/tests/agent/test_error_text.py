"""A library's error text goes to the log; a caller, an HTTP client or an agent gets our own sentence (operator decision 2 of 2026-12-13;
main 5a620ea1 did it for main's routes: tests/server/test_error_answers.py). Each test injects a library error carrying a marker."""
import json
import ssl

import pytest
import zarr

from annzarro.agent.bridge import figures, mcp_stdio, transport
from annzarro.core import dataset_info, h5ad_reader, h5ad_write_flag, store_check, store_confine
from annzarro.core.user_error import UserFacingError
from annzarro.server import atomic_store
from annzarro.server.core import create_app
from annzarro.tests.server.test_agent_mcp import Page, allowed, make_world, rpc

MARKER = "MARKER-7f3a /secret/place size 98765"


def boom(kind=RuntimeError):
    def raiser(*args, **kwargs):
        raise kind(MARKER)
    return raiser


@pytest.fixture
def store(tmp_path):
    path = tmp_path / "data" / "d.zarr"
    path.parent.mkdir()
    zarr.open_group(str(path), mode="w")
    return str(path)


# ---- the dataset readers ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("on_disk", [True, False])
def test_a_store_that_fails_to_read_says_so_in_our_words(store, monkeypatch, on_disk, caplog):
    monkeypatch.setattr(dataset_info, "_structure_from", boom())
    with pytest.raises(dataset_info.InfoError) as refused:
        dataset_info.read_info(store, ["structure"], on_disk=on_disk)
    assert "MARKER" not in str(refused.value) and "Cannot read d.zarr as AnnData" in str(refused.value)


def test_a_store_that_fails_to_open_says_so_in_our_words(store, monkeypatch):
    def refuse(path, policy):
        try:
            raise OSError(MARKER)
        except OSError as exc:
            raise store_check.StoreCheckError(f"Cannot open {path}: {exc}") from exc
    monkeypatch.setattr(store_check, "_open", refuse)
    with pytest.raises(dataset_info.InfoError) as refused:
        dataset_info.read_info(store, ["structure"])
    assert "MARKER" not in str(refused.value) and "Cannot open d.zarr" in str(refused.value)


def test_a_store_that_is_not_there_still_says_so(tmp_path):
    with pytest.raises(dataset_info.InfoError) as refused:
        dataset_info.read_info(str(tmp_path / "none.zarr"), ["structure"])
    assert "does not exist" in str(refused.value)


def test_the_info_route_answers_without_the_library_text(store, tmp_path, monkeypatch):
    app = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": str(tmp_path / "data"),
                      "log_file": str(tmp_path / "t.log")})
    monkeypatch.setattr(dataset_info, "_structure_from", boom())
    reply = app.test_client().get("/api/v1/datasets/info", query_string={"path": store, "parts": "structure"})
    assert reply.status_code == 422 and "MARKER" not in reply.get_data(as_text=True), reply.get_data(as_text=True)


def test_describe_dataset_does_not_pass_library_text_on(store, monkeypatch):
    from annzarro.agent import describe_dataset
    from annzarro.agent.describe import DescribeError
    monkeypatch.setattr(dataset_info, "_structure_from", boom())
    with pytest.raises(DescribeError) as refused:
        describe_dataset(store)
    assert "MARKER" not in str(refused.value)


@pytest.mark.parametrize("kind", [OSError, ValueError])
def test_check_panel_set_does_not_pass_library_text_on(store, monkeypatch, kind):
    from annzarro.agent import check, check_panel_set
    from annzarro.headless.errors import InputError
    monkeypatch.setattr(check.DatasetFacts, "read", classmethod(boom(kind)))
    with pytest.raises(InputError) as refused:
        check_panel_set(store, {"name": "s", "view": {"v": 1}})
    assert "MARKER" not in str(refused.value) and "The dataset cannot be read" in str(refused.value)


# ---- the bridge: what the agent reads over MCP --------------------------------------------------------------------

@pytest.mark.parametrize("kind", [OSError, ValueError])
def test_a_figure_that_cannot_be_saved_says_so_in_our_words(tmp_path, monkeypatch, kind):
    monkeypatch.setattr(figures, "_fetch", lambda read, uri: b"x")
    monkeypatch.setattr(figures, "_write", boom(kind))
    result = {"structuredContent": {"images": [{"uri": "annzarro-render://ab12/cell-plot-a.png"}]}}
    out = figures.localise(result, lambda uri: None, "0" * 32, home=str(tmp_path))
    said = out["structuredContent"]["images"][0]["fetch_error"]
    assert "MARKER" not in said and said


def _forward(record, **kwargs):
    message = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    return mcp_stdio.Forwarder(record, env={}, **kwargs).forward(message)["error"]["message"]


RECORD = {"url": "https://127.0.0.1:1", "instance": "0" * 32, "pin": None, "ca": None, "token": "t", "grant": "g1"}


def test_a_saved_connection_a_library_refuses_is_named_in_our_words(monkeypatch):
    monkeypatch.setattr(mcp_stdio, "parse_url", boom(ValueError))
    said = _forward(RECORD)
    assert "MARKER" not in said and "The saved connection cannot be used" in said


@pytest.mark.parametrize("error,word", [(ConnectionRefusedError(111, MARKER), "connection refused"), (OSError(5, MARKER), "EIO"),
                                        (ssl.SSLError(MARKER), "TLS error"), (OSError(MARKER), "failed")])
def test_a_network_failure_is_named_by_our_word_for_it(error, word):
    said = transport._reason(error)
    assert "MARKER" not in said.upper() and word.lower() in said.lower(), said


def test_a_certificate_that_is_not_trusted_is_named_by_our_word_for_it(monkeypatch):
    class Refusing:
        def wrap_socket(self, sock, server_hostname):
            error = ssl.SSLCertVerificationError(1, MARKER)
            error.verify_code, error.verify_message = 18, MARKER
            raise error

    class Sock:
        def close(self):
            pass
    monkeypatch.setattr(transport, "make_context", lambda ca: Refusing())
    with pytest.raises(transport.TlsFailed) as refused:
        transport.wrap_tls(Sock(), transport.parse_url("https://example.org"), None, None)
    assert "MARKER" not in refused.value.message and "is not trusted here (self-signed certificate)" in refused.value.message


def test_a_proxy_library_refusal_is_named_in_our_words(monkeypatch):
    socks = pytest.importorskip("socks")

    class Sock:
        set_proxy = settimeout = close = lambda self, *a, **k: None

        def connect(self, address):
            raise socks.GeneralProxyError(MARKER)
    monkeypatch.setattr(socks, "socksocket", Sock)
    proxy = transport.parse_proxy("socks5h://127.0.0.1:1080")
    with pytest.raises(transport.ProxyFailed) as refused:
        transport.connect_socket(transport.parse_url("https://example.org"), proxy)
    assert "MARKER" not in refused.value.message and "did not accept the connection" in refused.value.message


# ---- what the MCP tools already answer (a guard, green before and after) ------------------------------------------

@pytest.mark.parametrize("tool", ["describe_dataset", "check_panel_set", "list_panel_sets"])
def test_an_mcp_tool_answer_never_holds_the_library_text(tmp_path, monkeypatch, tool):
    app = make_world(tmp_path, auth=False)
    page = Page(app, "alice")
    token, _ = allowed(page)
    for name in ("_open_group", "_open_on_disk"):
        monkeypatch.setattr(dataset_info, name, boom(OSError))
    reply = rpc(app.test_client(), "tools/call", {"name": tool, "arguments": {}}, token=token)
    assert reply.status_code == 200 and "MARKER" not in reply.get_data(as_text=True), reply.get_data(as_text=True)


#: errors AnnZarro raises itself while it opens or reads an ``.h5ad``: what they say is for the person, and a busy or flagged file
#: must not be told as a broken one (review of this change)
OURS = {
    "stale_write_flag": lambda: h5ad_write_flag.StaleWriteFlagError(h5ad_write_flag.STALE_MESSAGE.format(file="d.h5ad")),
    "busy": lambda: atomic_store.LockTimeout("d.h5ad is being written (waited 10 s)"),
    "outside_the_folders": store_confine.StoreEscapeError,
    "ours": lambda: UserFacingError("Remote .h5ad files are not supported"),
}


@pytest.mark.parametrize("where", ["at_open", "at_read"])
@pytest.mark.parametrize("which", sorted(OURS))
def test_our_own_sentence_survives_read_info(tmp_path, monkeypatch, which, where):
    path = tmp_path / "d.h5ad"
    path.write_bytes(b"\x89HDF\r\n\x1a\n")
    error = OURS[which]()

    def refuse(*args, **kwargs):
        raise error
    if where == "at_open":
        monkeypatch.setattr(h5ad_reader, "_open", refuse)
    else:
        monkeypatch.setattr(dataset_info, "_open_group", lambda *args, **kwargs: ({}, lambda: None))
        monkeypatch.setattr(dataset_info, "_structure_from", refuse)
    with pytest.raises(dataset_info.InfoError) as refused:
        dataset_info.read_info(str(path), ["structure"])
    assert str(refused.value) == f"Cannot read d.h5ad as AnnData: {error}"

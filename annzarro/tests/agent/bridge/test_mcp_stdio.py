"""``annzarro mcp --connect``: one JSON-RPC message on each line of stdin, and the answers on stdout."""
import io
import json

from annzarro.agent.bridge import key_mcp


class Echo:
    def forward(self, message):
        return {"jsonrpc": "2.0", "id": message["id"], "result": {"echo": message["method"]}} if "id" in message else None


def test_a_line_that_cannot_be_read_is_a_parse_error_a_notification_gets_no_answer_and_the_loop_goes_on():
    asked = ["{nope", "[" * 100_000, "", json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
             json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}), json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call"})]
    out = io.StringIO()
    assert key_mcp.pump(Echo(), io.StringIO("\n".join(asked) + "\n"), out) == 0
    bad, deep, first, second = [json.loads(line) for line in out.getvalue().splitlines()]
    assert bad["error"]["code"] == deep["error"]["code"] == -32700
    assert (first["id"], first["result"], second["id"], second["result"]) == (1, {"echo": "tools/list"}, 2, {"echo": "tools/call"})

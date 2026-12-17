"""The one sentence an agent is given when it reaches a server with sign-in over plain HTTP (operator ruling, item 13).

The server puts it in ``hello`` and in the pair result; the bridge shows its own copy (it never prints text from an answer).
"""

PLAIN_HTTP_NOTE = ("This connection is over plain HTTP, so this token has a shorter lifetime; for the normal one, connect again over "
                   "HTTPS with `annzarro agent connect` (--cert-sha256 pins the server's own certificate) or, with an MCP client only, "
                   "through an SSH tunnel to <url>/mcp and its pair tool.")

#: the ``reason`` of a refusal, and ``transport_reason`` in ``hello`` and the pair result: a proxy says HTTPS and
#: ``server.proxy_count`` does not declare it. Advice only; nothing is trusted on the strength of it.
UNDECLARED_PROXY = "undeclared_proxy"

UNDECLARED_PROXY_NOTE = ("AnnZarro sees plain HTTP because a proxy in front of it is not declared, so this token has a shorter "
                         "lifetime; for the normal one, its administrator sets server.proxy_count, then connect again.")

UNDECLARED_PROXY_MESSAGE = ("AnnZarro sees plain HTTP because a proxy in front of it is not declared, so it does not take agents "
                            "here. Its administrator sets server.proxy_count.")

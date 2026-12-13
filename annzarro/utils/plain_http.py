"""The one sentence an agent is given when it reaches a server with sign-in over plain HTTP (operator ruling, item 13).

The server puts it in ``hello`` and in the pair result; the bridge shows its own copy (it never prints text from an answer).
"""

PLAIN_HTTP_NOTE = ("This connection is over plain HTTP, so this token has a shorter lifetime; for the normal one, connect again over "
                   "HTTPS with `annzarro agent connect` (--cert-sha256 pins the server's own certificate) or, with an MCP client only, "
                   "through an SSH tunnel to <url>/mcp and its pair tool.")

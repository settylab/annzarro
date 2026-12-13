"""The one sentence an agent is given when it reaches a server with sign-in over plain HTTP (operator ruling, item 13).

The server puts it in ``hello`` and in the pair result; the bridge shows its own copy (it never prints text from an answer).
"""

PLAIN_HTTP_NOTE = ("This connection is over plain HTTP, so the agent's token has a shorter lifetime; for the normal lifetime, serve "
                   "AnnZarro over HTTPS and pin its own certificate (--cert-sha256), or connect through an SSH tunnel.")

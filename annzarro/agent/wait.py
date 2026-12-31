"""How long AnnZarro holds a ``wait_for_*`` call open, and how long the bridge waits for the answer: one constant both sides read."""

#: the longest a server-side wait runs (``wait_for_render``, ``wait_for_decision``)
WAIT_MAX_S = 25
#: what the bridge allows on top for the answer to arrive (chosen)
REPLY_TIMEOUT_S = WAIT_MAX_S + 10

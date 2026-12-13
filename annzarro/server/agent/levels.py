"""Permission levels (M3 contract section 8). This is the stub of section 13: every grant is at Ask and nothing is applied unasked.
The levels lane replaces this file and owns it from then; ``proposals.accept`` and ``grants.public`` call these two names."""
from __future__ import annotations


def of(config, grant) -> dict:
    """The level in force for ``grant`` now, the page that holds it (None at Ask) and the site's cap."""
    return {"level": "ask", "level_page": None, "max_level": "ask"}


def may_apply(config, grant, proposal, page) -> tuple:
    """``(True, None)`` when the page ``page`` may apply ``proposal`` (a row of the store) without the user, else ``(False, why)``.
    Asked inside the locked step of an ``accept`` with ``auto``."""
    return False, "level_ask"

"""The words that differ between the web and the desktop app, on the server side (design-091-desktop-words.md).

One table, ``static/js/utils/host-words.json``, read by the page (``static/js/utils/host-words.js``) and here. The desktop app never says
"server", "host", "upload" or "remote" about itself, so nobody concludes that data leaves the computer; the web wording is what it always
was. A message that differs by a noun is built from the table's keys (``hw("actor")``); one that differs by more is a whole sentence in
the table; a clause only the web needs (a configuration key in brackets) goes through :func:`webonly`.

The desktop app is the one started by the Electron shell, which sets ``ANNZARRO_ELECTRON_MODE=1``; the answer is read when asked, so a
test can set the variable.
"""
import json
import os
from functools import lru_cache
from typing import Dict

from annzarro.utils.paths import frontend_dir

TABLE_FILE = ("js", "utils", "host-words.json")


def is_desktop() -> bool:
    """Whether this is the desktop app's own server (``ANNZARRO_ELECTRON_MODE=1``, set by the Electron shell)."""
    return os.environ.get("ANNZARRO_ELECTRON_MODE") == "1"


@lru_cache(maxsize=1)
def table() -> Dict[str, Dict[str, str]]:
    """Both records, ``{"web": {...}, "desktop": {...}}``, without the table's ``_comment``."""
    with open(frontend_dir("static").joinpath(*TABLE_FILE), encoding="utf-8") as fh:
        raw = json.load(fh)
    return {name: {k: v for k, v in raw[name].items() if not k.startswith("_")} for name in ("web", "desktop")}


def words(desktop: bool = None) -> Dict[str, str]:
    """The record of this server (or of ``desktop``, when a caller means one)."""
    return table()["desktop" if (is_desktop() if desktop is None else desktop) else "web"]


def hw(key: str, **fields) -> str:
    """One word (or sentence) of the record; ``fields`` fill its ``{placeholders}``."""
    text = words()[key]
    return text.format(**fields) if fields else text


def webonly(text: str) -> str:
    """``text`` on the web, nothing in the desktop app: the configuration key of a limit, a hint for an operator."""
    return "" if is_desktop() else text


def install(app) -> None:
    """Give every template the record as ``hw``: a static heading that the page's script fills by ``data-hw="key"`` is rendered right
    on the server, so the desktop app's first paint never says the web word."""
    @app.context_processor
    def _host_words():
        return {"hw": words()}

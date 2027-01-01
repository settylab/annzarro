"""A name or a path in a snippet or a command stays one word of it."""
import os
import re
import shlex
from typing import Optional

#: What cmd and PowerShell take as it is.
_PLAIN_WINDOWS = re.compile(r"[A-Za-z0-9_.:~+\\/-]+")
#: With one of these no "..." holds a name; PowerShell takes the typographic double quotes for a double quote.
_NOT_BETWEEN_QUOTES = '"%!$`\r\n\u201c\u201d\u201e'


def literal(text) -> str:
    """``text`` as Python source: quoted and ASCII, so it stays one text on one line."""
    return ascii(str(text))


def shell_word(name: str, windows: Optional[bool] = None) -> str:
    """``name`` as one word of a command line; a name that begins with "-" as "./-name", so it is no option.

    On Windows no quoting holds every name in both cmd and PowerShell: such a name is left out, as ``FILE``.
    """
    windows = os.name == "nt" if windows is None else windows
    if name.startswith("-"):
        name = "./" + name
    if not windows:
        return shlex.quote(name)
    if _PLAIN_WINDOWS.fullmatch(name):
        return name
    return "FILE" if any(c in name for c in _NOT_BETWEEN_QUOTES) else f'"{name}"'

"""STUB for the fail-first run: returns a wrong script on purpose. Replaced by the real generator."""

MAX_SCRIPT_BYTES = 128 * 1024


class ExportTooLarge(ValueError):
    """The script would pass the size limit."""


def script(spec, modules, numbers=None):
    return "# stub\n"

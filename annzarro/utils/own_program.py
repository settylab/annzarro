"""Start this AnnZarro again in a child process, from whatever folder the command stands in: the program is named by its place."""
import sys
from pathlib import Path


def command(*args: str) -> list:
    """The command line that runs ``annzarro <args>`` as the program that is running now.

    ``PYTHONPATH`` counts as the user has set it (``-P``, not ``-I``).
    """
    return [sys.executable, "-P", str(Path(__file__).with_name("own_start.py")), "annzarro.cli", *args]

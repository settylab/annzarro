"""A Sphinx extension for the agents page: a command and its real output, produced when the docs are built.

    ```{agent-command} store describe data.zarr --json
    ```

runs ``annzarro store describe data.zarr --json`` in this process (no shell, no network) in a fresh temporary directory
that holds the small fixture store of the repository (``annzarro/tests/data/fixture_small.zarr``) as ``data.zarr``, and
shows the command with what it printed on standard output. The page therefore cannot drift from the tool: a command
that fails (any exit status but the one the directive expects) is a Sphinx error, which the docs build turns into a
failed build.

Options:

``:copy:``      files from ``docs/_snippets/agents/`` to put beside the store, ``one-row.json=story.json`` or just
                ``one-row.json`` (the name is then kept); several, separated by spaces.
``:exit:``      the exit status the command is expected to end with (default 0).
``:stub:``      the command does not exist in this branch yet: the page shows the command and the reason instead of an
                output. ``TODO(integrator)`` lines in the page mark every stub; remove the option when the command lands.
``:lines:``     show at most this many lines of the output and say how many were left out (the output is whole in
                the JSON the command prints; this only keeps the page readable).

The temporary directory's name is replaced by ``/home/you`` in what is shown, so the page does not carry a build path.
"""
from __future__ import annotations

import contextlib
import io
import os
import shlex
import shutil
import sys
import tempfile
from pathlib import Path

from docutils import nodes
from docutils.parsers.rst import Directive, directives

DOCS = Path(__file__).resolve().parent.parent
FIXTURE = DOCS.parent / "annzarro" / "tests" / "data" / "fixture_small.zarr"
SNIPPETS = DOCS / "_snippets" / "agents"
SHOWN_HOME = "/home/you"


def run_command(argv, copy=(), exit_expected=0):
    """Run ``annzarro <argv>`` against a fresh copy of the fixture. Return (exit status, standard output)."""
    from urllib.parse import quote

    from annzarro.cli import main

    work = Path(tempfile.mkdtemp(prefix="agent-docs-"))
    saved = (os.getcwd(), {k: os.environ.get(k) for k in ("HOME", "ANNZARRO_CONFIG", "XDG_STATE_HOME", "XDG_CONFIG_HOME")})
    out = io.StringIO()
    try:
        shutil.copytree(FIXTURE, work / "data.zarr")
        for spec in copy:
            src, _, name = spec.partition("=")
            shutil.copy(SNIPPETS / src, work / (name or src))
        os.environ.pop("ANNZARRO_CONFIG", None)
        os.environ["HOME"] = str(work / "home")
        os.environ["XDG_STATE_HOME"] = str(work / "state")
        os.environ["XDG_CONFIG_HOME"] = str(work / "config")
        os.chdir(work)
        try:
            with contextlib.redirect_stdout(out):
                status = main(list(argv))
        except SystemExit as stop:
            status = stop.code if isinstance(stop.code, int) else 1
        text = out.getvalue()
        for here in {str(work), str(work.resolve())}:
            text = text.replace(here, SHOWN_HOME).replace(quote(here, safe=""), quote(SHOWN_HOME, safe=""))
        return (status or 0), text
    finally:
        os.chdir(saved[0])
        for key, value in saved[1].items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(work, ignore_errors=True)


class AgentCommand(Directive):
    has_content = False
    required_arguments = 1
    optional_arguments = 0
    final_argument_whitespace = True
    option_spec = {"copy": directives.unchanged, "exit": directives.nonnegative_int,
                   "stub": directives.unchanged, "lines": directives.positive_int}

    def run(self):
        argv = shlex.split(self.arguments[0])
        if not argv:
            raise self.error("agent-command needs the arguments of annzarro")
        shown = "$ annzarro " + shlex.join(argv)
        stub = self.options.get("stub")
        if stub is not None:
            body = f"{shown}\n(output appears here when this page is built with the command: {stub or 'not yet available'})"
        else:
            expected = self.options.get("exit", 0)
            status, text = run_command(argv, self.options.get("copy", "").split(), expected)
            if status != expected:
                raise self.error(f"`annzarro {shlex.join(argv)}` ended with status {status}, expected {expected}")
            lines = text.rstrip("\n").split("\n")
            limit = self.options.get("lines")
            if limit and len(lines) > limit:
                lines = lines[:limit] + [f"... ({len(lines) - limit} more lines)"]
            body = shown + "\n" + "\n".join(lines)
        block = nodes.literal_block(body, body)
        block["language"] = "console"
        return [block]


def setup(app):
    app.add_directive("agent-command", AgentCommand)
    return {"parallel_read_safe": False, "parallel_write_safe": False, "version": "1"}

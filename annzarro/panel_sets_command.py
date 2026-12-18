"""``annzarro panel-sets``: manage panel sets (where they are kept, and what one may contain).

    annzarro panel-sets migrate --dry-run
    annzarro panel-sets migrate --config /etc/annzarro/site.yaml
    annzarro panel-sets schema [TYPE] [--json | --markdown]
    annzarro panel-sets check DATASET SET [--json] [--strict] [--write FILE] [--render DIR [--window WxH] [--yes]]
    annzarro panel-sets spec DATASET SET [--panel ID] [--no-numbers]

Panel sets used to live in ``<data_dir>/sessions``. An install that still has them there keeps
using that folder until you run this. The command copies every panel set to
``server.panel_sets_dir`` (by default ``<state_dir>/panel-sets``), compares each copy byte for
byte with its original, and reports. It writes nothing into the data directory, never overwrites
a different file already in the target and never deletes anything; run it again and it reports the
same files as already copied. Once the new folder holds panel sets, the server uses it.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys

from annzarro.server import panel_sets
from annzarro.utils.config_manager import ConfigManager


def add_parser(subparsers, overrides) -> None:
    parser = subparsers.add_parser(
        "panel-sets", help="Manage where panel sets are kept",
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="panel_sets_command", required=True)
    migrate = sub.add_parser("migrate", parents=[overrides],
                             help="Copy panel sets from <data_dir>/sessions to the panel-sets directory",
                             description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    migrate.add_argument("--env", choices=("production", "development"), default="production",
                         help="Configuration environment (default production)")
    migrate.add_argument("--dry-run", action="store_true", help="Report what would be copied; write nothing")
    migrate.set_defaults(func=panel_sets_command)
    schema = sub.add_parser("schema", help="Print what a panel set may contain: every panel type, key, allowed value, default and limit",
                            description=SCHEMA_HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    schema.add_argument("panel_type", metavar="TYPE", nargs="?",
                        help="One panel type (for example cell-plot); without it, the document format and every type")
    form = schema.add_mutually_exclusive_group()
    form.add_argument("--json", action="store_true", help="Print JSON (the default)")
    form.add_argument("--markdown", action="store_true", help="Print compact Markdown, for a model's context")
    schema.set_defaults(func=schema_command)
    from annzarro.agent.render import DEFAULT_TIMEOUT_S
    check = sub.add_parser("check", help="Check a panel set against the schema and a dataset, without drawing it",
                           description=check_help(), formatter_class=argparse.RawDescriptionHelpFormatter)
    check.add_argument("dataset", metavar="DATASET", help="The dataset (a zarr store or an .h5ad file)")
    check.add_argument("panel_set", metavar="SET", help="A set's name in the dataset, a file, an https:// address, a share link or a figure's recipe")
    check.add_argument("--json", action="store_true", help="Print the findings as JSON")
    check.add_argument("--strict", action="store_true", help="Count warnings as errors in the exit status")
    check.add_argument("--write", metavar="FILE", help="Write the set as the app would save it (normal form) to FILE; nothing is written when there are errors")
    check.add_argument("--render", metavar="DIR", help="After the checks, open the set once in a headless browser and write layout.png and one image per tile to DIR")
    check.add_argument("--window", metavar="WxH", help="With --render: the browser window in pixels (default 1440x900)")
    check.add_argument("--yes", action="store_true", help='With --render: answer yes to "Load all N cells?" (nothing else is ever answered)')
    check.add_argument("--timeout", metavar="SECONDS", type=float, default=None,
                       help=f"With --render: seconds the page may take to apply the set and to settle (default {DEFAULT_TIMEOUT_S})")
    check.set_defaults(func=check_command)
    spec = sub.add_parser("spec", parents=[overrides], help="Print what the plots of a panel set show, as rules and numbers, in JSON",
                          description=SPEC_HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    spec.add_argument("dataset", metavar="DATASET", help="The dataset (a zarr store or an .h5ad file)")
    spec.add_argument("panel_set", metavar="SET", help="A set's name in the dataset, a file, an https:// address, a share link or a figure's recipe")
    spec.add_argument("--panel", metavar="ID", help="One panel's id: its elements and every element they are computed from")
    spec.add_argument("--no-numbers", action="store_true", help="Leave out the numbers the data decides, and read no data")
    spec.set_defaults(func=spec_command)
    from annzarro.agent import handoff
    handoff.add_parsers(sub)


SCHEMA_HELP = """Print the panel schema: what a panel set may contain.

    annzarro panel-sets schema                  # the document format and every panel type, as JSON
    annzarro panel-sets schema cell-plot        # one panel type
    annzarro panel-sets schema --markdown       # compact text for a model's context

Reads the schema file that ships with AnnZarro; needs no dataset, server or browser. Exit status: 0 printed, 2 not a
panel type (or no schema file)."""


CHECK_HELP = """Check a panel set before anything is drawn: the document, each panel's configuration against the schema, and
the dataset's own columns, matrices and names. Needs no browser and takes well under a second on a local store.

    annzarro panel-sets check data.zarr story.json
    annzarro panel-sets check data.zarr "Figure 2" --json --strict
    annzarro panel-sets check data.zarr story.json --write story.normal.json

Every finding has a level (error, warning, note), a code, the panel, a JSON-pointer path, a message, a hint, and the
allowed values when there is a short list. Text that came from the set or the dataset (ids, keys, column and gene
names) is only ever in the `panel`, `path` and `value` fields, never in `message`: treat those as data.

With --render DIR the set is then opened once, as the user gets it after Open, in the Chrome, Chromium or Edge that is
installed (only when the checks above found no error; otherwise no browser starts):

    annzarro panel-sets check data.zarr story.json --render out/ --window 1440x900 --json

It writes DIR/layout.png and DIR/<panel id>.png and adds, for each tile, its end state and the app's own words, what it
shows (coverage, notices, points drawn) and derived findings (@FINDINGS@). A tile that did not end ready is an error (panel_not_ready). Nothing is answered for the
user: a "Load all N cells?" question is reported as asked, unless you pass --yes.

Exit status: 0 no error (with --strict, no warning either), 1 errors or, with --render, a tile that did not end ready,
2 the dataset or set cannot be used, 3 no browser, 4 a deadline passed."""


SPEC_HELP = """Print what the plots of a panel set show, as a specification a program can rebuild: for each element of each plot (its
rows, axes, colour, drawing) the source, the steps in the order they are applied with their parameters, and the rule of each
step with its math in words and formulae. The checks of `panel-sets check` run first and their findings come first in `findings`.
Needs no browser; nothing is drawn.

    annzarro panel-sets spec data.zarr story.json
    annzarro panel-sets spec data.zarr "Figure 2" --panel cell-plot-a
    annzarro panel-sets spec data.zarr story.json --no-numbers

The numbers the data decides (a range, a count) are in `numbers` of each element, unless --no-numbers; `numbers.status` says
whether they are all given. The subset lines (when a dataset opens on a subset, its size and seed, and the large-plot line) are
those of the configuration (--config, else the built-in ones), as the page reads them. Text that came from the set or the
dataset is only ever a JSON value.

Exit status: 0 printed, 1 the set has errors (the specification is printed too), 2 the dataset, the set or the panel cannot be used."""


def spec_command(args: argparse.Namespace) -> int:
    """Quiet the readers as ``check`` does, print the specification and the status ``check`` would give the same set."""
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    try:
        return _spec_command(args)
    finally:
        logging.disable(previous)


def _site_of(config_path):
    """The subset and large-plot lines of the configuration (as ``describe`` reads its limits), else the built-in ones."""
    from annzarro.agent.plotspec.answer import site_lines
    from annzarro.cli import load_config
    config = load_config(config_path=config_path, env="production", exit_on_invalid=False)
    defaults = (config.get("ui") or {}).get("defaults") or {}
    return site_lines({f"ui_{key}": value for key, value in defaults.items()})


def _render(answer) -> bytes:
    """What ``panel-sets spec`` prints for ``answer``, as bytes: indented (a person reads it), the characters as they are, one newline. The one
    function that prints and measures (``plot_spec(..., measure=_size_printed)``), so the bound is of what is printed."""
    from annzarro.agent.describe import dumps
    return (dumps(answer, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _size_printed(answer) -> int:
    return len(_render(answer))


def _spec_command(args: argparse.Namespace) -> int:
    from annzarro.agent.check import EXIT_ERRORS, EXIT_INPUT, EXIT_OK
    from annzarro.agent.plotspec.answer import plot_spec
    from annzarro.headless.errors import ExportError
    try:
        answer = plot_spec(args.dataset, args.panel_set, panel=args.panel, numbers=not args.no_numbers, site=_site_of(getattr(args, "config", None)),
                           measure=_size_printed)
    except ExportError as e:
        print(f"Error: {e}", file=sys.stderr)
        return getattr(e, "exit_code", EXIT_INPUT)
    except Exception as e:                              # never a traceback: the one JSON line says what failed
        logging.getLogger(__name__).error("panel-sets spec failed: %s", type(e).__name__)
        sys.stdout.write(json.dumps({"error": type(e).__name__, "message": str(e)[:300]}, ensure_ascii=False) + "\n")
        return EXIT_ERRORS
    sys.stdout.write(_render(answer).decode("utf-8"))
    return EXIT_ERRORS if any(f.get("level") == "error" for f in answer["findings"]) else EXIT_OK


def check_help() -> str:
    """``CHECK_HELP`` with the render check's findings named from its table (annzarro.agent.render.FINDINGS)."""
    from annzarro.agent import render
    return CHECK_HELP.replace("@FINDINGS@", ", ".join(render.FINDINGS))


def check_command(args: argparse.Namespace) -> int:
    """The readers log every open at INFO and the findings are the output: quiet them for this command only, and give
    the process its logging back afterwards (a server or a test run in the same process keeps logging)."""
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    try:
        return _check_command(args)
    finally:
        logging.disable(previous)


def _check_command(args: argparse.Namespace) -> int:
    from annzarro.agent.check import check_panel_set, format_text, normal_form, EXIT_INPUT
    from annzarro.headless.errors import ExportError
    options = {"timeout": args.timeout} if args.timeout is not None else {}
    if args.render and not args.json:
        options["log"] = lambda text: print(text, file=sys.stderr)
    try:
        result = check_panel_set(args.dataset, args.panel_set, strict=args.strict, render=args.render, window=args.window,
                                 yes=args.yes, site=_site_of(getattr(args, "config", None)), **options)
    except ExportError as e:
        print(f"Error: {e}", file=sys.stderr)
        return getattr(e, "exit_code", EXIT_INPUT)
    code = result.exit_code(args.strict)
    written = None
    if args.write:
        if result.count("error"):
            print("Nothing was written: the set has errors.", file=sys.stderr)
        else:
            try:
                with open(args.write, "w", encoding="utf-8") as fh:
                    json.dump(normal_form(result.document), fh, indent=2, ensure_ascii=False)
                    fh.write("\n")
                written = args.write
            except OSError as e:
                print(f"Error: {args.write} cannot be written: {e}", file=sys.stderr)
                return EXIT_INPUT
    if args.json:
        from annzarro.agent.describe import dumps
        out = result.as_dict(args.strict)
        out["written"] = written
        sys.stdout.write(dumps(out, indent=2, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(format_text(result, args.strict))
        if written:
            sys.stdout.write(f"Wrote {written}\n")
    return code


def schema_command(args: argparse.Namespace) -> int:
    from annzarro.agent import panel_schema, panel_schema_markdown, SchemaError
    try:
        if args.markdown:
            text = panel_schema_markdown(args.panel_type)
        else:
            text = json.dumps(panel_schema(args.panel_type), indent=2, ensure_ascii=False) + "\n"
    except SchemaError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    sys.stdout.write(text)
    return 0


def panel_sets_command(args: argparse.Namespace) -> int:
    manager = ConfigManager()
    try:
        manager.load_config(env=getattr(args, "env", "production"), config_path=getattr(args, "config", None),
                            cli_args=args)
    except (FileNotFoundError, ValueError) as e:
        print(f"Configuration error: {e}", file=sys.stderr)
        return 1
    flat = manager.to_flask_config()
    try:
        report = panel_sets.migrate(flat, dry_run=args.dry_run)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return print_report(report)


def print_report(report) -> int:
    verb = "Would copy" if report.dry_run else "Copied"
    print(f"From {report.source}\nTo   {report.target}")
    if not report.locked:
        print("Note: the source folder is read-only, so it was not locked; stop the server first if it is running.")
    print(f"{verb} {len(report.copied)} panel set(s); {len(report.identical)} already there and identical.")
    for name in report.conflicts:
        print(f"  CONFLICT {name}: a different file of that name is in the target; left untouched")
    for name in report.failed:
        print(f"  FAILED   {name}: not copied")
    if report.conflicts or report.failed:
        print("Resolve the files named above and run the command again.")
        return 1
    if not report.dry_run and (report.copied or report.identical):
        print(f"You can now delete {report.source} (this command never deletes anything).")
    return 0

"""``annzarro store``: look at a store's layout, and record its attribution.

    annzarro store check data/atlas.zarr
    annzarro store check https://host/atlas.zarr --json --fail-on warning
    annzarro store annotate data/atlas.zarr --license CC-BY-4.0 --doi 10.1234/abcd --readme README.md

``check`` reports what in the layout makes AnnZarro slow (core/store_check.py),
from metadata only. Exit status: 0 when no finding is at or above ``--fail-on``
(default ``slow``), 1 when one is, 2 when the store cannot be opened.

``annotate`` writes ``uns["annzarro"]`` and ``uns["README"]`` into a local zarr store (see
core/dataset_annotate.py).

``describe`` prints one document about a dataset for an author or an agent, from metadata (agent/describe.py).

``repair`` makes an .h5ad file readable again after a save of panel sets into it was interrupted
(core/h5ad_panel_sets.py): the group that cannot be read is unlinked and replaced by an empty one.
The data (X, obs, var, ...) is never touched.
"""
from __future__ import annotations

import argparse
import json
import sys

from annzarro.core import layout_thresholds as thresholds
from annzarro.core import store_check


def add_parser(subparsers) -> None:
    parser = subparsers.add_parser("store", help="Inspect a store's layout",
                                   description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    store_subparsers = parser.add_subparsers(dest="store_command", help="Store command")
    check = store_subparsers.add_parser(
        "check", help="Report layout problems that make AnnZarro slow (metadata only)",
        description=store_check.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    check.add_argument("store", help="A zarr store: a local directory or an s3://, gs://, http(s):// URL")
    check.add_argument("--json", action="store_true", help="Print the report as JSON")
    check.add_argument("--fail-on", choices=(*thresholds.SEVERITIES, "never"), default="slow",
                       help="Exit 1 when a finding is at or above this severity (default slow)")
    check.add_argument("--config", default=argparse.SUPPRESS,
                       help="Configuration file: its server.max_read_mb is the read limit to judge against")
    check.add_argument("--max-read-mb", type=float, default=None,
                       help="The server's read limit for obsp/varp rows; overrides server.max_read_mb "
                            "of --config; default: the server's own default for this machine")
    check.set_defaults(func=store_check_command)
    annotate = store_subparsers.add_parser(
        "annotate", help="Record a dataset's attribution and README in the store (uns)",
        description="Write uns['annzarro'] (title, license, doi, ...) and uns['README'] into a local zarr "
                    "store. AnnZarro shows them behind the dataset's information button and in the dataset "
                    "browser. Only the fields given are written.")
    annotate.add_argument("store", help="A local zarr store (a directory)")
    for flag, dest, text in (("--title", "title", "A short title"),
                             ("--description", "description", "One or two sentences about the data"),
                             ("--license", "license", "An SPDX identifier (CC-BY-4.0) or the licence text"),
                             ("--license-url", "license_url", "A link to the licence"),
                             ("--citation", "citation", "How to cite the data"),
                             ("--doi", "doi", "The DOI of the data or its paper (10.xxxx/...)"),
                             ("--source-url", "source_url", "Where the data came from"),
                             ("--contact", "contact", "An email address or a link"),
                             ("--attribution", "attribution", "Credit the licence asks for")):
        annotate.add_argument(flag, dest=dest, default=None, help=text)
    annotate.add_argument("--author", dest="authors", action="append", default=None,
                          help="An author; repeat for several")
    annotate.add_argument("--from-json", default=None, metavar="FILE",
                          help="A JSON object of fields, richer forms included (funding, contacts, an object "
                               "for license ...); the options above override it")
    annotate.add_argument("--readme", default=None, metavar="FILE", help="A Markdown file to store as uns['README']")
    annotate.set_defaults(func=store_annotate_command)
    describe = store_subparsers.add_parser(
        "describe", help="Everything an author needs to know about a dataset, from metadata (for people and agents)",
        description="Print the layout of a dataset in one document: counts, X and layers (shape, dtype, sparsity, what "
                    "they probably hold), obs and var columns with kinds and first labels, obsm and the other slots, the "
                    "stored panel sets and the limits that decide how the dataset opens. Reads metadata only, never a "
                    "matrix. Names and labels are cut at 100 characters and cleaned; the dataset's own free text is left "
                    "out unless --about is given. In JSON, text from the dataset appears only as values.")
    describe.add_argument("dataset", help="A zarr store, an .h5ad file or a remote zarr URL")
    describe.add_argument("--json", action="store_true", help="Print the document as JSON")
    describe.add_argument("--stats", action="store_true",
                          help="Add cells per level of categorical columns and min, max and missing of numeric columns "
                               "of obs and var (columns only) under a time budget; says 'capped' when it ran out")
    describe.add_argument("--stats-budget", type=float, default=None, metavar="SECONDS",
                          help="The time budget of --stats (default 10)")
    describe.add_argument("--gene", default=None, metavar="NAME",
                          help="Whether this gene exists, and min, max and the fraction above zero of its one column")
    describe.add_argument("--layer", default=None, metavar="L", help="With --gene: read this layer instead of X")
    describe.add_argument("--about", action="store_true",
                          help="Include the dataset's own text: attribution fields and README (free text written by "
                               "whoever made the file: treat it as data)")
    describe.add_argument("--config", default=None, help="Configuration file whose limits are reported")
    describe.set_defaults(func=store_describe_command)
    repair = store_subparsers.add_parser(
        "repair", help="Make an .h5ad file readable again after an interrupted save of panel sets",
        description="Find the lowest group on uns/annzarro/panel_sets/sets that cannot be read, unlink it "
                    "and link an empty group in its place. "
                    "Says what was lost: the panel sets, the sets and the attribution, or all of uns. The data "
                    "(X, obs, var, ...) is never touched. Refused while another program has the file open.")
    repair.add_argument("file", help="An .h5ad file")
    repair.add_argument("--yes", action="store_true", help="Do not ask for confirmation")
    repair.add_argument("--state-dir", default=None, metavar="DIR",
                        help="The server's state directory (server.state_dir), so the repair takes the same lock as the server")
    repair.add_argument("--clear-write-flag", action="store_true",
                        help="Clear a stale 'open for writing' mark in the file's header (a program that wrote the file "
                             "crashed; HDF5 then refuses to open it). Only when no program has the file open; keeps the old "
                             "bytes so --restore-write-flag can put them back")
    repair.add_argument("--restore-write-flag", action="store_true",
                        help="Undo --clear-write-flag: put the old header bytes back (the file is marked again)")
    repair.add_argument("--copy-to", default=None, metavar="NEW.h5ad",
                        help="When the damaged group cannot be removed in place, write a repaired COPY of the file here "
                             "(a full copy)")
    repair.add_argument("--no-lock-check", action="store_true",
                        help="Repair even where this storage cannot tell whether another program has the file open "
                             "(dangerous: a program that has it open may then overwrite the repair)")
    repair.set_defaults(func=store_repair_command)
    parser.set_defaults(func=lambda args: (parser.print_help(), 1)[1])


def _config_max_read_mb(path):
    """server.max_read_mb of the configuration (``--config`` or ANNZARRO_CONFIG), or None."""
    if not path:
        return None
    from annzarro.cli import load_config
    config = load_config(config_path=path, env="production", exit_on_invalid=False)
    return (config.get("server") or {}).get("max_read_mb") or None


def store_check_command(args) -> int:
    max_read_mb = args.max_read_mb or _config_max_read_mb(getattr(args, "config", None))
    try:
        report = store_check.check_store(args.store, max_read_mb=max_read_mb)
    except store_check.StoreCheckError as exc:
        print(f"annzarro store check: {exc}", file=sys.stderr)
        return 2
    failed = store_check.exceeds(report, args.fail_on)
    report["fail_on"] = args.fail_on
    report["failed"] = failed
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(store_check.format_report(report))
    return 1 if failed else 0


def store_describe_command(args) -> int:
    from annzarro.agent import describe
    if args.layer and not args.gene:
        print("annzarro store describe: --layer needs --gene", file=sys.stderr)
        return 2
    kwargs = {} if args.stats_budget is None else {"stats_budget_s": args.stats_budget}
    try:
        doc = describe.describe_dataset(args.dataset, stats=args.stats, gene=args.gene, layer=args.layer,
                                        about=args.about, config_path=args.config, **kwargs)
    except describe.DescribeError as exc:
        print(f"annzarro store describe: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(doc, indent=2, ensure_ascii=False) if args.json else describe.format_text(doc))
    return 0


def store_annotate_command(args) -> int:
    from annzarro.core import dataset_annotate
    fields = {}
    if getattr(args, "from_json", None):
        try:
            with open(args.from_json, encoding="utf-8") as fh:
                loaded = json.load(fh)
        except (OSError, ValueError) as exc:
            print(f"annzarro store annotate: cannot read {args.from_json}: {exc}", file=sys.stderr)
            return 2
        if not isinstance(loaded, dict):
            print(f"annzarro store annotate: {args.from_json} is not a JSON object", file=sys.stderr)
            return 2
        fields.update(loaded)
    fields.update({name: getattr(args, name, None) for name in dataset_annotate.FIELDS
                   if getattr(args, name, None) not in (None, [])})
    readme = None
    if args.readme:
        try:
            with open(args.readme, encoding="utf-8") as fh:
                readme = fh.read()
        except (OSError, UnicodeDecodeError) as exc:
            print(f"annzarro store annotate: cannot read {args.readme}: {exc}", file=sys.stderr)
            return 2
    try:
        written = dataset_annotate.annotate_store(args.store, fields, readme)
    except dataset_annotate.AnnotateError as exc:
        print(f"annzarro store annotate: {exc}", file=sys.stderr)
        return 2
    for item in written:
        print(f"wrote {item}")
    return 0


_WRITE_FLAG_RISKS = """\
Before you clear the mark:
  1. A program may still be writing the file where this computer cannot see it, for example on another computer that uses
     the same network drive. Clearing the mark then opens a file that is still changing.
  2. Clearing removes the mark only. Anything the crashed program had not finished writing is still missing, so the file may
     open and show older or incomplete content, or may still fail to open.
  3. AnnZarro writes these header bytes itself (5 bytes: the flag and the header checksum) and keeps the old ones; undo with
     `annzarro store repair --restore-write-flag FILE`."""


def _write_flag_command(args, state_dir) -> int:
    from annzarro.core import dataset_panel_sets as ps
    from annzarro.core import h5ad_write_flag as wf
    try:
        if args.restore_write_flag:
            out = wf.restore_write_flag(args.file, state_dir, no_lock_check=args.no_lock_check)
            print(f"The old header bytes were put back ({out['old']} at offset {out['offset']}); the file is marked open for writing again.")
            return 0
        sb = wf.read_superblock(args.file)
        if sb is None or not sb["marked"]:
            print("This file is not marked as open for writing.")
            return 0
        if not args.yes:
            if not sys.stdin.isatty():
                print("annzarro store repair: not interactive; pass --yes to clear the mark", file=sys.stderr)
                return 2
            print(f"{args.file} is marked as open for writing (superblock version {sb['version']} at offset {sb['offset']}).")
            print(_WRITE_FLAG_RISKS)
            if input("Type 'clear' to clear the mark: ").strip().lower() != "clear":
                print("Nothing changed.")
                return 1
        out = wf.clear_write_flag(args.file, state_dir, no_lock_check=args.no_lock_check)
    except ps.PanelSetError as exc:
        print(f"annzarro store repair: {exc.message}", file=sys.stderr)
        for holder in (getattr(exc, "extra", {}) or {}).get("holders") or []:
            print(f"  open in: {holder['name']} ({holder['pid']})", file=sys.stderr)
        return 2
    print(f"Cleared. Old bytes {out['old']}, new bytes {out['new']} (flag byte and checksum, at offset {out['offset']}).")
    print("The file opens again." if out["reads"] else f"The file still cannot be read: {out['error']}")
    return 0 if out["reads"] else 2


def store_repair_command(args) -> int:
    from annzarro.core import dataset_panel_sets as ps
    from annzarro.core import h5ad_panel_sets
    state_dir = getattr(args, "state_dir", None)
    if state_dir:
        from annzarro.utils import paths
        paths.set_state_dir(state_dir)
    if getattr(args, "clear_write_flag", False) or getattr(args, "restore_write_flag", False):
        if getattr(args, "clear_write_flag", False) and getattr(args, "restore_write_flag", False):
            print("annzarro store repair: use --clear-write-flag or --restore-write-flag, not both", file=sys.stderr)
            return 2
        return _write_flag_command(args, state_dir)
    if not args.yes:
        if not sys.stdin.isatty():
            print("annzarro store repair: not interactive; pass --yes to repair", file=sys.stderr)
            return 2
        print(f"This unlinks the unreadable group of {args.file} and links an empty one in its place.")
        if input("Repair? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Nothing changed.")
            return 1
    try:
        out = h5ad_panel_sets.repair(args.file, state_dir=state_dir, no_lock_check=args.no_lock_check,
                                         copy_to=getattr(args, "copy_to", None))
    except ps.PanelSetError as exc:
        print(f"annzarro store repair: {exc.message}", file=sys.stderr)
        return 2
    print(out["message"])
    if out["repaired"]:
        print(f"Repaired {out['group']}.")
    return 0

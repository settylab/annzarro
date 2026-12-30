"""``annzarro agent check | connect | unlock | fingerprint | new-key`` and ``annzarro mcp --connect``: the command line of the helper.

    annzarro agent connect AZC1-... [--instance ID] --at ADDRESS [--at ADDRESS] [--name N] [--again] [--proxy P] [--ca FILE]
    annzarro agent connect ADDRESS AZC1-... [--name N] [--again] [--proxy P] [--ca FILE]
    annzarro agent connect --local [--name N]
    annzarro agent connect --app [--instance ID] [--name N]
    annzarro agent check ADDRESS AZC1-... [--proxy P] [--ca FILE]
    annzarro agent unlock
    annzarro agent fingerprint
    annzarro agent new-key [--now]
    annzarro mcp --connect ADDRESS
    annzarro mcp --connect --app

With the string of a prompt (``AZC1-...``) the agent makes a key of its own and prints a request code, which the user pastes into AnnZarro;
then the same command is run again. Neither text is secret.

There is no option that turns certificate checking off, and there never will be.
"""
from __future__ import annotations

import argparse
import os
import sys

from annzarro.agent.bridge import app, key_connect, key_local, key_mcp, local, records, sentences, ways

EXTRA_HELP = ("For an http address only this proxy is used; for an https address else that of HTTPS_PROXY or ALL_PROXY, and NO_PROXY is "
              "honoured. A SOCKS proxy (socks5h://host:port) needs the extra annzarro[socks].")
DEFAULT_NAME = "Agent"  # no account name: it is sent to the server and shown in its grant list (D5)


def _state_dir(args) -> str:
    if getattr(args, "state_dir", None):
        return os.path.expanduser(args.state_dir)
    return str(_server_config(args)["state_dir"])


def _server_config(args) -> dict:
    """The server's configuration, as a start would read it, with ``--state-dir`` in place of its own."""
    from annzarro.utils.config_manager import ConfigManager
    manager = ConfigManager()
    manager.load_config(env="production", config_path=getattr(args, "config", None), cli_args=args)
    config = {**manager.config["server"], "user_file": (manager.config.get("auth") or {}).get("user_file")}      # the administrator's log lies beside it
    if getattr(args, "state_dir", None):
        config["state_dir"] = os.path.expanduser(args.state_dir)
    return config


def _tls_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--proxy", help="Proxy to reach the server through, e.g. socks5h://127.0.0.1:1080. " + EXTRA_HELP)
    parser.add_argument("--ca", metavar="FILE", help="File of the certificate authority that signed the site's certificate, where this computer does not trust it")


def _where_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--state-dir", help="The state directory of the AnnZarro you started (server.state_dir)")
    parser.add_argument("--config", default=argparse.SUPPRESS, help="Configuration file of the AnnZarro you started")


def add_parsers(subparsers) -> None:
    agent = subparsers.add_parser("agent", help="Connect an AI agent to a running AnnZarro", description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = agent.add_subparsers(dest="agent_command", required=True)

    chk = sub.add_parser("check", help="Say which way an agent would take to an AnnZarro, or what is in its way (saves nothing)")
    chk.add_argument("url", metavar="ADDRESS")
    chk.add_argument("string", metavar="AZC1-...", help="The string of the prompt")
    _tls_args(chk)
    chk.set_defaults(func=cmd_check)

    con = sub.add_parser("connect", help="Ask an AnnZarro to take you as an agent")
    con.add_argument("url", nargs="?", metavar="ADDRESS")
    con.add_argument("string", nargs="?", metavar="AZC1-...", help="The string of the prompt. It is not secret")
    con.add_argument("--at", action="append", metavar="ADDRESS",
                     help="An address of the prompt, in place of the ADDRESS before the string. Give it once for each; they are tried in this order")
    con.add_argument("--again", action="store_true", help="Ask for a new connection although the saved one works")
    con.add_argument("--instance", metavar="ID", help="With --at, --local or --app: which running AnnZarro on this computer, by its instance id or the first 8 or more characters")
    con.add_argument("--local", action="store_true",
                     help="Connect to an AnnZarro you started on this computer, without a code (the owner still presses Allow)")
    con.add_argument("--app", action="store_true",
                     help="Connect to the AnnZarro desktop app running on this computer, without a code (the owner still presses Allow)")
    con.add_argument("--name", help="The name the user will see when asked to allow you")
    _tls_args(con)
    _where_args(con)
    con.set_defaults(func=cmd_connect)

    unl = sub.add_parser("unlock", help="Print a one-time key that unlocks the Agents panel in a page of the AnnZarro you started")
    unl.add_argument("--instance", metavar="ID", help="Which running AnnZarro: its instance id or the first 8 or more characters")
    _where_args(unl)
    unl.set_defaults(func=cmd_unlock)

    fin = sub.add_parser("fingerprint", help="Print the fingerprint of the key by which agents know the AnnZarro you run (not a secret)")
    _where_args(fin)
    fin.set_defaults(func=cmd_fingerprint)

    new = sub.add_parser("new-key", help="Give the AnnZarro you run a new key: in 8 days, without connecting any agent again, or --now")
    new.add_argument("--now", action="store_true", help="At once. Every agent is disconnected and must be connected again, and open pages lock. "
                     "For when somebody may have copied AnnZarro's files")
    _where_args(new)
    new.set_defaults(func=cmd_new_key)

    mcp = subparsers.add_parser("mcp", help="Run a stdio MCP server that forwards to an AnnZarro")
    mcp.add_argument("--connect", required=True, nargs="?", const=None, metavar="ADDRESS",
                     help="The address saved by `annzarro agent connect`; or give --app instead")
    mcp.add_argument("--app", action="store_true", help="The AnnZarro desktop app running on this computer")
    mcp.add_argument("--instance", metavar="ID", help="Which saved connection, if more than one has this address")
    mcp.add_argument("--name", help="Which of your agents, if this computer holds several for this address")
    mcp.add_argument("--proxy", help="Proxy to reach the server through. " + EXTRA_HELP)
    _where_args(mcp)
    mcp.set_defaults(func=cmd_mcp)


def _fail(msg: str, rc: int = 1) -> int:
    print(msg, file=sys.stderr)
    return rc


def cmd_check(args) -> int:
    return _said(lambda: key_connect.check(args.url, args.string, proxy=args.proxy, ca_file=args.ca))


def _say(said: sentences.Said, to=None) -> None:
    for line in said.lines():
        print(line, file=to)


def _said(step) -> int:
    """What ``step`` says, printed: on standard error where nothing was connected."""
    try:
        _say(step())
    except sentences.CannotConnect as e:
        _say(e.said, sys.stderr)
        return 1
    except (ValueError, local.LocalError, records.RecordError) as e:
        return _fail(str(e))
    return 0


def cmd_connect(args) -> int:
    name = args.name or DEFAULT_NAME
    if args.local or args.app:
        if args.url or args.at or args.local and args.app:
            return _fail("--local and --app take no address, and only one of the two is given.", 2)

        def here():
            run = app.read_endpoint(args.instance) if args.app else local.run_file_or_why(_state_dir(args), args.instance, local.SIGN_IN_NO_LOCAL)
            return key_local.connect(run, name, again=args.again)
        return _said(here)
    if args.at:
        if not args.url or args.string or len(args.at) > ways.MAX_ADDRESSES:
            return _fail(f"With --at, connect takes the string of a prompt (AZC1-...) and up to {ways.MAX_ADDRESSES} addresses, each after its own --at.", 2)

        def anywhere():
            instance = local.normalise_instance(args.instance) if args.instance else None
            runs = (lambda: app.read_endpoint(instance), lambda: local.read_run_file(_state_dir(args), instance))
            return key_local.connect_anywhere(args.at, args.url, name, runs, again=args.again, proxy=args.proxy, ca_file=args.ca)
        return _said(anywhere)
    if not args.string or args.instance:
        return _fail("connect needs the string of a prompt (AZC1-...) and its addresses (--at ADDRESS), or --local or --app. --instance goes with these.", 2)
    return _said(lambda: key_connect.connect(args.url, args.string, name, again=args.again, proxy=args.proxy, ca_file=args.ca))


def cmd_unlock(args) -> int:
    try:
        data = local.unlock(_state_dir(args), args.instance)
    except (local.LocalError, ValueError) as e:
        return _fail(str(e))
    port = data["port"]
    print(f"Unlock key (one use, valid for a few minutes): {data['key']}\n"
          f"This AnnZarro listens on port {port} of {data['machine']}. Paste the key only into a page that reaches that port. "
          f"Through an SSH tunnel: the tunnel must end at 127.0.0.1:{port}; after a restart of AnnZarro, make the tunnel again first.")
    return 0


def cmd_fingerprint(args) -> int:
    from annzarro.server.agent import identity  # the server's own files, read where the server runs
    try:
        print(identity.read({"state_dir": _state_dir(args)}).fingerprint)
    except (identity.IdentityError, ValueError) as e:
        return _fail(str(e))
    return 0


def cmd_new_key(args) -> int:
    from annzarro.server.agent import new_key_command  # the server's own files, changed where the server runs
    try:
        print(new_key_command.run(_server_config(args), args.now))
    except (new_key_command.Refused, ValueError) as e:
        return _fail(str(e))
    return 0


def cmd_mcp(args) -> int:
    if bool(args.connect) == args.app:
        return _fail("mcp --connect takes an address, or --app: one of the two.", 2)
    try:
        run = app.read_endpoint(args.instance) if args.app else None
        found = key_mcp.find(args.connect, args.name, run.instance if run else args.instance, run=run)
        if found is None and run:       # stdout stays the protocol's
            _say(key_local.connect(run, args.name or DEFAULT_NAME, wait=False), sys.stderr)
            found = key_mcp.find(None, args.name, run.instance, run=run)
    except sentences.CannotConnect as e:
        return _fail(e.said.text)
    except (ValueError, local.LocalError, records.RecordError) as e:
        return _fail(str(e))
    if found is None:
        return _fail(f"No saved connection for {args.connect}. Connect with the prompt from AnnZarro first.")
    return key_mcp.pump(key_mcp.Forwarder(found.files, proxy=args.proxy, state_dir=app.state_dir_of(run) if run else None))

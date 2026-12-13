"""``annzarro agent check | connect | unlock`` and ``annzarro mcp --connect``: the command line of the bridge.

    annzarro agent check URL --instance ID [--proxy P] [--ca FILE | --cert-sha256 H]
    annzarro agent connect URL --instance ID [--code-stdin] [--name N] [--proxy P] [--ca FILE | --cert-sha256 H]
    annzarro agent connect --local [--name N]
    annzarro agent connect --app [--instance ID] [--name N]
    annzarro agent unlock
    annzarro mcp --connect URL
    annzarro mcp --connect --app

The pairing code is read from standard input (``--code-stdin``), from ANNZARRO_PAIRING_CODE, or asked for at a terminal:
a command line is readable by every user of the machine. ``--code`` still works and warns.

There is no option that turns certificate checking off, and there never will be.
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys

from annzarro.agent.bridge import app, connect, local, mcp_stdio, reach, tokens, transport

EXTRA_HELP = ("The proxy comes from --proxy, else HTTPS_PROXY (HTTP_PROXY for http://), else ALL_PROXY; NO_PROXY is "
              "honoured. A SOCKS proxy (socks5h://host:port) needs the extra annzarro[socks].")


DEFAULT_NAME = "AnnZarro bridge"  # no account name: it is sent to the server and shown in its grant list (D5)
SHORT_ID = "A short instance id is a weak check; use the full 32 characters from the Connect text."
CODE_ENV = "ANNZARRO_PAIRING_CODE"
CODE_IN_ARGV = ("Warning: --code puts the pairing code on the command line, where other users of this computer can read it. "
                "Use --code-stdin or " + CODE_ENV + " instead.")
NO_CODE = ("connect needs the pairing code: give --code-stdin and write the code to standard input, set " + CODE_ENV +
           ", or run this at a terminal to be asked for it.")


def _default_name() -> str:
    return DEFAULT_NAME


def _short_id_note(instance) -> str:
    return " " + SHORT_ID if instance and len(instance.strip()) < 32 else ""


def _state_dir(args) -> str:
    if getattr(args, "state_dir", None):
        return os.path.expanduser(args.state_dir)
    from annzarro.utils.config_manager import ConfigManager
    manager = ConfigManager()
    manager.load_config(env="production", config_path=getattr(args, "config", None), cli_args=args)
    return str(manager.config["server"]["state_dir"])


def _state_dir_or_none(args):
    """The state directory where it can be found; None where it cannot (an agent on another computer has no run file)."""
    try:
        return _state_dir(args)
    except Exception:  # no configuration to read, an unreadable file: the run file simply is not there for this agent
        return None


def _tls_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--proxy", help="Proxy to reach the server through, e.g. socks5h://127.0.0.1:1080. " + EXTRA_HELP)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--ca", metavar="FILE", help="Certificate authority file that signed the server's certificate")
    group.add_argument("--cert-sha256", metavar="HEX", help="SHA-256 fingerprint of the server's certificate, from the "
                       "Connect text. It alone decides: the certificate's chain and host name are not checked, and the "
                       "fingerprint is compared before anything is sent")


def _where_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--state-dir", help="The state directory of the AnnZarro you started (server.state_dir)")
    parser.add_argument("--config", default=argparse.SUPPRESS, help="Configuration file of the AnnZarro you started")


def add_parsers(subparsers) -> None:
    agent = subparsers.add_parser("agent", help="Connect an AI agent to a running AnnZarro", description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = agent.add_subparsers(dest="agent_command", required=True)

    chk = sub.add_parser("check", help="Say which hop to an AnnZarro fails (sends no code and no secret)")
    chk.add_argument("url")
    chk.add_argument("--instance", required=True, help="The instance id from the Connect text (8 to 32 hexadecimal characters; give all 32)")
    _tls_args(chk)
    chk.set_defaults(func=cmd_check)

    con = sub.add_parser("connect", help="Pair with an AnnZarro and save the token (mode 0600)")
    con.add_argument("url", nargs="?")
    con.add_argument("--instance", help="The instance id from the Connect text (8 to 32 hexadecimal characters; give all 32)")
    code = con.add_mutually_exclusive_group()
    code.add_argument("--code-stdin", action="store_true", help="Read the one-time pairing code from standard input "
                      "(without it: " + CODE_ENV + ", else a prompt at a terminal)")
    code.add_argument("--code", help="The pairing code on the command line, where other users of this computer can read it")
    con.add_argument("--local", action="store_true",
                     help="Connect to an AnnZarro you started on this computer, without a code (the owner still presses Allow)")
    con.add_argument("--app", action="store_true",
                     help="Connect to the AnnZarro desktop app running on this computer, without a code (the owner still presses Allow)")
    con.add_argument("--name", help="The name the user will see when asked to allow you")
    _tls_args(con)
    _where_args(con)
    con.set_defaults(func=cmd_connect)

    unl = sub.add_parser("unlock", help="Print a one-time key that unlocks the Agents panel in a page of the AnnZarro you started")
    unl.add_argument("--instance", help="Which running AnnZarro: its instance id or the first 8 or more characters")
    _where_args(unl)
    unl.set_defaults(func=cmd_unlock)

    mcp = subparsers.add_parser("mcp", help="Run a stdio MCP server that forwards to an AnnZarro")
    mcp.add_argument("--connect", required=True, nargs="?", const=None, metavar="URL",
                     help="The address saved by `annzarro agent connect`; or give --app instead")
    mcp.add_argument("--app", action="store_true", help="The AnnZarro desktop app running on this computer")
    mcp.add_argument("--instance", help="Which saved connection, if more than one has this address")
    mcp.add_argument("--proxy", help="Proxy to reach the server through. " + EXTRA_HELP)
    _where_args(mcp)
    mcp.set_defaults(func=cmd_mcp)


def _fail(msg: str, rc: int = 1) -> int:
    print(msg, file=sys.stderr)
    return rc


def cmd_check(args) -> int:
    try:
        res = reach.check_reach(args.url, args.instance, proxy=args.proxy, ca_file=args.ca, pin=args.cert_sha256)
    except ValueError as e:
        return _fail(str(e), 2)
    if res.ok:
        print(res.message + _short_id_note(args.instance))
        return 0
    return _fail(f"[{res.step}] {res.message}")


def _pairing_code(args) -> str:
    """The code from ``--code`` (with a warning), standard input, the environment or a prompt; "" where there is none."""
    if args.code:
        print(CODE_IN_ARGV, file=sys.stderr)
        return args.code
    if args.code_stdin:
        return sys.stdin.readline().strip() or "-"  # an empty line is a malformed code, not "none given"
    if os.environ.get(CODE_ENV):
        return os.environ[CODE_ENV]
    if sys.stdin is not None and sys.stdin.isatty():
        try:
            return getpass.getpass("Pairing code (XXXX-XXXX): ")
        except (EOFError, KeyboardInterrupt):
            return ""
    return ""


def cmd_connect(args) -> int:
    name = args.name or _default_name()
    try:
        if args.app:
            if args.url or args.code or args.code_stdin or args.local:
                return _fail("--app takes no address, no code and no --local.", 2)
            run = app.read_endpoint(args.instance)
            out = connect.connect_local(app.state_dir_of(run), name, instance=run.instance)
        elif args.local:
            if args.url or args.code or args.code_stdin:
                return _fail("--local takes no address and no code.", 2)
            out = connect.connect_local(_state_dir(args), name, instance=args.instance)
        else:
            if not (args.url and args.instance):
                return _fail("connect needs URL and --instance (or --local).", 2)
            code = _pairing_code(args)
            if not code:
                return _fail(NO_CODE, 2)
            out = connect.connect_with_code(args.url, args.instance, code, name, proxy=args.proxy,
                                            ca_file=args.ca, pin=args.cert_sha256, state_dir=_state_dir_or_none(args))
    except (ValueError, connect.ConnectError, local.LocalError, tokens.TokenFileError, transport.StepError) as e:
        return _fail(getattr(e, "message", None) or str(e))
    print(f"Connected as '{name}' to instance {out['instance'][:8]}. The connection is {out['status']}: the user must "
          f"press Allow in AnnZarro. Token saved in {out['path']}.{_short_id_note(args.instance)}")
    return 0


def cmd_unlock(args) -> int:
    try:
        data = connect.unlock(_state_dir(args), instance=args.instance)
    except (local.LocalError, ValueError, connect.ConnectError) as e:
        return _fail(str(e))
    port = data["port"]
    print(f"Unlock key (one use, valid for a few minutes): {data['key']}\n"
          f"This AnnZarro listens on port {port} of {data['machine']}. Paste the key only into a page that reaches that port. "
          f"Through an SSH tunnel: the tunnel must end at 127.0.0.1:{port}; after a restart of AnnZarro, make the tunnel again first.")
    return 0


def cmd_mcp(args) -> int:
    if bool(args.connect) == args.app:
        return _fail("mcp --connect takes an address, or --app: one of the two.", 2)
    try:
        if args.app:
            return _mcp_app(args)
        return mcp_stdio.run(args.connect, instance=args.instance, proxy=args.proxy, state_dir=_state_dir_or_none(args))
    except (tokens.TokenFileError, local.LocalError, connect.ConnectError, transport.StepError) as e:
        return _fail(getattr(e, "message", None) or str(e))


def _mcp_app(args) -> int:
    """The saved connection of the running app, over the address of its run file; with none saved, ``--local``'s pending grant first
    (stdout stays the protocol's)."""
    run = app.read_endpoint(args.instance)
    state = app.state_dir_of(run)
    if not tokens.token_path(run.instance).exists():
        connect.connect_local(state, DEFAULT_NAME, instance=run.instance)
        print("Connected. The user must press Allow in AnnZarro.", file=sys.stderr)
    return mcp_stdio.serve(tokens.load(run.instance), state_dir=state)

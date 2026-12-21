"""``annzarro agent check | connect | unlock | fingerprint | new-key`` and ``annzarro mcp --connect``: the command line of the bridge.

    annzarro agent connect ADDRESS AZC1-... [--name N] [--again] [--proxy P] [--ca FILE]
    annzarro agent check URL AZC1-...
    annzarro agent check URL --instance ID [--proxy P] [--ca FILE | --cert-sha256 H]
    annzarro agent connect URL --instance ID [--code-file | --code-stdin] [--name N] [--proxy P] [--ca FILE | --cert-sha256 H]
    annzarro agent connect --local [--name N]
    annzarro agent connect --app [--instance ID] [--name N]
    annzarro agent unlock
    annzarro agent fingerprint
    annzarro agent new-key [--now]
    annzarro mcp --connect URL
    annzarro mcp --connect --app

With the string of a prompt (``AZC1-...``) the agent makes a key of its own and prints a request code, which the user pastes into AnnZarro;
then the same command is run again. Neither text is secret.

The pairing code of the other way is never part of a command line, which every user of the computer can read (M2-CONTRACT 3k): with
``--code-file`` it is written into a private file (the command is run twice), ``--code-stdin`` is for a program that owns
this command's standard input, and at a terminal it is asked for without echo.

There is no option that turns certificate checking off, and there never will be.
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys

from annzarro.agent.bridge import app, code_file, connect, local, mcp_stdio, reach, sentences, tokens, transport
from annzarro.utils.plain_http import PLAIN_HTTP_NOTE, UNDECLARED_PROXY_NOTE

EXTRA_HELP = ("The proxy comes from --proxy, else HTTPS_PROXY (HTTP_PROXY for http://), else ALL_PROXY; NO_PROXY is "
              "honoured. A SOCKS proxy (socks5h://host:port) needs the extra annzarro[socks].")


DEFAULT_NAME = "AnnZarro bridge"  # no account name: it is sent to the server and shown in its grant list (D5)
SHORT_ID = "A short instance id is a weak check; use the full 32 characters from the Connect text."
CODE_IN_ARGV = ("A code on the command line can be read by other users of this computer. Ask the user for a new code and "
                "use --code-file.")
NO_CODE = ("connect needs the pairing code: run it with --code-file, which says where to write the code (or with "
           "--code-stdin, or at a terminal, which asks for it).")
NO_CODE_FILE_HERE = ("--code-file is not available on Windows. Run this command without it at a terminal, which asks for "
                     "the code.")
WINDOWS = os.name == "nt"


def _default_name() -> str:
    return DEFAULT_NAME


def _short_id_note(instance) -> str:
    return " " + SHORT_ID if instance and len(instance.strip()) < 32 else ""


def _state_dir(args) -> str:
    if getattr(args, "state_dir", None):
        return os.path.expanduser(args.state_dir)
    return str(_server_config(args)["state_dir"])


def _server_config(args) -> dict:
    """The server's configuration, as a start would read it, with ``--state-dir`` in place of its own."""
    from annzarro.utils.config_manager import ConfigManager
    manager = ConfigManager()
    manager.load_config(env="production", config_path=getattr(args, "config", None), cli_args=args)
    config = dict(manager.config["server"])
    if getattr(args, "state_dir", None):
        config["state_dir"] = os.path.expanduser(args.state_dir)
    return config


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
    chk.add_argument("url", metavar="URL")
    chk.add_argument("string", nargs="?", metavar="AZC1-...", help="The string of the prompt: say which way an agent would take")
    chk.add_argument("--instance", metavar="ID", help="The instance id from the Connect text (8 to 32 hexadecimal characters; give all 32)")
    _tls_args(chk)
    chk.set_defaults(func=cmd_check)

    con = sub.add_parser("connect", help="Pair with an AnnZarro and save the token (mode 0600)")
    con.add_argument("url", nargs="?", metavar="URL")
    con.add_argument("string", nargs="?", metavar="AZC1-...", help="The string of the prompt. It is not secret")
    con.add_argument("--again", action="store_true", help="With AZC1-...: ask for a new connection although the saved one works")
    con.add_argument("--instance", metavar="ID", help="The instance id from the Connect text (8 to 32 hexadecimal characters; give all 32)")
    code = con.add_mutually_exclusive_group()
    code.add_argument("--code-file", action="store_true",
                      help="Read the one-time pairing code from a private file: run once to make it, write the code, run again")
    code.add_argument("--code-stdin", action="store_true",
                      help="Read the code from standard input (for a program that starts this command itself)")
    code.add_argument("--code", help=argparse.SUPPRESS)  # removed: kept to say why (M2-CONTRACT 3k)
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
    mcp.add_argument("--connect", required=True, nargs="?", const=None, metavar="URL",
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


def _check_by_key(args) -> int:
    from annzarro.agent.bridge import key_connect
    if args.instance or args.cert_sha256:
        return _fail("With the string of a prompt only --proxy and --ca apply.", 2)
    try:
        _say(key_connect.check(args.url, args.string, proxy=args.proxy, ca_file=args.ca))
    except sentences.CannotConnect as e:
        _say(e.said, sys.stderr)
        return 1
    except ValueError as e:
        return _fail(str(e), 2)
    return 0


def cmd_check(args) -> int:
    if args.string:
        return _check_by_key(args)
    if not args.instance:
        return _fail("Give the string of the prompt (AZC1-...), or --instance ID.", 2)
    try:
        res = reach.check_reach(args.url, args.instance, proxy=args.proxy, ca_file=args.ca, pin=args.cert_sha256)
    except ValueError as e:
        return _fail(str(e), 2)
    if res.ok:
        print(res.message + _short_id_note(args.instance))
        return 0
    return _fail(f"[{res.step}] {res.message}")


def _at_a_terminal() -> bool:
    return sys.stdin is not None and sys.stdin.isatty()


def _pairing_code(args) -> str:
    """The code from standard input or from a prompt that does not echo; "" where there is neither."""
    if args.code_stdin:
        return sys.stdin.readline().strip() or "-"  # an empty line is a malformed code, not "none given"
    if _at_a_terminal():
        try:
            return getpass.getpass("Pairing code: ")
        except (EOFError, KeyboardInterrupt):
            return ""
    return ""


def _say(said: sentences.Said, to=None) -> None:
    for line in said.lines():
        print(line, file=to)


def _connect_by_key(args) -> int:
    from annzarro.agent.bridge import key_connect, records
    if args.local or args.app or args.code_file or args.code_stdin or args.instance or args.cert_sha256:
        return _fail("With the string of a prompt only --name, --again, --proxy and --ca apply.", 2)
    try:
        _say(key_connect.connect(args.url, args.string, args.name or _default_name(), again=args.again, proxy=args.proxy, ca_file=args.ca))
    except sentences.CannotConnect as e:
        _say(e.said, sys.stderr)
        return 1
    except (ValueError, records.RecordError) as e:
        return _fail(str(e))
    return 0


def _connect_here(run, args) -> int:
    """``--local`` and ``--app`` at an AnnZarro whose run file names its door."""
    from annzarro.agent.bridge import key_local, records
    try:
        _say(key_local.connect(run, args.name or _default_name(), again=args.again))
    except sentences.CannotConnect as e:
        _say(e.said, sys.stderr)
        return 1
    except records.RecordError as e:
        return _fail(str(e))
    return 0


def cmd_connect(args) -> int:
    name = args.name or _default_name()
    if args.string is not None:
        return _connect_by_key(args)
    if args.code is not None:
        return _fail(CODE_IN_ARGV, 2)
    has_code = args.code_file or args.code_stdin
    try:
        if args.app:
            if args.url or has_code or args.local:
                return _fail("--app takes no address, no code and no --local.", 2)
            run = app.read_endpoint(args.instance)
            if run.entrance:
                return _connect_here(run, args)
            out = connect.connect_local(app.state_dir_of(run), name, instance=run.instance)
        elif args.local:
            if args.url or has_code:
                return _fail("--local takes no address and no code.", 2)
            run = local.find_run_file(_state_dir(args), args.instance)
            if run is not None and run.entrance:
                return _connect_here(run, args)
            out = connect.connect_local(_state_dir(args), name, instance=args.instance)
        else:
            if not (args.url and args.instance):
                return _fail("connect needs URL and --instance (or --local).", 2)
            if args.code_file and WINDOWS:
                return _fail(NO_CODE_FILE_HERE, 2)
            if not (args.code_file or args.code_stdin or _at_a_terminal()):
                return _fail(NO_CODE, 2)  # a usage error, whatever the address
            state_dir = _state_dir_or_none(args)
            # no code is asked for, or taken from its file, where it would not be sent
            why = connect.refusal(args.url, local.find_run_file(state_dir, args.instance) is not None, args.proxy)
            if why:
                return _fail(why)
            target = transport.parse_url(args.url)
            if target.scheme == "http" and not target.is_loopback:  # the server decides: ask it before a code is taken
                found = reach.check_reach(args.url, args.instance, proxy=args.proxy, ca_file=args.ca, pin=args.cert_sha256)
                if not found.ok:
                    return _fail(found.message)
            if args.code_file:
                named = reach.normalise_instance(args.instance)  # hexadecimal: a plain file name
                code = code_file.take(named)
                if code is None:  # a step, not a failure: nothing was sent
                    print(code_file.WRITE_HERE.format(path=code_file.path_of(named)))
                    return 0
            else:
                code = _pairing_code(args)
            if not code:
                return _fail(NO_CODE, 2)
            out = connect.connect_with_code(args.url, args.instance, code, name, proxy=args.proxy,
                                            ca_file=args.ca, pin=args.cert_sha256, state_dir=state_dir)
    except (ValueError, code_file.CodeFileError, connect.ConnectError, local.LocalError, tokens.TokenFileError,
            transport.StepError) as e:
        return _fail(getattr(e, "message", None) or str(e))
    print(f"Connected as '{name}' to instance {out['instance'][:8]}. The connection is {out['status']}: the user must "
          f"press Allow in AnnZarro. Token saved in {out['path']}.{_short_id_note(args.instance)}")
    # its own knowledge of the address first: the answer's field can be taken out on the way
    address = transport.parse_url(args.url) if args.url else None          # --local and --app take none
    if address is not None and address.scheme == "http" and not address.is_loopback:
        print(f"Tell the user: {PLAIN_HTTP_NOTE}")
    elif out.get("plain_http"):     # the user's end may be HTTPS: then the server's reason says what would help
        print(f"Tell the user: {UNDECLARED_PROXY_NOTE if out.get('undeclared_proxy') else PLAIN_HTTP_NOTE}")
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
        if args.app:
            return _mcp_app(args)
        from annzarro.agent.bridge import key_mcp
        found = key_mcp.find(args.connect, args.name, args.instance)
        if found:
            return mcp_stdio.pump(key_mcp.Forwarder(found.files, proxy=args.proxy))
        return mcp_stdio.run(args.connect, instance=args.instance, proxy=args.proxy, state_dir=_state_dir_or_none(args))
    except sentences.CannotConnect as e:
        return _fail(e.said.text)
    except (ValueError, tokens.TokenFileError, local.LocalError, connect.ConnectError, transport.StepError) as e:
        return _fail(getattr(e, "message", None) or str(e))


def _mcp_app(args) -> int:
    """The saved connection of the running app, over the address of its run file; with none saved, ``--local``'s pending grant first
    (stdout stays the protocol's)."""
    run = app.read_endpoint(args.instance)
    state = app.state_dir_of(run)
    if run.entrance:
        from annzarro.agent.bridge import key_local, key_mcp
        found = key_mcp.find(None, args.name, run.instance, run=run)
        if found is None and not tokens.token_path(run.instance).exists():
            _say(key_local.connect(run, args.name or DEFAULT_NAME, wait=False), sys.stderr)
            found = key_mcp.find(None, args.name, run.instance, run=run)
        if found is not None:
            return mcp_stdio.pump(key_mcp.Forwarder(found.files, proxy=args.proxy, state_dir=state))
    if not tokens.token_path(run.instance).exists():
        connect.connect_local(state, DEFAULT_NAME, instance=run.instance)
        print("Connected. The user must press Allow in AnnZarro.", file=sys.stderr)
    return mcp_stdio.serve(tokens.load(run.instance), state_dir=state)

#!/usr/bin/env python3
"""
Command-line interface for Annzarro

This module provides the main entry point for the Annzarro CLI.
"""

import argparse
import logging
import sys
import os
import json
import yaml
import getpass
import signal
import time
import subprocess
from pathlib import Path
from typing import List, Optional, Dict, Any, Tuple

import annzarro
from annzarro.server import run_server
from annzarro.utils import paths
from annzarro.utils.config_manager import ConfigManager, config_manager
from annzarro.utils import private_files

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

logger = logging.getLogger("annzarro")

def load_config(
    config_path: Optional[str] = None,
    env: str = "development",
    cli_args: Optional[argparse.Namespace] = None,
    exit_on_invalid: bool = True
) -> Dict[str, Any]:
    """
    Load configuration using the configuration manager.
    
    Args:
        config_path: Path to configuration file (optional)
        env: Environment name (development, production)
        cli_args: Command line arguments
        
    Returns:
        Configuration dictionary
    """
    # Load configuration using the manager. Every override (--config file,
    # environment, CLI flags) is merged BEFORE validation, so a flag can supply
    # a value that no file provides.
    try:
        config = config_manager.load_config(env=env, config_path=config_path, cli_args=cli_args)
    except (FileNotFoundError, ValueError) as e:
        logger.error(f"Configuration error: {e}")
        sys.exit(1)
    
    # Validate configuration
    is_valid, errors = config_manager.validate_config()
    if not is_valid and exit_on_invalid:
        for error in errors:
            logger.error(f"Configuration error: {error}")
        logger.error("Configuration is invalid. Exiting.")
        sys.exit(1)
    
    # Log configuration source information
    config_info = config_manager.get_config_info()
    if config_info["sources"]:
        logger.info(f"Configuration loaded from: {', '.join(config_info['sources'].keys())}")
    
    return config

def start_server(args: argparse.Namespace) -> int:
    """
    Start the Annzarro server
    
    Args:
        args: Command line arguments
        
    Returns:
        Exit code
    """
    # Process venv_path if specified
    venv_path = getattr(args, 'venv_path', None)
    if venv_path:
        logger.info(f"Using custom virtual environment: {venv_path}")
        # If venv_path is specified, set the Python path for the process
        # This is a no-op for now as we're not using the venv in the server process itself
        # but we're accepting the parameter to avoid argument parsing errors
    
    # Load configuration - default to production for security, use development only when explicitly requested
    env = "development" if getattr(args, "development", False) else "production"
    logger.info(f"Starting server in {env} mode")
    # CLI flags (--host, --port, --data-dir, --auth-disabled) are applied by
    # the configuration manager, before validation. It also forces
    # authentication on for a non-loopback host unless --auth-disabled or
    # ANNZARRO_AUTH_DISABLED says otherwise.
    config = load_config(
        config_path=args.config,
        env=env,
        cli_args=args
    )
    if not config.get('auth', {}).get('enabled'):
        logger.info("Authentication disabled")
    
    for warning in paths.state_dir_warnings(config.get("server", {})):
        logger.warning(warning)

    # Convert to flat structure for the server
    flask_config = config_manager.to_flask_config()

    from annzarro.server import dataset_sets_policy
    problem = dataset_sets_policy.check_config(flask_config)
    if problem:
        logger.error(f"Configuration error: {problem}")
        return 1
    dataset_sets_policy.announce(flask_config)
    from annzarro.server import refresh_policy
    problem = refresh_policy.check_config(flask_config)
    if problem:
        logger.error(f"Configuration error: {problem}")
        return 1
    
    # A detached server re-runs this command in a child process; hand it the
    # same configuration inputs, not just host/port/data-dir.
    detach_args = []
    if getattr(args, 'state_dir', None):
        detach_args += ['--state-dir', os.path.abspath(os.path.expanduser(args.state_dir))]
    if getattr(args, 'idle_stop', None) is not None:
        detach_args += ['--idle-stop', str(args.idle_stop)]
    if args.config:
        detach_args += ['--config', os.path.abspath(os.path.expanduser(args.config))]
    if getattr(args, 'development', False):
        detach_args.append('--development')
    
    # Check explicit user preference
    no_browser = getattr(args, 'no_browser', False)
    
    # Check environment variable for headless mode
    if os.environ.get('ANNZARRO_HEADLESS') is not None:
        no_browser = True
        logger.debug("Headless mode detected via environment variable, disabling browser")
    
    # Start the server with the configuration from the config manager
    # Pass config as config_file to handle the special case
    started = run_server(
        config_file=flask_config, 
        detach=args.detach,
        no_browser=no_browser,
        detach_args=detach_args
    )
    
    return 1 if started is False else 0

def _is_annzarro_server(proc) -> bool:
    """Whether ``proc`` (a psutil.Process) is a detached AnnZarro server: run
    by this user as ``<python> -m annzarro.cli start ...`` (the command
    ``annzarro start --detach`` launches)."""
    try:
        if hasattr(os, "getuid") and proc.uids().real != os.getuid():
            return False
        args = proc.cmdline()
    except Exception:
        return False
    return "annzarro.cli" in args and "start" in args[args.index("annzarro.cli"):]


#: how long `stop` waits before SIGKILL (chosen): waitress gives a request in flight (an agent's wait) 5 s before the exit handlers run
STOP_WAIT_S = 15


def stop_server(args: argparse.Namespace) -> int:
    """
    Stop a server started with ``annzarro start --detach``.

    The PID comes only from the per-user state directory (``~/.annzarro``),
    never from the shared temp directory, where anyone on the machine could
    plant a file naming a process of yours. Before signalling, the PID must
    still belong to an AnnZarro process of this user; PIDs are reused, and a
    stale file must not kill whatever runs under that number now.
    
    Args:
        args: Command line arguments
        
    Returns:
        Exit code
    """
    import psutil
    from annzarro.utils.paths import pid_file as default_pid_file

    if getattr(args, 'state_dir', None) or getattr(args, 'config', None):
        # Before any server configuration is loaded the state directory comes
        # from the flag, else from the named configuration file.
        manager = ConfigManager()
        try:
            manager.load_config(env="production", config_path=getattr(args, 'config', None), cli_args=args)
        except (FileNotFoundError, ValueError) as e:
            logger.error(f"Configuration error: {e}")
            return 1
    pid_file = default_pid_file()
    if not pid_file.exists():
        logger.error(f"No server to stop: {pid_file} not found. `annzarro stop` stops a "
                     "server started with `annzarro start --detach`; stop a foreground "
                     "server with Ctrl+C.")
        return 1
    try:
        st = pid_file.stat()
        if hasattr(os, "getuid") and st.st_uid != os.getuid():
            logger.error(f"Refusing to use {pid_file}: it is not owned by you")
            return 1
        pid = int(pid_file.read_text(encoding="utf-8").strip())
    except (OSError, ValueError) as e:
        logger.error(f"Unreadable PID file {pid_file}: {e}")
        return 1

    try:
        proc = psutil.Process(pid)
    except psutil.NoSuchProcess:
        logger.warning(f"Process {pid} is not running; removing the stale PID file")
        pid_file.unlink(missing_ok=True)
        return 0
    if not _is_annzarro_server(proc):
        logger.error(f"PID file {pid_file} names process {pid}, which is not an AnnZarro "
                     "server of yours (the PID was probably reused). Not signalling it; "
                     "removing the stale PID file.")
        pid_file.unlink(missing_ok=True)
        return 1

    logger.info(f"Stopping AnnZarro server (PID: {pid})")
    try:
        proc.terminate()
        try:
            proc.wait(timeout=STOP_WAIT_S)
        except psutil.TimeoutExpired:
            logger.warning("Server did not terminate gracefully, sending SIGKILL")
            proc.kill()
    except psutil.NoSuchProcess:
        pass
    pid_file.unlink(missing_ok=True)
    from annzarro.utils import server_record
    server_record.remove(pid_file.parent)
    logger.info("Server stopped successfully")
    return 0

def _record_cli_audit(auth_manager, config, action, target=None, detail=None, outcome="ok"):
    """Write the admin audit record of a command-line change (``via: cli:<os user>``).

    The records land in ``annzarro_admin/`` beside the users file, where the
    server's own admin actions go. A failure to write one is logged, not
    fatal: the change itself is already made."""
    from .server.admin import audit, audit_max_mb, state_dir
    try:
        who = getpass.getuser()
        server = (config or {}).get("server") or {}
        directory = state_dir({"user_file": auth_manager.user_file}, create=True)
        audit.append(directory, actor=who, addr=None, via=f"cli:{who}", action=action, target=target,
                     detail=detail, outcome=outcome, max_mb=audit_max_mb(server))
    except Exception as exc:
        logger.warning(f"Could not write the audit record of {action} {target}: {exc}")


def _dir_owner(path):
    """(uid, name) of whoever owns the directory ``path``; None if it does not exist."""
    try:
        uid = os.stat(path).st_uid
    except OSError:
        return None
    try:
        import pwd
        return uid, pwd.getpwuid(uid).pw_name
    except (ImportError, KeyError):
        return uid, str(uid)


def _wrong_account(user_file):
    """Why the current OS account must not change this users file, or None.

    The server's account owns the users file's directory, and the audit log and
    users file the server rewrites live there. A command run as another account
    (typically ``sudo annzarro user add`` as root) would create files the server
    can no longer write, so every admin change on the web would fail."""
    if not hasattr(os, "geteuid"):
        return None
    owner = _dir_owner(os.path.dirname(os.path.abspath(user_file)))
    if owner is None or owner[0] == os.geteuid():
        return None
    return (f"The users file's directory belongs to '{owner[1]}', not to the account running this command. "
            f"Run it as that account (sudo -u {owner[1]} annzarro user ...); files created here would be "
            "unwritable for the server.")


def manage_users(args: argparse.Namespace) -> int:
    """
    Manage users for the Annzarro server
    
    Args:
        args: Command line arguments
        
    Returns:
        Exit code
    """
    from .server.auth import AuthManager, LastAdminError, resolve_user_file
    
    # The same environment `annzarro start` runs with (production), so a
    # user_file set for production is the file both of them use
    config = load_config(config_path=args.config, env="production")
    
    # Extract user file path from full config
    if "auth" in config and "user_file" in config["auth"]:
        user_file = config["auth"]["user_file"]
    else:
        user_file = "users.json"
    
    problem = _wrong_account(resolve_user_file(user_file))
    if problem and args.user_command != "list":
        logger.error(problem)
        return 1

    # Ensure user file directory exists
    user_file_dir = os.path.dirname(user_file)
    if user_file_dir and not os.path.exists(user_file_dir):
        private_files.makedirs(user_file_dir)
    
    # Initialize auth manager
    auth_manager = AuthManager(user_file=user_file)
    auth_manager.agent_config = config_manager.to_flask_config()

    if args.user_command == "add":
        # Get username
        username = args.username
        if not username:
            username = input("Username: ").strip()
            
        # Check if user already exists
        if auth_manager.get_user(username):
            logger.error(f"User '{username}' already exists")
            return 1
            
        # Get password securely
        password = args.password
        if not password:
            password = getpass.getpass("Password: ")
            password_confirm = getpass.getpass("Confirm password: ")
            
            if password != password_confirm:
                logger.error("Passwords do not match")
                return 1
                
        # Add user
        if not auth_manager.add_user(username, password, is_admin=args.admin):
            logger.error(f"User '{username}' already exists")
            return 1
        _record_cli_audit(auth_manager, config, "user.add", username, {"is_admin": bool(args.admin)})
        logger.info(f"User '{username}' added successfully")
        
    elif args.user_command == "remove":
        # Get username
        username = args.username
        if not username:
            username = input("Username to remove: ").strip()
            
        # Check if user exists
        if not auth_manager.get_user(username):
            logger.error(f"User '{username}' does not exist")
            return 1
            
        # Remove user
        try:
            auth_manager.remove_user(username, force=args.force)
        except LastAdminError:
            _record_cli_audit(auth_manager, config, "user.remove", username, None, "refused:last_admin")
            logger.error(f"'{username}' is the last admin; removing them would leave the server without one. "
                         "Make another user an admin first, or pass --force.")
            return 1
        _record_cli_audit(auth_manager, config, "user.remove", username, {"force": True} if args.force else None)
        logger.info(f"User '{username}' removed successfully")
        
    elif args.user_command == "passwd":
        username = args.username or input("Username: ").strip()
        if not auth_manager.get_user(username):
            logger.error(f"User '{username}' does not exist")
            return 1
        password = args.password
        if not password:
            password = getpass.getpass("New password: ")
            if password != getpass.getpass("Confirm new password: "):
                logger.error("Passwords do not match")
                return 1
        if not password:
            logger.error("Empty password refused")
            return 1
        auth_manager.set_password(username, password)
        _record_cli_audit(auth_manager, config, "user.password", username)
        logger.info(f"Password of '{username}' changed; their existing logins are signed out and their agents ended")

    elif args.user_command == "set-admin":
        username = args.username or input("Username: ").strip()
        try:
            found = auth_manager.set_admin(username, not args.no_admin, force=args.force)
        except LastAdminError:
            _record_cli_audit(auth_manager, config, "user.set_admin", username, {"is_admin": False},
                              "refused:last_admin")
            logger.error(f"'{username}' is the last admin; revoking it would leave the server without one. "
                         "Make another user an admin first, or pass --force.")
            return 1
        if not found:
            logger.error(f"User '{username}' does not exist")
            return 1
        _record_cli_audit(auth_manager, config, "user.set_admin", username, {"is_admin": not args.no_admin})
        logger.info(f"User '{username}' is {'no longer ' if args.no_admin else 'now '}an admin")

    elif args.user_command == "unlock":
        username = args.username or input("Username: ").strip()
        cleared = auth_manager.unlock(username, args.address)
        if cleared is None:
            logger.error(f"User '{username}' does not exist")
            return 1
        _record_cli_audit(auth_manager, config, "user.unlock", username,
                          {"address": args.address, "cleared": cleared})
        logger.info(f"Cleared {cleared} failed-login record(s) of '{username}'")

    elif args.user_command == "access":
        return _user_access(args, auth_manager, config, user_file)

    elif args.user_command == "list":
        # List users
        users = auth_manager.get_users()
        if not users:
            logger.info("No users found")
            return 0
            
        # Print user information
        print("\nUsers:")
        print("=" * 40)
        for username, user in users.items():
            print(f"Username: {username}")
            print(f"Admin: {'Yes' if user.is_admin else 'No'}")
            print("-" * 40)
            
    return 0

def _user_access(args, auth_manager, config, user_file) -> int:
    """`annzarro user access <name>`: restrict a user to the datasets they are granted, and say what they see.

    Each change goes through the same locked, atomic store the admin interface
    writes (``access.json``), takes effect on the running server's next request,
    and is audited. Admins are never restricted.
    """
    from .server import access

    username = args.name
    record = auth_manager.get_user(username)
    if record is None:
        logger.error(f"User '{username}' does not exist")
        return 1
    flat = dict(config.get("server") or {})
    flat["user_file"] = user_file
    flat["AUTH_MANAGER"] = auth_manager          # it has the whole configuration (server/share_rights.py)
    flat.setdefault("auth_enabled", True)        # restricting users only means something where people log in
    # remote grants are checked against the same allowlist the server applies
    from .core.remote import configure_remote_policy
    configure_remote_policy(flat)
    actor = getpass.getuser()
    changed = False

    def audit(action, detail, outcome="ok"):
        _record_cli_audit(auth_manager, config, action, username, detail, outcome)

    if args.restrict and record.is_admin:
        audit("access.restrict", {"restricted": True}, "refused:admin")
        logger.error(f"'{username}' is an admin, and admins are never restricted. Remove their admin role first "
                     "(annzarro user set-admin --no-admin).")
        return 1
    try:
        if args.restrict or args.unrestrict:
            before = access.set_restricted(flat, username, bool(args.restrict))
            audit("access.restrict" if args.restrict else "access.unrestrict", {"was_restricted": before})
            changed = True
        for path in args.grant or []:
            grant = access.add_grant(flat, username, "auto", path, actor=actor)
            audit("access.grant", {"kind": grant["kind"], "path": grant["path"]})
            logger.info(f"Granted {grant['kind']} {grant['path']} to '{username}'")
            changed = True
        for folder in args.grant_stores_in or []:
            added, skipped = access.add_stores_in(flat, username, folder, actor=actor)
            audit("access.grant_stores_in", {"folder": folder, "added": len(added), "skipped": len(skipped)})
            logger.info(f"Granted {len(added)} store(s) of {folder} to '{username}'"
                        + (f"; skipped {len(skipped)}: " + ", ".join(f"{s['path']} ({s['reason']})" for s in skipped)
                           if skipped else ""))
            changed = True
        for path in args.revoke or []:
            removed = access.remove_grant(flat, username, path)
            if not removed:
                logger.error(f"'{username}' has no grant for {path}")
                audit("access.revoke", {"path": path}, "refused:not_granted")
                return 1
            audit("access.revoke", {"path": path, "removed": len(removed)})
            logger.info(f"Revoked {len(removed)} grant(s) for {path} from '{username}'")
            changed = True
    except access.GrantError as exc:
        audit("access.grant", {"reason": exc.reason}, f"refused:{exc.reason}")
        logger.error(str(exc))
        return 1
    except ValueError as exc:
        logger.error(f"access.json is unreadable ({exc}); repair or remove it first")
        return 1

    if args.show or not changed:
        entry = access.entry_of(username, flat)
        restricted = access.is_restricted(username, flat)
        report = _grants_report(flat, username)
        print(f"{username}: {'restricted to the grants below' if restricted else 'unrestricted (sees every dataset)'}"
              + (" [admin: never restricted]" if record.is_admin else ""))
        for grant in report:
            state = "active" if grant["active"] else f"inactive: {grant['inactive_reason']}"
            print(f"  {grant['kind']:6} {grant['path']}  ({state})")
        if restricted and not any(g["active"] for g in report):
            print("  (no active grant: this user sees nothing)")
        if entry.get("policy"):
            print(f"  per-user settings: {', '.join(sorted(entry['policy']))}")
    elif args.restrict:
        if not any(g["active"] for g in _grants_report(flat, username)):
            logger.warning(f"'{username}' is restricted and has no grant yet, so they see nothing. "
                           "Add one with --grant PATH.")
    return 0


def _grants_report(flat, username):
    """The grants of ``username`` with their state, read without a request."""
    from .server import access
    return access.describe(username, flat)["grants"]


def manage_admin(args: argparse.Namespace) -> int:
    """`annzarro admin audit verify`: check the admin audit log's hash chain."""
    from .server.admin import audit, state_dir
    from .server.auth import resolve_user_file

    config = load_config(config_path=args.config, env="production")
    user_file = ((config.get("auth") or {}).get("user_file")) or "users.json"
    directory = state_dir({"user_file": user_file})
    if not os.path.isdir(directory):
        logger.info(f"No admin audit log yet ({directory} does not exist)")
        return 0
    result = audit.verify(directory)
    span = f"seq {result['first_seq']} to {result['last_seq']}, {result['records']} records"
    if result["torn"]:
        span += f", torn lines at seq {result['torn']}"
    if result["ok"]:
        print(f"Audit log OK ({span}) in {directory}")
        return 0
    print(f"Audit log BROKEN at seq {result['first_bad_seq']} ({result['problem']}); {span} in {directory}")
    return 1


def install_dependencies(args: argparse.Namespace) -> int:
    """
    Install dependencies for the Annzarro server
    
    Args:
        args: Command line arguments
        
    Returns:
        Exit code
    """
    try:
        # Determine if we should use a virtual environment (default is True unless no_venv is specified)
        use_venv = not getattr(args, 'no_venv', False)
        venv_path = getattr(args, 'venv_path', 'venv')
        
        # Try to use uv for faster dependency installation
        use_uv = getattr(args, 'use_uv', True) and not getattr(args, 'no_uv', False)
        upgrade = getattr(args, 'upgrade', False)
        
        # Find the requirements file
        requirements_file = os.path.join(os.path.dirname(__file__), "server", "requirements.txt")
        
        if not os.path.exists(requirements_file):
            logger.error(f"Requirements file not found: {requirements_file}")
            return 1
        
        # Try to find uv executable if requested
        uv_executable = None
        if use_uv:
            uv_executable = find_uv_executable()
            if not uv_executable:
                logger.warning("UV not found, falling back to pip")
                use_uv = False
            else:
                logger.info(f"Using UV from {uv_executable} for fast dependency installation")
        
        if use_venv:
            logger.info(f"Setting up virtual environment at {venv_path}")
            
            # Create venv directory if it doesn't exist
            if not os.path.exists(venv_path):
                os.makedirs(venv_path, exist_ok=True)
            
            # Create virtual environment
            if use_uv:
                logger.info("Creating virtual environment with UV")
                subprocess.check_call([uv_executable, 'venv', venv_path])
            else:
                logger.info("Creating virtual environment with standard venv module")
                subprocess.check_call([sys.executable, '-m', 'venv', venv_path])
            
            # Get the Python executable from the virtual environment
            if os.name == 'nt':  # Windows
                python_executable = os.path.join(venv_path, 'Scripts', 'python.exe')
                pip_executable = os.path.join(venv_path, 'Scripts', 'pip.exe')
            else:  # Unix-like
                python_executable = os.path.join(venv_path, 'bin', 'python')
                pip_executable = os.path.join(venv_path, 'bin', 'pip')
            
            # Setup environment for UV to use the virtual environment
            env = os.environ.copy()
            if os.name == 'nt':  # Windows
                env["VIRTUAL_ENV"] = os.path.abspath(venv_path)
                env["PATH"] = os.path.join(venv_path, "Scripts") + os.pathsep + env["PATH"]
            else:  # Unix-like
                env["VIRTUAL_ENV"] = os.path.abspath(venv_path)
                env["PATH"] = os.path.join(venv_path, "bin") + os.pathsep + env["PATH"]
            
            # Install dependencies in the virtual environment
            if use_uv:
                logger.info("Installing dependencies with UV in virtual environment")
                pip_cmd = [uv_executable, 'pip', 'install', '-r', requirements_file]
                if upgrade:
                    pip_cmd.append('--upgrade')
                subprocess.check_call(pip_cmd, env=env)
            else:
                logger.info("Upgrading pip in virtual environment")
                subprocess.check_call([python_executable, '-m', 'pip', 'install', '--upgrade', 'pip'])
                
                # Install dependencies in virtual environment
                logger.info("Installing dependencies in virtual environment")
                pip_cmd = [python_executable, '-m', 'pip', 'install', '-r', requirements_file]
                if upgrade:
                    pip_cmd.append('--upgrade')
                subprocess.check_call(pip_cmd)
            
            # Install annzarro in development mode
            logger.info("Installing AnnZarro in development mode in virtual environment")
            project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            if use_uv:
                subprocess.check_call([uv_executable, 'pip', 'install', '-e', project_root], env=env)
            else:
                subprocess.check_call([python_executable, '-m', 'pip', 'install', '-e', project_root])
            
            logger.info(f"Virtual environment setup complete at {venv_path}")
            logger.info(f"Activate with: source {os.path.join(venv_path, 'bin', 'activate')} (Unix) or {os.path.join(venv_path, 'Scripts', 'activate')} (Windows)")
        
        else:
            # Install dependencies directly in current Python environment
            logger.info("Installing Python dependencies...")
            
            if use_uv:
                # Install with UV
                pip_cmd = [uv_executable, 'pip', 'install', '-r', requirements_file]
                if upgrade:
                    pip_cmd.append('--upgrade')
                subprocess.check_call(pip_cmd)
            else:
                # Install with pip
                pip_cmd = [sys.executable, "-m", "pip", "install", "-r", requirements_file]
                if upgrade:
                    pip_cmd.append('--upgrade')
                subprocess.check_call(pip_cmd)
            
            logger.info("Python dependencies installed successfully")
        
        return 0
        
    except Exception as e:
        logger.error(f"Error installing dependencies: {e}")
        if getattr(args, 'debug', False):
            import traceback
            traceback.print_exc()
        return 1


def find_uv_executable() -> str:
    """
    Find the uv executable on the system
    
    Returns:
        Path to uv executable or None if not found
    """
    # First, check the desktop directory for bundled uv
    try:
        desktop_dir = os.path.join(os.path.dirname(__file__), "desktop", "electron", "bin")
        
        # Determine platform directory
        import platform
        system = platform.system().lower()
        machine = platform.machine().lower()
        
        # Map to directory name
        if system == 'darwin':  # macOS
            if 'arm64' in machine or 'aarch64' in machine:
                platform_dir = 'darwin-arm64'
            else:
                platform_dir = 'darwin-x64'
        elif system == 'windows' or system == 'win32':
            platform_dir = 'win32-x64'
        elif system == 'linux':
            platform_dir = 'linux-x64'
        else:
            platform_dir = None
        
        # Check for platform-specific uv
        if platform_dir:
            uv_name = 'uv.exe' if system == 'windows' or system == 'win32' else 'uv'
            uv_path = os.path.join(desktop_dir, platform_dir, uv_name)
            
            if os.path.exists(uv_path):
                # Make sure it's executable on Unix
                if system != 'windows' and system != 'win32':
                    os.chmod(uv_path, 0o755)
                return uv_path
    except Exception as e:
        logger.debug(f"Error looking for bundled uv: {e}")
    
    # Next, check common system locations
    common_paths = []
    
    if os.name == 'nt':  # Windows
        common_paths.extend([
            os.path.expanduser('~/.cargo/bin/uv.exe'),
            'C:\\ProgramData\\uv\\uv.exe',
            'C:\\Program Files\\uv\\uv.exe',
            'C:\\Program Files (x86)\\uv\\uv.exe'
        ])
    else:  # Unix-like
        common_paths.extend([
            '/usr/local/bin/uv',
            '/usr/bin/uv',
            '/opt/homebrew/bin/uv',
            os.path.expanduser('~/.cargo/bin/uv')
        ])
    
    for path in common_paths:
        if os.path.exists(path):
            return path
    
    # Finally, check if uv is in PATH
    try:
        if os.name == 'nt':  # Windows
            # Check with where command
            output = subprocess.check_output(['where', 'uv'], stderr=subprocess.STDOUT, text=True)
            if output:
                return output.split('\n')[0].strip()
        else:  # Unix-like
            # Check with which command
            output = subprocess.check_output(['which', 'uv'], stderr=subprocess.STDOUT, text=True)
            if output:
                return output.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass
    
    # UV not found
    return None

def desktop_command(args: argparse.Namespace) -> int:
    """
    Handle desktop application-related commands
    
    Args:
        args: Command line arguments
        
    Returns:
        Exit code
    """
    # Import here to avoid circular imports
    try:
        from .desktop.builder import build_desktop_app, run_desktop_app, electron_project_problem
    except ImportError as e:
        logger.error(f"Failed to import desktop builder: {e}")
        logger.error("Please ensure the desktop module is installed.")
        return 1

    problem = electron_project_problem()
    if problem:
        logger.error(problem)
        return 1
        
    # Run desktop app in development mode
    if args.desktop_command == "run":
        logger.info("Running desktop application in development mode")
        
        if run_desktop_app(icon_source=args.icon):
            logger.info("Desktop application started successfully")
            return 0
        else:
            logger.error("Failed to start desktop application")
            return 1
            
    # Build desktop application
    elif args.desktop_command == "build":
        platform = args.platform
        rebuild = args.rebuild
        logger.info(f"Building desktop application for {platform or 'this platform'}")

        if build_desktop_app(platform, rebuild, icon_source=args.icon,
                             build_server=args.build_server):
            logger.info("Desktop application built successfully")
            return 0
        else:
            logger.error("Failed to build desktop application")
            return 1
            
    # Generate favicons for both desktop and web
    elif args.desktop_command == "icons":
        if not args.icon:
            logger.error("No source icon provided. Use --icon to specify a source icon file.")
            return 1
            
        logger.info(f"Generating icons from {args.icon}")
        
        try:
            # Import icon generator
            from .desktop.icon_generator import generate_desktop_icons, generate_web_favicons
            
            success = True
            
            # Generate desktop icons if requested
            if args.desktop_icons or args.all:
                logger.info("Generating desktop application icons")
                if generate_desktop_icons(args.icon):
                    logger.info("Desktop icons generated successfully")
                else:
                    logger.error("Failed to generate desktop icons")
                    success = False
                    
            # Generate web favicons if requested
            if args.web_icons or args.all:
                logger.info("Generating web server favicons")
                if generate_web_favicons(args.icon):
                    logger.info("Web favicons generated successfully")
                else:
                    logger.error("Failed to generate web favicons")
                    success = False
                    
            return 0 if success else 1
                
        except ImportError as e:
            logger.error(f"Failed to import icon generator: {e}")
            logger.error("Make sure Pillow is installed: pip install Pillow")
            return 1
            
    else:
        logger.error(f"Unknown desktop command: {args.desktop_command}")
        return 1

def format_effective_config(manager, fmt: str = "yaml", errors: Optional[List[str]] = None) -> str:
    """Render the merged configuration with the sources it was assembled from.

    Secrets are masked. ``yaml`` prints the sources as comments around a plain
    YAML document (so the output can be saved and used with --config); ``json``
    returns one object with ``config``, ``sources`` and ``origins``.
    """
    info = manager.get_config_info()
    config = manager.masked_config()
    errors = errors or []
    if fmt == "json":
        return json.dumps({
            "environment": info["environment"],
            "valid": not errors,
            "errors": errors,
            "config": config,
            "sources": info["layers"],
            "origins": info["origins"],
        }, indent=2)

    lines = [f"# Effective AnnZarro configuration (environment: {info['environment']})",
             "# Sources, lowest to highest precedence:"]
    width = max((len(layer["name"]) for layer in info["layers"]), default=0)
    for layer in info["layers"]:
        detail = f" ({layer['detail']})" if layer["detail"] else ""
        lines.append(f"#   {layer['name']:<{width}}  {layer['status']:<9}  {layer['path']}{detail}")
    for error in errors:
        lines.append(f"# INVALID: {error}")
    body = yaml.safe_dump(config, default_flow_style=False, sort_keys=False)
    overridden = sorted((k, v) for k, v in info["origins"].items() if not v.startswith("defaults:"))
    tail = ["", "# Values not taken from the built-in defaults, and where they came from:"]
    key_width = max((len(k) for k, _ in overridden), default=0)
    tail += [f"#   {k:<{key_width}}  <- {v}" for k, v in overridden]
    return "\n".join(lines) + "\n" + body + "\n".join(tail)


def config_command(args: argparse.Namespace) -> int:
    """
    Handle configuration-related commands
    
    Args:
        args: Command line arguments
        
    Returns:
        Exit code
    """
    if args.config_command == "show":
        # Show the configuration even when it is invalid: that is when you
        # need to see where a value came from. The exit code still says so.
        env = args.env  # Default already set to production
        load_config(config_path=args.config, env=env, cli_args=args, exit_on_invalid=False)
        is_valid, errors = config_manager.validate_config()
        print(format_effective_config(config_manager, args.format, errors))
        return 0 if is_valid else 1

    elif args.config_command == "init":
        # Initialize a new configuration file
        output_path = args.output
        if not output_path:
            output_path = "config.yaml"
            
        # Check if file already exists
        if os.path.exists(output_path) and not args.force:
            logger.error(f"Configuration file already exists: {output_path}")
            logger.error("Use --force to overwrite")
            return 1
            
        # Check for YAML support
        if 'yaml' not in sys.modules:
            logger.error("PyYAML is not installed. Cannot initialize YAML configuration.")
            logger.error("Please install PyYAML using: pip install pyyaml")
            return 1
                
        # Load base configuration
        base_config_path = os.path.join(config_manager.DEFAULTS_DIR, "base.yaml")
        
        try:
            import yaml
            with open(base_config_path, 'r', encoding="utf-8") as f:
                config = yaml.safe_load(f)
                
            # Write to output file
            with open(output_path, 'w', encoding="utf-8") as f:
                yaml.dump(config, f, default_flow_style=False)
                
            logger.info(f"Configuration file initialized: {output_path}")
            
        except Exception as e:
            logger.error(f"Error initializing configuration: {e}")
            return 1
            
    elif args.config_command == "validate":
        if args.file:
            # Validate a specific file
            logger.info(f"Validating configuration file: {args.file}")
            if not os.path.exists(args.file):
                logger.error(f"File not found: {args.file}")
                return 1
                
            try:
                # Create a new config manager instance for file validation
                from annzarro.utils.config_manager import ConfigManager
                validator = ConfigManager()
                
                # Validate the file as it would be used: on top of the
                # built-in defaults. A partial file (just `server.port`, say)
                # is valid; validating it alone reported every key it omits.
                validator.load_config(env=args.env, config_path=args.file)
                
                # Check for validation errors
                is_valid, errors = validator.validate_config()
                
                if is_valid:
                    logger.info(f"Configuration file {args.file} is valid")
                    return 0
                else:
                    logger.error(f"Configuration file {args.file} has validation errors:")
                    for error in errors:
                        logger.error(f"  - {error}")
                    return 1
            except Exception as e:
                logger.error(f"Error validating configuration file: {e}")
                if args.debug:
                    import traceback
                    traceback.print_exc()
                return 1
        else:
            # Validate full configuration
            env = args.env  # Default already set to production
            config = load_config(config_path=args.config, env=env, cli_args=args)
            
            # Check validation result
            is_valid, errors = config_manager.validate_config()
            
            if is_valid:
                logger.info("Configuration is valid")
                return 0
            else:
                logger.error("Configuration validation failed:")
                for error in errors:
                    logger.error(f"  - {error}")
                return 1
        
    elif args.config_command == "info":
        # Show configuration source information
        env = args.env  # Default already set to production
        load_config(config_path=args.config, env=env, cli_args=args)
        
        # Get configuration info
        config_info = config_manager.get_config_info()
        
        # Print information
        print("\nConfiguration Sources:")
        print("======================")
        for source_name, source_path in config_info["sources"].items():
            print(f"{source_name}: {source_path}")
            
        print("\nEnvironment Variables:")
        print("======================")
        for name, value in config_info["environment_variables"].items():
            print(f"{name}={value}")
            
        print("\nCommand Line Arguments:")
        print("======================")
        for arg in config_info["command_line_args"]:
            print(arg)
            
    return 0

AGENTS_PAGE = "https://annzarro.readthedocs.io/en/latest/agents.html"


def _point_to_agents_page(parser: argparse.ArgumentParser) -> None:
    """End the help of ``parser`` and of every command below it with one line pointing at the agents page."""
    line = f"For AI agents: {AGENTS_PAGE}"
    parser.epilog = f"{parser.epilog}\n\n{line}" if parser.epilog else line
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for child in {id(c): c for c in action.choices.values()}.values():
                _point_to_agents_page(child)


def build_parser() -> argparse.ArgumentParser:
    """The parser of every ``annzarro`` command, built and not run (the documentation reads its usage lines from it)."""
    parser = argparse.ArgumentParser(description="Annzarro - Zarr-based AnnData Visualization")
    
    # Global options
    parser.add_argument('--config', help="Path to configuration file")
    parser.add_argument('--debug', action='store_true', help="Enable debug logging")
    parser.add_argument('--version', action='version', version=f"annzarro {annzarro.__version__}",
                        help="Print the installed version and exit")
    
    # Flags that override configuration keys. Shared by `start` and the
    # `config` subcommands, so `config show --port 9000` shows what
    # `start --port 9000` would run with. SUPPRESS keeps a subcommand from
    # resetting a value given before the subcommand (`annzarro --config x start`).
    overrides = argparse.ArgumentParser(add_help=False)
    overrides.add_argument('--config', default=argparse.SUPPRESS,
                           help="Path to configuration file (overrides user/system config files)")
    overrides.add_argument('--host', help="Host to bind to (server.host)")
    overrides.add_argument('--port', type=int, help="Port to bind to (server.port)")
    overrides.add_argument('--data-dir', help="Data directory (server.data_dir)")
    overrides.add_argument('--state-dir', help="Directory annzarro writes to: users, logs, caches (server.state_dir)")
    overrides.add_argument('--idle-stop', type=float, metavar='MINUTES',
                           help="Stop the server after this many minutes without a request (server.idle_stop_min; 0 = never)")
    overrides.add_argument(
        '--allow-dataset-writes', action='store_true',
        help="Let users save panel sets inside the datasets (server.dataset_panel_sets.write: all) for this run. Off by "
             "default except in the desktop app; with login off, anyone who can reach the port can then write panel sets "
             "into the datasets it serves.")
    overrides.add_argument(
        '--no-dataset-refresh', action='store_true',
        help="Turn the Refresh dataset button off for this run (server.dataset_refresh: off): it is not shown to anyone, "
             "and the server refuses the request. The server's own checks for changed data keep running.")
    overrides.add_argument(
        '--agents', action='store_true',
        help="Allow AI agents to connect to this server for this run (agent.connections: on). Agents work only for a signed-in "
             "user or, with login off, from a page unlocked by the key this command opens in the browser. Off by default.")
    overrides.add_argument(
        '--auth-disabled', action='store_true',
        help="Disable login (auth.enabled=false). Login is otherwise required when --host is not "
             "localhost; disabling it there lets anyone who can reach the port read datasets and "
             "delete every shared panel set (a warning is logged at startup).")
    
    # Create subcommands
    subparsers = parser.add_subparsers(dest='command', help="Command to run")
    
    # Start command
    start_parser = subparsers.add_parser('start', parents=[overrides], help="Start the Annzarro server")
    start_parser.add_argument('--detach', action='store_true', help="Run server in background")
    start_parser.add_argument('--development', action='store_true', help="Run in development mode (less secure)")
    start_parser.add_argument('--venv-path', help="Path to Python virtual environment")
    start_parser.add_argument('--no-browser', action='store_true', help="Don't open a browser automatically")
    start_parser.set_defaults(func=start_server)
    
    # Stop command
    stop_parser = subparsers.add_parser('stop', help="Stop the Annzarro server")
    stop_parser.add_argument('--state-dir', help="State directory of the server to stop (server.state_dir)")
    stop_parser.add_argument('--config', default=argparse.SUPPRESS,
                             help="Configuration file of the server to stop (for its server.state_dir)")
    stop_parser.set_defaults(func=stop_server)
    
    # User management command
    user_parser = subparsers.add_parser('user', help="Manage users")
    user_parser.add_argument('--config', default=argparse.SUPPRESS,
                             help="Path to configuration file (as for start)")
    user_subparsers = user_parser.add_subparsers(dest='user_command', help="User management command")
    
    # User add command
    user_add_parser = user_subparsers.add_parser('add', help="Add a new user")
    user_add_parser.add_argument('--username', help="Username")
    user_add_parser.add_argument('--password', help="Password")
    user_add_parser.add_argument(
        '--admin', action='store_true',
        help="Make user an admin: may change any shared panel set and reassign its owner, "
             "clear the server's dataset cache, and (server.arbitrary_paths: admins, the "
             "default) open any dataset path the server account can read, not only the data "
             "directories. No dataset writes, no user management in the app. To confine "
             "admins, set server.arbitrary_paths to local-only. A running server picks it up "
             "without a restart.")
    
    # User remove command
    user_remove_parser = user_subparsers.add_parser('remove', help="Remove a user")
    user_remove_parser.add_argument('--username', help="Username")
    user_remove_parser.add_argument(
        '--force', action='store_true',
        help="Allow removing the last admin (the server is then left without one)")
    
    # User list command
    user_list_parser = user_subparsers.add_parser('list', help="List users")

    # Change a password in place
    user_passwd_parser = user_subparsers.add_parser(
        'passwd', help="Change a user's password (signs out their existing logins)")
    user_passwd_parser.add_argument('--username', help="Username")
    user_passwd_parser.add_argument('--password', help="New password (prompted for if omitted)")

    # Grant or revoke admin in place
    user_admin_parser = user_subparsers.add_parser(
        'set-admin', help="Make a user an admin, or with --no-admin revoke it "
                          "(a running server picks it up without a restart). Admin may also open any path "
                          "the server account can read unless server.arbitrary_paths is local-only or none")
    user_admin_parser.add_argument('--username', help="Username")
    user_admin_parser.add_argument('--no-admin', action='store_true', help="Revoke admin instead")
    user_admin_parser.add_argument(
        '--force', action='store_true',
        help="With --no-admin: allow revoking the last admin (the server is then left without one)")

    # Restrict a user to chosen datasets
    user_access_parser = user_subparsers.add_parser(
        'access', help="Restrict a user (an external collaborator, say) to chosen folders, stores and remote "
                       "prefixes, or show what they see. Takes effect on a running server at once. "
                       "Admins are never restricted")
    user_access_parser.add_argument('name', help="Username")
    group = user_access_parser.add_mutually_exclusive_group()
    group.add_argument('--restrict', action='store_true',
                       help="The user sees only what is granted (nothing, until a grant is added)")
    group.add_argument('--unrestrict', action='store_true',
                       help="The user sees every dataset again (the grants are kept)")
    user_access_parser.add_argument('--grant', action='append', metavar='PATH',
                                    help="Grant a folder (its whole subtree), a store, or a remote URL prefix inside "
                                         "the remote allowlist. Local paths must lie inside a data directory. "
                                         "Repeat for several")
    user_access_parser.add_argument('--grant-stores-in', action='append', metavar='DIR',
                                    help="Grant every store directly inside DIR, one grant each (for a folder of "
                                         "links to curated datasets); a link leading outside the data directories "
                                         "is skipped")
    user_access_parser.add_argument('--revoke', action='append', metavar='PATH',
                                    help="Remove the grant of PATH (as it was granted, or any spelling of the same real path)")
    user_access_parser.add_argument('--show', action='store_true',
                                    help="Print the user's restriction and grants (the default when nothing else is asked)")

    # Clear failed-login lockouts
    user_unlock_parser = user_subparsers.add_parser(
        'unlock', help="Clear a user's failed-login lockouts (a running server picks it up without a restart)")
    user_unlock_parser.add_argument('--username', help="Username")
    user_unlock_parser.add_argument('--address', help="Only this client address (default: all)")
    
    user_parser.set_defaults(func=manage_users)

    # Admin interface tools
    admin_parser = subparsers.add_parser('admin', help="Admin interface tools")
    admin_parser.add_argument('--config', default=argparse.SUPPRESS,
                              help="Path to configuration file (as for start)")
    admin_subparsers = admin_parser.add_subparsers(dest='admin_command', required=True)
    audit_parser = admin_subparsers.add_parser('audit', help="The admin audit log")
    audit_subparsers = audit_parser.add_subparsers(dest='audit_command', required=True)
    audit_subparsers.add_parser('verify', help="Check the log's hash chain (exit 1 when it is broken)")
    admin_parser.set_defaults(func=manage_admin)
    
    # Install command
    install_parser = subparsers.add_parser('install', help="Install dependencies")
    venv_group = install_parser.add_mutually_exclusive_group()
    venv_group.add_argument('--venv', action='store_true', help="Create and use a virtual environment (default)")
    venv_group.add_argument('--no-venv', action='store_true', help="Don't use a virtual environment")
    install_parser.add_argument('--venv-path', type=str, default='venv', help="Path for virtual environment (default: venv)")
    install_parser.add_argument('--no-uv', action='store_true', help="Disable UV and use pip instead")
    install_parser.add_argument('--upgrade', action='store_true', help="Upgrade existing packages")
    install_parser.set_defaults(func=install_dependencies, use_uv=True)
    
    # Configuration command
    config_parser = subparsers.add_parser('config', help="Manage configuration")
    config_subparsers = config_parser.add_subparsers(dest='config_command', help="Configuration command")
    
    # Config show command
    config_show_parser = config_subparsers.add_parser('show', parents=[overrides], help="Show the effective configuration and where each value came from")
    config_show_parser.add_argument('--format', choices=['json', 'yaml'], default='yaml', help="Output format")
    config_show_parser.add_argument('--env', choices=['development', 'production'], default='production', help="Environment")
    
    # Config init command
    config_init_parser = config_subparsers.add_parser('init', help="Initialize a new configuration file")
    config_init_parser.add_argument('--output', help="Output file path")
    config_init_parser.add_argument('--force', action='store_true', help="Overwrite existing file")
    
    # Config validate command
    config_validate_parser = config_subparsers.add_parser('validate', parents=[overrides], help="Validate configuration")
    config_validate_parser.add_argument('--env', choices=['development', 'production'], default='production', help="Environment")
    config_validate_parser.add_argument('--file', help="Validate a specific configuration file")
    
    # Config info command
    config_info_parser = config_subparsers.add_parser('info', parents=[overrides], help="Show configuration source information")
    config_info_parser.add_argument('--env', choices=['development', 'production'], default='production', help="Environment")
    
    config_parser.set_defaults(func=config_command)
    
    # Desktop application command
    desktop_parser = subparsers.add_parser('desktop', help="Desktop application tools")
    desktop_subparsers = desktop_parser.add_subparsers(dest='desktop_command', help="Desktop command")
    
    # Icon argument for all desktop commands
    desktop_parser.add_argument('--icon', type=str, help="Path to source icon file for icon generation")
    
    # Desktop run command
    desktop_run_parser = desktop_subparsers.add_parser('run', help="Run desktop application in development mode")
    desktop_run_parser.add_argument('--icon', type=str, help="Path to source icon file for icon generation")
    
    # Desktop build command
    desktop_build_parser = desktop_subparsers.add_parser('build', help="Build desktop application")
    desktop_build_parser.add_argument('--platform', choices=['windows', 'win', 'mac', 'macos', 'linux', 'all'], 
                                     help="Target platform (default: current platform)")
    desktop_build_parser.add_argument('--rebuild', action='store_true', help="Force rebuild dependencies")
    desktop_build_parser.add_argument('--icon', type=str, help="Path to source icon file for icon generation")
    desktop_build_parser.add_argument('--no-build-server', action='store_false', dest='build_server',
                                     help="Reuse the frozen server in annzarro/desktop/electron/server "
                                          "instead of freezing it again")
    
    # Desktop icons command
    desktop_icons_parser = desktop_subparsers.add_parser('icons', help="Generate application icons")
    desktop_icons_parser.add_argument('--icon', type=str, required=True, help="Path to source icon file (high-res PNG)")
    desktop_icons_parser.add_argument('--desktop-icons', action='store_true', help="Generate desktop application icons")
    desktop_icons_parser.add_argument('--web-icons', action='store_true', help="Generate web server favicons")
    desktop_icons_parser.add_argument('--all', action='store_true', help="Generate all icon types")
    
    desktop_parser.set_defaults(func=desktop_command)

    # Export command: a saved view's plots as files (annzarro/export.py)
    from annzarro.export import add_parser as add_export_parser
    add_export_parser(subparsers)

    # Store command: what in a store's layout makes AnnZarro slow (annzarro/store_command.py)
    from annzarro.store_command import add_parser as add_store_parser
    add_store_parser(subparsers)

    from annzarro.paths_command import add_parser as add_paths_parser
    add_paths_parser(subparsers, overrides)

    from annzarro.agent.bridge.command import add_parsers as add_bridge_parsers
    add_bridge_parsers(subparsers)

    from annzarro.panel_sets_command import add_parser as add_panel_sets_parser
    add_panel_sets_parser(subparsers, overrides)

    # Serve command (production server, gunicorn)
    from annzarro.server.serve import add_parser as add_serve_parser
    add_serve_parser(subparsers)
    
    _point_to_agents_page(parser)
    return parser


def main(argv: List[str] = None) -> int:
    """
    Main entry point for the Annzarro CLI
    
    Args:
        argv: Command line arguments
        
    Returns:
        Exit code
    """
    parser = build_parser()

    # Parse arguments
    args = parser.parse_args(argv)

    # ANNZARRO_CONFIG names the site file for every entry point: gunicorn
    # (wsgi.py) always read it, the CLI did not, so `annzarro config show`
    # or `annzarro user add` on a server silently used another users file.
    if not getattr(args, "config", None) and os.environ.get("ANNZARRO_CONFIG"):
        args.config = os.environ["ANNZARRO_CONFIG"]
    
    # Set up logging
    if args.debug:
        logging.getLogger().setLevel(logging.DEBUG)
        
    # Run the appropriate function
    if hasattr(args, 'func'):
        try:
            return args.func(args)
        except KeyboardInterrupt:
            logger.info("Operation cancelled by user")
            return 1
        except Exception as e:
            logger.error(f"Error: {e}")
            if args.debug:
                import traceback
                traceback.print_exc()
            return 1
    else:
        parser.print_help()
        return 1

if __name__ == "__main__":
    sys.exit(main())
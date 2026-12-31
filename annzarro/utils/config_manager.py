"""
Configuration manager for Annzarro.

This module provides a configuration manager class that handles loading,
merging, and validating configurations from different sources.
"""

import os
import sys
import json
import logging
import argparse

# Try to import YAML library
try:
    import yaml
except ImportError:
    yaml = None
    logging.warning("PyYAML is not installed. YAML configuration files will not be supported.")
    logging.warning("Please install PyYAML using: pip install pyyaml>=6.0.0")
from pathlib import Path
from typing import Dict, Any, List, Optional, Union, Tuple
from copy import deepcopy

from annzarro.utils import host_words, paths

logger = logging.getLogger(__name__)

_MISSING = object()

_TRUE = ("true", "yes", "1", "on")
_FALSE = ("false", "no", "0", "off", "")


def env_flag(name: str, default: bool = False) -> bool:
    """Read an on/off environment variable the same way everywhere.

    ``true/yes/1/on`` is True and ``false/no/0/off`` (or empty) is False,
    case-insensitively. Anything else is ``default``, with a warning: a typo
    in ``ANNZARRO_AUTH_DISABLED`` must not silently decide whether login is on.
    Before this, the WSGI entry point disabled login for ANY non-empty value,
    including ``ANNZARRO_AUTH_DISABLED=false``.
    """
    raw = os.environ.get(name)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    logger.warning(f"Ignoring {name}={raw!r}: expected true/false, yes/no, 1/0 or on/off")
    return default


class ConfigManager:
    """
    Configuration manager for Annzarro.

    Layers, lowest to highest precedence (later layers win):

    1. built-in defaults: ``annzarro/config/base.yaml`` then ``<env>.yaml``
       (package data, independent of the working directory); on the desktop
       app's own server one more layer, ``defaults:desktop``
    2. system file ``/etc/annzarro/config.yaml``
    3. user file ``~/.config/annzarro/config.yaml`` (``$XDG_CONFIG_HOME`` honoured)
    4. project file ``./config.yaml`` in the directory annzarro is started from
       (deprecated: use ``--config`` or ``ANNZARRO_CONFIG``; removed in 0.8)
    5. the file passed with ``--config`` (must exist)
    6. ``ANNZARRO_<SECTION>_<KEY>`` environment variables
    7. command-line flags (``--host``, ``--port``, ``--data-dir``, ``--state-dir``,
       ``--auth-disabled``)

    Validation runs on the fully merged result. Every value's origin is
    recorded so ``annzarro config show`` can say where it came from.
    """

    # Configuration file search paths
    SYSTEM_CONFIG_PATH = "/etc/annzarro/config.yaml"
    PROJECT_CONFIG_PATH = "config.yaml"

    # Built-in defaults ship inside the package, so they are found the same way
    # from a source checkout, an editable install or a wheel, whatever the CWD.
    DEFAULTS_DIR = str(paths.DEFAULTS_DIR)
    SCHEMA_PATH = os.path.join(DEFAULTS_DIR, "schema.yaml")

    # Environment variable prefix
    ENV_PREFIX = "ANNZARRO_"

    # ANNZARRO_* variables that are switches, not configuration keys.
    NON_CONFIG_ENV_VARS = {
        "ANNZARRO_HEADLESS", "ANNZARRO_AUTH_DISABLED",
        "ANNZARRO_ELECTRON_APP", "ANNZARRO_ELECTRON_MODE", "ANNZARRO_LOCAL_MODE",
        "ANNZARRO_ENV", "ANNZARRO_CONFIG",
        # read by GET /api/v1/config (routes/core.py), over integrations.external_requests
        "ANNZARRO_EXTERNAL_REQUESTS",
    }

    # Keys an ANNZARRO_<SECTION>_<KEY> variable may set although the built-in
    # defaults leave them out (their absence means something: ``auth.enabled``
    # unset is derived from the host, ``auth.secret_key`` unset is generated).
    # Without this, ANNZARRO_AUTH_ENABLED and ANNZARRO_AUTH_SECRET_KEY were
    # silently ignored.
    OPTIONAL_ENV_KEYS = (
        ("auth", "enabled"),
        ("auth", "secret_key"),
        ("server", "hosted"),
        ("server", "allowed_dirs"),
        ("server", "allowed_hosts"),
        ("server", "workers"),
    )

    # Keys whose environment value is a comma-separated list.
    LIST_ENV_KEYS = {("server", "allowed_dirs"), ("server", "allowed_hosts"), ("server", "remote_allowlist"), ("server", "metrics_allow")}

    # Variables whose names do not follow <SECTION>_<KEY>. The remote-store
    # policy (annzarro.core.remote) reads them itself; mapping them here makes
    # the merged configuration, and `config show`, say what will run instead
    # of listing them as ignored.
    ENV_ALIASES = {
        "ANNZARRO_REMOTE_STORES": ("server", "remote_stores"),
        "ANNZARRO_REMOTE_ALLOWLIST": ("server", "remote_allowlist"),
        "ANNZARRO_REMOTE_CREDENTIALS": ("server", "remote_credentials"),
        "ANNZARRO_REMOTE_CONNECT_TIMEOUT": ("server", "remote_connect_timeout_s"),
        "ANNZARRO_REMOTE_READ_TIMEOUT": ("server", "remote_read_timeout_s"),
        "ANNZARRO_REMOTE_REQUEST_TIMEOUT": ("server", "remote_request_timeout_s"),
        "ANNZARRO_REMOTE_CHUNK_CACHE_MB": ("server", "remote_chunk_cache_mb"),
    }

    # The older name of ANNZARRO_SERVER_STATE_DIR.
    STATE_DIR_ALIAS = {"ANNZARRO_HOME": ("server", "state_dir")}

    # Command-line flag (argparse dest) -> configuration key path. Only these
    # flags touch the configuration; everything else on the command line
    # (--detach, --no-browser, --format, ...) is an instruction to the CLI.
    CLI_OVERRIDES = {
        "host": ("server", "host"),
        "port": ("server", "port"),
        "data_dir": ("server", "data_dir"),
        "state_dir": ("server", "state_dir"),
        "idle_stop": ("server", "idle_stop_min"),
    }

    # Security levels
    SECURITY_LEVELS = {
        "public": 0,    # Information that can be shared with clients
        "internal": 1,  # Internal server information
        "sensitive": 2  # Security-critical information
    }

    @property
    def USER_CONFIG_PATH(self) -> str:
        return str(paths.user_config_path())

    def __init__(self):
        """Initialize the configuration manager."""
        self._reset()

        # Store original command line arguments
        self.argv = list(sys.argv)

        # Schema cache
        self._schema = None
        self._security_metadata = {} # Path -> security level mapping

    def _reset(self) -> None:
        """Forget everything loaded so far, so load_config() can be called again."""
        self.config = {}
        # Loaded sources, name -> path (kept for backward compatibility)
        self.sources = {}
        # Every source considered, in precedence order, with its outcome
        self.layers = []
        # Dotted key -> name of the layer that set its current value
        self.origins = {}
        self.environment = None
        self._duplicate_keys = {}

    def load_config(self, env: str = "development", config_path: Optional[str] = None,
                   cli_args: Optional[argparse.Namespace] = None) -> Dict[str, Any]:
        """
        Load configuration from all sources.

        Args:
            env: Environment to load configuration for (development, production)
            config_path: Optional path to a configuration file
            cli_args: Optional command line arguments

        Returns:
            Merged configuration dictionary

        Raises:
            FileNotFoundError: ``config_path`` was given but does not exist.
            ValueError: ``config_path`` exists but cannot be parsed.
        """
        self._reset()
        self.environment = env

        # Step 1-2: built-in defaults (package data)
        self._load_yaml_config(os.path.join(self.DEFAULTS_DIR, "base.yaml"), "defaults:base")
        env_file = os.path.join(self.DEFAULTS_DIR, f"{env}.yaml")
        if not os.path.exists(env_file):
            raise ValueError(f"Unknown environment {env!r}: no built-in {env}.yaml")
        self._load_yaml_config(env_file, f"defaults:{env}")
        self._apply_desktop_defaults()

        # Step 3-5: system, user and project files, each optional
        self._load_yaml_config(self.SYSTEM_CONFIG_PATH, "system")
        self._load_yaml_config(self.USER_CONFIG_PATH, "user")
        self._load_yaml_config(os.path.abspath(self.PROJECT_CONFIG_PATH), "project")
        if "project" in self.sources:
            logger.warning(
                f"Reading {self.sources['project']} because it is in the directory annzarro was "
                "started from. This stops working in 0.8; name it with --config or ANNZARRO_CONFIG "
                "instead.")

        # Step 6: the file named with --config is not optional
        if config_path:
            self._load_yaml_config(os.path.abspath(os.path.expanduser(config_path)),
                                   "--config", required=True)

        # Step 7: environment variables
        self._apply_environment_variables()

        # Step 8: command line flags
        if cli_args is not None:
            self._apply_cli_args(cli_args)

        # Step 9: values that follow from the merged result
        self._finalize()

        logger.debug(f"Configuration loaded from sources: {', '.join(self.sources.keys())}")
        return self.config

    def _apply_desktop_defaults(self) -> None:
        """The desktop app's own default, above the built-in files and below everything a user or operator writes: agent
        connections are on (M3-CONTRACT 10.1). Not ``--agents``: a flag is applied last and would beat a file that says false."""
        if not host_words.is_desktop():
            return
        self._merge({"agent": {"connections": True}}, "defaults:desktop")
        self.sources["defaults:desktop"] = "built in"
        self._record("defaults:desktop", "built in", "loaded")

    def _record(self, name: str, path: Optional[str], status: str, detail: str = "") -> None:
        self.layers.append({"name": name, "path": path, "status": status, "detail": detail})

    def _merge(self, data: Dict[str, Any], source_name: str) -> None:
        """Deep-merge ``data`` into the configuration and record each key's origin."""
        self._deep_update(self.config, data)
        for key in self._flatten_config(data):
            self.origins[key] = source_name
        # A dict replaced by a scalar (or vice versa) orphans the old sub-keys.
        for key in list(self.origins):
            if self._get_nested(key.split(".")) is _MISSING:
                del self.origins[key]

    def _set_override(self, path: List[str], value: Any, source_name: str) -> None:
        self._set_nested_value(self.config, path, value)
        self.origins[".".join(path)] = source_name

    def _get_nested(self, path: List[str]) -> Any:
        current = self.config
        for key in path:
            if not isinstance(current, dict) or key not in current:
                return _MISSING
            current = current[key]
        return current

    def _load_yaml_config(self, config_path: str, source_name: str,
                          required: bool = False) -> None:
        """
        Load configuration from a YAML (or JSON) file and merge it.

        Args:
            config_path: Path to the configuration file
            source_name: Name of the configuration source for tracking
            required: Raise instead of skipping when the file is missing or broken
        """
        # Check if YAML support is available
        if yaml is None and config_path.endswith(('.yaml', '.yml')):
            logger.warning(f"Cannot load YAML configuration {config_path}: PyYAML is not installed")
            self._record(source_name, config_path, "skipped", "PyYAML not installed")
            return

        path = Path(config_path)
        if not path.is_file():
            logger.debug(f"Configuration file not found: {config_path}")
            self._record(source_name, config_path, "not found")
            if required:
                raise FileNotFoundError(f"Configuration file not found: {config_path}")
            return

        try:
            with open(path, 'r', encoding="utf-8") as f:
                file_content = f.read()

            # Check for duplicate top-level keys in YAML files: the parser
            # silently keeps only the last one.
            if config_path.endswith(('.yaml', '.yml')):
                top_level_keys = []
                duplicate_keys = []
                for line_num, line in enumerate(file_content.split('\n')):
                    if line.strip().startswith('#') or not line.strip():
                        continue
                    if not line.startswith(' ') and not line.startswith('\t') and ':' in line:
                        key = line.split(':', 1)[0].strip()
                        if key in top_level_keys:
                            duplicate_keys.append((key, line_num + 1))
                            logger.warning(f"Warning: Duplicate top-level key '{key}' found in {config_path} at line {line_num + 1}")
                            logger.warning(f"This will override previous settings and can lead to unexpected configuration behavior!")
                        else:
                            top_level_keys.append(key)
                if duplicate_keys:
                    self._duplicate_keys[config_path] = duplicate_keys

            if config_path.endswith(('.yaml', '.yml')):
                config_data = yaml.safe_load(file_content)
            elif config_path.endswith('.json'):
                config_data = json.loads(file_content)
            else:
                raise ValueError("unknown format (expected .yaml, .yml or .json)")
        except Exception as e:
            logger.error(f"Error loading configuration from {config_path}: {e}")
            self._record(source_name, config_path, "error", str(e))
            if required:
                raise ValueError(f"Cannot load configuration file {config_path}: {e}") from e
            return

        if not config_data:
            logger.warning(f"Empty configuration file: {config_path}")
            self._record(source_name, config_path, "empty")
            return
        if not isinstance(config_data, dict):
            msg = f"top level must be a mapping, got {type(config_data).__name__}"
            self._record(source_name, config_path, "error", msg)
            if required:
                raise ValueError(f"Cannot load configuration file {config_path}: {msg}")
            logger.error(f"Ignoring configuration file {config_path}: {msg}")
            return

        # The shipped server/*.json files are FLAT Flask configs; nest them
        # so their keys land where the rest of the stack reads them
        if config_path.endswith('.json'):
            config_data = self._nest_flat_config(config_data)

        self._merge(config_data, source_name)
        self.sources[source_name] = config_path
        self._record(source_name, config_path, "loaded")
        logger.debug(f"Loaded configuration from {config_path}")

    def _match_key_path(self, tokens: List[str], tree: Any) -> Optional[List[str]]:
        """Map ``['server', 'data', 'dir']`` onto an existing key path such as
        ``['server', 'data_dir']``. Keys may themselves contain underscores, so
        the longest existing key wins at each level. None when nothing matches."""
        if not isinstance(tree, dict):
            return None
        for n in range(len(tokens), 0, -1):
            key = "_".join(tokens[:n])
            if key not in tree:
                continue
            rest = tokens[n:]
            if not rest:
                return [key]
            sub = self._match_key_path(rest, tree[key])
            if sub is not None:
                return [key] + sub
        return None

    def _apply_environment_variables(self) -> None:
        """Apply ``ANNZARRO_<SECTION>_<KEY>`` overrides to known keys.

        ``ANNZARRO_SERVER_DATA_DIR`` sets ``server.data_dir``; the keys in
        ``OPTIONAL_ENV_KEYS`` and the ``ENV_ALIASES`` names count as known
        although the defaults omit them. A variable that
        names no known key is ignored (and reported by ``config show``) rather
        than inventing a key nobody reads.
        """
        applied = []
        conflict = paths.state_env_conflict()
        if conflict:
            raise ValueError("ANNZARRO_HOME and ANNZARRO_SERVER_STATE_DIR are both set to different "
                             "folders (" + ", ".join(f"{n}={v}" for n, v in conflict) + "); set only one")
        known = deepcopy(self.config)
        for path in list(self.OPTIONAL_ENV_KEYS) + self._schema_key_paths():
            node = known
            for part in path[:-1]:
                node = node.setdefault(part, {}) if isinstance(node, dict) else None
            if isinstance(node, dict):
                node.setdefault(path[-1], None)
        for env_var in sorted(os.environ):
            if not env_var.startswith(self.ENV_PREFIX) or env_var in self.NON_CONFIG_ENV_VARS:
                continue
            if env_var in self.ENV_ALIASES or env_var in self.STATE_DIR_ALIAS:
                key_path = list({**self.ENV_ALIASES, **self.STATE_DIR_ALIAS}[env_var])
            else:
                tokens = env_var[len(self.ENV_PREFIX):].lower().split('_')
                key_path = self._match_key_path(tokens, known)
            if key_path is None:
                logger.debug(f"Ignoring {env_var}: it names no configuration key")
                self._record("env", env_var, "ignored", "names no configuration key")
                continue
            raw = os.environ[env_var]
            if tuple(key_path) in self.LIST_ENV_KEYS:
                value = [item.strip() for item in raw.split(",") if item.strip()]
            elif key_path == ["auth", "secret_key"]:
                value = raw  # a key that looks like a number is still a string
            else:
                kind = self._value_kind(key_path)
                value = self._convert_value(raw, kind)
                if kind == "switch" and value and value is not True:
                    self._say_wrong_word(env_var, raw, ".".join(key_path), value)
            self._set_override(key_path, value, f"env:{env_var}")
            self.sources[f"env_var_{'_'.join(key_path)}"] = env_var
            applied.append(env_var)

        if applied:
            self._record("env", ", ".join(applied), "loaded")
            logger.debug(f"Applied {len(applied)} environment variable overrides")

    def _schema_key_paths(self) -> List[Tuple[str, ...]]:
        """Every leaf key schema.yaml declares, as a path tuple, so a key the
        schema knows but the defaults leave out (e.g. one whose absence means
        "auto") can still be set from the environment."""
        paths: List[Tuple[str, ...]] = []

        def walk(node, prefix):
            props = node.get("properties") if isinstance(node, dict) else None
            if not isinstance(props, dict):
                if prefix:
                    paths.append(prefix)
                return
            for name, child in props.items():
                walk(child, prefix + (name,))

        for section, node in (self._load_schema() or {}).items():
            if not section.startswith("__"):
                walk(node, (section,))
        return paths

    def _apply_cli_args(self, args: argparse.Namespace) -> None:
        """
        Apply command line flag overrides to the configuration.

        Only the flags in ``CLI_OVERRIDES`` plus ``--auth-disabled`` are
        configuration; ``--data-dir`` sets ``server.data_dir``, not
        ``data.dir``.
        """
        applied = []
        for dest, key_path in self.CLI_OVERRIDES.items():
            value = getattr(args, dest, None)
            if value is None:
                continue
            self._set_override(list(key_path), value, f"cli:--{dest.replace('_', '-')}")
            applied.append(f"--{dest.replace('_', '-')}")

        if getattr(args, "auth_disabled", False):
            self._set_override(["auth", "enabled"], False, "cli:--auth-disabled")
            applied.append("--auth-disabled")

        if getattr(args, "agents", False):
            self._set_override(["agent", "connections"], True, "cli:--agents")
            applied.append("--agents")

        if getattr(args, "allow_dataset_writes", False):
            self._set_override(["server", "dataset_panel_sets", "write"], "all", "cli:--allow-dataset-writes")
            applied.append("--allow-dataset-writes")

        if getattr(args, "no_dataset_refresh", False):
            self._set_override(["server", "dataset_refresh"], "off", "cli:--no-dataset-refresh")
            applied.append("--no-dataset-refresh")

        for flag in applied:
            self.sources[f"cli_arg_{flag.lstrip('-').replace('-', '_')}"] = flag
        if applied:
            self._record("cli", " ".join(applied), "loaded")
            logger.debug(f"Applied {len(applied)} command line argument overrides")

    def _finalize(self) -> None:
        """Derive values that depend on the merged result."""
        server = self.config.setdefault("server", {})
        auth = self.config.setdefault("auth", {})

        if isinstance(server.get("data_dir"), str):
            server["data_dir"] = os.path.expanduser(server["data_dir"])

        # Where annzarro keeps what it writes. Under systemd, StateDirectory= and
        # CacheDirectory= replace the built-in defaults only: a flag, an environment
        # variable or a configuration file still wins. The panel-set and cache
        # directories follow the state directory unless named.
        for key, var in (("state_dir", "STATE_DIRECTORY"), ("cache_dir", "CACHE_DIRECTORY")):
            given = paths.systemd_dir(var)
            if given and self.origins.get(f"server.{key}", "defaults:").startswith("defaults:"):
                self._set_override(["server", key], given, f"derived:${var}")
        server["state_dir"] = os.path.abspath(os.path.expanduser(
            str(server.get("state_dir") or paths.DEFAULT_STATE_DIR)))
        for key, leaf in (("panel_sets_dir", "panel-sets"), ("cache_dir", "cache")):
            if server.get(key):
                server[key] = os.path.abspath(os.path.expanduser(str(server[key])))
            else:
                self._set_override(["server", key], os.path.join(server["state_dir"], leaf),
                                   "derived:state dir")
        paths.set_state_dir(server["state_dir"], server["panel_sets_dir"], server["cache_dir"])

        # Runtime state never lands in the package directory, and only lands in
        # the working directory when a relative path is configured explicitly.
        if not server.get("log_file"):
            self._set_override(["server", "log_file"], str(paths.default_log_file()),
                               "derived:user state dir")
        else:
            server["log_file"] = os.path.expanduser(str(server["log_file"]))

        user_file = auth.get("user_file")
        if not user_file:
            checkout = paths.source_checkout_root()
            legacy = checkout / "config" / "auth" / "users.json" if checkout else None
            if legacy is not None and legacy.is_file():
                self._set_override(["auth", "user_file"], str(legacy),
                                   "derived:source checkout (legacy location)")
            else:
                self._set_override(["auth", "user_file"],
                                   str(paths.user_state_dir() / "auth" / "users.json"),
                                   "derived:user state dir")
        else:
            user_file = os.path.expanduser(str(user_file))
            if not os.path.isabs(user_file):
                # Historical behaviour (AuthManager) resolved relative paths
                # against the checkout root; outside a checkout that would be
                # site-packages, so use the state directory instead.
                anchor = paths.source_checkout_root() or paths.user_state_dir()
                user_file = str(Path(anchor) / user_file)
            auth["user_file"] = user_file

        # A server reachable from other machines requires login, unless
        # explicitly disabled with --auth-disabled or ANNZARRO_AUTH_DISABLED.
        host = server.get("host")
        if env_flag("ANNZARRO_AUTH_DISABLED"):
            self._set_override(["auth", "enabled"], False, "env:ANNZARRO_AUTH_DISABLED")
        elif (host and str(host) not in ("127.0.0.1", "localhost", "::1")
              and self.origins.get("auth.enabled") != "cli:--auth-disabled"):
            if not auth.get("enabled"):
                self._set_override(["auth", "enabled"], True, "derived:non-loopback host")
                logger.info("Authentication enabled by default for non-localhost host")
        # The session secret is resolved by annzarro.server.secret_key, which every
        # entry point (annzarro start and the WSGI factory) goes through.

    #: Top-level sections of the hierarchical configuration.
    SECTIONS = ("server", "auth", "branding", "ui", "site", "limits")
    #: Flat (Flask-style) keys that belong outside the ``server`` section.
    FLAT_KEY_MAP = {
        "auth_enabled": ("auth", "enabled"),
        "user_file": ("auth", "user_file"),
        "secret_key": ("auth", "secret_key"),
        "session_timeout": ("auth", "session_timeout"),
        "cookie_secure": ("auth", "cookie_secure"),
        "app_name": ("branding", "app_name"),
        "project_description": ("branding", "project_description"),
        "contact_info": ("branding", "contact_info"),
        "admin_contact": ("branding", "admin_contact"),
    }

    def _nest_flat_config(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Turn a flat Flask-style config (``{"host": ..., "auth_enabled": ...}``)
        into the hierarchical form; anything already sectioned is returned as is.

        Without this a flat file merged its keys at the top level, where nothing
        reads them -- e.g. ``"auth_enabled": true`` in the former
        production_config.json was silently ignored.
        """
        if not isinstance(data, dict) or any(k in data for k in self.SECTIONS):
            return data
        nested: Dict[str, Any] = {}
        for key, value in data.items():
            section, name = self.FLAT_KEY_MAP.get(key, ("server", key))
            nested.setdefault(section, {})[name] = value
        return nested

    def _deep_update(self, target: Dict[str, Any], source: Dict[str, Any]) -> None:
        """
        Recursively update a dictionary with another dictionary.
        
        Args:
            target: Target dictionary to update
            source: Source dictionary with values to apply
        """
        for key, value in source.items():
            if key in target and isinstance(target[key], dict) and isinstance(value, dict):
                # Recursively update nested dictionaries
                self._deep_update(target[key], value)
            else:
                # Replace or add value
                target[key] = deepcopy(value)
    
    def _set_nested_value(self, config: Dict[str, Any], path: List[str], value: Any) -> None:
        """
        Set a value in a nested dictionary based on a path.
        
        Args:
            config: Configuration dictionary
            path: List of keys forming a path to the value
            value: Value to set
        """
        current = config
        
        # Navigate to the correct location
        for i, key in enumerate(path[:-1]):
            # Create nested dictionaries if they don't exist
            if key not in current or not isinstance(current[key], dict):
                current[key] = {}
            current = current[key]
        
        # Set the value at the final location
        current[path[-1]] = value
    
    def _value_kind(self, path: List[str]) -> Optional[str]:
        """``"number"`` or ``"switch"`` for a setting that is one, by its type in schema.yaml (else by its default), or None:
        a text, a list, or a setting that takes a switch or a text."""
        if tuple(path) == ("server", "hosted"):          # in neither the schema nor the defaults
            return "switch"
        node = (self._load_schema() or {}).get(path[0])
        for name in path[1:]:
            node = ((node if isinstance(node, dict) else {}).get("properties") or {}).get(name)
        types = node.get("type") if isinstance(node, dict) else None
        if types is None:
            default = self._get_nested(path)
            types = "boolean" if isinstance(default, bool) else "number" if isinstance(default, (int, float)) else None
        types = {types} if isinstance(types, str) else set(types or ())
        types.discard("null")
        if types and types <= {"integer", "number"}:
            return "number"
        return "switch" if types == {"boolean"} else None

    def _convert_value(self, value: str, kind: Optional[str] = None) -> Any:
        """
        Convert a string value to an appropriate type.
        
        Args:
            value: String value to convert
            kind: ``"number"`` (0 and 1 are numbers), ``"switch"`` (on and off are read too), or None (_value_kind)
            
        Returns:
            Converted value
        """
        # Check for boolean values
        word = value.lower()
        if word in ('true', 'yes') or (word == '1' and kind != "number") or (word == 'on' and kind == "switch"):
            return True
        elif word in ('false', 'no') or (word == '0' and kind != "number") or (word == 'off' and kind == "switch"):
            return False
            
        # Check for numeric values
        try:
            if '.' in value:
                return float(value)
            else:
                return int(value)
        except ValueError:
            # It's a string
            return value
    
    def get_config_info(self) -> Dict[str, Any]:
        """
        Get information about the configuration sources and values.

        Returns:
            ``sources`` (loaded sources, name -> path), ``layers`` (every source
            considered, in precedence order, with its outcome), ``origins``
            (dotted key -> source that set it), plus the ANNZARRO_* environment
            and argv. Secret values (a variable whose name or whose target key
            names a secret, a ``--password`` argument) are masked: this is
            printed by ``annzarro config info``.
        """
        if not self._security_metadata:
            self._load_schema()
        sensitive_vars = {origin[len("env:"):] for key, origin in self.origins.items()
                          if origin.startswith("env:") and self._is_sensitive_key(key)}
        environment_variables = {}
        for name, value in os.environ.items():
            if not name.startswith(self.ENV_PREFIX):
                continue
            secret = name in sensitive_vars or any(
                word in name for word in ("SECRET", "PASSWORD", "PASSWD", "TOKEN", "CREDENTIAL"))
            environment_variables[name] = self.MASK if secret and value else value
        args = self.argv[1:] if len(self.argv) > 1 else []
        masked_args = []
        for i, arg in enumerate(args):
            if i and args[i - 1] in ("--password", "--secret-key"):
                arg = self.MASK
            elif arg.startswith(("--password=", "--secret-key=")):
                arg = arg.split("=", 1)[0] + "=" + self.MASK
            masked_args.append(arg)
        return {
            "environment": self.environment,
            "sources": dict(self.sources),
            "layers": [dict(layer) for layer in self.layers],
            "origins": dict(self.origins),
            "environment_variables": environment_variables,
            "command_line_args": masked_args
        }

    def _is_sensitive_key(self, key: str) -> bool:
        """A dotted config key whose value is a secret (schema or name says so)."""
        leaf = key.rsplit(".", 1)[-1]
        return (self._get_security_level(key) == "sensitive"
                or "secret" in leaf or "password" in leaf)

    def validate_config(self) -> Tuple[bool, List[str]]:
        """
        Validate the merged configuration.

        Returns:
            Tuple of (is_valid, error_messages)
        """
        errors = []
        warnings = []

        # Check required fields
        required_fields = [
            ("server", "host"),
            ("server", "port"),
            ("server", "data_dir")
        ]

        for section, field in required_fields:
            value = self.config.get(section, {}).get(field) if isinstance(self.config.get(section), dict) else None
            if value is None or value == "":
                errors.append(f"Missing required configuration: {section}.{field}")

        server_section = self.config.get("server") if isinstance(self.config.get("server"), dict) else {}
        mode = server_section.get("arbitrary_paths", "admins")
        if str(mode).strip().lower() not in ("admins", "local-only", "none"):
            errors.append(f"Invalid server.arbitrary_paths: {mode!r} (expected admins, local-only or none)")

        follow = server_section.get("follow_symlinks_outside", True)
        if not isinstance(follow, bool):
            errors.append(f"Invalid server.follow_symlinks_outside: {follow!r} (expected true or false)")

        follow_h5 = server_section.get("follow_h5ad_external_files", False)
        if not isinstance(follow_h5, bool):
            errors.append(f"Invalid server.follow_h5ad_external_files: {follow_h5!r} (expected true or false)")

        from ..server.limits import deprecated_settings, validate_limits
        errors.extend(validate_limits(server_section))
        from ..server.limits import removed_cost_limits, validate_cost_limits
        errors.extend(validate_cost_limits(self.config.get("limits")))
        from ..server.policy.agents import lifetime_problems, unknown_keys
        errors.extend(lifetime_problems(self.config))
        warnings.extend(unknown_keys(self.config))
        warnings.extend(removed_cost_limits(self.config.get("limits")))
        warnings.extend(deprecated_settings(server_section))

        port = self.config.get("server", {}).get("port") if isinstance(self.config.get("server"), dict) else None
        if port is not None and (isinstance(port, bool) or not isinstance(port, int) or not 0 < port < 65536):
            errors.append(f"Invalid server.port: {port!r} (expected an integer 1-65535)")

        # Validate auth configuration
        if self.config.get("auth", {}).get("enabled", False):
            if not self.config.get("auth", {}).get("user_file"):
                errors.append("Authentication is enabled but no user_file is set")

        # Check for duplicate keys in YAML files
        for file_path, duplicates in self._duplicate_keys.items():
            for key, line_num in duplicates:
                warning = f"Duplicate key '{key}' in {file_path} (line {line_num}) - later values will override earlier ones"
                warnings.append(warning)
                errors.append(warning)  # Treat as an error for validation

        # Log warnings
        for warning in warnings:
            logger.warning(f"Configuration warning: {warning}")

        return len(errors) == 0, errors

    #: switches for which a wrong word stops the start, with an error that names the setting
    STRICT_SWITCHES = ("server.follow_symlinks_outside", "site.")
    #: switches that are policy keys: the policy ignores a wrong word, with a line of its own (policy/resolver.py)
    POLICY_SWITCHES = ("server.text_index_enabled", "ui.defaults.offer_default_panel_set", "ui.paste_focus.enabled",
                       "agent.connections", "agent.entrance", "agent.guides", "agent.plain_http", "agent.visitors", "server.share_links_http")

    def _say_wrong_word(self, env_var: str, raw: str, name: str, value: Any) -> None:
        """Log what a word that is neither on nor off is taken as: what the reader of the setting makes of ``value``."""
        if name.startswith(self.STRICT_SWITCHES) or name in self.POLICY_SWITCHES:
            return
        from ..server import confinement, metrics, update_check
        if name == "server.metrics_enabled":            # these know the words for on, and take any other as off
            on = metrics.enabled({"metrics_enabled": value})
        elif name == "server.update_check":
            on = update_check.enabled({"update_check": value})
        elif name == "server.follow_h5ad_external_files":
            on = confinement.follows_h5ad_external_files({"follow_h5ad_external_files": value})
        else:
            on = bool(value)
        logger.warning(f"{env_var}={raw!r} is neither on nor off: {name} is taken as {'on' if on else 'off'}. Write on or off.")

    MASK = "********"

    def masked_config(self) -> Dict[str, Any]:
        """The merged configuration with sensitive values replaced by a mask.

        A value is sensitive when the schema says so or its key names a secret.
        """
        if not self._security_metadata:
            self._load_schema()
        masked = deepcopy(self.config)
        for key, value in self._flatten_config(self.config).items():
            if self._is_sensitive_key(key) and value:
                self._set_nested_value(masked, key.split("."), self.MASK)
        return masked

    @staticmethod
    def client_keys(tree: Dict[str, Any]) -> Dict[str, Any]:
        """The flat keys the Flask app and the browser read (app_name,
        contact_info, ui_*, enabled_panel_types, integrations), from a
        hierarchical config -- the whole one, or only its public part."""
        flat: Dict[str, Any] = {}
        # Branding section
        if "branding" in tree:
            branding = tree["branding"]
            flat["app_name"] = branding.get("app_name", "AnnZarro")
            flat["project_description"] = branding.get(
                "project_description", "Zarr-based AnnData Visualization Tool"
            )
            flat["contact_info"] = branding.get("contact_info", {})
            flat["admin_contact"] = branding.get("admin_contact")
        
        # UI defaults
        if "ui" in tree and "defaults" in tree["ui"]:
            for key, value in tree["ui"]["defaults"].items():
                flat[f"ui_{key}"] = value
                
        # UI panel types
        if "ui" in tree and "enabled_panel_types" in tree["ui"]:
            flat["enabled_panel_types"] = tree["ui"]["enabled_panel_types"]
        
        # Cache configuration
        if "ui" in tree and "cache" in tree["ui"]:
            cache_config = tree["ui"]["cache"]
            flat["ui_cache_max_entries"] = cache_config.get("max_entries", 1000)
            flat["ui_cache_max_size_mb"] = cache_config.get("max_size_mb", 1024)
            
        # Autosave configuration
        if "ui" in tree and "autosave" in tree["ui"]:
            autosave_config = tree["ui"]["autosave"]
            flat["ui_autosave_enabled"] = autosave_config.get("enabled", True)
            flat["ui_autosave_interval_ms"] = autosave_config.get("interval_ms", 10000)
            flat["ui_autosave_storage_key"] = autosave_config.get("storage_key", "annzarro_autosave")
            flat["ui_autosave_session_name"] = autosave_config.get("session_name", "Autosave")
            flat["ui_autosave_show_in_list"] = autosave_config.get("show_in_list", True)
            flat["ui_autosave_auto_restore"] = autosave_config.get("auto_restore", "reload")
            
        # External integrations
        if "integrations" in tree:
            flat["integrations"] = tree["integrations"]
        
        return flat

    def to_flask_config(self) -> Dict[str, Any]:
        """
        Convert hierarchical configuration to flat Flask configuration.
        
        Returns:
            Flattened configuration dictionary for Flask
        """
        flask_config = {
            # Mark this as coming from the config manager
            "__using_config_manager": True,
            # The hierarchical form, for /api/v1/config to filter by tier
            "config_tree": deepcopy(self.config),
            # which layer set each key ("defaults:base", "project", "env:..."), so
            # the policy registry can tell the operator's values from the package's
            "config_origins": dict(self.origins),
            # the files that were read, which are never dataset content (server/confinement.own_places)
            "config_files": [layer["path"] for layer in self.layers
                             if layer["path"] and not layer["name"].startswith(("defaults", "env", "cli")) and layer["status"] != "not found"],
        }
        
        # Server section
        if "server" in self.config:
            logger.info(f"Server host in nested config: {self.config['server'].get('host', 'NOT FOUND')}")
            for key, value in self.config["server"].items():
                flask_config[key] = value
            
        logger.info(f"Final flattened host: {flask_config.get('host', 'NOT FOUND')}")
        
        # Auth section
        if "auth" in self.config:
            auth_config = self.config["auth"]
            flask_config["auth_enabled"] = auth_config.get("enabled", False)
            flask_config["user_file"] = auth_config.get("user_file", "users.json")
            # None => a key is generated and stored beside the users file
            flask_config["secret_key"] = auth_config.get("secret_key")
            for key in ("session_timeout", "cookie_secure"):
                if key in auth_config:
                    flask_config[key] = auth_config[key]
        
        flask_config.update(self.client_keys(self.config))
        # the site's identity and texts (server/site.py reads them whole)
        if "site" in self.config:
            flask_config["site"] = deepcopy(self.config["site"])
        
        return flask_config


    def _load_schema(self) -> Dict[str, Any]:
        """
        Load and parse the schema file.
        
        Returns:
            Schema dictionary or empty dict if schema could not be loaded
        """
        if self._schema is not None:
            return self._schema
            
        if yaml is None:
            logger.warning("PyYAML is not installed. Schema validation not available.")
            return {}
            
        try:
            if not os.path.exists(self.SCHEMA_PATH):
                logger.warning(f"Schema file not found: {self.SCHEMA_PATH}")
                return {}
                
            with open(self.SCHEMA_PATH, 'r', encoding="utf-8") as f:
                schema = yaml.safe_load(f)
                
            # Cache schema
            self._schema = schema
            
            # Parse security metadata from schema
            self._parse_security_metadata(schema)
            
            return schema
        except Exception as e:
            logger.error(f"Error loading schema: {e}")
            return {}
    
    def _parse_security_metadata(self, schema: Dict[str, Any], path: str = "") -> None:
        """Record every ``security:`` annotation in the schema, by dotted path.

        Both property-level annotations (``server.port``) and object-level
        ones (``branding``: the whole section) are read; a key inherits the
        nearest annotated ancestor's tier (``_get_security_level``). A guard
        that returned at the root whenever ``__security_levels`` was present
        used to skip the whole traversal, so no annotation was ever read
        (issue #32).
        """
        if not isinstance(schema, dict):
            return
        if path and "security" in schema:
            self._security_metadata[path] = schema["security"]
        children = schema.get("properties") if path else schema
        if not isinstance(children, dict):
            return
        for key, child in children.items():
            if key.startswith("__") or not isinstance(child, dict):
                continue
            self._parse_security_metadata(child, f"{path}.{key}" if path else key)

    def _get_security_level(self, path: str) -> str:
        """Tier of a dotted key: its own annotation, else its nearest annotated
        ancestor's, else ``internal`` (never published, never masked)."""
        if not self._security_metadata:
            self._load_schema()
        parts = path.split('.')
        for i in range(len(parts), 0, -1):
            level = self._security_metadata.get('.'.join(parts[:i]))
            if level:
                return level
        return "internal"

    def filter_by_level(self, config: Dict[str, Any], security_level: str = "public") -> Dict[str, Any]:
        """The keys of ``config`` (hierarchical) at or below ``security_level``.

        Fails closed: without a readable schema nothing is published at the
        ``public`` level, and a ``sensitive`` value is only ever returned when
        ``sensitive`` is asked for explicitly.
        """
        if not self._security_metadata:
            self._load_schema()
        if not self._security_metadata and security_level != "sensitive":
            logger.error("No security annotations loaded from the schema; publishing nothing")
            return {}
        level_value = self.SECURITY_LEVELS.get(security_level, 0)
        filtered: Dict[str, Any] = {}
        for config_path, config_value in self._flatten_config(config).items():
            tier = self._get_security_level(config_path)
            if self.SECURITY_LEVELS.get(tier, 1) <= level_value:
                self._set_nested_value(filtered, config_path.split('.'), config_value)
        return filtered

    def get_filtered_config(self, security_level: str = "public") -> Dict[str, Any]:
        """The loaded configuration filtered to ``security_level`` (see
        ``filter_by_level``)."""
        return self.filter_by_level(self.config, security_level)

    def _flatten_config(self, config: Dict[str, Any], prefix: str = "") -> Dict[str, Any]:
        """
        Flatten a nested configuration dictionary into a flat dictionary with dotted keys.
        
        Args:
            config: Configuration dictionary
            prefix: Prefix for keys
            
        Returns:
            Flat dictionary with dotted keys
        """
        flat_config = {}
        
        for key, value in config.items():
            # Create the new key with prefix
            new_key = f"{prefix}.{key}" if prefix else key
            
            # If value is a dictionary, recurse
            if isinstance(value, dict):
                flat_config.update(self._flatten_config(value, new_key))
            else:
                # Add the key-value pair to the flat dictionary
                flat_config[new_key] = value
                
        return flat_config


# Singleton instance for easier imports
config_manager = ConfigManager()
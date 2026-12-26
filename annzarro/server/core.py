"""
Core module for the Annzarro server.

This module contains core functionality for the Annzarro server,
including configuration, initialization, and routing.
"""

import glob
import io
import os
import re
import json
import logging
from pathlib import Path
from typing import Dict, Any, Optional
from functools import wraps
import time
from urllib.parse import quote, urlsplit

from flask import (Flask, request, jsonify, session, redirect, url_for, current_app,
                   render_template, has_request_context, make_response)
from ..utils.json_utils import NumpyJSONEncoder
from flask_cors import CORS
from flask.sessions import SecureCookieSessionInterface
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.middleware.proxy_fix import ProxyFix

from annzarro.utils.paths import default_data_dir
from ..core.remote import is_remote_path
from annzarro.utils.host_words import hw, webonly
from annzarro.utils import private_files

__all__ = [
    "create_app",
]


logger = logging.getLogger(__name__)

# Default configuration
DEFAULT_CONFIG = {
    "host": "127.0.0.1",
    "port": 8000,
    "debug": False,
    "cors_enabled": False,  # Not needed for unified server but kept for backward compatibility
    "cors_origins": "*",
    "https_enabled": False,
    "cert_file": None,
    "key_file": None,
    "data_dir": None,                  # None = ~/annzarro-data (paths.default_data_dir)
    "static_dir": None,  # None = the frontend static directory (paths.frontend_dir)
    "log_file": None,  # None = ~/.annzarro/logs/annzarro_server.log
    "log_level": "INFO",
    "log_format": "text",  # "json" = one JSON object per line on stderr (jsonlog.py)
    "metrics_enabled": False,  # True = Prometheus /metrics for the networks in metrics_allow (metrics.py)
    "abandon_on_disconnect": True,  # False = reads run to the end after the browser has gone (client_gone.py)
    "idle_stop_min": 0,  # minutes without a request after which `annzarro start` stops the server; 0 = never (idle_stop.py)
    "update_check": True,  # True = the admin Health page may ask PyPI for a newer version (update_check.py)
    "auth_enabled": False,
    "user_file": "users.json",
    "unified_server": True,  # New flag to indicate we're using the unified server approach
    "max_response_elements": 10000000, # Maximum number of elements in array responses (as base.yaml)
    "max_pairwise_response_elements": 2000000,  # ... in a multi-row obsp/varp response (as base.yaml)
    "secret_key": None,                # Login cookie key; None = generated and stored beside user_file
    "cache_memory_mb": 1000,           # Maximum memory in MB for backend caching
    "cache_enabled": True,             # Whether to enable backend caching
    "cache_dataset_limit": 10,         # Maximum number of datasets to keep in memory
    "refresh_min_interval_s": 10,      # POST /data/refresh walks a dataset at most this often
    "name_index_max_mb": None,      # MB all cell/gene-name search indices may hold; None = 15% of RAM (512 MB..16 GB)
    "name_search_scan_names": 100000000,  # names a search without an index (store over the budget) reads
    "dataset_folder_max_entries": 500,  # entries one dataset-picker folder request returns (the rest is "show more")
    "listing_probe_threads": 8,         # datasets a folder listing opens at a time (1 = one after another)
    "dataset_search_max_depth": 6,      # folders deep the picker's search of the data directory goes
    "dataset_search_max_entries": 20000, # entries that search looks at before it stops (and says so)
    "dataset_details_check_budget_s": 1.5,  # seconds the details request spends on a store check before it answers with the findings so far; 0 = no check
    "text_index_enabled": True,           # the description index and its search (policy key datasets.text-search.enabled)
    "text_index_workers": 2,              # threads the index crawl reads stores with
    "text_index_store_timeout_s": 15,     # seconds the crawl waits for one store before it reads the next
    "text_index_max_stores": 20000,       # stores one crawl covers
    "text_index_readme_kb": 64,           # KB of each README indexed
    "text_index_max_mb": 64,              # MB of text the index may hold (READMEs are dropped from the largest down)
    "text_index_ttl_s": 1800,            # age after which the keeper reads the datasets again for changes
    "name_search_max_regex_chars": 200,   # longest regex a name search runs (a longer one is a 400 regex_too_long)
    "name_search_timeout_s": 10,          # seconds a regex name search scans before it answers partially; 0 = no limit
    "read_user_share_percent": 50,        # % of read_budget_mb one user (else one address) may hold at once; 0 = no share
    "subset_budget_mb": None,             # MB the cell subsets one worker computes at once may hold (55 B a cell); None = 15% of RAM
    "subset_wait_s": 30,                  # seconds a subset waits for that budget before a 503
    "compute_budget_mb": 4608,            # MB all compute jobs (scores, groupings) in one worker may hold at once; they wait when it is full
    "group_code_cache_mb": 512,           # MB of group codes one worker keeps; counted in compute_budget_mb, emptied first
    "max_requests": 20000,                # gunicorn: requests a worker serves before it is replaced (frees creeping memory); 0 = never
    "max_requests_jitter": 2000,          # gunicorn: up to this many extra requests, random per worker, so workers do not restart together
    "limit_request_line": 0,              # gunicorn: longest request line in bytes; 0 = unlimited (the proxy bounds it); gunicorn caps any other value at 8190
    "limit_request_fields": 100,          # gunicorn: most header fields in a request
    "limit_request_field_size": 8190,     # gunicorn: longest header field in bytes
    "max_request_mb": 64,                 # MB one request body may have (panel-set saves and imports); over it 413 request_too_large; 0 = no limit
    "max_sessions_per_user": 500,         # panel sets one user may keep (login off: all sets are one user's); 0 = no limit
    "max_sessions": 5000,                 # panel sets on the whole server; 0 = no limit
    "max_sessions_mb": 256,               # MB all panel sets may take together; 0 = no limit
    "lock_timeout_s": 10,                 # seconds a request waits for the users file / admin state lock before a 503 busy
    "follow_symlinks_outside": True,      # false: reads for a dataset must resolve inside the data folders (core/store_confine.py)
    "follow_h5ad_external_files": False,  # true: an .h5ad with external links, virtual datasets or external storage is read, its links followed (core/store_confine.py)
    "admin_data_roots": [],               # directories under which admins may add data directories in the browser (empty = adding is off)
    "admin_reauth_minutes": 30,           # minutes an admin's password entry lets them change things; 0 = never asked
    "admin_rate_per_minute": 30,          # admin changes per minute per admin and worker (reads get 8x)
    "admin_audit_max_mb": 50,             # MB at which the admin audit log rotates (5 files kept); 0 = never
    "dataset_scan_max_entries": 200000,   # directory entries a dataset listing or /status count reads before it stops
    "max_read_mb": None,            # MB one read of an obsp/varp matrix may hold in memory, sized from metadata; None = 5% of RAM (256 MB..4 GB)
    "max_names_json_mb": 2048,      # MB a names reply built whole may hold (readers that cannot stream: h5ad); zarr streams; 0 = no limit
    "names_stream_max_concurrent": 2,   # full cell/gene name lists one worker sends at once (each holds a thread until read); 0 = no limit
    "names_stream_slot_above": 1000000,  # only name lists of more names than this count against names_stream_max_concurrent
    "read_budget_mb": None,         # MB all pairwise reads in flight in one worker may hold; None = 2 x max_read_mb
    "read_wait_s": 5,               # seconds a pairwise read waits for that budget before a 503
    "remote_stores": "auto",           # auto | allow | deny -- s3://, gs://, http(s):// datasets
    "remote_allowlist": [],            # URL prefixes remote datasets must start with
    "remote_credentials": "anonymous", # anonymous | environment (AWS/GCP credential chain)
    "remote_connect_timeout_s": 10,    # seconds to connect to a remote store
    "remote_read_timeout_s": 30,       # seconds between bytes before a 504
    "remote_request_timeout_s": None,  # seconds one request may spend on remote reads; None = 120 hosted / 600 single-user, 0 = off
    "remote_chunk_cache_mb": 256,      # raw-bytes LRU per open remote store; 0 = off
    "cross_origin_isolation": "off",   # off | on | auto -- COOP/COEP headers (server/isolation.py)
    "app_name": "AnnZarro",            # Application name shown on login page
    "project_description": "Zarr-based AnnData Visualization Tool",  # Project description shown on login page
    "admin_contact": None,             # Who a user who sees only some datasets is told to ask for access
    "contact_info": {                  # Contact information shown on login page
        "email": None,                 # Contact email address
        "lab_name": None,              # Name of the lab or organization
        "lab_url": None,               # Lab/organization website URL
        "custom_html": None            # Custom HTML content for additional contact info
    }
}

#: Default seconds of inactivity before a login expires (auth.session_timeout).
DEFAULT_SESSION_TIMEOUT = 8 * 3600


def is_logged_in() -> bool:
    """Whether the current request carries a live login session.

    A session idle for longer than ``session_timeout`` seconds (0 = never)
    is cleared. The idle clock lives in the signed cookie, so it cannot be
    reset by the client; it is refreshed at most once a minute to avoid
    re-sending the cookie on every request.
    """
    if "user_id" not in session:
        return False
    timeout = current_app.config.get("session_timeout", DEFAULT_SESSION_TIMEOUT)
    now = time.time()
    try:
        last = float(session.get("last_activity", 0))
    except (TypeError, ValueError):
        last = 0.0
    if timeout and now - last > float(timeout):
        logger.info(f"Login session of {session.get('user_id')!r} expired after {timeout}s idle")
        session.clear()
        return False
    # A removed user, or a login from before a password change, no longer counts
    manager = getattr(current_app, "auth_manager", None)
    if manager is not None and not manager.session_is_current(
            session["user_id"], session.get("login_at", 0)):
        logger.info(f"Login session of {session.get('user_id')!r} revoked "
                    "(user removed or password changed)")
        session.clear()
        return False
    if now - last > 60:
        session["last_activity"] = now
    return True


def safe_next(target: Optional[str], root: str = "") -> str:
    """``target`` if it is a path in this app, else the app's front page.

    Only a relative path that starts with a single ``/`` is accepted, so a
    crafted ``/login?next=//evil.example`` or ``next=https://...`` cannot send
    a user who just signed in to another site. ``root`` is the path the app is
    mounted at (``request.script_root``, e.g. ``/explore``); ``target`` is the
    path as the browser sees it, so it must lie under ``root``, which also
    keeps a login from sending the user to another app on the same host.
    """
    home = root + "/"
    if not target or not isinstance(target, str):
        return home
    if any(c in target for c in "\r\n\\") or any(ord(c) < 0x20 for c in target):
        return home
    if not target.startswith("/") or target.startswith("//"):
        return home
    parts = urlsplit(target)
    if parts.scheme or parts.netloc:
        return home
    if parts.path != root and not parts.path.startswith(home):
        return home
    path = parts.path[len(root):]
    if path.startswith("/login") or path.startswith("/logout"):
        return home
    return target


def normalize_url_prefix(value: Optional[str]) -> str:
    """``server.url_prefix`` as a mount point: ``/explore/`` -> ``/explore``,
    and ``None``, ``""`` or ``/`` -> ``""`` (the root).

    Raises ValueError for anything but a plain path, since the prefix ends up
    in every URL the app writes and in the login cookie's Path.
    """
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"server.url_prefix must be a path such as /explore, not {value!r}")
    prefix = value.strip().strip("/")
    if not prefix:
        return ""
    segments = prefix.split("/")
    if (any(seg in ("", ".", "..") for seg in segments)
            or not re.fullmatch(r"[A-Za-z0-9._~/-]+", prefix)):
        raise ValueError(f"server.url_prefix must be a path such as /explore, not {value!r}")
    return "/" + prefix


class _PlainForwarded:
    """Bring the X-Forwarded-* values into the form ProxyFix reads."""

    def __init__(self, app):
        self.app = app

    def __call__(self, environ, start_response):
        for name in ("FOR", "PROTO", "HOST", "PREFIX"):
            value = environ.get("HTTP_X_FORWARDED_" + name)
            if value and '"' in value:
                environ["HTTP_X_FORWARDED_" + name] = value.replace('"', "")
        return self.app(environ, start_response)


class PrefixMiddleware:
    """Mount the app at a fixed path (``server.url_prefix``).

    Sets ``SCRIPT_NAME`` so every URL Flask builds (``url_for``, redirects,
    ``request.script_root`` in the templates, the cookie Path) carries the
    prefix. Works whether the proxy strips the prefix before forwarding
    (``proxy_pass http://127.0.0.1:8766/;``) or passes the path through
    unchanged (``proxy_pass http://127.0.0.1:8766;``).
    """

    def __init__(self, app, prefix: str):
        self.app = app
        self.prefix = prefix

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "") or ""
        if path == self.prefix or path.startswith(self.prefix + "/"):
            environ["PATH_INFO"] = path[len(self.prefix):] or "/"
        environ["SCRIPT_NAME"] = self.prefix
        return self.app(environ, start_response)


def safe_fragment(fragment: Optional[str]) -> str:
    """A URL fragment (``#view=...``) to re-attach after login, or ``""``."""
    if not fragment or not isinstance(fragment, str):
        return ""
    fragment = fragment.lstrip("#")
    if not fragment or any(ord(c) < 0x20 for c in fragment):
        return ""
    return "#" + fragment


def login_required_response():
    """What a request that needs login gets without one: 401 for the API,
    a redirect to the login page for everything else.

    The redirect carries the page asked for (path and query) as ``next``, so
    a shared link survives signing in. Its ``#view=`` fragment never reaches
    the server; the browser keeps it across this redirect and the login page
    posts it back (see templates/login.html). A browser whose share link does
    not open now gets the page that says so instead.
    """
    if request.path.startswith("/api/"):
        # reason lets the frontend tell an expired login from other 401s
        # (static/js/utils/session-expiry.js)
        return jsonify({"error": "Authentication required", "reason": "login_required"}), 401
    root = request.script_root
    target = root + (request.full_path.rstrip("?") if request.query_string else request.path)
    login = root + "/login" + ("" if safe_next(target, root) == root + "/" else "?next=" + quote(target, safe="/"))
    if request.path in ("/", "/index.html"):
        from .share_routes import over
        page = over(login)
        if page:
            return page
    return redirect(login)


def require_auth(f):
    """
    Decorator for routes that require authentication.
    
    Args:
        f: Function to decorate
        
    Returns:
        Decorated function
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        from flask import current_app
        
        # Check if auth is enabled in the application config
        if not current_app.config.get("auth_enabled", False):
            logger.debug(f"Auth disabled in config, allowing access to {request.path}")
            return f(*args, **kwargs)
            
        # Check if user is logged in (in session)
        from annzarro.server import access
        if not is_logged_in() and access.guest() is None:
            logger.warning(f"Unauthenticated access attempt to {request.path}")
            return login_required_response()
            
        # User is authenticated, proceed with the original function
        logger.debug(f"Authenticated access to {request.path} by {session.get('user_id')}")
        return f(*args, **kwargs)
    return decorated_function

class _LoginCookieInterface(SecureCookieSessionInterface):
    """Flask's signed-cookie sessions with ``cookie_secure: auto``: the login
    cookie is marked Secure exactly when the request came over HTTPS (as
    reported by the trusted proxies, see ``proxy_count``).

    The cookie's Path is the path the app is mounted at (``/explore`` behind a
    proxy, see ``url_prefix``), so the browser does not send it to other apps
    on the same host, and two AnnZarro servers under different paths keep
    separate logins."""

    def get_cookie_path(self, app):
        configured = app.config.get("SESSION_COOKIE_PATH")
        if configured:
            return configured
        return (request.script_root if has_request_context() else "") or "/"

    def get_cookie_secure(self, app):
        mode = app.config.get("cookie_secure", "auto")
        if isinstance(mode, str) and mode.strip().lower() == "auto":
            return request.is_secure
        if isinstance(mode, str):
            return mode.strip().lower() in ("true", "yes", "1", "on")
        return bool(mode)


def resolve_dataset_segment(endpoint, values):
    """``/datasets/<path>`` names a dataset RELATIVE TO data_dir.

    The routes used to hand the segment to the readers as is, so it was
    resolved against the server's working directory, and an absolute path
    lost its leading "/" in the URL. Resolved here, before the confinement
    check sees it. (``?dataset_path=`` keeps accepting absolute paths.)
    """
    if not values or not values.get("dataset_path"):
        return
    segment = values["dataset_path"]
    if is_remote_path(segment):
        return
    data_dir = current_app.config.get("data_dir") or default_data_dir()
    values["dataset_path"] = os.path.join(data_dir, segment)
    from annzarro.server import access
    access.remember_spelling(values["dataset_path"], segment)


def require_dataset_segment():
    """404 for a ``/datasets/<path>`` that does not exist, instead of the
    routes' 200-with-an-error-body, 400 or 500."""
    path = (request.view_args or {}).get("dataset_path")
    if path and not is_remote_path(path) and not os.path.exists(path):
        return jsonify({"error": "Dataset not found. The dataset in this address is relative "
                                 "to the server's data directory.",
                        "reason": "not_found"}), 404
    return None


def create_app(config: Dict[str, Any] = None) -> Flask:
    """
    Create and configure the Flask application.

    Besides the app this configures, once for the process, the checks of ``core/store_confine.py``: the server's own files are
    never dataset content, and for the files the server's readers open or reach (an ``.h5ad`` and the files its links lead to) every
    h5py dataset made is judged by where its external-storage and virtual-source names lead. h5py used for anything else in the
    same interpreter is untouched, for files opened with a driver that shows a descriptor (h5py's default); a file that cannot be told
    is judged.

    Args:
        config: Optional configuration dictionary to override defaults
        
    Returns:
        Configured Flask application
    """
    # Create Flask app with custom template folder
    from annzarro.utils.paths import frontend_dir
    template_folder = str(frontend_dir("templates"))
    
    # Check for static folder with favicon
    static_folder = str(frontend_dir("static"))
    if os.path.exists(static_folder) and (
        os.path.exists(os.path.join(static_folder, "favicon.ico")) or
        os.path.exists(os.path.join(static_folder, "favicon.png"))
    ):
        app = Flask(__name__, template_folder=template_folder, static_folder=static_folder)
        logger.info(f"Using static folder at {static_folder}")
    else:
        app = Flask(__name__, template_folder=template_folder)
    
    # Set custom JSON encoder that handles NaN values
    app.json_encoder = NumpyJSONEncoder
    logger.info("Using custom JSON encoder to handle NaN/Infinity values")
    
    # CORS is configured in configure_app() from cors_enabled/cors_origins
    # (off by default). An unconditional CORS(app) here used to answer every
    # route with Access-Control-Allow-Origin: *, whatever the configuration.

    # Apply configuration
    if config and isinstance(config, dict):
        config_copy = dict(config)
        # Remove the marker if it exists before adding to Flask config
        if "__using_config_manager" in config_copy:
            del config_copy["__using_config_manager"]
        app.config.update(config_copy)
        logger.info("Using configuration from configuration manager")
    else:
        # Fallback if no config was provided
        logger.warning("No configuration provided, using default configuration")
        app.config.update(DEFAULT_CONFIG)
    if not app.config.get("data_dir"):
        app.config["data_dir"] = default_data_dir()
    # a server without sign-in answers only to its own names: before every other check, on every route (host_rule.py). Installed
    # before configure_app(), whose hooks would otherwise read the body of a request that is about to be refused
    from annzarro.server import host_rule
    host_rule.install(app)
    from annzarro.server import panel_sets
    panel_sets.log_startup(app.config)
    
    # A limit that is not a number would fail at its first request, not here
    from annzarro.server.limits import (configured_cost_limits, deprecated_settings, validate_cost_limits,
                                        validate_limits)
    for warning in deprecated_settings(app.config):
        logger.warning(warning)
    problems = validate_limits(app.config) + validate_cost_limits(configured_cost_limits(app.config))
    if problems:
        raise ValueError("; ".join(problems))

    # static_url(): every static file a template names carries its version (static_versions.py)
    from annzarro.server import static_versions
    static_versions.install(app)
    from annzarro.server import static_files
    static_files.install(app)    # the `static` view: build token, cache headers, compression

    # site.*: the legal texts, contact, robots and security.txt (site.py); a wrong value stops the start
    from annzarro.server import site as site_module
    site_module.install(app)
    from annzarro.utils import host_words
    host_words.install(app)      # `hw`: the words of the web or of the desktop app, for the templates
    from annzarro.server import refresh_policy
    refresh_policy.install(app)  # whether a notice may say "Refresh dataset" (dataset.refresh)

    # Login cookie: not sent on cross-site subrequests or form posts (Lax),
    # Secure per cookie_secure, never readable from JavaScript.
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.session_interface = _LoginCookieInterface()

    # Configure the app
    configure_app(app, app.config)
    
    # Setup logging
    setup_logging(app.config)
    warn_about_exposure(app.config)
    
    # A shared server only opens paths inside its data directory (see confinement.py)
    from annzarro.server import confinement
    confinement.arbitrary_paths_mode(app.config)   # refuse a misspelt value at startup
    confinement.warn_about_escaping_links(app.config)
    from annzarro.core import store_confine
    store_confine.configure(confinement.follows_symlinks_outside(app.config),
                            lambda: confinement.allowed_roots(app.config),
                            lambda: confinement.own_places(app.config),
                            follow_h5ad_external_files=confinement.follows_h5ad_external_files(app.config))
    confinement.note_data_in_own_folders(app.config)
    confinement.note_hdf5_environment()
    # /datasets/<path> segments resolve against data_dir (#45); a relative
    # ?dataset_path= does too when it is not a path from the working directory
    app.url_value_preprocessor(resolve_dataset_segment)
    # the server of one `annzarro export` run answers only the run's own browser (request_token.py); first of all
    from annzarro.server import request_token
    request_token.install(app)
    # a data request whose client has gone is not started (client_gone.py)
    from annzarro.server import client_gone
    client_gone.install(app)
    # whoever came by a share link reaches the marked addresses only: before any hook that says something of a path (access.py)
    from annzarro.server import access
    app.before_request(access.close_to_guests)
    app.before_request(confinement.resolve_relative_dataset_paths)
    app.before_request(confinement.enforce)
    # who may read which dataset: right after confinement, so it sees the final path (access.py)
    from annzarro.server import access
    access.install(app)
    app.before_request(require_dataset_segment)
    # forged requests: the token, Origin and Sec-Fetch-Site on every unsafe route (csrf.py)
    from annzarro.server import csrf
    csrf.install(app)

    # Initialize zarr reader with cache settings from config
    from annzarro.core import configure_zarr_reader, configure_h5ad_reader
    configure_zarr_reader(app.config)
    logger.info(f"Zarr reader configured with: cache_memory_mb={app.config.get('cache_memory_mb')}, "
               f"cache_enabled={app.config.get('cache_enabled')}, "
               f"cache_dataset_limit={app.config.get('cache_dataset_limit')}")

    # A server that starts cannot know what changed on disk while none ran:
    # every dataset starts a new generation (core/freshness.py), so a
    # browser's cached replies are revalidated against the stores as they
    # are now. The generations outlive the process, and a chunk write made
    # while the server was down kept its old ETags through a restart.
    from annzarro.core import freshness
    freshness.bump(None, reason="server_start")

    # Initialize h5ad reader with cache settings from config
    configure_h5ad_reader(app.config)
    logger.info(f"H5AD reader configured with: cache_memory_mb={app.config.get('cache_memory_mb')}, "
               f"cache_enabled={app.config.get('cache_enabled')}, "
               f"cache_dataset_limit={app.config.get('cache_dataset_limit')}")
    
    # Decide whether this server may open remote (s3/gs/http) datasets. This
    # must see the final auth/host/proxy settings, so it runs after config.
    from annzarro.core.remote import configure_remote_policy
    configure_remote_policy(app.config)

    # Set up authentication if enabled
    if app.config.get("auth_enabled", False):
        # Import after app is created to avoid circular imports
        from annzarro.server.auth import AuthManager, resolve_user_file
        from annzarro.server.secret_key import resolve_secret_key
        
        # Create auth manager with proper path handling
        user_file = app.config.get("user_file", "users.json")
        
        # Sign login cookies with a key nobody else has: the configured one
        # unless it is a shipped placeholder, else one generated and kept
        # beside the users file (see secret_key.py)
        app.secret_key = resolve_secret_key(app.config.get("secret_key"),
                                            resolve_user_file(user_file))

        auth_manager = AuthManager(user_file=user_file)
        
        # Store auth manager in app for access in routes
        app.auth_manager = auth_manager
        auth_manager.agent_config = app.config
        app.config["AUTH_MANAGER"] = auth_manager    # not a setting; agent/tokens.py reads it without a request
    
    # Set up routes
    register_routes(app)

    # COOP/COEP, so the browser can measure the page's memory (isolation.py)
    from .isolation import install_isolation
    install_isolation(app)

    # last, so its hook sees a reply before the others rewrite it
    from annzarro.server import health
    health.install(app)

    # outermost layer: times every request for /metrics and the JSON access line (telemetry.py)
    from annzarro.server import telemetry
    telemetry.install(app)

    # a file is read as the type it was sent as: a name or text in a dataset or link that looks like a script
    # cannot be taken for one
    @app.after_request
    def _no_sniff(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        return response

    # every reply names the build that made it, so an open page can tell that the server was updated
    # (static/js/utils/build-watch.js). A file served under the current token is the exception: it is
    # immutable and shared, and is not an answer about the server.
    @app.after_request
    def _name_the_build(response):
        if request.endpoint == "static" and response.status_code in (200, 206, 304):
            return response
        response.headers.setdefault("X-AnnZarro-Build", static_versions.build_id())
        return response

    # The desktop app names its server with a per-launch token and only
    # trusts the answer that carries it: two launches that pick the same free
    # port at once must not take each other's server for their own.
    instance_id = os.environ.get("ANNZARRO_INSTANCE_ID")
    if instance_id:
        @app.after_request
        def _tag_instance(response):
            response.headers["X-AnnZarro-Instance"] = instance_id
            return response

    # the description index is built in the background once the server is up, and kept fresh (text_index.py)
    from annzarro.server import text_index
    text_index.start_keeper(app)

    return app

def _exposure_where(config: Dict[str, Any]) -> str:
    """How we know the server is shared, for the warning text."""
    if config.get("hosted") is not None:
        return "server.hosted is set"
    return f"listening on {config.get('host')}"


def warn_about_exposure(config: Dict[str, Any]) -> None:
    """Say loudly, at startup, when the server is reachable by people it can't tell apart.

    Listening beyond localhost with login disabled looks fine from the
    outside and is not: anyone who can reach the port can edit or delete
    every shared panel set. It is logged at WARNING inside a banner, because
    an INFO line in a scrolling log is exactly how a deployment ran
    unprotected unnoticed. (A placeholder ``secret_key`` is no longer a
    risk to warn about: it is never used, see ``secret_key.py``.)
    """
    from .permissions import is_exposed

    problems = []
    if is_exposed(config):
        problems.append(
            f"Serving as a shared server ({_exposure_where(config)}) with login "
            "DISABLED. Anyone who can "
            "reach this port can open every dataset under the data directory "
            "and edit or delete every shared panel set. Remove --auth-disabled / "
            "ANNZARRO_AUTH_DISABLED and add users with `annzarro user add`, or "
            "bind to 127.0.0.1."
        )
    if not problems:
        return
    bar = "!" * 78
    logger.warning(bar)
    for problem in problems:
        logger.warning("SECURITY: %s", problem)
    logger.warning(bar)


def configure_app(app: Flask, config: Dict[str, Any]) -> None:
    """
    Configure the Flask app with the given config.
    
    Args:
        app: Flask application instance
        config: Configuration dictionary
    """
    # No request body is larger than this (werkzeug answers 413 before reading
    # it: panel sets are the only uploads, and were accepted at any size)
    limit_mb = config.get("max_request_mb", 16)
    app.config["MAX_CONTENT_LENGTH"] = int(float(limit_mb) * 2 ** 20) if limit_mb else None

    def _too_large():
        return jsonify({
            "error": f"The request is larger than {hw('thisActor')} accepts ({limit_mb:g} MB{webonly(', server.max_request_mb')}).",
            "reason": "request_too_large",
            "limit_mb": float(limit_mb),
        }), 413

    # By the length the client declares, before any route runs. A body with no
    # length (chunked) cannot be judged up front, and werkzeug's own cut-off at
    # the limit hands the route a truncated body, which fails there as a 400 or
    # a 500 and never says why. So it is read here, up to the limit and one byte
    # more: past the limit it is a 413, else it is given back to the route
    # whole, with the length it turned out to have.
    @app.before_request
    def _refuse_oversized_body():
        cap = app.config.get("MAX_CONTENT_LENGTH")
        if not cap:
            return None
        if request.content_length is not None:
            return _too_large() if request.content_length > cap else None
        if request.method in ("POST", "PUT", "PATCH") and \
                "chunked" in (request.headers.get("Transfer-Encoding") or "").lower():
            stream = request.environ.get("wsgi.input")
            data = stream.read(cap + 1) if stream is not None else b""
            if len(data) > cap:
                return _too_large()
            request.environ["wsgi.input"] = io.BytesIO(data)
            request.environ["CONTENT_LENGTH"] = str(len(data))
            request.environ["wsgi.input_terminated"] = True
        return None

    app.register_error_handler(RequestEntityTooLarge, lambda exc: _too_large())
    from annzarro.server import request_body
    request_body.register(app)

    # A lock on the users file or the admin state that stays taken (a hung
    # process, a slow disk) must not hold every thread: wait lock_timeout_s,
    # then answer 503 and let the client retry
    from annzarro.server import atomic_store
    atomic_store.set_default_lock_timeout(config.get("lock_timeout_s", 10))

    # Saving panel sets into datasets: a setting that cannot work (admins without login) stops the start; the old undo
    # records of cleared "open for writing" marks are dropped
    from annzarro.server import dataset_sets_policy
    problem = dataset_sets_policy.check_config(config)
    if problem:
        raise ValueError(problem)
    from annzarro.server import refresh_policy
    problem = refresh_policy.check_config(config)
    if problem:
        raise ValueError(problem)
    try:
        from annzarro.core import h5ad_write_flag
        h5ad_write_flag.prune_undo_records()
    except Exception as exc:
        logger.debug("Old write-flag undo records not pruned: %s", exc)

    def _busy(exc):
        logger.error("Request refused, a lock stayed taken: %s", exc)
        response = jsonify({"error": f"{hw('Actor')} is busy. Try again in a moment.", "reason": "busy"})
        response.status_code = 503
        response.headers["Retry-After"] = "2"
        return response

    app.register_error_handler(atomic_store.LockTimeout, _busy)
    from annzarro.server.share_rights import HoldOwed
    app.register_error_handler(HoldOwed, lambda exc: (jsonify({"error": str(exc), "reason": "hold_owed"}), 503))

    # Cross-origin API access only when configured. Never with credentials:
    # the login cookie must not authorize requests from other sites.
    if config.get("cors_enabled", False):
        CORS(app, resources={r"/api/*": {"origins": config.get("cors_origins", "*")}},
             supports_credentials=False)
    
    # Agents that sign what they send over the page's own port: inside the two below, so that a signed path has no mount point in it
    from annzarro.server.policy import agents as agent_switch
    if agent_switch.enabled(config):
        from annzarro.server.agent.signed_way import SignedWay
        from annzarro.server.agent.switch import Gate
        app.wsgi_app = Gate(app, SignedWay(app, app.wsgi_app))

    # A fixed mount point (server.url_prefix), e.g. /explore behind nginx
    inside = app.wsgi_app
    prefix = normalize_url_prefix(config.get("url_prefix"))
    if prefix:
        app.wsgi_app = PrefixMiddleware(app.wsgi_app, prefix)

    # Enable proxy fix if needed. A trusted proxy may also say where it mounts
    # the app with X-Forwarded-Prefix (and strip that prefix from the path);
    # a configured url_prefix, applied inside, takes precedence.
    if config.get("proxy_count", 0) > 0:
        app.wsgi_app = ProxyFix(
            app.wsgi_app,
            x_for=config.get("proxy_count", 0),
            x_proto=config.get("proxy_count", 0),
            x_host=config.get("proxy_count", 0),
            x_prefix=config.get("proxy_count", 0)
        )
        app.wsgi_app = _PlainForwarded(app.wsgi_app)

    # Neither is for a request that came to the entrance for agents: no proxy is in front of it and it has no mount point
    if app.wsgi_app is not inside:
        from annzarro.server.listeners import on_entrance
        page_side = app.wsgi_app
        app.wsgi_app = lambda environ, start_response: (inside if on_entrance(environ) else page_side)(environ, start_response)

#: Folders of the state directory that only AnnZarro writes; closing one closes what an earlier install left in it
_STATE_FOLDERS = ("logs", "auth", "cache", "panel-sets", "fingerprints", "freshness", "dataset-locks",
                  "dataset-writes", "write-flag-undo", "agent-proposals", "agent-guides", "agent-renders", "agent-identity", "agents", "run", "figures", "hand-off")
_CACHE_FOLDERS = ("moments", "name_repeats", "text-index", "export", "listing-probes")


def _close_old_files(config: Dict[str, Any], log_file: str) -> None:
    """Make the log's folder (0700) and close (0700, 0600) what earlier starts left open to others: AnnZarro's own
    folders in the state and cache directories, the log and its rotated copies (``<log>.1``, ``<log>.2.gz``). The state
    directory, and a folder named by ``server.log_file``, ``server.cache_dir`` or ``server.panel_sets_dir`` itself,
    keep their mode: they may be ``/var/log``, the home directory or a folder a group shares."""
    from annzarro.utils import paths
    state = str(config.get("state_dir") or paths.user_state_dir())
    cache = str(config.get("cache_dir") or paths.cache_dir())
    private_files.makedirs(os.path.dirname(os.path.abspath(log_file)))
    for folder in [os.path.join(state, name) for name in _STATE_FOLDERS] + \
                  [os.path.join(cache, name) for name in _CACHE_FOLDERS]:
        private_files.tighten(os.path.expanduser(folder))
    for path in [log_file, *glob.glob(glob.escape(log_file) + ".*")]:
        private_files.tighten(path)


def setup_logging(config: Dict[str, Any]) -> None:
    """
    Set up logging configuration.
    
    Args:
        config: Configuration dictionary
    """
    from annzarro.utils.paths import default_log_file
    log_file = str(config.get("log_file") or default_log_file())
    log_level_str = config.get("log_level", "INFO")
    
    # Convert string log level to numeric value
    log_level = getattr(logging, log_level_str.upper(), logging.INFO)
    
    # The log holds URLs and user names: 0600 in a 0700 folder, whatever the umask
    _close_old_files(config, log_file)
    
    # Reset the root logger to avoid duplicate handlers
    root_logger = logging.getLogger("")
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
    
    # Create a formatter
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", 
                                 datefmt="%Y-%m-%d %H:%M:%S")
    
    # File handler
    file_handler = private_files.PrivateFileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(log_level)
    file_handler.setFormatter(formatter)
    
    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(log_level)
    console_handler.setFormatter(formatter)
    # JSON lines on stderr for a log shipper; the file keeps the text format
    from annzarro.server import jsonlog
    if jsonlog.normalise_format(config.get("log_format")) == "json":
        console_handler.setFormatter(jsonlog.JsonFormatter())
        console_handler.addFilter(jsonlog.RequestContextFilter())
    
    # Configure root logger
    root_logger.setLevel(log_level)
    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)
    
    # Reduce verbosity of Flask and Werkzeug loggers
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    logging.getLogger("flask").setLevel(logging.WARNING)

def register_routes(app: Flask) -> None:
    """
    Register all routes with the Flask app.
    
    Args:
        app: Flask application instance
    """
    # Import route modules here to avoid circular imports
    from annzarro.server.routes import (
        register_core_routes,
        register_data_routes,
        register_zarr_routes, 
        register_static_routes
    )
    from annzarro.server.policy import install as install_policy
    
    # API version
    api_version = "v1"
    
    # Register routes from each module
    register_core_routes(app, api_version)
    register_data_routes(app, api_version)
    register_zarr_routes(app, api_version)
    register_static_routes(app, api_version)

    # /admin and /api/v1/admin/*: before the auth wrapper loop below, so they
    # get it too; every one of them also guards itself (admin/guard.py)
    from annzarro.server.admin import register_admin_routes
    register_admin_routes(app)
    install_policy(app, api_version)
    from annzarro.server.admin.settings import wire_sources
    wire_sources(app)
    # the cost limits and the admin's live server limits, resolved once per request (server/limits.py)
    from annzarro.server import limits as server_limits
    server_limits.install(app)
    # with the admin's overlay readable: a hosted server that publishes no imprint and no privacy notice
    from annzarro.server.site import warn_if_unpublished
    warn_if_unpublished(app)
    
    # Register authentication routes if auth is enabled
    if app.config.get("auth_enabled", False):
        register_auth_routes(app, api_version)
        from annzarro.server import share_routes
        share_routes.add_to(app, api_version)
    from annzarro.server.share_routes import at_start
    at_start(app)
    
    # the agent interface, only when switched on (policy/agents.py); after the login wrapper above, which must not wrap it:
    # its routes authenticate themselves (agent/guard.py)
    from annzarro.server.policy import agents as agent_switch
    for warning in agent_switch.unknown_keys(app.config):     # here the server's log file is attached
        logger.warning(warning)
    if agent_switch.enabled(app.config):
        from annzarro.server import agent
        agent.register(app, app.config)
    from annzarro.server import agent_text
    agent_text.add_to(app)          # on or off: it says which

    logger.info(f"Registered all routes for API version {api_version}")
    
def register_auth_routes(app: Flask, api_version: str) -> None:
    """
    Register authentication routes with the Flask app.
    
    Args:
        app: Flask application instance
        api_version: API version string
    """
    from annzarro.server import access, csrf, share_links
    from annzarro.server.account import register_account_routes

    # before the wrapper loop at the end, which puts require_auth on them
    register_account_routes(app)

    def render_login(**extra):
        from annzarro.server.policy import csp
        # a fresh double-submit token with every rendering of the form (csrf.py)
        nonce = csrf.new_login_token()
        page = render_template(
            "login.html",
            app_name=app.config.get("app_name", "AnnZarro"),
            project_description=app.config.get("project_description", ""),
            contact_info=app.config.get("contact_info", {}),
            login_csrf=csrf.login_field(nonce),
            **extra
        )
        # nobody is signed in: no external host at all (the CSP also makes it no-store and Vary: Cookie)
        response = csp.apply(app.make_response(page), None, external=False)
        return csrf.set_login_cookie(response, nonce)

    @app.route("/login", methods=["GET"])
    @access.gate("public", guest=True)
    def login_page():
        """Login page"""
        return render_login(next_url=safe_next(request.args.get("next"), request.script_root),
                            fragment="")
    
    @app.route("/login", methods=["POST"])
    @access.gate("public", guest=True)
    @csrf.exempt
    def login():
        """Handle login POST request"""
        username = request.form.get("username")
        password = request.form.get("password")
        next_url = safe_next(request.form.get("next"), request.script_root)
        fragment = safe_fragment(request.form.get("fragment"))
        if not csrf.login_token_ok():
            # a form from another site, or one older than the cookie: no password is tried
            logger.warning("Refused a sign-in from %s: the form's token does not match the cookie "
                           "(Origin %r)", request.remote_addr, request.headers.get("Origin"))
            return render_login(next_url=next_url, fragment=fragment,
                                error="The sign-in page expired. Please try again."), 400
        
        # Validate credentials using auth manager
        from annzarro.server.auth import UnsupportedPasswordHash
        try:
            ok = app.auth_manager.authenticate(username, password, client_ip=request.remote_addr)
        except UnsupportedPasswordHash as exc:
            logger.error(f"Login of {username!r} impossible on this Python: {exc}")
            return render_login(next_url=next_url, fragment=fragment,
                                error="This server cannot check your password on its current "
                                      "Python installation. Please tell the administrator "
                                      "(the server log says why)."), 500
        if ok:
            # A fresh session: nothing from before login carries over
            session.clear()
            session["user_id"] = username
            session["is_admin"] = app.auth_manager.get_user(username).is_admin
            session["last_activity"] = session["login_at"] = time.time()
            from annzarro.server.admin.guard import start_admin_session
            start_admin_session()

            # Back to the page that asked for login, view included
            return share_links.forget(redirect(next_url + fragment))
        else:
            # Return login page with error, keeping where to go afterwards
            return render_login(
                next_url=next_url,
                fragment=fragment,
                error="Invalid username or password. Please try again."
            )
    
    @app.route("/logout", methods=["GET", "POST"])
    @access.gate("public", guest=True)
    def logout():
        """Sign out. POST only (csrf.enforce asks the token of a logged-in
        requester): a link or an image on another page must not do it. GET
        answers 405 with a one-button form."""
        if request.method == "GET":
            token = csrf.csrf_token() if is_logged_in() else ""
            response = make_response(render_template("logout.html", csrf_token=token), 405)
            response.headers["Allow"] = "POST"
            from annzarro.server.admin.guard import CSP
            response.headers["Content-Security-Policy"] = CSP
            response.headers["Cache-Control"] = "no-store"
            return response
        # Clear session
        session.clear()
        # Redirect to login page
        return redirect(request.script_root + "/login")
    
    # Apply the require_auth decorator to all appropriate routes
    for endpoint in [rule.endpoint for rule in app.url_map.iter_rules()]:
        if not endpoint.startswith(("login", "logout", "static", "site_")) and endpoint != "health":
            view_func = app.view_functions[endpoint]
            app.view_functions[endpoint] = require_auth(view_func)
    
    logger.info("Registered authentication routes")

def load_config_from_file(config_file: str) -> Dict[str, Any]:
    """
    Load configuration from a JSON file or dictionary.
    
    Args:
        config_file: Path to the configuration file or configuration dictionary
        
    Returns:
        Configuration dictionary
    """
    # Handle dictionary input
    if isinstance(config_file, dict):
        config_copy = dict(config_file)
        # Remove the marker if it exists
        if "__using_config_manager" in config_copy:
            del config_copy["__using_config_manager"]
        return config_copy
        
    # Load from file if it's a string path
    try:
        with open(config_file, 'r', encoding="utf-8") as f:
            # Determine file format by extension
            if config_file.endswith(('.yaml', '.yml')):
                import yaml
                config = yaml.safe_load(f)
            else:
                config = json.load(f)
        return config
    except Exception as e:
        logger.error(f"Error loading config file {config_file}: {e}")
        return {}
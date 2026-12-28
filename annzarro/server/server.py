"""
Unified Server module for Annzarro

This module provides a Flask-based web server for the Annzarro application.
It serves both the web UI static content and the API endpoints for data access
through a single unified server on one port.
"""

import collections
import contextlib
import json
import logging
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Dict, Any, List, Optional

from flask import Flask, current_app

from .core import create_app, DEFAULT_CONFIG, load_config_from_file
from annzarro.utils.paths import default_data_dir
from annzarro.utils import private_files
from annzarro.utils.site_certificates import who_checks

__all__ = [
    "run_server",
]


# Set up logging
logger = logging.getLogger(__name__)

# Global app instance to maintain context
_app_instance = None

def open_in_browser(app, config, protocol, port, wait=1.5):
    """Open the page in the user's browser once the server is up. With agents on and login off the page opens unlocked, with a one-time key,
    and that key is never an argument of any program (``ps`` shows every argument to every user of the machine): the browser is given a
    file in the run directory (0600) that sends it on to the address with the key in its fragment. The log names the plain address."""
    import time
    import webbrowser
    time.sleep(wait)
    from annzarro.server.core import normalize_url_prefix
    prefix = normalize_url_prefix(config.get("url_prefix"))
    from annzarro.server import listeners
    declared = app.config.get(listeners.KEY)
    # an address this server holds, where it said which: 127.0.0.1 can be another program's (3h item 3)
    host = (listeners.literal_for(declared) or declared["addresses"][0]) if declared else "127.0.0.1"
    owner = None
    if app.extensions.get("annzarro_agent") is not None and not app.config.get("auth_enabled", False):
        from annzarro.server.agent import owner
        host = owner.run_host(app.config) or host            # the key goes nowhere else
    url = f"{protocol}://{f'[{host}]' if ':' in host else host}:{port}{prefix}/"
    shown, target, page = url, url, None
    if owner is not None:
        page = owner.unlock_file(app.config, url)
        if page is not None:
            target = page.resolve().as_uri()
        print(owner.UNLOCK_OFF if owner.unlock_off(app.config) else owner.LOCKED_SENTENCE)        # said whenever the browser is asked to open: a confined browser may not read the run directory
    logger.info("Opening browser to %s", shown)
    try:
        if not webbrowser.open(target):
            logger.warning("Failed to open browser automatically")
            if page is not None:
                owner.discard_open_file(app.config, page)
    except Exception as e:
        logger.warning("Error opening browser: %s", type(e).__name__)
        if page is not None:
            owner.discard_open_file(app.config, page)


DETACH_WAIT_S = 120      # chosen: a first start can be slow (compiling, a virus scanner)


def _end(proc):
    proc.terminate()
    try:
        proc.wait(5)
    except Exception:
        proc.kill()


def _answers(address, port) -> bool:
    """Whether a listening server gives any HTTP answer, with or without TLS."""
    import http.client
    import ssl
    address = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(address, address)
    for connection in (http.client.HTTPConnection(address, port, timeout=2),
                       http.client.HTTPSConnection(address, port, timeout=2, context=ssl._create_unverified_context())):
        with contextlib.suppress(OSError, http.client.HTTPException), contextlib.closing(connection):
            connection.request("HEAD", "/api/v1/config")
            connection.getresponse()
            return True
    return False


def _wait_until_it_listens(proc, port, limit=None):
    """None once the started process, or a child of it, listens on ``port`` itself and answers there; else why not, in words. That something
    answers there says nothing alone: it can be another server. Nor does listening: with agents on that comes before the app is made."""
    import psutil
    last = collections.deque(maxlen=15)
    reader = threading.Thread(target=lambda: last.extend(line.decode("utf-8", "replace").rstrip() for line in proc.stdout), daemon=True)
    reader.start()                                          # a full pipe would stop the server
    end = time.monotonic() + (DETACH_WAIT_S if limit is None else limit)
    looked = listens = False
    while proc.poll() is None and time.monotonic() < end:
        with contextlib.suppress(psutil.Error):
            own = psutil.Process(proc.pid)
            for one in [own, *own.children(recursive=True)]:                    # Windows: a venv's python starts another
                sockets = getattr(one, "net_connections", None) or one.connections           # its name before psutil 6
                own_port = next((c.laddr for c in sockets(kind="tcp") if c.status == psutil.CONN_LISTEN and c.laddr.port == int(port)), None)
                if own_port:
                    listens = True
                    if _answers(own_port.ip, own_port.port):
                        return None
            looked = True
        time.sleep(0.2)
    if proc.poll() is None:
        if listens or not looked:
            logger.warning("It listens on port %s and has not answered yet." if listens else "Whether it listens on port %s cannot be seen here.", port)
            return None
        _end(proc)
        return f"nothing of it listened on port {port} in time, so it was ended.\n" + "\n".join(last)
    reader.join(2)
    return f"it ended with exit code {proc.returncode}.\n" + "\n".join(last)


def _start_detached(cmd, port) -> bool:
    """Start the server that stays when this command has ended, and note its number for `annzarro stop`. An interrupt (Ctrl+C) at any moment of it ends
    the server that was started, for nobody would know of it."""
    kept, was = [], signal.getsignal(signal.SIGINT)
    # while it is being started there is no `proc` to end yet, so an interrupt is kept until there is
    keeps = callable(was) and threading.current_thread() is threading.main_thread()
    if keeps:
        signal.signal(signal.SIGINT, lambda *args: kept.append(args))
    proc = None
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        if keeps:
            signal.signal(signal.SIGINT, was)
        if kept:
            was(*kept[0])
        problem = _wait_until_it_listens(proc, port)
        if problem:
            logger.error(f"The server did not start: {problem}")
            return False
        logger.info(f"Server started in detached mode (PID: {proc.pid})")
        _note_pid(proc.pid)
        return True
    except BaseException:
        if proc is not None:
            _end(proc)
        raise
    finally:
        if keeps:
            signal.signal(signal.SIGINT, was)


def _note_pid(pid):
    """Store the number for `annzarro stop`, in the per-user state directory only: a file in the shared temp directory could be replaced by any user
    on the machine."""
    from annzarro.utils.paths import pid_file
    path = pid_file()
    try:
        private_files.makedirs(path.parent)
        with private_files.open_private(path, "w") as f:
            f.write(str(pid))
        logger.info(f"PID file written to {path}")
    except OSError as e:
        logger.error(f"Could not write the PID file {path} ({e}); stop the server with `kill {pid}`")


def run_server(
    config_file: Optional[str] = None,
    config: Optional[Dict[str, Any]] = None,
    debug: Optional[bool] = None,
    port: Optional[int] = None,
    host: Optional[str] = None,
    data_dir: Optional[str] = None,
    static_dir: Optional[str] = None,
    detach: bool = False,
    no_browser: bool = False,
    detach_args: Optional[List[str]] = None
) -> None:
    """
    Run the Annzarro server.
    
    Args:
        config_file: Path to configuration file or config dictionary (optional)
        config: Configuration dictionary (optional)
        debug: Enable debug mode (optional)
        port: Port to run the server on (optional)
        host: Host to bind to (optional)
        data_dir: Directory to use for data storage (optional)
        static_dir: Directory containing static files (optional)
        detach: Run server in detached mode (optional)
        no_browser: Don't open a browser automatically (optional)
        detach_args: Extra CLI arguments (e.g. --config) for the detached child
    """
    global _app_instance
    
    # Get configuration from config_file (which can be a dict from config_manager)
    final_config = load_config_from_file(config_file) if config_file else {}
    
    # Debug output to check what configuration we're receiving
    logger.info(f"Configuration host value: {final_config.get('host', 'NOT FOUND')}")
    
    # Update with provided config dictionary if any
    if config:
        final_config.update(config)
    
    # Override with function parameters if provided
    if host:
        final_config["host"] = host
    
    if port:
        final_config["port"] = port
    
    if debug is not None:
        final_config["debug"] = debug
    
    if data_dir:
        final_config["data_dir"] = data_dir
    
    if static_dir:
        final_config["static_dir"] = static_dir
    
    # With agent connections on and no sign-in the server holds both loopback addresses of its port, and says so to the app
    # (3h item 3). The sockets are bound before the app is made, which writes the run file.
    sockets = None
    from annzarro.server import listeners
    from annzarro.server.policy import agents as agent_switch
    with_agents = agent_switch.enabled(final_config)
    if with_agents and not detach:
        from annzarro.utils.process import exit_on_sigterm
        exit_on_sigterm()      # the run file and the owner tokens are removed by exit handlers: `kill` and `annzarro stop` must run them
    if with_agents and detach:
        final_config["_no_agent_run"] = True       # this process only starts the server; the child sets agents up
    elif with_agents and not final_config.get("auth_enabled", DEFAULT_CONFIG.get("auth_enabled", False)):
        sockets, final_config[listeners.KEY] = listeners.hold(final_config.get("host") or "127.0.0.1",
                                                               int(final_config.get("port") or 8000))
    if sockets is None:
        final_config.pop(listeners.KEY, None)
    # the entrance for agents is opened while the app is made and served below. Werkzeug's reloader (``app.run`` with debug) runs this
    # twice, and only the process it starts serves
    reloads = bool(final_config.get("debug")) and sockets is None
    final_config[listeners.SERVES_ENTRANCE] = with_agents and not detach and (not reloads or os.environ.get("WERKZEUG_RUN_MAIN") == "true")

    # Create and configure the Flask app
    app = create_app(final_config)
    _app_instance = app
    
    # Push application context to make it available globally
    # This allows imports and code executed at module level to access current_app
    ctx = app.app_context()
    ctx.push()
    
    # Ensure data directory exists
    data_dir = final_config.get("data_dir") or default_data_dir()
    os.makedirs(data_dir, exist_ok=True)
    
    # Log configuration with full details
    host = final_config.get("host", "127.0.0.1")
    port = final_config.get("port", 8000)
    debug = final_config.get("debug", False)
    
    logger.info(f"Starting Annzarro server on {host}:{port}")
    logger.info(f"Data directory: {data_dir}")
    logger.info("Certificates of web sites: %s", who_checks())
    logger.info(f"Static directory: {final_config.get('static_dir') or 'frontend static/'}")
    logger.info(f"Debug mode: {debug}")
    
    # Show the full server configuration section for debugging
    if "server" in final_config:
        logger.info("Server configuration details:")
        for key, value in final_config.items():
            if key.startswith("__"):
                continue
            logger.info(f"  - {key}: {value}")
    
    # Handle detached mode if requested
    if detach:
        
        # Create a new process for running the server
        logger.info("Starting server in detached mode")
        
        # Prepare command for detached process
        cmd = [
            sys.executable, "-m", "annzarro.cli", "start",
            "--host", host,
            "--port", str(port),
            "--data-dir", data_dir
        ] + list(detach_args or [])
        
        # server.debug reaches the child through the same configuration
        # (--config / --development in detach_args). Appending `--debug` here
        # was a parse error: it is a global option and cannot follow `start`.

        # Pass auth settings to detached process
        if "auth_enabled" in final_config:
            if not final_config.get("auth_enabled"):
                cmd.append("--auth-disabled")
                logger.info("Passing --auth-disabled flag to detached process")
            else:
                logger.info("Authentication is enabled for detached process")
            
        if with_agents:
            cmd.append("--agents")

        # Always use --no-browser for detached process
        # The detached process will handle opening its own browser
        if "--no-browser" not in cmd:
            cmd.append("--no-browser")
            logger.info("Using --no-browser flag for detached process")
        
        if not _start_detached(cmd, port):
            return False

    else:
        entrance = app.extensions.get("annzarro_agent_entrance")
        try:
            # Run the server in foreground
            ssl_context = None
            if final_config.get("https_enabled", False):
                # Check if cert and key files exist
                cert_file = final_config.get("cert_file")
                key_file = final_config.get("key_file")
                
                if cert_file and key_file and os.path.exists(cert_file) and os.path.exists(key_file):
                    ssl_context = (cert_file, key_file)
                    logger.info(f"HTTPS enabled with certificate: {cert_file} and key: {key_file}")
                else:
                    logger.warning("HTTPS is enabled but certificate or key file is missing or invalid.")
                    logger.warning(f"Certificate file: {cert_file}")
                    logger.warning(f"Key file: {key_file}")
                    logger.warning("Falling back to HTTP.")
            
            # Determine server parameters
            use_host = final_config.get("host", "127.0.0.1")
            use_port = final_config.get("port", 8000)
            if sockets is None:
                use_host = listeners.servable(use_host)     # "localhost" where there is no ::1
            if sockets is not None:
                use_port = final_config[listeners.KEY]["port"]
                if app.extensions.get("annzarro_agent") is not None:
                    from annzarro.server.admin import state_dir
                    sentence = listeners.note_port(state_dir(app.config, create=True), use_port)
                    if sentence:
                        logger.warning(sentence)
                        print(sentence)
            
            # Determine if we should try to open a browser and if we're in headless mode
            should_open_browser = not no_browser
            if os.environ.get('ANNZARRO_ELECTRON_APP', 'false') in ['true', '1']:
                logger.info("Should not open browser inside electron app")
                should_open_browser = False
            
            
            # Infer headless mode if environment variable not set
            is_headless = False
            if os.environ.get('ANNZARRO_HEADLESS') is not None:
                is_headless = True
                logger.debug("Headless mode detected via environment variable")
            else:
                # Try to infer if we're in a headless environment
                try:
                    # Check for common headless environment indicators
                    if 'SSH_CONNECTION' in os.environ or 'SSH_TTY' in os.environ:
                        logger.debug("Headless mode inferred via SSH environment")
                        is_headless = True
                    elif  not os.environ.get('DISPLAY') and not sys.platform.startswith('win') and not sys.platform.startswith('darwin'):
                        # No display on Linux usually means headless
                        logger.debug("Headless mode inferred via missing DISPLAY on Linux")
                        is_headless = True
                    elif 'CI' in os.environ or 'CONTINUOUS_INTEGRATION' in os.environ:
                        # CI environments are usually headless
                        logger.debug("Headless mode inferred via CI environment")
                        is_headless = True
                except Exception as e:
                    logger.debug(f"Error inferring headless mode: {e}")
                    is_headless = True
                
            # Don't open browser in headless mode
            if is_headless:
                should_open_browser = False
                logger.debug("Browser opening disabled due to headless environment")
            
            # Set local mode environment variable if we have a browser
            if should_open_browser:
                os.environ['ANNZARRO_LOCAL_MODE'] = '1'
                logger.info("Setting ANNZARRO_LOCAL_MODE=1 for frontend detection")
            
            # Try to open browser if requested and not in headless mode
            if should_open_browser:
                import threading
                import webbrowser
                import time
                
                def open_browser():
                    open_in_browser(app, final_config, "https" if ssl_context else "http", use_port)

                # Start browser in a separate thread to not block server startup
                threading.Thread(target=open_browser).start()
            
            from annzarro.server import idle_stop
            idle_clock = idle_stop.install(app, final_config.get("idle_stop_min"))
            if idle_clock is not None:
                idle_stop.watch(idle_clock, idle_stop.seconds(final_config.get("idle_stop_min")), idle_stop.stop_process)
            # the record `annzarro panel-sets open` looks for (utils/server_record.py); removed when the server ends
            from annzarro.utils import server_record
            from annzarro.utils.paths import user_state_dir
            if sockets is not None or not listeners.held_by_another(int(use_port), use_host):     # else this start fails; the record is that server's
                server_record.write(user_state_dir(), use_host, use_port, data_dir, sign_in=app.config.get("auth_enabled", False))
            _exit_with_parent_from_env()
            if entrance is not None:
                entrance.start(app)
                logger.info("%s", entrance.line())       # not print(): after `--detach` nobody holds the other end, and the write would fail
            if not final_config.get("debug", False) and ssl_context is None:
                _serve_with_waitress(app, use_host, use_port, app.config.get("MAX_CONTENT_LENGTH"),
                                     threads=final_config.get("threads"),
                                     detect_disconnect=bool(app.config.get("abandon_on_disconnect", True)), sockets=sockets)
            elif sockets is not None:
                if final_config.get("debug", False):
                    logger.warning("The reloader and debugger are off: agent connections are on with no sign-in.")
                _serve_with_werkzeug(app, sockets, ssl_context)
            else:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    from werkzeug.serving import BaseWSGIServer
                    BaseWSGIServer.server_bind = _bind_werkzeug_on_windows
                app.run(
                    host=use_host,
                    port=use_port,
                    debug=final_config.get("debug", False),
                    threaded=True,
                    ssl_context=ssl_context
                )
        finally:
            if entrance is not None:
                entrance.close()
            from annzarro.utils import server_record
            from annzarro.utils.paths import user_state_dir
            server_record.remove(user_state_dir(), only_pid=os.getpid())
            # Pop the context when server stops
            ctx.pop()
        
# Request threads. A plot makes several requests at once, and a full cell or gene
# name list holds its thread until the browser has read it (names_stream_max_concurrent
# caps those per worker), so this is well above waitress' default of 4.
WAITRESS_THREADS = 32
# Seconds a connection may sit idle before waitress closes it. Only idle time
# counts: a response still being sent (a read of a 1B-cell store can take a
# minute) is never cut by it.
WAITRESS_CHANNEL_TIMEOUT = 300


#: Largest piece of a reply body handed to waitress at once.
WAITRESS_SLICE_BYTES = 1 << 20


class _SliceLargeBodies:
    """WSGI middleware: hand a large reply body to waitress in pieces of WAITRESS_SLICE_BYTES.

    A reply built whole (a 95.6M-cell column is a 382 MB bytes object) reaches the server as one
    chunk. waitress copies a chunk into its output buffer before it sends it, which held the body
    twice and then wrote it to a temporary file: +0.8 GB at the server's peak when three such
    columns were requested at once. In pieces, waitress holds at most outbuf_high_watermark (16 MB)
    and makes the app wait for the client; the bytes, headers and Content-Length are unchanged.
    Werkzeug and gunicorn write the chunk straight to the socket and do not need this.
    """

    def __init__(self, app, size=None):
        self.app = app
        self.size = size or WAITRESS_SLICE_BYTES

    def __call__(self, environ, start_response):
        body = self.app(environ, start_response)
        if hasattr(body, "filelike"):   # wsgi.file_wrapper (send_file): waitress sends the file itself
            return body
        return _Sliced(body, self.size)


class _Sliced:
    def __init__(self, body, size):
        self._body, self._size = body, size

    def __iter__(self):
        size = self._size
        for chunk in self._body:
            if len(chunk) <= size:
                yield chunk
                continue
            view = memoryview(chunk)
            for at in range(0, len(chunk), size):
                yield view[at:at + size].tobytes()
            del view

    def close(self):
        close = getattr(self._body, "close", None)
        if close is not None:
            close()


def _bind_werkzeug_on_windows(server):
    """In place of ``BaseWSGIServer.server_bind``. The process the reloader starts inherits the socket and binds none."""
    from annzarro.server import listeners
    listeners.bind_on_windows(server.socket, server.server_address)
    server.server_address = server.socket.getsockname()
    server.server_name, server.server_port = server.server_address[:2]


def _serve_with_waitress(app, host, port, max_body_bytes=None, threads=None, detect_disconnect=True, sockets=None):
    """Serve with waitress, which keeps a browser's connections open (HTTP/1.1 keep-alive).

    Werkzeug's development server sends "Connection: close" on every response, so each of
    the many requests a plot makes opened a new TCP connection, and every closed one waits
    in TIME_WAIT for 30 s on macOS. A few servers loading plots side by side filled the
    machine's ephemeral ports. Werkzeug still serves --debug (its reloader) and TLS.

    X-Forwarded-* and the mount point (server.url_prefix) are handled by the app's own
    WSGI middleware (core.py: ProxyFix, as many hops as ``proxy_count``). waitress would take
    the headers away before that, and nobody would know that there were any, so it is told to
    leave them; without a trusted proxy ProxyFix believes none of them. waitress logs the "Serving on http://host:port" line itself.

    ``threads`` is ``server.threads`` when the operator sets it (the same key sets
    gunicorn's threads per worker); unset, WAITRESS_THREADS.

    ``detect_disconnect`` (server.abandon_on_disconnect) serves with a request lookahead of 1:
    waitress reads the connection during a request, so it learns that the browser closed it and
    a data read can stop (client_gone.py). Off, waitress runs as before.
    """
    from waitress import serve
    # waitress reads a whole request body before the app sees it; the app refuses
    # a body over its limit with a JSON 413, so waitress' own limit sits above it.
    body_limit = max(int(max_body_bytes or 0) * 2, 1 << 30)
    if sockets is None and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        from annzarro.server import listeners
        sockets = [listeners._listen(*found) for found in listeners._resolve(host, port)]
    where = {"host": host, "port": port} if sockets is None else {"sockets": sockets}
    serve(_SliceLargeBodies(app), **where, threads=int(threads or WAITRESS_THREADS),
          channel_timeout=WAITRESS_CHANNEL_TIMEOUT, max_request_body_size=body_limit,
          clear_untrusted_proxy_headers=False,
          ident="AnnZarro", **({"channel_request_lookahead": 1} if detect_disconnect else {}))


def _serve_with_werkzeug(app, sockets, ssl_context=None):
    """TLS and ``--debug`` on sockets already held: one threaded werkzeug server on each."""
    import threading
    from werkzeug.serving import make_server
    servers = []
    for sock in sockets:
        address, port = sock.getsockname()[:2]
        servers.append(make_server(address, port, app, threaded=True, ssl_context=ssl_context, fd=sock.fileno()))
        logger.info("Serving on %s://%s", "https" if ssl_context else "http", f"[{address}]:{port}" if ":" in address else f"{address}:{port}")
    for extra in servers[1:]:
        threading.Thread(target=extra.serve_forever, daemon=True, name="listener").start()
    servers[0].serve_forever()


def _exit_with_parent_from_env():
    """With ANNZARRO_EXIT_WITH_PARENT=<pid>, exit once that process is gone.

    For test runs: a killed pytest cannot leave its servers behind. Off by default.
    """
    value = os.environ.get("ANNZARRO_EXIT_WITH_PARENT")
    if not value:
        return
    try:
        parent = int(value)
    except ValueError:
        logger.warning(f"Ignoring ANNZARRO_EXIT_WITH_PARENT={value!r}: not a process id")
        return
    import threading
    import time

    def watch():
        import psutil
        while True:
            time.sleep(1)
            if not psutil.pid_exists(parent):
                os._exit(0)

    threading.Thread(target=watch, daemon=True, name="exit-with-parent").start()


# Helper function to get the current app instance
def get_app_instance():
    """Get the current Flask application instance."""
    global _app_instance
    if _app_instance is None:
        raise RuntimeError(
            "No application instance available. "
            "Make sure run_server() has been called."
        )
    return _app_instance
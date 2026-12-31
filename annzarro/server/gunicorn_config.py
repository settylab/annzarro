"""
Gunicorn configuration for the AnnZarro production server.

Gunicorn reads EVERY module-level name in this file that matches one of its
settings (``bind``, ``workers``, ``certfile``, ... and ``config``). So the
AnnZarro configuration is kept under a private name: a module variable called
``config`` was taken as gunicorn's own ``--config`` setting and it refused to
start ("Error: Not a string").
"""

import json
import multiprocessing
import os
import signal

# Read the SAME merged configuration the app will run with (base/env YAML,
# then $ANNZARRO_CONFIG, then ANNZARRO_* variables), so the bind address and
# the app's own settings cannot disagree.
from annzarro.server import listeners
from annzarro.server.jsonlog import log_dict_config, normalise_format
from annzarro.server.listeners import with_loopbacks as _with_loopbacks
from annzarro.server.policy import agents as _agent_switch
from annzarro.server.wsgi import load_hosted_config
from annzarro.utils import server_record
from annzarro.utils.paths import user_state_dir



def _agents_without_sign_in(config):
    return _agent_switch.enabled(config) and not config.get('auth_enabled', True)


_config_file = os.environ.get('ANNZARRO_CONFIG', '(none: built-in configs only)')
_annzarro = load_hosted_config()

# Server socket. Default to loopback: put a TLS-terminating reverse proxy in
# front (see README, "Deploying on a Lab Server") rather than exposing gunicorn.
bind = f"{_annzarro.get('host', '127.0.0.1')}:{_annzarro.get('port', 8000)}"

# With agent connections on and no sign-in gunicorn also listens on both loopback addresses of the port (3h item 3;
# annzarro/server/listeners.py). ``when_ready`` below tells the workers what the arbiter really holds.
_taken = []
if _agents_without_sign_in(_annzarro):
    bind, _taken = _with_loopbacks(_annzarro.get('host', '127.0.0.1'), int(_annzarro.get('port', 8000)))

# Worker processes (server.workers). Every worker keeps its own dataset cache
# of up to cache_memory_mb, so the default is small rather than 2*CPUs+1,
# which on a 64-core node meant 129 caches.
workers = int(_annzarro.get('workers') or min(multiprocessing.cpu_count() * 2 + 1, 4))
# Threads per worker (server.threads). A sync worker serves one request at a
# time, so any slow request (a large read, a remote store) held a whole
# process; gthread lets the others through. The app is thread-safe: `annzarro
# start` serves it threaded too. (Refresh no longer sleeps in a request at
# all, issue #83.) A queued heavy computation holds its thread while it waits
# its turn, so 16 leave room for light requests beside a few of them.
worker_class = 'gthread'
threads = int(_annzarro.get('threads') or 16)
timeout = 60
keepalive = 5

# Memory creep and slow leaks are bounded by recycling each worker after this
# many requests (server.max_requests; 0 = never), staggered by up to
# max_requests_jitter so they do not all restart together. A recycled worker
# starts with empty caches, so the default is high.
max_requests = int(_annzarro.get('max_requests', 20000) or 0)
max_requests_jitter = int(_annzarro.get('max_requests_jitter', 2000) or 0)
# A request line and each header have size limits, so one request cannot be
# made of megabytes of header. The request line is not limited (0): the web
# client sends the cells or genes it asks for in the URL, 12 KB for 2,000
# genes, and old deep links carry whole views; gunicorn would cap any other
# value at 8190. The reverse proxy in front bounds the line.
limit_request_line = int(_annzarro.get('limit_request_line', 0))
limit_request_fields = int(_annzarro.get('limit_request_fields', 100))
limit_request_field_size = int(_annzarro.get('limit_request_field_size', 8190))

# gunicorn 26 opens a control socket (for `gunicornc`) at ./.gunicorn/gunicorn.ctl
# or the like. It is not used here, and a long working directory (AF_UNIX paths
# hold about 100 bytes) or a bind mount made every start log an ERROR. Gunicorn
# before 26 has no such setting and ignores this name: only names that match a
# setting are read from this file.
control_socket_disable = True

# Process naming
proc_name = 'annzarro'

# The account is the service manager's business (systemd ``User=``); naming a
# user here made gunicorn fail on any machine without ``www-data``.
# Gunicorn uses this umask for its own socket and worker files only. What the app writes takes the
# umask of the service (systemd ``UMask=``, 0022 by default), or a mode of its own (utils/private_files.py).
umask = 0o027
daemon = False

# Gunicorn's own logs go to stderr (the journal under systemd); the app logs
# to server.log_file as it does under `annzarro start`.
accesslog = '-'
errorlog = '-'
loglevel = str(_annzarro.get('log_level', 'info')).lower()
# server.log_format: json: gunicorn's own messages as JSON lines too, and no
# gunicorn access log; the app writes the access line itself, with the request
# id and the route group instead of the client address and the URL.
if normalise_format(_annzarro.get('log_format')) == 'json':
    accesslog = None
    logconfig_dict = log_dict_config(loglevel.upper())


# Server hooks
def on_starting(server):
    server.log.info(f"Starting AnnZarro on {bind} with {workers} workers "
                    f"(config file: {_config_file})")


# TLS directly in gunicorn (prefer a reverse proxy). Only set certfile/keyfile
# when both exist: gunicorn refuses to start on a missing one.
if _annzarro.get('https_enabled', False):
    _cert = _annzarro.get('cert_file')
    _key = _annzarro.get('key_file')
    if _cert and _key and os.path.exists(_cert) and os.path.exists(_key):
        certfile = _cert
        keyfile = _key
    else:
        print("WARNING: https_enabled is set but cert_file or key_file is missing "
              f"({_cert}, {_key}); serving plain HTTP.")

# Never reload in production; debug only makes the logs verbose.
reload = False
if _annzarro.get('debug', False):
    loglevel = 'debug'


def _opens_entrance():
    """Whether this start opens the entrance for agents (annzarro/server/agent/workers.py). A wrong setting is said there."""
    return _agent_switch.enabled(_annzarro) and bool(_agent_switch.setting(_annzarro, "agent.entrance"))


def when_ready(server):
    """The listeners are open and no worker is forked yet: say in the environment they inherit which addresses are held, and open the
    entrance for agents on the same ones."""
    names = [name for name in (listener.sock.getsockname() for listener in server.LISTENERS) if isinstance(name, tuple)]
    declared = listeners.declaration(names, _taken)
    if _agents_without_sign_in(_annzarro):
        os.environ[listeners.ENVIRONMENT] = json.dumps(declared)
    if _opens_entrance():
        from annzarro.server.agent import workers as agent_workers
        agent_workers.open_in_master({**_annzarro, **({listeners.KEY: declared} if names else {})}, server.log)
    if _agent_switch.enabled(_annzarro) and _annzarro.get('auth_enabled', False):
        # no run file with sign-in: this record is how `annzarro agent connect --local` knows why (utils/server_record.py)
        server_record.write(user_state_dir(), _annzarro.get('host', '127.0.0.1'), int(_annzarro.get('port', 8000)),
                            _annzarro.get('data_dir', ''), sign_in=True, name=server_record.SERVE_FILE)


def pre_fork(server, worker):
    """No stop is lost on its way into a new worker. Until gunicorn gives the worker handlers of its own nothing there hears one: Python
    forgets a signal that comes right after the fork, and the master's handlers, which the worker has at first, put it into a queue nobody
    reads. The worker served on, and the master waited its whole grace time. So the stops wait from here until they end the worker."""
    if not hasattr(server, "annzarro_mask"):
        os.register_at_fork(after_in_parent=lambda: _hear_again(server), after_in_child=lambda: _hear_again(server, new_worker=True))
    server.annzarro_mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT, signal.SIGQUIT})


def _hear_again(server, new_worker=False):
    """The signals as they were before :func:`pre_fork`. Python calls this after every fork of the master, one that failed too, and of its
    workers; it does nothing where ``pre_fork`` did nothing."""
    mask, server.annzarro_mask = server.annzarro_mask, None
    if mask is None:
        return
    if new_worker:
        for stop in (signal.SIGTERM, signal.SIGINT, signal.SIGQUIT):    # by default SIGQUIT leaves a core file
            signal.signal(stop, lambda *_: os._exit(0))                 # an exception would be lost here
    signal.pthread_sigmask(signal.SIG_SETMASK, mask)


def post_worker_init(worker):
    if _opens_entrance():
        from annzarro.server.agent import workers as agent_workers
        agent_workers.serve(worker)


def worker_int(worker):
    worker.annzarro_at_once = True          # SIGINT or SIGQUIT: gunicorn waits for no request then


def worker_exit(server, worker):
    if _opens_entrance():
        from annzarro.server.agent import workers as agent_workers
        agent_workers.finish(worker)


def on_exit(server):
    """A clean stop of the master removes what a start made for agents: with login off the run file and the owner tokens, and with agents on
    (either way) the kept views, and the counts."""
    server_record.remove(user_state_dir(), only_pid=server.pid, name=server_record.SERVE_FILE)
    try:
        from annzarro.server.policy import agents as agent_switch
        if agent_switch.enabled(_annzarro):
            from annzarro.server.agent import instance, owner
            if _annzarro.get("auth_enabled", False):
                owner.stop_views(_annzarro, pid=server.pid)      # login on: no run file, but the kept views and counts go too
            else:
                owner.stop_run(_annzarro, instance.instance_id(_annzarro), pid=server.pid)
    except Exception:
        pass

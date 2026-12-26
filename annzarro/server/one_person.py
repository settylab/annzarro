"""Whether AnnZarro can tell that one person alone reaches this server: the default of ``agent.values`` with sign-in. In doubt it cannot.

Each of these is a doubt: the server is shared (:func:`.permissions.is_shared`), ``server.proxy_count`` is above 0, ``agent.public_url`` is
set, there is any number of accounts but one, and a signed-in request once came through a proxy (:func:`notice`). That last one is kept as an
empty file in the state directory, so it holds in every worker and after a restart: a page can come through the proxy while its agent comes
directly, and both must get one answer. ``agent.values`` written in the configuration sets all of it aside.

What cannot be seen: people who share one account look like one person."""
from __future__ import annotations

import os
from urllib.parse import urlsplit

from flask import current_app, request

from annzarro.utils import private_files
from annzarro.utils.loopback import is_loopback

#: The empty file that says a signed-in request came through a proxy
MARK = "came-through-a-proxy"

#: State directories whose mark could not be written: this process knows it all the same
_unwritten = set()


def alone(config) -> bool:
    from .permissions import is_shared
    from .policy import agents
    if is_shared(config) or config.get("proxy_count") or agents.setting(config, "agent.public_url"):
        return False
    return _one_account(config.get("AUTH_MANAGER")) and not _came_through(config)


def _one_account(manager) -> bool:
    from . import atomic_store
    try:
        return manager is not None and len(manager.get_users()) == 1 and manager.is_current()
    except (OSError, atomic_store.LockTimeout):
        return False


def _came_through(config) -> bool:
    """Whether the mark is there, or could not be made."""
    from .agent.instance import state_dir
    folder = state_dir(config)
    return str(folder) in _unwritten or os.path.lexists(folder / MARK) or not os.access(folder, os.W_OK | os.X_OK)


def _through_a_proxy() -> bool:
    """Whether this request shows a proxy: by a header proxies add, by a ``Host`` that is not this computer (the server listens on nothing
    else), or, where the proxy rewrites that, by the page's own address in ``Origin`` or ``Referer``. A link on another site sends a
    foreign ``Referer`` too, so these two count only from AnnZarro's own page."""
    from . import csrf
    from . import transport
    from .host_rule import host_name
    if transport.proxy_headers() or not is_loopback(host_name(request.headers.get("Host")), names=True):
        return True
    named = [host_name(urlsplit(request.headers.get(name) or "").netloc) for name in ("Origin", "Referer")]
    return any(name and not is_loopback(name, names=True) for name in named) \
        and (request.headers.get("Sec-Fetch-Site") == "same-origin" or csrf.token_ok())


def notice() -> None:
    """``before_request``: keep the mark at the first signed-in request that shows a proxy. A stranger's request sets nothing."""
    from .core import is_logged_in
    config = current_app.config
    if not config.get("auth_enabled") or not _through_a_proxy() or _came_through(config) or not is_logged_in():
        return
    from .agent.instance import state_dir
    folder = state_dir(config)
    try:
        private_files.open_private(folder / MARK, "a").close()
    except OSError:
        _unwritten.add(str(folder))

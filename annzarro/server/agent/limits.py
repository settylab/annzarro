"""Rate limits of agent tool calls: a sliding minute per grant, in this process's memory (a restart or another worker starts a
fresh count, so with several workers the limit is per worker: the conservative direction for the agent, the permissive one for the
server, which is why every tool also has its own cost bound)."""
from __future__ import annotations

import threading
import time

PER_MINUTE = 6          # calls per agent and minute (amendment 1, limits)
STATS_COST = 3          # ``describe_dataset`` with ``stats`` reads columns: it spends this many calls
WINDOW_S = 60

clock = time.monotonic
_lock = threading.Lock()
_calls = {}
_address = {}


def take(key, cost=1):
    """Spend ``cost`` calls of ``key``'s minute; False (and nothing spent) when that would pass the limit."""
    now = clock()
    with _lock:
        calls = [(t, c) for t, c in _calls.get(key, []) if t > now - WINDOW_S]
        if sum(c for _, c in calls) + cost > PER_MINUTE:
            _calls[key] = calls
            return False
        calls.append((now, cost))
        _calls[key] = calls
        if len(_calls) > 2000:
            for stale in [k for k, v in _calls.items() if not v or v[-1][0] <= now - WINDOW_S]:
                del _calls[stale]
        return True


def take_address(key, limit):
    """One call of ``key`` (an address and a route) of ``limit`` a minute; False when the minute is spent. Per process, like :func:`take`."""
    now = clock()
    with _lock:
        calls = [t for t in _address.get(key, []) if t > now - WINDOW_S]
        if len(calls) >= limit:
            _address[key] = calls
            return False
        calls.append(now)
        _address[key] = calls
        if len(_address) > 2000:
            for stale in [k for k, v in _address.items() if not v or v[-1] <= now - WINDOW_S]:
                del _address[stale]
        return True


def reset():
    with _lock:
        _calls.clear()
        _address.clear()

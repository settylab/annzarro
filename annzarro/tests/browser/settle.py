"""Wait for a page of the app to come to rest, by counting what is still due instead of pausing for a long quiet spell.

Contract
    `count_due(page)` (or a context's `add_init_script(INFLIGHT + DUE)`) before the page's first goto, then
    `wait_state(page, state, ready)`: returns `state()` (a JS function, JSON-able) once no request or response body is in
    flight, no timer of up to TIMER_LIMIT_MS is pending, `ready(state)` holds and the state has not changed for QUIET_MS
    over three looks, with every tile and pop-over in the same place and no finite CSS animation or transition running
    (a smooth scroll to a new tile is neither a timer nor a change of the plot). It does not wait for a change to START:
    after an action that the page takes up in a later task that no counter sees, make `ready` name the change. A page just
    opened must have something in `ready` that only the loaded view satisfies.

What is counted: fetch and XHR, `Response` body reads, one-shot `setTimeout` of at most TIMER_LIMIT_MS (the app's debounces
and delayed redraws; clearTimeout and clearInterval take them off). The real functions are called with the same arguments
and their results returned; the app behaves as without it.

What is NOT counted, and why nothing a plot draws hangs on it:
- the timers of view-history.js (address bar, 400 ms) and session-manager.js (crash marker, 1000 ms), by the caller's own
  line: bookkeeping, set again by every edit;
- repeating timers (setInterval): autosave (10 s) and the two heartbeats (session-manager.js 5 s, window-slots.js 30 s);
- timers longer than TIMER_LIMIT_MS: the config-load and font fallbacks (10 s, 5 s), the draw-turn watchdog (180 s), the
  prefetch of the next part and of the dataset dialog (1.5 s), the name prewarm (5 s), notices and button labels that
  revert (2 s and more). One can change a control: the memory guard asks again after 3.5 s; a check of that must wait for
  the control itself. A retry that a server reply asks for (data-manager.js, 1 to 10 s) is not counted either: `ready`
  must then look at the panel's busy state;
- requestAnimationFrame, requestIdleCallback and promise chains: on an idle page they run within QUIET_MS, and a change
  they make restarts it. The one worker (hclust-worker.js) can take longer: `ready` must then look at the panel's state.
"""
import json

# every request in flight (fetch and XHR): a plot is not settled while it still loads
INFLIGHT = """(() => {
  if (window.__azInflight !== undefined) return;
  window.__azInflight = 0;
  const f = window.fetch;
  window.fetch = function (...a) { window.__azInflight++;
    return f.apply(this, a).finally(() => { window.__azInflight--; }); };
  const send = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function (...a) { window.__azInflight++;
    this.addEventListener('loadend', () => { window.__azInflight--; }, { once: true });
    return send.apply(this, a); };
})();"""

# What `wait_state` needs on top of INFLIGHT: the pending timers and the response bodies still being read (see above).
TIMER_LIMIT_MS = 1000
QUIET_MS = 150
DUE = """(() => {
  if (window.__azDue) return;
  const due = new Set();
  const set = window.setTimeout, clear = window.clearTimeout;
  const clearEvery = window.clearInterval;
  window.setTimeout = function (fn, ms, ...rest) {
    // the caller's own line only: a draw timer set somewhere below a set load is still counted
    if (typeof fn !== 'function' || (ms || 0) > %d
        || /\\/(view-history|session-manager)\\.js/.test(new Error().stack.split('\\n')[2] || '')) return set.call(window, fn, ms, ...rest);
    const id = set.call(window, function (...a) { due.delete(id); return fn.apply(this, a); }, ms, ...rest);
    due.add(id); return id;
  };
  window.clearTimeout = function (id) { due.delete(id); return clear.call(window, id); };
  window.clearInterval = function (id) { due.delete(id); return clearEvery.call(window, id); };    // clears a timeout too
  for (const name of ['json', 'text', 'arrayBuffer', 'blob']) {
    const read = Response.prototype[name];
    Response.prototype[name] = function (...a) { window.__azInflight++; return read.apply(this, a).finally(() => { window.__azInflight--; }); };
  }
  window.__azDue = () => due.size;
  addEventListener('mousedown', () => { window.__azPressed = performance.now(); }, true);
})();""" % TIMER_LIMIT_MS

# where the tiles and pop-overs stand (a scroll or a motion under way moves one of them), and whether an animation that
# will end is still running
PLACES = """[...document.querySelectorAll('.tile, [data-popover]')].map((e) => { const r = e.getBoundingClientRect();
    return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; }).join(';')"""
MOVING = """document.getAnimations().some((a) => a.playState === 'running' && a.effect.getComputedTiming().endTime !== Infinity)"""

# `state` (a JS function) once nothing loads or is due, `ready(state)`
# holds and the state has not changed for QUIET_MS over three looks. The page needs INFLIGHT + DUE.
STATE_AT_REST = """() => {
  const s = (%s)();
  const fp = JSON.stringify(s) + %s;
  const now = performance.now();
  const was = window.__azState;
  if (!was || was.fp !== fp || was.key !== %s || window.__azInflight > 0 || window.__azDue() > 0 || %s) {
    window.__azState = { key: %s, fp, since: now, looks: 0 }; return false; }
  was.looks++;
  return (%s)(s) && was.looks >= 2 && now - was.since >= %d && { s };
}"""


def wait_state(page, state, ready="(s) => true", timeout=60000):
    """`state()` of the page at rest (see STATE_AT_REST)."""
    page.evaluate("() => { delete window.__azState; }")
    key = json.dumps(ready)
    js = STATE_AT_REST % (state, PLACES, key, MOVING, key, ready, QUIET_MS)
    return page.wait_for_function(js, timeout=timeout, polling=50).json_value()["s"]


def count_due(page):
    """Give a page what `wait_state` and `quiet` need; before its first goto."""
    page.add_init_script(INFLIGHT + DUE)

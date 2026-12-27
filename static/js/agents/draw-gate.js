/**
 * The idle gate of the drawing lane (amendment 3, "Yielding"): a drawing starts when the page has had no input for 2 seconds and has no
 * load in flight, and the check is made again before every plot. Input during a plot does not interrupt it (a draw is one task); the lane
 * then waits for the next quiet moment. A request whose user pressed Draw waits for no quiet moment, and the drawing lane's gate lets input hold any
 * other for `longestMs` in all. The clock, the load count and the timers are passed in so the rule is tested without a browser.
 */
export const QUIET_MS = 2000; // export-unused-ok: the idle-gate test measures against it
/** What the drawing lane passes as `longestMs`: a hand that never leaves the mouse holds a drawing no longer than this. The guide says "half a minute". */
export const LONGEST_HELD_MS = 30000; // contract-value-ok: the longest wait for a quiet moment, not limits.levelRenewS
const INPUTS = ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchstart', 'input'];

/**
 * @param {object} env
 * @param {EventTarget} env.target - where input is heard (the page's window)
 * @param {() => number} env.loads - loads in flight on the page (utils/load-scope.js loadsInFlight)
 * @param {() => number} [env.now]
 * @param {(fn: Function, ms: number) => any} [env.setTimer]
 * @param {number} [env.longestMs] - how long input may hold one request, all its waits together; a load under way is waited for as long as it takes
 */
export function createIdleGate({ target, loads, now = Date.now, setTimer = (fn, ms) => globalThis.setTimeout(fn, ms), quietMs = QUIET_MS, longestMs = Infinity }) {
    let lastInput = now() - quietMs;
    const heard = () => { lastInput = now(); };
    for (const name of INPUTS) target.addEventListener(name, heard, { capture: true, passive: true });
    const released = new Set();      // request ids that wait for no quiet moment any more, to their end
    const held = new Map();          // request id -> how long input has held it, ms
    const idle = (id = null) => (released.has(id) || now() - lastInput >= quietMs) && loads() === 0;
    return {
        idle,
        /** The user pressed Draw: this request waits for no quiet moment (loads in flight, the memory guard, the time limit, Cancel and Pause are not waived). */
        release(id) { if (id) released.add(id); },
        /** The request is over; the next one waits again. */
        forget(id) { released.delete(id); held.delete(id); },
        /** Resolves when the page is idle; `stopped()` true ends the wait with false. `id` names the request a release may apply to. */
        async whenIdle(stopped = () => false, id = null) {
            while (!stopped()) {
                if (idle(id)) return true;
                const wait = released.has(id) ? 100 : Math.max(100, quietMs - (now() - lastInput));
                const from = now();
                const byInput = loads() === 0;
                await new Promise((resolve) => setTimer(resolve, Math.min(wait, 500)));
                if (byInput && id !== null) {
                    held.set(id, (held.get(id) || 0) + now() - from);
                    if (held.get(id) >= longestMs) released.add(id);
                }
            }
            return false;
        },
        close() { for (const name of INPUTS) target.removeEventListener(name, heard, { capture: true }); },
    };
}

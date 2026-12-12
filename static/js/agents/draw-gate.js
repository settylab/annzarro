/**
 * The idle gate of the drawing lane (amendment 3, "Yielding"): a drawing starts when the page has had no input for 2 seconds and has no
 * load in flight, and the check is made again before every plot. Input during a plot does not interrupt it (a draw is one task); the lane
 * then waits for the next quiet moment. The clock, the load count and the timers are passed in so the rule is tested without a browser.
 */
export const QUIET_MS = 2000; // export-unused-ok: the idle-gate test measures against it
const INPUTS = ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchstart', 'input'];

/**
 * @param {object} env
 * @param {EventTarget} env.target - where input is heard (the page's window)
 * @param {() => number} env.loads - loads in flight on the page (utils/load-scope.js loadsInFlight)
 * @param {() => number} [env.now]
 * @param {(fn: Function, ms: number) => any} [env.setTimer]
 */
export function createIdleGate({ target, loads, now = Date.now, setTimer = (fn, ms) => globalThis.setTimeout(fn, ms), quietMs = QUIET_MS }) {
    let lastInput = now() - quietMs;
    const heard = () => { lastInput = now(); };
    for (const name of INPUTS) target.addEventListener(name, heard, { capture: true, passive: true });
    const released = new Set();      // request ids whose user pressed Draw now: the two quiet seconds are waived for the rest of that request
    const idle = (id = null) => (released.has(id) || now() - lastInput >= quietMs) && loads() === 0;
    return {
        idle,
        /** Draw now: waives the quiet seconds for this request only (loads in flight, the memory guard, the time limit, Cancel and Pause are not waived). */
        release(id) { if (id) released.add(id); },
        /** The request is over; the next one waits again. */
        forget(id) { released.delete(id); },
        /** Resolves when the page is idle; `stopped()` true ends the wait with false. `id` names the request a release may apply to. */
        async whenIdle(stopped = () => false, id = null) {
            while (!stopped()) {
                if (idle(id)) return true;
                const wait = released.has(id) ? 100 : Math.max(100, quietMs - (now() - lastInput));
                await new Promise((resolve) => setTimer(resolve, Math.min(wait, 500)));
            }
            return false;
        },
        close() { for (const name of INPUTS) target.removeEventListener(name, heard, { capture: true }); },
    };
}

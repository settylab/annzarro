/** A time that runs only while the page is awake: a page that draws for ten seconds takes in no answer meanwhile, and may not say afterwards that none came. */
const TICK_MS = 250;        // chosen
const ASLEEP_MS = 500;      // chosen: a tick that comes as late as this waited for the page, not for its time
const TAKE_IN_MS = 300;     // contract-value-ok: chosen: what arrived while the page stood still is taken in first
const MOST_WAITS = 10;      // contract-value-ok: of a page that stands still again and again, in the page alone: then it is said all the same

/** `run` after `ms` awake; returns what takes it back. */
export function afterAwake(ms, run) {
    let left = ms, waits = 0, was = performance.now(), timer;
    const next = () => { timer = setTimeout(tick, Math.min(TICK_MS, left)); };
    function tick() {
        const now = performance.now(), gone = now - was, slept = gone > ASLEEP_MS;
        was = now;
        left -= Math.min(gone, TICK_MS);
        if (slept && left < TAKE_IN_MS && waits < MOST_WAITS) { waits += 1; left = TAKE_IN_MS; }
        if (left > 0) next(); else run();
    }
    next();
    return () => clearTimeout(timer);
}

/**
 * How long ago something was, in time awake: `begin()` as it is, `ms()` since then, which stops at `most`. What is drawn right after a standstill, before
 * any tick, asks it too: the standstill is left out as it is asked, and once more until the next tick, for a press that waited is taken in by then.
 */
export function sinceAwake(most) {
    let gone = most, waits = 0, was = 0, timer;
    const asleep = () => performance.now() - was > ASLEEP_MS && waits < MOST_WAITS;
    const now = () => (asleep() ? gone : gone + Math.min(performance.now() - was, TICK_MS));
    function tick() {
        const slept = asleep();
        gone = now();
        if (slept) waits += 1;
        was = performance.now();
        if (gone < most) timer = setTimeout(tick, TICK_MS);
    }
    return {
        begin() { clearTimeout(timer); gone = 0; waits = 0; was = performance.now(); timer = setTimeout(tick, TICK_MS); },
        ms: () => (gone < most ? now() : most),
    };
}

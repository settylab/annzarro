/**
 * Gesture-time level of detail of a large plot (plotly-explore-083.md section 8, B4): while a drag or a wheel moves the view of a plot
 * of millions of points, the GPU draws every k-th point of each trace so the plot keeps up, says so, and draws all of them again once
 * the gesture has settled. Pure: the stride, the points kept, the words and the clock; the page's side is
 * panels/plot-utilities/gesture-lod-host.js.
 */
import { compactCount } from './coverage.js';

/**
 * The stride of the preview: the smallest power of two, at least 2, that brings `n` points within `budget`, at most `max`; 0 (no preview)
 * when `n` is under `min` or `min` is 0 (an administrator's off switch). Fixed for the life of a drawing, from the point count only.
 * @param {number} n - the points drawn
 * @param {{min: number, budget: number, max: number}} limits
 * @returns {number}
 */
export function lodStride(n, { min, budget, max }) {
    if (!(min > 0) || !Number.isFinite(n) || n < min) return 0;
    let k = 2;
    while (k < max && n / k > budget) k *= 2;
    return k;
}

/**
 * The indices of a chunk of `length` points that the preview draws: 0, k, 2k, ... so every trace with a point keeps one.
 * @returns {Uint32Array}
 */
export function lodIndices(length, k) {
    const m = Math.ceil(length / k);
    const out = new Uint32Array(m);
    for (let i = 0; i < m; i++) out[i] = i * k;
    return out;
}

/** 2nd, 4th, 8th, 16th, 32nd, 64th. */
function ordinal(k) {
    const last = k % 10;
    const suffix = k % 100 >= 11 && k % 100 <= 13 ? 'th' : last === 1 ? 'st' : last === 2 ? 'nd' : last === 3 ? 'rd' : 'th';
    return `${k}${suffix}`;
}

/**
 * What the preview says, in the plot's own unit: the strip tag, its title, and the badge over the plot.
 * @param {number} k - the stride
 * @param {number} n - the points drawn
 * @param {string} unit - 'cell' (the plot's own word)
 * @returns {{tag: string, title: string, badge: string}}
 */
export function lodWords(k, n, unit) {
    const every = `every ${ordinal(k)} ${unit}`;
    return {
        tag: 'Preview while moving',
        title: `While you pan or zoom, ${every} is drawn so the plot keeps up. All ${compactCount(n)} ${unit}s are drawn again as soon as you stop.`,
        badge: `Preview: ${every}`
    };
}

/**
 * The state machine `ready -> preview -> ready`. `gesture()` (a drag or wheel event) starts a preview if none is on and restarts the
 * settle timer; the timer, or `settle(reason)`, ends it with one `onSettle`.
 * @param {{settleMs: number, later: (fn: Function, ms: number) => *, cancel: (handle: *) => void,
 *   onPreview: () => void, onSettle: (reason: string) => void}} options
 */
export function createLodClock({ settleMs, later, cancel, onPreview, onSettle }) {
    let state = 'ready';
    let timer = null;
    const clear = () => { if (timer !== null) { cancel(timer); timer = null; } };
    function settle(reason = 'idle') {
        if (state !== 'preview') return;
        clear();
        state = 'ready';
        onSettle(reason);
    }
    return {
        get state() { return state; },
        gesture() {
            clear();
            if (state === 'ready') {
                state = 'preview';
                onPreview();
            }
            timer = later(() => { timer = null; settle('idle'); }, settleMs);
        },
        settle
    };
}

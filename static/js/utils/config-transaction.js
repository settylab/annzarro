/**
 * A transaction of a plot panel's configuration (A5 V0, values-popover-sliders-082 section 2.6): a gesture that changes the
 * configuration many times (a slider being dragged) and is one undoable step.
 *
 *   const tx = transactions.begin('color maximum');
 *   tx.preview(next);   // the configuration becomes `next` and is drawn (coalesced: never two draws at once, the newest wins).
 *                       // No undo step, no session note, no source change: nothing outside the panel hears of it.
 *   tx.commit();        // one undo step whose `before` is the configuration at `begin`, then what the panel does for any change,
 *                       // minus the draw when the last preview already drew this configuration. No step when nothing changed.
 *   tx.cancel();        // the configuration of `begin` again, drawn; no step.
 *
 * REDRAW CADENCE (values-popover-sliders-082 section 2.5). While the median of the last three previews' draw times is at most `budgetMs`
 * (150) the plot follows the gesture (live). Above it the gesture is in `settle`: previews set the configuration and the plot is drawn
 * once the gesture has rested `settleMs` (120), and at the commit. A panel that has not drawn a preview yet starts live, or in settle when
 * `begin(label, { settle: true })` says so (3D); it is live once a draw has come in under the budget.
 *
 * One transaction is open at a time per panel: beginning another, or any change of the configuration from outside (a link, Back,
 * Undo, another edit: `transactions.cancel()`), cancels the open one first. Each preview's draw is timed (start to the draw settled and
 * painted); `drawMs()` is the median of the last three, which the slider's redraw cadence reads (live while it is at most 150 ms).
 *
 * Pure of the page: the panel gives the functions that read and write its configuration and draw it.
 */
import { coalesce } from './render-queue.js';

const LAST = 3;

const sameConfig = (a, b) => a === b || JSON.stringify(a) === JSON.stringify(b);

/**
 * @param {Object} o
 * @param {() => Object} o.get - the configuration now
 * @param {(config: Object) => void} o.set - make it the configuration (no draw, no notice)
 * @param {(next: Object, before: Object) => Object} [o.normalize] - what the panel makes of a configuration it is given
 *   (`before`: the configuration the transaction began with)
 * @param {(label: string, before: Object) => void} o.push - one undo step
 * @param {() => (Promise|void)} o.draw - draw the configuration now, without telling anyone; may return a promise of the picture
 * @param {(info: {drawn: boolean}) => void} o.finish - what a change does (the panel's `changed()`); `drawn`: the last preview drew it
 * @param {() => number} [o.now]
 * @param {Function} [o.after] - passed to `coalesce` as `afterRun` (a test gives its own)
 * @param {number} [o.budgetMs] @param {number} [o.settleMs]
 * @param {(fn: Function, ms: number) => any} [o.setTimer] @param {(handle: any) => void} [o.clearTimer] - for a test's clock
 */
export function createTransactions({ get, set, normalize = (next) => next, push, draw, finish, now = () => performance.now(), after,
    budgetMs = 150, settleMs = 120, setTimer = (fn, ms) => setTimeout(fn, ms), clearTimer = (h) => clearTimeout(h) }) {
    let open = null;
    let drawnConfig = null;
    const times = [];
    const drawOnce = async () => {
        const config = get();
        const t0 = now();
        await draw();
        times.push(now() - t0);
        if (times.length > LAST) times.shift();
        drawnConfig = config;
    };
    const request = coalesce(drawOnce, { delay: 0, ...(after ? { afterRun: after } : {}) });
    let timer = null;
    const stopTimer = () => { if (timer !== null) { clearTimer(timer); timer = null; } };
    const median = () => (times.length ? [...times].sort((a, b) => a - b)[Math.floor(times.length / 2)] : null);

    function begin(label, { settle = false } = {}) {
        cancel();
        const before = get();
        const tx = {
            label, before,
            /** 'live': the plot follows each preview; 'settle': it is drawn once the gesture rests. */
            mode: () => (times.length ? (median() <= budgetMs ? 'live' : 'settle') : settle ? 'settle' : 'live'),
            /** The configuration becomes `next` and is drawn. A preview of a closed transaction is ignored. */
            preview(next) {
                if (open !== tx) return false;
                set(normalize(next, before));
                stopTimer();
                if (tx.mode() === 'live') request();
                else timer = setTimer(() => { timer = null; request(); }, settleMs);
                return true;
            },
            /** One undo step, unless the configuration is what it was. @returns {boolean} whether a step was made */
            commit() {
                if (open !== tx) return false;
                open = null;
                stopTimer();
                const config = get();
                if (sameConfig(config, before)) {
                    set(before);
                    if (config !== before) draw();
                    return false;
                }
                push(label, before);
                finish({ drawn: drawnConfig === config && !request.pending() });
                return true;
            },
            /** The configuration of `begin` again, drawn, with no step. */
            cancel() {
                if (open !== tx) return false;
                open = null;
                stopTimer();
                const config = get();
                set(before);
                if (config !== before) draw();
                return true;
            }
        };
        open = tx;
        return tx;
    }

    /** Cancel the open transaction, if any (a change of the configuration came from outside). @returns {boolean} whether one was open */
    function cancel() {
        return open ? open.cancel() : false;
    }

    return {
        begin, cancel,
        active: () => open !== null,
        /** Resolves when every preview asked for has been drawn. */
        settled: () => request.flush(),
        /** The median of the last three previews' draw times, in ms; null before the first. */
        drawMs: median
    };
}

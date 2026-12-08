/**
 * Layout changes as view transitions: the browser morphs every panel from its old box to its new one on the compositor, and the
 * plots are fitted to their new size inside the change, so the end position is already drawn when the motion ends.
 *
 * `morph(change)` names every panel (`view-transition-name`, unique by id), runs `change` (synchronous: close, split) in the
 * transition's update callback, waits until the plots have been fitted to their new size (at most CAP_MS: a large plot goes on
 * drawing live) and lets the browser play. Where there is no `document.startViewTransition`, or the user asked for reduced
 * motion, `change` runs at once and the caller's own motion (utils/layout-motion.js) is what shows.
 *
 * Pointer events pass through the transition's pseudo-elements (static/css/view-motion.css), so a second click during it reaches
 * the page; a transition started while another runs skips the first, whose change has been made already.
 */
import * as LayoutMotion from './layout-motion.js';

/** A slow redraw (a large plot) does not hold the page longer than this (ms); the plot finishes drawing live. */
const CAP_MS = 400;
const NAME = (id) => `az-${id}`;

function reduced() {
    return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/** Whether `morph` makes a view transition here (the browser has them and the user did not ask for reduced motion). */
function supported() {
    return typeof document.startViewTransition === 'function' && !reduced();
}

/**
 * Resolves when `fit` has (the plots are fitted to their new size inside the change, so the end position is drawn when the motion
 * ends), or after CAP_MS. Not by waiting for the resize observers: the page does not render while the change is pending.
 */
function settled(fit) {
    return Promise.race([
        Promise.resolve().then(fit).catch(() => {}),
        new Promise((resolve) => setTimeout(resolve, CAP_MS))
    ]);
}

/**
 * Make a change to the layout as a view transition.
 * @param {function(): void} change - the whole change, synchronous
 * @param {?function(): Promise} [fit] - fits the plots to the new layout (their resize observers do not run while it is pending)
 * @returns {Promise<void>} resolves when the change has been made and the plots fitted (or the cap passed); never rejects
 */
export function morph(change, fit = null) {
    if (!supported()) {
        change();
        return Promise.resolve();
    }
    const tiles = [...document.querySelectorAll('.tile[data-tile-id]')];
    for (const tile of tiles) tile.style.viewTransitionName = NAME(tile.dataset.tileId);
    const clear = () => { for (const tile of document.querySelectorAll('.tile[data-tile-id]')) tile.style.viewTransitionName = ''; };
    let failure = null;
    const transition = document.startViewTransition(async () => {
        LayoutMotion.hold(true);
        try { change(); } catch (error) { failure = error; } finally { LayoutMotion.hold(false); }
        // panels that appear in the change are named too, so they fade in instead of the page cross-fading
        for (const tile of document.querySelectorAll('.tile[data-tile-id]')) {
            if (!tile.style.viewTransitionName) tile.style.viewTransitionName = NAME(tile.dataset.tileId);
        }
        await settled(fit);
    });
    // a skipped transition (another began) rejects these; the change was made either way
    transition.ready.catch(() => {});
    transition.finished.then(clear, clear);
    return transition.updateCallbackDone.then(() => { if (failure) throw failure; }, () => { if (failure) throw failure; });
}

/**
 * Layout changes as view transitions: the browser morphs every panel from its old box to its new one on the compositor, and the
 * plots are fitted to their new size inside the change, so the end position is already drawn when the motion ends.
 *
 * `morph(change)` names every panel (`view-transition-name`, unique by id), runs `change` (synchronous: close, split) in the
 * transition's update callback, waits until the plots have been fitted to their new size (at most CAP_MS: a large plot goes on
 * drawing live) and lets the browser play. Where there is no `document.startViewTransition`, the user asked for reduced
 * motion, or the page has the Agents interface, `change` runs at once and the caller's own motion (utils/layout-motion.js) is what shows.
 *
 * While a transition plays, a browser may give a press by mouse to the page's root and not to what lies under the pointer; a transition started while another runs skips the first, whose change has been made already.
 */
import * as LayoutMotion from './layout-motion.js';
import { Config } from '../config.js';
import { controlsElementOf } from './controls-visibility.js';

/** A slow redraw (a large plot) does not hold the page longer than this (ms); the plot finishes drawing live. */
const CAP_MS = 400;
const NAME = (id) => `az-${id}`;
const PARTS = (id) => ({ header: `azh-${id}`, controls: `azc-${id}`, plot: `azp-${id}` });

/**
 * Name the parts of a panel that morph on their own: its header and its controls strip (their text is cropped where the box
 * narrows, never stretched: static/css/view-motion.css) and its plot (a plot with Equal aspect keeps its proportions, `contain`;
 * another is stretched like a picture of it, `fill`). Returns the rules for the plots, as text.
 */
function nameParts(tile) {
    const id = tile.dataset.tileId;
    const names = PARTS(id);
    const header = tile.querySelector('.tile-header');
    if (header) header.style.viewTransitionName = names.header;
    const content = tile.querySelector('.tile-content');
    const controls = content && controlsElementOf(content);
    if (controls && controls.offsetParent !== null) controls.style.viewTransitionName = names.controls;
    const gd = tile.querySelector('.js-plotly-plot');
    if (!gd) return '';
    gd.style.viewTransitionName = names.plot;
    const equal = !!(gd._fullLayout && gd._fullLayout.yaxis && gd._fullLayout.yaxis.scaleanchor);
    return `::view-transition-old(${names.plot}), ::view-transition-new(${names.plot}) { width: 100%; height: 100%; object-fit: ${equal ? 'contain' : 'fill'}; }\n`;
}

/**
 * The choosers ("Add new panel" tiles) take part like panels: a closing one fades out while its neighbours ease into its room,
 * and one that appears fades in. Named by a counter, never twice.
 */
function nameChoosers() {
    for (const chooser of document.querySelectorAll('.tile-selector')) {
        // a counter, not the place in the page: a chooser that appears in the change must not take a name an old one holds
        if (!chooser.style.viewTransitionName) chooser.style.viewTransitionName = `azs-${(_chooserNames += 1)}`;
    }
}
let _chooserNames = 0;

function clearNames() {
    for (const el of document.querySelectorAll('[style*="view-transition-name"]')) el.style.viewTransitionName = '';
    const rules = document.getElementById('az-view-motion-rules');
    if (rules) rules.remove();
}

function reduced() {
    return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

const MODES = ['auto', 'view-transitions', 'basic'];
/** The address's `?layout_motion=` of this page load, for a quick comparison; it is not stored. */
const OVERRIDE = (() => {
    try { return new URLSearchParams(window.location.search).get('layout_motion'); } catch { return null; }
})();

/**
 * Which way a layout change moves: 'view-transitions' or 'basic'. Reduced motion is basic whatever else is chosen; `basic` is basic;
 * `auto` and `view-transitions` are view transitions where the browser has them (and basic where it has not). An unknown
 * value is `auto`. The address's override beats the server's setting. With the Agents interface it is basic whatever is chosen.
 * @param {{configured?: string, override?: ?string, hasApi: boolean, reducedMotion: boolean, agents?: boolean}} given
 * @returns {'view-transitions'|'basic'}
 */
// export-unused-ok: the Node test holds it
export function chooseMotion({ configured = 'auto', override = null, hasApi, reducedMotion, agents = false }) {
    const mode = MODES.includes(override) ? override : MODES.includes(configured) ? configured : 'auto';
    return !reducedMotion && !agents && hasApi && mode !== 'basic' ? 'view-transitions' : 'basic';
}

/** Whether `morph` makes a view transition here. */
function supported() {
    return chooseMotion({
        configured: Config.DEFAULTS.LAYOUT_MOTION, override: OVERRIDE,
        hasApi: typeof document.startViewTransition === 'function', reducedMotion: reduced(),
        agents: !!document.querySelector('script[src*="js/agents/boot.js"]')      // in the page from its start, and only where the server has agent connections on
    }) === 'view-transitions';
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

/** A plot with this many points or more is too slow to redraw inside a morph (large-plot mode always is). */
const HEAVY_POINTS = 500000;

/**
 * Whether redrawing this plot would hold the page past the cap: a large plot, or a drawn one with a very large trace. Cheap: a tag
 * and the length of the first array of each trace.
 * @param {HTMLElement} gd - a Plotly graph div
 */
function heavy(gd) {
    const tile = gd.closest('.tile');
    if (tile && tile.querySelector('.plot-status .ps-tag[data-tag="large"]')) return true;
    return (gd.data || []).some((trace) => ((trace.x || trace.y || []).length || 0) >= HEAVY_POINTS);
}

/**
 * Whether any plot on the page is heavy. A snapshot holds every canvas on the page, not only those of the
 * panels the change touches, so one large plot anywhere makes the change instant.
 */
export function heavyOnPage() {
    return [...document.querySelectorAll('.js-plotly-plot')].some(heavy);
}

/**
 * Make a change to the layout as a view transition.
 * @param {function(): void} change - the whole change, synchronous
 * @param {?function(): Promise} [fit] - fits the plots to the new layout (their resize observers do not run while it is pending)
 * @param {{instant?: function(): boolean}} [options] - instant: no motion for this change (a heavy plot is among the panels it changes):
 *   the change is made at once, each affected plot is redrawn once at its final size, and nothing is eased or snapshotted
 * @returns {Promise<void>} resolves when the change has been made and the plots fitted (or the cap passed); never rejects
 */
export function morph(change, fit = null, { instant = null } = {}) {
    if (instant && instant()) {
        LayoutMotion.hold(true);
        try { change(); } finally { LayoutMotion.hold(false); }
        return Promise.resolve();
    }
    if (!supported()) {
        change();
        return Promise.resolve();
    }
    let rules = '';
    for (const tile of document.querySelectorAll('.tile[data-tile-id]')) {
        tile.style.viewTransitionName = NAME(tile.dataset.tileId);
        rules += nameParts(tile);
    }
    nameChoosers();
    const style = document.createElement('style');
    style.id = 'az-view-motion-rules';
    style.textContent = rules;
    document.head.appendChild(style);
    const clear = clearNames;
    let failure = null;
    let made;
    LayoutMotion.expectChange(new Promise((resolve) => { made = resolve; }));
    const transition = document.startViewTransition(async () => {
        LayoutMotion.hold(true);
        try { change(); } catch (error) { failure = error; } finally { LayoutMotion.hold(false); made(); }
        // panels that appear in the change are named too, so they fade in instead of the page cross-fading
        for (const tile of document.querySelectorAll('.tile[data-tile-id]')) {
            if (!tile.style.viewTransitionName) tile.style.viewTransitionName = NAME(tile.dataset.tileId);
        }
        nameChoosers();
        await settled(fit);
    });
    // a skipped transition (another began) rejects these; the change was made either way
    transition.ready.catch(() => {});
    transition.updateCallbackDone.then(made, made);
    transition.finished.then(clear, clear);
    return transition.updateCallbackDone.then(() => { if (failure) throw failure; }, () => { if (failure) throw failure; });
}

/**
 * The question before a plot nobody tested is drawn (design-next/large-3d-083-amendment-1.md 2): what was tested, what this browser
 * has drawn or lost, the memory and time estimates, and what happens if the tab ends. Pure: main.js shows it and acts on the answer.
 */
import { LARGEST_TESTED_REAL_POINTS, LARGEST_TESTED_SYNTHETIC_3D_POINTS, LARGEST_TESTED_SYNTHETIC_POINTS, TESTED_MACHINE, DEFAULT_MODEL, emptyPageWhy } from './memory-guard.js';
import { shortCount, formatSeconds } from './subset-presets.js';

const fmt = (n) => Math.round(Number(n)).toLocaleString('en-US');
const day = (at) => new Date(Number(at) || Date.now()).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });

/** The last two lines of every try question (the growth question and the link card say them too): what the risk is and what a restore does. */
export function riskLines(autosave = true) {
    return ['The tab may stop responding, or the browser may close it with every panel.',
        autosave ? 'If it does, your next visit restores the panels and does not draw this plot until you choose.'
            : 'Autosave is off: if it does, the panels open now are lost.'];
}

/**
 * @param {Object} o
 * @param {number} o.n - the cells
 * @param {boolean} [o.threeD]
 * @param {boolean} [o.normal] - the question of a normal plot above the large-plot threshold (amendment 2): large mode is kept by default
 * @param {?{fits: boolean, hopeless?: boolean, why?: string}} [o.result] - the memory check of the plot as it would be drawn; null: none
 *   could be made (it threw, or `enforce` is off)
 * @param {?{seconds: number, extrapolated?: boolean}} [o.estimate] - the draw time
 * @param {Object} [o.record] - readTried's record
 * @param {number} [o.ceiling] - the line above which 3D is drawn only on request (three_d_max_points); 0: none
 * @param {number} [o.cap] - the translucency cap (LARGE_3D_TRANSLUCENT_MAX_POINTS); 0: none
 * @param {boolean} [o.autosave]
 * @param {number} [o.fit] - the largest size the guard lets through, for "Show N cells"
 * @param {'refusal'|'toggle'} [o.from] - opened from a refusal or from the 3D toggle of a 2D plot
 * @returns {{title: string, lines: string[], actions: Array<{key: string, label: string, primary: boolean}>, focus: string}}
 */
/**
 * Everything a try would risk, as lines, in order, each only when true: what was tested, what this browser drew or lost, the memory
 * estimate (`memory` false: the caller says it already), the draw time, the opacity cap and the risk. The question of a normal plot and of the
 * 3D toggle shows them; so does the panel's refusal, which is the one gate of a plot that does not fit (Try anyway there asks nothing more).
 * Same options as tryPrompt, and `memory` (default true).
 * @returns {string[]}
 */
export function tryLines(o) {
    const { n, threeD = false, normal = false, result = null, estimate = null, record = null, cap = 0, ceiling = 0, autosave = true, memory = true } = o;
    const dims = threeD ? '3d' : '2d';
    const in3d = threeD ? ' in 3D' : '';
    const lines = [];
    if (!normal) {
        if (n > LARGEST_TESTED_REAL_POINTS) {
            const synthetic = threeD ? LARGEST_TESTED_SYNTHETIC_3D_POINTS : LARGEST_TESTED_SYNTHETIC_POINTS;
            lines.push(`Tested on this kind of machine up to ${shortCount(LARGEST_TESTED_REAL_POINTS)} real cells and ${shortCount(synthetic)} synthetic points${in3d} `
                + `(${TESTED_MACHINE}); this plot has ${shortCount(n)}.`);
        }
        const r = record && record[dims];
        if (r && r.ok) lines.push(`This browser drew ${shortCount(r.ok.n)} cells${in3d} on ${day(r.ok.at)}.`);
        if (r && r.ended && r.ended.n <= n) lines.push(`This browser's tab ended on ${day(r.ended.at)} while it tried ${shortCount(r.ended.n)} cells${in3d}.`);
    }
    // every reason the plot would be held back is said here, so that one answer covers them all
    if (!normal && threeD && ceiling > 0 && n > ceiling) lines.push(`3D plots above ${shortCount(ceiling)} cells are drawn only on request.`);
    let numbers = false;
    if (!memory) {
        // said above by the caller
    } else if (!result) {
        lines.push('No memory estimate is available.');
    } else if (result.fits) {
        lines.push('Memory estimate: it fits, but the estimate is not measured at this size.');
    } else if (result.hopeless) {
        lines.push(`Memory estimate: ${emptyPageWhy(result, `${shortCount(n)} points`)}`);
        numbers = true;
    } else {
        lines.push(`Memory estimate: it ${result.why}.`);
        numbers = true;
    }
    if (numbers && threeD && (DEFAULT_MODEL.provisional || []).includes('large 3D (every number)')) {
        lines[lines.length - 1] += ' The 3D figures are derived from the code, not measured.';
    }
    if (estimate && Number.isFinite(estimate.seconds)) {
        const t = formatSeconds(estimate.seconds);
        if (normal) lines.push(`Estimated time to draw: ${t}. (from normal plots of 1M to 5M cells)`);
        else if (threeD) lines.push(`Estimated time to draw: ${t}. (from 2D plots; 3D is not timed at this size)`);
        else lines.push(`Estimated time to draw: ${t}.${estimate.extrapolated ? ' (extrapolated)' : ''}`);
    } else {
        lines.push('No time estimate is available.');
    }
    if (!normal && threeD && cap > 0 && n > cap) lines.push(`It is drawn opaque: opacity is not applied above ${shortCount(cap)} cells.`);
    lines.push(...riskLines(autosave));
    return lines;
}

/**
 * The question before a plot nobody tested is drawn (the normal plot and the 3D toggle have no refusal on the panel to carry it).
 * @returns {{title: string, lines: string[], actions: Array<{key: string, label: string, primary: boolean}>, focus: string}}
 */
// export-unused-ok: the Node tests hold the question's body and buttons; the app shows the body on the panel (tryLines) and has no popover for it
export function tryPrompt(o) {
    const { n, threeD = false, normal = false, fit = 0, from = 'refusal' } = o;
    const in3d = threeD ? ' in 3D' : '';
    const title = normal ? `Try drawing ${fmt(n)} cells as a normal plot?` : `Try drawing ${fmt(n)} cells${in3d}?`;
    const lines = tryLines(o);
    const A = (key, label, primary = false) => ({ key, label, primary });
    const show = fit >= 1 ? [A('show', `Show ${fmt(fit)} cells`, true)] : [];
    let actions;
    if (normal) {
        actions = [A('keep-large', 'Keep large-plot mode', true), A('subset', 'Subset…'), A('try', 'Try anyway')];
    } else if (from === 'toggle') {
        actions = [A('stay', 'Stay in 2D', true), A('subset', 'Subset…'), A('try', 'Try anyway')];
    } else if (threeD) {
        actions = [...show, A('subset', 'Subset…', !show.length), A('3d-off', 'Turn 3D off'), A('try', 'Try anyway')];
    } else {
        actions = [...show, A('subset', 'Subset…', !show.length), A('try', 'Try anyway')];
    }
    const focus = (actions.find((a) => a.primary) || actions[0]).key;
    return { title, lines, actions, focus };
}

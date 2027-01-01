/**
 * The growth guard (design-next/subset-keep-growth-guard.md section 3): when the cells a dataset switch or a subset change would show are
 * a lot more than the ones on screen, ask before loading, and offer a one-click subsample. Pure: the memory verdict, the load estimate and
 * the large-plot threshold are values the caller reads (`subsetCheck`, `estimateLoad`, `Config`), so the rule is tested without a browser.
 *
 * The thresholds are named constants, pending the operator's answer (open question 2): ask only above what the server shows unasked
 * (`ASK_ABOVE_CELLS`, or the server's own `defaults.threshold`), and then for one of: growth of `GROWTH_RATIO` times, a move into
 * large-plot mode, or a memory warning or block (`MEMORY_ASKS`).
 */
import { formatSeconds, shortCount } from './subset-presets.js';
import { riskLines } from './try-anyway.js';

/** "A lot" is at least this many times the cells shown now (the ratio trigger). */
// export-unused-ok: the switch (S3, S4) and the subset dialog (S5) consume it; the Node test (growth-guard.test.mjs) holds it now
export const GROWTH_RATIO = 2;
/** The guard asks only above this many cells when the server's threshold is not known: below it the server itself shows every cell unasked. */
// export-unused-ok: the switch (S3, S4) and the subset dialog (S5) consume it; the Node test (growth-guard.test.mjs) holds it now
export const ASK_ABOVE_CELLS = 200000;
/** The memory verdicts (`subsetCheck(...).verdict`) that ask whatever the growth. */
// export-unused-ok: the switch (S3, S4) and the subset dialog (S5) consume it; the Node test (growth-guard.test.mjs) holds it now
export const MEMORY_ASKS = Object.freeze(['warn', 'block']);

import { count as fmt } from './count.js';

/**
 * Should the switch or change that would show `after` cells, from `before` now, ask first?
 * @param {Object} o
 * @param {number|null} o.before - the cells shown now; null when no dataset is open (a first load never asks)
 * @param {number} o.after - the cells the change would show
 * @param {{threshold?: number}|null} [o.defaults] - the server's defaults (`ui.defaults.subset_threshold`)
 * @param {number} o.largeThreshold - the points above which Cell Plots use large-plot mode
 * @param {{verdict?: 'ok'|'warn'|'block'}} [o.memory] - `subsetCheck(after, largeThreshold)`
 * @param {boolean} [o.explicit] - the user just chose this size as a number (a preset chip, the Cells box): never asks
 * @param {boolean} [o.skip] - "Don't ask again in this session": suppresses the ratio trigger only
 * @returns {{ask: boolean, triggers: Array<'ratio'|'mode'|'memory'>}}
 */
// export-unused-ok: the switch (S3, S4) and the subset dialog (S5) consume it; the Node test (growth-guard.test.mjs) holds it now
export function growthVerdict({ before, after, defaults = null, largeThreshold, memory = null, explicit = false, skip = false }) {
    const triggers = [];
    if (before === null || before === undefined || explicit || !Number.isFinite(after)) return { ask: false, triggers };
    const line = defaults && Number.isFinite(defaults.threshold) ? defaults.threshold : ASK_ABOVE_CELLS;
    if (!(after > line)) return { ask: false, triggers };
    if (!skip && after >= GROWTH_RATIO * before) triggers.push('ratio');
    if (Number.isFinite(largeThreshold) && before <= largeThreshold && largeThreshold < after) triggers.push('mode');
    if (memory && MEMORY_ASKS.includes(memory.verdict)) triggers.push('memory');
    return { ask: triggers.length > 0, triggers };
}

/**
 * Is a link a heavy one? The growth guard's own rule, applied to the cells the link would show: above the ask line (the server's
 * `subset_threshold`, else `ASK_ABOVE_CELLS`) and either a move into large-plot mode or a memory warning or block. A heavy link asks
 * before it opens whatever the user ticked ("Don't ask again" is for ordinary links), and its card says why.
 * @param {Object} o
 * @param {number} o.cells - the cells the link would show
 * @param {{threshold?: number}|null} [o.defaults] - the server's subset defaults
 * @param {number} o.largeThreshold - the points above which Cell Plots use large-plot mode
 * @param {{verdict?: string}|null} [o.memory] - `subsetCheck(cells, largeThreshold)`
 * @returns {{heavy: boolean, reasons: Array<'mode'|'memory'>}}
 */
// export-unused-ok: the address-bar confirmation and Open link… consume it (main.js); the Node test holds it
export function heavyLink({ cells, defaults = null, largeThreshold, memory = null }) {
    const reasons = [];
    const line = defaults && Number.isFinite(defaults.threshold) ? defaults.threshold : ASK_ABOVE_CELLS;
    if (!(Number.isFinite(cells) && cells > line)) return { heavy: false, reasons };
    if (Number.isFinite(largeThreshold) && cells > largeThreshold) reasons.push('mode');
    if (memory && MEMORY_ASKS.includes(memory.verdict)) reasons.push('memory');
    return { heavy: reasons.length > 0, reasons };
}

/**
 * Is it asked before every cell of a view is loaded? Over an open dataset (`before` cells) as a switch asks; with none on screen (null) as a heavy
 * link does, and for a dataset that was only now chosen for the view (`picked`) also where its cells are many beside the part the server would open (not known: none).
 */
export function cellsAsk({ before, picked = false, after, defaults, largeThreshold, memory, skip = false }) {
    const guard = (shown) => growthVerdict({ before: shown, after, defaults, largeThreshold, memory, skip }).ask;
    if (before !== null) return guard(before);
    return heavyLink({ cells: after, defaults, largeThreshold, memory }).heavy || (picked && guard((defaults && defaults.size) || 0));
}

/** The least the subsample is offered at: the first rung of the subset dialog's ladder. */
// export-unused-ok: the Node test (growth-guard.test.mjs) holds it; nearSize reads it
export const SUBSAMPLE_FLOOR = 1000;

/**
 * The smallest 1-2-5 number (1, 2 or 5 times a power of ten) that is at least `max(n, SUBSAMPLE_FLOOR)`: the round size nearest above the cells
 * seen now, so the subsample never shows fewer than the user sees (8,090 gives 10,000; 3,000 gives 5,000; 20,000 stays; 1,200 gives 2,000).
 */
// export-unused-ok: the Node test (growth-guard.test.mjs) holds it; subsampleSize reads it
export function nearSize(n) {
    const v = Math.max(Number.isFinite(Number(n)) ? Number(n) : 0, SUBSAMPLE_FLOOR);
    const unit = 10 ** Math.floor(Math.log10(v));
    for (const step of [1, 2, 5, 10]) if (step * unit >= v) return step * unit;
    return 10 * unit;
}

/**
 * The size of the one-click subsample, or null when it is not offered. The candidates run in order: the kept size when it is a number, then the
 * round size near the cells seen now (`nearSize`), then the server's default size; each is capped by `eligible`, `largeThreshold` and `maxCells`,
 * and the first one that is at least 1 and smaller than `after` wins. None: no button.
 * @param {Object} o
 * @param {number} o.eligible - the cells that pass the kept filter on the new dataset
 * @param {number} o.after - the cells loading all would show
 * @param {number|null} o.before - the cells shown now
 * @param {number|'all'|undefined} o.kept - the kept size
 * @param {{size?: number}|null} o.defaults
 * @param {number} o.largeThreshold
 * @param {number} [o.maxCells] - `maxSubsetCells(eligible, largeThreshold)`
 */
// export-unused-ok: the switch (S3, S4) and the subset dialog (S5) consume it; the Node test (growth-guard.test.mjs) holds it now
export function subsampleSize({ eligible, after, before, kept, defaults = null, largeThreshold, maxCells = Infinity }) {
    const candidates = [];
    if (Number.isInteger(kept) && kept >= 1) candidates.push(kept);
    candidates.push(nearSize(before));
    if (defaults && Number.isFinite(defaults.size)) candidates.push(defaults.size);
    for (const candidate of candidates) {
        let size = candidate;
        for (const cap of [eligible, largeThreshold, maxCells]) if (Number.isFinite(cap) && cap < size) size = cap;
        size = Math.floor(size);
        if (size >= 1 && size < after) return size;
    }
    return null;
}

/** Which button leads: Load all for a regular plot with memory ok, else the subsample (when there is one). */
// export-unused-ok: the switch (S3, S4) and the subset dialog (S5) consume it; the Node test (growth-guard.test.mjs) holds it now
export function primaryChoice({ after, largeThreshold, memory = null, subsample = null }) {
    const regular = !(after > largeThreshold);
    const memoryOk = !memory || !memory.verdict || memory.verdict === 'ok';
    if (regular && memoryOk) return 'all';
    return subsample ? 'subsample' : 'all';
}

/**
 * A memory block no longer disables Load all (amendment 1, 3.3): the button is enabled, never primary and never focused, and the
 * question says what trying risks. Same predicate as loadAllDisabled, which stays what it was.
 */
// export-unused-ok: the growth question, the subset dialog and the Open-link card consume it; the Node test (growth-guard.test.mjs) holds it
export function loadAllTries(memory) {
    return !!memory && memory.verdict === 'block';
}

/** A memory block disables Load all (the subsample, or Cancel, remain). */
// export-unused-ok: the switch (S3, S4) and the subset dialog (S5) consume it; the Node test (growth-guard.test.mjs) holds it now
export function loadAllDisabled(memory) {
    return !!memory && memory.verdict === 'block';
}

/**
 * The lines of the question's message, in order, each only when true (design 3.3).
 * @param {Object} o
 * @param {string} o.name - the dataset the switch goes to
 * @param {number} o.before
 * @param {number} o.after
 * @param {number} [o.total] - the dataset's (or the filter's) cells; the first line says `of {total}` when `after` is a part of them
 * @param {number} o.largeThreshold
 * @param {string[]} [o.losses] - what the filter lost on this dataset (`lossSentences`)
 * @param {{seconds: number, extrapolated?: boolean}|null} [o.estimate] - `estimateLoad(after, ...)`
 * @param {{verdict?: string, why?: string, refusal?: string}|null} [o.memory] - `refusal`: the guard's own sentence for a block
 * @param {{open: boolean, max: number}|null} [o.threeD] - a 3D Cell Plot is open (`open`), and the line above which 3D is drawn on request (`max`)
 * @param {?boolean} [o.tryAutosave] - the question offers to try a block: whether autosave is on (says what the risk is); null: it does not
 * @returns {string[]}
 */
// export-unused-ok: the switch (S3, S4) and the subset dialog (S5) consume it; the Node test (growth-guard.test.mjs) holds it now
export function growthLines({ name, before, after, total = null, largeThreshold, losses = [], estimate = null, memory = null, threeD = null, tryAutosave = null }) {
    const of = Number.isFinite(total) && total > after ? ` of ${fmt(total)}` : '';
    const lines = [`${name} would show ${fmt(after)}${of} cells; you see ${fmt(before)} now.`];
    lines.push(...losses);
    if (estimate && Number.isFinite(estimate.seconds)) lines.push(`Estimated time to draw: ${formatSeconds(estimate.seconds)}.${estimate.extrapolated ? ' (extrapolated)' : ''}`);
    if (after > largeThreshold) lines.push(`Above ${shortCount(largeThreshold)} points Cell Plots use large-plot mode: no table filters or extra hover columns.`);
    if (threeD && threeD.open && after > threeD.max) {
        lines.push(`3D Cell Plots above ${shortCount(threeD.max)} cells are drawn only on request: each asks first.`);
    }
    if (memory && memory.verdict === 'warn') lines.push(`${fmt(after)} cells may not fit: ${memory.why}.`);
    else if (memory && memory.verdict === 'block' && memory.refusal) lines.push(memory.refusal);
    // a block can be tried: what that risks (`tryAutosave`: whether autosave is on; null where the question does not offer the try)
    if (memory && memory.verdict === 'block' && tryAutosave !== null) lines.push(...riskLines(tryAutosave));
    return lines;
}

/**
 * The words of the question: the notice of a switch and the subset dialog's two buttons.
 * @param {{after: number, total?: number, subsample: number|null, oldName: string}} o
 */
// export-unused-ok: the switch (S3, S4) and the subset dialog (S5) consume it; the Node test (growth-guard.test.mjs) holds it now
export function growthWords({ after, total = null, subsample, oldName }) {
    // "all" only when the cells to load are every cell there is; a server's own sample size is not
    const every = !Number.isFinite(total) || after >= total;
    return {
        title: `Load ${fmt(after)} cells?`,
        loadAll: every ? `Load all ${fmt(after)} cells` : `Load ${fmt(after)} cells`,
        loadSubsample: subsample ? `Load ${fmt(subsample)} cells` : null,
        dialogSubsample: subsample ? `Load ${fmt(subsample)} instead` : null,
        subsampleTitle: 'A reproducible random subset; change it any time from the subset badge.',
        stay: `Stay on ${oldName}`,
        tick: "Don't ask again in this session"
    };
}

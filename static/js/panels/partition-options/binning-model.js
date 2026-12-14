/**
 * The binning control's model (SHR-14 to SHR-18, GRP-5): what typed text means, what each control writes, the slider
 * geometry and the sentences. Pure, so Node tests cover it; binning-control.js draws it and re-exports it.
 */
import {
    BINS_MIN, BINS_MAX, DEFAULT_BINS, normalizeBinning, freezeThresholds, recipeEdges, profileOf
} from '../../utils/binning.js';
import { EDITOR_WORDS as W } from '../../utils/vocabulary-binning.js';
import { RING_WORDS } from '../../utils/vocabulary-rings.js';
import { pieMarks, percentText } from '../../utils/pie-slices.js';

const NUMBER = /^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i;

// ---------------------------------------------------------------------------------------------- typed entry (GRP-5)

/**
 * A typed bin count.
 * @param {string} text
 * @param {{max?: number}} [options] - the most bins taken (a count plot has its own)
 * @returns {{ok: true, value: number}|{ok: false, message: string}}
 */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function parseBins(text, { max = BINS_MAX } = {}) {
    const s = String(text).trim();
    const n = /^\d+$/.test(s) ? Number(s) : NaN;
    if (Number.isInteger(n) && n >= BINS_MIN && n <= max) return { ok: true, value: n };
    return { ok: false, message: W.refuse.bins(max) };
}

/**
 * Typed manual thresholds: numbers separated by commas, sorted and de-duplicated.
 * @param {string} text
 * @returns {{ok: true, value: number[]}|{ok: false, message: string}}
 */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function parseThresholds(text) {
    const bad = { ok: false, message: W.refuse.thresholds };
    const parts = String(text).split(',').map((s) => s.trim());
    if (!parts.length || parts.some((s) => !NUMBER.test(s))) return bad;
    const numbers = parts.map(Number);
    if (!numbers.every(Number.isFinite)) return bad;
    const value = [...new Set(numbers)].sort((a, b) => a - b);
    if (value.length > BINS_MAX - 1) return { ok: false, message: W.refuse.thresholdsMany(BINS_MAX - 1) };
    return { ok: true, value };
}

/**
 * A typed range: a number or "auto" (or nothing) on each side.
 * @returns {{ok: true, value: (Array<?number>|null)}|{ok: false, message: string}}
 */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function parseRange(loText, hiText, method) {
    const side = (t) => {
        const s = String(t).trim();
        if (s === '' || s.toLowerCase() === 'auto') return null;
        return NUMBER.test(s) && Number.isFinite(Number(s)) ? Number(s) : undefined;
    };
    const lo = side(loText);
    const hi = side(hiText);
    if (lo === undefined || hi === undefined) return { ok: false, message: W.refuse.number };
    if (lo === null && hi === null) return { ok: true, value: null };
    if (lo !== null && hi !== null && !(lo < hi)) return { ok: false, message: W.refuse.rangeOrder };
    if (method === 'log' && lo !== null && lo <= 0) return { ok: false, message: W.refuse.rangeLog };
    return { ok: true, value: [lo, hi] };
}

/** A threshold as the field shows it: six significant digits. */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export const thresholdText = (x) => String(Number(Number(x).toPrecision(6)));

/**
 * Typed thresholds with the stored ones kept whole: a number that reads the same as a stored threshold as the field showed
 * it is that threshold, so editing one of several does not round the others.
 */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function keepStored(typed, stored) {
    const shown = new Map(stored.map((t) => [thresholdText(t), t]));
    return typed.map((v) => (shown.has(thresholdText(v)) && thresholdText(v) === String(v) ? shown.get(thresholdText(v)) : v));
}

// ---------------------------------------------------------------------------------------------- what each control writes

/** A binning as the host stores it: normalised under the host's profile (utils/binning.js `BinningProfile`). */
const renormalised = (raw, profile) => normalizeBinning(raw, profile).binning;

/**
 * Another method. The zero bin, the population and the bin count stay (the new method takes its own default when none
 * was set); a range does not (its meaning is the method's). Manual thresholds start at today's inner edges, else the
 * middle of the preview, else 0.
 * @param {Object} binning - from normalizeBinning
 * @param {string} method
 * @param {Object|null} [info] - this partitioning of the reply
 */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function setMethod(binning, method, info = null, profile) {
    if (binning.method === method) return binning;
    const raw = { ...binning, method };
    delete raw.thresholds;
    if (raw.range) { delete raw.range; if (profileOf(profile).outsideChoice && raw.outside === 'clamp') delete raw.outside; }
    if (method === 'manual') {
        const frozen = freezeThresholds(binning, info, profile);
        const h = info && info.histogram;
        raw.thresholds = frozen ? frozen.thresholds
            : h && Number.isFinite(h.lo) && Number.isFinite(h.hi) && h.lo < h.hi ? [Number(((h.lo + h.hi) / 2).toPrecision(3))] : [0];
    }
    // choosing log-spaced bins must not drop cells quietly: the bin for what is at or below 0 comes on with it when there is any;
    // leaving log-spaced bins takes it off when the source has a negative value, which the other methods refuse it for
    const zeros = info && (info.n_zero > 0 || (info.histogram && info.histogram.n_zero > 0));
    if (method === 'log' && !raw.zero_bin && (zeros || scanOf(info, 'has_negative'))) raw.zero_bin = true;
    if (binning.method === 'log' && scanOf(info, 'has_negative')) delete raw.zero_bin;
    return renormalised(raw, profile);
}

// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export const setBins = (binning, bins, profile) => renormalised({ ...binning, bins }, profile);

// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function setZeroBin(binning, on, profile) {
    const raw = { ...binning };
    if (on) raw.zero_bin = true; else delete raw.zero_bin;
    return renormalised(raw, profile);
}

// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function setEdgesFrom(binning, population, profile) {
    const raw = { ...binning };
    raw.edges_from = population;       // normalizeBinning drops the default of its consumer
    return renormalised(raw, profile);
}

/**
 * A range. In a host that offers the choice of what a value outside it does (the count plot), a range typed where there was
 * none keeps the cells outside it in the end bins (`outside: 'clamp'`, in the same step: typing a range must not quietly
 * remove cells), and removing the range removes that choice with it.
 * @param {?Array<?number>} range - `[lo, hi]` with a side null for auto; null for no range
 */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function setRange(binning, range, profile) {
    const raw = { ...binning };
    const choice = profileOf(profile).outsideChoice;
    const typed = !!range && choice && !binning.range && raw.outside === undefined;
    if (range) raw.range = range; else delete raw.range;
    if (!range && choice && raw.outside === 'clamp') delete raw.outside;
    if (typed) raw.outside = 'clamp';
    const out = renormalised(raw, profile);
    if (typed && !out.range) delete out.outside;           // a range the method cannot use (log from 0, equal count) keeps nothing
    return out;
}

/** What a value outside the range does in this binning: its stored choice, else the host's own. */
export const outsideOf = (binning, profile) => binning.outside || profileOf(profile).outside;

/** Values outside the range: kept in the end bins, or left out. The host's own default is the absence of the key. */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function setOutside(binning, how, profile) {
    const raw = { ...binning };
    if (how === profileOf(profile).outside) delete raw.outside; else raw.outside = how;
    return renormalised(raw, profile);
}

/** The cells outside the range, from the reply: kept in the end bins (`n_clamped` of a grid, `n_outside` of a grouping) or left out (`n_outside`); null when it does not say. */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function outsideCells(info, how) {
    if (!info) return null;
    const v = how === 'clamp' && info.n_clamped !== undefined ? info.n_clamped : info.n_outside;
    if (v === undefined || v === null) return null;
    return Array.isArray(v) ? v.reduce((a, b) => a + (Number(b) || 0), 0) : Number(v) || 0;
}

// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export const setThresholds = (binning, thresholds, profile) => renormalised({ ...binning, thresholds }, profile);

/**
 * One threshold moved, between its neighbours and never onto or across one.
 * @returns {Object|null} the new binning, or null when the move is not allowed or changes nothing
 */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function moveThreshold(binning, index, value, profile) {
    const ts = binning.method === 'manual' ? binning.thresholds : null;
    if (!ts || !Number.isInteger(index) || index < 0 || index >= ts.length || !Number.isFinite(value) || value === ts[index]) return null;
    if (index > 0 && value <= ts[index - 1]) return null;
    if (index < ts.length - 1 && value >= ts[index + 1]) return null;
    const next = [...ts];
    next[index] = value;
    return setThresholds(binning, next, profile);
}

/** Freeze thresholds (SHR-17): the manual binning that puts every cell where it is now, or null. */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export const freeze = (binning, info, profile) => freezeThresholds(binning, info, profile);

// ---------------------------------------------------------------------------------------------- the zero bin (SHR-15)

/**
 * What the reply says of the zero bin: the scan the edges were made with (`has_negative`, `zero_bin_default`) in the
 * partitioning's own part, else the preview's (a reply that predates the scan fields). Both hosts read the same.
 */
const scanOf = (info, field) => {
    if (info && typeof info[field] === 'boolean') return info[field];
    return !!(info && info.histogram && info.histogram[field] === true);
};

/** Whether the zero bin is offered: always under log-spaced bins (it takes every value at or below 0), else not when a negative value was found. */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export const zeroBinOffered = (info, method) => method === 'log' || !scanOf(info, 'has_negative');

/** Whether the zero bin of this binning holds values below 0 too, which its words and label then say: log-spaced bins of a signed source. */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export const zeroBelow = (method, info) => method === 'log' && scanOf(info, 'has_negative');

/**
 * Whether the zero bin should be turned on now (SHR-15): at least 25% zeros and no negative value, and the binning is
 * still what a factor of this host starts with, so nothing the user chose is overruled.
 */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function zeroBinDefault(binning, info, profile) {
    return binning.method === profileOf(profile).method && Object.keys(binning).length === 1 && scanOf(info, 'zero_bin_default');
}

// ---------------------------------------------------------------------------------------------- the preview and its lines

/** Where a value falls along the preview, 0 to 1. */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function fractionOf(value, histogram) {
    const span = histogram.hi - histogram.lo;
    if (!(span > 0)) return 0.5;
    return Math.min(1, Math.max(0, (value - histogram.lo) / span));
}

/** The value at a place along the preview, 0 to 1. */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export const valueAt = (fraction, histogram) => histogram.lo + fraction * (histogram.hi - histogram.lo);

/** One key press moves a line by 1% of the preview's span, 10% with Shift. */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function keyStep(histogram, big) {
    const span = histogram.hi - histogram.lo;
    return (span > 0 ? span : 1) / (big ? 10 : 100);
}

/**
 * The height of each bar, 0 to 1, of the tallest. With the zero bin on, the cells at exactly 0 are not in the bars (they
 * have a bar of their own), so the spike does not flatten the distribution the edges sit on.
 * @param {Object} histogram
 * @param {{zeroBin?: boolean}} [options]
 */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function barHeights(histogram, { zeroBin = false } = {}) {
    const counts = [...(histogram.counts || [])];
    if (zeroBin && counts.length && histogram.lo === 0 && histogram.n_zero > 0) counts[0] = Math.max(0, counts[0] - histogram.n_zero);
    let top = 0;
    for (const c of counts) if (c > top) top = c;
    return counts.map((c) => (top > 0 ? c / top : 0));
}

/**
 * The values of the lines drawn on the preview: the thresholds of a manual binning; else the inner edges of the reply,
 * or of a range that fixes them. Nothing for degenerate data (no edge is invented, SHR-46).
 */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function lineValues(binning, info, profile) {
    if (binning.method === 'manual') return [...binning.thresholds];
    if (info && info.degenerate) return [];
    const edges = (info && Array.isArray(info.edges) && info.edges) || recipeEdges(binning, profile);
    return edges && edges.length >= 3 && binning.method !== 'categories' ? edges.slice(1, -1) : [];
}

// ---------------------------------------------------------------------------------------------- sentences (UX 2.4)

/**
 * What the engine did that the user should know: fewer bins made, cells with no bin, degenerate data, clamped cells.
 * @param {Object} binning
 * @param {Object|null} info
 * @param {Partial<import('../../utils/binning.js').BinningProfile>} [profile] - a plot that leaves cells out says them in its status strip
 * @returns {Array<{id: string, text: string}>}
 */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export function binningNotes(binning, info, profile, name = '') {
    const P = profileOf(profile);
    if (!info) return [];
    if (info.degenerate) return [{ id: 'degenerate', text: W.notes.degenerate }];
    const notes = [];
    if (binning.method in DEFAULT_BINS && Number.isInteger(info.bins_asked) && Number.isInteger(info.bins_made) && info.bins_made < info.bins_asked) {
        notes.push({ id: 'merged', text: W.notes.merged(info.bins_asked, info.bins_made) });
    }
    if (binning.method === 'log' && !binning.zero_bin && typeof info.n_no_value === 'number') {
        // the cells that have a value and no bin: the reply counts them apart (an older reply: what the preview does not call missing)
        const n = typeof info.n_not_positive === 'number' ? info.n_not_positive : info.n_no_value - ((info.histogram && info.histogram.n_no_value) || 0);
        if (n > 0) notes.push({ id: 'nobin', text: W.notes.noBin(n, zeroBelow('log', info) ? W.fields.zeroLog : W.fields.zero) });
    }
    // a pie says what it draws together: thin bins with their neighbors, or thin values in other (the reply's counts, read as the figure does)
    if (P.collect && Array.isArray(info.levels) && Array.isArray(info.counts)) {
        const bins = binning.method !== 'categories';
        const marks = pieMarks(info.levels, info.counts, P.collect, bins);
        const pct = percentText(P.collect.minShare);
        if (bins && marks.runs.length) notes.push({ id: 'collected', text: RING_WORDS.slices.mergedNote(pct, marks.runs.reduce((s, [f, t]) => s + t - f + 1, 0), marks.runs.length) });
        if (!bins && marks.other.size) notes.push({ id: 'collected', text: RING_WORDS.slices.valuesNote(pct, marks.other.size) });
    }
    // a plot that leaves cells out says the ones with no value, as its strip does (a grouping puts them in a group of their own)
    const noValue = P.outside === 'exclude' && typeof info.n_no_value === 'number' ? info.n_no_value - (info.n_not_positive || 0) : 0;
    if (noValue > 0) notes.push({ id: 'novalue', text: W.notes.noValue(noValue, name) });
    const outside = outsideCount(info);
    if (!P.outsideChoice && P.outside === 'clamp' && binning.outside !== 'exclude' && outside > 0) {
        notes.push({ id: 'clamped', text: W.notes.clamped(outside) });
    }
    return notes;
}

/** The cells below the first edge and above the last: the reply gives `[below, above]`. */
function outsideCount(info) {
    const v = info && info.n_outside;
    return Array.isArray(v) ? v.reduce((a, b) => a + (Number(b) || 0), 0) : Number(v) || 0;
}

/** The help under Range: who asks decides what happens to values outside (SHR-45). */
// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export const rangeHelp = (profile) => (profileOf(profile).outside === 'exclude' ? W.rangeHelp.count : W.rangeHelp.grouping);

// export-unused-ok: the control's model is read by its Node tests, and the count plot (C2a) reads it
export const frozenLine = ({ method, population }) => W.frozen(W.method[method], population);

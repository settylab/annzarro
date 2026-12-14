/**
 * The two hosts of the binning editor, as data (design "one binning editor"): the Cell Grouping and the Cell Count Plot's
 * numeric inputs. The editor, the normaliser and the compact line read a profile; no code asks which panel it is in.
 * A difference between the hosts is one of the fields below and is said in words in the editor.
 *
 * Pure, so Node tests cover it.
 */
import { GROUPING_PROFILE, normalizeBinning, profileOf } from './binning.js';
import { EDITOR_WORDS as W } from './vocabulary-binning.js';
import { VOCABULARY } from './vocabulary.js';
import { binsRange } from './count-plot-model.js';
import { PIE_BINS, slicesMaxOf } from './pie-slices.js';

// export-unused-ok: the Cell Grouping's profile is the editor's default, and its Node tests read it here
export { GROUPING_PROFILE };

/** The bin count a count plot uses for an input of this mode when none is stored (CNT-9). */
const defaultBinsOf = (mode) => (mode === 'pie' ? PIE_BINS : binsRange(mode).max === 512 ? 100 : 50);

/**
 * The count plot's profile for one input: equal width, the mode's own bin count for every method and the input's own
 * limit, edges from the cells shown, values outside a range left out unless the binning says otherwise, and no
 * factors above that could leave cells out.
 * @param {string} mode
 * @param {string} [field] - 'x', 'y', 'split', ...: an input may take fewer bins than the mode (UX 4.3)
 * @param {Object} [config] - the plot's config: a pie's Most slices says how many values it shows before it collects the rest
 * @returns {import('./binning.js').BinningProfile}
 */
export function countProfile(mode, field, config) {
    const n = defaultBinsOf(mode);
    return Object.freeze({
        id: 'count', method: 'equal_width', bins: Object.freeze({ equal_count: n, equal_width: n, log: n }), max: binsRange(mode, field).max,
        edgesDefault: 'shown', outside: 'exclude', outsideChoice: true, kept: false, collect: mode === 'pie' ? { max: slicesMaxOf(config) } : null
    });
}

const figure = (x) => String(Number(Number(x).toPrecision(6)));

/**
 * The compact line of a binning: "Bins: equal width · 50 · auto range". The method names are the editor's menu, lower case.
 * @param {?Object} stored - the stored binning (null: the profile's own)
 * @param {Partial<import('./binning.js').BinningProfile>} profile
 * @param {?Object} [info] - this input's part of the reply: under log-spaced bins its zero bin says "≤ 0" when the source has a negative value
 */
export function binningSummary(stored, profile, info = null) {
    const P = profileOf(profile);
    const b = normalizeBinning(stored && typeof stored === 'object' && !Array.isArray(stored) ? stored : undefined, P).binning;
    const parts = [(W.method[b.method] || b.method).toLowerCase()];
    if (b.method === 'manual') parts.push((b.thresholds || []).map(figure).join(', '));
    else if (b.method !== 'categories') parts.push(String(b.bins === undefined ? P.bins[b.method] : b.bins));
    if (b.zero_bin) parts.push(b.method === 'log' && info && info.has_negative ? '≤ 0 bin' : 'zero bin');
    if (b.method === 'equal_width' || b.method === 'log') {
        const r = Array.isArray(b.range) ? b.range : null;
        parts.push(r ? `range ${r[0] === null ? 'auto' : figure(r[0])} to ${r[1] === null ? 'auto' : figure(r[1])}` : 'auto range');
    }
    return VOCABULARY.countPlot.bins(parts);
}

/**
 * A count plot input's binning as a Cell Grouping factor would hold it (Save as grouping): what the plot used, with the bin
 * count written out, the plot's population of edges said, and no `outside` (a grouping clamps).
 * @param {?Object} stored - the stored binning
 * @param {import('./binning.js').BinningProfile} profile - the count profile of the input
 */
export function binningForGrouping(stored, profile) {
    const b = { ...normalizeBinning(stored && typeof stored === 'object' && !Array.isArray(stored) ? stored : undefined, profile).binning };
    if (b.method in profile.bins && b.bins === undefined) b.bins = profile.bins[b.method];
    const out = { edges_from: 'shown', ...b };
    delete out.outside;
    return out;
}

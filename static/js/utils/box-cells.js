/**
 * The browser's side of "Gene, over cells" (cellgene-box-legend-083.md A.6 and A.8, slice A6): a box of each gene or score over the cells
 * shown, computed by the server's `boxes` shape of `POST /data/cell_groups` (annzarro/core/group_boxes.py). Pure (no DOM, no page state).
 *
 * - `planBoxFeatures`: what the plot asks for. One feature per gene on the Value layer (no threshold, no transform: Scale is applied
 *   here, so a Scale change asks nothing), and a one-row section as its mean score. Equal genes share a feature.
 * - `boxesRequest`: the request of a plan, ids `f0`, `f1`, ...
 * - `readBoxes`: the reply's three blocks as the records of utils/box-summary.js.
 * - `scaleBox`: Scale on a record. 0 to 1 and z-score are straight-line maps of a gene's values, so the record's numbers, edges and
 *   extremes map exactly (box-summary.js `scaleRecord`); the counts and the histogram do not change.
 */
import { stableStringify } from './url-history.js';
import { scaleRecord, BINS, EXTREMES } from './box-summary.js';
import { groupNeed } from './group-store.js';
import { SWARM_POINTS } from './box-groups.js';
import { METHODS, canonicalMethod } from './signature-options.js';

/** The score method of a one-row section over cells until another is chosen (what the plot drew before the choice existed). */
const DEFAULT_CELL_SCORE = 'mean';

/** The stats' order in the reply's `box_stats` block, as box-summary.js names them. */
const STATS = Object.freeze(['n', 'nNoValue', 'nZero', 'min', 'lower', 'q1', 'median', 'q3', 'upper', 'max', 'mean', 'sd', 'nBelow', 'nAbove']);
const WIRE_STATS = Object.freeze(['n', 'n_no_value', 'n_zero', 'min', 'lower', 'q1', 'median', 'q3', 'upper', 'max', 'mean', 'sd', 'n_below', 'n_above']);

const WHISKER = 1.5;

/**
 * The method that scores the one-row sections of a plot over cells: the panel's `cellScore` (Value field, next to the layer), Mean when
 * it is absent. An alias is read as its method; anything that is not a method (or not a string) reads as Mean.
 * @param {{cellScore?: *}} [config] - the panel's configuration
 * @returns {string} a score method id
 */
export function cellScoreOf(config) {
    const held = config && config.cellScore;
    if (typeof held !== 'string') return DEFAULT_CELL_SCORE;
    const method = canonicalMethod(held);
    return METHODS.includes(method) ? method : DEFAULT_CELL_SCORE;
}

/**
 * The features of a plot over cells and the row each one belongs to.
 * @param {{sections: Array<{section: {rows: string}, genes: string[], title: string, empty?: string,
 *   scoreRecipe: (column: string, layer: string) => (Object|null)}>, layer: string, method?: string,
 *   cannot?: (entry: Object, method: string, layer: string) => (string|null)}} input - each section with its usable genes now;
 *   `method` scores the one-row sections (Mean unless given); `cannot` names why a section's source cannot compute it (a row
 *   with no feature, labelled with the reason, as for a section with no recipe)
 * @returns {{features: Array<{key: string, wire: Object}>, rows: Array<{kind: 'gene'|'set'|'empty', section: number, label: string, key: (string|null)}>, key: string}}
 *   `key` names the request (the features and their layer), whatever else the plot changes
 */
export function planBoxFeatures({ sections, layer, method = DEFAULT_CELL_SCORE, cannot = null }) {
    const features = new Map();
    const feature = (wire) => {
        const key = stableStringify(wire);
        if (!features.has(key)) features.set(key, wire);
        return key;
    };
    const rows = [];
    sections.forEach((entry, section) => {
        if (!entry.genes.length) {
            rows.push({ kind: 'empty', section, title: entry.title, label: entry.empty || entry.title, key: null });
            return;
        }
        if (entry.section.rows === 'set') {
            const why = cannot ? cannot(entry, method, layer) : null;
            if (why) {
                rows.push({ kind: 'empty', section, title: entry.title, label: why, key: null });
                return;
            }
            const recipe = entry.scoreRecipe(method, layer);
            rows.push({ kind: 'set', section, title: entry.title, label: entry.title, method, layer, key: recipe ? feature({ kind: 'score', recipe, column: method, layer }) : null });
            return;
        }
        for (const name of entry.genes) rows.push({ kind: 'gene', section, title: entry.title, label: name, key: feature({ kind: 'gene', name, layer }) });
    });
    const list = [...features].map(([key, wire]) => ({ key, wire }));
    return { features: list, rows, key: stableStringify(['boxes', 'cells', layer, list.map((f) => f.key)]) };
}

/** The request of a plan (without the cells shown and `estimate_only`, which the store adds). */
// export-unused-ok: the shape of this file asks with it; the Node test holds it
export function boxesRequest(plan) {
    return { shape: 'boxes', over: 'cells', bins: BINS, extremes: EXTREMES, whisker: WHISKER,
        features: plan.features.map((f, i) => ({ id: `f${i}`, ...f.wire })),
        // the cells beside the records, for a Swarm: always asked, so Box, Violin and Swarm never cost a request (design 3.4)
        points: { max: SWARM_POINTS, budget: SWARM_POINTS, seed: 0 } };
}

function replyError(message) {
    return Object.assign(new Error(`The boxes reply is not what its shape promises: ${message}.`), { reason: 'bad_boxes_reply' });
}

/**
 * The reply's blocks as records, in the order of the features asked for.
 * @param {Object} header - the result frame
 * @param {{box_stats?: Float64Array, box_hist?: Float64Array, box_extremes?: Float64Array}} blocks
 * @returns {Array<Object>} box-summary.js records, each with the feature's `status`
 */
export function readBoxes(header, blocks) {
    if (!header || header.shape !== 'boxes') throw replyError('it is not a boxes reply');
    // over cells a box is a feature; over groups a box is one of the reply's `boxes` (a row, or a group of a section), whatever the features
    const statusOf = (b) => ({ status: (header.features && header.features[b.row] && header.features[b.row].status) || 'ok' });
    const features = header.over === 'groups' ? (Array.isArray(header.boxes) ? header.boxes.map(() => ({ status: 'ok' })) : [])
        : header.over === 'group_cells' ? (Array.isArray(header.boxes) ? header.boxes.map(statusOf) : [])
        : Array.isArray(header.features) ? header.features : [];
    const F = features.length;
    const { box_stats: stats, box_hist: hist, box_extremes: extremes } = blocks || {};
    const bins = Number(header.bins);
    const keep = Number(header.extremes);
    const order = Array.isArray(header.stats) ? header.stats : null;
    if (!order || order.length !== WIRE_STATS.length || order.some((s, i) => s !== WIRE_STATS[i])) throw replyError('its statistics are not the ones read');
    if (!stats || !hist || !extremes || stats.length !== F * STATS.length || hist.length !== F * bins || extremes.length !== F * 2 * keep) {
        throw replyError('its blocks do not fit its features');
    }
    return features.map((feature, f) => {
        const record = { status: feature.status };
        STATS.forEach((name, i) => { record[name] = stats[f * STATS.length + i]; });
        record.hist = hist.slice(f * bins, (f + 1) * bins);
        record.low = extremes.slice(f * 2 * keep, f * 2 * keep + keep);
        record.high = extremes.slice(f * 2 * keep + keep, (f + 1) * 2 * keep);
        record.bins = bins;
        record.extremes = keep;
        // a feature the server could not give (missing, constant, no_score) is an empty box whatever its numbers say
        if (feature.status !== 'ok') {
            for (const name of STATS) if (name !== 'nNoValue') record[name] = ['nZero', 'nBelow', 'nAbove', 'n'].includes(name) ? 0 : NaN;
            record.hist = new Float64Array(bins);
            record.low = new Float64Array(keep).fill(NaN);
            record.high = new Float64Array(keep).fill(NaN);
        }
        return record;
    });
}

/**
 * The single cells a boxes reply carries (`points` of the request): each group's sample in its fixed random order, and each feature's value in
 * those cells (`values[feature * total + j]`, NaN where a cell has no value). Null when the request asked for none. Over cells there is one group.
 * @returns {{offsets: Uint32Array, rows: Uint32Array, values: Float32Array, total: number}|null}
 */
export function readPoints(header, blocks) {
    const { point_offsets: offsets, point_rows: rows, point_values: values } = blocks || {};
    if (!offsets || !rows || !values) return null;
    const features = Array.isArray(header.features) ? header.features.length : 0;
    if (values.length !== features * rows.length || offsets[offsets.length - 1] !== rows.length) throw replyError('its points do not fit its features');
    return { offsets, rows, values, total: rows.length };
}

/**
 * A record under a Scale of the plot. `var` (0 to 1) and the two z-scores are per gene across the cells, and the same for both z entries
 * (the cells are the groups and the pool); a constant box is 0, as the matrix's scalings make it. `none` and `group` (0 to 1 per group:
 * single cells have no groups) leave the record as it is.
 * @param {Object} record
 * @param {string} scaling - cell-gene-model.js SCALINGS
 * @returns {Object}
 */
export function scaleBox(record, scaling) {
    if (scaling === 'none' || scaling === 'group' || !(record.n > 0)) return record;
    const span = scaling === 'var' ? record.max - record.min : record.sd;
    if (!(span > 0)) {
        const zero = (xs) => xs.map((v) => (Number.isNaN(v) ? v : 0));
        return { ...record, min: 0, lower: 0, q1: 0, median: 0, q3: 0, upper: 0, max: 0, mean: 0, sd: 0, low: zero(record.low), high: zero(record.high) };
    }
    const a = 1 / span;
    return scaleRecord(record, a, -(scaling === 'var' ? record.min : record.mean) * a);
}

// --- the plot as a source of group-store values -------------------------------------------------------------------------

/** The stored recipe of a plot over cells: its plan. The same object while the plan is (the sources memoize by it). */
export const boxesRecipe = (plan) => ({ plan });

/**
 * The shape of a plot over cells (utils/group-sources.js): no grouping to read, so no upstream and no gate; its key is the plan's, and
 * what it asks the group store for is the boxes request.
 */
export function boxesShape() {
    return {
        normalize: (raw) => raw,
        sources: () => [],
        parts: () => [],
        hash: (resolved) => resolved.recipe.plan.key,
        need: (resolved, option, ctx, key) => ({ recipe: groupNeed({ request: boxesRequest(resolved.recipe.plan), key }) })
    };
}

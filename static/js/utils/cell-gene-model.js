/**
 * The numbers of the Cell-Gene Plot: every statistic, every scaling and every gene-set row, derived in the browser
 * from the moments the server sends (SHR-19, SHR-21, CXG-9, CXG-10, CXG-16, CXG-17, CXG-20). Changing the
 * statistic, the scaling or the colour map therefore costs no request.
 *
 * Pure and DOM-free, so Node tests hold it against scanpy (tests/data/oracle/dotplot_matrixplot.json, 1e-9 relative).
 * It writes no word the user reads: labels are passed in (`names`) by the panel, from utils/vocabulary.js.
 *
 * **Moments.** One feature in all groups is one Float64Array of `groups x 5`: `[n, sum, sumsq, nAbove, sumAbove]` per
 * group, the finite values only, as `feature_moments` of the group stream arrives (one slice of its block). `nAbove`
 * and `sumAbove` are taken at the feature's own `detect_above`, so the threshold lives in the request, not here.
 *
 * **Missing.** A value is NaN when a group has no cell to stand on (no finite value of that gene in it), and it is
 * never 0 (SHR-20). The one exception is the operator's P3: the mean of expressing cells of a group with cells but
 * none expressing is 0, as scanpy writes it, and `noExpressingCells` marks those so the hover and the CSV can say so.
 * That rule is written once, in `meanOfExpressing`.
 *
 * **Matrices** are `{values, rows, groups}` with `values[row * groups + group]`, Float64Array, NaN for missing.
 * A row is a gene, or one aggregated row of a section.
 */
import { csvField } from './csv-format.js';
import { VOCABULARY } from './vocabulary.js';
import { STATISTIC_IDS } from './cell-grouping.js';
import { limit } from './limits.js';

const W = VOCABULARY.cellGene;

/** Fields per group in a feature's moments. */
// export-unused-ok: consumed by X3a (it slices a feature out of the stream's moments block)
export const MOMENT_STRIDE = 5;
const N = 0;
const SUM = 1;
const SUMSQ = 2;
const N_ABOVE = 3;
const SUM_ABOVE = 4;

/**
 * Rounding in `sumsq / n - mean^2` is about 2e-16 of `sumsq / n`; a variance below this share of it is a constant
 * and its spread is 0, so a constant gene never gets a spread of 1e-8 from rounding and never divides by it.
 */
const FLAT = 1e-12;

/** The scalings of CXG-10, in the frozen schema's order. */
// export-unused-ok: consumed by X3a (the Scale select lists them)
export const SCALINGS = Object.freeze(['none', 'var', 'group', 'z_groups', 'z_pooled']);

/** The scalings that z-score the statistic (against the groups, or against all grouped cells). */
export const Z_SCALINGS = Object.freeze(['z_groups', 'z_pooled']);

/**
 * Whether a Scale option applies under a Color statistic (aggregation-unify-080 2.2): under z-score mean the colour is a
 * z-score already, so the two z Scale options would redraw the same picture under a second name. A statement of the model, not
 * of the select: the select disables the option with `reason`, and normalizeCellGene moves a stored one to None.
 * @returns {{ok: true}|{ok: false, reason: string}}
 */
export function scalingGrade(scaling, colorStat) {
    if (colorStat === 'zscore_mean' && Z_SCALINGS.includes(scaling)) return { ok: false, reason: W.scaleWhy.zscore };
    return { ok: true };
}

/**
 * The Cell-Gene Plot's modes, one row each (aggregation-unify-080.md 5.1.3). `channels` lists the measures the mode
 * draws (Color, Size); the control grid shows exactly those. A new mode is a row here, with nothing else to change in
 * the grid. The stored `value`s are the configuration's `mode`.
 */
export const MODE_INFO = Object.freeze([
    Object.freeze({ value: 'dots', label: 'Dots', channels: Object.freeze(['color', 'size']) }),
    Object.freeze({ value: 'heatmap', label: 'Heatmap', channels: Object.freeze(['color']) }),
    // Box, Violin and Swarm draw a line of the matrix as a distribution (cellgene-box-legend-083 A.2; 0.9.1 swarm): the Color measure only, called Value; 2D
    ...['box', 'violin', 'swarm'].map((value) => Object.freeze({ value, label: value[0].toUpperCase() + value.slice(1), channels: Object.freeze(['color']), channelLabel: Object.freeze({ color: 'Value' }), distribution: true }))
]);

/** Whether a mode draws the distribution of a line of the matrix (Box, Violin, Swarm) and not the matrix itself: its row's `distribution` flag. */
export const isDistributionMode = (mode) => MODE_INFO.some((m) => m.value === mode && m.distribution === true);

/** What one box holds (design A.2): the stored `boxes`; absent is the first. `available` is false while the server shape is not there (A6). */
export const BOX_ARRANGEMENTS = Object.freeze([['gene_groups', 'Gene, over groups'], ['group_genes', 'Group, over genes'], ['gene_cells', 'Gene, over cells'], ['group_cells', 'Group, over cells']]
    .map(([value, label]) => Object.freeze({ value, label })));
export const DEFAULT_BOXES = 'gene_groups';

/** The label a mode gives a channel (Box and Violin call Color "Value"), or `fallback`. */
export function channelLabelOf(mode, channel, fallback, info = MODE_INFO) {
    const row = info.find((m) => m.value === mode);
    return (row && row.channelLabel && row.channelLabel[channel]) || fallback;
}

/**
 * Whether a mode draws a channel, so whether the control grid shows that channel's row. An unknown mode shows nothing.
 * @param {string} mode - a MODE_INFO value
 * @param {string} channel - 'color' or 'size'
 * @param {ReadonlyArray<{value: string, channels: ReadonlyArray<string>}>} [info] - the registry (tests pass their own)
 * @returns {boolean}
 */
export function modeShowsChannel(mode, channel, info = MODE_INFO) {
    const row = info.find((m) => m.value === mode);
    return !!row && row.channels.includes(channel);
}

/**
 * The gene step of a one-row section that combines its gene rows (decision 40, one-row-ux-080.md): each gene's statistic
 * per group, exactly as the gene rows show it, then the mean, the sum or the mean of their z-scores across groups. Any
 * other gene step is a score method of the section's source: each cell is scored, then the channel's statistic is taken
 * over the group's cells.
 */
export const ROW_STEPS = Object.freeze(['rows_mean', 'rows_sum', 'rows_z']);

/** A new one-row section's gene step: the mean of its gene rows (the same as Color and Size, decision 40). */
export const DEFAULT_ROW_STEP = 'rows_mean';

/** Whether a gene step combines the gene rows (else it scores each cell). */
export const combinesRows = (step) => ROW_STEPS.includes(step);

/**
 * What a one-row section shows under each channel statistic (aggregation-unify-080.md 11.1): the set treated as one gene,
 * by one fixed rule per statistic. The ONE place a rule is chosen or added: `plan` is how it is computed, `ownScale` whether
 * it leaves the gene rows' colour bar or size legend. The tooltip's words are vocabulary.js rowStep.reading.
 *   - `rows`: the statistic of each gene, combined (`how`: `rows_mean` or `rows_sum`), over the up genes; no request beyond the gene rows;
 *     `downScore` names the score that stands in when the source has down genes (they cannot be combined from their rows);
 *   - `score`: the group mean of the source's score `method` (z-score mean, decision 43);
 *   - `any`: the share of cells expressing at least one up gene, the source's `fraction_of_genes` score at the channel's threshold (10.1a);
 *   - `count`: the group's size, no genes.
 */
export const ROW_RULE = Object.freeze({
    mean: Object.freeze({ plan: 'rows', how: 'rows_mean', downScore: 'mean', ownScale: false }),
    // the mean of the genes' differences is the difference of the means; with down genes it is the difference of the score's group means
    mean_vs_rest: Object.freeze({ plan: 'rows', how: 'rows_mean', downScore: 'mean', ownScale: false }),
    zscore_mean: Object.freeze({ plan: 'score', method: 'zscore_mean', ownScale: false }),
    fraction_of_cells: Object.freeze({ plan: 'any', ownScale: false }),
    mean_expressing: Object.freeze({ plan: 'rows', how: 'rows_mean', ownScale: false }),
    sum: Object.freeze({ plan: 'rows', how: 'rows_sum', ownScale: true }),
    sd: Object.freeze({ plan: 'rows', how: 'rows_mean', ownScale: false }),
    count: Object.freeze({ plan: 'count', ownScale: false })
});

/**
 * The rule a one-row section follows under a statistic: ROW_RULE's, with the set taken into account (a source with down genes
 * cannot be combined from its rows, so where the rule names a `downScore` that score stands in). The planner and the tooltip
 * ask here and never read ROW_RULE directly, so a setting that changes the rule (a panel-level one, later) changes it here.
 * @param {string} stat - the channel's statistic
 * @param {{down?: number}} [set] - the section's down genes in the dataset
 * @returns {{plan: string, how?: string, method?: string, ownScale: boolean, downMean?: boolean}}
 */
export function rowRule(stat, { down = 0 } = {}) {
    const rule = ROW_RULE[stat];
    if (down > 0 && rule.downScore) return { plan: 'score', method: rule.downScore, ownScale: rule.ownScale, downMean: true };
    return rule;
}

/**
 * Whether a one-row section reads no gene one by one under these channels (T-CAP, the way out of `genes_per_section`): each
 * channel's rule for the set is a score, the share expressing any gene, or the cell count, so the section's cost is one
 * feature whatever its number of genes, and the cap on the genes a section DRAWS does not apply. A height of its own reads
 * the genes (its mean over them), and a channel whose rule takes the genes' own statistics does too.
 * @param {{color: ?{stat: string}, size?: ?{stat: string}, height?: ?Object, down?: number}} channels
 * @returns {boolean}
 */
export function oneRowReadsNoGenes({ color, size = null, height = null, down = 0 }) {
    if (height) return false;
    return [color, size].filter(Boolean).every((spec) => ['count', 'score', 'any'].includes(rowRule(spec.stat, { down }).plan));
}

/** The statistics read at an expression threshold. */
const THRESHOLDED = Object.freeze(['fraction_of_cells', 'mean_expressing']);


// --- the statistics ---------------------------------------------------------------------------------------------

/** The mean of expressing cells; P3: 0 when no cell expresses (the caller has checked that a cell exists). */
function meanOfExpressing(nAbove, sumAbove) {
    return nAbove > 0 ? sumAbove / nAbove : 0;
}

/** Population SD (ddof 0) from the sums; 0 for a constant (see FLAT). */
function spreadOf(n, sum, sumsq) {
    const mean = sum / n;
    const meanSquare = sumsq / n;
    const variance = meanSquare - mean * mean;
    return variance <= FLAT * meanSquare ? 0 : Math.sqrt(variance);
}

/**
 * A fraction (0 to 1) as text: `digits` decimals, 2 in legends and ticks (`0.25`), 3 in hover (`0.342`); exactly 0 and 1 are
 * `0` and `1`, and one that the decimals would make 0 has two digits (`0.0002`); trailing zeros are dropped unless `keepZeros` (a table column, for alignment). Never a % sign.
 */
export function formatFraction(v, digits = 2, keepZeros = false) {
    if (!Number.isFinite(v)) return '';
    if (v === 0 || v === 1) return String(v);
    const text = v.toFixed(digits);
    return Number(text) === 0 ? String(Number(v.toPrecision(2))) : keepZeros ? text : text.replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '');
}

/** One statistic of one group from its five moments at `o`; NaN when the group has no value. */
function valueOf(stat, m, o) {
    const n = m[o + N];
    if (!(n > 0)) return NaN;
    switch (stat) {
        case 'zscore_mean':        // the moments are those of the z-scored gene (server transform zscore): a mean
        case 'mean': return m[o + SUM] / n;
        case 'fraction_of_cells': return m[o + N_ABOVE] / n;
        case 'mean_expressing': return meanOfExpressing(m[o + N_ABOVE], m[o + SUM_ABOVE]);
        case 'sum': return m[o + SUM];
        case 'sd': return spreadOf(n, m[o + SUM], m[o + SUMSQ]);
        default: throw new Error(`unknown statistic ${stat}`);
    }
}

/**
 * The cells of each group and of its rest, from the moments' counts. The rest of a group is every OTHER group of the reply
 * (every grouped cell shown, the groups the plot does not draw included).
 * @param {Float64Array} moments - groups x 5
 * @param {number} groups
 * @returns {{n: Float64Array, rest: Float64Array}}
 */
// export-unused-ok: the strip's Few cells and No rest tags (cell-gene.js) read the counts of each side
export function restCounts(moments, groups) {
    const n = new Float64Array(groups);
    let total = 0;
    for (let g = 0; g < groups; g++) { n[g] = moments[g * MOMENT_STRIDE + N]; total += n[g]; }
    return { n, rest: Float64Array.from(n, (v) => total - v) };
}

/**
 * Mean difference vs. rest (A5 P1): a group's mean minus the mean of every other group's cells. The universe is summed over
 * the groups of `moments` it is given; the Cell-Gene Plot gives it the groups that are on (utils/drawn-groups.js), so a group that
 * is turned off is in no rest. NaN
 * where the group or its rest has no cell with a value. No clip, no pseudocount; the layer's own units.
 * @param {Float64Array} moments - groups x 5, one feature
 * @param {number} groups
 * @returns {Float64Array}
 */
export function meanVsRest(moments, groups) {
    let nAll = 0;
    let sumAll = 0;
    for (let g = 0; g < groups; g++) { nAll += moments[g * MOMENT_STRIDE + N]; sumAll += moments[g * MOMENT_STRIDE + SUM]; }
    const out = new Float64Array(groups);
    for (let g = 0; g < groups; g++) {
        const n = moments[g * MOMENT_STRIDE + N];
        const sum = moments[g * MOMENT_STRIDE + SUM];
        const rest = nAll - n;
        out[g] = n >= 1 && rest >= 1 ? sum / n - (sumAll - sum) / rest : NaN;
    }
    return out;
}

/**
 * The groups a difference against so few cells mostly shows those cells: a group, or its rest, with fewer than `threshold`
 * cells (and more than none), over the groups of `moments`.
 * @param {Float64Array} moments - groups x 5 (the counts are read)
 * @param {number} groups
 * @param {number} threshold - the grouping's small-group threshold
 * @returns {number[]} group indices
 */
// export-unused-ok: the strip's Few cells tag (cell-gene.js)
export function fewCells(moments, groups, threshold) {
    const { n, rest } = restCounts(moments, groups);
    const out = [];
    for (let g = 0; g < groups; g++) {
        if ((n[g] > 0 && n[g] < threshold) || (rest[g] > 0 && rest[g] < threshold)) out.push(g);
    }
    return out;
}

/**
 * One statistic of one feature in every group.
 * @param {string} stat - zscore_mean, mean, fraction_of_cells, mean_expressing, sum, sd or count
 * @param {Float64Array|null} moments - groups x 5; null for `count`, which needs no feature
 * @param {number} groups
 * @param {Float64Array} [sizes] - the groups' cell counts, for `count`
 * @returns {Float64Array} one value per group, NaN where the group has no value
 */
// export-unused-ok: consumed by X3a (the cell-gene panel) and X4a (hover and drawing)
export function statisticColumn(stat, moments, groups, sizes) {
    if (!STATISTIC_IDS.includes(stat)) throw new Error(`unknown statistic ${stat}`);
    const out = new Float64Array(groups);
    if (stat === 'count') {
        if (!sizes || sizes.length !== groups) throw new Error('count needs the groups\' cell counts');
        out.set(sizes);
        return out;
    }
    if (stat === 'mean_vs_rest') return meanVsRest(moments, groups);
    for (let g = 0; g < groups; g++) out[g] = valueOf(stat, moments, g * MOMENT_STRIDE);
    return out;
}

/**
 * The groups whose value is the P3 zero: a mean of expressing cells over cells, none of which expresses. 1 where so.
 * Other statistics carry no such note (a mean of zeros is a measured 0).
 * @returns {Uint8Array}
 */
// export-unused-ok: consumed by X4a (hover text "no expressing cells") and X5 (the CSV note)
export function noExpressingCells(stat, moments, groups) {
    const out = new Uint8Array(groups);
    if (stat !== 'mean_expressing') return out;
    for (let g = 0; g < groups; g++) {
        const o = g * MOMENT_STRIDE;
        if (moments[o + N] > 0 && !(moments[o + N_ABOVE] > 0)) out[g] = 1;
    }
    return out;
}

/**
 * Whether a statistic can be computed on a layer of this kind (OD 8, SHR-27): fraction of cells and mean of expressing cells
 * cannot on a layer with negative values. `kind` is the `kind` of `/api/v1/data/matrix_kind`.
 * @returns {{available: true}|{available: false, reason: 'negative_values'}}
 */
// export-unused-ok: consumed by X3a (menus leave the statistic out, with the reason)
export function statisticAvailability(stat, kind) {
    if ((stat === 'fraction_of_cells' || stat === 'mean_expressing') && kind === 'signed') return { available: false, reason: 'negative_values' };
    return { available: true };
}

// --- the pooled reference and the scalings ----------------------------------------------------------------------

/**
 * The mean and SD of one gene over the cells that are in a group (OD 12), summed from the groups' moments. A cell
 * excluded for having no value, lying outside thresholds, `rest: 'exclude'` or being in a hidden small group is not in
 * a counted group, so it is not here.
 * @param {Float64Array} moments
 * @param {number} groups
 * @param {Uint8Array} [counted] - 1 for a group whose cells count; every group counts when absent
 * @returns {{mean: number, sd: number}} NaN when no counted cell has a value
 */
// export-unused-ok: consumed by X3a (it builds the references that `scale` takes for z_pooled)
export function pooledReference(moments, groups, counted) {
    let n = 0;
    let sum = 0;
    let sumsq = 0;
    for (let g = 0; g < groups; g++) {
        if (counted && !counted[g]) continue;
        const o = g * MOMENT_STRIDE;
        n += moments[o + N];
        sum += moments[o + SUM];
        sumsq += moments[o + SUMSQ];
    }
    if (!(n > 0)) return { mean: NaN, sd: NaN };
    return { mean: sum / n, sd: spreadOf(n, sum, sumsq) };
}

const isFlat = (lo, hi) => hi - lo <= FLAT * Math.max(Math.abs(lo), Math.abs(hi));

/** Min to max over the entries `first, first + step, ...` (`count` of them), written into `out`; flat gives 0. */
function minToMax(values, out, first, step, count) {
    let lo = Infinity;
    let hi = -Infinity;
    for (let k = 0, i = first; k < count; k++, i += step) {
        const v = values[i];
        if (v < lo) lo = v;
        if (v > hi) hi = v;
    }
    const flat = isFlat(lo, hi);
    for (let k = 0, i = first; k < count; k++, i += step) {
        const v = values[i];
        out[i] = Number.isNaN(v) ? NaN : flat ? 0 : (v - lo) / (hi - lo);
    }
}

/** z-score of one row's groups against their own mean and population SD, flat gives 0. */
function zAcrossGroups(values, out, first, count) {
    let n = 0;
    let sum = 0;
    let lo = Infinity;
    let hi = -Infinity;
    for (let g = 0; g < count; g++) {
        const v = values[first + g];
        if (Number.isNaN(v)) continue;
        n += 1;
        sum += v;
        if (v < lo) lo = v;
        if (v > hi) hi = v;
    }
    const mean = sum / n;
    let sd = 0;
    if (n > 0 && !isFlat(lo, hi)) {
        let squares = 0;
        for (let g = 0; g < count; g++) {
            const v = values[first + g];
            if (!Number.isNaN(v)) squares += (v - mean) * (v - mean);
        }
        sd = Math.sqrt(squares / n);
    }
    for (let g = 0; g < count; g++) {
        const v = values[first + g];
        out[first + g] = Number.isNaN(v) ? NaN : sd === 0 ? 0 : (v - mean) / sd;
    }
}

/**
 * A matrix under one of the scalings of CXG-10. Groups with no value are skipped in every minimum, maximum, mean and
 * SD and stay missing; a constant row or column gives 0; the SD is the population SD; nothing is clipped. Returns a new
 * array and leaves `matrix` alone.
 * @param {{values: Float64Array, rows: number, groups: number}} matrix
 * @param {string} scaling - one of SCALINGS
 * @param {{mean: number, sd: number}[]} [references] - per row, for `z_pooled` (pooledReference of that gene)
 * @returns {Float64Array}
 */
// export-unused-ok: consumed by X3a (the model behind the Scale select) and X4a (drawing)
export function scale(matrix, scaling, references) {
    if (!SCALINGS.includes(scaling)) throw new Error(`unknown scaling ${scaling}`);
    const { values, rows, groups } = matrix;
    const out = new Float64Array(values.length);
    if (scaling === 'none') {
        out.set(values);
    } else if (scaling === 'var') {
        for (let r = 0; r < rows; r++) minToMax(values, out, r * groups, 1, groups);
    } else if (scaling === 'group') {
        for (let g = 0; g < groups; g++) minToMax(values, out, g, groups, rows);
    } else if (scaling === 'z_groups') {
        for (let r = 0; r < rows; r++) zAcrossGroups(values, out, r * groups, groups);
    } else {
        if (!references || references.length !== rows) throw new Error('z_pooled needs the pooled reference of every row');
        for (let r = 0; r < rows; r++) {
            const { mean, sd } = references[r];
            for (let g = 0; g < groups; g++) {
                const v = values[r * groups + g];
                out[r * groups + g] = Number.isNaN(v) || Number.isNaN(sd) ? NaN : sd === 0 ? 0 : (v - mean) / sd;
            }
        }
    }
    return out;
}

// --- gene-set rows (SHR-21, decision 40) ------------------------------------------------------------------------

/**
 * The one value per group of a one-row section that combines its gene rows: each gene's `stat` per group (what its gene
 * row shows), then over the genes:
 * - `rows_mean`: the mean of the genes with a value in that group;
 * - `rows_sum`: their sum; under fraction of cells the sum of the genes' fractions, the expected number of the set's genes
 *   expressed in a cell (decision 40: "Genes expressed per cell");
 * - `rows_z`: each gene row as a z-score across the groups (population SD, a flat row 0), then the mean.
 * A gene with no value in a group is skipped there; a group where no gene has one is missing (NaN, never 0).
 * @param {string} step - one of ROW_STEPS
 * @param {string} stat - the channel's statistic (not count: that row is the groups' sizes)
 * @param {Float64Array[]} input - the genes' moments, one per gene
 * @param {number} groups
 * @returns {Float64Array}
 */
export function combineRows(step, stat, input, groups) {
    if (!combinesRows(step)) throw new Error(`${step} does not combine gene rows`);
    if (!Array.isArray(input)) throw new Error(`${step} needs the genes' moments`);
    const total = new Float64Array(groups);
    const seen = new Uint32Array(groups);
    const column = new Float64Array(groups);
    for (const moments of input) {
        if (stat === 'mean_vs_rest') column.set(meanVsRest(moments, groups));
        else for (let g = 0; g < groups; g++) column[g] = valueOf(stat, moments, g * MOMENT_STRIDE);
        if (step === 'rows_z') zAcrossGroups(column, column, 0, groups);
        for (let g = 0; g < groups; g++) {
            const v = column[g];
            if (Number.isNaN(v)) continue;
            total[g] += v;
            seen[g] += 1;
        }
    }
    const out = new Float64Array(groups);
    for (let g = 0; g < groups; g++) out[g] = seen[g] === 0 ? NaN : step === 'rows_sum' ? total[g] : total[g] / seen[g];
    return out;
}

// --- limits (CXG-17) --------------------------------------------------------------------------------------------

/**
 * Whether the matrix may be requested (CXG-17): at most `genes_per_section` genes in a section (2,000 by default),
 * `matrix_values` cells of the drawn matrix (groups x rows) and `matrix_values` values the server accumulates (groups
 * x planned features; 400,000 by default). The limits are the server's, read when asked (utils/limits.js). A gene read
 * on two layers, or at two thresholds, is two features (finding 9), so the second limit is reached first when Color
 * and Size read differently.
 * @param {{groups: number, sections: {rows: number, genes: number}[], features?: number}} shape - `rows` is what the
 *   section draws; `features` the distinct features the request carries (sections.js planFeatures)
 * @returns {{ok: true}|{ok: false, reason: 'too_many_genes', section: number, count: number, limit: number}
 *   |{ok: false, reason: 'matrix_too_large'|'too_many_values', count: number, limit: number}}
 */
// export-unused-ok: consumed by X3a (nothing is requested above the limit, and the panel says which number to reduce)
export function matrixLimits({ groups, sections, features = 0 }) {
    const perSection = limit('genes_per_section');
    for (let s = 0; s < sections.length; s++) {
        if (sections[s].genes > perSection) {
            return { ok: false, reason: 'too_many_genes', section: s, count: sections[s].genes, limit: perSection };
        }
    }
    const values = limit('matrix_values');
    const rows = sections.reduce((a, s) => a + s.rows, 0);
    if (rows * groups > values) return { ok: false, reason: 'matrix_too_large', count: rows * groups, limit: values };
    if (features * groups > values) return { ok: false, reason: 'too_many_values', count: features * groups, limit: values };
    return { ok: true };
}

/**
 * The limits of a Box or Violin the server makes (above the matrix limit): the groups; `genes_per_section` for a box per gene (a
 * box per group holds as many genes as the section has); and, when the server holds the rows x groups matrix (a box per group, or
 * the 0 to 1 per group scale), `box_values` (A7b, cellgene-box-legend-083.md A.0).
 * @param {{groups: number, sections: Array<{rows: number, genes: number}>, arrangement: string, scaling: string}} shape
 * @returns {{ok: true}|{ok: false, reason: string, count?: number, limit: number, section?: number, groups?: number, rows?: number}}
 */
export function boxLimits({ groups, sections, arrangement, scaling }) {
    const maxGroups = limit('groups');
    if (groups > maxGroups) return { ok: false, reason: 'too_many_groups', count: groups, limit: maxGroups };
    if (arrangement !== 'group_genes') {
        const perSection = limit('genes_per_section');
        for (let s = 0; s < sections.length; s++) {
            if (sections[s].genes > perSection) return { ok: false, reason: 'too_many_genes', section: s, count: sections[s].genes, limit: perSection };
        }
    }
    if (arrangement === 'group_genes' || scaling === 'group') {
        const rows = sections.reduce((a, s) => a + s.rows, 0);
        const held = limit('box_values');
        if (rows * groups > held) return { ok: false, reason: 'box_values', count: rows * groups, limit: held, groups, rows };
    }
    return { ok: true };
}

/**
 * The ways out of a matrix over `matrix_values` (T-CAP, aggregation-unify-080.md 14.8), each one ordinary edit of the plot,
 * and only those after which the matrix would be within its limits (checked with `matrixLimits`, on the counts known):
 *  - `{kind: 'one_row', section}`: show a section as one row (its genes combined), the one that frees the most rows;
 *  - `{kind: 'remove', section}`: remove a section, the smallest whose removal is enough.
 * Empty for a plot over another limit (a time, the values the server accumulates, a gene count) or where no single edit is
 * enough: the notice then says the limit and leaves the choice to the user.
 * @param {{groups: number, features?: number, sections: Array<{rows: number, genes: number, oneRow?: boolean}>}} shape
 * @returns {Array<{kind: 'one_row'|'remove', section: number}>}
 */
export function matrixWaysOut({ groups, sections, features = 0 }) {
    const now = matrixLimits({ groups, sections, features });
    if (now.ok || now.reason !== 'matrix_too_large') return [];
    const fits = (edited) => matrixLimits({ groups, sections: edited, features }).ok;
    const ways = [];
    const folded = sections.map((s, i) => ({ i, freed: s.rows - 1, ok: !s.oneRow && s.rows > 1
        && fits(sections.map((t, k) => (k === i ? { ...t, rows: 1 } : t))) })).filter((c) => c.ok).sort((a, b) => b.freed - a.freed || a.i - b.i);
    if (folded.length) ways.push({ kind: 'one_row', section: folded[0].i });
    if (sections.length > 1) {
        const removable = sections.map((s, i) => ({ i, rows: s.rows, ok: fits(sections.filter((_, k) => k !== i)) }))
            .filter((c) => c.ok).sort((a, b) => a.rows - b.rows || a.i - b.i);
        if (removable.length) ways.push({ kind: 'remove', section: removable[0].i });
    }
    return ways;
}

/**
 * The ways out of a Box or Violin over `box_values` (A7b): as matrixWaysOut, each one ordinary edit after which `boxLimits` is satisfied.
 * @param {{groups: number, sections: Array<{rows: number, genes: number, oneRow?: boolean}>, arrangement: string, scaling: string}} shape
 * @returns {Array<{kind: 'one_row'|'remove', section: number}>}
 */
export function boxWaysOut({ groups, sections, arrangement, scaling }) {
    const now = boxLimits({ groups, sections, arrangement, scaling });
    if (now.ok || now.reason !== 'box_values') return [];
    const fits = (edited) => boxLimits({ groups, sections: edited, arrangement, scaling }).ok;
    const ways = [];
    const folded = sections.map((s, i) => ({ i, freed: s.rows - 1, ok: !s.oneRow && s.rows > 1
        && fits(sections.map((t, k) => (k === i ? { ...t, rows: 1 } : t))) })).filter((c) => c.ok).sort((a, b) => b.freed - a.freed || a.i - b.i);
    if (folded.length) ways.push({ kind: 'one_row', section: folded[0].i });
    if (sections.length > 1) {
        const removable = sections.map((s, i) => ({ i, rows: s.rows, ok: fits(sections.filter((_, k) => k !== i)) }))
            .filter((c) => c.ok).sort((a, b) => a.rows - b.rows || a.i - b.i);
        if (removable.length) ways.push({ kind: 'remove', section: removable[0].i });
    }
    return ways;
}

/**
 * How often the request reads each gene: `reads` gene features over `genes` distinct genes, and why a gene is read more
 * than once: on different `layers`, or at different `thresholds` of one layer (null when each gene is read once).
 * @param {Array<{kind: string, name?: string, layer?: string, detect_above?: number}>} wires - the request's features
 * @returns {{genes: number, reads: number, cause: ('layers'|'thresholds'|null)}}
 */
export function geneReads(wires) {
    const layersOf = new Map();
    let reads = 0;
    for (const w of wires) {
        if (w.kind !== 'gene') continue;
        reads++;
        if (!layersOf.has(w.name)) layersOf.set(w.name, new Set());
        layersOf.get(w.name).add(w.layer);
    }
    const genes = layersOf.size;
    if (reads <= genes) return { genes, reads, cause: null };
    for (const set of layersOf.values()) if (set.size > 1) return { genes, reads, cause: 'layers' };
    return { genes, reads, cause: 'thresholds' };
}

// --- CSV (CXG-20) -----------------------------------------------------------------------------------------------

/**
 * A column's header: statistic (with its threshold when it uses one), layer and scaling, with the section first for a section's own aggregated quantity,
 * which is named by its `label` (an aggregation has no statistic of its own).
 * @param {{stat?: string, label?: string, layer?: string, detectAbove?: number, scaling: string, section?: string}} column
 */
// export-unused-ok: consumed by X4a (colour bar and legend titles name statistic, layer and scaling the same way)
export function columnHeader({ stat, label, layer, detectAbove, scaling, section }) {
    const parts = [];
    if (section) parts.push(section);
    // a thresholded statistic names its threshold, so two thresholds stay two columns apart (WP-4)
    const thresholded = !label && THRESHOLDED.includes(stat) && typeof detectAbove === 'number' && Number.isFinite(detectAbove);
    parts.push(thresholded ? `${W.statistic[stat]} (> ${detectAbove})` : label || W.statistic[stat]);
    if (layer) parts.push(layer);
    parts.push(W.scaled[scaling]);
    return parts.join(' · ');
}

const figure = (v) => (Number.isFinite(v) ? String(v) : '');

/**
 * The matrix in long form, as text fields: the header, then one row per matrix row and group, one column per
 * statistic, a missing value an empty field. A column whose `noExpressing` flags a cell adds a final note column saying
 * so (P3). The CSV and Show as table are these rows (one column specification). When a row is a one-row section
 * (decision 40), "Color: genes combined by" (and Size's) say its gene step, after the cells; a statistic column's
 * header is the cell step.
 * @param {{groups: {label: string, n: number}[], rows: {section: string, label: string, combined?: {color?: string, size?: string}}[],
 *   columns: {stat?: string, label?: string, layer?: string, detectAbove?: number, scaling: string, section?: string, values: Float64Array,
 *   noExpressing?: Uint8Array}[]}} table - `values[row * groups + group]`
 * @returns {string[][]}
 */
export function longRows({ groups, rows, columns }) {
    const noted = columns.some((c) => c.noExpressing);
    const channels = ['color', 'size'].filter((which) => rows.some((row) => row.combined && row.combined[which]));
    const head = [W.csv.section, W.csv.row, W.csv.group, W.csv.cells, ...channels.map((which) => W.csv.genesCombined[which]), ...columns.map(columnHeader)];
    if (noted) head.push(W.csv.note);
    const out = [head];
    for (let r = 0; r < rows.length; r++) {
        const combined = channels.map((which) => (rows[r].combined && rows[r].combined[which]) || '');
        for (let g = 0; g < groups.length; g++) {
            const i = r * groups.length + g;
            const fields = [rows[r].section, rows[r].label, groups[g].label, String(groups[g].n), ...combined, ...columns.map((c) => figure(c.values[i]))];
            if (noted) fields.push(columns.some((c) => c.noExpressing && c.noExpressing[i]) ? W.noExpressingCells : '');
            out.push(fields);
        }
    }
    return out;
}

/** The fields of a long row that are names (section, row, group), written as text in the CSV. */
const NAME_FIELDS = 3;

/**
 * longRows as CSV text: a name that looks like a formula is kept as written (csv-format.js csvField).
 * @param {Parameters<typeof longRows>[0]} table
 * @returns {string}
 */
export function longCsv(table) {
    const lines = longRows(table).map((fields, k) => fields.map((f, j) => csvField(f, { text: k > 0 && j < NAME_FIELDS })).join(','));
    return `${lines.join('\n')}\n`;
}

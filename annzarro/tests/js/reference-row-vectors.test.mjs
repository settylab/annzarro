/**
 * The four one-row rules that take group_statistic's arithmetic (row.zscore_mean, row.fraction_of_cells, row.count, row.downMean; N7) as a
 * vector file: a one-row section of the Cell-Gene Plot as the page computes it, over small fixtures that reach the edges. The Python reference
 * (annzarro/agent/plotspec/reference/stats.py group_statistic) is held to annzarro/tests/data/reference_row_vectors.json by
 * annzarro/tests/agent/plotspec/test_reference_stats.py.
 *
 * What runs is the page's own code, nothing re-implemented: normalizeCellGene, addSection and setSectionRows build the configuration;
 * planFeatures (panels/cell-gene/sections.js) names the features the one row reads, by rowRule (utils/cell-gene-model.js ROW_RULE); buildMatrix
 * (the same file) reads their moments through statisticColumn and gives the row's values. sections.js imports without a DOM, so nothing of
 * the page is stubbed.
 *
 * WRITER GLUE, the only parts that are this file's own:
 *   - `scoreRecipe`, the callback the panel supplies to planFeatures: it returns a recipe naming the method, layer and (for the "any gene"
 *     recipe) the threshold, as the panel's does, with no signature behind it;
 *   - `momentsOf`, the group store: it answers a feature's key with the fixture's moments of that feature (the score method, and for the "any
 *     gene" recipe the threshold it was asked at), so a rule that reads the wrong feature or the wrong threshold reads other numbers;
 *   - a group turned off is left out of `groups` and of every moments table before buildMatrix, as the panel does (utils/drawn-groups.js);
 *   - the fixture moments themselves, written by hand (a score's moments are the server's; here they are inputs), except the
 *     `fraction_of_genes` moments of the case 'shares between 0 and 1', which `fractionMoments` derives from raw per-cell gene values by the
 *     "any gene" recipe's definition (a gene counts in a cell when its value is above the threshold; the score is the share of the genes
 *     that count; the moments are [n, sum, sumsq, n_above, sum_above] of the score over the group's cells, `above` 0, strict). That is
 *     writer glue too (the server's own moments are not run here); its consequence is stated, not hidden: a share is never negative, so
 *     SUM == SUM_ABOVE in those rows, while SUM != N_ABOVE and n != SUM, which is what tells `SUM/n` from `N_ABOVE/n`.
 *
 * A vector keeps: the channel and statistic, the feature the page read (`read`: score method, layer, the `above` of the score's own moments,
 * and the recipe's detect_above for the "any gene" recipe), every candidate feature's moments (`features`, so a test can pick the feature the
 * rule names and see another fail), the sizes, and the row's values as the page gave them. NaN is written as null.
 * Rewrite the file after a deliberate change with `UPDATE_VECTORS=1 node --test annzarro/tests/js/reference-row-vectors.test.mjs`.
 *
 * Run:  node --test annzarro/tests/js/reference-row-vectors.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const { normalizeCellGene, addSection, setSectionRows, planFeatures, buildMatrix } = await import('../../../static/js/panels/cell-gene/sections.js');
const { rowRule } = await import('../../../static/js/utils/cell-gene-model.js');

const FILE = new URL('../data/reference_row_vectors.json', import.meta.url);
const nums = (a) => Array.from(a, (v) => (Number.isNaN(v) ? null : v));
const EMPTY = [0, 0, 0, 0, 0];
const NA = NaN;

/** The four rules: the channel statistic the page is given, and how many of the section's genes are down genes. */
const RULES = [
    { rule: 'row.zscore_mean', stat: 'zscore_mean', down: 0 },
    { rule: 'row.fraction_of_cells', stat: 'fraction_of_cells', down: 0 },
    { rule: 'row.count', stat: 'count', down: 0 },
    { rule: 'row.downMean', stat: 'mean', down: 2 }
];

/** The thresholds a channel is read at: 0, and a channel's own. */
const THRESHOLDS = [0, 0.5];

/**
 * Fixtures. `sizes` are the groups' cell counts (the reply's `n`); `features` are the moments, [n, sum, sumsq, n_above, sum_above] per group, of
 * each candidate feature: the score's z-score mean and mean, and `fraction_of_genes` at each threshold (n_above counts the cells with the score
 * above 0, i.e. expressing at least one gene at that threshold). `off`: group indices turned off.
 */
/** Writer glue: [n, sum, sumsq, n_above, sum_above] of the share of genes above `threshold`, over the cells (rows of gene values) of a group. */
function fractionMoments(cells, threshold) {
    const shares = cells.map((genes) => genes.filter((x) => x > threshold).length / genes.length);
    const above = shares.filter((x) => x > 0);
    const add = (a, f) => a.reduce((t, x) => t + f(x), 0);
    return [shares.length, add(shares, (x) => x), add(shares, (x) => x * x), above.length, add(above, (x) => x)];
}
/** Raw gene values per cell (three genes) of four groups: shares strictly between 0 and 1, a group with none above, cells without a value (sizes). */
const SHARE_CELLS = [
    [[1, 0, 0], [2, 1, 0], [0, 0, 0], [3, 2, 1], [0.4, 0.6, 0], [0, 0, 0.7]],
    [[0, 0, 0], [0.2, 0, 0], [5, 5, 5], [0, 1, 0]],
    [[0.9, 0.9, 0], [0, 0, 0], [0, 0, 0], [2, 0, 0], [0, 0, 0.1]],
    [[0, 0, 0], [0, 0, 0], [0, 0, 0]]
];

const CASES = [
    { name: 'four groups, cells without a value in the first two (n below the size)', sizes: [12, 9, 6, 5], off: [],
        features: {
            zscore_mean: [[10, 2.5, 9, 6, 4.1], [8, -4, 12, 2, 0.9], [6, 0, 6, 3, 2], [5, 1.5, 5, 3, 2]],
            mean: [[10, 12, 20, 8, 11], [8, 6, 8, 5, 6], [6, 3, 4, 2, 2.5], [5, 2.5, 3, 2, 2]],
            'fraction_of_genes@0': [[10, 9, 8.5, 9, 9], [8, 4, 2.5, 4, 4], [6, 6, 6, 6, 6], [5, 0, 0, 0, 0]],
            'fraction_of_genes@0.5': [[10, 6, 5, 6, 6], [8, 2, 1, 2, 2], [6, 5, 5, 5, 5], [5, 1, 1, 1, 1]]
        } },
    { name: 'a one-row section with one group', sizes: [7], off: [],
        features: {
            zscore_mean: [[7, 3.5, 6, 4, 3]], mean: [[7, 14, 40, 5, 12]],
            'fraction_of_genes@0': [[7, 3, 2, 3, 3]], 'fraction_of_genes@0.5': [[7, 1, 1, 1, 1]]
        } },
    { name: 'groups with no cell, and a group with cells and no value', sizes: [0, 5, 4, 3], off: [],
        features: {
            zscore_mean: [EMPTY, EMPTY, [4, 1, 3, 2, 1.5], [3, -1.5, 2, 1, 0.5]],
            mean: [EMPTY, EMPTY, [4, 6, 12, 3, 5], [3, 0, 2, 0, 0]],
            'fraction_of_genes@0': [EMPTY, EMPTY, [4, 2, 1, 2, 2], [3, 0, 0, 0, 0]],
            'fraction_of_genes@0.5': [EMPTY, EMPTY, [4, 1, 1, 1, 1], [3, 0, 0, 0, 0]]
        } },
    { name: 'NaN moments: a group whose sums are NaN has no mean, and its fraction reads the counts', sizes: [4, 4, 4], off: [],
        features: {
            zscore_mean: [[4, NA, NA, 2, NA], [4, 2, 5, 2, 3], [4, NA, 3, NA, NA]],
            mean: [[4, NA, NA, 2, NA], [4, 8, 20, 3, 7], [4, 4, NA, 1, 4]],
            'fraction_of_genes@0': [[4, NA, NA, 2, NA], [4, 3, 3, 3, 3], [4, 2, 1, NA, 2]],
            'fraction_of_genes@0.5': [[4, NA, NA, 1, NA], [4, 2, 2, 2, 2], [4, 1, 1, NA, 1]]
        } },
    { name: 'a group turned off is not one of the groups the row is read over', sizes: [6, 6, 6, 6], off: [2],
        features: {
            zscore_mean: [[6, 3, 9, 4, 4], [6, -3, 9, 2, 1], [6, 60, 700, 6, 60], [6, 0, 6, 3, 2]],
            mean: [[6, 9, 20, 5, 9], [6, 12, 30, 5, 12], [6, 600, 61000, 6, 600], [6, 3, 4, 2, 3]],
            'fraction_of_genes@0': [[6, 5, 4, 5, 5], [6, 3, 2, 3, 3], [6, 6, 6, 6, 6], [6, 1, 1, 1, 1]],
            'fraction_of_genes@0.5': [[6, 4, 3, 4, 4], [6, 2, 1, 2, 2], [6, 6, 6, 6, 6], [6, 0, 0, 0, 0]]
        } },
    { name: 'a constant group (every cell has the one score)', sizes: [4, 5], off: [],
        features: {
            zscore_mean: [[4, 8, 16, 4, 8], [5, 0, 5, 2, 1.5]],
            mean: [[4, 8, 16, 4, 8], [5, 10, 30, 4, 9]],
            'fraction_of_genes@0': [[4, 4, 4, 4, 4], [5, 0, 0, 0, 0]],
            'fraction_of_genes@0.5': [[4, 4, 4, 4, 4], [5, 0, 0, 0, 0]]
        } },
    { name: 'shares between 0 and 1: sum, cells above and n all differ (derived from cells by the any-gene recipe)', sizes: [6, 4, 7, 3], off: [],
        features: {
            zscore_mean: [[6, 1.2, 7, 4, 2.2], [4, -0.8, 3, 1, 0.4], [5, 0.5, 4, 2, 1.7], [3, 0, 0, 0, 0]],
            mean: [[6, 4.5, 20, 6, 4.5], [4, 3.2, 9, 3, 3.2], [5, 1.4, 3, 3, 1.4], [3, 0, 0, 0, 0]],
            'fraction_of_genes@0': SHARE_CELLS.map((cells) => fractionMoments(cells, 0)),
            'fraction_of_genes@0.5': SHARE_CELLS.map((cells) => fractionMoments(cells, 0.5))
        } }
];

/**
 * One case under one rule, one channel and one threshold: the page's plan and matrix over a one-row section. Returns the vector.
 * @param {'color'|'size'} channel - Color, or Size under a count Color (so that the row's other channel reads nothing)
 */
function vector(c, r, channel, threshold) {
    const genes = r.down ? ['G1', 'G2', 'D1', 'D2'] : ['G1', 'G2', 'G3'];
    let cfg = normalizeCellGene({ mode: 'box' }).config;
    cfg = addSection(cfg, 'sig');
    cfg = setSectionRows(cfg, 0, 'set');
    const feature = (recipe) => (recipe.anyGene ? `${recipe.method}@${recipe.detect_above}` : recipe.method);
    // writer glue: the panel's scoreRecipe, without a signature behind it
    const scoreRecipe = (column, layer, extra = null) => ({ method: column, input: layer, ...(extra && extra.anyGene ? { anyGene: true, detect_above: extra.detect_above } : {}) });
    const entry = { section: cfg.sections[0], genes, down: r.down, title: 'S', scoreRecipe };
    const spec = { stat: r.stat, layer: 'X', detect_above: threshold };
    const colour = channel === 'color' ? spec : { stat: 'count', layer: 'X' };
    const size = channel === 'size' ? spec : null;
    const plan = planFeatures({ sections: [entry], color: colour, size });
    const part = plan.rows[0][channel];
    const wire = part.key === undefined ? null : plan.features.find((f) => f.key === part.key).wire;
    // writer glue: the group store, and the groups left on
    const on = c.sizes.map((_, g) => g).filter((g) => !c.off.includes(g));
    const flat = (rows) => Float64Array.from(on.flatMap((g) => rows[g]));
    const momentsOf = (key) => {
        const w = plan.features.find((f) => f.key === key).wire;
        return w.kind === 'score' ? flat(c.features[feature(w.recipe)]) : null;
    };
    const groups = on.map((g) => ({ n: c.sizes[g] }));
    const config = { mode: size ? 'dots' : 'heatmap', color: colour, size, scale: 'none' };
    const built = buildMatrix(plan, momentsOf, groups, config);
    const values = channel === 'color' ? built.color.raw : built.size.values;
    return {
        rule: r.rule, case: c.name, channel, stat: r.stat, down: r.down, channel_threshold: threshold, off: c.off,
        read: wire && { kind: wire.kind, column: wire.column, layer: wire.layer, above: wire.above, recipe_method: wire.recipe.method,
            any_gene: wire.recipe.anyGene === true, recipe_detect_above: wire.recipe.detect_above === undefined ? null : wire.recipe.detect_above },
        step: part.step.genes, sizes: groups.map((g) => g.n),
        features: Object.fromEntries(Object.entries(c.features).map(([k, rows]) => [k, on.map((g) => nums(rows[g]))])),
        values: nums(values)
    };
}

const compute = () => ({
    _comment: 'Written by annzarro/tests/js/reference-row-vectors.test.mjs from the page\'s planFeatures and buildMatrix over a one-row section; do not edit.',
    rules: RULES.map((r) => r.rule),
    vectors: CASES.flatMap((c) => RULES.flatMap((r) => ['color', 'size'].flatMap((channel) => THRESHOLDS.map((t) => vector(c, r, channel, t)))))
});

test('the one-row rule vectors are what the page computes', () => {
    const now = compute();
    if (process.env.UPDATE_VECTORS) fs.writeFileSync(FILE, JSON.stringify(now, null, 1) + '\n');
    assert.deepEqual(JSON.parse(fs.readFileSync(FILE, 'utf8')), JSON.parse(JSON.stringify(now)));
});

test('each rule reads the feature the reference is told to read: the stat, the score method and the threshold', () => {
    const now = compute();
    const by = (rule) => now.vectors.filter((v) => v.rule === rule);
    for (const v of by('row.zscore_mean')) {
        assert.deepEqual([v.step, v.read.column, v.read.above, v.read.any_gene, v.read.recipe_detect_above], ['zscore_mean', 'zscore_mean', 0, false, null]);
    }
    for (const v of by('row.downMean')) {
        assert.deepEqual([v.step, v.read.column, v.read.above, v.read.any_gene, v.read.recipe_detect_above], ['mean', 'mean', 0, false, null]);
    }
    for (const v of by('row.fraction_of_cells')) {
        // the channel's threshold is the recipe's (which genes count as expressed); the score's own moments count the cells above 0
        assert.deepEqual([v.step, v.read.column, v.read.above, v.read.any_gene, v.read.recipe_detect_above], ['any', 'fraction_of_genes', 0, true, v.channel_threshold]);
    }
    for (const v of by('row.count')) assert.deepEqual([v.step, v.read], ['count', null]);
    // without down genes the same statistic is not a score at all: the rows rule, so row.downMean is only the down-gene case
    assert.equal(rowRule('mean', { down: 0 }).plan, 'rows');
    assert.equal(rowRule('mean', { down: 2 }).plan, 'score');
    assert.equal(rowRule('mean', { down: 2 }).downMean, true);
});

test('the vectors reach the edges the rules are about', () => {
    const now = compute();
    const of = (rule) => now.vectors.filter((v) => v.rule === rule);
    for (const rule of now.rules) {
        assert.ok(of(rule).length > 0, `no vector for ${rule}`);
        assert.ok(of(rule).some((v) => v.sizes.length === 1), `${rule}: a one-row section with one group`);
        assert.ok(of(rule).some((v) => v.off.length > 0), `${rule}: a group turned off`);
        assert.ok(of(rule).some((v) => v.channel === 'size') && of(rule).some((v) => v.channel === 'color'), `${rule}: both channels`);
    }
    assert.ok(of('row.count').every((v) => !v.values.includes(null)), 'a count is never missing, an empty group is 0');
    assert.ok(of('row.count').some((v) => v.values.includes(0)), 'a group with no cell counts 0');
    assert.ok(of('row.count').some((v) => v.values.some((x, g) => x !== v.features.mean[g][0])), 'the count is the size, not the moments\' n');
    for (const rule of ['row.zscore_mean', 'row.fraction_of_cells', 'row.downMean']) {
        assert.ok(of(rule).some((v) => v.values.includes(null)), `${rule}: a group with no value is NaN`);
        assert.ok(of(rule).some((v) => v.case.startsWith('NaN moments') && v.values.includes(null)), `${rule}: NaN moments`);
    }
    // the threshold decides which feature the fraction reads, and the two features give different values
    const fraction = of('row.fraction_of_cells').filter((v) => v.case.startsWith('four groups') && v.channel === 'color');
    assert.equal(fraction.length, 2);
    assert.notDeepEqual(fraction[0].values, fraction[1].values);
    // the rules read different features: no two rules' values coincide on the first case
    const first = (rule) => of(rule).find((v) => v.case.startsWith('four groups') && v.channel === 'color' && v.channel_threshold === 0).values;
    assert.notDeepEqual(first('row.zscore_mean'), first('row.downMean'));
});

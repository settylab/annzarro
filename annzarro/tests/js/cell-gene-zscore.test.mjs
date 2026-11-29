/**
 * Z-score mean as a statistic of a cell group (design aggregation-unify-080, section 2, package S2).
 *
 *   - A gene row under Color z-score mean asks the server for the gene's z-score (`transform: 'zscore', clip: 10`), a
 *     feature of its own beside the raw one.
 *   - A one-row section under it is always the source's z-score mean score: ONE score feature, the same feature (key,
 *     quantity id, name) as a mean Color with the row overridden to z-score mean.
 *   - Every other gene step of the row is disabled with the reason; Size cannot be z-score mean (a sign), nor can a Gene
 *     Plot's cell group yet; the two z-scores of Scale are disabled under it (the colour already is one).
 *   - A gene with no spread has no value (status constant), never 0.
 *
 * Run:  node --test annzarro/tests/js/cell-gene-zscore.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import {
    normalizeCellGene, addSection, setSectionRows, planFeatures, buildMatrix, rowQuantity, rowReading,
} from '../../../static/js/panels/cell-gene/sections.js';
import { statisticColumn, scalingGrade, MOMENT_STRIDE } from '../../../static/js/utils/cell-gene-model.js';
import { STATISTIC_INFO, statisticChoices, statisticGrade } from '../../../static/js/utils/group-statistics.js';
import { STATISTIC_IDS } from '../../../static/js/utils/cell-grouping.js';
import { statMenu, statInfo, genesRequest, momentsHash } from '../../../static/js/utils/group-stat-model.js';

const RECIPE = { genes: ['UP1', 'UP2'], method: 'zscore_mean', input: 'X' };
const scoreRecipe = (column, layer) => ({ ...RECIPE, method: column, input: layer });
const Z = { stat: 'zscore_mean', layer: 'logged' };
const base = (fields = {}) => normalizeCellGene({ color: { stat: 'mean', layer: 'logged' }, size: { stat: 'fraction_of_cells', layer: 'counts' }, mode: 'heatmap', ...fields }).config;
const oneRow = (fields = {}, section = {}) => {
    const cfg = setSectionRows(addSection(base(fields), 'sig'), 0, 'set');
    return { ...cfg, sections: [{ ...cfg.sections[0], ...section }] };
};
const planOf = (cfg, genes = ['G1', 'G2']) => planFeatures({
    sections: cfg.sections.map((section) => ({ section, genes, down: 0, title: 'Sig', scoreRecipe })),
    color: cfg.color, size: cfg.mode === 'heatmap' ? null : cfg.size, threshold: 0
});
const wires = (plan) => plan.features.map((f) => f.wire);

test('the table lists z-score mean first, and every id is known', () => {
    assert.equal(STATISTIC_INFO[0].value, 'zscore_mean');
    assert.equal(STATISTIC_INFO[0].unit, 'SD');
    assert.deepEqual(STATISTIC_INFO[0].needs, []);
    assert.deepEqual([...STATISTIC_IDS], ['zscore_mean', 'mean', 'mean_vs_rest', 'fraction_of_cells', 'mean_expressing', 'sum', 'sd', 'count']);
    assert.equal(statInfo('nonsense').value, 'mean', 'an unknown statistic still reads as the mean, not as the first row');
});

test('on counts it follows the sequencing depth, like the signature\'s z-score mean', () => {
    assert.equal(statisticGrade('zscore_mean', 'counts', 'counts').grade, 'warn');
    assert.equal(statisticGrade('zscore_mean', 'counts', 'counts').code, 'depth');
    assert.equal(statisticGrade('zscore_mean', 'logged', 'log').grade, 'ok');
    assert.equal(statisticGrade('zscore_mean', 'X', 'signed').grade, 'ok', 'a signed layer is no obstacle: no threshold is read');
});

test('(1) a gene row under Color z-score mean asks for the gene z-scored, a feature apart from the raw one', () => {
    const genes = (fields) => addSection(base(fields), 'sig');
    const z = wires(planOf(genes({ color: Z })));
    const raw = wires(planOf(genes()));
    assert.ok(z.length && z.every((w) => w.kind === 'gene' && w.transform === 'zscore' && w.clip === 10));
    assert.ok(raw.every((w) => w.transform === undefined && w.clip === undefined));
    const key = (cfg) => planFeatures({ sections: [{ section: addSection(cfg, 'sig').sections[0], genes: ['G1'], down: 0, title: 'S', scoreRecipe }], color: cfg.color, size: null }).features[0].key;
    assert.notEqual(key(base({ color: Z })), key(base()));
    // beside a Size that reads the raw gene on the same layer, the two are two features of one gene
    const both = planFeatures({ sections: [{ section: { source: 'sig', rows: 'genes' }, genes: ['G1'], down: 0, title: 'S', scoreRecipe }],
        color: { stat: 'zscore_mean', layer: 'logged' }, size: { stat: 'fraction_of_cells', layer: 'logged' }, threshold: 0 });
    assert.equal(both.features.length, 2);
    assert.deepEqual(both.features.map((f) => f.wire.transform || 'raw').sort(), ['raw', 'zscore']);
});

test('(2) a one-row section under Color z-score mean is one score feature, the set\'s z-score mean score', () => {
    const under = planOf(oneRow({ color: Z }));
    assert.equal(under.features.length, 1);
    const [w] = wires(under);
    assert.equal(w.kind, 'score');
    assert.equal(w.column, 'zscore_mean');
    assert.equal(w.layer, 'logged');
    assert.deepEqual(under.rows[0].color.step, { genes: 'zscore_mean' });
});

test('(4) Size cannot be z-score mean; a Gene Plot cell group has it on every stored layout; Color and Height can', () => {
    const kinds = { logged: 'log' };
    const z = (consumer) => statisticChoices({ layer: 'logged', kinds, consumer }).find((e) => e.value === 'zscore_mean');
    assert.equal(z('size').disabled, true);
    assert.match(z('size').title, /signed; dot size cannot show a sign/);
    for (const consumer of ['color', 'height', undefined]) assert.equal(z(consumer).disabled, false);
    // a Gene Plot's cell group: offered on a CSC layer (the reference is in its pass) and on CSR and dense (the server's moments
    // file holds it), listed disabled with the reason on a layout it does not know, and until the layout is known
    const g = (layout) => statisticChoices({ layer: 'logged', kinds, consumer: 'genes', layout }).find((e) => e.value === 'zscore_mean');
    for (const layout of ['csc', 'csr', 'dense']) assert.equal(g(layout).disabled, false, layout);
    assert.equal(g('coo').disabled, true);
    assert.match(g('coo').title, /cannot read this layer's storage format/);
    assert.equal(g(undefined).disabled, true);
    // the Gene Plot lists it first, in the same place
    const menu = statMenu({ stat: 'mean', layer: 'logged' }, kinds, { logged: 'coo' });
    assert.equal(menu.options[0].value, 'zscore_mean');
    assert.equal(menu.options[0].disabled, true);
    assert.match(menu.options[0].title, /cannot read this layer's storage format/);
    for (const layout of ['csc', 'csr', 'dense']) assert.equal(statMenu({ stat: 'mean', layer: 'logged' }, kinds, { logged: layout }).options[0].disabled, false, layout);
    // a stored Size of z-score mean reads as the default Size
    const read = normalizeCellGene({ color: { stat: 'mean', layer: 'X' }, size: { stat: 'zscore_mean', layer: 'X' } });
    assert.equal(read.config.size.stat, 'fraction_of_cells');
    assert.ok(read.problems.some((p) => /size/.test(p)));
});

test('(5) the set\'s z-score mean row is on the gene rows\' bar, with one id and one name', () => {
    const cfg = oneRow({ color: Z });
    const q = rowQuantity(planOf(cfg).rows[0].color.step, { ...cfg.color, detect_above: 0 });
    assert.equal(q.id, 'zscore_mean|logged|');
    assert.equal(q.label, 'Z-score mean · logged');
});

test('(6) Scale z-scores are disabled under z-score mean, and a link that holds both reads as no scale', () => {
    for (const s of ['z_groups', 'z_pooled']) {
        const g = scalingGrade(s, 'zscore_mean');
        assert.equal(g.ok, false);
        assert.equal(g.reason, 'Color is already a z-score.');
        assert.equal(scalingGrade(s, 'mean').ok, true);
    }
    for (const s of ['none', 'var', 'group']) assert.equal(scalingGrade(s, 'zscore_mean').ok, true);
    const read = normalizeCellGene({ color: Z, scale: 'z_pooled' });
    assert.equal(read.config.scale, undefined);
    assert.deepEqual(read.notices.filter((n) => n.scale).map((n) => n.was), ['z_pooled']);
    assert.equal(normalizeCellGene({ color: Z, scale: 'var' }).config.scale, 'var');
    assert.equal(normalizeCellGene({ color: { stat: 'mean', layer: 'X' }, scale: 'z_pooled' }).config.scale, 'z_pooled');
});

test('the statistic is the mean of the z-scores; a constant gene has none', () => {
    const m = new Float64Array(2 * MOMENT_STRIDE);
    m.set([4, 2, 3, 1, 1.5], 0);              // n, sum, sumsq, nAbove, sumAbove
    assert.equal(statisticColumn('zscore_mean', m, 2)[0], 0.5);
    assert.ok(Number.isNaN(statisticColumn('zscore_mean', m, 2)[1]), 'n = 0 (a constant gene) is missing, never 0');
});

test('a constant gene draws no value and says why; its Z-score mean CSV header names the scaling', () => {
    const plan = planFeatures({ sections: [{ section: { source: 'sig', rows: 'genes' }, genes: ['G1', 'G2'], down: 0, title: 'S', scoreRecipe }],
        color: { stat: 'zscore_mean', layer: 'logged' }, size: null, threshold: 0 });
    const keys = plan.features.map((f) => f.key);
    const moments = new Float64Array(MOMENT_STRIDE).fill(0);
    const real = Float64Array.from([5, 5, 7, 0, 0]);
    const held = new Map([[keys[0], real], [keys[1], moments]]);
    const out = buildMatrix(plan, (key) => held.get(key), [{ n: 5 }], { ...base({ color: Z }), mode: 'heatmap' }, { constantOf: (key) => key === keys[1] });
    assert.equal(out.color.values[0], 1);
    assert.ok(Number.isNaN(out.color.values[1]));
    assert.deepEqual([...out.color.constant], [0, 1]);
});

test('the one-row tooltip under z-score mean names the rule', () => {
    assert.equal(rowReading({ color: { stat: 'zscore_mean', layer: 'logged' }, size: null }), "Color: the z-score mean score of the set: mean over the group of the set's z-score mean.");
});

test('the Gene Plot asks for the z-score of each gene as a request of its own', () => {
    const grouping = { shape: 'grouping', partitionings: [], small: { threshold: 10, mode: 'keep' } };
    const raw = genesRequest(grouping, ['c:B'], 'logged', 0);
    const z = genesRequest(grouping, ['c:B'], 'logged', 0, 'zscore');
    assert.equal(raw.transform, undefined);
    assert.deepEqual([z.transform, z.clip], ['zscore', 10]);
    assert.notEqual(momentsHash('g', ['c:B'], 'logged', 0), momentsHash('g', ['c:B'], 'logged', 0, 'zscore'));
    assert.equal(momentsHash('g', ['c:B'], 'logged', 0), momentsHash('g', ['c:B'], 'logged', 0, null), 'no transform: the key is as before');
});

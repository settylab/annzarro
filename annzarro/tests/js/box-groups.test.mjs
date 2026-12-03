/**
 * The browser's side of boxes beyond the matrix limit (slice A7b, utils/box-groups.js): the plot's plan as the server's
 * `boxes` request over groups, and the reply's boxes read into the records of utils/box-summary.js.
 *
 * Run:  node --test annzarro/tests/js/box-groups.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { normalizeCellGene, addSection, setSectionRows, planFeatures } = await import('../../../static/js/panels/cell-gene/sections.js');
const G = await import('../../../static/js/utils/box-groups.js');

const RECIPE = { genes: ['G1', 'G2'], down: [], method: 'zscore_mean', input: 'X' };
const scoreRecipe = (column, layer, extra = null) => (extra && extra.anyGene
    ? { genes: [...RECIPE.genes], down: [], method: column, input: layer, detect_above: extra.detect_above }
    : { ...RECIPE, method: column, input: layer });

function plan(color, sections, threshold = 0) {
    let cfg = normalizeCellGene({ mode: 'box', color }).config;
    for (const s of sections) { cfg = addSection(cfg, s.source || 'sig'); if (s.rows) cfg = setSectionRows(cfg, cfg.sections.length - 1, s.rows); }
    const entries = cfg.sections.map((section, i) => ({ section, genes: sections[i].genes, down: 0, title: `S${i}`, scoreRecipe, empty: sections[i].genes.length ? undefined : 'none' }));
    return { cfg, features: planFeatures({ sections: entries, color: cfg.color, size: null, threshold }) };
}

test('gene rows name their features, ids f0.. in the plan\'s order; the statistic carries the layer and the resolved threshold', () => {
    const { features } = plan({ stat: 'fraction_of_cells', layer: 'logged' }, [{ genes: ['G1', 'G2'] }], 0.5);
    const out = G.groupBoxesRequest({ plan: features, color: { stat: 'fraction_of_cells', layer: 'logged' }, threshold: 0.5, boxes: 'gene_groups', scaling: 'none' });
    assert.deepEqual(out.features.map((f) => [f.id, f.name, f.layer]), [['f0', 'G1', 'logged'], ['f1', 'G2', 'logged']]);
    assert.deepEqual(out.rows, [{ section: 0, kind: 'gene', feature: 'f0' }, { section: 0, kind: 'gene', feature: 'f1' }]);
    assert.deepEqual(out.statistic, { stat: 'fraction_of_cells', layer: 'logged', detect_above: 0.5 });
    assert.deepEqual([out.boxes, out.scaling, out.bins, out.extremes, out.whisker], ['gene_groups', 'none', 256, 20, 1.5]);
});

test('a one-row section is its rule: the genes combined by a step, a score, the share expressing any gene, or the group sizes', () => {
    const rows = (color) => {
        const { features } = plan(color, [{ genes: ['G1', 'G2'], rows: 'set' }]);
        return G.groupBoxesRequest({ plan: features, color, threshold: 0, boxes: 'gene_groups', scaling: 'none' });
    };
    const mean = rows({ stat: 'mean', layer: 'X' });
    assert.deepEqual(mean.rows, [{ section: 0, kind: 'set', step: 'rows_mean', features: ['f0', 'f1'] }]);
    const sum = rows({ stat: 'sum', layer: 'X' });
    assert.equal(sum.rows[0].step, 'rows_sum');
    const score = rows({ stat: 'zscore_mean', layer: 'X' });
    assert.deepEqual(score.rows, [{ section: 0, kind: 'set', feature: 'f0' }]);
    assert.equal(score.features[0].kind, 'score');
    const any = rows({ stat: 'fraction_of_cells', layer: 'X' });
    assert.deepEqual(any.rows, [{ section: 0, kind: 'set', feature: 'f0' }]);
    const count = rows({ stat: 'count' });
    assert.deepEqual(count.rows, [{ section: 0, kind: 'set', count: true }]);
    assert.deepEqual(count.features, []);
});

test('a section with no gene is an empty row, a gene row under the count statistic names no feature', () => {
    const { features } = plan({ stat: 'count' }, [{ genes: [] }, { genes: ['G1'] }]);
    const out = G.groupBoxesRequest({ plan: features, color: { stat: 'count' }, threshold: 0, boxes: 'group_genes', scaling: 'none' });
    assert.deepEqual(out.rows, [{ section: 0, kind: 'empty' }, { section: 1, kind: 'gene' }]);
});

test('the key follows what the request says: the statistic, the arrangement and the scaling are each another request, the look is not', () => {
    const { features } = plan({ stat: 'mean', layer: 'X' }, [{ genes: ['G1'] }]);
    const key = (over = {}) => G.groupBoxesRequest({ plan: features, color: { stat: 'mean', layer: 'X' }, threshold: 0, boxes: 'gene_groups', scaling: 'none', ...over }).key;
    assert.equal(key(), key());
    assert.notEqual(key(), key({ boxes: 'group_genes' }));
    assert.notEqual(key(), key({ scaling: 'var' }));
    assert.notEqual(key(), key({ color: { stat: 'sum', layer: 'X' } }));
    assert.notEqual(key(), key({ threshold: 1 }));
});

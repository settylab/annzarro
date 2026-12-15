/**
 * The score method of the one-row sections over cells (design-one-row-distribution.md, Amendment 1): the stored `cellScore` and its
 * reading, the planner's method and `cannot`, the combined grading of the menu and the key's cleaning.
 *
 * Run:  node --test annzarro/tests/js/cell-gene-cell-score.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { cellScoreOf, planBoxFeatures } = await import('../../../static/js/utils/box-cells.js');
const { combinedGrade, showsCellScore, withCellScore } = await import('../../../static/js/panels/cell-gene/cell-score.js');
const { normalizeCellGene } = await import('../../../static/js/panels/cell-gene/sections.js');
const { METHODS } = await import('../../../static/js/utils/signature-options.js');

const entry = (genes, rows, title = 'S') => ({ section: { rows, source: `src-${title}` }, genes, title, scoreRecipe: (column, layer) => ({ genes, method: column, input: layer }) });

test('cellScoreOf: absent is Mean, each method is itself, an alias is its method, junk and non-strings are Mean', () => {
    assert.equal(cellScoreOf(undefined), 'mean');
    assert.equal(cellScoreOf({}), 'mean');
    for (const m of METHODS) assert.equal(cellScoreOf({ cellScore: m }), m);
    assert.equal(cellScoreOf({ cellScore: 'detected' }), 'fraction_of_genes');
    assert.equal(cellScoreOf({ cellScore: 'nonsense' }), 'mean');
    for (const v of [5, null, {}, ['sum'], true]) assert.equal(cellScoreOf({ cellScore: v }), 'mean');
});

test('planBoxFeatures scores a one-row section by the method given, once per method, genes unchanged', () => {
    for (const method of METHODS) {
        const plan = planBoxFeatures({ sections: [entry(['CD3E'], 'genes'), entry(['A', 'B'], 'set', 'Sig')], layer: 'logged', method });
        assert.deepEqual(plan.features.map((f) => f.wire), [{ kind: 'gene', name: 'CD3E', layer: 'logged' },
            { kind: 'score', recipe: { genes: ['A', 'B'], method, input: 'logged' }, column: method, layer: 'logged' }]);
        assert.equal(plan.rows[1].method, method);
    }
    const a = planBoxFeatures({ sections: [entry(['A'], 'set')], layer: 'X', method: 'sum' }).key;
    assert.notEqual(a, planBoxFeatures({ sections: [entry(['A'], 'set')], layer: 'X' }).key, 'another method is another request');
    assert.equal(planBoxFeatures({ sections: [entry(['A'], 'set')], layer: 'X' }).rows[0].method, 'mean');
});

test('a section the method cannot score is a row with no key and the reason as its label; the others are unchanged', () => {
    const cannot = (e, method) => (e.title === 'Down' && method === 'sum' ? 'Sum cannot be computed with down genes: Down.' : null);
    const sections = [entry(['CD3E'], 'genes', 'G'), entry(['A', 'B'], 'set', 'Down'), entry(['C'], 'set', 'Up')];
    const plan = planBoxFeatures({ sections, layer: 'X', method: 'sum', cannot });
    assert.deepEqual(plan.rows.map((r) => [r.kind, r.section, r.label, r.key === null]), [
        ['gene', 0, 'CD3E', false], ['empty', 1, 'Sum cannot be computed with down genes: Down.', true], ['set', 2, 'Up', false]]);
    const without = planBoxFeatures({ sections: [sections[0], sections[2]], layer: 'X', method: 'sum' });
    assert.deepEqual(plan.features.map((f) => f.wire), without.features.map((f) => f.wire), 'no feature asked for the refused section');
});

test('the combined grade: one source with down genes among two disables Sum, Fraction of genes and % of total, with the title', () => {
    const open = (value) => ({ value, disabled: false, title: value === 'control_adjusted' ? 'Reads the whole matrix once.' : '' });
    const refused = (value) => { const disabled = ['sum', 'fraction_of_genes', 'fraction_of_total'].includes(value); return { value, disabled, title: disabled ? `${value} cannot be computed with down genes.` : '' }; };
    const parts = [{ title: 'Up', methods: METHODS.map(open) }, { title: 'Down', methods: METHODS.map(refused) }];
    const grade = combinedGrade(parts);
    for (const m of ['sum', 'fraction_of_genes', 'fraction_of_total']) {
        assert.equal(grade(m).disabled, true, m);
        assert.equal(grade(m).reason, `Down: ${m} cannot be computed with down genes.`);
    }
    for (const m of ['mean', 'zscore_mean']) assert.deepEqual(grade(m), { disabled: false, reason: '' });
    assert.equal(grade('control_adjusted').reason, 'Reads the whole matrix once.', 'the cost note stays');
    const one = combinedGrade([parts[1]]);
    assert.equal(one('sum').reason, 'sum cannot be computed with down genes.', 'a single section has no title prefix');
    assert.deepEqual(combinedGrade([])('sum'), { disabled: false, reason: '' }, 'no live section grades nothing');
});

test('the button shows over cells with a One-row section, in any half of a Split, and nowhere else', () => {
    const base = { mode: 'swarm', boxes: 'group_cells' };
    assert.equal(showsCellScore({ ...base, sections: [{ source: 's', rows: 'set' }] }), true);
    assert.equal(showsCellScore({ ...base, sections: [{ source: 's', rows: 'both' }] }), true);
    assert.equal(showsCellScore({ ...base, sections: [{ source: 's', rows: 'genes' }, { gene: 'CD3E' }] }), false);
    assert.equal(showsCellScore({ mode: 'swarm', boxes: 'gene_groups', sections: [{ source: 's', rows: 'set' }] }), false);
    assert.equal(showsCellScore({ mode: 'dots', boxes: 'group_cells', sections: [{ source: 's', rows: 'set' }] }), false);
});

test('the key is written only when it is not Mean, never touches the statistic, and is cleaned on reading', () => {
    const config = { mode: 'swarm', boxes: 'group_cells', color: { stat: 'fraction_of_cells', layer: 'X' }, sections: [] };
    const z = withCellScore(config, 'zscore_mean');
    assert.equal(z.cellScore, 'zscore_mean');
    assert.deepEqual(z.color, config.color);
    assert.equal('cellScore' in withCellScore(z, 'mean'), false);
    assert.equal(normalizeCellGene({ ...config, cellScore: 'mean' }).config.cellScore, undefined);
    assert.equal(normalizeCellGene({ ...config, cellScore: 'detected' }).config.cellScore, 'fraction_of_genes');
    assert.equal(normalizeCellGene({ ...config, cellScore: 'junk' }).config.cellScore, undefined);
    assert.equal(normalizeCellGene({ ...config, cellScore: 7 }).config.cellScore, undefined);
    assert.equal(normalizeCellGene({ ...config, cellScore: 'sum' }).config.cellScore, 'sum');
});

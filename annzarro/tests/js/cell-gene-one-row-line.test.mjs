/**
 * What a one-row section says it is (design-one-row-distribution part A): over cells each cell's score by the section's method,
 * over groups the rule of the Value statistic, in Dots the rule of Color and Size; the hover and the CSV name the method.
 *
 * Run:  node --test annzarro/tests/js/cell-gene-one-row-line.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { rowReading } = await import('../../../static/js/panels/cell-gene/sections.js');
const { cellReading } = await import('../../../static/js/panels/cell-gene/cell-reading.js');
const { sectionsModelOf } = await import('../../../static/js/panels/cell-gene/entry-list.js');
const { planBoxFeatures, cellScoreOf } = await import('../../../static/js/utils/box-cells.js');
const { boxHover, boxCsv } = await import('../../../static/js/panels/cell-gene/draw-box.js');
const { summarize } = await import('../../../static/js/utils/box-summary.js');

const GENES = ['A', 'B', 'C'];
const recipe = (down = []) => ({ genes: GENES, down, method: 'mean', input: 'logged_counts' });
const source = (down = []) => ({ kind: 'signature', title: 'Sig', genes: GENES, total: down.length + 3, down: down.length, recipe: recipe(down), over: false, empty: null });
const model = (config, down = []) => sectionsModelOf({
    config: { ...config, sections: [{ source: 's', rows: 'set' }] }, resolveSource: () => source(down), oneRowFits: () => true,
    baseThreshold: () => 0, sizeDrawn: () => config.mode === 'dots', hasGene: () => true
}).sections[0].rule;
const colour = (stat) => ({ stat, layer: 'logged_counts' });

test('over cells the line says what each cell holds, whatever the hidden statistic is', () => {
    const lines = ['mean', 'fraction_of_cells', 'zscore_mean', 'count'].map((stat) => model({ mode: 'swarm', boxes: 'gene_cells', color: colour(stat) }));
    assert.equal(lines[0], 'Each cell: mean of 3 genes \u00b7 logged_counts.');
    assert.deepEqual(new Set(lines).size, 1, 'the statistic is hidden over cells and changes nothing');
    assert.equal(model({ mode: 'box', boxes: 'group_cells', color: colour('mean') }), lines[0], 'Group, over cells reads the same');
});

test('over cells with down genes the line adds the weighting sentence', () => {
    const line = model({ mode: 'violin', boxes: 'gene_cells', color: colour('mean') }, ['D1']);
    assert.match(line, /^Each cell: mean of 4 genes · logged_counts\. Up genes' values minus down genes' values/);
});

test('over groups Box, Violin and Swarm call the statistic Value; Dots keeps Color and Size', () => {
    for (const mode of ['box', 'violin', 'swarm']) {
        const line = model({ mode, boxes: 'gene_groups', color: colour('mean') });
        assert.equal(line, "Value: the mean of the genes' means: mean over genes of (sum(x) / n).", mode);
        assert.equal(model({ mode, boxes: 'group_genes', color: colour('mean') }), line);
    }
    const dots = model({ mode: 'dots', color: colour('mean'), size: colour('fraction_of_cells') });
    assert.match(dots, /^Color: .* Size: /);
    assert.equal(rowReading({ color: colour('mean'), size: null }), "Color: the mean of the genes' means: mean over genes of (sum(x) / n).");
});

test('cellReading takes the method as a value', () => {
    assert.equal(cellReading({ method: 'zscore_mean', layer: 'X', recipe: recipe(), total: 1 }), 'Each cell: z-score mean of 1 gene · X.');
});

test('a one-row section over cells is Mean and its row names the method and layer', () => {
    assert.equal(cellScoreOf({ rows: 'set' }), 'mean');
    const entry = { section: { rows: 'set' }, genes: GENES, title: 'Sig', scoreRecipe: (m, l) => ({ genes: GENES, method: m, input: l }) };
    const plan = planBoxFeatures({ sections: [entry], layer: 'logged_counts' });
    assert.equal(plan.rows[0].method, 'mean');
    assert.equal(plan.rows[0].layer, 'logged_counts');
});

test('the hover and the CSV of a one-row box over cells name the method', () => {
    const item = { label: 'Sig', section: { index: 0, title: 'Sig' }, record: summarize([1, 2, 3, 4]), count: 4, unit: 'cells', scoredBy: { method: 'mean', layer: 'logged_counts' } };
    const lines = boxHover(item, 0).split('<br>');
    assert.deepEqual(lines.slice(0, 2), ['Sig', 'mean · logged_counts']);
    assert.ok(boxCsv([item]).split('\n')[1].startsWith('Sig,Sig · mean,4,'));
    const gene = { ...item, label: 'CD3E', scoredBy: undefined };
    assert.equal(boxHover(gene, 0).split('<br>')[1].includes('logged_counts'), false, 'a gene box carries no method line');
    assert.ok(boxCsv([gene]).split('\n')[1].startsWith('Sig,CD3E,4,'));
});

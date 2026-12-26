/**
 * What is left out, kept and said when something made for one dataset is added to another one (static/js/agents/other-dataset.js).
 *
 * Run:  node --test annzarro/tests/js/agents-other-dataset.test.mjs
 */
import assert from 'node:assert/strict';
import test from 'node:test';
import { forAnother, anotherWords } from '../../../static/js/agents/other-dataset.js';

const set = (panelConfigs, view = {}) => ({ view: { v: 1, ...view, layout: { hierarchy: [], panelConfigs } } });
const made = (config, id = 'cell-plot-A') => { const out = forAnother(set({ [id]: config })); return { ...out, config: out.document.view.layout.panelConfigs[id] }; };
const obsp = (more) => ({ type: 'obsp', key: 'connectivities', column: 'AAAC-1', ...more });

test('columns, genes, groups by name, zoom and ranges stay, and the document given is not changed', () => {
    const config = { x: { type: 'obsm', key: 'X_umap', column: '0' }, color: { type: 'layer', key: 'X', column: 'CD34', locked: true }, viewport2D: { xrange: [0, 1], yrange: [0, 1] }, colorMin: 1 };
    const given = set({ 'cell-plot-A': config });
    const out = forAnother(given);
    assert.deepEqual(out.document, given);
    assert.deepEqual([out.left, out.byName, out.kept.zoom, out.kept.colors, out.kept.hides], [[], false, true, true, false]);
});

test('the focused cell, its row and the species are left out, the focused gene stays', () => {
    const given = set({}, { constants: { focusedCell: 'AAAC-1', cellRows: { 'AAAC-1': 3 }, taxonomyId: '9606', focusedGene: 'CD34' } });
    const out = forAnother(given);
    assert.deepEqual(out.document.view.constants, { focusedGene: 'CD34' });
    assert.deepEqual(out.left, ['the focused cell', 'the species']);
    assert.equal(given.view.constants.focusedCell, 'AAAC-1');
});

test('a plot fixed to one cell follows the focus, and one that followed it says nothing', () => {
    const fixed = made({ x: obsp({ locked: true }), y: obsp({ locked: false }) });
    assert.deepEqual([fixed.config.x, fixed.config.y].map((r) => [r.column, r.locked]), [['', undefined], ['', undefined]]);
    assert.equal(fixed.left.length, 1);
    assert.deepEqual(made({ x: obsp() }).left, []);
});

test('a layer reads a cell in a panel of genes, and a gene in a panel of cells', () => {
    const x = { type: 'layer', key: 'X', column: 'AAAC-1', locked: true };
    assert.equal(made({ x }, 'gene-plot-A').config.x.column, '');
    assert.equal(made({ x }, 'cell-plot-A').config.x.column, 'AAAC-1');
});

test('the column of one cell leaves a table, and the lock of an input is said', () => {
    const table = made({ columns: [{ type: 'obs', key: 'leiden' }, obsp()] }, 'cell-table-A');
    assert.deepEqual(table.config.columns, [{ type: 'obs', key: 'leiden' }]);
    assert.equal(table.left.length, 1);
    const count = made({ x: { source: obsp(), locked: true } }, 'cell-count-A');
    assert.deepEqual([count.config.x.source.column, count.config.x.locked, count.left.length], ['', undefined, 1]);
});

test('the rows a table noted for itself go without a word', () => {
    const out = made({ filteredCells: ['a'], filteredGenes: ['b'], currentEntries: ['c'], closedSelection: { v: 1 }, searchText: 'x' }, 'cell-table-A');
    assert.deepEqual([out.config, out.left], [{ searchText: 'x' }, []]);
});

const factor = (binning, more = {}) => ({ source: { type: 'obs', key: 'n_counts' }, ...(binning ? { binning } : {}), unticked: ['bin:1'], ...more });

for (const [name, binning] of [['quantiles', { method: 'equal_count' }], ['equal width', { method: 'equal_width', bins: 4 }], ['a log scale', { method: 'log' }], ['the default', null],
    ['equal width in a fixed range, whose bins may be cut at the data', { method: 'equal_width', range: [0, null] }]]) {
    test(`a bin turned off is turned on again where the edges come from the data: ${name}`, () => {
        const out = made({ partitionings: [factor(binning, { fixed: true, labels: { 'bin:1': 'low', 'c:x': 'kept' } })], visible: { mode: 'only', keys: [['bin:1']] },
            groupOverrides: [{ key: ['bin:0'], color: 'red' }], order: { rule: 'size', anchors: [{ key: ['bin:2'], after: null }] } }, 'cell-grouping-A');
        const f = out.config.partitionings[0];
        assert.deepEqual([f.unticked, f.fixed, f.labels, out.config.visible, out.config.groupOverrides, out.config.order.anchors],
            [undefined, undefined, { 'c:x': 'kept' }, undefined, [], []]);
        assert.deepEqual(f.source, { type: 'obs', key: 'n_counts' });
        assert.deepEqual(out.left, ['choices of bins']);
    });
}

test('bins with edges written by hand mean the same in any dataset and stay', () => {
    const config = { partitionings: [factor({ method: 'manual', thresholds: [1, 2] })], visible: { mode: 'only', keys: [['bin:1']] } };
    const out = made(config, 'cell-grouping-A');
    assert.deepEqual([out.config, out.left, out.byName], [config, [], true]);
});

test('a plot of the values of one bin does not read another bin of the same number', () => {
    const out = forAnother(set({ 'cell-grouping-G': { partitionings: [factor({ method: 'equal_count' })] },
        'gene-plot-A': { x: { type: 'cell-group', key: 'cell-grouping-G', stat: 'mean', column: 'g:["bin:1"]' }, y: { type: 'var', key: 'mean' }, color: { type: 'cell-group', key: 'cell-grouping-G', column: 'g:["c:T","bin:0"]' } } }));
    assert.deepEqual(out.document.view.layout.panelConfigs['gene-plot-A'], { y: { type: 'var', key: 'mean' }, color: { type: 'none' } });
});

test('a category that is called "bin:1" is a name, not a bin', () => {
    const config = { cellAxis: { type: 'obs', key: 'cluster', ticked: ['c:bin:1'] } };
    assert.deepEqual(made(config, 'cell-gene-A').config, config);
});

test('the words: which dataset, what was left out, what is kept, and groups by name', () => {
    const names = { made: 'a.zarr', open: 'b.zarr' };
    const words = (config, id) => anotherWords(made(config, id), names).join(' ');
    assert.equal(words({}), 'It shows b.zarr now, not a.zarr.');
    assert.match(words({ viewport2D: {}, colorMax: 2, hideOutliers: true }), /Zoom and color range are as set for a\.zarr; cells outside the range are not shown\./);
    assert.match(words({ viewport2D: {} }), /Zoom is as set for a\.zarr\.$/);
    assert.match(words({ mode: 'violin', limits: [0, 1] }, 'cell-gene-A'), /Value axis is as set for a\.zarr; cells outside the range are not shown\./);
    assert.match(words({ mode: 'dots', limits: [0, 1], dotMin: 0 }, 'cell-gene-A'), /Color range and dot sizes are as set for a\.zarr\.$/);
    assert.match(words({ x: obsp({ locked: true }), partitionings: [factor(null, { ticked: ['c:T'] })] }), /Left out, because they mean something else here: cells that a plot, a column or a group was fixed to and choices of bins\./);
    assert.match(words({ cellAxis: { ticked: ['c:T'] } }), /Groups are matched by name\.$/);
    assert.match(anotherWords(made({ viewport2D: {} }), { ...names, empty: ['"UMAP"'] }).join(' '), /Nothing is in sight at that zoom in "UMAP"\. Zoom out to see it\./);
});

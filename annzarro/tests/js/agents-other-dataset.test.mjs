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

test('columns, genes, groups by name, zoom and ranges stay, and the document given is not changed', () => {
    const config = { x: { type: 'obsm', key: 'X_umap', column: '0' }, color: { type: 'layer', key: 'X', column: 'CD34', locked: true }, viewport2D: { xrange: [0, 1], yrange: [0, 1] }, colorMin: 1 };
    const given = set({ 'cell-plot-A': config });
    const out = forAnother(given);
    assert.deepEqual(out.document, given);
    assert.deepEqual([out.byName, out.kept.zoom, out.kept.colors, out.kept.hides], [false, true, true, false]);
});

test('cells, bins and conditions stay as in a panel set of another dataset', () => {
    const given = set({ 'cell-grouping-A': { partitionings: [{ source: { type: 'obs', key: 'n_counts' }, binning: { method: 'equal_count' }, unticked: ['bin:1'] }] },
        'cell-plot-A': { x: { type: 'obsp', key: 'connectivities', column: 'AAAC-1', locked: true } } },
    { constants: { focusedCell: 'AAAC-1', focusedGene: 'CD34' }, subset: { n: null, where: [{ col: 'leiden', op: 'in', values: ['3'] }] } });
    const out = forAnother(given);
    assert.deepEqual(out.document, given);
    assert.equal(out.byName, true);
});

test('the species and the rows a table noted for itself are left out', () => {
    const given = set({ 'cell-table-A': { filteredCells: ['a'], filteredGenes: ['b'], currentEntries: ['c'], closedSelection: { v: 1 }, searchText: 'x' } },
        { constants: { taxonomyId: '9606', focusedGene: 'CD34' } });
    const out = forAnother(given);
    assert.deepEqual([out.document.view.constants, out.document.view.layout.panelConfigs['cell-table-A']], [{ focusedGene: 'CD34' }, { searchText: 'x' }]);
    assert.equal(given.view.constants.taxonomyId, '9606', 'the document given is not changed');
});

test('the words: which dataset, what is kept, and groups by name', () => {
    const names = { made: 'a.zarr', open: 'b.zarr' };
    const words = (config, id) => anotherWords(made(config, id), names).join(' ');
    assert.equal(words({}), 'It shows b.zarr now, not a.zarr.');
    assert.match(words({ viewport2D: {}, colorMax: 2, hideOutliers: true }), /Zoom and color range are as set for a\.zarr; cells outside the range are not shown\./);
    assert.match(words({ viewport2D: {} }), /Zoom is as set for a\.zarr\. A zoom that would show nothing is reset\.$/);
    assert.match(words({ mode: 'violin', limits: [0, 1] }, 'cell-gene-A'), /Value axis is as set for a\.zarr; cells outside the range are not shown\./);
    assert.match(words({ mode: 'dots', limits: [0, 1], dotMin: 0 }, 'cell-gene-A'), /Color range and dot sizes are as set for a\.zarr\.$/);
    assert.match(words({ cellAxis: { ticked: ['c:T'] } }), /Groups are matched by name\.$/);
});

test('a zoom is given without its record of axes, so that the page resets one that would show nothing', () => {
    const zoom = { axes: 'k', xrange: [0, 1], yrange: [0, 1] };
    const given = set({ 'cell-plot-A': { viewport2D: zoom }, 'cell-count-A': { viewport2D: { ...zoom } } });
    const { panelConfigs } = forAnother(given).document.view.layout;
    assert.deepEqual(panelConfigs, { 'cell-plot-A': { viewport2D: { xrange: [0, 1], yrange: [0, 1] } }, 'cell-count-A': { viewport2D: { ...zoom } } });
});

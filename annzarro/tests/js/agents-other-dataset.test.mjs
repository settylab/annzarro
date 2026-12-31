/**
 * What is left out, kept and said when something made for one dataset is added to another one (static/js/agents/other-dataset.js).
 *
 * Run:  node --test annzarro/tests/js/agents-other-dataset.test.mjs
 */
import assert from 'node:assert/strict';
import test from 'node:test';
import { forAnother as ofPaths, anotherWords } from '../../../static/js/agents/other-dataset.js';
import { datasetMark, keptNames, namesFor } from '../../../static/js/utils/names-of-dataset.js';

const A = '/data/a.zarr', B = '/data/b.zarr';
const forAnother = (document, shown = null) => ofPaths(document, { made: A, open: B, shown });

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

test('names, colors and places given to groups are kept for the dataset it was made for, and not used here', () => {
    const grouping = { partitionings: [{ source: { type: 'obs', key: 'leiden' }, labels: { 'c:1': 'B cells' }, unticked: ['c:2'] }], groupOverrides: [{ key: ['c:3'], label: 'T cells', color: '#ff0000' }] };
    const given = set({ 'cell-grouping-A': grouping });
    const config = forAnother(given).document.view.layout.panelConfigs['cell-grouping-A'];
    assert.deepEqual([config.partitionings, config.groupOverrides], [[{ source: { type: 'obs', key: 'leiden' }, unticked: ['c:2'] }], undefined]);
    assert.deepEqual(keptNames(config).map((k) => k.from), [datasetMark(A)]);
    assert.equal(namesFor(config, B, B), config, 'the page finds nothing more to do when it opens it');
    assert.deepEqual(namesFor(config, B, A).partitionings, grouping.partitionings, 'on their own dataset they are in use again');
});

test('a grouping of the user that it replaces keeps the names given on a third dataset, and those given on the one it was made for', () => {
    const C = '/data/c.zarr', id = 'cell-grouping-A';
    const plain = { partitionings: [{ source: { type: 'obs', key: 'leiden' } }] };
    const named = (label) => ({ ...plain, groupOverrides: [{ key: ['c:1'], label }] });
    const users = namesFor(namesFor({ ...named('of c'), }, C, A), A, B);
    const kept = (config) => Object.fromEntries(keptNames(config).map((k) => [k.from, k.names.groups[0].label]));
    assert.deepEqual(kept(users), { [datasetMark(C)]: 'of c' });
    const after = (sent, shown) => forAnother(set({ [id]: sent }), set({ [id]: shown }).view).document.view.layout.panelConfigs[id];
    const got = after(named('of a'), users);
    assert.deepEqual([kept(got), got.groupOverrides], [{ [datasetMark(C)]: 'of c', [datasetMark(A)]: 'of a' }, undefined]);
    assert.deepEqual(kept(after(plain, namesFor(named('mine on a'), A, B))), { [datasetMark(A)]: 'mine on a' });
});

test('the dataset a document says it was saved on goes, so that the page does not take it for that one', () => {
    const given = set({ 'cell-plot-A': {} }, { store: { path: 'a.zarr', name: 'a.zarr' } });
    assert.equal('store' in forAnother(given).document.view, false);
});

/**
 * What leaves AnnZarro with a figure, a downloaded panel set and a copied link (utils/recipe-view.js,
 * utils/shared-store.js). A figure holds the exported plot and the panels it reads, each WHOLE but for what is left out
 * by name, so a setting nobody thought of never draws another picture. A marker word in every other panel, in every path
 * and among the field names must not come out.
 *
 * Run:  node --test annzarro/tests/js/figure-contents.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { recipeView, figureCarries, LEFT_OUT } from '../../../static/js/utils/recipe-view.js';
import { sharedStore, sharedSetFile } from '../../../static/js/utils/shared-store.js';
import { registerPanelSourceType } from '../../../static/js/utils/panel-references.js';
import { portableLink } from '../../../static/js/utils/portable-link.js';

registerPanelSourceType('cell-group');           // as utils/cell-group-source.js does in the page
registerPanelSourceType('table-stat');           // and utils/table-stat-source.js

const axis = (column) => ({ type: 'obsm', key: 'X_umap', column });
const fp = () => ({ v: 1, n_obs: 200, n_var: 21, cells: 'c0', genes: 'g0', data: 'd0', meta: 'm0', groups: { obs: 'o0' },
    fields: { obs: ['leiden', 'MARK_obs'], layers: ['MARK_layer'] }, MARK_fp: 1 });
const store = () => ({ path: 'MARK_folder/x.zarr', abs: '/MARK_home/data/MARK_folder/x.zarr', name: 'x.zarr', fp: fp(), MARK_store: 1 });

const view = () => ({
    v: 2, annzarro: '0.9.10', MARK_view: 1, store: store(),
    constants: { focusedGene: 'MARK_gene', focusedCell: 'MARK_cell', cellRows: { MARK_cell: 7 }, MARK_constant: 1 },
    subset: { n: null, seed: 0, where: [{ col: 'donor', op: 'in', values: ['KEEP_donor'] }] },
    sessionStyles: { 'cell-plot': { fontSize: 13 }, 'gene-plot': { MARK_otherStyle: 1 } },
    layout: {
        v: 1, MARK_layout: 1,
        controlState: { 'cell-plot-a': true, 'cell-table-t': true },
        hierarchy: [{ type: 'split', direction: 'horizontal', width: 900, panes: [{ percentage: 50 }, { percentage: 50 }],
            children: [{ type: 'tile', id: 'cell-plot-a' }, { type: 'tile', id: 'cell-table-t', MARK_tile: 1 }] }, { type: 'selector' }],
        panelConfigs: {
            'cell-plot-a': { id: 'cell-plot-a', title: 'KEEP_title', x: axis('0'), y: axis('1'), z: null, tableFilter: 'none',
                color: { type: 'obs', key: 'leiden', column: '', history: { obs: { key: 'MARK_history' } } },
                hoverInfo: [{ type: 'obs', key: 'MARK_hover' }], consent: 'MARK_consent', namesOf: { here: 'MARK_here' },
                currentEntries: ['MARK_row'], filteredCells: ['MARK_row'], filteredGenes: ['MARK_row'], closedSelection: ['MARK_row'], colorsPast: 'grey', highlightFocusedCell: false },
            'cell-table-t': { id: 'cell-table-t', title: 'MARK_tableTitle', searchText: 'MARK_search', columns: [{ type: 'obs', key: 'MARK_column', column: '' }] },
            'gene-signature-s': { id: 'gene-signature-s', title: 'MARK_signature', genes: ['MARK_listed'] },
            'cell-plot-z': { id: 'cell-plot-z', title: 'MARK_closed', x: { type: 'obs', key: 'MARK_closedColumn', column: '' } }
        }
    }
});
const found = (value) => [...new Set(JSON.stringify(value).match(/MARK\w*/g) || [])];

test('a figure holds its own plot and nothing with a marker word in it', () => {
    const out = recipeView(view(), 'cell-plot-a', null);
    assert.deepEqual(found(out), []);
    assert.deepEqual(Object.keys(out.layout.panelConfigs), ['cell-plot-a']);
    // the control: what draws the plot is there
    const text = JSON.stringify(out);
    for (const word of ['KEEP_title', 'leiden', 'X_umap', 'KEEP_donor']) assert.ok(text.includes(word), word);
    assert.deepEqual(out.store, { path: 'x.zarr', name: 'x.zarr', fp: { v: 1, n_obs: 200, n_var: 21, cells: 'c0', genes: 'g0', data: 'd0', meta: 'm0', groups: { obs: 'o0' } } });
    assert.deepEqual(out.layout.hierarchy, [{ type: 'tile', id: 'cell-plot-a' }]);
    assert.deepEqual(out.layout.controlState, { 'cell-plot-a': true });
});

test('a panel goes in whole: a setting nobody knows comes through unchanged', () => {
    const v = view();
    const plot = v.layout.panelConfigs['cell-plot-a'];
    Object.assign(plot, { aKeyNobodyKnows: { deep: [1, 2] }, hiddenTomorrow: true });
    plot.color.alsoUnknown = ['B'];
    plot.sections = [{ source: 'gene-signature-s', rows: 'set', unknownInASection: 'median' }];
    const out = recipeView(v, 'cell-plot-a', null).layout.panelConfigs['cell-plot-a'];
    const expected = structuredClone(plot);
    for (const key of LEFT_OUT) delete expected[key];
    delete expected.color.history;
    assert.deepEqual(out, expected);
    assert.equal(out.colorsPast, 'grey', 'how colors past 64 are drawn changes the picture');
});

test('the focused cell is in a figure only where it is drawn', () => {
    const v = view();
    v.layout.panelConfigs['cell-plot-a'].highlightFocusedCell = true;
    const out = recipeView(v, 'cell-plot-a', null);
    assert.deepEqual(out.constants, { focusedCell: 'MARK_cell', cellRows: { MARK_cell: 7 } });
    const g = view();
    g.layout.panelConfigs['cell-plot-a'].color = { type: 'layer', key: 'X', column: 'MARK_gene', locked: false };
    assert.deepEqual(recipeView(g, 'cell-plot-a', null).constants, { focusedGene: 'MARK_gene' });
});

test('a table that filters the plot comes along with its filter, without its title and without columns the filter does not use', () => {
    const v = view();
    v.layout.panelConfigs['cell-plot-a'].tableFilter = 'cell-table-t';
    const table = v.layout.panelConfigs['cell-table-t'];
    table.searchText = '';
    table.columns.push({ type: 'obs', key: 'donor', column: '' });
    table.searchBuilderConfig = { criteria: [{ origData: 'obs_donor_main', condition: '=', value: ['KEEP_value'] }], logic: 'AND' };
    const out = recipeView(v, 'cell-plot-a', null).layout;
    assert.deepEqual(Object.keys(out.panelConfigs).sort(), ['cell-plot-a', 'cell-table-t']);
    const text = JSON.stringify(out.panelConfigs['cell-table-t']);
    assert.ok(text.includes('KEEP_value') && text.includes('donor') && !text.includes('MARK'), text);
    assert.deepEqual(out.panelConfigs['cell-table-t'].columns, [{ type: 'obs', key: 'donor', column: '' }], 'the column of the condition');
    assert.equal(out.hierarchy[0].children.length, 2, 'it stays on screen, as it was');
    const searched = view();
    searched.layout.panelConfigs['cell-plot-a'].tableFilter = 'cell-table-t';
    const kept = recipeView(searched, 'cell-plot-a', null).layout.panelConfigs['cell-table-t'];
    assert.equal(kept.searchText, 'MARK_search', 'a search the picture hangs on stays, with the columns it searches');
    assert.equal(kept.columns.length, 1);
});

test('a table the plot reads for more than its filter keeps its columns', () => {
    const v = view();
    v.layout.panelConfigs['cell-plot-a'].color = { type: 'table-stat', key: 'cell-table-t', column: 'cells', stat: 'mean' };
    const table = v.layout.panelConfigs['cell-table-t'];
    table.searchText = '';
    assert.deepEqual(recipeView(v, 'cell-plot-a', null).layout.panelConfigs['cell-table-t'], table);
});

test('the export says what of the data a figure still holds', () => {
    assert.equal(figureCarries(recipeView(view(), 'cell-plot-a', null)), 'the filter of the cells shown (donor)');
    const v = view();
    delete v.subset;
    assert.equal(figureCarries(recipeView(v, 'cell-plot-a', null)), null);
});

test('the store a figure, a set file or a link names: no fields, no absolute path', () => {
    for (const out of [sharedStore(store()), sharedStore(store(), { folder: false })]) assert.deepEqual(found(out).filter((w) => w !== 'MARK_folder'), []);
    assert.equal(sharedStore(store()).path, 'MARK_folder/x.zarr');
    assert.equal(sharedStore(store(), { folder: false }).path, 'x.zarr');
    const away = sharedStore({ path: '/MARK_home/x.zarr', name: 'x.zarr' });
    assert.deepEqual(away, { path: 'x.zarr', name: 'x.zarr', outside: true });
});

test('a copied link drops the field names and keeps the folder below the data directory', () => {
    const out = portableLink({ v: 2, store: store() }, 'MARK_folder/x.zarr').view.store;
    assert.equal(out.fp.fields, undefined);
    assert.equal(out.path, 'MARK_folder/x.zarr');
});

test('a downloaded panel set holds no absolute path and no field names', () => {
    const doc = { name: 'set', dataset: 'sub/x.zarr', datasetAbs: '/MARK_home/sub/x.zarr', datasetName: '', view: { v: 2, store: store() } };
    const out = sharedSetFile(doc);
    assert.equal(out.dataset, 'sub/x.zarr');
    assert.equal('datasetAbs' in out, false);
    assert.deepEqual([out.view.store.abs, out.view.store.fp.fields], [undefined, undefined]);
    assert.ok(doc.datasetAbs && doc.view.store.abs, 'the set it was made from is not changed');
    const away = sharedSetFile({ name: 's', dataset: '/MARK_home/x.zarr', view: { v: 2, store: { path: '/MARK_home/x.zarr', name: 'x.zarr' } } });
    assert.deepEqual([away.dataset, away.view.store], ['x.zarr', { path: 'x.zarr', name: 'x.zarr', outside: true }]);
});

test('the names a grouping keeps of other datasets are in no figure', () => {
    const v = view();
    v.layout.panelConfigs['cell-plot-a'].color = { type: 'cell-group', key: 'cell-grouping-g', column: '' };
    v.layout.panelConfigs['cell-grouping-g'] = { id: 'cell-grouping-g', partitionings: [{ source: { type: 'obs', key: 'leiden' } }],
        groupOverrides: [{ name: '0', label: 'KEEP_name' }], namesOf: { here: 'x.zarr#1', kept: { 'MARK_other.zarr#2': { groups: [{ name: '0', label: 'MARK_kept' }] } } } };
    const out = JSON.stringify(recipeView(v, 'cell-plot-a', null));
    assert.ok(!out.includes('namesOf') && !out.includes('MARK'), out);
});

/** Each kind of data a plot's axis or colour can take, with every key its setting holds. */
const SOURCES = {
    'obs column': { type: 'obs', key: 'leiden', column: '' },
    'obs column with legend entries hidden': { type: 'obs', key: 'leiden', column: '', hiddenLevels: ['2'] },
    'gene in a layer': { type: 'layer', key: 'counts', column: 'G1', locked: true, label: 'G1' },
    'obsp row on a log scale': { type: 'obsp', key: 'conn', column: 'c1', locked: true, log: true, logFloor: 0.001 },
    'signature score': { type: 'gene-score', key: 'gene-signature-s', column: 'mean', layer: 'counts', label: 'S' },
    'group statistic': { type: 'group-stat', key: 'cell-grouping-g', column: '["a"]', stat: 'fraction', layer: 'counts', groupWas: ['a'], follow: true, label: 'a', labelFull: ['a', 'fraction'] },
    'table statistic': { type: 'table-stat', key: 'cell-table-t', column: 'cells', stat: 'mean', layer: 'counts', label: 'T', labelFull: ['T'] },
    'grouping': { type: 'cell-group', key: 'cell-grouping-g', column: '', label: 'Grouping 1' }
};

test('a plot keeps which layer and statistic it shows: every key of every kind of source', () => {
    for (const [kind, source] of Object.entries(SOURCES)) {
        const v = view();
        v.layout.panelConfigs['cell-plot-a'].color = { ...source, history: { obs: { key: 'MARK_history' } } };
        assert.deepEqual(recipeView(v, 'cell-plot-a', null).layout.panelConfigs['cell-plot-a'].color, source, kind);
    }
});

test('a column locked to a cell is named at the export', () => {
    const v = view();
    delete v.subset;
    v.constants.cellRows = { c1: 3 };
    v.layout.panelConfigs['cell-plot-a'].color = SOURCES['obsp row on a log scale'];
    assert.equal(figureCarries(recipeView(v, 'cell-plot-a', null)), 'a cell a column is locked to');
});

test('a panel set file and a copied link keep every panel as it was; only the store and paths change', () => {
    const v = view();
    const panels = structuredClone(v.layout.panelConfigs);
    const file = sharedSetFile({ name: 's', dataset: 'sub/x.zarr', view: v });
    assert.deepEqual(file.view.layout, v.layout);
    assert.deepEqual(file.view.layout.panelConfigs, panels);
    const link = portableLink(v, 'MARK_folder/x.zarr').view;
    delete panels['cell-plot-a'].namesOf;                       // a link leaves the names kept for other datasets behind
    assert.deepEqual(link.layout.panelConfigs, panels);
    assert.deepEqual([link.constants, link.subset], [v.constants, v.subset]);
});

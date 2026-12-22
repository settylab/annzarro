/**
 * What a table's Columns list offers (issues #9, #27; panels/table-utilities/column-sources.js).
 *
 *   #9  A column picked from the focused cell or gene names that entity, so
 *       the table no longer follows the focus; every cell/gene locked in any
 *       plot is offered; a column picked earlier stays listed after the focus
 *       moves on, so it can still be removed.
 *   #27 A layer "focused cell" column of an old link names no cell, never the focus. (That a typed name filters the list
 *       across every frame of obsm is the tick list's: tick-list.test.mjs.)
 *
 * Run:  node --test annzarro/tests/js/table-chooser.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.document = { addEventListener() {}, dispatchEvent() {}, getElementById: () => null, createElement: () => ({}) };
globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.CustomEvent = class { constructor(type, init = {}) { this.type = type; this.detail = init.detail; } };

const { DataManager } = await import('../../../static/js/data-manager.js');
const { PanelManager } = await import('../../../static/js/panel-manager.js');
const { groupsOf, sameTableColumn } = await import('../../../static/js/panels/table-utilities/column-sources.js');
const { getColumnDisplayName } = await import('../../../static/js/panels/table-utilities/column-read.js');

let focusedCell = 'cell_X';
let focusedGene = 'S100a9';
DataManager.getFocusedCell = () => focusedCell;
DataManager.getFocusedGene = () => focusedGene;

/** Two plots, each with an axis locked on a different cell. */
const plot = (id, title, color) => ({
    getType: () => 'cell-plot', getId: () => id, getTitle: () => title, getConfig: () => ({ color })
});
PanelManager.getAllActivePanels = () => [
    plot('p1', 'Plot A', { type: 'obsp', key: 'connectivities', column: 'cell_A', locked: true }),
    plot('p2', 'Plot B', { type: 'obsp', key: 'connectivities', column: 'cell_B', locked: true }),
    plot('p3', 'Plot C', { type: 'obsp', key: 'connectivities', column: 'cell_C', locked: false })
];

const structure = {
    obsm: { dataframes: { X_umap: { columns: ['0', '1'] }, X_pca: { columns: ['PC1', 'PC2', 'PC3'] } } },
    obsp: { keys: ['connectivities'] }
};

const listed = (source, columns = [], more = structure, rows = 'cells') => groupsOf(source, { rows, structure: more, columns });
const obsp = (columns) => listed('obsp', columns)[0].items;

test('the focused cell is offered by NAME, beside every locked cell (#9)', () => {
    focusedCell = 'cell_X';
    const got = obsp([]);
    assert.deepEqual(got.map(i => i.text).sort(), ['cell_A', 'cell_B', 'cell_X']);
    assert.equal(got.find(i => i.text === 'cell_X').note, 'focused');
    assert.equal(got.find(i => i.text === 'cell_B').note, 'fixed in Plot B');
    assert.ok(!got.some(i => i.text === 'cell_C'), 'an unlocked axis follows the focus; it is not a fixed cell');
    assert.ok(!got.some(i => /focused_cell/.test(i.ref.column)));
    assert.deepEqual(got[0].ref, { type: 'obsp', key: 'connectivities', column: 'cell_X' }, 'the focused one is first');
});

test('a column added from an earlier focus stays listed (#9)', () => {
    focusedCell = 'cell_Y';
    const got = obsp([{ type: 'obsp', key: 'connectivities', column: 'cell_X' }]);
    assert.equal(got.find(i => i.text === 'cell_X').note, 'in this table');
    assert.equal(got.find(i => i.text === 'cell_Y').note, 'focused');
});

test('each frame of obsm is a group of its own with a row for all its dimensions', () => {
    const groups = listed('obsm');
    assert.deepEqual(groups.map(g => [g.heading, g.all, g.items.map(i => i.text)]), [
        ['obsm \u00b7 X_umap', true, ['X_umap:0', 'X_umap:1']],
        ['obsm \u00b7 X_pca', true, ['X_pca:PC1', 'X_pca:PC2', 'X_pca:PC3']]]);
});

test('a placeholder column names no entity, never the focus; a named one names it (#27, #9)', () => {
    focusedCell = 'cell_Q';
    focusedGene = 'Gata1';
    assert.equal(getColumnDisplayName({ type: 'layer', key: 'X', column: 'focused_cell' }),
        'X: no cell (unresolved placeholder)');
    assert.equal(getColumnDisplayName({ type: 'layer', key: 'X', column: 'focused_gene' }),
        'X: no gene (unresolved placeholder)');
    assert.equal(getColumnDisplayName({ type: 'layer', key: 'X', column: 'Gata1' }), 'X: Gata1');
});

test('loadLayer survives a cleared dataset and still sends a gene request (#27)', async () => {
    const urls = [];
    globalThis.fetch = async (url) => {
        urls.push(url);
        // a Response has headers: the client checks Content-Type for the
        // binary (format=f32) encoding before parsing
        return { ok: true, headers: new Headers({ 'Content-Type': 'application/json' }),
                 text: async () => JSON.stringify({ data: [[1], [2], [3]] }) };
    };
    // fresh module: no dataset loaded, so its cell and gene names are null
    const out = await DataManager.loadLayer({ datasetPath: '/d.zarr', layerName: 'X', cols: [4] });
    assert.deepEqual(out.data, [1, 2, 3], 'the one-gene answer is flattened like any gene request');
    assert.match(urls[0], /cols=4/);
});

test('a gene table without a varp section offers nothing there', () => {
    assert.deepEqual(listed('varp', [], { var: { columns: [] } }, 'genes'), []);
});

test('a saved obs column that leaves out `column`, or has it as null, is the one the list offers', () => {
    const [group] = listed('obs', [], { obs: { columns: ['batch', 'score'] } });
    for (const column of [{ column: '' }, {}, { column: null }]) {
        const saved = { type: 'obs', key: 'score', ...column };
        assert.deepEqual(group.items.map(i => [i.text, sameTableColumn(saved, i.ref)]), [['batch', false], ['score', true]], JSON.stringify(column));
    }
});

test('the table\'s own index is not listed: the ID column shows it', () => {
    const got = listed('obs', [], { obs: { columns: ['_index', 'donor'] } })[0].items;
    assert.deepEqual(got.map(i => i.text), ['donor']);
});

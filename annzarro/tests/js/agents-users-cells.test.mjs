import { test } from 'node:test';
import assert from 'node:assert/strict';
import { withUsersCells } from '../../../static/js/agents/users-cells.js';

const S = '<cell name>';

const view = (cell, search, values) => ({ v: 1, subset: { where: [{ col: '_index', op: 'in', values }] }, layout: { v: 1, hierarchy: [], panelConfigs: {
    'gene-plot-a': { title: `Counts in ${cell}`, color: { type: 'layer', key: 'L', column: cell, locked: true } },
    'cell-table-a': { searchText: search } } } });
const LIVE = view('CELL_1', 'CELL_2', ['CELL_1', 'CELL_3']);
const TOLD = view(S, S, [S]);

test('a view sent back unchanged is the view on screen', () => {
    assert.deepEqual(withUsersCells({ name: 'n', view: TOLD }, LIVE), { name: 'n', view: LIVE });
});

test('a set without the stand-in is the same object', () => {
    const document = { view: LIVE };
    assert.equal(withUsersCells(document, TOLD), document);
});

test('where the user locks no cell the plot follows the focus, and another plot\'s cell is never taken', () => {
    const other = view('CELL_1', '', ['CELL_1']);
    other.layout.panelConfigs['gene-plot-a'].color.key = 'another layer';
    for (const live of [other, null]) {
        const { color } = withUsersCells({ view: TOLD }, live).view.layout.panelConfigs['gene-plot-a'];
        assert.deepEqual(color, { type: 'layer', key: 'L' });
    }
    assert.equal(withUsersCells({ view: TOLD }, null).view.layout.panelConfigs['cell-table-a'].searchText, '');
});

test('a condition the user does not have keeps the stand-in: it never shows more cells without a word', () => {
    const live = { ...LIVE, subset: { where: [{ col: 'grp', op: 'in', values: ['a'] }] } };
    assert.deepEqual(withUsersCells({ view: TOLD }, live).view.subset.where[0].values, [S]);
});

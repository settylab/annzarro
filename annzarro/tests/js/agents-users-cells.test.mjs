import { test } from 'node:test';
import assert from 'node:assert/strict';
import { cellsUnknown, withUsersCells } from '../../../static/js/agents/users-cells.js';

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

const names = (values, op = 'in') => ({ col: '_index', op, values });
const AGE = { col: 'age', op: '>', value: 40 };
const back = (where, mine) => withUsersCells({ view: { ...TOLD, subset: { where } } }, { ...LIVE, subset: { where: mine } }).view.subset.where;

test('the user\'s condition is found wherever it stands, also in a group and as a part of a name', () => {
    assert.deepEqual(back([names([S])], [AGE, names(['u1', 'u2'])]), [names(['u1', 'u2'])]);
    assert.deepEqual(back([AGE, { any: [names([S]), AGE] }], [{ all: [names(['u1'])] }]), [AGE, { any: [names(['u1']), AGE] }]);
    const part = (value) => ({ col: '_index', op: 'contains', value });
    assert.deepEqual(back([part(S)], [names(['u1']), part('u')]), [part('u')]);
});

test('of two conditions of the user none is guessed, and the card says so', () => {
    const where = back([names([S])], [names(['u1']), names(['u2'])]);
    assert.deepEqual(where, [names([S])]);
    assert.match(cellsUnknown({ view: { subset: { where } } }), /could not be matched to your view/);
    assert.equal(cellsUnknown({ view: { subset: { where: back([names([S])], [names(['u1'])]) } } }), '');
    assert.equal(cellsUnknown({ view: {} }), '');
});

test('where the user has no focused cell the stand-in goes', () => {
    const view = { ...TOLD, constants: { focusedCell: S, focusedGene: 'g1' } };
    for (const live of [{ ...LIVE, constants: { focusedCell: null } }, { ...LIVE, constants: {} }, null]) {
        assert.deepEqual(withUsersCells({ view }, live).view.constants, { focusedGene: 'g1' });
    }
});

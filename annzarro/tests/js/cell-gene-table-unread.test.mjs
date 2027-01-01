/**
 * What a Cell-Gene Plot says of a table that gives it no genes: its own reason, and nothing while the table is still on its way.
 *
 * Run:  node --test annzarro/tests/js/cell-gene-table-unread.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { resolveSourceOf, tableUnread } from '../../../static/js/panels/cell-gene/source-resolve.js';
import { gateState } from '../../../static/js/utils/score-source-panels.js';

const said = (status) => {
    const cache = new Map();
    const source = { kind: 'table', title: 'Genes 1', gate: () => status && gateState(status), recipe: () => ({ genes: ['g'], down: [] }) };
    return tableUnread([{ gene: 'g' }, { source: 't' }], (id) => resolveSourceOf(id, { panelId: 'p', cache, hasGene: () => true, perGroup: () => false, adapter: { get: () => source } }));
};

test('a table that failed says why in words, not the code of the reason', () => {
    assert.equal(said({ state: 'failed', reason: 'score', detail: "The column 'set' could not be read." }), "The genes of 'Genes 1' could not be read: The column 'set' could not be read.");
    assert.match(said({ state: 'failed', reason: 'the connection ended' }), /the connection ended$/);
    assert.match(said({ state: 'failed', reason: 'score' }), /the table could not be built$/);
});

test('one that is refused, asks first or reads itself is named; one that is read or on its way is not', () => {
    assert.match(said({ state: 'refused', reason: 'size', rows: 5000000 }), /too large to build here/);
    assert.match(said({ state: 'ask' }), /asks before it is built$/);
    assert.match(said({ state: 'cycle' }), /reads itself$/);
    for (const state of ['waiting', 'building', 'idle']) assert.equal(said({ state }), '', state);
    assert.equal(said(null), '');
});

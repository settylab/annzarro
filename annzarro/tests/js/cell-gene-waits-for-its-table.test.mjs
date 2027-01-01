/**
 * A Cell-Gene Plot whose table is not read yet is work under way for that plot alone, until the table can be read or has failed.
 *
 * Run:  node --test annzarro/tests/js/cell-gene-waits-for-its-table.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { resolveSourceOf, waitingOnTable } from '../../../static/js/panels/cell-gene/source-resolve.js';
import { reportWaiting, workUnderWay } from '../../../static/js/utils/settle-bus.js';

const plot = {}, other = {};
let gate = { state: 'building' };
const cache = new Map();
const resolve = (id) => resolveSourceOf(id, { panelId: 'p', cache, hasGene: () => true, perGroup: () => false,
    adapter: { get: () => ({ kind: 'table', title: 'Genes 1', gate: () => gate, recipe: () => ({ genes: ['g'], down: [] }) }) } });

test('the plot that waits says for what, and no other plot is held back', () => {
    const stop = reportWaiting((host) => host === plot && waitingOnTable([{ source: 't' }], resolve)?.title);
    assert.deepEqual(workUnderWay(plot), ['new values of Genes 1']);
    assert.deepEqual(workUnderWay(other), []);
    assert.deepEqual(workUnderWay(), []);
    for (const ended of [{ state: 'failed', message: 'It could not be read.' }, { state: 'refused' }, { state: 'ask' }, { state: 'cycle' }, null]) {
        gate = ended;
        cache.clear();
        assert.deepEqual(workUnderWay(plot), [], JSON.stringify(ended));
    }
    gate = { state: 'building' };
    cache.clear();
    assert.equal(workUnderWay(plot).length, 1);
    stop();
    assert.deepEqual(workUnderWay(plot), [], 'a plot that is closed says nothing');
});

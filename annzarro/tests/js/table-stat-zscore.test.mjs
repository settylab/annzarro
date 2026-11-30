/**
 * Z-score mean of a Cell Table's cells in the Gene Plot (A5 P3, design 1.4): the entry is graded as a cell group's is (offered on a
 * CSC, CSR or dense layer, "offered once the layer's storage layout is known" until then), and its request is the table's bitset as
 * `sets` and `member` with `transform: 'zscore'`, `clip: 10`.
 *
 * Run:  node --test annzarro/tests/js/table-stat-zscore.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.PanelManager = { getPanel: () => null, getAllPanels: () => [], getActivePanels: () => [] };
await import('../../../static/js/utils/group-stat-source.js');
await import('../../../static/js/utils/table-stat-source.js');
const R = await import('../../../static/js/utils/source-registry.js');
const M = await import('../../../static/js/utils/group-stat-model.js');
const { VOCABULARY } = await import('../../../static/js/utils/vocabulary.js');
const { KEPT_STATES } = await import('../../../static/js/utils/group-stat-source.js');

const table = { type: 'table-stat', key: 'cell-table-T', stat: 'mean', layer: 'logged', label: 'Table 1' };

test('the table\'s menu lists z-score mean, graded by the layer\'s layout, with no word about tables', () => {
    const methods = R.getSource('table-stat').aggregate.methods(table);
    const z = methods.options.find((o) => o.value === 'zscore_mean');
    assert.equal(methods.chosen, 'mean');
    assert.equal(z.disabled, true, 'the layout is not known in Node: offered once it is');
    assert.equal(z.title, VOCABULARY.cellGene.zscoreCannot.genesLayoutUnknown);
    assert.ok(!('table' in VOCABULARY.cellGene.zscoreCannot), 'the string that refused a table\'s cells is gone');
    for (const o of methods.options) assert.ok(!/table's cells/.test(o.title || ''), o.value);
});

test('graded on a CSC, CSR or dense layer the entry is offered, on another layout it is not', () => {
    for (const layout of ['csc', 'csr', 'dense']) {
        const z = M.statMenu(table, { logged: 'log' }, { logged: layout }).options.find((o) => o.value === 'zscore_mean');
        assert.equal(z.disabled, false, layout);
    }
    assert.equal(M.statMenu(table, { logged: 'log' }, { logged: 'coo' }).options.find((o) => o.value === 'zscore_mean').disabled, true);
});

test('the request is the table\'s bitset as a member, z-scored with the fixed clip', () => {
    const sets = { t: { encoding: 'bitset-base64', length: 8, data: 'AQ==' } };
    const body = M.memberRequest({ sets }, 'logged', 0, 'zscore');
    assert.deepEqual(body, { shape: 'genes', sets, member: 't', layer: 'logged', thresholds: [0], transform: 'zscore', clip: 10 });
    assert.equal(M.memberRequest({ sets }, 'logged', 0).transform, undefined);
    assert.notEqual(M.momentsHash('k', ['@in'], 'logged', 0, 'zscore'), M.momentsHash('k', ['@in'], 'logged', 0), 'a z-score is asked again');
});

test('a table shares the group\'s notices of the kept gene statistics', () => {
    assert.deepEqual(Object.keys(KEPT_STATES).sort(), ['awaiting', 'computing', 'failed', 'ready']);
});

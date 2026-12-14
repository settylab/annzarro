/**
 * The Cell Grouping panel's link to its ring pie (utils/ring-pie.js): the config it opens, whether the button is offered, which open
 * Count Plot is already this grouping's ring pie, and what a click does.
 *
 * Run:  node --test annzarro/tests/js/ring-pie-link.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });
const L = await import('../../../static/js/panels/cell-count/ring-pie.js');
const M = await import('../../../static/js/utils/count-plot-model.js');
const { cellGroupType } = await import('../../../static/js/utils/cell-group-source.js');
const { startSet, encodeSet } = await import('../../../static/js/utils/axis-aggregate.js');
const { sourceFromSetting } = await import('../../../static/js/panels/cell-count/controls-model.js');
const { RING_WORDS, RING_PIE_WORDS } = await import('../../../static/js/utils/vocabulary-rings.js');

test('the config is a ring pie of the grouping, the groups ring included, and nothing else', () => {
    const config = L.ringPieConfig('cell-grouping-G');
    assert.deepEqual(config, { mode: 'pie', x: { source: { type: 'cell-group', key: 'cell-grouping-G' } }, rings: { by: 'factors', groups: true } });
    // what picking the grouping in the Slices row writes
    const picked = sourceFromSetting(startSet({}, encodeSet(cellGroupType(), 'cell-grouping-G'), 'X'));
    assert.deepEqual(config.x.source, picked);
    // the normaliser keeps it as it is
    const kept = M.normalizeCountPlot({ version: 1, ...config }).config;
    assert.equal(kept.mode, 'pie');
    assert.deepEqual(kept.x.source, config.x.source);
    assert.deepEqual(kept.rings, config.rings);
});

test('the button is offered with two factors or more and says why it is not otherwise', () => {
    const state = (extra) => L.ringPieState({ factors: 2, title: 'Clusters', shown: 5, off: 0, ...extra });
    assert.deepEqual(state({}), { enabled: true, reason: '' });
    assert.deepEqual(state({ factors: 1 }), { enabled: false, reason: RING_WORDS.oneFactor('Clusters') });
    assert.equal(state({ factors: 1 }).reason, "'Clusters' has one factor: its groups are the only ring.");
    assert.deepEqual(state({ shown: 0, off: 3 }), { enabled: false, reason: RING_PIE_WORDS.allOff });
    assert.equal(RING_PIE_WORDS.allOff, 'Every group is turned off: there is nothing to draw.');
    assert.equal(state({ off: 2 }).enabled, true, 'some groups off: the plot says so itself');
    assert.equal(state({ shown: 500 }).enabled, true, 'more groups than a pie takes: the plot has its own ways out');
    assert.equal(state({ factors: 0 }).enabled, false);
});

test('a Count Plot is this grouping\'s ring pie while it is a pie of it with rings; looks do not matter, a mode or source change does', () => {
    const base = { version: 1, mode: 'pie', x: { source: { type: 'cell-group', key: 'g1' } }, rings: { by: 'factors', groups: true } };
    assert.equal(L.isRingPieOf(base, 'g1'), true);
    assert.equal(L.isRingPieOf({ ...base, ring: true, hole: 30, rings: { by: 'factors', ratio: 2, gap: 0 }, names: true }, 'g1'), true);
    assert.equal(L.isRingPieOf({ ...base, rings: { by: 'factors' } }, 'g1'), true, 'without the groups ring too');
    assert.equal(L.isRingPieOf({ ...base, mode: 'bar' }, 'g1'), false);
    assert.equal(L.isRingPieOf(base, 'g2'), false);
    assert.equal(L.isRingPieOf({ ...base, rings: { ratio: 2 } }, 'g1'), false, 'back to groups');
    assert.equal(L.isRingPieOf({ ...base, rings: undefined }, 'g1'), false);
    assert.equal(L.isRingPieOf({ ...base, x: { source: { type: 'obs', key: 'g1' } } }, 'g1'), false);
    assert.equal(L.isRingPieOf(null, 'g1'), false);
});

test('a click reveals the open ring pie of the grouping, or opens a new one beside the panel', () => {
    const calls = [];
    const panels = [
        { id: 'p-bar', type: 'cell-count', config: { mode: 'bar', x: { source: { type: 'cell-group', key: 'g1' } } } },
        { id: 'p-other', type: 'cell-grouping', config: { mode: 'pie', x: { source: { type: 'cell-group', key: 'g1' } }, rings: { by: 'factors' } } },
        { id: 'p-pie', type: 'cell-count', config: L.ringPieConfig('g1') }
    ];
    const deps = { panels: () => panels, reveal: (id) => { calls.push(['reveal', id]); return true; }, open: (config) => { calls.push(['open', config]); return {}; } };
    L.ringPieAction('g1', deps);
    assert.deepEqual(calls, [['reveal', 'p-pie']]);
    calls.length = 0;
    panels[2].config = { ...panels[2].config, mode: 'bar' };
    L.ringPieAction('g1', deps);
    assert.deepEqual(calls, [['open', L.ringPieConfig('g1')]]);
    calls.length = 0;
    L.ringPieAction('g9', deps);
    assert.equal(calls[0][0], 'open');
    // a reveal that finds no tile opens a new plot
    calls.length = 0;
    panels[2].config = L.ringPieConfig('g1');
    L.ringPieAction('g1', { ...deps, reveal: () => false });
    assert.deepEqual(calls.map((c) => c[0]), ['open']);
});

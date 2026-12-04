/**
 * A large plot's level of detail in words (utils/gesture-lod.js): the layout.lod the app passes the Plotly fork, and what the strip
 * and the badge say in each state the fork reports (`plotly_lod`). The stride rule, the points kept and the clock were the app's
 * (B4: lodStride, lodIndices, createLodClock) and are the fork's now (annzarro/perf-083, proposal-B section 2; its specs test them).
 *
 * Run:  node --test annzarro/tests/js/gesture-lod.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const L = await import('../../../static/js/utils/gesture-lod.js');
const { compactCount } = await import('../../../static/js/utils/coverage.js');

test('layout.lod comes from Config: the B4 numbers, edits held; 0 for the minimum turns it off', () => {
    const d = { LOD_MIN_POINTS: 4000000, LOD_BUDGET: 2500000, LOD_MAX_STRIDE: 64, LOD_SETTLE_MS: 150 };
    assert.deepEqual(L.lodLayout(d), { minpoints: 4000000, budget: 2500000, maxstride: 64, settle: 150, edits: 'hold' });
    assert.equal(L.lodLayout({ ...d, LOD_MIN_POINTS: 0 }), null);
    assert.equal(L.lodLayout({}), null);
    assert.equal(L.lodLayout({ ...d, LOD_SETTLE_MS: 0 }).settle, 0, 'a settle time of 0 is kept, not the default');
});

test('a preview says the stride and the visible points, in the plot\'s unit, with an ordinal for each stride', () => {
    const w = L.lodWords({ state: 'preview', stride: 8, total: 20_000_000 }, 'cell');
    assert.equal(w.tag, 'Drawing all points…');
    assert.equal(w.title, `Every 8th cell is shown while the plot opens, moves or is resized; all ${compactCount(20_000_000)} cells are drawn as soon as it is still.`);
    assert.equal(w.badge, 'Preview: every 8th cell');
    const ord = (k) => L.lodWords({ state: 'preview', stride: k, total: 5_000_000 }, 'cell').badge.replace('Preview: every ', '').replace(' cell', '');
    assert.deepEqual([2, 4, 8, 16, 32, 64].map(ord), ['2nd', '4th', '8th', '16th', '32nd', '64th']);
    assert.match(L.lodWords({ state: 'preview', stride: 2, total: 4_000_000 }, 'point').title, /every 2nd point/i);
});

test('a hold says the picture is being updated, with no badge (the old full picture is on screen)', () => {
    const w = L.lodWords({ state: 'stale', stride: 64, total: 95_600_000 }, 'cell');
    assert.equal(w.tag, 'Updating…');
    assert.equal(w.badge, null);
    assert.match(w.title, new RegExp(`all ${compactCount(95_600_000)} cells`));
});

test('the full picture, no level of detail, or a stride of 1 say nothing', () => {
    assert.equal(L.lodWords({ state: 'full', stride: 8, total: 20_000_000 }, 'cell'), null);
    assert.equal(L.lodWords({ state: 'off', stride: 0, total: 200 }, 'cell'), null);
    assert.equal(L.lodWords({ state: 'preview', stride: 0, total: 200 }, 'cell'), null);
});

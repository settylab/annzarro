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

// -- a large 3D plot's rotation preview (scene.lod of the fork, design-next/large-3d-083.md 3.2) ----------------------------------

const D3 = { LOD3D_MIN_POINTS: 4000000, LOD3D_BUDGET: 2500000, LOD3D_MAX_STRIDE: 64,
    LOD3D_MIN_POINTS_TRANSLUCENT: 1500000, LOD3D_BUDGET_TRANSLUCENT: 500000, LOD3D_MAX_STRIDE_TRANSLUCENT: 256, LOD_SETTLE_MS: 150 };
/** The fork's rule: k is 2, doubled while below the maximum and n / k above the budget; none below the minimum. */
const forkStride = (n, lod) => {
    if (!lod || n < lod.minpoints) return null;
    let k = 2;
    while (k < lod.maxstride && n / k > lod.budget) k *= 2;
    return k;
};

test('scene.lod of a large 3D plot: opaque and translucent numbers, no edits key, null when the minimum is 0', async () => {
    assert.deepEqual(L.lod3dLayout(D3, false), { minpoints: 4000000, budget: 2500000, maxstride: 64, settle: 150 });
    assert.deepEqual(L.lod3dLayout(D3, true), { minpoints: 1500000, budget: 500000, maxstride: 256, settle: 150 });
    assert.ok(!('edits' in L.lod3dLayout(D3, false)) && !('edits' in L.lod3dLayout(D3, true)));
    assert.equal(L.lod3dLayout({ ...D3, LOD3D_MIN_POINTS: 0 }, false), null);
    assert.equal(L.lod3dLayout({ ...D3, LOD3D_MIN_POINTS_TRANSLUCENT: 0 }, true), null);
    assert.notEqual(L.lod3dLayout({ ...D3, LOD3D_MIN_POINTS: 0 }, true), null, 'the two minimums are independent');
    assert.equal(L.lod3dLayout({}, false), null);
    assert.equal(L.lod3dLayout({ ...D3, LOD_SETTLE_MS: 0 }, false).settle, 0);
    const { Config } = await import('../../../static/js/config.js');
    assert.deepEqual(L.lod3dLayout(Config.DEFAULTS, false), { minpoints: 4000000, budget: 2500000, maxstride: 64, settle: 150 });
    assert.deepEqual(L.lod3dLayout(Config.DEFAULTS, true), { minpoints: 1500000, budget: 500000, maxstride: 256, settle: 150 });
});

test('the strides the fork then chooses: opaque 2 at 5M to 64 at every cell of the store; translucent 4 to 256', () => {
    const opaque = L.lod3dLayout(D3, false), glass = L.lod3dLayout(D3, true);
    assert.deepEqual([5e6, 1e7, 2e7, 5e7, 95624334].map((n) => forkStride(n, opaque)), [2, 4, 8, 32, 64]);
    assert.equal(forkStride(3999999, opaque), null);
    assert.deepEqual([1.5e6, 2e6, 5e6, 1e7, 2e7, 95624334].map((n) => forkStride(n, glass)), [4, 4, 16, 32, 64, 256]);
    assert.equal(forkStride(1499999, glass), null);
});

test('a 3D preview says it turns or zooms; a 2D one still says opens, moves or is resized', () => {
    const w = L.lodWords({ state: 'preview', stride: 4, total: 20_000_000 }, 'cell', { scene: true });
    assert.equal(w.tag, 'Drawing all points…');
    assert.equal(w.title, `Every 4th cell is shown while the plot turns or zooms; all ${compactCount(20_000_000)} cells are drawn as soon as it is still.`);
    assert.equal(w.badge, 'Preview: every 4th cell');
    assert.match(L.lodWords({ state: 'preview', stride: 4, total: 20_000_000 }, 'cell').title, /while the plot opens, moves or is resized;/);
    assert.equal(L.lodWords({ state: 'full', stride: 4, total: 20_000_000 }, 'cell', { scene: true }), null);
});

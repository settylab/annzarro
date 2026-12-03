/**
 * Gesture-time level of detail of a large plot (B4, plotly-explore-083.md section 8): which stride, which points, what it says, and the
 * clock that decides when a preview starts and when the full draw comes back. Pure.
 *
 * Run:  node --test annzarro/tests/js/gesture-lod.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const L = await import('../../../static/js/utils/gesture-lod.js');
const { compactCount } = await import('../../../static/js/utils/coverage.js');

const LIMITS = { min: 4_000_000, budget: 2_500_000, max: 64 };

test('the stride is the smallest power of two, at least 2, that brings the points within the budget; off under the minimum', () => {
    assert.equal(L.lodStride(3_999_999, LIMITS), 0, 'under the minimum there is no preview');
    assert.equal(L.lodStride(4_000_000, LIMITS), 2);
    assert.equal(L.lodStride(5_000_000, LIMITS), 2, '2,500,000 points exactly fit the budget');
    assert.equal(L.lodStride(5_000_001, LIMITS), 4);
    assert.equal(L.lodStride(20_000_000, LIMITS), 8, 'the measured 22 ms case');
    assert.equal(L.lodStride(95_600_000, LIMITS), 64);
    assert.equal(L.lodStride(1_000_000_000, LIMITS), 64, 'capped');
});

test('a minimum of 0 turns the preview off, whatever the points', () => {
    assert.equal(L.lodStride(50_000_000, { ...LIMITS, min: 0 }), 0);
    assert.equal(L.lodStride(0, LIMITS), 0);
    assert.equal(L.lodStride(NaN, LIMITS), 0);
});

test('the indices of a chunk are 0, k, 2k, ...: index 0 is always there, so no trace with a point vanishes', () => {
    for (const [n, k] of [[1, 8], [8, 8], [9, 8], [100, 7], [100_000, 8]]) {
        const idx = L.lodIndices(n, k);
        assert.ok(idx instanceof Uint32Array);
        assert.equal(idx.length, Math.ceil(n / k), `${n} / ${k}`);
        assert.equal(idx[0], 0);
        assert.equal(idx[idx.length - 1], (idx.length - 1) * k);
        assert.ok(idx[idx.length - 1] < n);
    }
    assert.equal(L.lodIndices(0, 8).length, 0, 'an empty trace has none');
});

test('the words: an ordinal for each stride, the count as the Large plot tag says it, the unit the plot has', () => {
    const w = L.lodWords(8, 20_000_000, 'cell');
    assert.equal(w.tag, 'Preview while moving');
    assert.equal(w.title, `While you pan or zoom, every 8th cell is drawn so the plot keeps up. All ${compactCount(20_000_000)} cells are drawn again as soon as you stop.`);
    assert.equal(w.badge, 'Preview: every 8th cell');
    const ord = (k) => L.lodWords(k, 5_000_000, 'cell').badge.replace('Preview: every ', '').replace(' cell', '');
    assert.deepEqual([2, 4, 8, 16, 32, 64].map(ord), ['2nd', '4th', '8th', '16th', '32nd', '64th']);
    assert.match(L.lodWords(2, 4_000_000, 'point').title, /every 2nd point/);
});

/** A clock whose time is the test's. */
function world(settleMs = 150) {
    const log = [];
    let now = 0;
    const timers = new Map();
    let next = 1;
    const clock = L.createLodClock({
        settleMs,
        later: (fn, ms) => { const id = next++; timers.set(id, { at: now + ms, fn }); return id; },
        cancel: (id) => timers.delete(id),
        onPreview: () => log.push('preview'),
        onSettle: (why) => log.push(`settle:${why}`)
    });
    const advance = (ms) => {
        now += ms;
        for (const [id, t] of [...timers]) if (t.at <= now) { timers.delete(id); t.fn(); }
    };
    return { clock, log, advance };
}

test('a gesture previews at once; each further event restarts the 150 ms; one full draw after the last', () => {
    const { clock, log, advance } = world();
    assert.equal(clock.state, 'ready');
    clock.gesture();
    assert.equal(clock.state, 'preview');
    assert.deepEqual(log, ['preview']);
    advance(100);
    clock.gesture();
    advance(100);
    clock.gesture();
    advance(149);
    assert.equal(clock.state, 'preview', 'still inside the last 150 ms');
    advance(1);
    assert.equal(clock.state, 'ready');
    assert.deepEqual(log, ['preview', 'settle:idle'], 'one preview start and one full draw for the whole gesture');
});

test('settle() ends a preview at once, with the reason; a second one does nothing', () => {
    const { clock, log, advance } = world();
    clock.gesture();
    clock.settle('blur');
    assert.equal(clock.state, 'ready');
    clock.settle('blur');
    advance(1000);
    assert.deepEqual(log, ['preview', 'settle:blur'], 'the timer was cancelled: no second full draw');
});

test('a gesture after a settle is a new preview', () => {
    const { clock, log, advance } = world();
    clock.gesture();
    advance(150);
    clock.gesture();
    advance(150);
    assert.deepEqual(log, ['preview', 'settle:idle', 'preview', 'settle:idle']);
});

test('settle() with nothing in preview does nothing: an export of a settled plot draws nothing more', () => {
    const { clock, log } = world();
    clock.settle('export');
    assert.deepEqual(log, []);
});

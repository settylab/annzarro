/**
 * The swarm's offsets (utils/swarm-layout.js, design 0.9.1 section 1.3): the beeswarm, its two reasons to fall back to
 * jitter (`count`, `fit`), and the density-shaped jitter. Fixed inputs, no randomness; timing is never asserted
 * (scripts/bench_swarm_layout.mjs measures it).
 *
 * Run:  node --test annzarro/tests/js/swarm-layout.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const S = await import('../../../static/js/utils/swarm-layout.js');

/** values spread evenly over [0, 1], in a fixed shuffled order */
const spread = (n) => Float64Array.from({ length: n }, (_, i) => ((i * 7919) % n) / n);
const WIDE = { dValue: 0.02, dSlot: 0.1, halfWidth: 10 };

function minDistance(values, offsets, { dValue, dSlot }) {
    let min = Infinity;
    for (let i = 0; i < values.length; i++) {
        for (let j = i + 1; j < values.length; j++) {
            const dy = (values[i] - values[j]) / dValue;
            if (Math.abs(dy) >= 1) continue;
            const dx = (offsets[i] - offsets[j]) / dSlot;
            min = Math.min(min, Math.hypot(dx, dy));
        }
    }
    return min;
}

test('a beeswarm keeps every pair of points one diameter apart', () => {
    const values = spread(300);
    const r = S.swarmOffsets(values, WIDE);
    assert.equal(r.beeswarm, true);
    assert.equal(r.reason, null);
    assert.ok(minDistance(values, r.offsets, WIDE) >= 1 - 1e-6);
});

test('a symmetric input gives a symmetric swarm', () => {
    const values = Float64Array.from([0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1]);
    const r = S.swarmOffsets(values, { dValue: 0.1, dSlot: 1, halfWidth: 10 });
    assert.equal(r.beeswarm, true);
    const sorted = (xs) => Array.from(xs).sort((a, b) => a - b);
    const low = sorted(r.offsets.slice(0, 5));
    assert.ok(low.every((x) => Math.abs(x) < 3));
    // five equal values: -2, -1, 0, 1, 2 (in slot units) with the odd one at the centre
    assert.deepEqual(low.map((x) => Math.round(x * 1e6) / 1e6), [-2, -1, 0, 1, 2]);
    const high = sorted(r.offsets.slice(5));
    assert.ok(Math.abs(high[0] + high[high.length - 1]) < 1e-6, 'seven equal values: mirror images');
});

test('the same values, sizes and order give the same offsets', () => {
    const values = spread(200);
    const a = S.swarmOffsets(values, WIDE).offsets;
    const b = S.swarmOffsets(values, WIDE).offsets;
    assert.deepEqual(Array.from(a), Array.from(b));
});

test('a permuted input order lays the same values out the same', () => {
    const base = Float64Array.from({ length: 60 }, (_, i) => Math.floor(i / 3) / 20);   // ties, so order could matter
    const perm = Array.from({ length: 60 }, (_, i) => (i * 17) % 60);
    const permuted = Float64Array.from(perm, (i) => base[i]);
    const a = S.swarmOffsets(base, WIDE).offsets;
    const b = S.swarmOffsets(permuted, WIDE).offsets;
    // ties are broken by index, so compare the multiset of (value, |offset|) pairs
    const pairs = (v, o) => Array.from(v, (x, i) => `${x}:${Math.abs(o[i]).toFixed(6)}`).sort();
    assert.deepEqual(pairs(base, a), pairs(permuted, b));
});

test('0, 1 and 2 points', () => {
    assert.equal(S.swarmOffsets(new Float64Array(0), WIDE).beeswarm, true);
    assert.equal(S.swarmOffsets(new Float64Array(0), WIDE).offsets.length, 0);
    const one = S.swarmOffsets(Float64Array.from([3]), WIDE);
    assert.equal(one.beeswarm, true);
    assert.equal(one.offsets[0], 0);
    const two = S.swarmOffsets(Float64Array.from([3, 3]), WIDE);
    assert.equal(two.beeswarm, true);
    assert.ok(Math.abs(two.offsets[0] - two.offsets[1]) >= WIDE.dSlot - 1e-9);
});

test('more points than the cap is jitter for the count, with no layout run', () => {
    const cap = S.BEESWARM_MAX_POINTS;
    const roomy = { dValue: 1e-7, dSlot: 0.001, halfWidth: 1e6 };
    const over = S.swarmOffsets(spread(cap + 1), roomy);
    assert.deepEqual([over.beeswarm, over.reason], [false, 'count']);
    const at = S.swarmOffsets(spread(cap), roomy);
    assert.deepEqual([at.beeswarm, at.reason], [true, null]);
    // the cap is an option too
    const small = S.swarmOffsets(spread(11), { ...roomy, maxPoints: 10 });
    assert.deepEqual([small.beeswarm, small.reason], [false, 'count']);
});

test('many equal values in a narrow slot are jitter for fit, from the row check alone', () => {
    const values = new Float64Array(500);                  // 500 cells at exactly 0
    const r = S.swarmOffsets(values, { dValue: 0.1, dSlot: 1, halfWidth: 5 });
    assert.deepEqual([r.beeswarm, r.reason], [false, 'fit']);
    assert.equal(r.offsets.length, 500);
});

test('a swarm that passes the row check but overflows is jitter for fit, and fits at a smaller diameter', () => {
    // each strip half a diameter high holds one point, so the row check passes; but a point 0.6 diameters above
    // another must sit 0.8 diameters aside, further than this slot's half width allows
    const values = Float64Array.from([0, 0.6, 1.2]);
    const tight = { dValue: 1, dSlot: 1, halfWidth: 0.8 };
    const r = S.swarmOffsets(values, tight);
    assert.deepEqual([r.beeswarm, r.reason], [false, 'fit']);
    const smaller = S.swarmOffsets(values, { ...tight, dValue: 0.2, dSlot: 0.2 });
    assert.equal(smaller.beeswarm, true);
});

test('Layout: Jitter asks for jitter, with no reason', () => {
    const r = S.swarmOffsets(spread(50), { ...WIDE, layout: 'jitter' });
    assert.deepEqual([r.beeswarm, r.reason], [false, null]);
});

test('jitter stays inside the density curve, and is identical across calls', () => {
    const x = Float64Array.from([0, 0.5, 1]);
    const y = Float64Array.from([0, 2, 0]);               // a peak at the middle, none at the ends
    const values = spread(400);
    const halfWidth = 3;
    const a = S.jitterOffsets(values, halfWidth, { x, y });
    const b = S.jitterOffsets(values, halfWidth, { x, y });
    assert.deepEqual(Array.from(a), Array.from(b));
    for (let i = 0; i < values.length; i++) {
        const share = 1 - Math.abs(values[i] - 0.5) * 2;   // the triangle, peak 1
        assert.ok(Math.abs(a[i]) <= share * halfWidth + 1e-9, `${i}: |${a[i]}| inside ${share * halfWidth}`);
    }
    assert.ok(a.some((v) => Math.abs(v) > 0.5 * halfWidth), 'the middle uses most of the width');
    // no density: uniform inside the half width
    const flat = S.jitterOffsets(values, halfWidth);
    assert.ok(flat.every((v) => Math.abs(v) <= halfWidth));
});

test('non-finite values get offset 0 and do not stop the layout', () => {
    const values = Float64Array.from([1, NaN, 1, Infinity, 2]);
    const r = S.swarmOffsets(values, { dValue: 0.1, dSlot: 1, halfWidth: 5 });
    assert.equal(r.beeswarm, true);
    assert.equal(r.offsets[1], 0);
    assert.equal(r.offsets[3], 0);
    assert.notEqual(r.offsets[0], r.offsets[2]);
});

/**
 * The slider scales (static/js/utils/slider-scales.js): point size and
 * opacity on log tracks, colour min/max in quantile space.
 *
 * Each mapping must be monotone, hit its ends exactly (opacity 1.0 must be
 * reachable) and invert: value -> position -> value gives the value back.
 *
 * Run:  node --test annzarro/tests/js/slider-scales.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {
    SLIDER_STEPS, POINT_SIZE_RANGE, OPACITY_RANGE, pointSizeScale, opacityScale, logScale,
    quantileScale, mirroredScale, sortedSample, capTies, capEndTies, END_EASE, trackDecimals, roundOnTrack, formatOnTrack, valueOnTrack, thumbHolds, nextNotch, gridStep, zeroMagnet, trackValue, valueAt, roundSig, snapPointSize, SIZE_STEP
} from '../../../static/js/utils/slider-scales.js';

const close = (a, b, tol = 1e-9) => Math.abs(a - b) <= tol * Math.max(1, Math.abs(b));
const positions = Array.from({ length: 101 }, (_, i) => i / 100);

function assertMonotone(scale, label) {
    let prev = -Infinity;
    for (const p of positions) {
        const v = scale.fromPos(p);
        assert.ok(v >= prev, `${label}: fromPos(${p}) = ${v} < ${prev}`);
        prev = v;
    }
}

for (const [label, scale, range] of [['size', pointSizeScale, POINT_SIZE_RANGE], ['opacity', opacityScale, OPACITY_RANGE]]) {
    test(`${label}: log track is monotone with exact ends`, () => {
        assertMonotone(scale, label);
        assert.equal(scale.fromPos(0), range.min);
        assert.equal(scale.fromPos(1), range.max);
        assert.equal(valueAt(scale, SLIDER_STEPS), range.max);
        assert.equal(scale.toPos(range.min), 0);
        assert.equal(scale.toPos(range.max), 1);
    });

    test(`${label}: value -> position -> value round-trips`, () => {
        for (const p of positions) {
            const v = scale.fromPos(p);
            assert.ok(close(scale.toPos(v), p), `${label} toPos(fromPos(${p}))`);
            assert.ok(close(scale.fromPos(scale.toPos(v)), v), `${label} fromPos(toPos(${v}))`);
        }
    });

    test(`${label}: values off the track pin the thumb to its ends`, () => {
        assert.equal(scale.toPos(range.min / 2), 0);
        assert.equal(scale.toPos(range.max * 2), 1);
        assert.equal(scale.toPos(0), 0);
        assert.equal(scale.toPos(NaN), 0);
    });
}

test('opacity 1.0 is reached exactly at the right end of the track', () => {
    assert.equal(valueAt(opacityScale, SLIDER_STEPS), 1);
    assert.equal(roundSig(valueAt(opacityScale, SLIDER_STEPS)), 1);
    assert.equal(trackValue(opacityScale, 1), SLIDER_STEPS);
});

test('the bottom 10% of the tracks is the low range large plots need', () => {
    // at 95.6M cells: size about 0.3-2 px, opacity about 0.005-0.2
    const size10 = snapPointSize(valueAt(pointSizeScale, SLIDER_STEPS / 10));
    const opacity10 = valueAt(opacityScale, SLIDER_STEPS / 10);
    assert.equal(size10, 0.392, `size at 10%: ${size10}`);   // the smallest size scattergl draws
    assert.ok(opacity10 > 0.002 && opacity10 < 0.005, `opacity at 10%: ${opacity10}`);
    // and the useful ranges span a good part of the track, not its bottom tenth
    assert.ok(pointSizeScale.toPos(2) - pointSizeScale.toPos(0.3) > 0.35);
    assert.ok(opacityScale.toPos(0.2) - opacityScale.toPos(0.005) > 0.5);
});

test('old linear values (links saved before the log track) keep their value', () => {
    // the track shows them as near as it can; the setting itself is not touched
    for (const v of [0.5, 1, 5, 12.3, 20]) {
        const t = trackValue(pointSizeScale, v);
        assert.ok(Math.abs(valueAt(pointSizeScale, t) - v) / v < 0.005, `size ${v}`);
    }
    for (const v of [0.01, 0.05, 0.7, 1]) {
        const t = trackValue(opacityScale, v);
        assert.ok(Math.abs(valueAt(opacityScale, t) - v) / v < 0.005, `opacity ${v}`);
    }
});

test('logScale ends are exact for any bounds', () => {
    const s = logScale(0.003, 7);
    assert.equal(s.fromPos(0), 0.003);
    assert.equal(s.fromPos(1), 7);
    assert.equal(s.fromPos(-1), 0.003);
    assert.equal(s.fromPos(2), 7);
});

test('roundSig keeps two significant digits', () => {
    assert.equal(roundSig(0.0036812), 0.0037);
    assert.equal(roundSig(12.345), 12);
    assert.equal(roundSig(0), 0);
});

// --- colour: quantile scale ---

/** A skewed column like FN1 on Tahoe: 99th percentile 30, max 725. */
function skewed(n = 20000) {
    const v = new Float32Array(n);
    let seed = 7;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    for (let i = 0; i < n; i++) v[i] = Math.round(Math.exp(rnd() * 3.4));   // 1..30
    v[0] = 725; v[1] = 400; v[2] = 1;
    return v;
}

/** The default (eased) scale and the even percentile track (`ease: null`): the lookup properties hold on both. */
for (const [tag, opts] of [['', {}], [' (ease: null)', { ease: null }]]) {
    test(`quantile${tag}: monotone, exact ends, inverse round-trip`, () => {
        const values = Float64Array.from({ length: 5000 }, (_, i) => Math.sinh((i - 2500) / 400));
        const s = quantileScale(values, opts);
        assertMonotone(s, 'quantile');
        assert.equal(s.fromPos(0), Math.sinh(-2500 / 400));
        assert.equal(s.fromPos(1), Math.sinh(2499 / 400));
        assert.equal(s.toPos(s.min, 'low'), 0);
        assert.equal(s.toPos(s.max, 'high'), 1);
        for (const p of positions) {
            const v = s.fromPos(p);
            assert.ok(close(s.toPos(v), p, 1e-9), `toPos(fromPos(${p}))`);
            assert.ok(close(s.fromPos(s.toPos(v)), v, 1e-9), `fromPos(toPos(${v}))`);
        }
    });
}

test('quantile: a skewed column uses the track, a linear track would not', () => {
    const v = skewed();
    const s = quantileScale(v);
    assert.equal(s.min, 1);
    assert.equal(s.max, 725);
    // 30 is the 93.5th percentile: its place on the eased track is w^-1(0.9355) = 0.820
    assert.ok(Math.abs(s.toPos(30, 'high') - 0.820) < 0.005, `30 at ${s.toPos(30, 'high')}`);
    assert.ok(s.fromPos(0.1) < 10, `10% -> ${s.fromPos(0.1)}`);
    // on the even percentile track it is near the top
    const even = quantileScale(v, { ease: null });
    assert.ok(even.toPos(30, 'high') > 0.9, `30 at ${even.toPos(30, 'high')}`);
    assert.ok(even.fromPos(0.1) < 10);
});

for (const [tag, opts] of [['', {}], [' (ease: null)', { ease: null }]]) {
    test(`quantile${tag}: ties hold a stretch; min thumbs take its left end, max thumbs its right`, () => {
        const values = [...Array(100).keys(), 50];      // 50 twice: a run under the cap
        const s = quantileScale(values, opts);
        const lo = s.toPos(50, 'low'), hi = s.toPos(50, 'high');
        assert.ok(lo < hi);
        assert.equal(s.fromPos(lo), 50);
        assert.equal(s.fromPos(hi), 50);
        assert.equal(s.fromPos((lo + hi) / 2), 50);
    });
}

test('quantile: the zeros of a sparse gene hold at most TIE_SHARE of the track', () => {
    // expressed in 1% of cells: without the cap, 99% of the track would read 0
    const v = new Float32Array(100000);
    for (let i = 0; i < 1000; i++) v[i * 100] = 1 + i / 100;
    const s = quantileScale(v);
    assert.equal(s.min, 0);
    assert.ok(s.toPos(0, 'high') <= 0.021, `zeros end at ${s.toPos(0, 'high')}`);
    assert.ok(s.fromPos(0.5) > 4 && s.fromPos(0.5) < 7, `middle: ${s.fromPos(0.5)}`);
    assert.equal(s.fromPos(1), Math.fround(1 + 999 / 100));
});

test('capTies leaves continuous values alone and bounds a few-valued column', () => {
    const q = Float64Array.from([1, 2, 3, 4, 5]);
    assert.equal(capTies(q), q);
    const few = capTies(Float64Array.from([0, 0, 0, 0, 1, 1, 2]));
    assert.deepEqual([...few], [0, 1, 2]);
});

for (const [tag, opts] of [['', {}], [' (ease: null)', { ease: null }]]) {
    test(`quantile${tag}: a long array is sampled, keeping its exact min and max`, () => {
        const n = 1_000_003, v = new Float32Array(n);
        for (let i = 0; i < n; i++) v[i] = (i * 7919) % 1000;
        v[123457] = -5; v[777777] = 5000;          // off the sampling stride
        const q = sortedSample(v, 10000);
        assert.ok(q.length <= 10100, `sample of ${q.length}`);
        assert.equal(q[0], -5);
        assert.equal(q[q.length - 1], 5000);
        const s = quantileScale(v, { maxSample: 10000, ...opts });
        assert.equal(s.fromPos(0), -5);
        assert.equal(s.fromPos(1), 5000);
    });
}

for (const [tag, opts] of [['', {}], [' (ease: null)', { ease: null }]]) {
    test(`quantile${tag}: NaN, null and empty strings are missing, not zero`, () => {
        const s = quantileScale([NaN, null, '', undefined, 3, 4], opts);
        assert.equal(s.min, 3);
        assert.equal(s.max, 4);
        assert.equal(quantileScale([NaN, null], opts), null);
        assert.equal(quantileScale(new Float32Array([NaN, Infinity]), opts), null);
    });
}

for (const [tag, opts] of [['', {}], [' (ease: null)', { ease: null }]]) {
    test(`quantile${tag}: a constant column is flagged and maps to its value`, () => {
        const s = quantileScale([2.5, 2.5, 2.5], opts);
        assert.equal(s.constant, true);
        assert.equal(s.fromPos(0), 2.5);
        assert.equal(s.fromPos(1), 2.5);
        assert.equal(s.toPos(2.5, 'low'), 0);
        assert.equal(s.toPos(2.5, 'high'), 1);
    });
}

for (const [tag, opts] of [['', {}], [' (ease: null)', { ease: null }]]) {
    test(`centred at 0${tag}: the min thumb mirrors the max thumb position for position`, () => {
        const values = [-3, -1, -0.5, 0.2, 0.4, 2, 8];
        const abs = quantileScale(values, { transform: Math.abs, ...opts });
        const min = mirroredScale(abs);
        assert.equal(abs.max, 8);
        assert.equal(min.fromPos(0), -8);
        assert.equal(min.fromPos(1), -abs.min);
        for (const p of positions) {
            assert.ok(close(min.fromPos(1 - p), -abs.fromPos(p)), `p=${p}`);
            const v = min.fromPos(p);
            assert.ok(close(min.fromPos(min.toPos(v)), v), `round-trip ${v}`);
        }
        assertMonotone(min, 'mirrored');
        // a min thumb on -max sits at the left end, on -min at the right end
        assert.equal(min.toPos(-8, 'low'), 0);
        assert.equal(min.toPos(-abs.min, 'high'), 1);
    });
}

test('snapped sizes: whole steps of 100/255 px, at least one', () => {
    assert.equal(snapPointSize(5), 5.1);
    assert.equal(snapPointSize(0.92), 0.784);
    assert.equal(snapPointSize(0.1), 0.392);     // rounds to 0 steps: a stray marker; one step instead
    assert.equal(snapPointSize(20), 20);
    for (let k = 1; k <= 255; k++) {
        const v = snapPointSize(k * SIZE_STEP);
        assert.equal(Math.round(255 * v / 100), k, `step ${k}: ${v}`);   // the 3-digit value draws that step
    }
});

test('the size track reaches every step and never skips one', () => {
    let prev = 0, seen = new Set();
    for (let t = 0; t <= SLIDER_STEPS; t++) {
        const k = Math.round(snapPointSize(valueAt(pointSizeScale, t)) / SIZE_STEP);
        assert.ok(k === prev || k === prev + 1 || t === 0, `track ${t}: step ${prev} -> ${k}`);
        seen.add(k); prev = k;
    }
    assert.equal(seen.size, 51);                     // 1..51 steps: 0.392 .. 20 px
});

// ---- colorTrackScales (Values pop-over, 0.8.2) ----
import { colorTrackScales } from '../../../static/js/utils/slider-scales.js';

const trackValues = Float64Array.from({ length: 500 }, (_, i) => Math.pow(i / 50, 2) - 20);

test('colorTrackScales without a center is one quantile scale for both thumbs', () => {
    const t = colorTrackScales(trackValues, null);
    const ref = quantileScale(trackValues);
    assert.equal(t.min, t.max);
    for (const p of positions) assert.equal(t.max.fromPos(p), ref.fromPos(p));
    assert.equal(colorTrackScales([NaN, Infinity], null), null);
});

test('colorTrackScales at center 0 is the Cell Plot\'s centered pair', () => {
    const t = colorTrackScales(trackValues, 0);
    const abs = quantileScale(trackValues, { transform: Math.abs });
    const mir = mirroredScale(abs);
    for (const p of positions) {
        assert.equal(t.max.fromPos(p), abs.fromPos(p));
        assert.equal(t.min.fromPos(p), mir.fromPos(p));
    }
});

test('colorTrackScales at center 2 mirrors the min thumb about 2 and inverts', () => {
    const t = colorTrackScales(trackValues, 2);
    for (const p of positions) {
        assert.ok(close(t.min.fromPos(1 - p) - 2, -(t.max.fromPos(p) - 2)), `p=${p}`);
        assert.ok(t.max.fromPos(p) >= 2);
    }
    assertMonotone(t.min, 'min');
    assertMonotone(t.max, 'max');
    for (const p of [0.1, 0.5, 0.9]) {
        assert.ok(close(t.max.toPos(t.max.fromPos(p), 'low'), p, 1e-6), `max ${p}`);
        assert.ok(close(t.min.toPos(t.min.fromPos(p), 'low'), p, 1e-6), `min ${p}`);
    }
    assert.equal(t.max.min, t.max.fromPos(0));
    assert.equal(t.min.max, t.min.fromPos(1));
});

// ---- the triangular end ease (0.9.0): shallow ends, finer resolution towards both ends ----

const rngOf = (seed) => () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
function normals(n, seed, map = (z) => z) {
    const rnd = rngOf(seed), v = new Float64Array(n);
    for (let i = 0; i < n; i++) v[i] = map(Math.sqrt(-2 * Math.log(rnd() + 1e-12)) * Math.cos(2 * Math.PI * rnd()), rnd);
    return v;
}
const N = 100000;   // below 2 * QUANTILE_SAMPLE, so the scale is not sampled
const shapes = {
    'N(0, 1)': normals(N, 11),
    'heavy tails': normals(N, 12, (z) => z * Math.exp(0.8 * z)),
    'uniform': Float64Array.from({ length: N }, (_, i) => ((i * 7919) % N) / N),
    'two clusters': normals(N, 13, (z, rnd) => z * 0.3 + (rnd() < 0.5 ? 0 : 5))
};
const trackValues1001 = Array.from({ length: SLIDER_STEPS + 1 }, (_, t) => t);
const sortedOf = (v) => Float64Array.from(v).sort();
const pct = (sorted, p) => sorted[Math.floor(p * (sorted.length - 1))];
const lowSteps = (s, limit) => trackValues1001.filter((t) => valueAt(s, t) <= limit).length;
const highSteps = (s, limit) => trackValues1001.filter((t) => valueAt(s, t) >= limit).length;
/** Largest value jump of one step among the first and the last 100 steps, in percent of the value range. */
function endJumps(s) {
    const range = s.max - s.min;
    const jump = (from, to) => {
        let worst = 0;
        for (let t = from; t < to; t++) worst = Math.max(worst, (valueAt(s, t + 1) - valueAt(s, t)) / range * 100);
        return worst;
    };
    return [jump(0, 100), jump(SLIDER_STEPS - 100, SLIDER_STEPS)];
}

test('END_EASE: a triangle density, symmetric about the middle, exactly invertible', () => {
    for (const [t, w] of [[0, 0], [0.1, 0.02], [0.25, 0.125], [0.5, 0.5], [1, 1]]) assert.ok(Math.abs(END_EASE.fromPos(t) - w) < 1e-15, `w(${t})`);
    let prev = -1;
    for (const t of trackValues1001) {
        const x = t / SLIDER_STEPS, w = END_EASE.fromPos(x);
        assert.ok(w > prev, `strictly increasing at ${x}`);
        prev = w;
        assert.ok(Math.abs(END_EASE.fromPos(1 - x) - (1 - w)) < 1e-12, `symmetry at ${x}`);
        assert.ok(Math.abs(END_EASE.toPos(w) - x) < 1e-12, `inverse at ${x}`);
    }
});

test('the outer cells get 71 / 158 / 224 steps each end (10 / 50 / 100 on the even track)', () => {
    for (const [name, v] of Object.entries(shapes)) {
        const sorted = sortedOf(v);
        for (const [ease, want] of [[END_EASE, [71, 158, 224]], [null, [10, 50, 100]]]) {
            const s = quantileScale(v, { ease });
            [0.01, 0.05, 0.1].forEach((p, k) => {
                const lo = lowSteps(s, pct(sorted, p)), hi = highSteps(s, pct(sorted, 1 - p));
                assert.ok(Math.abs(lo - want[k]) <= 2, `${name} ${ease ? 'eased' : 'even'} low ${p}: ${lo}`);
                assert.ok(Math.abs(hi - want[k]) <= 2, `${name} ${ease ? 'eased' : 'even'} high ${p}: ${hi}`);
            });
        }
    }
});

test('end sensitivity: no shape jumps more at its ends than on the even track; N(0, 1) at most 4%', () => {
    for (const [name, v] of Object.entries(shapes)) {
        const eased = endJumps(quantileScale(v)), even = endJumps(quantileScale(v, { ease: null }));
        assert.ok(eased[0] <= even[0] && eased[1] <= even[1], `${name}: ${eased} vs ${even}`);
    }
    const [lo, hi] = endJumps(quantileScale(shapes['N(0, 1)']));
    assert.ok(lo <= 4 && hi <= 4, `N(0, 1) ends jump ${lo} / ${hi}`);
    const [elo, ehi] = endJumps(quantileScale(shapes['N(0, 1)'], { ease: null }));
    assert.ok(elo > 10 && ehi > 10, `the even track would jump ${elo} / ${ehi}`);
});

test('the middle is bounded: the central half of the cells holds 29% of the track, the median stays in the middle', () => {
    for (const [name, v] of Object.entries(shapes)) {
        const s = quantileScale(v), sorted = sortedOf(v);
        const span = s.toPos(pct(sorted, 0.75), 'high') - s.toPos(pct(sorted, 0.25), 'low');
        assert.ok(Math.abs(span - 0.2929) < 0.01, `${name}: ${span}`);
        assert.equal(s.fromPos(0.5), quantileScale(v, { ease: null }).fromPos(0.5), name);
    }
});

test('capEndTies cuts only the runs touching an end', () => {
    // 1000 values: 300 zeros, a 20-value interior run, 679 distinct values above, 1 maximum
    const q = Float64Array.from([...Array(300).fill(0), ...Array.from({ length: 300 }, (_, i) => 1 + i), ...Array(20).fill(500), ...Array.from({ length: 379 }, (_, i) => 600 + i), 5000]);
    const out = capEndTies(q, END_EASE);
    const keep = Math.max(1, Math.floor(END_EASE.fromPos(0.02) * (q.length - 1)));
    assert.equal(out.filter((x) => x === 0).length, keep);
    assert.equal(out.filter((x) => x === 500).length, 20);
    assert.equal(out.length, q.length - (300 - keep));
    const hiRun = Float64Array.from([1, 2, 3, ...Array(500).fill(9)]);
    assert.equal(capEndTies(hiRun, END_EASE).filter((x) => x === 9).length, 1);
    const same = Float64Array.from([2, 2, 2, 2]);
    assert.equal(capEndTies(same, END_EASE), same);
});

test('end ties: a sparse gene and a saturated column have at most 20 static steps at the tied end', () => {
    const sparse = new Float64Array(N);
    for (let i = 0; i < N / 10; i++) sparse[i * 10] = 1 + i / 1000;                  // 90% zeros
    const s = quantileScale(sparse);
    assert.ok(trackValues1001.filter((t) => valueAt(s, t) === 0).length <= 20);
    const saturated = Float64Array.from({ length: N }, (_, i) => (i % 10 < 3 ? 100 : ((i * 7919) % N) / N * 50));   // 30% at the maximum
    const h = quantileScale(saturated);
    assert.ok(trackValues1001.filter((t) => valueAt(h, t) === 100).length <= 20);
    // an interior run of 2% holds 0.9% to 2% of the track
    const mid = Float64Array.from({ length: N }, (_, i) => (i < N / 50 ? 0.5 : ((i * 7919) % N) / N));
    const m = quantileScale(mid);
    const steps = trackValues1001.filter((t) => valueAt(m, t) === 0.5).length;
    assert.ok(steps >= 9 && steps <= 20, `interior run holds ${steps} steps`);
});

test('no dead first or last steps, sampled or tiny; every step moves on a continuous column', () => {
    const big = Float64Array.from({ length: 1_000_003 }, (_, i) => Math.sin(i * 12.9898) * 43758.5453 % 1);
    const groups = Float64Array.from({ length: 30 }, (_, i) => Math.sqrt(i + 1) + (i % 3) / 10);
    for (const v of [big, groups]) {
        const s = quantileScale(v);
        assert.ok(valueAt(s, 1) > valueAt(s, 0), 'first step');
        assert.ok(valueAt(s, SLIDER_STEPS - 1) < valueAt(s, SLIDER_STEPS), 'last step');
    }
    for (const [name, v] of Object.entries(shapes)) {
        const s = quantileScale(v);
        for (let t = 0; t < SLIDER_STEPS; t++) assert.ok(valueAt(s, t + 1) > valueAt(s, t), `${name} step ${t}`);
    }
});

test('a sampled column keeps its exact ends once, not twice', () => {
    const v = Float64Array.from({ length: 1_000_003 }, (_, i) => i);      // 0 and the maximum are on the stride
    const q = sortedSample(v, 10000);
    assert.ok(q[0] < q[1] && q[q.length - 1] > q[q.length - 2]);
    assert.equal(q[0], 0);
    assert.equal(q[q.length - 1], 1_000_002);
});

test('centred scales: the mirror identity holds at every track value and each half is finer at its far end', () => {
    for (const c of [0, 2]) {
        const v = shapes['N(0, 1)'], t = colorTrackScales(v, c);
        for (const tv of trackValues1001) {
            const p = tv / SLIDER_STEPS;
            assert.ok(close(t.min.fromPos(1 - p) - c, -(t.max.fromPos(p) - c), 1e-12), `c=${c} p=${p}`);
        }
        const dist = sortedOf(Array.from(v, (x) => Math.abs(x - c)));
        const lo = trackValues1001.filter((tv) => valueAt(t.max, tv) - c <= pct(dist, 0.01)).length;
        const hi = trackValues1001.filter((tv) => c - valueAt(t.min, tv) >= pct(dist, 0.99)).length;
        assert.ok(Math.abs(lo - 71) <= 2 && Math.abs(hi - 71) <= 2, `c=${c}: ${lo} / ${hi}`);
    }
});

// ---- span-based rounding of track values (0.9.0) ----

const track = (min, max) => ({ min, max });

test('roundOnTrack: the finer of three significant digits and a ten-thousandth of the span', () => {
    for (const [lo, hi, v, want, was] of [
        [0, 1, 0.99953, 0.9995, 1],
        [2, 6, 2.04237, 2.0424, 2.04],
        [103, 9950, 4321.52, 4321.5, 4320],
        [10000, 10500, 10234.567, 10234.57, 10200],
        [0, 1000000, 0.12345, 0.123, 0.123],
        [0, 1000000, 523417, 523400, 523000],
        [0, 0.0123, 0.00042, 0.00042, 0.00042],
        [-9950, -103, -4321.52, -4321.5, -4320],
        [-0.5, 0.5, -0.123456, -0.1235, -0.123]
    ]) {
        assert.equal(roundOnTrack(track(lo, hi), v), want, `${v} on ${lo}..${hi}`);
        assert.equal(roundSig(v, 3), was);
    }
    assert.equal(roundOnTrack(colorTrackScales([-3, -1, 0.5, 2, 8, 4.4, 5.55], 0).min, -4.04321), -4.0432);
    assert.equal(formatOnTrack(track(2, 6), 2.0423999), '2.0424');
    assert.equal(formatOnTrack(track(0, 1), 0), '0');
    assert.equal(formatOnTrack(track(2, 6), NaN), '');
});

test('roundOnTrack: never coarser than three significant digits', () => {
    const rnd = rngOf(5);
    for (const [lo, hi] of [[0, 1], [2, 6], [103, 9950], [10000, 10500], [-3, 80]]) {
        const s = track(lo, hi);
        for (let i = 0; i < 2000; i++) {
            const v = lo + rnd() * (hi - lo), r = roundOnTrack(s, v);
            // not "rounds to the same three digits": rounding twice (0.39648 -> 0.3965 -> 0.397) can land on the next one
            assert.ok(Math.abs(r - v) <= Math.abs(roundSig(v, 3) - v) + 1e-12, `${v}: ${r}`);
            assert.ok(trackDecimals(s, v) >= 2 - Math.floor(Math.log10(Math.abs(v))), `${v}: fewer decimals than three digits`);
        }
    }
});

test('roundOnTrack: the finer ends keep the steps distinct', () => {
    const uniform = quantileScale(shapes.uniform);
    const top = new Set(trackValues1001.slice(-50).map((t) => roundOnTrack(uniform, valueAt(uniform, t))));
    assert.ok(top.size >= 40, `${top.size} distinct values in the last 50 steps`);
    const narrow = quantileScale(Float64Array.from({ length: 5000 }, (_, i) => 10000 + (i / 5000) * 500));
    const all = new Set(trackValues1001.map((t) => roundOnTrack(narrow, valueAt(narrow, t))));
    assert.ok(all.size >= 900, `${all.size} distinct values over the track`);
});

test('roundOnTrack: exact ends, idempotent, no float tails', () => {
    for (const [name, v] of Object.entries(shapes)) {
        const s = quantileScale(v);
        assert.equal(roundOnTrack(s, valueAt(s, 0)), s.min, name);
        assert.equal(roundOnTrack(s, valueAt(s, SLIDER_STEPS)), s.max, name);
        for (const t of trackValues1001.slice(1, -1)) {
            const r = roundOnTrack(s, valueAt(s, t));
            assert.equal(roundOnTrack(s, r), r, `${name} idempotent at ${t}`);
            if (r === s.min || r === s.max) continue;      // an end is the data's own value, not rounded
            const decimals = (String(r).split('.')[1] || '').length;
            assert.ok(decimals <= 12, `${name} ${r} has ${decimals} decimals`);
            assert.ok(decimals >= 0 && Number(r.toFixed(decimals)) === r, `${name} ${r}: a float tail`);
            assert.ok(r >= s.min && r <= s.max);
        }
    }
});

test('roundOnTrack: constant track, zero and no scale fall back', () => {
    const constant = quantileScale([2.5, 2.5, 2.5]);
    assert.equal(roundOnTrack(constant, 2.5), 2.5);
    assert.equal(roundOnTrack(track(3, 3), 3.14159), 3);                 // the ends are exact
    assert.equal(roundOnTrack(track(0, 0), 0), 0);
    assert.equal(roundOnTrack(null, 3.14159), 3.14);
    assert.equal(roundOnTrack(null, 0), 0);
    assert.equal(trackDecimals(null, 0), null);
    assert.equal(trackDecimals(track(1, 1), 0), null);
    assert.equal(formatOnTrack(null, 12.3456), '12.3');
    assert.equal(roundOnTrack(track(0, 1), NaN), NaN);
});

test('valueOnTrack: every step shows a different number, inside the data, at least the span rule\'s digits', () => {
    const fixture = Float64Array.from({ length: 200 }, (_, i) => 103 + 9846.7 * Math.pow(i / 199, 3));     // wide end gaps, 200 cells
    const columns = { ...shapes, 'N=200': normals(200, 21), 'uniform 200': Float64Array.from({ length: 200 }, (_, i) => ((i * 73) % 200) / 200), fixture };
    for (const [name, v] of Object.entries(columns)) {
        const s = quantileScale(v);
        let prev = -Infinity;
        for (const t of trackValues1001) {
            const r = valueOnTrack(s, t);
            assert.ok(r >= s.min && r <= s.max, `${name} step ${t}: ${r} outside ${s.min}..${s.max}`);
            assert.ok(r > prev, `${name} step ${t}: ${r} is not above ${prev}`);
            assert.ok(thumbHolds(s, t, r), `${name} step ${t}`);
            assert.equal(roundOnTrack(s, r), r, `${name} idempotent at ${t}`);
            prev = r;
        }
        assert.equal(valueOnTrack(s, 0), s.min);
        assert.equal(valueOnTrack(s, SLIDER_STEPS), s.max);
    }
});

// ---- nextNotch: what a press in a colour box does (0.9.0) ----

const stepShapes = () => ({
    uniform: quantileScale(shapes.uniform),
    'N(0, 1)': quantileScale(shapes['N(0, 1)']),
    zeros: quantileScale(Float64Array.from({ length: N }, (_, i) => (i % 10 === 0 ? 1 + i / 1000 : 0)))      // 90% zeros
});

test('nextNotch: on a notch, up and down are the next and the previous notch, and they undo each other', () => {
    for (const [name, s] of Object.entries(stepShapes())) {
        for (let t = 0; t < SLIDER_STEPS; t++) {
            const v = valueOnTrack(s, t), w = valueOnTrack(s, t + 1);
            if (w === v) continue;                                      // inside a tie stretch: crossed whole, tested below
            const up = nextNotch(s, 'low', v, 1);
            assert.equal(up.value, w, `${name} up from ${t}`);
            assert.ok(up.t === t + 1 || valueOnTrack(s, up.t) === w, `${name} up index from ${t}`);
            if (t > 0 && valueOnTrack(s, t - 1) !== v) assert.equal(nextNotch(s, 'low', up.value, -1).value, v, `${name} back from ${t + 1}`);
        }
    }
});

test('nextNotch: between notches the press snaps to the neighbour in its direction', () => {
    const s = stepShapes().uniform;
    for (const t of [3, 250, 500, 777, 990]) {
        const a = valueOnTrack(s, t), b = valueOnTrack(s, t + 1), mid = (a + b) / 2;
        assert.equal(nextNotch(s, 'low', mid, 1).t, t + 1);
        assert.equal(nextNotch(s, 'low', mid, -1).t, t);
    }
});

test('nextNotch: a tie stretch is crossed in one press', () => {
    const s = stepShapes().zeros;
    const up = nextNotch(s, 'low', 0, 1);
    assert.ok(up.value > 0);
    assert.equal(nextNotch(s, 'low', up.value, -1).value, 0);
    assert.equal(valueOnTrack(s, up.t - 1), 0);
});

test('nextNotch: at an end there is nothing beyond; a value outside the data steps back to the end notch', () => {
    const s = stepShapes().uniform;
    assert.equal(nextNotch(s, 'high', s.max, 1), null);
    assert.equal(nextNotch(s, 'low', s.min, -1), null);
    const back = nextNotch(s, 'high', s.max + 5, -1);
    assert.deepEqual([back.t, back.value], [SLIDER_STEPS, s.max]);
    assert.equal(nextNotch(s, 'high', back.value, -1).t, SLIDER_STEPS - 1);
    assert.equal(nextNotch(s, 'low', s.min - 5, 1).value, s.min);
    assert.equal(nextNotch(s, 'low', NaN, 1), null);
    assert.equal(nextNotch(null, 'low', 1, 1), null);
});

test('nextNotch: nothing stops at the other limit (it takes no limit)', () => {
    const s = stepShapes().uniform, other = valueOnTrack(s, 3);
    let v = valueOnTrack(s, 0);
    const seen = [];
    for (let k = 0; k < 5; k++) { const n = nextNotch(s, 'low', v, 1); seen.push(n.t); v = n.value; }
    assert.deepEqual(seen, [1, 2, 3, 4, 5]);
    assert.ok(v > other);
});

test('nextNotch with count 10: ten notches, the snap counting as the first, clamped at the ends', () => {
    const s = stepShapes().uniform;
    assert.equal(nextNotch(s, 'low', valueOnTrack(s, 100), 1, 10).t, 110);
    assert.equal(nextNotch(s, 'low', (valueOnTrack(s, 100) + valueOnTrack(s, 101)) / 2, 1, 10).t, 110);
    const end = nextNotch(s, 'high', valueOnTrack(s, SLIDER_STEPS - 4), 1, 10);
    assert.deepEqual([end.t, end.value], [SLIDER_STEPS, s.max]);
    assert.equal(nextNotch(s, 'high', s.max, 1, 10), null);
    assert.equal(nextNotch(s, 'low', valueOnTrack(s, 100), -1, 10).t, 90);
    assert.equal(nextNotch(s, 'low', valueOnTrack(s, 4), -1, 10).t, 0);
    assert.equal(nextNotch(s, 'low', s.min, -1, 10), null);
    for (const t of [0, 100, 600]) assert.notEqual(nextNotch(s, 'low', valueOnTrack(s, t), 1, 10).value, valueOnTrack(s, t));
});

test('nextNotch: mirrored, centred and log10 scales have the same properties; a constant scale has none', () => {
    const centred = colorTrackScales(shapes['N(0, 1)'], 0);
    const logged = quantileScale(Float64Array.from({ length: 500 }, (_, i) => Math.log10(1 + i)));
    for (const [s, side] of [[centred.min, 'low'], [centred.max, 'high'], [logged, 'low']]) {
        const t = 400, v = valueOnTrack(s, t);
        assert.equal(nextNotch(s, side, v, 1).value, valueOnTrack(s, t + 1));
        assert.equal(nextNotch(s, side, v, -1).value, valueOnTrack(s, t - 1));
        assert.equal(nextNotch(s, side, s.max, 1), null);
        assert.equal(nextNotch(s, side, s.min, -1), null);
    }
    assert.equal(nextNotch(centred.min, 'low', centred.min.max, 1), null);      // the innermost notch: Min never crosses 0 by arrows
    const constant = quantileScale([2.5, 2.5, 2.5]);
    assert.equal(nextNotch(constant, 'low', 2.5, 1), null);
    assert.equal(nextNotch(constant, 'low', 2.5, -1), null);
});

// ---- nextNotch with a reader, and gridStep: one step of a slider whose values are snapped or linear (0.9.1) ----

test('nextNotch with read: the point size in 2D steps to the next DISTINCT size, ten presses are ten sizes', () => {
    const read = (t) => snapPointSize(roundSig(valueAt(pointSizeScale, t), 2));
    const sizes = new Set(); for (let t = 0; t <= SLIDER_STEPS; t++) sizes.add(read(t));
    assert.ok(sizes.size < 100, 'the sizes are snapped: far fewer values than notches');
    const first = nextNotch(pointSizeScale, 'low', 5, 1, 1, read);
    assert.ok(first.value > 5 && first.value - 5 < 2 * SIZE_STEP + 1e-9, `one press: ${first.value}`);
    const ten = nextNotch(pointSizeScale, 'low', 5, 1, 10, read);
    let want = 5; for (let i = 0; i < 10; i++) want = nextNotch(pointSizeScale, 'low', want, 1, 1, read).value;
    assert.equal(ten.value, want, 'ten steps are ten single steps');
    assert.ok(ten.value - 5 > 8 * SIZE_STEP, 'and ten sizes up, not ten notches');
    assert.equal(nextNotch(pointSizeScale, 'low', POINT_SIZE_RANGE.max, 1, 1, read), null, 'at the top nothing moves');
    assert.equal(nextNotch(pointSizeScale, 'low', nextNotch(pointSizeScale, 'low', 19, 1, 50, read).value, 1, 1, read), null, 'ten from near the end stops at it');
});

test('nextNotch with read: opacity steps through two significant digits, and 0.002 is the bottom', () => {
    const read = (t) => roundSig(valueAt(opacityScale, t), 2);
    assert.equal(nextNotch(opacityScale, 'low', 0.002, -1, 1, read), null);
    const up = nextNotch(opacityScale, 'low', 1, -1, 1, read);
    assert.ok(up.value < 1 && up.value > 0.9, String(up.value));
    assert.equal(nextNotch(opacityScale, 'low', 1, 1, 1, read), null);
});

test('gridStep: the next multiple of the step counted from min, an off-grid value snaps to the neighbour', () => {
    const g = { min: 0.5, max: 10, step: 0.1 };
    assert.equal(gridStep(5, -1, 1, g), 4.9);                 // the Focused size case of test_plot_options_popover
    assert.equal(gridStep(5, 1, 1, g), 5.1);
    assert.equal(gridStep(5.04, 1, 1, g), 5.1);
    assert.equal(gridStep(5.04, -1, 1, g), 5);
    assert.equal(gridStep(2, -1, 1, { min: 0, max: 5, step: 0.5 }), 1.5);
    assert.equal(gridStep(1.5, 1, 1, { min: 0, max: 5, step: 0.5 }), 2);
    assert.equal(gridStep(0.35, 1, 10, { min: 0.5, max: 1, step: 0.05 }), 0.85, 'below min the grid goes on: ten multiples up');
});

test('gridStep: ten steps, floats stay clean, ends clamp and stop, a typed value past max steps to typedMax', () => {
    const g = { min: 0, max: 1, step: 0.05 };
    assert.equal(gridStep(0.3, 1, 10, g), 0.8);
    assert.equal(gridStep(0.3, -1, 10, g), 0);                // clamps at min
    assert.equal(gridStep(0.95, 1, 10, g), 1);                // clamps at max
    assert.equal(gridStep(1, 1, 1, g), null);
    assert.equal(gridStep(0, -1, 1, g), null);
    for (let i = 0; i < 20; i++) assert.equal(String(gridStep(i * 0.05, 1, 1, { min: 0, max: 5, step: 0.05 })).length <= 5, true);
    const big = { min: 10, max: 200, step: 5, typedMax: 1000 };
    assert.equal(gridStep(200, 1, 1, big), 205, 'past the slider end up to the typed limit');
    assert.equal(gridStep(995, 1, 10, big), 1000);
    assert.equal(gridStep(1000, 1, 1, big), null);
    assert.equal(gridStep(1000, -1, 1, big), 995, 'and back down');
    assert.equal(gridStep(NaN, 1, 1, g), null);
});

test('zeroMagnet: the notch nearest 0 reads exactly 0 on a linear and on a quantile track, nothing else moves, and a track without 0 is unchanged', () => {
    const linear = { min: -3.7, max: 8.2, fromPos: (p) => -3.7 + p * 11.9, toPos: (v) => (v - -3.7) / 11.9 };
    const s = zeroMagnet(linear);
    let zeros = 0;
    for (let t = 0; t <= SLIDER_STEPS; t++) {
        const v = valueOnTrack(s, t);
        if (v === 0) zeros++;
        else assert.equal(v, valueOnTrack(linear, t), `notch ${t} is as before unless it is the zero notch`);
    }
    assert.equal(zeros, 1, 'exactly one notch reads 0');
    assert.ok(thumbHolds(s, trackValue(s, 0, 'low'), 0), 'a stored 0 stands on that notch');
    assert.equal(valueOnTrack(s, 0), -3.7);
    assert.equal(valueOnTrack(s, SLIDER_STEPS), 8.2);
    const positive = { min: 1, max: 9, fromPos: (p) => 1 + 8 * p, toPos: (v) => (v - 1) / 8 };
    assert.equal(zeroMagnet(positive), positive);
    const q = zeroMagnet(quantileScale(Float64Array.from({ length: 2000 }, (_, i) => (i - 700) / 50)));
    assert.equal(Array.from({ length: SLIDER_STEPS + 1 }, (_, t) => valueOnTrack(q, t)).filter((v) => v === 0).length, 1);
});

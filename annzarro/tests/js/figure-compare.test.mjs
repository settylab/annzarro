/**
 * Guard for the frozen-figure comparison (helpers/figure-compare.mjs): float noise passes, a figure that really moved
 * fails. Uses the real density figures, so the digest of an actual grid is what is perturbed.
 *
 * Run:  node --test annzarro/tests/js/figure-compare.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { CASES, figureOf, serialize } from './helpers/plot-figures.mjs';
import { DIGITS, freeze, firstDifference, digestOf } from './helpers/figure-compare.mjs';

const base = (id) => serialize(figureOf(CASES.find((c) => c.id === id)), undefined, DIGITS);
const grid = () => JSON.parse(base('cell-count-density2d'));
const frozenOf = (fig) => freeze(JSON.stringify(fig));
/** The first trace's z grid (an array of rows) and its digest in the frozen copy. */
const zOf = (fig) => fig.data[0].z;

test('the big grid is kept as a digest, not as numbers', () => {
    const f = frozenOf(grid());
    assert.deepEqual(Object.keys(f.data[0].z), ['length', 'sum', 'sumSq', 'wsum', 'min', 'max', 'nulls']);
    assert.ok(f.data[0].z.length > 1000);
});

test('identical figures agree, and 3e-12 relative noise on every number passes', () => {
    const a = grid();
    const b = grid();
    const noise = (v) => (typeof v === 'number' ? v * (1 + 3e-12) : Array.isArray(v) ? v.map(noise) : v);
    b.data[0].z = noise(b.data[0].z);
    b.data[0].x = noise(b.data[0].x);
    assert.equal(firstDifference(frozenOf(a), frozenOf(a)), null);
    assert.equal(firstDifference(frozenOf(a), frozenOf(b)), null);
});

test('a scalar moved by 1e-6 relative fails, naming the path and both values', () => {
    const a = grid();
    const b = grid();
    b.data[0].x[3] *= 1 + 1e-6;
    const d = firstDifference(frozenOf(a), frozenOf(b));
    assert.match(d, /^\.data\.0\.x\.3: fixture /);
    assert.ok(d.includes(String(a.data[0].x[3])) && d.includes(String(b.data[0].x[3])), d);
});

/** [row, column] of the largest cell of a grid. */
function peak(rows) {
    let best = [0, 0];
    rows.forEach((r, i) => r.forEach((v, j) => { if (v > rows[best[0]][best[1]]) best = [i, j]; }));
    return best;
}

test('one element of the big grid (the peak) moved by 1e-6 relative fails', () => {
    const a = grid();
    const b = grid();
    const [i, j] = peak(zOf(b));
    zOf(b)[i][j] *= 1 + 1e-6;
    assert.match(firstDifference(frozenOf(a), frozenOf(b)), /^\.data\.0\.z\.(sum|sumSq|wsum)/);
});

test('one ordinary element of the big grid moved by 1e-3 relative fails', () => {
    const a = grid();
    const b = grid();
    const rows = zOf(b);
    rows[100][100] *= 1 + 1e-3;
    assert.match(firstDifference(frozenOf(a), frozenOf(b)), /^\.data\.0\.z\./);
});

test('the big grid with the peak and a far corner swapped fails (the position-weighted sum)', () => {
    const a = grid();
    const b = grid();
    const rows = zOf(b);
    const [i, j] = peak(rows);
    [rows[i][j], rows[0][0]] = [rows[0][0], rows[i][j]];
    assert.match(firstDifference(frozenOf(a), frozenOf(b)), /^\.data\.0\.z\.(sumSq|wsum|max)/);
});

test('a changed length fails, in a small array and in the big grid', () => {
    const a = grid();
    const small = grid();
    small.data[0].x.pop();
    assert.match(firstDifference(frozenOf(a), frozenOf(small)), /^\.data\.0\.x\.length: fixture \d+ vs now \d+/);
    const big = grid();
    zOf(big).pop();
    assert.match(firstDifference(frozenOf(a), frozenOf(big)), /^\.data\.0\.z\.length: fixture \d+ vs now \d+/);
});

test('a changed string, a changed key and a changed null count fail', () => {
    const a = grid();
    const s = grid();
    s.layout.xaxis = { ...s.layout.xaxis, title: 'other' };
    assert.notEqual(firstDifference(frozenOf(a), frozenOf(s)), null);
    const k = grid();
    k.data[0].extra = 1;
    assert.match(firstDifference(frozenOf(a), frozenOf(k)), /extra/);
    assert.notEqual(firstDifference({ nulls: 1, wsum: 0, length: 5 }, { nulls: 2, wsum: 0, length: 5 }), null);
});

test('the digest is exact on counts and weights by position', () => {
    const d = digestOf([[1, 2], [null, 4]]);
    assert.deepEqual(d, { length: 4, sum: 7, sumSq: 21, wsum: 1 + 4 + 16, min: 1, max: 4, nulls: 1 });
});

test('a tail value at 1e-18 changing by 3e-18 on a curve peaking at 1e-5 passes; moving by 1e-12 fails', () => {
    const curve = [1e-5, 4e-6, 4.2e-18, 1e-7];
    const fixture = { y: curve };
    assert.equal(firstDifference(fixture, { y: [1e-5, 4e-6, 4.2e-18 - 3e-18, 1e-7] }), null);
    assert.equal(firstDifference(fixture, { y: [1e-5, 4e-6, 4.2e-18 + 3e-18, 1e-7] }), null);
    assert.match(firstDifference(fixture, { y: [1e-5, 4e-6, 4.2e-18 + 1e-12, 1e-7] }), /^\.y\.2: fixture /);
});

test('a lone scalar keeps the plain relative rule', () => {
    assert.match(firstDifference({ a: 4.2e-18, b: [1] }, { a: 1e-18, b: [1] }), /^\.a: /);
});

test('the real density tail: 3e-18 absolute noise passes, 1e-12 fails', () => {
    const fig = JSON.parse(base('cell-count-density-color'));
    const y = fig.data[0].y;
    const peakY = y.reduce((m, v) => Math.max(m, v), 0);
    const i = y.findIndex((v, k) => k > y.length / 2 && v > 0 && v < peakY * 1e-10);
    assert.ok(i > 0, 'the curve has a tail value far below its peak');
    const noisy = JSON.parse(JSON.stringify(fig));
    noisy.data[0].y[i] += 3e-18 * peakY / 1e-5;
    assert.equal(firstDifference(frozenOf(fig), frozenOf(noisy)), null);
    const moved = JSON.parse(JSON.stringify(fig));
    moved.data[0].y[i] += peakY * 1e-7;
    assert.match(firstDifference(frozenOf(fig), frozenOf(moved)), /^\.data\.0\.y\./);
});

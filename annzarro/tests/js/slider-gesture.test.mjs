/**
 * The pure parts of the slider glue (A5 V2): where the surface covers the plot (no hide when nothing is covered), the linear track of a
 * statistic with a fixed domain, and the memo that keeps a drag from making the percentile scales again for every preview.
 *
 * Run:  node --test annzarro/tests/js/slider-gesture.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const G = await import('../../../static/js/panels/plot-utilities/slider-gesture.js');

const rect = (left, top, right, bottom) => ({ left, top, right, bottom });

test('the surface covers the plot only where their rectangles share area', () => {
    assert.equal(G.overlaps(rect(0, 0, 100, 100), rect(50, 50, 150, 150)), true);
    assert.equal(G.overlaps(rect(0, 0, 100, 100), rect(100, 0, 200, 100)), false, 'side by side');
    assert.equal(G.overlaps(rect(0, 0, 100, 100), rect(0, 120, 100, 200)), false, 'one above the other');
    assert.equal(G.overlaps(rect(0, 0, 100, 100), null), false, 'no plot: nothing is covered');
});

test('a linear track runs over its domain and keeps a value inside it', () => {
    const t = G.linearTrack(0, 1);
    assert.equal(t.fromPos(0), 0);
    assert.equal(t.fromPos(1), 1);
    assert.equal(t.fromPos(0.25), 0.25);
    assert.equal(t.toPos(0.5), 0.5);
    assert.equal(t.toPos(7), 1);
    assert.equal(t.toPos(-3), 0);
    assert.equal(G.linearTrack(2, 2).constant, true);
});

test('memoByValues computes once per array and key', () => {
    let calls = 0;
    const scales = G.memoByValues((values, key) => { calls++; return { n: values.length, key }; });
    const a = new Float64Array([1, 2, 3]);
    assert.deepEqual(scales(a, 'x'), { n: 3, key: 'x' });
    scales(a, 'x');
    scales(a, 'x');
    assert.equal(calls, 1);
    scales(a, 'y');
    assert.equal(calls, 2);
    scales(new Float64Array([4]), 'y');
    assert.equal(calls, 3);
    assert.equal(scales(null, 'y'), null);
});

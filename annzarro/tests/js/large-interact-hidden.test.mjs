// The points a large plot's hover and click leave out (large-interact.js hiddenRanges): those of the point traces hidden with
// the legend. Each point trace is a view of the drawn points' one Float32 buffer (large-plot.js), so its byte offset says which
// points it draws, also after a reorder moved the traces (grouping-look.js), when a trace's index no longer says it.
//
// Run: `node --test annzarro/tests/js/large-interact-hidden.test.mjs`
import assert from 'node:assert/strict';
import test from 'node:test';

const { hiddenRanges } = await import('../../../static/js/panels/plot-utilities/large-interact.js');

// 10 drawn points: NA [0, 2), group a [2, 5), group b [5, 9), group c [9, 10); a colour bar point and legend proxies besides
const X = new Float32Array(10);
const view = (from, to, extra = {}) => ({ x: X.subarray(from, to), y: X.subarray(from, to), showlegend: false, ...extra });
const figure = () => ({ data: [view(0, 2, { name: 'NA' }), view(9, 10, { name: 'c' }), view(5, 9, { name: 'b' }), view(2, 5, { name: 'a' }),
    { name: 'a', x: [null], y: [null], showlegend: true }, { name: 'bar', x: [0], y: [0] }] });
const st = { points: X };
const hide = (gd, name, v = 'legendonly') => { for (const t of gd.data) if (t.name === name) t.visible = v; return gd; };

test('nothing hidden: null', () => {
    assert.equal(hiddenRanges(figure(), st), null);
});

test('a hidden trace leaves out the points of its view, wherever the trace stands', () => {
    assert.deepEqual(Array.from(hiddenRanges(hide(figure(), 'b'), st)), [5, 9]);
    assert.deepEqual(Array.from(hiddenRanges(hide(hide(figure(), 'c'), 'NA', false), st)), [0, 2, 9, 10]);
});

test('neighbouring hidden views are one range; a legend proxy or a plain array is not a range', () => {
    assert.deepEqual(Array.from(hiddenRanges(hide(hide(figure(), 'a'), 'b'), st)), [2, 9]);
});

test('a reorder (traces moved) changes nothing: the views say the points', () => {
    const gd = hide(figure(), 'a');
    gd.data.reverse();
    assert.deepEqual(Array.from(hiddenRanges(gd, st)), [2, 5]);
});

test('views of another buffer, or no drawn points: nothing is left out on their account', () => {
    const other = new Float32Array(10);
    const gd = { data: [{ x: other.subarray(0, 4), y: other.subarray(0, 4), visible: 'legendonly' }] };
    assert.equal(hiddenRanges(gd, st), null);
    assert.equal(hiddenRanges(hide(figure(), 'b'), {}), null);
});

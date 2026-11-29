// The zoom a 2D plot keeps (utils/plane-zoom.js): what is stored, what a drawing takes from it, and when it is dropped.
import test from 'node:test';
import assert from 'node:assert/strict';
import { planeKey, createPlaneZoom } from '../../../static/js/utils/plane-zoom.js';

/** The key the zoom keeps for a layout drawn by default: read back from a zoom the user makes on it. */
function zoomKeyOf(zoom, layout) {
    const gd = { on: (name, fn) => { gd.handler = fn; }, removeListener() {} };
    zoom.load(null);
    zoom.forLayout(layout);
    zoom.attach(gd);
    gd.handler({ 'xaxis.range[0]': 0, 'xaxis.range[1]': 1 });
    const key = zoom.value ? zoom.value.axes : 'no-plane';
    zoom.load(null);
    return key;
}

const bars = (labels) => ({
    xaxis: { title: { text: 'Cell type' }, tickmode: 'array', tickvals: labels.map((_, i) => i), ticktext: labels },
    yaxis: { title: { text: 'Cells' }, rangemode: 'tozero' }
});

test('a stored zoom is kept only when it names its plane and has a range', () => {
    const held = (raw) => { const z = createPlaneZoom(); z.load(raw); return z.value; };
    assert.equal(held(null), null);
    assert.equal(held({ xrange: [0, 1] }), null, 'no plane named');
    assert.equal(held({ axes: 'k' }), null, 'no range');
    assert.deepEqual(held({ axes: 'k', xrange: [1, 0], yrange: ['a', 'b'], junk: 1 }), { axes: 'k', xrange: [1, 0] });
});

test('the plane of a drawing follows its categories and titles: the same drawing takes the zoom, another does not', () => {
    const takes = (made, drawn) => {
        const zoom = createPlaneZoom();
        const first = zoom.forLayout(made);           // the key a drawing gets by default, from its layout
        zoom.load({ axes: zoomKeyOf(zoom, made), xrange: [0.5, 1.5] });
        const out = zoom.forLayout(drawn);
        return out !== drawn && out.xaxis.range[0] === 0.5 && first === made;
    };
    assert.equal(takes(bars(['a', 'b', 'c']), bars(['a', 'b', 'c'])), true);
    assert.equal(takes(bars(['a', 'b', 'c']), bars(['a', 'b'])), false);
    assert.equal(takes(bars(['a', 'b', 'c']), bars(['a', 'c', 'b'])), false, 'the same set in another order is other positions');
    assert.notEqual(planeKey(1, ['a']), planeKey(0, ['a']));
});

test('only a plane with two shown, free axes can be zoomed', () => {
    const zoom = createPlaneZoom();
    const zoomed = (layout) => { zoom.load({ axes: zoomKeyOf(zoom, layout), xrange: [0, 1] }); return zoom.forLayout(layout) !== layout; };
    assert.equal(zoomed(bars(['a'])), true);
    assert.equal(zoomed({ scene: {}, ...bars(['a']) }), false, '3D');
    assert.equal(zoomed({ data: [] }), false, 'a pie has no axes');
    assert.equal(zoomed({ xaxis: { fixedrange: true }, yaxis: {} }), false);
    assert.equal(zoomed({ xaxis: { visible: false }, yaxis: {} }), false);
});

test('a drawing takes the zoom made on its plane, with the axes it follows, and no other', () => {
    const zoom = createPlaneZoom();
    const layout = { ...bars(['a', 'b', 'c']), xaxis: { ...bars(['a', 'b', 'c']).xaxis, range: [-0.5, 2.5] }, xaxis9: { matches: 'x', range: [-0.5, 2.5] } };
    const key = 'plane-1';
    assert.equal(zoom.forLayout(layout, key), layout, 'no zoom: the layout as it is');
    zoom.load({ axes: key, xrange: [0.5, 1.5], yrange: [10, 2] });
    const drawn = zoom.forLayout(layout, key);
    assert.deepEqual(drawn.xaxis.range, [0.5, 1.5]);
    assert.deepEqual(drawn.yaxis.range, [10, 2]);
    assert.equal(drawn.yaxis.autorange, false);
    assert.deepEqual(drawn.xaxis9.range, [0.5, 1.5]);
    assert.deepEqual(layout.xaxis.range, [-0.5, 2.5], 'the figure given is not changed');
    // other categories: drawn fitted, the zoom is not guessed (and is still held)
    const other = bars(['a', 'b']);
    assert.equal(zoom.forLayout(other, 'plane-2'), other);
    assert.deepEqual(zoom.value.xrange, [0.5, 1.5]);
});

test('a zoom the user makes is recorded, rounded, and the fitted range or an autorange drops it', () => {
    const told = [];
    const zoom = createPlaneZoom({ onChange: (v) => told.push(v) });
    const layout = { ...bars(['a', 'b', 'c']), xaxis: { ...bars(['a', 'b', 'c']).xaxis, range: [-0.5, 2.5] } };
    const key = 'plane-1';
    zoom.forLayout(layout, key);
    let handler = null;
    const gd = { on: (name, fn) => { handler = fn; }, removeListener() {} };
    zoom.attach(gd);
    handler({ 'xaxis.range[0]': 0.123456, 'xaxis.range[1]': 1.5, 'yaxis.range[0]': 2, 'yaxis.range[1]': 9 });
    assert.deepEqual(zoom.value, { axes: key, xrange: [0.123, 1.5], yrange: [2, 9] });
    assert.equal(told.length, 1);
    handler({ 'xaxis.range[0]': 0.123456, 'xaxis.range[1]': 1.5 });
    assert.equal(told.length, 1, 'the same view is no change');
    // an axis drawn at its own range, sent back to it: no zoom (the y axis is fitted by Plotly, told by its autorange)
    handler({ 'xaxis.range': [-0.5, 2.5], 'yaxis.autorange': true });
    assert.equal(zoom.value, null);
    handler({ 'xaxis.range[0]': 1, 'xaxis.range[1]': 2, 'yaxis.range[0]': 3, 'yaxis.range[1]': 4 });
    assert.ok(zoom.value);
    handler({ 'xaxis.autorange': true, 'yaxis.autorange': true });
    assert.equal(zoom.value, null);
});

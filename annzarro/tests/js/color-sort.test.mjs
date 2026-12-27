/**
 * Strong colour values are drawn on top, and updates stay consistent.
 *
 * scattergl draws in array order, so large values in a dense core were
 * hidden. Continuous traces are now reordered by |colour| (missing first);
 * updatePlotElements unsorts before writing data-order arrays and sorts
 * again after. Headless on view C: sorted, and 0 of 84 sampled (cell, colour)
 * pairs differ from the server's layer values, before and after a
 * focus-gene change.
 *
 * Run:  node --test annzarro/tests/js/color-sort.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.document = {
    createElement: () => ({ style: {}, classList: { add() {}, remove() {} }, appendChild() {}, setAttribute() {} }),
    getElementById: () => null, addEventListener() {}, dispatchEvent() {}, querySelectorAll: () => []
};
// a restyle that applies [array] updates to the trace, like Plotly does
globalThis.Plotly = new Proxy({}, { get: (_, k) => k !== 'restyle' ? () => Promise.resolve() : (gd, update, idx) => {
    for (const i of idx) for (const [attr, [arr]] of Object.entries(update)) {
        if (attr === 'marker.color') gd.data[i].marker.color = arr; else gd.data[i][attr] = arr;
    }
    return Promise.resolve();
} });
globalThis.fetch = async () => ({ ok: false, statusText: 'test' });

const { colorSortOrder, sortTracesByColor, unsortTraces, colorSortApplies } =
    await import('../../../static/js/panels/plot-utilities/plot-make.js');

test('order: by |colour| ascending, missing first, stable for ties', () => {
    assert.deepEqual(colorSortOrder([3, -5, null, 0.1, NaN, -3]), [2, 4, 3, 0, 5, 1]);
    assert.deepEqual(colorSortOrder([]), []);
    assert.deepEqual(colorSortOrder([NaN, undefined, Infinity]), [0, 1, 2]);
    assert.deepEqual(colorSortOrder([0, -0, 2, 2, 0]), [0, 1, 4, 2, 3]);
});

// The radix sort against the comparison sort it replaced, on value sets that
// stress it: mostly zeros (a sparse gene), float32 values (zero low bits),
// wide magnitudes with missing values, few distinct values.
test('order: the same as a stable comparison sort over many inputs', () => {
    const reference = (colors) => {
        const key = (v) => (typeof v === 'number' && Number.isFinite(v) ? Math.abs(v) : -Infinity);
        return colors.map((_, i) => i).sort((a, b) => key(colors[a]) - key(colors[b]) || a - b);
    };
    let s = 11;
    const rnd = () => (s = (s * 16807) % 2147483647) / 2147483647;
    const kinds = {
        sparse: () => (rnd() < 0.7 ? 0 : Math.round(rnd() * 400) / 100),
        float32: () => Math.fround(rnd() * 8 - 1),
        wide: () => (rnd() < 0.05 ? (rnd() < 0.5 ? NaN : null) : (rnd() - 0.5) * 10 ** Math.round(rnd() * 40 - 20)),
        few: () => [-2, -1, 0, 1, 2][Math.floor(rnd() * 5)],
    };
    for (const [kind, draw] of Object.entries(kinds)) {
        for (const n of [1, 7, 1000, 70000]) {
            const c = Array.from({ length: n }, draw);
            assert.deepEqual(colorSortOrder(c), reference(c), `${kind} n=${n}`);
        }
    }
});

const gd = () => ({ data: [
    { name: 'Not in table', meta: 'az-grey', text: ['g'], marker: { color: 'grey' } },
    { name: 'z', x: [1, 2, 3, 4], y: [5, 6, 7, 8], text: ['a', 'b', 'c', 'd'], customdata: ['a', 'b', 'c', 'd'],
      marker: { color: [-9, 1, null, 4], colorscale: 'RdBu' } },
    { name: 'Focused cell', meta: 'az-focus', x: [1], marker: { color: 'red' } }
] });

test('the colour trace is reordered as a whole; other traces are untouched', async () => {
    const g = gd();
    await sortTracesByColor(g, {});
    const t = g.data[1];
    assert.deepEqual(t.text, ['c', 'b', 'd', 'a']);
    assert.deepEqual(t.x, [3, 2, 4, 1]);
    assert.deepEqual(t.customdata, t.text, 'clicks still name the right point');
    assert.deepEqual(t.marker.color, [null, 1, 4, -9]);
    assert.deepEqual(g.data[0].text, ['g']);
});

test('unsort restores data order exactly', async () => {
    const g = gd();
    await sortTracesByColor(g, {});
    await unsortTraces(g);
    assert.deepEqual(g.data[1].text, ['a', 'b', 'c', 'd']);
    assert.deepEqual(g.data[1].marker.color, [-9, 1, null, 4]);
    assert.equal(g.data[1]._azOrder, undefined);
});

test('sortByColor false keeps data order', async () => {
    const g = gd();
    await sortTracesByColor(g, { sortByColor: false });
    assert.deepEqual(g.data[1].text, ['a', 'b', 'c', 'd']);
});

test('3D: depth decides what is in front, so strong-on-top does not reorder', async () => {
    assert.equal(colorSortApplies({}), true);                                   // on by default in 2D
    assert.equal(colorSortApplies({ sortByColor: false }), false);
    assert.equal(colorSortApplies({ z: { type: 'obsm', key: 'X_umap', column: '2' } }), false);
    assert.equal(colorSortApplies({ sortByColor: true, z: null }), true);      // the 2D setting applies again
    const trace = () => ({ type: 'scatter3d', x: [1, 2, 3], y: [1, 2, 3], z: [1, 2, 3],
                           marker: { color: [5, -1, 2], colorscale: 'Viridis' } });
    const gd = { data: [trace()] };
    await sortTracesByColor(gd, { sortByColor: true, z: { type: 'obsm', key: 'X_umap', column: '2' } });
    assert.deepEqual(gd.data[0].x, [1, 2, 3], 'points keep data order in 3D');
    assert.equal(gd.data[0]._azOrder, undefined);
    const stray = { data: [trace()] };                                          // a scatter3d trace is never sorted
    await sortTracesByColor(stray, { sortByColor: true });
    assert.deepEqual(stray.data[0].x, [1, 2, 3]);
});

const { strongOnTopKey } = await import('../../../static/js/utils/color-scales.js');
const order = (vals, o) => colorSortOrder(vals, strongOnTopKey(o)).map(i => vals[i]);

test('sequential map, pale low (Blues + Reverse), Min 0.3 locked: clamped pale values go underneath', () => {
    // the issue: -0.9 is clamped to the pale end but has the largest |value|; it was drawn on top
    const vals = [0.5, -0.9, 0.95, 0.31, -0.4, null, 0.1];
    const got = order(vals, { scale: 'Blues', reversed: true, min: 0.3, max: 1 });
    assert.deepEqual(got, [null, -0.9, -0.4, 0.1, 0.31, 0.5, 0.95], 'clamped ties keep data order, then by position');
});

test('sequential maps: the top end of the colour bar (Max) is drawn last, Reverse or not', () => {
    const vals = [0.2, 0.9, 0.5];
    for (const scale of ['Blues', 'Reds', 'Viridis', 'Portland']) {
        for (const reversed of [false, true]) {
            assert.deepEqual(order(vals, { scale, reversed, min: 0, max: 1 }), [0.2, 0.5, 0.9], `${scale} ${reversed}`);
        }
    }
    // clamped to the bar: everything at or above Max ties at the top, at or below Min at the bottom
    assert.deepEqual(order([2, 1.5, -3, -1], { scale: 'Blues', min: -1, max: 1 }), [-3, -1, 2, 1.5]);
});

test('centred (Center at 0) and diverging maps keep |value|', () => {
    const vals = [0.5, -0.9, 0.95, -0.1];
    const abs = [-0.1, 0.5, -0.9, 0.95];
    assert.deepEqual(order(vals, { scale: 'Blues', reversed: true, centred: true, min: -1, max: 1 }), abs);
    for (const scale of ['RdBu', 'Picnic', 'Bluered']) assert.deepEqual(order(vals, { scale, min: 0.3, max: 1 }), abs, scale);
    // a constant range: nothing to place on a scale
    assert.deepEqual(order(vals, { scale: 'Blues', min: 1, max: 1 }), abs);
});

test('non-negative values on an unlocked range: the same order |value| gave', () => {
    const vals = [3, 0, 7.5, 1, null, 2];
    for (const scale of ['Viridis', 'Portland', 'Reds']) {
        assert.deepEqual(order(vals, { scale, min: 0, max: 7.5 }), order(vals, { scale: 'RdBu', min: 0, max: 7.5 }), scale);
    }
});

test('maps Plotly has no name for go to it as stops; the others by name', async () => {
    const { plotlyColorscale, EXTRA_SCALES } = await import('../../../static/js/utils/color-scales.js');
    for (const name of ['Inferno', 'Magma', 'Plasma']) {
        const stops = plotlyColorscale(name);
        assert.ok(Array.isArray(stops) && stops.length === 11, name);
        assert.deepEqual(stops, EXTRA_SCALES[name]);
        assert.equal(stops[0][0], 0); assert.equal(stops[10][0], 1);
        assert.ok(stops.every(([t, c], i) => t === i / 10 && /^#[0-9a-f]{6}$/.test(c)), name);
    }
    for (const name of ['RdBu', 'Viridis', 'Blues', 'Portland', 'toString']) assert.equal(plotlyColorscale(name), name);
});

test('typed x and y (a table-filtered trace) are reordered with the colour, in their own kind, and restored', async () => {
    const g = gd();
    g.data[1].x = new Float64Array([1, 2, 3, 4]);
    g.data[1].y = new Float32Array([5, 6, 7, 8]);
    await sortTracesByColor(g, {});
    const t = g.data[1];
    assert.deepEqual(t.text, ['c', 'b', 'd', 'a']);
    assert.ok(t.x instanceof Float64Array && t.y instanceof Float32Array, 'kept typed');
    assert.deepEqual(Array.from(t.x), [3, 2, 4, 1], 'x moved with the colour');
    assert.deepEqual(Array.from(t.y), [7, 6, 8, 5]);
    await unsortTraces(g);
    assert.deepEqual(Array.from(g.data[1].x), [1, 2, 3, 4]);
    assert.deepEqual(Array.from(g.data[1].y), [5, 6, 7, 8]);
});

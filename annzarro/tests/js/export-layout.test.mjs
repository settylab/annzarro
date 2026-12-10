/**
 * The figure of a Cell or Gene Plot export is the first draw of the saved view at the export's size (panels/plot-utilities/export-layout.js):
 * the Equal-aspect ranges (W1), and what the tile left in the layout (W1, W4, W5).
 *
 * Run:  node --test annzarro/tests/js/export-layout.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { equalAspectRanges, exportLayout, exportFigure } = await import('../../../static/js/panels/plot-utilities/export-layout.js');

const near = (a, b, msg) => assert.ok(Math.abs(a - b) < 1e-9, `${msg}: ${a} vs ${b}`);

// six saved rectangles and plot areas, flipped axes included
const CASES = [
    { x: [0, 10], y: [0, 10], w: 600, h: 400 },
    { x: [0, 10], y: [0, 2], w: 300, h: 500 },
    { x: [-3, 1.5], y: [-2, 1.5], w: 1000, h: 700 },
    { x: [10, 0], y: [0, 10], w: 600, h: 400 },          // x flipped
    { x: [0, 10], y: [10, 0], w: 250, h: 800 },          // y flipped
    { x: [5, -5], y: [3, -3], w: 90, h: 90 }             // both
];

for (const c of CASES) {
    test(`W1: the saved rectangle ${JSON.stringify(c.x)} x ${JSON.stringify(c.y)} on ${c.w} x ${c.h} px is shown whole, centred, at the plot's aspect`, () => {
        const r = equalAspectRanges(c.x, c.y, c.w, c.h);
        const sx = Math.sign(c.x[1] - c.x[0]), sy = Math.sign(c.y[1] - c.y[0]);
        // the direction each axis runs is kept
        assert.equal(Math.sign(r.x[1] - r.x[0]), sx);
        assert.equal(Math.sign(r.y[1] - r.y[0]), sy);
        // one unit is as long on x as on y (Equal aspect)
        near(Math.abs(r.x[1] - r.x[0]) / c.w, Math.abs(r.y[1] - r.y[0]) / c.h, 'units per px');
        // the rectangle is inside, centred
        near((r.x[0] + r.x[1]) / 2, (c.x[0] + c.x[1]) / 2, 'x centre');
        near((r.y[0] + r.y[1]) / 2, (c.y[0] + c.y[1]) / 2, 'y centre');
        assert.ok(Math.abs(r.x[1] - r.x[0]) >= Math.abs(c.x[1] - c.x[0]) - 1e-9, 'x shows the whole rectangle');
        assert.ok(Math.abs(r.y[1] - r.y[0]) >= Math.abs(c.y[1] - c.y[0]) - 1e-9, 'y shows the whole rectangle');
        // widened on one axis only: the other is as saved
        const widenedX = Math.abs(Math.abs(r.x[1] - r.x[0]) - Math.abs(c.x[1] - c.x[0])) > 1e-9;
        const widenedY = Math.abs(Math.abs(r.y[1] - r.y[0]) - Math.abs(c.y[1] - c.y[0])) > 1e-9;
        assert.ok(!(widenedX && widenedY), 'only one axis is widened');
    });
}

test('W1: a rectangle of the plot\'s own aspect is not widened', () => {
    const r = equalAspectRanges([0, 6], [0, 4], 600, 400);
    assert.deepEqual(r.x.map((v) => Math.round(v * 1e9) / 1e9), [0, 6]);
    assert.deepEqual(r.y.map((v) => Math.round(v * 1e9) / 1e9), [0, 4]);
});

const settings = (extra = {}) => ({ x: { type: 'obsm' }, y: { type: 'obsm' }, ...extra });
const live = () => ({
    xaxis: { range: [-9, 9], autorange: false, scaleanchor: undefined },       // the tile's widening of the saved rectangle
    yaxis: { range: [-30, 30], autorange: false, scaleanchor: 'x' },
    margin: { l: 80, r: 324, t: 30, b: 60 },
    legend: { orientation: 'v', x: 0.4, xanchor: 'left', yanchor: 'top', y: 0.8 },
    legend2: { x: 0.6 }, legend3: { x: 0.8 },
    meta: { azLegendColumns: 3, azLegendPosition: 'right', azColPlaced: true, azColMargin: { r: { set: 324, base: 80 } }, azKeep: 1 }
});

test('W1: the ranges are the saved rectangle, not the ones the tile drew', () => {
    const s = settings({ equalAspect: true, viewport2D: { axes: undefined, xrange: [-3, 1.5], yrange: [-2, 1.5] } });
    const out = exportLayout(live(), s);
    assert.deepEqual(out.xaxis.range, [-3, 1.5]);
    assert.deepEqual(out.yaxis.range, [-2, 1.5]);
    assert.equal(out.xaxis.autorange, false);
});

test('W1: a flipped axis keeps running backwards', () => {
    const s = settings({ flipY: true, viewport2D: { xrange: [0, 4], yrange: [1, 3] } });
    assert.deepEqual(exportLayout(live(), s).yaxis.range, [3, 1]);
});

test('W1: a fitted view has no range, and is fitted', () => {
    const out = exportLayout(live(), settings());
    assert.equal(out.xaxis.range, undefined);
    assert.equal(out.xaxis.autorange, true);
    const flipped = exportLayout(live(), settings({ flipX: true }));
    assert.equal(flipped.xaxis.autorange, 'reversed');
});

test('W1: a zoom made on other fields is not the view of these axes', () => {
    const s = settings({ viewport2D: { axes: 'obsm.other.0|obsm.other.1|-', xrange: [0, 1], yrange: [0, 1] } });
    s.x = { type: 'obsm', key: 'X_umap', column: '0' }; s.y = { type: 'obsm', key: 'X_umap', column: '1' };
    assert.equal(exportLayout(live(), s).xaxis.range, undefined);
});

test('a 3D plot keeps its layout (the camera is size-free)', () => {
    const layout = { scene: { camera: { eye: { x: 1, y: 1, z: 1 } } } };
    assert.deepEqual(exportLayout(layout, settings({ z: { type: 'obs' } })).scene, layout.scene);
});

test('W5: the legend columns\' residue goes: margins, record, placement, other legends', () => {
    const out = exportLayout(live(), settings());
    assert.equal(out.margin.r, 80, 'the margin the columns set is back to the one the plot was given');
    assert.equal(out.meta.azColMargin, undefined);
    assert.equal(out.meta.azColPlaced, undefined);
    assert.equal(out.meta.azLegendColumns, 3, 'the columns asked for stay');
    assert.equal(out.meta.azKeep, 1, 'other meta stays');
    assert.equal(out.legend2, undefined);
    assert.equal(out.legend3, undefined);
    assert.equal(out.legend.x, 1.05);
    assert.equal(out.legend.xanchor, 'left');
    assert.equal(out.legend.y, 0.5);
});

test('W5: a margin the user set is not the columns\' and stays', () => {
    const layout = live();
    layout.margin.r = 200;                                            // set by the user since: not the record's `set`
    assert.equal(exportLayout(layout, settings()).margin.r, 200);
});

test('W4: a legend below the plot starts at its position\'s base y, not the tile\'s fraction', () => {
    const layout = { legend: { orientation: 'h', yanchor: 'top', x: 0.5, y: -0.34 }, meta: { azLegendPosition: 'bottom' }, xaxis: {}, yaxis: {} };
    assert.equal(exportLayout(layout, settings()).legend.y, 0);
    assert.equal(layout.legend.y, -0.34, 'the live layout is not changed');
});

test('the figure\'s traces have their full names and the first legend; the arrays are shared', () => {
    const x = new Float32Array([1, 2]);
    const gd = { layout: live(), data: [{ type: 'scattergl', name: 'Haematopoietic lin…', azName: 'Haematopoietic lineage 01 progenitor', legend: 'legend2', x }] };
    const figure = exportFigure(gd, settings());
    assert.equal(figure.data[0].name, 'Haematopoietic lineage 01 progenitor');
    assert.equal(figure.data[0].legend, undefined);
    assert.equal(figure.data[0].x, x, 'the points are not copied');
    assert.equal(gd.data[0].legend, 'legend2', 'the live trace is not changed');
});

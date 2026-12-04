/**
 * The points in a zoomed 2D view (static/js/utils/view-point-style.js), the
 * count the automatic point size and opacity follow there (issue #85).
 *
 * Run:  node --test annzarro/tests/js/view-point-style.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { pointsInView, autoPointCount, debounced, SAMPLE } = await import('../../../static/js/utils/view-point-style.js');

const graph = (traces, xrange = [0, 10], yrange = [0, 10], type = 'linear') => ({
    data: traces,
    _fullLayout: { xaxis: { type, range: xrange }, yaxis: { type, range: yrange } }
});

test('counts the shown traces\' points inside both ranges, ends included', () => {
    const gd = graph([
        { type: 'scattergl', x: [0, 5, 10, 11, 5], y: [5, 5, 5, 5, 12] },
        { type: 'scattergl', x: new Float32Array([1, 2]), y: new Float32Array([1, -1]) },
        { type: 'scattergl', visible: 'legendonly', x: [1, 1], y: [1, 1] },
        { type: 'scattergl', meta: 'az-legend', x: [null], y: [null] }
    ], [10, 0], [0, 10]);
    assert.equal(pointsInView(gd, t => t.meta === 'az-legend'), 4);
});

test('no plain count: no graph, 3D, a category or log axis', () => {
    assert.equal(pointsInView(null), null);
    assert.equal(pointsInView({ data: [] }), null);
    assert.equal(pointsInView(graph([], [0, 1], [0, 1], 'category')), null);
    const g3 = graph([]);
    g3._fullLayout.scene = {};
    assert.equal(pointsInView(g3), null);
});

test('above SAMPLE points: every k-th point, across traces, scaled back up', () => {
    const n = SAMPLE + 10;   // stride 2
    const half = Math.floor(n / 2);
    const x = new Float64Array(half).map((_, i) => (i % 4 < 2 ? 1 : -1));   // half of them in view
    const gd = graph([{ type: 'scattergl', x, y: new Float64Array(half).fill(1) },
        { type: 'scattergl', x: x.slice(), y: new Float64Array(half).fill(1) }]);
    const got = pointsInView(gd);
    assert.ok(Math.abs(got - n / 2) <= 4, `${got} vs ${n / 2}`);
});

test('debounced: one run, after the last call', (t) => {
    // virtual time: a real 20 ms timer raced the test's own 5 ms wait, and a busy run (the whole node stage in parallel) let the timer fire first
    t.mock.timers.enable({ apis: ['setTimeout'] });
    let runs = 0;
    const d = debounced(() => { runs++; }, 20);
    d(); d(); d();
    t.mock.timers.tick(5);
    d();
    assert.equal(runs, 0);
    t.mock.timers.tick(19);
    assert.equal(runs, 0, 'not before the delay has passed since the last call');
    t.mock.timers.tick(1);
    assert.equal(runs, 1);
    t.mock.timers.tick(40);
    assert.equal(runs, 1, 'one run, not one per call');
    d(); d.cancel();
    t.mock.timers.tick(40);
    assert.equal(runs, 1);
});

test('autoPointCount: the points left after the plot filters, else the loaded ones', () => {
    assert.equal(autoPointCount({ _pointCount: 1000 }, {}), 1000);
    assert.equal(autoPointCount({ _pointCount: 1000, _drawnCount: 40 }, {}), 40);
    assert.equal(autoPointCount({ _pointCount: 1000, _drawnCount: 0 }, {}), 0, 'all hidden is 0, not the loaded count');
});

test('plotArea: the axes\' area drawn, else the container less the margins, else unknown', async () => {
    const { plotArea } = await import('../../../static/js/utils/view-point-style.js');
    assert.equal(plotArea({ _fullLayout: { _size: { w: 660, h: 332, l: 80, r: 158 } }, clientWidth: 1, clientHeight: 1 }), 660 * 332);
    const margins = { l: 80, r: 80, t: 80, b: 60 };
    assert.equal(plotArea({ clientWidth: 900, clientHeight: 500 }, { margins }), 740 * 360);
    assert.equal(plotArea({ clientWidth: 900, clientHeight: 500 }), 900 * 500);
    assert.equal(plotArea({ clientWidth: 100, clientHeight: 100 }, { margins }), undefined);
    assert.equal(plotArea({ _fullLayout: { _size: { w: 0, h: 0 } } }), undefined);
    assert.equal(plotArea(null), undefined);
});

test('debounced.flush: the waiting call runs now, once, and a flush with nothing waiting runs nothing (C16)', () => {
    let runs = 0;
    const d = debounced(() => { runs++; }, 10000);
    d.flush();
    assert.equal(runs, 0, 'nothing waits');
    d();
    assert.equal(d.pending(), true);
    d.flush();
    assert.equal(runs, 1);
    assert.equal(d.pending(), false);
    d.flush();
    assert.equal(runs, 1, 'it ran once');
});

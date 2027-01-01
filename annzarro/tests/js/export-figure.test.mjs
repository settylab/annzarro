/**
 * The figure of an image export is settled in one fixed order on the copy (utils/export-figure.js): legends, fit bounds, scale bar,
 * automatic point style; and each step is derived from the copy, never from the tile the live graph lives in.
 *
 * Run:  node --test annzarro/tests/js/export-figure.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { settleExportFigure } = await import('../../../static/js/utils/export-figure.js');
const { settleBelowLegend } = await import('../../../static/js/utils/legend-below.js');
const { exportBounds, noteExtent, fitMargin, fitKeys, FIT_RADIUS } = await import('../../../static/js/panels/plot-utilities/axis-fit.js');
const { autoPointCount } = await import('../../../static/js/utils/view-point-style.js');

const R = FIT_RADIUS;

function withPlotly(t, relayout) {
    const saved = globalThis.Plotly;
    globalThis.Plotly = { relayout };
    t.after(() => { globalThis.Plotly = saved; });
}

/** A drawn graph as Plotly leaves it, as far as the settling reads it. */
function graph({ legendY = 0, h = 340, depth = 60 } = {}) {
    const gd = {
        layout: { legend: { orientation: 'h', yanchor: 'top', x: 0.5, y: legendY }, xaxis: {}, yaxis: {} },
        data: [], _fullLayout: { _size: { t: 20, h, w: 500 }, xaxis: { _length: 500 }, yaxis: { _length: h } },
        querySelector: () => null, querySelectorAll: () => []
    };
    gd.__depth = depth;
    return gd;
}

test('a legend below the plot is put to its fixed point on the copy, and says it moved', async (t) => {
    const calls = [];
    withPlotly(t, async (gd, keys) => { calls.push(keys); gd.layout.legend.y = keys['legend.y']; });
    const gd = graph();
    assert.equal(await settleBelowLegend(gd), true);
    // the estimate of the axis text (60 px) and the gap (8 px) on a 340 px plot: -68 / 340
    assert.deepEqual(calls, [{ 'legend.y': -0.2 }]);
    assert.equal(await settleBelowLegend(gd), false, 'at its fixed point nothing is drawn');
    assert.equal(calls.length, 1);
});

test('the fraction follows the height of the copy, not the live graph the layout came from', async (t) => {
    withPlotly(t, async (gd, keys) => { gd.layout.legend.y = keys['legend.y']; });
    const tile = graph({ h: 200 });
    const copy = graph({ legendY: -0.34, h: 680 });                 // copied from the tile's layout, drawn taller
    assert.equal(await settleBelowLegend(tile), true);
    assert.equal(tile.layout.legend.y, -0.34);
    assert.equal(await settleBelowLegend(copy), true);
    assert.equal(copy.layout.legend.y, -0.1);
});

test('a graph with no legend below is left alone', async (t) => {
    withPlotly(t, async () => { throw new Error('nothing to draw'); });
    const gd = graph();
    gd.layout.legend = { orientation: 'v', yanchor: 'middle', y: 0.5 };
    assert.equal(await settleBelowLegend(gd), false);
});

test('the bounds of a small plot are drawn for the copy\'s axis lengths, until the copy holds them', async () => {
    const drawn = [];
    const draw = async (gd, keys) => {
        drawn.push(keys);
        for (const [k, v] of Object.entries(keys)) {
            const [axis, , bound] = k.split('.');
            const own = gd.layout[axis] || {};
            gd.layout[axis] = { ...own, autorangeoptions: { ...(own.autorangeoptions || {}), [bound]: v } };
        }
    };
    const live = {};
    const extents = { x: { lo: 0, hi: 100, category: false }, y: { lo: 0, hi: 50, category: false } };
    noteExtent(live, extents);
    const copy = graph({ h: 150 });                                  // 150 px high: under 22 R, so the margin is in px
    copy._fullLayout.xaxis._length = 100;
    await exportBounds(copy, live, draw);
    assert.equal(drawn.length, 1);
    const want = fitKeys(extents, { x: 100, y: 150 });
    assert.deepEqual(drawn[0], want);
    assert.ok(want['xaxis.autorangeoptions.minallowed'] < -5, 'a 100 px axis gets more than 5 % of its span');
    await exportBounds(copy, live, draw);
    assert.equal(drawn.length, 1, 'the copy holds them now: nothing more is drawn');
    noteExtent(live, null);
    await exportBounds(graph(), live, draw);
    assert.equal(drawn.length, 1, 'a plot with no extents (3D) draws none');
});

test('the margin is 5 % of the span except in the band 2R + 20 < L < 22R, where it is the marker radius in px', () => {
    const span = 80;
    const lo = 2 * R + 20, hi = 22 * R;
    assert.equal(fitMargin(span, lo), 0.05 * span, 'at the lower edge: 5 %');
    assert.equal(fitMargin(span, hi), 0.05 * span, 'at the upper edge: 5 %');
    assert.equal(fitMargin(span, hi + 1), 0.05 * span);
    assert.equal(fitMargin(span, 0), 0.05 * span, 'unknown length: 5 %');
    const L = lo + 1;
    assert.equal(fitMargin(span, L), R * span / (L - 2 * R));
    const inside = fitMargin(span, (lo + hi) / 2);
    assert.ok(inside > 0.05 * span, 'in the band the margin is more than 5 %');
    // continuous enough: just inside the upper edge it is close to 5 %, just inside the lower it is large
    assert.ok(Math.abs(fitMargin(span, hi - 1) - 0.05 * span) < 0.2 * span);
});

test('the steps run in the fixed order: legends, bounds, scale bar, point style, each awaited', async (t) => {
    const order = [];
    withPlotly(t, async () => {});
    const source = {
        __azExportBounds: async () => { await Promise.resolve(); order.push('bounds'); },
        __azExportScaleBar: async () => { await Promise.resolve(); order.push('scale bar'); },
        __azExportMarkers: async () => { await Promise.resolve(); order.push('markers'); }
    };
    await settleExportFigure(graph(), source);
    assert.deepEqual(order, ['bounds', 'scale bar', 'markers']);
});

test('a step that throws is a warning, and the others still run', async (t) => {
    const order = [];
    withPlotly(t, async () => {});
    const warned = [];
    const saved = console.warn;
    console.warn = (...a) => warned.push(a.join(' '));
    t.after(() => { console.warn = saved; });
    const source = {
        __azExportBounds: async () => { throw new Error('boom'); },
        __azExportMarkers: async () => { order.push('markers'); }
    };
    await settleExportFigure(graph(), source);
    assert.deepEqual(order, ['markers']);
    assert.ok(warned.some((m) => /bounds not updated/.test(m)), warned);
});

test('the count of points an export styles for is that in the copy\'s ranges, the totals the live graph\'s', () => {
    const traces = [{ type: 'scattergl', x: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], y: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9] }];
    const mk = (range) => ({ data: traces, _fullLayout: { xaxis: { type: 'linear', range }, yaxis: { type: 'linear', range } } });
    const live = { _drawnCount: 10, _pointCount: 12, ...mk([0, 9]) };
    const copy = mk([2, 5]);                                         // the copy shows 4 of the 10 points
    assert.equal(autoPointCount(copy, { viewport2D: {} }, undefined, live), 4, 'zoomed: the points in the copy\'s own view');
    assert.equal(autoPointCount(copy, {}, undefined, live), 10, 'fitted: every point drawn, from the live graph');
    assert.equal(autoPointCount(live, { viewport2D: {} }), 10, 'the live graph counts itself as before');
});

test('a figure built anew for an image takes the notice of what the plot leaves out, above all of its own; without a notice it is untouched', async () => {
    const { withNoticeAbove } = await import('../../../static/js/utils/plot-export.js');
    const { coverageMarginFor } = await import('../../../static/js/utils/panel-surface.js');
    const asked = [], built = { data: [{}], layout: { title: { text: 'Two genes' }, margin: { l: 60, t: 40 }, annotations: [{ text: 'a section' }] } };
    const again = (px) => { asked.push(px); return built; }, px = { width: 900, height: 600 };
    assert.equal(withNoticeAbove({ layout: { annotations: [{ text: 'a section' }] } }, again, px, 100), built, 'the very figure');
    assert.deepEqual(asked.pop(), px);
    const notice = { name: 'coverage-notice', text: '<b>50 of 200 cells shown</b><br>150 not in part 1 of 4', visible: false, yshift: 4 }, room = coverageMarginFor(notice);
    const { data, layout } = withNoticeAbove({ layout: { annotations: [notice] } }, again, px, 100);
    assert.deepEqual(asked.splice(0), [{ width: 900, height: 600 - room }], 'the plot is laid out in what the notice leaves');
    assert.equal(data, built.data);
    assert.deepEqual(layout.margin, { l: 60, t: 40 + room });
    assert.deepEqual(layout.annotations, [{ text: 'a section' }, { ...notice, visible: true, yshift: 44 }]);
    assert.ok(Math.abs((1 - layout.title.y) * 600 - (room + 20)) < 1e-9, 'the title stays in the middle of its own margin');
    assert.equal(notice.visible, false, 'the plot on screen keeps it hidden');
    assert.deepEqual(built.layout.margin, { l: 60, t: 40 }, 'the figure is not written to');
    // the turn: the figure never gets less than the lowest image one can ask for
    withNoticeAbove({ layout: { annotations: [notice] } }, again, { width: 900, height: 100 + room }, 100);
    const low = withNoticeAbove({ layout: { annotations: [notice] } }, again, { width: 900, height: 99 + room }, 100).layout;
    assert.deepEqual(asked.map((one) => one.height), [100, 99 + room], 'as high as without a notice');
    assert.deepEqual([low.margin.t, low.annotations[1].yshift], [40, 40 - room + 4], 'and the notice as far from the upper edge as in a higher image');
});

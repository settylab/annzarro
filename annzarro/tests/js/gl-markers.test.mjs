/**
 * Size/opacity of 2D plots go to the regl scene directly
 * (static/js/utils/gl-markers.js), not through Plotly.restyle, which reruns
 * calc for every trace: out of V8 heap at 95.6M points, the heap nearly
 * doubled at 5M. Without the scene internals it falls back to
 * Plotly.restyle, warning once; 3D plots always restyle.
 *
 * Run:  node --test annzarro/tests/js/gl-markers.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.document = { addEventListener() {}, getElementById: () => null, createElement: () => ({}) };
const restyles = [];
globalThis.Plotly = new Proxy({}, {
    get: (_, name) => (...args) => { if (name === 'restyle') restyles.push(args.slice(1)); return Promise.resolve(); }
});

const { setGlMarkers, setGlPoint, _resetGlMarkersWarning } = await import('../../../static/js/utils/gl-markers.js');
const { DataManager } = await import('../../../static/js/data-manager.js');
void DataManager;
const { restyleMarkers } = await import('../../../static/js/panels/plot-utilities/plot-update.js');

function fakeGd() {
    const calls = { update: null, clear: 0, draw: 0 };
    const traces = [
        { type: 'scattergl', meta: 'az-points', x: [1, 2], marker: { size: 5, opacity: 1 } },
        { type: 'scattergl', meta: 'az-legend', x: [null], marker: { size: 5, opacity: 1 } },   // legend entry: full opacity
        { type: 'scattergl', meta: 'az-points', x: [3, 4], marker: { size: 5, opacity: 1 } },
        // as plot-update.js draws it by default (utils/focus-style.js)
        { type: 'scattergl', name: 'Focused cell', meta: 'az-focus', x: [3], marker: { size: 10, opacity: 1, color: '#ff0000', line: { color: '#000000', width: 2 } } }
    ];
    const gd = {
        data: traces,
        _fullData: traces.map(t => ({ ...t, marker: { ...t.marker } })),
        _fullLayout: {
            _plots: { xy: { _scene: {
                markerOptions: traces.map(() => ({ size: 5, opacity: 1 })),
                scatter2d: { update: (u) => { calls.update = u; } },
                draw: () => { calls.draw++; }
            } } },
            _glcanvas: { each: (fn) => [{ regl: { clear: () => { calls.clear++; } } }].forEach(fn) }
        }
    };
    return { gd, calls };
}

const isProxy = (t) => t.meta === 'az-legend';
const style = (size, opacity) => (t) => (isProxy(t) ? null : { size, opacity });

test('the scene gets the new size and opacity; Plotly state follows; legend entries are left alone', () => {
    const { gd, calls } = fakeGd();
    assert.equal(setGlMarkers(gd, style(1.18, 0.16)), true);
    assert.deepEqual(calls.update, [{ size: 1.18, opacity: 0.16 }, {}, { size: 1.18, opacity: 0.16 }, { size: 1.18, opacity: 0.16 }]);
    assert.equal(calls.clear, 1, 'the canvas is cleared before the draw');
    assert.equal(calls.draw, 1);
    const scene = gd._fullLayout._plots.xy._scene;
    assert.deepEqual(scene.markerOptions.map(o => o.size), [1.18, 5, 1.18, 1.18]);
    assert.deepEqual(gd.data.map(t => t.marker.opacity), [0.16, 1, 0.16, 0.16]);
    assert.deepEqual(gd._fullData.map(t => t.marker.size), [1.18, 5, 1.18, 1.18]);
});

test('just before a fit the new size is set and nothing is painted: the fit paints', async () => {
    const { gd, calls } = fakeGd();
    await restyleMarkers(gd, { pointSize: 1.96, pointOpacity: 0.39 }, { paint: false });
    assert.equal(calls.update[0].size, 1.96);
    assert.equal(gd.data[0].marker.size, 1.96);
    assert.deepEqual([calls.clear, calls.draw], [0, 0]);
});

test('a new opacity carries the selection opacities Plotly derived from the old one (render drift)', () => {
    const { gd } = fakeGd();
    // as Plotly's defaults leave them: selected = the opacity, unselected = 0.2 of it; trace 2 sets its own
    gd._fullData.forEach((t) => { t.selected = { marker: { opacity: 1 } }; t.unselected = { marker: { opacity: 0.2 } }; });
    gd.data[2].unselected = { marker: { opacity: 0.5 } };
    const scene = gd._fullLayout._plots.xy._scene;
    scene.markerSelectedOptions = gd.data.map(() => ({ opacity: 1 }));
    scene.markerUnselectedOptions = gd.data.map(() => ({ opacity: 0.2 }));
    assert.equal(setGlMarkers(gd, style(3, 0.5)), true);
    assert.deepEqual(gd._fullData.map(t => t.selected.marker.opacity), [0.5, 1, 1, 0.5]);
    assert.deepEqual(gd._fullData.map(t => t.unselected.marker.opacity), [0.1, 0.2, 0.2, 0.1]);
    assert.deepEqual(scene.markerUnselectedOptions.map(o => o.opacity), [0.1, 0.2, 0.2, 0.1]);
    assert.deepEqual(scene.markerSelectedOptions.map(o => o.opacity), [0.5, 1, 1, 0.5]);
});

test('without the scene internals: false, nothing changed, one warning', () => {
    _resetGlMarkersWarning();
    const warnings = [];
    const warn = console.warn;
    console.warn = (...a) => warnings.push(a.join(' '));
    try {
        const { gd } = fakeGd();
        delete gd._fullLayout._plots.xy._scene.scatter2d;
        assert.equal(setGlMarkers(gd, style(2, 0.5)), false);
        assert.equal(setGlMarkers(gd, style(2, 0.5)), false);
        assert.equal(gd.data[0].marker.size, 5);
        assert.equal(warnings.length, 1, warnings.join('\n'));
        assert.equal(setGlMarkers({ data: [] }, style(2, 0.5)), false);
        const svg = fakeGd().gd;                     // a trace that is not scattergl: group i is not trace i
        svg._fullData[2].type = 'scatter';
        assert.equal(setGlMarkers(svg, style(2, 0.5)), false);
    } finally {
        console.warn = warn;
    }
});

// The highlight takes its own style (utils/focus-style.js), here a filled dot twice
// the size, opaque; its opacity goes with the size, since Apply to other
// panels and a preset end here too. Its colours restyle only when they change.
test('restyleMarkers: 2D plots go to the scene (the highlight at twice the size), 3D and fallback restyle', async () => {
    const settings = { pointSize: 1.96, pointOpacity: 0.39, focusedNoFill: false, focusedScale: 2 };   // the old filled dot
    const { gd, calls } = fakeGd();
    restyles.length = 0;
    await restyleMarkers(gd, settings);
    assert.equal(restyles.length, 0, 'no restyle for a 2D plot');
    assert.equal(calls.draw, 1);
    assert.deepEqual(calls.update, [{ size: 1.96, opacity: 0.39 }, {}, { size: 1.96, opacity: 0.39 }, { size: 3.92, opacity: 1 }]);

    const recoloured = fakeGd();                   // a fill colour set: one restyle, of the highlight's colour only
    restyles.length = 0;
    await restyleMarkers(recoloured.gd, { ...settings, focusedColor: '#00ff00' });
    assert.deepEqual(restyles, [[{ 'marker.color': '#00ff00' }, [3]]]);
    restyles.length = 0;

    const broken = fakeGd().gd;
    delete broken._fullLayout._plots;              // the fallback
    const warn = console.warn; console.warn = () => {};
    try { await restyleMarkers(broken, settings); } finally { console.warn = warn; }
    assert.deepEqual(restyles[0], [{ 'marker.size': 1.96, 'marker.opacity': 0.39 }, [0, 2]]);
    assert.deepEqual(restyles[1], [{ 'marker.size': 3.92, 'marker.color': '#ff0000', 'marker.opacity': 1,
                                     'marker.line.color': '#000000', 'marker.line.width': 2 }, [3]]);

    const flat = fakeGd();
    flat.gd.data.forEach(t => { t.type = 'scatter3d'; });   // 3D: restyle, no scene
    restyles.length = 0;
    await restyleMarkers(flat.gd, settings);
    assert.equal(restyles.length, 2);
    assert.equal(flat.calls.draw, 0);
});

// Plotly folds the marker opacity into the per-point colours it makes, and
// draws them at scene opacity 1: an opacity set in the scene came on top
// (0.4 colours at 0.8 drew at 0.32 until the next full redraw). Those traces
// restyle; per-point colours from scattergl-calc.js keep the opacity in the scene.
test('opacity: refused for Plotly\'s per-point colours, applied to scattergl-calc.js ones', async () => {
    const { OPACITY_IN_SCENE } = await import('../../../static/js/utils/scattergl-calc.js');
    const { gd, calls } = fakeGd();
    const opts = gd._fullLayout._plots.xy._scene.markerOptions;
    opts[2].colors = [[1, 0, 0, 0.4], [0, 1, 0, 0.4]];
    assert.equal(setGlMarkers(gd, style(2, 0.8)), false);
    assert.equal(calls.update, null, 'nothing changed');
    assert.equal(setGlMarkers(gd, (t) => (isProxy(t) ? null : { size: 3 })), true, 'a size alone is fine');
    opts[2][OPACITY_IN_SCENE] = true;
    assert.equal(setGlMarkers(gd, style(2, 0.8)), true);
    assert.equal(opts[2].opacity, 0.8);
});

// the focused-cell marker moves in the scene too: a restyle of its x and y reran calc and the
// scene of every trace (66 to 90 ms at 1M points on a GPU, 400 ms in software GL)
function pointGd(type = 'linear') {
    const { gd, calls } = fakeGd();
    const axis = { type, d2c: Number, c2l: (v) => (type === 'log' ? Math.log10(v) : v) };
    gd._fullLayout.xaxis = axis;
    gd._fullLayout.yaxis = { ...axis };
    gd.data[3].y = [7];
    gd._fullData = gd.data.map((t) => ({ ...t, _length: t.x.length }));
    const scene = gd._fullLayout._plots.xy._scene;
    scene.markerOptions[3].positions = [3, 7];
    gd.calcdata = gd.data.map(() => [{ t: {} }]);
    return { gd, calls, scene };
}

test('the focused marker moves in the scene: position, Plotly state and calcdata follow, no restyle', () => {
    const { gd, calls, scene } = pointGd();
    const before = restyles.length;
    assert.equal(setGlPoint(gd, 3, 10, 20), true);
    assert.deepEqual(calls.update, [{}, {}, {}, { positions: [10, 20] }]);
    assert.equal(calls.clear, 1);
    assert.equal(calls.draw, 1);
    assert.deepEqual(scene.markerOptions[3].positions, [10, 20]);
    assert.deepEqual([gd.data[3].x, gd.data[3].y], [[10], [20]]);
    assert.deepEqual([gd._fullData[3].x, gd._fullData[3].y], [[10], [20]]);
    assert.deepEqual(gd.calcdata[3][0].t.positions, [10, 20]);
    assert.equal(restyles.length, before);
    // log axes: the scene holds log10, as Plotly's calc makes it
    const log = pointGd('log');
    assert.equal(setGlPoint(log.gd, 3, 100, 1000), true);
    assert.deepEqual(log.scene.markerOptions[3].positions, [2, 3]);
    assert.deepEqual(log.gd.data[3].x, [100]);
});

test('the focused marker falls back to a restyle when the trace or the axes are not as expected', () => {
    let t = pointGd();
    assert.equal(setGlPoint(t.gd, 0, 1, 1), false, 'a trace of more than one point');
    assert.deepEqual(t.gd.data[0].x, [1, 2]);
    t = pointGd('category');
    assert.equal(setGlPoint(t.gd, 3, 1, 1), false, 'a category axis');
    t = pointGd();
    assert.equal(setGlPoint(t.gd, 3, NaN, 1), false, 'no position');
    assert.deepEqual(t.gd.data[3].x, [3]);
    t = pointGd();
    delete t.gd.calcdata;
    assert.equal(setGlPoint(t.gd, 3, 1, 1), false, 'not calculated yet');
    assert.equal(t.calls.draw, 0);
});

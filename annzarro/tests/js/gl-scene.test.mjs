/**
 * Plotly's scattergl plot step, wrapped (static/js/utils/gl-scene.js): positions reach the GPU once, a graph without
 * hover gives its calc positions up once drawn (and gets them back to select), and legend visibility and single
 * colours go to the regl scene. Plotly's plot step is played here by a stand-in that calls the scene the way
 * scattergl/plot.js (v2.35.3) does: on a dirty scene it creates scatter2d and updates it with the marker options, then
 * (not selecting) updates it with them again; selecting, it updates select2d with them.
 *
 * Run:  node --test annzarro/tests/js/gl-scene.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const restyles = [];
globalThis.Plotly = {
    restyle: (gd, aobj, traces) => {
        restyles.push([aobj, traces]);
        // Plotly's supplyDefaults: the full traces from the input, the calcdata linked to them
        gd._fullData = gd.data.map((t, i) => ({ ...gd._fullData[i], ...t, visible: t.visible === undefined ? true : t.visible,
            marker: { ...gd._fullData[i].marker, ...t.marker }, _input: t }));
        gd.calcdata.forEach((cd, i) => { cd[0].trace = gd._fullData[i]; });
        return Promise.resolve();
    }
};

const { wrapScatterglPlot, setGlVisible, setGlColors, sceneColor, _setGlSceneDisabled } = await import('../../../static/js/utils/gl-scene.js');
const { setGlPoint } = await import('../../../static/js/utils/gl-markers.js');

/** A regl-scatter2d stand-in: records what each update gave each group. */
function instance(log) {
    return {
        update(...args) {
            const list = args.length === 1 && Array.isArray(args[0]) ? args[0] : args;
            log.push(list.map((o) => (o && typeof o === 'object' && !Array.isArray(o) && 'positions' in o ? o.positions : null)));
            log.options.push(list);
        },
        draw() {}
    };
}

/** Plotly's scattergl plot step as far as the scene sees it. */
function plotStep(logs) {
    return function plot(gd, subplot, cdata) {
        const scene = subplot._scene;
        logs.plotted.push(cdata.length);
        if (!cdata.length) return;
        if (scene.dirty && scene.scatter2d === true) scene.scatter2d = instance(logs.scatter);
        if (scene.dirty) scene.scatter2d.update(scene.markerOptions);
        const selecting = gd._fullLayout.dragmode === 'lasso';
        if (selecting) {
            if (!scene.select2d) scene.select2d = instance(logs.select);
            scene.select2d.update(scene.markerOptions);
        } else {
            scene.scatter2d.update(scene.markerOptions);
        }
    };
}

const linear = { type: 'linear' };

/** Plotly's calc for `xs` (one x/y array per trace): a fresh scene state, positions and ids as calc.js builds them. */
function calc(gd, scene) {
    scene.dirty = true;
    scene.markerOptions = [];
    scene.count = 0;
    gd.calcdata = gd._fullData.map((full) => {
        if (full.visible !== true) return [{ trace: full }];
        const x = full.x, y = full.y;
        const positions = [];
        x.forEach((v, i) => positions.push(v, y[i]));
        const t = { _scene: scene, index: scene.count++, x, y, positions, ids: x.map((_, i) => i) };
        scene.markerOptions.push({ positions, color: full.marker.color, size: 3, opacity: 1 });
        return [{ t, trace: full }];
    });
}

function graph({ hover = false, traces = 3, autorange = false } = {}) {
    const logs = { scatter: [], select: [], plotted: [] };
    logs.scatter.options = [];
    logs.select.options = [];
    const module = { name: 'scattergl', plot: plotStep(logs) };
    module.plot.reglPrecompiled = { a: 1 };
    assert.equal(wrapScatterglPlot(module), true);
    // the fork's scene (annzarro/perf-083): `hidden` leaves a group out of every draw; setHidden sets it and draws again
    const scene = { dirty: true, scatter2d: true, select2d: false, count: 0, markerOptions: [], draws: [], hidden: [], setHiddenCalls: [] };
    scene.draw = function () { scene.draws.push(scene.markerOptions.map((o, i) => (o && !scene.hidden[i] ? i : null)).filter((i) => i !== null)); scene.dirty = false; };
    scene.setHidden = function (map) { scene.setHiddenCalls.push({ ...map }); for (const k in map) scene.hidden[k] = !!map[k]; scene.draw(); };
    const data = Array.from({ length: traces }, (_, k) => ({ type: 'scattergl', showlegend: k === 0, x: [k, k + 1], y: [k + 2, k + 3],
        marker: { color: `rgb(${k},0,0)`, symbol: 'circle', line: { color: '#444' } } }));
    const subplot = { _scene: scene };
    const gd = {
        data,
        layout: { showlegend: true },
        _fullLayout: { hovermode: hover ? 'closest' : false, dragmode: 'zoom', clickmode: 'event',
            xaxis: { autorange }, yaxis: { autorange: false },
            _plots: { xy: subplot }, _glcanvas: { each: (fn) => [{ regl: { clear() { logs.cleared = (logs.cleared || 0) + 1; } } }].forEach(fn) } },
        _fullData: data.map((t) => ({ ...t, visible: true, xaxis: 'x', yaxis: 'y', _module: module, _input: t, _xA: linear, _yA: linear,
            _length: t.x.length, marker: { ...t.marker } }))
    };
    calc(gd, scene);
    const draw = (cdata) => { module.plot(gd, subplot, cdata || gd.calcdata.filter((cd) => cd[0].trace.visible === true)); scene.draw(); };
    return { gd, scene, logs, module, subplot, draw };
}

const uploads = (log) => log.flat().filter(Boolean).length;

test('a first draw uploads each trace\'s positions once, a relayout none, a new calc again', () => {
    const { gd, scene, logs, draw } = graph({ hover: true });
    draw();
    assert.equal(uploads(logs.scatter), 3, 'two updates with the same positions upload them once');
    draw();
    draw();
    assert.equal(uploads(logs.scatter), 3, 'pan and zoom: no positions sent');
    // the size update gl-markers.js sends, and the viewport, still go through
    assert.ok(logs.scatter.options.at(-1).every((o) => o && o.size === 3));
    calc(gd, scene);
    draw();
    assert.equal(uploads(logs.scatter), 6, 'a calc makes new arrays: uploaded');
    assert.ok(scene.markerOptions.every((o) => o.positions), 'with hover the scene keeps its positions');
});

test('the precompiled regl commands stay on the plot step, and wrapping twice is wrapping once', () => {
    const { module } = graph();
    const wrapped = module.plot;
    assert.deepEqual(wrapped.reglPrecompiled, { a: 1 });
    assert.equal(wrapScatterglPlot(module), true);
    assert.equal(module.plot, wrapped);
    assert.equal(wrapScatterglPlot({ name: 'scatter', plot() {} }), false);
});

test('an update in another form forgets what was sent: the next one uploads', () => {
    const { scene, logs, draw } = graph({ hover: true });
    draw();
    scene.scatter2d.update({ positions: [9, 9] });
    draw();
    assert.equal(uploads(logs.scatter), 3 + 1 + 3);
});

test('without hover, drawn positions and ids are given up and come back, the same numbers, when read', () => {
    const { gd, scene, logs, draw } = graph();
    const before = gd.calcdata.map((cd) => [...cd[0].t.positions]);
    draw();
    assert.ok(scene.markerOptions.every((o) => !('positions' in o)), 'the scene options let them go');
    draw();
    assert.equal(uploads(logs.scatter), 3);
    gd.calcdata.forEach((cd, i) => {
        const t = cd[0].t;
        assert.ok(Object.getOwnPropertyDescriptor(t, 'positions').get, 'not held');
        assert.deepEqual(Array.from(t.positions), before[i]);
        assert.ok(Array.isArray(t.positions) && Array.isArray(t.ids), 'the kind of array calc made');
        assert.deepEqual(Array.from(t.ids), [0, 1]);
        assert.equal(Object.getOwnPropertyDescriptor(t, 'positions').get, undefined, 'read once, kept');
    });
});

test('typed calc arrays (scattergl-calc.js typedPositions) come back typed', () => {
    const { gd, scene, draw } = graph();
    for (const cd of gd.calcdata) {
        const t = cd[0].t;
        t.positions = Float64Array.from(t.positions);
        t.ids = Uint32Array.from(t.ids);
        scene.markerOptions[t.index].positions = t.positions;
    }
    draw();
    assert.ok(gd.calcdata.every((cd) => cd[0].t.positions instanceof Float64Array && cd[0].t.ids instanceof Uint32Array));
});

test('a missing value is NaN in the rebuilt positions, as in Plotly\'s', () => {
    const { gd, draw } = graph();
    gd.calcdata[1][0].t.x = [1, undefined];
    draw();
    assert.ok(Number.isNaN(gd.calcdata[1][0].t.positions[2]));
});

test('selecting: the scene options get the positions back first, and the selection layer has them once', () => {
    const { gd, scene, logs, draw } = graph();
    draw();
    gd._fullLayout.dragmode = 'lasso';
    draw();
    assert.ok(scene.markerOptions.every((o) => o.positions && o.positions.length === 4));
    assert.equal(uploads(logs.select), 3);
    draw();
    assert.equal(uploads(logs.select), 3);
    gd._fullLayout.dragmode = 'zoom';
    draw();
    assert.ok(scene.markerOptions.every((o) => !('positions' in o)), 'given up again once not selecting');
});

test('disabled: the plot step is Plotly\'s own', () => {
    _setGlSceneDisabled(true);
    try {
        const { logs, draw } = graph();
        draw();
        draw();
        assert.equal(uploads(logs.scatter), 9);
    } finally {
        _setGlSceneDisabled(false);
    }
});

test('setGlPoint moves the focused marker of a scene whose positions were given up', () => {
    const { gd, scene, draw } = graph();
    gd._fullData[2]._length = 1;
    gd._fullLayout.xaxis = { type: 'linear', d2c: (v) => v, autorange: false };
    gd._fullLayout.yaxis = { type: 'linear', d2c: (v) => v, autorange: false };
    draw();
    assert.equal(setGlPoint(gd, 2, 5, 6), true);
    assert.deepEqual(scene.markerOptions[2].positions, [5, 6]);
});

test('hiding traces in the scene: Plotly state as a restyle sets it, the group hidden through the scene (scene.setHidden), the plot step sees every group', () => {
    const { gd, scene, logs, draw, module, subplot } = graph();
    draw();
    restyles.length = 0;
    assert.equal(setGlVisible(gd, [1], ['legendonly']), true);
    assert.equal(gd.data[1].visible, 'legendonly');
    assert.equal(gd._fullData[1].visible, 'legendonly');
    assert.deepEqual(restyles, [[{ showlegend: [false] }, [1]]], 'one style edit (the trace\'s own showlegend, as it is): the legend, no calc');
    assert.deepEqual(scene.setHiddenCalls, [{ 1: true }], 'one setHidden, by scene group index');
    assert.equal(scene.hidden[1], true);
    assert.deepEqual(scene.draws.at(-1), [0, 2], 'the hidden group is not drawn');
    assert.ok(scene.markerOptions[1], 'its options are kept');
    // a pan: Plotly gives the visible traces; the scene's loop needs all
    logs.plotted.length = 0;
    module.plot(gd, subplot, gd.calcdata.filter((cd) => cd[0].trace.visible === true));
    assert.deepEqual(logs.plotted, [3]);
    assert.equal(uploads(logs.scatter), 3);
    assert.equal(scene.hidden[1], true, 'the pan kept it hidden in the scene');
    assert.deepEqual(scene.draws.at(-1), [0, 2]);
    assert.equal(setGlVisible(gd, [1], [true]), true);
    assert.deepEqual(scene.setHiddenCalls.at(-1), { 1: false });
    assert.deepEqual(scene.draws.at(-1), [0, 1, 2]);
    void draw;
});

test('hiding falls back (nothing changed) where it cannot be the restyle', () => {
    let g = graph({ autorange: true });
    g.draw();
    assert.equal(setGlVisible(g.gd, [1], ['legendonly']), false, 'an autoranged axis is fitted again by a restyle');
    assert.equal(g.gd.data[1].visible, undefined);
    g = graph();
    g.gd._fullData[1].visible = 'legendonly';
    g.gd.data[1].visible = 'legendonly';
    calc(g.gd, g.scene);
    g.draw();
    assert.equal(setGlVisible(g.gd, [1], [true]), false, 'never drawn: Plotly has to calc it');
    g = graph();
    g.draw();
    g.gd.data = g.gd.data.map((t) => ({ ...t }));
    assert.equal(setGlVisible(g.gd, [1], ['legendonly']), false, 'gd.data is a batch copy');
    g = graph();
    assert.equal(setGlVisible(g.gd, [1], ['legendonly']), false, 'not drawn yet');
});

test('a single colour goes to the scene; a colour per point falls back', () => {
    const { gd, scene, logs, draw } = graph();
    draw();
    assert.equal(setGlColors(gd, [0, 2], ['#ff0000', 'rgb(0, 0, 255)']), true);
    assert.equal(gd.data[0].marker.color, '#ff0000');
    assert.equal(gd._fullData[2].marker.color, 'rgb(0, 0, 255)');
    const u8 = (...v) => Uint8Array.from(v);
    assert.deepEqual(scene.markerOptions[0].color, u8(255, 0, 0, 255), 'what Plotly\'s calc would put there');
    assert.deepEqual(scene.markerOptions[2].borderColor, u8(68, 68, 68, 255));
    const last = logs.scatter.options.at(-1);
    assert.deepEqual([last[0], last[1], last[2]], [{ color: u8(255, 0, 0, 255), borderColor: u8(68, 68, 68, 255) }, undefined,
        { color: u8(0, 0, 255, 255), borderColor: u8(68, 68, 68, 255) }]);
    assert.equal(uploads(logs.scatter), 3);
    scene.markerOptions[1] = { colors: [[0, 0, 0, 1]] };
    assert.equal(setGlColors(gd, [1], ['#000']), false);
    gd._fullData[0].marker.symbol = 'circle-open';
    assert.equal(setGlColors(gd, [0], ['#000']), false);
});

test('sceneColor: the bytes of Plotly\'s Color.normalize for the forms it reads, null for the others', () => {
    const u8 = (...v) => Uint8Array.from(v);
    assert.deepEqual(sceneColor('#123456'), u8(18, 52, 86, 255));
    assert.deepEqual(sceneColor('#abc'), u8(170, 187, 204, 255));
    assert.deepEqual(sceneColor('rgb(18, 52, 86)'), u8(18, 52, 86, 255));
    assert.deepEqual(sceneColor('rgba(18,52,86,0.5)'), u8(18, 52, 86, 128), 'rounded, as Plotly 4 does');
    assert.deepEqual(sceneColor('rgba(0, 0, 0, 0)'), u8(0, 0, 0, 0));
    assert.deepEqual(sceneColor('rgb(0, 0, 0)'), u8(0, 0, 0, 255));
    assert.deepEqual(sceneColor('hsl(0, 65%, 55%)'), u8(215, 66, 66, 255), 'the default category palette');
    assert.deepEqual(sceneColor('hsl(120, 0%, 50%)'), u8(128, 128, 128, 255));
    for (const other of ['red', 'hsl(0deg, 50%, 50%)', 'rgb(10%, 0%, 0%)', 'rgba(1, 2, 3)', 'hsl(0, 50, 50)', '#12345678', '', null, 7]) {
        assert.equal(sceneColor(other), null, String(other));
    }
});

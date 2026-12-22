/**
 * The 3D scene's host (panels/plot-utilities/scene-host.js; plot unification M2) with a fake graph div: the camera the user
 * turns is stored rounded once it rests and the default camera as none, Reset camera clears it, a scene exports as an image
 * only, and the labels follow the camera while it is dragged.
 *
 * Run:  node --test annzarro/tests/js/scene-host.test.mjs
 */
import test, { mock } from 'node:test';
import assert from 'node:assert/strict';
import { S3, cameraAt } from './helpers/scene-boxes.mjs';

const { mountSceneHost, blankSceneAxes } = await import('../../../static/js/panels/plot-utilities/scene-host.js');
const { CAMERA_SETTLE_MS } = await import('../../../static/js/utils/scene-camera.js');

const words = { resetCamera: 'Reset camera', tag: '3D', leftOut: 'left out', offTag: '2D', svgOff: '3D exports as an image only.' };

/** A graph div as far as the host reads it: listeners, a layout with scene annotations, a scene that reports its camera. */
function fakeGd(camera = S3.DEFAULT_CAMERA) {
    const listeners = new Map();
    const gd = {
        layout: { scene: { annotations: [] } },
        _fullLayout: { scene: { annotations: [], aspectratio: { x: 1, y: 0.5, z: 0.6 }, _scene: { getCamera: () => camera, drawAnnotations() {} } } },
        on(type, fn) { listeners.set(type, fn); },
        removeListener(type, fn) { if (listeners.get(type) === fn) listeners.delete(type); },
        emit(type, ev) { const fn = listeners.get(type); if (fn) fn(ev); },
        listeners
    };
    return gd;
}

function host({ gd = fakeGd(), stored = { camera: undefined }, three = true } = {}) {
    const writes = [];
    const h = mountSceneHost(gd, {
        cameraOf: () => stored.camera, tagKey: 'x-3d', words, labelSpec: () => (three ? {} : null),
        storeView: (patch) => { writes.push(patch); stored.camera = patch.camera; }
    });
    return { h, gd, writes, stored };
}

const spec = () => {
    const labels = ['p', 'q'];
    return { x: { labels, positions: [0, 1], extent: 2, title: 'X' }, y: { labels, positions: [0, 1], extent: 2, title: 'Y' }, aspect: { x: 1, y: 1, z: 0.6 }, z: 0, font: { size: 12 } };
};

test('the default camera is stored as none, a turned one rounded, once it has rested', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    globalThis.window = { Plotly: { relayout() {} } };
    try {
        const { h, gd, writes } = host();
        h.afterDraw({ labels3d: spec() });
        gd.emit('plotly_relayout', { 'scene.camera': S3.DEFAULT_CAMERA });
        mock.timers.tick(CAMERA_SETTLE_MS + 400);
        assert.deepEqual(writes, [{ camera: undefined }], 'the default camera: no camera stored');
        const turned = { eye: { x: 0.123456789, y: -2.000001, z: 0.5 }, center: { x: 0, y: 0, z: 0 }, up: { x: 0, y: 0, z: 1 } };
        gd.emit('plotly_relayout', { 'scene.camera': turned });
        mock.timers.tick(CAMERA_SETTLE_MS + 400);
        assert.equal(writes.length, 2);
        const stored = writes[1].camera;
        assert.ok(stored && Math.abs(stored.eye.x - 0.123456789) < 1e-3 && String(stored.eye.x).length < 10, `rounded: ${JSON.stringify(stored)}`);
    } finally { mock.timers.reset(); delete globalThis.window; }
});

test('the labels follow the camera while it is dragged: the host is always live', () => {
    const { h, gd } = host();
    h.afterDraw({ labels3d: spec() });
    assert.ok(gd.listeners.has('plotly_relayouting'), 'a held drag is listened to');
    assert.ok(gd.listeners.has('plotly_relayout'));
    // a 2D drawing takes the watchers away
    h.afterDraw(null);
    assert.equal(gd.listeners.size, 0);
});

test('a drawing laid out for the stored camera takes the labels of the camera on screen', () => {
    const across = { ...spec(), options: { rotation: 'across' } };
    const turned = cameraAt(45, 25);
    const gd = fakeGd(turned);
    // the scene was turned a moment ago and its camera is not stored yet: the figure has the default camera's labels
    gd.layout.scene.annotations = S3.sceneLabels(across, S3.DEFAULT_CAMERA);
    gd._fullLayout.scene.annotations = S3.sceneLabels(across, S3.DEFAULT_CAMERA);
    host({ gd }).h.afterDraw({ labels3d: across });
    const angles = (list) => list.filter((a) => a.name === 'x label').map((a) => a.textangle);
    const want = angles(S3.sceneLabels(across, turned));
    assert.notDeepEqual(want, angles(S3.sceneLabels(across, S3.DEFAULT_CAMERA)), 'the two cameras ask for other angles');
    assert.deepEqual(angles(gd._fullLayout.scene.annotations), want);
    assert.deepEqual(angles(gd.layout.scene.annotations), want);
});

test('a camera set at once: the labels the scene draws from are moved, also where its layout is not the graph\'s own', () => {
    globalThis.window = { Plotly: { relayout() { assert.fail('only offsets change: no relayout'); } } };
    try {
        const upright = { ...spec(), options: { rotation: 'xvertical' } };
        const from = cameraAt(-45, 25);
        const to = cameraAt(-20, 25);
        const gd = fakeGd(from);
        const scene = gd._fullLayout.scene._scene;
        const labels = () => S3.sceneLabels(upright, from);
        gd.layout.scene.annotations = labels();
        gd._fullLayout.scene.annotations = labels();
        // Plotly lays the graph out anew for a camera alone and leaves the scene on the layout it last drew
        scene.fullSceneLayout = { annotations: labels() };
        let drawn = null;
        scene.drawAnnotations = (sc) => { drawn = sc.fullSceneLayout.annotations.map((a) => [a.xshift, a.yshift]); };
        host({ gd }).h.afterDraw({ labels3d: upright });
        gd.emit('plotly_relayout', { 'scene.camera': to });
        const want = S3.sceneLabels(upright, to).map((a) => [a.xshift, a.yshift]);
        assert.notDeepEqual(want, labels().map((a) => [a.xshift, a.yshift]), 'the two cameras ask for other offsets');
        assert.deepEqual(drawn, want);
    } finally { delete globalThis.window; }
});

test('exportOff: a scene exports as an image only, in 3D; nothing is off in 2D', () => {
    assert.equal(host({ three: true }).h.exportOff('svg'), words.svgOff);
    assert.equal(host({ three: true }).h.exportOff('png'), '');
    assert.equal(host({ three: false }).h.exportOff('svg'), '');
});

test('the modebar: Plotly\'s own camera buttons go, Reset camera clears the stored camera and shows the default view', () => {
    const relayouts = [];
    globalThis.window = { Plotly: { Icons: { home: { path: 'M0' } }, relayout: (...a) => relayouts.push(a) } };
    try {
        const stored = { camera: { eye: { x: 1, y: 1, z: 1 } } };
        const { h, gd, writes } = host({ stored });
        const config = h.modebar({ modeBarButtonsToRemove: ['lasso2d', 'resetCameraDefault3d'] });
        assert.deepEqual(config.modeBarButtonsToRemove.sort(), ['lasso2d', 'resetCameraDefault3d', 'resetCameraLastSave3d']);
        const [button] = config.modeBarButtonsToAdd;
        assert.equal(button.title, 'Reset camera');
        button.click(gd);
        assert.deepEqual(writes, [{ camera: undefined }]);
        assert.deepEqual(relayouts, [[gd, { 'scene.camera': S3.DEFAULT_CAMERA }]]);
        // nothing stored: nothing to clear, the view is still reset
        const none = host();
        none.h.modebar({}).modeBarButtonsToAdd[0].click(none.gd);
        assert.deepEqual(none.writes, []);
    } finally { delete globalThis.window; }
});

test('currentEdges: the edges the labels stand on for the camera on screen', () => {
    const camera = cameraAt(135, 30);
    const { h } = host({ gd: fakeGd(camera) });
    assert.deepEqual(h.currentEdges(), S3.labelEdges(camera, { x: 1, y: 0.5, z: 0.6 }));
});

test('blankSceneAxes names the axes with no range the GL scene can draw', () => {
    const ax = (range, text) => ({ range, title: { text } });
    const fl = (x, y, z) => ({ scene: { xaxis: ax(...x), yaxis: ax(...y), zaxis: ax(...z) } });
    assert.deepEqual(blankSceneAxes(fl([[0, 1], 'X'], [[-3, 2], 'Y'], [[10, 20], 'Z'])), []);
    // the range Plotly gave a near-constant column: 3e-15 wide around -0.0108
    assert.deepEqual(blankSceneAxes(fl([[-0.010766389836438456, -0.010766389836435125], 'DM 0'], [[0, 1], 'Y'], [[0, 1], 'Z'])), ['DM 0']);
    assert.deepEqual(blankSceneAxes(fl([[NaN, 1], 'X'], [[2, 2], 'Y'], [[0, 1], 'Z'])), ['X', 'Y']);
    // a box that Plotly's 'data' aspect collapsed (x 2e-9 of y): the axes' ranges are fine, the scene draws nothing
    const sliver = fl([[0, 1], 'X'], [[0, 1], 'Y'], [[0, 1], 'Z']);
    sliver.scene.aspectratio = { x: 2e-9, y: 19859, z: 25050 };
    assert.deepEqual(blankSceneAxes(sliver), ['X']);
    sliver.scene.aspectratio = { x: 0.5, y: 1, z: NaN };
    assert.deepEqual(blankSceneAxes(sliver), ['Z']);
    assert.deepEqual(blankSceneAxes({}), []);
    assert.deepEqual(blankSceneAxes(null), []);
});

test('a scene with an axis that cannot be drawn is told to the user, one that can is not', () => {
    const seen = [];
    globalThis.document = { dispatchEvent: (e) => seen.push(e.detail) };
    try {
        const gd = fakeGd();
        gd._fullLayout.scene.xaxis = { range: [1, 1], title: { text: 'DM 0' } };
        host({ gd }).h.afterDraw({ labels3d: spec() });
        assert.equal(seen.length, 1);
        assert.equal(seen[0].type, 'error');
        assert.match(seen[0].message, /DM 0 has no range/);
        const ok = fakeGd();
        ok._fullLayout.scene.xaxis = { range: [0, 1], title: { text: 'X' } };
        host({ gd: ok }).h.afterDraw({ labels3d: spec() });
        assert.equal(seen.length, 1);
    } finally { delete globalThis.document; }
});

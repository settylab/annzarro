/** The camera a plot in space opens with, written into its settings or not, is one view: for the history, and where the plot stores what it is told (utils/scene-camera.js sameCloudView). */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window ??= { addEventListener() {}, removeEventListener() {} };
await import('../../../static/js/panels/registrations.js');
const { viewJson, viewOf, viewDiffers, sameButFilledIn } = await import('../../../static/js/utils/url-history.js');
const { CLOUD_CAMERA } = await import('../../../static/js/utils/scene-3d.js');
const { attachViewportTracking } = await import('../../../static/js/panels/plot-utilities/plot-make-helper.js');

const OPENING = JSON.parse(JSON.stringify(CLOUD_CAMERA)), TURNED = { ...OPENING, eye: { x: 1, y: 2, z: 1 } };
const plot = (viewport3D) => ({ id: 'a', z: { type: 'obs', key: 'n' }, ...(viewport3D === undefined ? {} : { viewport3D }) });
const view = (viewport3D) => ({ layout: { panelConfigs: { a: plot(viewport3D) } } });
const key = (viewport3D) => `a.zarr\n${viewJson(view(viewport3D))}`;

for (const [name, camera, same] of [
    ['the opening camera', OPENING, true], ['the opening camera, its eye alone named', { eye: OPENING.eye }, true], ['null', null, true],
    ['the opening camera a hair beside', { ...OPENING, eye: { x: 1.55004, y: 1.55, z: 1.54996 } }, true],
    ['a turned camera', TURNED, false], ['a tilted camera', { ...OPENING, up: { x: 0, y: 1, z: 0 } }, false], ['a camera moved aside', { ...OPENING, center: { x: 0.2, y: 0, z: 0 } }, false],
]) {
    test(`the history: ${name} beside none is ${same ? 'the same view' : 'another view'}`, () => {
        assert.equal(sameButFilledIn(key(camera), key()), same, 'the text of the address');
        assert.equal(viewDiffers(plot(camera), plot()), !same, 'what a step compares');
        assert.equal(viewOf(plot(camera)) === null, same, 'what a step draws');
    });
}

for (const [name, named] of [
    ['with many digits', { eye: { x: 2.123456789, y: 1.987654321, z: 1.1 }, up: { x: 0, y: 0, z: 1 }, center: { x: 0, y: 0, z: 0 } }],
    ['with its parts in another order', { center: { x: 0, y: 0, z: 0 }, eye: { z: 1, y: 2, x: 1 }, up: { x: 0, y: 0, z: 1 } }],
    ['by its eye alone', { eye: { x: 1, y: 2, z: 1 } }],
    ['by its tilt alone', { up: { x: 0, y: 1, z: 0 } }],
]) {
    test(`a turned camera that a view names ${name} is the one the plot stores`, () => {
        const stored = told({ ...OPENING, ...named });
        assert.equal(sameButFilledIn(key(stored), key(named)), true, 'the text of the address');
        assert.equal(viewDiffers(plot(stored), plot(named)), false, 'what a step compares');
    });
}

test('a Reset after a turn is a change', () => assert.equal(sameButFilledIn(key(OPENING), key(TURNED)), false));

/** The plot's settings after the plot library reported `cameras`, one after another. */
function told(...cameras) {
    const on = {}, settings = plot();
    globalThis.document ??= { querySelectorAll: () => [], documentElement: {}, addEventListener() {} };
    const container = { on: (name, act) => { on[name] = act; }, removeListener() {}, _fullLayout: { scene: {} }, layout: {}, data: [] };
    attachViewportTracking(container, settings);
    for (const camera of cameras) on.plotly_relayout({ 'scene.camera': camera });
    return settings.viewport3D ?? null;
}

test('the opening camera is stored as none, whoever reports it', () => assert.equal(told(OPENING), null));
test('a turned camera is stored', () => assert.deepEqual(told(TURNED), TURNED));
test('turned and back to the opening one: none', () => assert.equal(told(TURNED, OPENING), null));

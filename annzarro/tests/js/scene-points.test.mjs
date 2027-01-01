/**
 * utils/scene-points.js: every 3D scene AnnZarro draws asks the Plotly fork for disc markers and depth-correct blending.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { SCENE_POINTS, withScenePoints } from '../../../static/js/utils/scene-points.js';

test('a 3D layout asks for both, and keeps what it had', () => {
    const layout = { width: 10, scene: { aspectmode: 'cube' } };
    const out = withScenePoints(layout);
    assert.deepEqual(out, { width: 10, scene: { markerrender: 'auto', oit: 'auto', aspectmode: 'cube' } });
    assert.deepEqual(layout, { width: 10, scene: { aspectmode: 'cube' } }, 'the layout given is not changed');
});

test('a scene that sets one itself keeps it', () => {
    assert.equal(withScenePoints({ scene: { oit: 'off' } }).scene.oit, 'off');
    assert.equal(withScenePoints({ scene: { oit: 'off' } }).scene.markerrender, SCENE_POINTS.markerrender);
});

test('a layout without a scene is returned as it is', () => {
    const layout = { xaxis: {} };
    assert.equal(withScenePoints(layout), layout);
    assert.equal(withScenePoints(undefined), undefined);
});

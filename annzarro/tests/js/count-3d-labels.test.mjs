/**
 * The Count Plot's 3D labels take the Cell-Gene Plot's options (plot unification M2): Label side, justification, rotation,
 * angle and padding, stored under `labels3d`, read by draw-3d.js through utils/scene-3d.js `labelOptions3d`, cleaned by
 * `cleanLabels3d` (a bad value is reported and dropped).
 *
 * Run:  node --test annzarro/tests/js/count-3d-labels.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { CASES, figureOf } from './helpers/plot-figures.mjs';
import { S3, cameraAt } from './helpers/scene-boxes.mjs';

const M = await import('../../../static/js/utils/count-plot-model.js');

const heatmap3d = CASES.find((c) => c.id === 'cell-count-heatmap-3d');
const figure = (labels3d) => figureOf(heatmap3d, labels3d ? { labels3d } : {});
const labelsOf = (fig, camera, name) => S3.sceneLabels(fig.labels3d, camera).filter((a) => a.name === name);
const DEFAULT = cameraAt(-45, 30);

test('Rotation X vertical: the x labels stand at 90 degrees and the y labels level', () => {
    const fig = figure({ rotation: 'xvertical' });
    assert.ok(labelsOf(fig, DEFAULT, 'x label').every((a) => a.textangle === 90));
    assert.ok(labelsOf(fig, DEFAULT, 'y label').every((a) => a.textangle === 0));
    // the figure's own annotations are for the default camera
    assert.deepEqual(fig.layout.scene.annotations.filter((a) => a.name === 'x label').map((a) => a.textangle), [90, 90, 90]);
});

test('Rotation Angle: the labels are turned by it, and Padding is the gap to the tick', () => {
    const fig = figure({ rotation: 'angle', angle: 30, padding: 20 });
    const x = labelsOf(fig, DEFAULT, 'x label');
    assert.ok(x.every((a) => a.textangle === 30));
    const level = labelsOf(figure({ padding: 20 }), DEFAULT, 'x label');
    assert.ok(level.every((a) => Math.abs(a.xshift) === 20), 'a level label is 20 px from its tick');
    assert.ok(labelsOf(figure(), DEFAULT, 'x label').every((a) => Math.abs(a.xshift) === 4), 'the default gap is 4 px');
});

test('Side Fixed with stored edges keeps them for a camera turned to the other side', () => {
    const edges = S3.labelEdges(DEFAULT, figure().labels3d.aspect);
    const other = cameraAt(135, 30);
    assert.notDeepEqual(S3.labelEdges(other, figure().labels3d.aspect), edges, 'the other side is another edge, with Side Auto');
    const fixed = figure({ side: 'fixed', edges });
    const auto = figure();
    const edgeOf = (fig, camera) => labelsOf(fig, camera, 'x label')[0].y;
    assert.equal(edgeOf(fixed, other), edgeOf(fixed, DEFAULT), 'Fixed keeps the x labels on their edge');
    assert.notEqual(edgeOf(auto, other), edgeOf(auto, DEFAULT));
});

test('a malformed labels3d is reported and dropped; a good one is kept, defaults left out', () => {
    const base = { version: 1, mode: 'bar', x: { source: { type: 'obs', key: 'a' } } };
    const bad = M.normalizeCountPlot({ ...base, labels3d: 'spin' });
    assert.equal(bad.config.labels3d, undefined);
    assert.ok(bad.problems.some((p) => /labels3d/.test(JSON.stringify(p))), JSON.stringify(bad.problems));
    const part = M.normalizeCountPlot({ ...base, labels3d: { rotation: 'spin', padding: 12 } });
    assert.deepEqual(part.config.labels3d, { padding: 12 }, 'the bad rotation is dropped, the good padding kept');
    assert.ok(part.problems.length >= 1);
    const good = M.normalizeCountPlot({ ...base, labels3d: { rotation: 'angle', angle: 120, padding: 4 } });
    assert.deepEqual(good.config.labels3d, { rotation: 'angle', angle: 90 });
    assert.deepEqual(M.normalizeCountPlot({ ...base, labels3d: {} }).config.labels3d, undefined);
});

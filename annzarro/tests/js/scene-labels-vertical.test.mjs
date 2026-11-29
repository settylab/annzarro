// Vertical 3D labels: centred on the tick, hung below it by the padding, at every camera. The Cell Count Plot draws its
// labels with this same function (cell-count/draw-3d.js re-exports it) and has no rotation option yet, so it is forced here.
import test from 'node:test';
import assert from 'node:assert/strict';
import { sceneLabels } from '../../../static/js/panels/cell-gene/draw.js';

const axis = (n, title) => ({ labels: Array.from({ length: n }, (_, i) => `L${i}`), positions: Array.from({ length: n }, (_, i) => i), extent: n, title, show: true });
const spec = (rotation) => ({ x: axis(5, 'X'), y: axis(4, 'Y'), aspect: { x: 1, y: 1, z: 0.6 }, z: -0.5, font: { size: 12 }, options: { rotation, padding: 6 } });
const cameras = [];
for (let a = 0; a < 360; a += 30) for (const h of [0.6, 1.5]) cameras.push({ eye: { x: 1.9 * Math.cos(a * Math.PI / 180), y: 1.9 * Math.sin(a * Math.PI / 180), z: h } });

test('a vertical label is centred on its tick and hangs a constant gap below it, at every camera', () => {
    for (const camera of cameras) {
        const labels = sceneLabels(spec('xvertical'), camera).filter((l) => l.name === 'x label');
        assert.ok(labels.length);
        for (const l of labels) {
            assert.equal(l.textangle, 90);
            assert.deepEqual([l.xanchor, l.yanchor, l.xshift, l.yshift], ['center', 'top', 0, -6], JSON.stringify(camera));
        }
    }
});

test('horizontal labels keep the side anchors', () => {
    const l = sceneLabels(spec('horizontal'), cameras[0]).find((x) => x.name === 'x label');
    assert.ok(['left', 'right'].includes(l.xanchor));
});

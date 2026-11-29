/**
 * The 3D scene geometry shared by the Cell Count Plot and the Cell-Gene Plot (utils/scene-3d.js; plot unification M1).
 *
 * Run:  node --test annzarro/tests/js/scene-3d.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const S3 = await import('../../../static/js/utils/scene-3d.js');
const CG = await import('../../../static/js/panels/cell-gene/sections.js');
const CM = await import('../../../static/js/utils/count-plot-model.js');

// ------------------------------------------------------------------ the camera cleaners

const P = (x = 1, y = 2, z = 3) => ({ x, y, z });
const CAMERA_INPUTS = {
    'eye only': { eye: P() },
    'eye, center, up': { eye: P(), center: P(0, 0, 0), up: P(0, 0, 1) },
    'missing center': { eye: P(), up: P(0, 0, 1) },
    'missing up': { eye: P(), center: P(0, 0, 0) },
    'missing eye': { center: P(0, 0, 0), up: P(0, 0, 1) },
    'eye as strings': { eye: { x: '1', y: '2', z: '3' } },
    'eye with NaN': { eye: P(NaN) },
    'eye with a missing z': { eye: { x: 1, y: 2 } },
    'center as strings': { eye: P(), center: { x: '0', y: '0', z: '0' } },
    'up with NaN': { eye: P(), up: P(0, NaN, 1) },
    'center null': { eye: P(), center: null },
    'extra keys': { eye: P(), fov: 40, projection: { type: 'orthographic' } },
    'extra keys on a point': { eye: { ...P(), w: 1 } },
    array: [1, 2, 3],
    string: 'camera',
    null: null,
    empty: {}
};
const cellGene = (camera) => CG.normalizeCellGene({ camera }).config.camera ?? null;
const count = (camera) => CM.normalizeCountPlot({ version: 1, mode: 'bar', x: { source: { type: 'obs', key: 'a' } }, camera }).config.camera ?? null;

test('the two stored-camera cleaners: where they differ, listed (so they stay two)', () => {
    const differ = Object.keys(CAMERA_INPUTS).filter((k) => JSON.stringify(cellGene(CAMERA_INPUTS[k])) !== JSON.stringify(count(CAMERA_INPUTS[k])));
    // A bad `center` or `up` drops that key in the Cell-Gene Plot's and the whole camera in the Count Plot's. Not one cleaner.
    assert.deepEqual(differ.sort(), ['center as strings', 'center null', 'up with NaN']);
    for (const k of Object.keys(CAMERA_INPUTS)) if (!differ.includes(k)) assert.deepEqual(cellGene(CAMERA_INPUTS[k]), count(CAMERA_INPUTS[k]), k);
});

// ------------------------------------------------------------------ the label options cleaner

test('cleanLabels3d is the Cell-Gene Plot\'s (moved): the stored options, defaults left out', () => {
    const problems = [];
    assert.deepEqual(S3.cleanLabels3d({ rotation: 'angle', angle: 120, padding: 4, justify: 'auto' }, problems), { rotation: 'angle', angle: 90 });
    assert.deepEqual(S3.cleanLabels3d({ side: 'fixed' }, problems), { side: 'fixed', edges: { x: 'min', y: 'max' } });
    assert.equal(S3.cleanLabels3d({}, problems), null);
    assert.equal(S3.cleanLabels3d('x', problems), null);
    assert.ok(problems.length >= 1);
});

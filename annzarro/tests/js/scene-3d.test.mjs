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

// ------------------------------------------------------------------ the away rule (anchorFor)

const { CASES, figureOf } = await import('./helpers/plot-figures.mjs');
const specOf = (id) => figureOf(CASES.find((c) => c.id === id)).labels3d;
const SPECS = { 'cell-count': specOf('cell-count-bar-3d-color'), 'cell-gene': specOf('cell-gene-dots-3d') };
const azimuths = Array.from({ length: 24 }, (_, k) => k * 15);
const cameraAt = (az, el, r = 2.5) => {
    const a = az * Math.PI / 180;
    const e = el * Math.PI / 180;
    return { eye: { x: r * Math.cos(e) * Math.cos(a), y: r * Math.cos(e) * Math.sin(a), z: r * Math.sin(e) }, center: { x: 0, y: 0, z: 0 }, up: { x: 0, y: 0, z: 1 } };
};
const GRID = [20, 45, 70, -30].flatMap((el) => azimuths.map((az) => cameraAt(az, el)));

test('anchorFor: Justify sets it; level text takes the screen side; a turned label starts or ends at its tick by the edge\'s outward side', () => {
    const o = { x: 0, y: 1 };                       // out of the box: down the screen
    assert.equal(S3.anchorFor({ angle: 45, outward: o, side: 'right', justify: 'left' }), 'left');
    assert.equal(S3.anchorFor({ angle: 45, outward: o, side: 'left', justify: 'center' }), 'center');
    assert.equal(S3.anchorFor({ angle: 0, outward: o, side: 'right' }), 'right');
    assert.equal(S3.anchorFor({ angle: 0, outward: o, side: 'left', justify: 'auto' }), 'left');
    // d = (cos, sin), y down: 45 degrees runs down and right, so with the scene above it (outward up) it ENDS at the tick
    assert.equal(S3.anchorFor({ angle: 45, outward: o, side: 'right' }), 'left');
    assert.equal(S3.anchorFor({ angle: 45, outward: { x: 0, y: -1 }, side: 'left' }), 'right');
    assert.equal(S3.anchorFor({ angle: -45, outward: o, side: 'left' }), 'right');
    assert.equal(S3.anchorFor({ angle: 90, outward: o, side: 'right' }), 'left');
    assert.equal(S3.anchorFor({ angle: -90, outward: o, side: 'left' }), 'right');
    assert.equal(S3.anchorFor({ angle: 90, outward: { x: 0, y: -2 }, side: 'left' }), 'right', 'a vertical label seen from below the floor: the other end');
});

test('anchorFor: the 0.17 boundary between text along the edge (the screen side) and text that leaves it', () => {
    const angle = 90;
    const at = (c) => ({ x: Math.sqrt(1 - c * c), y: c });       // |d . o| = c for d = (0, 1)
    assert.equal(S3.anchorFor({ angle, outward: at(0.16), side: 'right' }), 'right');
    assert.equal(S3.anchorFor({ angle, outward: at(-0.16), side: 'left' }), 'left');
    assert.equal(S3.anchorFor({ angle, outward: at(0.18), side: 'right' }), 'left');
    assert.equal(S3.anchorFor({ angle, outward: at(-0.18), side: 'left' }), 'right');
});

test('anchorFor gives what Across gave (the end that runs out of the box) on every camera of the grid, both panels', () => {
    let n = 0;
    for (const spec of Object.values(SPECS)) {
        for (const camera of GRID) {
            const labels = S3.sceneLabels({ ...spec, options: { ...(spec.options || {}), rotation: 'across' } }, camera).filter((a) => / label$/.test(a.name));
            for (const dim of ['x', 'y']) {
                const first = labels.find((a) => a.name === `${dim} label`);
                const sides = S3.labelEdges(camera, spec.aspect);
                const shape = S3.edgeOnScreen(dim, sides[dim], spec.aspect, camera);
                const t = first.textangle * Math.PI / 180;
                const old = Math.cos(t) * shape.outward.x + Math.sin(t) * shape.outward.y > 0 ? 'left' : 'right';
                assert.equal(S3.anchorFor({ angle: first.textangle, outward: shape.outward, side: 'left' }), old, `${dim} at eye ${JSON.stringify(camera.eye)}`);
                n++;
            }
        }
    }
    assert.ok(n > 300);
});

test('at 90 and -90, above the floor, anchorFor gives what baa1929d gave: start at the tick at +90, end there at -90', () => {
    let n = 0;
    for (const spec of Object.values(SPECS)) {
        for (const el of [20, 45, 70]) {
            for (const az of azimuths) {
                const camera = cameraAt(az, el);
                for (const [rotation, angle, want] of [['angle', 90, 'left'], ['angle', -90, 'right']]) {
                    const labels = S3.sceneLabels({ ...spec, options: { ...(spec.options || {}), rotation: angle } }, camera).filter((a) => a.name === 'x label' || a.name === 'y label');
                    for (const a of labels) { assert.equal(a.textangle, angle); n++; }
                    // the label's own anchor is the placement's (the box is centred on the tick); the rule's answer is what the text does
                    for (const dim of ['x', 'y']) {
                        const sides = S3.labelEdges(camera, spec.aspect);
                        const shape = S3.edgeOnScreen(dim, sides[dim], spec.aspect, camera);
                        if (Math.abs(Math.sin(angle * Math.PI / 180) * shape.outward.y) / Math.hypot(shape.outward.x, shape.outward.y) < 0.17) continue;
                        assert.equal(S3.anchorFor({ angle, outward: shape.outward, side: 'left' }), want, `${dim} ${angle} eye ${JSON.stringify(camera.eye)}`);
                    }
                }
            }
        }
    }
    assert.ok(n > 500);
});

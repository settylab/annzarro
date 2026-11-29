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

test('anchorFor: the 0.17 boundary between text along the edge and text that leaves it', () => {
    // |d . o| = c, for d = (cos, sin) of the angle and o a unit outward normal at that angle to d
    const outwardAt = (angle, c) => { const t = angle * Math.PI / 180; const k = Math.sqrt(1 - c * c); return { x: c * Math.cos(t) - k * Math.sin(t), y: c * Math.sin(t) + k * Math.cos(t) }; };
    // text that runs more across the screen than down it, along the edge: the screen side
    assert.equal(S3.anchorFor({ angle: 20, outward: outwardAt(20, 0.16), side: 'right' }), 'right');
    assert.equal(S3.anchorFor({ angle: 20, outward: outwardAt(20, -0.16), side: 'left' }), 'left');
    assert.equal(S3.anchorFor({ angle: 20, outward: outwardAt(20, 0.18), side: 'right' }), 'left');
    assert.equal(S3.anchorFor({ angle: 20, outward: outwardAt(20, -0.18), side: 'left' }), 'right');
    // text that runs more down the screen than across it, along the edge: it hangs down from its tick (w64's rule at 90 and -90)
    for (const [angle, hangs] of [[90, 'left'], [-90, 'right'], [60, 'left'], [-60, 'right']]) {
        assert.equal(S3.anchorFor({ angle, outward: outwardAt(angle, 0.16), side: angle > 0 ? 'right' : 'left' }), hangs, `${angle}`);
        assert.equal(S3.anchorFor({ angle, outward: outwardAt(angle, -0.16), side: angle > 0 ? 'right' : 'left' }), hangs, `${angle}`);
    }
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
                for (const [angle, want] of [[90, 'left'], [-90, 'right']]) {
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

// ------------------------------------------------------------------ the centre-line rule (placeLabel) and the titles

const ROTATIONS = ['horizontal', 'along', 'across', 'xvertical', -90, -60, -45, -30, 30, 45, 60, 90];
const hi = (a) => a.reduce((m, v) => (v > m ? v : m), -Infinity);
const lo = (a) => a.reduce((m, v) => (v < m ? v : m), Infinity);
const SCALE = 800;       // px per screen unit: a scene about 800 px across

/** Plotly's own semantics, written out apart from placeLabel: the anchor point of the turned box's bounding box is put at the
 *  tick plus the shifts (y up); the box is `width` by `height` px at `angle` degrees clockwise. Returns the box's centre
 *  (px from the tick, y down) and its text direction. */
function boxOf(a, width, height) {
    const t = (a.textangle || 0) * Math.PI / 180;
    const d = { x: Math.cos(t), y: Math.sin(t) };
    const hx = (width * Math.abs(d.x) + height * Math.abs(d.y)) / 2;
    const hy = (width * Math.abs(d.y) + height * Math.abs(d.x)) / 2;
    const ax = { left: -1, center: 0, right: 1 }[a.xanchor];
    const ay = { top: -1, middle: 0, bottom: 1 }[a.yanchor];
    const anchor = { x: a.xshift || 0, y: -(a.yshift || 0) };
    return { centre: { x: anchor.x - ax * hx, y: anchor.y - ay * hy }, d, n: { x: -d.y, y: d.x }, width, height };
}

const widthOf = (a) => String(a.text).replace(/&lt;/g, '<').length * S3.LABEL_EM_MAX * ((a.font && a.font.size) || 12);

test('placeLabel: a level label is today\'s; a vertical one is centred and hangs `pad` below its tick', () => {
    assert.deepEqual(S3.placeLabel({ xanchor: 'left', angle: 0, pad: 4, lineHeight: 15.6 }), { xanchor: 'left', yanchor: 'middle', xshift: 4, yshift: 0 });
    assert.deepEqual(S3.placeLabel({ xanchor: 'right', angle: 0, pad: 4, lineHeight: 15.6 }), { xanchor: 'right', yanchor: 'middle', xshift: -4, yshift: 0 });
    assert.deepEqual(S3.placeLabel({ xanchor: 'center', angle: 0, pad: 4, lineHeight: 15.6 }), { xanchor: 'center', yanchor: 'middle', xshift: 0, yshift: 0 });
    for (const [angle, xanchor] of [[90, 'left'], [-90, 'right']]) {
        // what 4e128fe4 gave at |angle| >= 80
        assert.deepEqual(S3.placeLabel({ xanchor, angle, pad: 6, lineHeight: 15.6 }), { xanchor: 'center', yanchor: 'top', xshift: 0, yshift: -6 }, `${angle}`);
    }
});

for (const [name, spec] of Object.entries(SPECS)) {
    test(`${name}: every label's centre line passes through its tick and its near end is the padding from it, at every camera`, () => {
        let n = 0;
        for (const rotation of ROTATIONS) {
            for (const padding of [4, 12]) {
                const options = { ...(spec.options || {}), rotation, padding };
                for (const camera of GRID) {
                    for (const a of S3.sceneLabels({ ...spec, options }, camera).filter((x) => / label$/.test(x.name) && /^[xy] /.test(x.name))) {
                        if (a.xanchor === 'center' && !a.textangle) continue;
                        const b = boxOf(a, widthOf(a), (spec.font.size || 12) * 1.3);
                        // the distance of the tick (the origin) from the centre line
                        const off = Math.abs(b.centre.x * b.d.y - b.centre.y * b.d.x);
                        assert.ok(off <= 1, `${name} ${rotation} ${a.name} ${JSON.stringify(camera.eye)}: ${off.toFixed(2)} px off the tick`);
                        const near = [-1, 1].map((i) => ({ x: b.centre.x + i * (b.width / 2) * b.d.x, y: b.centre.y + i * (b.width / 2) * b.d.y }))
                            .map((p) => Math.hypot(p.x, p.y)).reduce((m, v) => Math.min(m, v));
                        assert.ok(Math.abs(near - padding) <= 2, `${name} ${rotation} ${a.name} ${JSON.stringify(camera.eye)}: the near end is ${near.toFixed(2)} px, not ${padding}`);
                        n++;
                    }
                }
            }
        }
        assert.ok(n > 5000, `${n}`);
    });
}


// the screen as cell-gene/draw.js edgeOnScreen projects it (x right, y up), and the box's own coordinates
const vsub = (a, b) => ({ x: a.x - b.x, y: a.y - b.y, z: a.z - b.z });
const vunit = (a) => { const n = Math.hypot(a.x, a.y, a.z) || 1; return { x: a.x / n, y: a.y / n, z: a.z / n }; };
const vcross = (a, b) => ({ x: a.y * b.z - a.z * b.y, y: a.z * b.x - a.x * b.z, z: a.x * b.y - a.y * b.x });
const vdot = (a, b) => a.x * b.x + a.y * b.y + a.z * b.z;
function projectScreen(p, camera) {
    const flat = Math.hypot(camera.eye.x - camera.center.x, camera.eye.y - camera.center.y) < 1e-6;
    const forward = vunit(vsub(camera.center, camera.eye));
    const right = vunit(vcross(forward, flat ? { x: 0, y: 1, z: 0 } : camera.up));
    const up = vcross(right, forward);
    const v = vsub(p, camera.eye);
    const depth = vdot(v, forward) || 1e-9;
    return { x: vdot(v, right) / depth, y: vdot(v, up) / depth };
}
const tickInBox = (a, spec) => {
    const Ex = Math.max(spec.x.extent, 1);
    const Ey = Math.max(spec.y.extent, 1);
    return { x: ((a.x + 0.5) / Ex - 0.5) * spec.aspect.x, y: ((a.y + 0.5) / Ey - 0.5) * spec.aspect.y, z: -0.5 * spec.aspect.z };
};
/** The direction (px, y down) out of the box, square to the edge the axis's labels stand on, as the title is pushed. */
function titleDirection(dim, spec, camera) {
    const edge = S3.labelEdges(camera, spec.aspect)[dim];
    const shape = S3.edgeOnScreen(dim, edge, spec.aspect, camera);
    const e = shape.angle * Math.PI / 180;
    let u = { x: -Math.sin(e), y: Math.cos(e) };
    if (u.x * shape.outward.x + u.y * shape.outward.y < 0) u = { x: -u.x, y: -u.y };
    return u;
}
const projectPx = (p, camera) => { const q = projectScreen(p, camera); return { x: q.x * SCALE, y: -q.y * SCALE }; };

for (const [name, spec] of Object.entries(SPECS)) {
    for (const rotation of ['xvertical', 45]) {
        test(`${name}: with ${rotation} labels no axis title overlaps a label, and each title clears its axis's labels by the padding`, () => {
            const pad = 4;
            for (const camera of GRID) {
                const list = S3.sceneLabels({ ...spec, options: { ...(spec.options || {}), rotation, padding: pad } }, camera);
                const lineH = (spec.font.size || 12) * 1.3;
                const px = (a) => {
                    const p = tickInBox(a, spec);
                    const at = projectPx(p, camera);
                    return at;
                };
                const boxes = list.filter((a) => / label$/.test(a.name) && /^[xy] /.test(a.name)).map((a) => {
                    const at = px(a);
                    const b = boxOf(a, widthOf(a), lineH);
                    const hx = (b.width * Math.abs(b.d.x) + b.height * Math.abs(b.d.y)) / 2;
                    const hy = (b.width * Math.abs(b.d.y) + b.height * Math.abs(b.d.x)) / 2;
                    // the box as Plotly draws it: its bounding box
                    return { name: a.name, corners: [-1, 1].flatMap((i) => [-1, 1].map((j) => ({ x: b.centre.x + i * hx + at.x, y: b.centre.y + j * hy + at.y }))) };
                });
                for (const t of list.filter((a) => /^[xy] title$/.test(a.name))) {
                    const at = px(t);
                    const w = String(t.text).length * S3.CHAR_EM * ((t.font && t.font.size) || 13);
                    const tb = { x0: at.x + t.xshift - w / 2, x1: at.x + t.xshift + w / 2, y0: at.y - t.yshift - lineH / 2, y1: at.y - t.yshift + lineH / 2 };
                    const own = boxes.filter((b) => b.name[0] === t.name[0]);
                    // no overlap with any label of either axis: the separating test on the label's corners against the title's rectangle, by projection on the two axes of each
                    for (const b of boxes) {
                        const xs = b.corners.map((c) => c.x);
                        const ys = b.corners.map((c) => c.y);
                        const apartAxis = hi(xs) <= tb.x0 || lo(xs) >= tb.x1 || hi(ys) <= tb.y0 || lo(ys) >= tb.y1;
                        // the turned box's own two axes
                        const overlapsRect = (() => {
                            const rect = [{ x: tb.x0, y: tb.y0 }, { x: tb.x1, y: tb.y0 }, { x: tb.x1, y: tb.y1 }, { x: tb.x0, y: tb.y1 }];
                            const e = [{ x: b.corners[1].x - b.corners[0].x, y: b.corners[1].y - b.corners[0].y }, { x: b.corners[2].x - b.corners[0].x, y: b.corners[2].y - b.corners[0].y }];
                            return e.every((v) => {
                                const pr = (pts) => pts.map((p) => p.x * v.x + p.y * v.y);
                                const A = pr(b.corners);
                                const B = pr(rect);
                                return !(hi(A) <= lo(B) || hi(B) <= lo(A));
                            });
                        })();
                        assert.ok(apartAxis || !overlapsRect, `${name} ${rotation} ${t.name} overlaps a ${b.name} at ${JSON.stringify(camera.eye)}`);
                    }
                    // clearance along the title's outward normal from the farthest label corner of its axis: the padding (a level axis keeps
                    // its old, wider estimate: titles do not move at defaults)
                    if (!list.some((a) => a.name === `${t.name[0]} label` && a.textangle)) continue;
                    const u = titleDirection(t.name[0], spec, camera);
                    const far = hi(own.flatMap((b) => b.corners.map((c) => c.x * u.x + c.y * u.y)));
                    const tc = [{ x: tb.x0, y: tb.y0 }, { x: tb.x1, y: tb.y0 }, { x: tb.x1, y: tb.y1 }, { x: tb.x0, y: tb.y1 }];
                    const near = lo(tc.map((c) => c.x * u.x + c.y * u.y));
                    assert.ok(Math.abs(near - far - pad) <= 2, `${name} ${rotation} ${t.name} at ${JSON.stringify(camera.eye)}: clears its labels by ${(near - far).toFixed(1)} px, not ${pad}`);
                }
            }
        });
    }
}

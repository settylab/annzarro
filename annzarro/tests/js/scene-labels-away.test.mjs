/**
 * The away rule (plot unification; design 8.2): a scene label always extends away from the scene. Over a grid of cameras
 * (azimuth every 15 degrees; elevations 20, 45 and 70 above the floor and 30 below), both panels' label specs and every
 * rotation (horizontal, along, across, X vertical, angles -90, -60, -30, 30, 60, 90), each label is modelled as the box
 * Plotly draws (helpers/scene-boxes.mjs `boxOf`, the same model scene-3d.test.mjs holds the placement to: the bounding box is
 * anchored at the tick plus the shifts, the text runs along the box). With `o` the outward normal of the label's edge on
 * screen (`edgeOnScreen`) and `d` the direction of the text:
 *  - when the text leaves the edge (|d . o| >= 0.17, `anchorFor`'s boundary) the far end of the text must be farther out of the
 *    scene than the near end, measured along `o`;
 *  - when it runs along the edge (|d . o| < 0.17) neither end is away. The centre-line rule puts the text's middle line through
 *    its tick, so half of the box's thickness is on the scene's side of the axis line whatever the angle, and text within 10
 *    degrees of the edge may lean over its length: no corner of the box may be deeper in the scene than half the box's height
 *    plus 0.17 of its width plus 1 px.
 *
 * `KNOWN_INWARD` lists the cases that fail: [panel, axis, rotation, elevation, azimuths]. It only shrinks, and is checked
 * both ways: a case that fails and is not listed fails the test, and a listed case that passes fails it (remove the line).
 * `SCENE_3D_MODULE` runs it against another version of the module (it fails on the one before the centre-line rule).
 *
 * Run:  node --test annzarro/tests/js/scene-labels-away.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { CASES, figureOf } from './helpers/plot-figures.mjs';
import { S3, AZIMUTHS, cameraAt, boxOf, widthOf } from './helpers/scene-boxes.mjs';

/** |d . o| under which the text runs along the edge: the boundary of `anchorFor`. */
const ALONG_EDGE = 0.17;
/** Slack (px) on top of the box's half thickness and its lean. */
const INTRUSION_PX = 1;

/**
 * Whether a label extends away from the scene: null when it does, else why not.
 * @param {Object} a - a label annotation of `sceneLabels`
 * @param {{x: number, y: number}} outward - the edge's outward direction on screen (y down), any length
 */
export function awayProblem(a, outward) {
    const b = boxOf(a, widthOf(a), S3.boxHeight(a.font && a.font.size ? a.font.size : 12, a.font && a.font.family));
    const n = Math.hypot(outward.x, outward.y) || 1;
    const o = { x: outward.x / n, y: outward.y / n };
    const out = (p) => p.x * o.x + p.y * o.y;
    const ends = [-1, 1].map((i) => ({ x: b.centre.x + i * (b.width / 2) * b.d.x, y: b.centre.y + i * (b.width / 2) * b.d.y }));
    const [near, far] = Math.hypot(ends[0].x, ends[0].y) <= Math.hypot(ends[1].x, ends[1].y) ? ends : [ends[1], ends[0]];
    const along = Math.abs(b.d.x * o.x + b.d.y * o.y);
    if (along >= ALONG_EDGE) return out(far) >= out(near) - 1e-9 ? null : `the far end is ${(out(near) - out(far)).toFixed(1)} px nearer the scene than the near end`;
    // The box straddles the axis line: the centre-line rule puts the text's middle line through the tick, so half of the box's
    // thickness is on the scene's side, and text within 10 degrees of the edge may lean over its length. Anything deeper is a
    // label that stands in the scene.
    const corners = [-1, 1].flatMap((i) => [-1, 1].map((j) => ({ x: b.centre.x + i * (b.width / 2) * b.d.x + j * (b.height / 2) * b.n.x,
        y: b.centre.y + i * (b.width / 2) * b.d.y + j * (b.height / 2) * b.n.y })));
    const deepest = corners.reduce((m, c) => Math.min(m, out(c)), Infinity);
    const allowed = b.height / 2 + ALONG_EDGE * b.width + INTRUSION_PX;
    return deepest >= -allowed ? null : `along the edge, a corner is ${(-deepest).toFixed(1)} px inside the scene (at most ${allowed.toFixed(1)} px is the box's own half thickness and its lean)`;
}


// ------------------------------------------------------------------------------------------------ the grid

const ELEVATIONS = [20, 45, 70, -30];
const ROTATIONS = ['horizontal', 'along', 'across', 'xvertical', -90, -60, -30, 30, 60, 90];

/** The two panels' label specs: the Count Plot's bar plot with a Color by in 3D, the Cell-Gene Plot's dots in 3D. */
const PANELS = {
    'cell-count': () => figureOf(CASES.find((c) => c.id === 'cell-count-bar-3d-color')).labels3d,
    'cell-gene': () => figureOf(CASES.find((c) => c.id === 'cell-gene-dots-3d')).labels3d
};

/** Every failing case of the grid as `panel|axis|rotation|elevation|azimuth` keys, with why. */
export function inward() {
    const out = new Map();
    for (const [panel, make] of Object.entries(PANELS)) {
        const base = make();
        for (const rotation of ROTATIONS) {
            const spec = { ...base, options: { ...(base.options || {}), rotation } };
            for (const el of ELEVATIONS) {
                for (const az of AZIMUTHS) {
                    const camera = cameraAt(az, el);
                    const edges = S3.labelEdges(camera, spec.aspect);
                    const seen = new Set();
                    for (const a of S3.sceneLabels(spec, camera)) {
                        if (!/^[xy] label$/.test(a.name)) continue;
                        const dim = a.name[0];
                        if (seen.has(dim)) continue;       // one tick of an axis is as good as another: the box is the same everywhere along the edge
                        seen.add(dim);
                        const why = awayProblem(a, S3.edgeOnScreen(dim, edges[dim], spec.aspect, camera).outward);
                        if (why) out.set([panel, dim, rotation, el, az].join('|'), why);
                    }
                }
            }
        }
    }
    return out;
}

/** The listed cases: [panel, axis, rotation, elevation, [azimuths]]. */
const KNOWN_INWARD = [];

/** `PRINT_INWARD=1 node ...` prints what fails now as a KNOWN_INWARD literal (to check a list against, never to widen it). */
if (process.env.PRINT_INWARD === '1') {
    const by = new Map();
    for (const k of inward().keys()) {
        const [panel, axis, rotation, el, az] = k.split('|');
        const g = `${panel}|${axis}|${rotation}|${el}`;
        by.set(g, [...(by.get(g) || []), Number(az)]);
    }
    for (const [g, azs] of by) {
        const [panel, axis, rotation, el] = g.split('|');
        const rot = Number.isNaN(Number(rotation)) ? `'${rotation}'` : rotation;
        console.log(`    ['${panel}', '${axis}', ${rot}, ${el}, [${azs.sort((x, y) => x - y).join(', ')}]],`);
    }
}

const known = new Set(KNOWN_INWARD.flatMap(([panel, axis, rotation, el, azs]) => azs.map((az) => [panel, axis, rotation, el, az].join('|'))));

test('the grid is what the brief says: 24 azimuths, 4 elevations, 10 rotations, both panels, labels on both axes', () => {
    assert.equal(AZIMUTHS.length * ELEVATIONS.length * ROTATIONS.length * Object.keys(PANELS).length, 1920);
    for (const make of Object.values(PANELS)) {
        const names = new Set(S3.sceneLabels(make(), cameraAt(-45, 30)).map((a) => a.name));
        for (const n of ['x label', 'y label']) assert.ok(names.has(n), `${n}`);
    }
});

test('a label extends away from the scene (or, along its edge, stays out of it), but for the known cases', () => {
    const failing = inward();
    const fresh = [...failing.keys()].filter((k) => !known.has(k));
    const gone = [...known].filter((k) => !failing.has(k));
    assert.deepEqual(fresh.slice(0, 20).map((k) => `${k}: ${failing.get(k)}`), [], `${fresh.length} inward labels not in KNOWN_INWARD (panel|axis|rotation|elevation|azimuth)`);
    assert.deepEqual(gone.slice(0, 40), [], `${gone.length} listed in KNOWN_INWARD but away now (remove them)`);
});

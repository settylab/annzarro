/**
 * The away rule (plot unification M0, design 8.2): a scene label always extends away from the scene. For a grid of
 * cameras (azimuth every 15 degrees; elevations 20, 45 and 70 above the floor and 30 below), both panels' label specs
 * and every rotation (horizontal, along, across, X vertical, angles -90, -60, -30, 30, 60, 90), each label's tick is
 * projected to the screen as cell-gene/draw.js `edgeOnScreen` projects, and so is the far end of its text (from
 * `xanchor`, `textangle` and a nominal length); the far end must be farther out of the box than the tick, measured along
 * the outward normal of the label's edge on screen (see `labelAway`).
 *
 * `KNOWN_INWARD` lists the cases that fail on the base: [panel, axis, rotation, elevation, azimuths]. It only shrinks,
 * and is checked both ways: a case that fails and is not listed fails the test, and a listed case that passes fails it
 * (remove the line). Nothing is fixed here: M1's `anchorFor` closes them. After w64's baa1929d the vertical cases
 * above the floor are expected to pass.
 *
 * Run:  node --test annzarro/tests/js/scene-labels-away.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { CASES, figureOf } from './helpers/plot-figures.mjs';

const { sceneLabels } = await import('../../../static/js/panels/cell-gene/draw.js');

const minus = (a, b) => ({ x: a.x - b.x, y: a.y - b.y, z: a.z - b.z });
const unit = (a) => { const n = Math.hypot(a.x, a.y, a.z) || 1; return { x: a.x / n, y: a.y / n, z: a.z / n }; };
const cross = (a, b) => ({ x: a.y * b.z - a.z * b.y, y: a.z * b.x - a.x * b.z, z: a.x * b.y - a.y * b.x });
const dot = (a, b) => a.x * b.x + a.y * b.y + a.z * b.z;

/** Screen units per px: a scene of about 800 px shows the unit box at about this many screen units. */
export const PX = 1 / 800;
/** A character's width in em, for the nominal text length. */
export const CHAR_EM = 0.6;

/** The camera at `az` degrees (0 on the x axis, counter-clockwise from above) and `el` degrees above the floor, `radius` from the middle. */
export function cameraAt(az, el, radius = 2.5) {
    const a = az * Math.PI / 180;
    const e = el * Math.PI / 180;
    return { eye: { x: radius * Math.cos(e) * Math.cos(a), y: radius * Math.cos(e) * Math.sin(a), z: radius * Math.sin(e) },
        center: { x: 0, y: 0, z: 0 }, up: { x: 0, y: 0, z: 1 } };
}

/** A point of the box (each axis -aspect/2 to aspect/2) on screen: x right, y up, in the camera's units. */
export function project(p, camera) {
    const { eye } = camera;
    // straight above or below the middle the camera sets no screen right: the default camera's
    const flat = Math.hypot(eye.x - camera.center.x, eye.y - camera.center.y) < 1e-6;
    const up = flat ? { x: 0, y: 1, z: 0 } : camera.up;
    const forward = unit(minus(camera.center, eye));
    const right = unit(cross(forward, up));
    const upScreen = cross(right, forward);
    const v = minus(p, eye);
    const depth = dot(v, forward) || 1e-9;
    return { x: dot(v, right) / depth, y: dot(v, upScreen) / depth };
}

/** A label's tick in the box: data coordinates (the annotation's x, y, z) to the box's own. */
export function tickInBox(a, spec) {
    const Ex = Math.max(spec.x.extent, 1);
    const Ey = Math.max(spec.y.extent, 1);
    const zRange = spec.zRange || [0, 1];
    const z = a.name === 'z label' || a.name === 'z title' ? (a.z - zRange[0]) / ((zRange[1] - zRange[0]) || 1) - 0.5 : -0.5;
    return { x: ((a.x + 0.5) / Ex - 0.5) * spec.aspect.x, y: ((a.y + 0.5) / Ey - 0.5) * spec.aspect.y, z: z * spec.aspect.z };
}

/**
 * For a label: its tick and the far end of its text on screen, and whether the far end lies farther out from the box than
 * the tick. "Out" is the outward normal of the label's own edge on screen (from the middle of the opposite edge through the
 * middle of this one, as cell-gene/draw.js `edgeOnScreen` takes it): the rule of design 8.2 is that the text's direction
 * has a non-negative component along it, so the far end is never nearer the box than its tick. (A plain distance from
 * the box's centre point is not the rule: a tick near the middle of a front edge, with level text running across the
 * centre line, is rightly "away" from the edge and nearer the centre point.)
 * The text starts at the tick (`xanchor` left), ends at it (right); its direction is `textangle` (degrees, clockwise); its
 * length is the character count times CHAR_EM of the font size. `xshift` and `yshift` (px, y up) move the tick. Plotly's
 * yanchor only chooses the corner of a turned label's box that sits at the tick, which `anchored` sets so that the text's
 * start or end is there; the model places that start or end at the tick.
 * @returns {{tick: {x: number, y: number}, far: {x: number, y: number}, outward: {x: number, y: number}, tickOut: number,
 *   farOut: number, away: boolean}|null} null for a centred label (neither end is the far one)
 */
export function labelAway(a, spec, camera) {
    if (a.xanchor === 'center') return null;
    const dim = a.name[0];
    const base = tickInBox(a, spec);
    // the edge the label stands on: its middle and the opposite edge's middle, in the box
    const edgeMiddle = dim === 'x' ? { x: 0, y: base.y, z: base.z } : { x: base.x, y: 0, z: base.z };
    const oppositeMiddle = dim === 'x' ? { x: 0, y: -base.y, z: base.z } : { x: -base.x, y: 0, z: base.z };
    const e = project(edgeMiddle, camera);
    const o0 = project(oppositeMiddle, camera);
    const n = Math.hypot(e.x - o0.x, e.y - o0.y) || 1;
    const outward = { x: (e.x - o0.x) / n, y: (e.y - o0.y) / n };
    const at = project(base, camera);
    const tick = { x: at.x + (a.xshift || 0) * PX, y: at.y + (a.yshift || 0) * PX };
    const length = String(a.text).replace(/<[^>]*>/g, '').length * CHAR_EM * ((a.font && a.font.size) || 12) * PX;
    const t = (a.textangle || 0) * Math.PI / 180;
    const sign = a.xanchor === 'right' ? -1 : 1;
    const far = { x: tick.x + sign * length * Math.cos(t), y: tick.y - sign * length * Math.sin(t) };
    const out = (p) => (p.x - e.x) * outward.x + (p.y - e.y) * outward.y;
    return { tick, far, outward, tickOut: out(tick), farOut: out(far), away: out(far) >= out(tick) - 1e-9 };
}

// ------------------------------------------------------------------------------------------------ the grid

const AZIMUTHS = Array.from({ length: 24 }, (_, k) => k * 15);
const ELEVATIONS = [20, 45, 70, -30];
const ROTATIONS = ['horizontal', 'along', 'across', 'xvertical', -90, -60, -30, 30, 60, 90];

/** The two panels' label specs: the Count Plot's bar plot with a Color by in 3D, the Cell-Gene Plot's dots in 3D. */
const PANELS = {
    'cell-count': () => figureOf(CASES.find((c) => c.id === 'cell-count-bar-3d-color')).labels3d,
    'cell-gene': () => figureOf(CASES.find((c) => c.id === 'cell-gene-dots-3d')).labels3d
};

const axisOf = (a) => a.name.split(' ')[0];

/** Every failing case of the grid as `panel|axis|rotation|elevation|azimuth` keys. */
function inward() {
    const out = new Set();
    for (const [panel, make] of Object.entries(PANELS)) {
        const base = make();
        for (const rotation of ROTATIONS) {
            const spec = { ...base, options: { ...(base.options || {}), rotation } };
            for (const el of ELEVATIONS) {
                for (const az of AZIMUTHS) {
                    const camera = cameraAt(az, el);
                    for (const a of sceneLabels(spec, camera)) {
                        if (!/ label$/.test(a.name)) continue;
                        const r = labelAway(a, spec, camera);
                        if (r && !r.away) out.add([panel, axisOf(a), rotation, el, az].join('|'));
                    }
                }
            }
        }
    }
    return out;
}

/** The listed cases: [panel, axis, rotation, elevation, [azimuths]]. */
const KNOWN_INWARD = [
    ['cell-count', 'y', 'along', 70, [60, 75, 105, 120, 240, 255, 285, 300]],
    ['cell-count', 'x', 'along', -30, [0, 180]],
    ['cell-count', 'y', 'across', -30, [0, 15, 165, 180, 195, 345]],
    ['cell-count', 'x', 'across', -30, [75, 90, 105, 255, 270, 285]],
    ['cell-count', 'x', 'xvertical', -30, [15, 30, 45, 60, 75, 90, 105, 120, 135, 150, 165, 195, 210, 225, 240, 255, 270, 285, 300, 315, 330, 345]],
    ['cell-count', 'y', -90, -30, [0, 15, 30, 45, 60, 75, 105, 120, 135, 150, 165, 180, 195, 210, 225, 240, 255, 285, 300, 315, 330, 345]],
    ['cell-count', 'x', -90, -30, [15, 30, 45, 60, 75, 90, 105, 120, 135, 150, 165, 195, 210, 225, 240, 255, 270, 285, 300, 315, 330, 345]],
    ['cell-count', 'x', -60, 20, [60, 75, 90, 240, 255, 270]],
    ['cell-count', 'y', -60, 20, [150, 165, 180, 330, 345]],
    ['cell-count', 'x', -60, 45, [45, 60, 75, 90, 225, 240, 255, 270]],
    ['cell-count', 'y', -60, 45, [135, 150, 165, 180, 315, 330, 345]],
    ['cell-count', 'x', -60, 70, [45, 60, 75, 90, 225, 240, 255, 270]],
    ['cell-count', 'y', -60, 70, [135, 150, 165, 180, 315, 330, 345]],
    ['cell-count', 'y', -60, -30, [0, 15, 30, 195, 210]],
    ['cell-count', 'x', -60, -30, [105, 120, 285, 300]],
    ['cell-count', 'x', -30, 20, [90, 270]],
    ['cell-count', 'y', -30, 20, [180]],
    ['cell-count', 'x', -30, 45, [75, 90, 255, 270]],
    ['cell-count', 'y', -30, 45, [165, 180, 345]],
    ['cell-count', 'x', -30, 70, [75, 90, 255, 270]],
    ['cell-count', 'y', -30, 70, [165, 180, 345]],
    ['cell-count', 'y', -30, -30, [0]],
    ['cell-count', 'y', 30, 20, [0]],
    ['cell-count', 'y', 30, 45, [0, 15, 195]],
    ['cell-count', 'x', 30, 45, [105, 285]],
    ['cell-count', 'y', 30, 70, [0, 15, 195]],
    ['cell-count', 'x', 30, 70, [105, 285]],
    ['cell-count', 'x', 30, -30, [90, 270]],
    ['cell-count', 'y', 30, -30, [180]],
    ['cell-count', 'y', 60, 20, [0, 15, 30, 195, 210]],
    ['cell-count', 'x', 60, 20, [105, 120, 285, 300]],
    ['cell-count', 'y', 60, 45, [0, 15, 30, 45, 195, 210, 225]],
    ['cell-count', 'x', 60, 45, [105, 120, 135, 285, 300, 315]],
    ['cell-count', 'y', 60, 70, [0, 15, 30, 45, 195, 210, 225]],
    ['cell-count', 'x', 60, 70, [105, 120, 135, 285, 300, 315]],
    ['cell-count', 'x', 60, -30, [60, 75, 90, 240, 255, 270]],
    ['cell-count', 'y', 60, -30, [150, 165, 180, 330, 345]],
    ['cell-count', 'y', 90, -30, [0, 15, 30, 45, 60, 75, 105, 120, 135, 150, 165, 180, 195, 210, 225, 240, 255, 285, 300, 315, 330, 345]],
    ['cell-count', 'x', 90, -30, [15, 30, 45, 60, 75, 90, 105, 120, 135, 150, 165, 195, 210, 225, 240, 255, 270, 285, 300, 315, 330, 345]],
    ['cell-gene', 'x', 'along', 70, [15, 165, 195, 345]],
    ['cell-gene', 'y', 'along', 70, [60, 75, 105, 120, 240, 255, 285, 300]],
    ['cell-gene', 'y', 'across', -30, [0, 15, 165, 180, 195, 345]],
    ['cell-gene', 'x', 'across', -30, [75, 90, 105, 255, 270, 285]],
    ['cell-gene', 'x', 'xvertical', -30, [15, 30, 45, 60, 75, 90, 105, 120, 135, 150, 165, 195, 210, 225, 240, 255, 270, 285, 300, 315, 330, 345]],
    ['cell-gene', 'y', -90, -30, [0, 15, 30, 45, 60, 75, 105, 120, 135, 150, 165, 180, 195, 210, 225, 240, 255, 285, 300, 315, 330, 345]],
    ['cell-gene', 'x', -90, -30, [15, 30, 45, 60, 75, 90, 105, 120, 135, 150, 165, 195, 210, 225, 240, 255, 270, 285, 300, 315, 330, 345]],
    ['cell-gene', 'x', -60, 20, [60, 75, 90, 240, 255, 270]],
    ['cell-gene', 'y', -60, 20, [150, 165, 180, 330, 345]],
    ['cell-gene', 'x', -60, 45, [45, 60, 75, 90, 225, 240, 255, 270]],
    ['cell-gene', 'y', -60, 45, [135, 150, 165, 180, 315, 330, 345]],
    ['cell-gene', 'x', -60, 70, [45, 60, 75, 90, 225, 240, 255, 270]],
    ['cell-gene', 'y', -60, 70, [135, 150, 165, 180, 315, 330, 345]],
    ['cell-gene', 'y', -60, -30, [0, 15, 30, 195, 210]],
    ['cell-gene', 'x', -60, -30, [105, 120, 285, 300]],
    ['cell-gene', 'x', -30, 20, [90, 270]],
    ['cell-gene', 'y', -30, 20, [180]],
    ['cell-gene', 'x', -30, 45, [75, 90, 255, 270]],
    ['cell-gene', 'y', -30, 45, [165, 180, 345]],
    ['cell-gene', 'x', -30, 70, [75, 90, 255, 270]],
    ['cell-gene', 'y', -30, 70, [165, 180, 345]],
    ['cell-gene', 'y', -30, -30, [0]],
    ['cell-gene', 'y', 30, 20, [0]],
    ['cell-gene', 'y', 30, 45, [0, 15, 195]],
    ['cell-gene', 'x', 30, 45, [105, 285]],
    ['cell-gene', 'y', 30, 70, [0, 15, 195]],
    ['cell-gene', 'x', 30, 70, [105, 285]],
    ['cell-gene', 'x', 30, -30, [90, 270]],
    ['cell-gene', 'y', 30, -30, [180]],
    ['cell-gene', 'y', 60, 20, [0, 15, 30, 195, 210]],
    ['cell-gene', 'x', 60, 20, [105, 120, 285, 300]],
    ['cell-gene', 'y', 60, 45, [0, 15, 30, 45, 195, 210, 225]],
    ['cell-gene', 'x', 60, 45, [105, 120, 135, 285, 300, 315]],
    ['cell-gene', 'y', 60, 70, [0, 15, 30, 45, 195, 210, 225]],
    ['cell-gene', 'x', 60, 70, [105, 120, 135, 285, 300, 315]],
    ['cell-gene', 'x', 60, -30, [60, 75, 90, 240, 255, 270]],
    ['cell-gene', 'y', 60, -30, [150, 165, 180, 330, 345]],
    ['cell-gene', 'y', 90, -30, [0, 15, 30, 45, 60, 75, 105, 120, 135, 150, 165, 180, 195, 210, 225, 240, 255, 285, 300, 315, 330, 345]],
    ['cell-gene', 'x', 90, -30, [15, 30, 45, 60, 75, 90, 105, 120, 135, 150, 165, 195, 210, 225, 240, 255, 270, 285, 300, 315, 330, 345]]
];

/** `PRINT_INWARD=1 node --test ...` prints what fails now as a KNOWN_INWARD literal (to check a list against, never to widen it). */
if (process.env.PRINT_INWARD === '1') {
    const by = new Map();
    for (const k of inward()) {
        const [panel, axis, rotation, el, az] = k.split('|');
        const g = `${panel}|${axis}|${rotation}|${el}`;
        by.set(g, [...(by.get(g) || []), Number(az)]);
    }
    for (const [g, azs] of by) {
        const [panel, axis, rotation, el] = g.split('|');
        const rot = Number.isNaN(Number(rotation)) ? `'${rotation}'` : rotation;
        console.log(`    ['${panel}', '${axis}', ${rot}, ${el}, [${azs.sort((a, b) => a - b).join(', ')}]],`);
    }
}

const known = new Set(KNOWN_INWARD.flatMap(([panel, axis, rotation, el, azs]) => azs.map((az) => [panel, axis, rotation, el, az].join('|'))));

test('the grid is what the brief says: 24 azimuths, 4 elevations, 10 rotations, both panels, three kinds of labels', () => {
    assert.equal(AZIMUTHS.length * ELEVATIONS.length * ROTATIONS.length * Object.keys(PANELS).length, 1920 * 1);
    for (const make of Object.values(PANELS)) {
        const spec = make();
        const names = new Set(sceneLabels(spec, cameraAt(-45, 30)).map((a) => a.name));
        for (const n of ['x label', 'y label']) assert.ok(names.has(n), `${n}`);
    }
});

test('a label extends away from the scene: its far end is farther from the box\'s middle than its tick, but for the known cases', () => {
    const failing = inward();
    const fresh = [...failing].filter((k) => !known.has(k));
    const gone = [...known].filter((k) => !failing.has(k));
    assert.deepEqual(fresh.slice(0, 40), [], `${fresh.length} inward labels not in KNOWN_INWARD (panel|axis|rotation|elevation|azimuth)`);
    assert.deepEqual(gone.slice(0, 40), [], `${gone.length} listed in KNOWN_INWARD but away now (remove them)`);
});

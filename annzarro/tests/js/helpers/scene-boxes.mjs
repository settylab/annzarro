/**
 * The exact model of a 3D label's box, shared by the Node tests of the scene (scene-3d.test.mjs, scene-labels-away.test.mjs).
 * Plotly's own anchoring semantics, written out apart from `placeLabel`: the anchor point of the turned box's bounding box is
 * put at the tick plus the shifts; the box is `width` by `height` px at `angle` degrees clockwise. Everything is in px from the
 * tick, y down, unless said.
 *
 * `SCENE_3D_MODULE` (an absolute URL of a module with the same exports) points the tests at another version of
 * scene-3d.js: that is how a rewritten guard is shown to fail on the code it was written against.
 */
export const S3 = await import(process.env.SCENE_3D_MODULE || new URL('../../../../static/js/utils/scene-3d.js', import.meta.url).href);

export const AZIMUTHS = Array.from({ length: 24 }, (_, k) => k * 15);
export const cameraAt = (az, el, r = 2.5) => {
    const a = az * Math.PI / 180;
    const e = el * Math.PI / 180;
    return { eye: { x: r * Math.cos(e) * Math.cos(a), y: r * Math.cos(e) * Math.sin(a), z: r * Math.sin(e) }, center: { x: 0, y: 0, z: 0 }, up: { x: 0, y: 0, z: 1 } };
};

/** Plotly's own semantics, written out apart from placeLabel: the anchor point of the turned box's bounding box is put at the
 *  tick plus the shifts (y up); the box is `width` by `height` px at `angle` degrees clockwise. Returns the box's centre
 *  (px from the tick, y down) and its text direction. */
export function boxOf(a, width, height) {
    const t = (a.textangle || 0) * Math.PI / 180;
    const d = { x: Math.cos(t), y: Math.sin(t) };
    const hx = (width * Math.abs(d.x) + height * Math.abs(d.y)) / 2;
    const hy = (width * Math.abs(d.y) + height * Math.abs(d.x)) / 2;
    const ax = { left: -1, center: 0, right: 1 }[a.xanchor];
    const ay = { top: -1, middle: 0, bottom: 1 }[a.yanchor];
    const anchor = { x: a.xshift || 0, y: -(a.yshift || 0) };
    return { centre: { x: anchor.x - ax * hx, y: anchor.y - ay * hy }, d, n: { x: -d.y, y: d.x }, width, height };
}

export const widthOf = (a) => String(a.text).replace(/&lt;/g, '<').length * S3.LABEL_EM_MAX * ((a.font && a.font.size) || 12);


// the screen as cell-gene/draw.js edgeOnScreen projects it (x right, y up), and the box's own coordinates
const vsub = (a, b) => ({ x: a.x - b.x, y: a.y - b.y, z: a.z - b.z });
const vunit = (a) => { const n = Math.hypot(a.x, a.y, a.z) || 1; return { x: a.x / n, y: a.y / n, z: a.z / n }; };
const vcross = (a, b) => ({ x: a.y * b.z - a.z * b.y, y: a.z * b.x - a.x * b.z, z: a.x * b.y - a.y * b.x });
const vdot = (a, b) => a.x * b.x + a.y * b.y + a.z * b.z;
export function projectScreen(p, camera) {
    const flat = Math.hypot(camera.eye.x - camera.center.x, camera.eye.y - camera.center.y) < 1e-6;
    const forward = vunit(vsub(camera.center, camera.eye));
    const right = vunit(vcross(forward, flat ? { x: 0, y: 1, z: 0 } : camera.up));
    const up = vcross(right, forward);
    const v = vsub(p, camera.eye);
    const depth = vdot(v, forward) || 1e-9;
    return { x: vdot(v, right) / depth, y: vdot(v, up) / depth };
}
export const tickInBox = (a, spec) => {
    const Ex = Math.max(spec.x.extent, 1);
    const Ey = Math.max(spec.y.extent, 1);
    return { x: ((a.x + 0.5) / Ex - 0.5) * spec.aspect.x, y: ((a.y + 0.5) / Ey - 0.5) * spec.aspect.y, z: -0.5 * spec.aspect.z };
};

export const hi = (a) => a.reduce((m, v) => (v > m ? v : m), -Infinity);
export const lo = (a) => a.reduce((m, v) => (v < m ? v : m), Infinity);

/**
 * The area the data box of a 3D scene covers (design-091-auto-opacity.md 2a, "3D").
 *
 * The scene keeps the plot rectangle and draws the data box inside it; with `aspectmode: 'data'` a flat box leaves more of it
 * empty. The share is the area of the box as a new plot's camera projects it (its 8 corners, a perspective view from that
 * camera's eye towards the middle, z up), clipped to the rectangle; the area is the rectangle times min(1, share / the share of
 * a cube), so a cube-shaped embedding is exactly the rectangle and a flat one a smaller area. Pure arithmetic; the camera
 * the user turns to is not followed (the style is not recomputed while it moves).
 */

import { CLOUD_CAMERA } from './scene-3d.js';

// a new plot's camera, looking at the middle of the box, whose sides are the scene's aspect ratio
const EYE = [CLOUD_CAMERA.eye.x, CLOUD_CAMERA.eye.y, CLOUD_CAMERA.eye.z];
// gl-plot3d's vertical field of view (radians)
const FOVY = Math.PI / 4;

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const unit = (a) => { const l = Math.hypot(a[0], a[1], a[2]); return [a[0] / l, a[1] / l, a[2] / l]; };

// Sutherland-Hodgman: the polygon clipped to the rectangle [0, w] x [0, h]
function clip(poly, w, h) {
  const edges = [[(p) => p[0] >= 0, (a, b) => { const t = (0 - a[0]) / (b[0] - a[0]); return [0, a[1] + t * (b[1] - a[1])]; }],
    [(p) => p[0] <= w, (a, b) => { const t = (w - a[0]) / (b[0] - a[0]); return [w, a[1] + t * (b[1] - a[1])]; }],
    [(p) => p[1] >= 0, (a, b) => { const t = (0 - a[1]) / (b[1] - a[1]); return [a[0] + t * (b[0] - a[0]), 0]; }],
    [(p) => p[1] <= h, (a, b) => { const t = (h - a[1]) / (b[1] - a[1]); return [a[0] + t * (b[0] - a[0]), h]; }]];
  let out = poly;
  for (const [inside, cut] of edges) {
    const input = out;
    out = [];
    for (let i = 0; i < input.length; i++) {
      const a = input[i], b = input[(i + 1) % input.length];
      if (inside(b)) { if (!inside(a)) out.push(cut(a, b)); out.push(b); } else if (inside(a)) out.push(cut(a, b));
    }
    if (!out.length) break;
  }
  return out;
}

const area = (poly) => {
  let s = 0;
  for (let i = 0; i < poly.length; i++) { const a = poly[i], b = poly[(i + 1) % poly.length]; s += a[0] * b[1] - b[0] * a[1]; }
  return Math.abs(s) / 2;
};

// the convex hull (monotone chain)
function hull(points) {
  const p = points.slice().sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const turn = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const build = (list) => { const h = []; for (const q of list) { while (h.length >= 2 && turn(h[h.length - 2], h[h.length - 1], q) <= 0) h.pop(); h.push(q); } h.pop(); return h; };
  return build(p).concat(build(p.reverse()));
}

/**
 * The area of the box with sides `ratio` ({x, y, z}), as a new plot's camera projects it to a `w` x `h` px viewport, clipped to it.
 * @returns {number} px^2, 0 when the box cannot be projected
 */
// export-unused-ok: held by the Node tests
export function projectedBoxArea(ratio, w, h) {
  const half = [ratio.x / 2, ratio.y / 2, ratio.z / 2];
  const f = unit(sub([0, 0, 0], EYE));
  const r = unit(cross(f, [0, 0, 1]));
  const u = cross(r, f);
  const focal = 1 / Math.tan(FOVY / 2);
  const pts = [];
  for (const sx of [-1, 1]) for (const sy of [-1, 1]) for (const sz of [-1, 1]) {
    const v = sub([sx * half[0], sy * half[1], sz * half[2]], EYE);
    const depth = dot(v, f);
    if (!(depth > 1e-6)) return 0;           // a corner behind the eye: not a view we can take
    const x = focal * dot(v, r) / depth / (w / h), y = focal * dot(v, u) / depth;
    pts.push([(x * 0.5 + 0.5) * w, (y * 0.5 + 0.5) * h]);
  }
  return area(clip(hull(pts), w, h));
}

/**
 * The area the data box of a 3D scene covers: the plot rectangle times min(1, share / the share of a cube), the share being the box's
 * projected area over the rectangle. The rectangle itself if the aspect ratio cannot be read.
 * @param {number} w - plot area width, CSS px
 * @param {number} h
 * @param {?{x: number, y: number, z: number}} ratio - the scene's aspect ratio
 * @returns {number}
 */
export function coveredArea3D(w, h, ratio) {
  const rect = w * h;
  if (!ratio || !(ratio.x > 0) || !(ratio.y > 0) || !(ratio.z > 0) || !(rect > 0)) return rect;
  const box = projectedBoxArea(ratio, w, h);
  const cube = projectedBoxArea({ x: 1, y: 1, z: 1 }, w, h);
  if (!(box > 0) || !(cube > 0)) return rect;
  const share = box / cube;
  return share >= 1 - 1e-9 ? rect : rect * share;
}

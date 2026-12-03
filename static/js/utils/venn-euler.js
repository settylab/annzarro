/**
 * The area-proportional (Euler) layout of a Venn of one to three sets: circles whose areas follow the sets' sizes and
 * whose regions follow the counts (the Count Plot's Venn with Area reflects counts on). venn-area-082.md.
 *
 * Pure, with no import: draw-sets.js reads it, and that module is drawn in a page with no server.
 *
 * One set is a circle. Two sets are exact: the distance of the centres is solved numerically (bisection) so the lens has
 * the area of the intersection; disjoint sets get a visible gap, a subset lies inside its superset. Three sets are fitted
 * the way eulerr does (Larsson and Gustafsson 2018; the method, written here, no code taken): every parameter of three
 * circles moves, the loss is on the EXCLUSIVE regions' shares plus a term that keeps a small region from being drawn several
 * times its share, from several fixed starts, with the topology as a wall (a region without cells must not exist, a region
 * with cells should). No randomness: the same counts give the same picture, in a canonical position (A left, B right, C
 * below). Every area comes from one arrangement of the circles' arcs, so what is reported is what is drawn.
 *
 * The result states how far the drawing is from the counts: `diagError` (the largest difference, over the regions, between a
 * region's share of the drawn area and of the counted cells), `stress` (venneuler's), and per region whether it is off.
 */

const EPS = 1e-9;
const clamp1 = (v) => Math.max(-1, Math.min(1, v));
const minOf = (a) => a.reduce((m, v) => (v < m ? v : m), Infinity);
const maxOf = (a) => a.reduce((m, v) => (v > m ? v : m), -Infinity);

/** The area of the overlap of two circles of radii `r1`, `r2` whose centres are `d` apart. */
// export-unused-ok: the layout's tests hold the exact areas against a count of points
export function lensArea(r1, r2, d) {
    if (r1 <= 0 || r2 <= 0 || d >= r1 + r2) return 0;
    if (d <= Math.abs(r1 - r2)) return Math.PI * Math.min(r1, r2) ** 2;
    const a1 = Math.acos(clamp1((d * d + r1 * r1 - r2 * r2) / (2 * d * r1)));
    const a2 = Math.acos(clamp1((d * d + r2 * r2 - r1 * r1) / (2 * d * r2)));
    return r1 * r1 * (a1 - Math.sin(2 * a1) / 2) + r2 * r2 * (a2 - Math.sin(2 * a2) / 2);
}

/**
 * The distance of two centres at which circles of radii `r1`, `r2` overlap in `area` (the area falls as they part), by
 * bisection to machine precision. An area of at least the smaller circle's is contained (the distance of the radii's
 * difference); an area of 0 or less just touches.
 */
// export-unused-ok: the layout's tests hold the exact areas against a count of points
export function lensDistance(r1, r2, area) {
    let lo = Math.abs(r1 - r2), hi = r1 + r2;
    if (area >= Math.PI * Math.min(r1, r2) ** 2) return lo;
    if (area <= 0) return hi;
    for (let i = 0; i < 200; i++) {
        const mid = (lo + hi) / 2;
        if (lensArea(r1, r2, mid) > area) lo = mid; else hi = mid;
    }
    return (lo + hi) / 2;
}

/** The points where two circles cross (none, or two; a touch counts as none). */
function crossings(a, b) {
    const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy);
    if (d < EPS || d >= a.r + b.r || d <= Math.abs(a.r - b.r)) return [];
    const along = (d * d + a.r * a.r - b.r * b.r) / (2 * d);
    const off = Math.sqrt(Math.max(0, a.r * a.r - along * along));
    const mx = a.x + (dx * along) / d, my = a.y + (dy * along) / d;
    return [{ x: mx + (dy * off) / d, y: my - (dx * off) / d }, { x: mx - (dy * off) / d, y: my + (dx * off) / d }];
}

/** The area inside every one of `circles` (`{x, y, r}`), exact: a polygon of the crossings plus an arc segment on each side. */
// export-unused-ok: the layout's tests hold the exact areas against a count of points
export function intersectionArea(circles) {
    if (circles.length === 0 || circles.some((c) => !(c.r > 0))) return 0;
    if (circles.length === 1) return Math.PI * circles[0].r ** 2;
    if (circles.length === 2) return lensArea(circles[0].r, circles[1].r, Math.hypot(circles[1].x - circles[0].x, circles[1].y - circles[0].y));
    const points = [];
    for (let i = 0; i < circles.length; i++) {
        for (let j = i + 1; j < circles.length; j++) {
            for (const p of crossings(circles[i], circles[j])) {
                if (!circles.every((c) => Math.hypot(p.x - c.x, p.y - c.y) <= c.r + 1e-7)) continue;
                const same = points.find((q) => Math.hypot(q.x - p.x, q.y - p.y) < 1e-7);
                if (same) { same.on.add(i); same.on.add(j); } else points.push({ x: p.x, y: p.y, on: new Set([i, j]) });
            }
        }
    }
    if (points.length === 0) {
        // no crossing inside all: the smallest circle is inside every other one, or the overlap is empty
        const small = circles.reduce((a, c) => (c.r < a.r ? c : a));
        const inside = circles.every((c) => Math.hypot(small.x - c.x, small.y - c.y) + small.r <= c.r + 1e-9);
        return inside ? Math.PI * small.r ** 2 : 0;
    }
    if (points.length === 1) return 0;
    const cx = points.reduce((a, p) => a + p.x, 0) / points.length, cy = points.reduce((a, p) => a + p.y, 0) / points.length;
    points.sort((p, q) => Math.atan2(p.y - cy, p.x - cx) - Math.atan2(q.y - cy, q.x - cx));
    if (points.length === 2) {
        // two corners: the lens of the two circles through both
        const both = [...points[0].on].filter((i) => points[1].on.has(i));
        if (both.length < 2) return 0;
        const [a, b] = [circles[both[0]], circles[both[1]]];
        return lensArea(a.r, b.r, Math.hypot(b.x - a.x, b.y - a.y));
    }
    let area = 0;
    const n = points.length;
    for (let i = 0; i < n; i++) {
        const p = points[i], q = points[(i + 1) % n];
        area += (p.x * q.y - q.x * p.y) / 2;
        const shared = [...p.on].find((c) => q.on.has(c));
        if (shared === undefined) continue;
        const c = circles[shared];
        const chord = Math.hypot(q.x - p.x, q.y - p.y);
        const theta = 2 * Math.asin(Math.min(1, chord / (2 * c.r)));
        // the arc is the short one when the circle's centre is on the polygon's side of the chord, else the long one
        const side = (q.x - p.x) * (c.y - p.y) - (q.y - p.y) * (c.x - p.x);
        const mid = (q.x - p.x) * (cy - p.y) - (q.y - p.y) * (cx - p.x);
        const angle = side * mid >= 0 ? theta : 2 * Math.PI - theta;
        area += (c.r * c.r * (angle - Math.sin(angle))) / 2;
    }
    return Math.abs(area);
}

const TAU = 2 * Math.PI;
/** How many arrangements have been made: the fit's unit of work, which a layout reports (`work`) so a test can bound its cost without a clock. */
let arranged = 0;
/** How many times a curve was evaluated against another's equation while looking for crossings (the other unit of work: what one arrangement costs). */
let scanned = 0;

/** A circle `{x, y, r}` or an ellipse `{x, y, a, b, phi}` (semi-axes along and across the direction `phi`) as one shape with its rotation worked out. */
function shapeOf(c) {
    const a = c.a === undefined ? c.r : c.a, b = c.b === undefined ? c.r : c.b, phi = c.phi || 0;
    return { x: c.x, y: c.y, a, b, phi, cos: Math.cos(phi), sin: Math.sin(phi), round: a === b, r: a };
}

/** Negative inside the shape, positive outside (the ellipse's implicit equation; 0 on the curve). */
function implicit(s, px, py) {
    const dx = px - s.x, dy = py - s.y;
    const u = (dx * s.cos + dy * s.sin) / s.a, v = (-dx * s.sin + dy * s.cos) / s.b;
    return u * u + v * v - 1;
}

/** The point of the shape at the parameter `t` (an angle for a circle). */
function pointAt(s, t) {
    const u = s.a * Math.cos(t), v = s.b * Math.sin(t);
    return { x: s.x + u * s.cos - v * s.sin, y: s.y + u * s.sin + v * s.cos };
}

/** The parameter of a point on the shape. */
function paramOf(s, px, py) {
    const dx = px - s.x, dy = py - s.y;
    return Math.atan2(((-dx * s.sin + dy * s.cos) / s.b), ((dx * s.cos + dy * s.sin) / s.a));
}

/** Whether a point is inside the shape (a circle by its distance, as it always was). */
function within(s, px, py) {
    return s.round ? Math.hypot(px - s.x, py - s.y) < s.r : implicit(s, px, py) < 0;
}

/** Half the width and height of the bounding box of a circle `{x, y, r}` or an ellipse `{x, y, a, b, phi}`. */
export function halfExtent(c) {
    const s = shapeOf(c);
    return s.round ? [s.r, s.r] : [Math.sqrt((s.a * s.cos) ** 2 + (s.b * s.sin) ** 2), Math.sqrt((s.a * s.sin) ** 2 + (s.b * s.cos) ** 2)];
}

/** The points where two shapes cross, as parameters on the first (none for a touch): the closed form for two circles, else a scan of the first shape's curve against the second's equation, with the dips under the scan refined so a thin overlap is not missed. */
function crossingsOf(si, sj) {
    if (si.round && sj.round) return crossings(si, sj).map((p) => Math.atan2(p.y - si.y, p.x - si.x));
    const N = 72, step = TAU / N;
    const g = new Array(N);
    const f = (t) => { scanned++; const p = pointAt(si, t); return implicit(sj, p.x, p.y); };
    for (let n = 0; n < N; n++) g[n] = f(n * step);
    const root = (t0, t1, g0) => {
        for (let n = 0; n < 60; n++) {
            const mid = (t0 + t1) / 2, gm = f(mid);
            if ((gm < 0) === (g0 < 0)) { t0 = mid; g0 = gm; } else t1 = mid;
        }
        return (t0 + t1) / 2;
    };
    const cuts = [];
    for (let n = 0; n < N; n++) {
        const m = (n + 1) % N, prev = (n + N - 1) % N;
        if ((g[n] < 0) !== (g[m] < 0)) cuts.push(root(n * step, (n + 1) * step, g[n]));
        else if (g[n] > 0 && g[n] < 1 && g[n] <= g[prev] && g[n] <= g[m]) {
            // both ends outside and the sample a dip: the curve may pass inside between them
            let lo = (n - 1) * step, hi = (n + 1) * step;
            for (let it = 0; it < 40; it++) {
                const a = lo + (hi - lo) / 3, b = hi - (hi - lo) / 3;
                if (f(a) < f(b)) hi = b; else lo = a;
            }
            const tm = (lo + hi) / 2;
            if (f(tm) < 0) { cuts.push(root((n - 1) * step, tm, g[prev])); cuts.push(root(tm, (n + 1) * step, f(tm))); }
        }
    }
    return cuts;
}

/**
 * The arrangement of the shapes' arcs (circles `{x, y, r}`, or ellipses `{x, y, a, b, phi}`): every curve is cut at its crossings
 * with the others, each arc separates two regions (the one inside its curve and the one outside it, by which other curves contain the
 * arc), and a region's area is the signed sum of the line integral 1/2 (x dy - y dx) of the arcs around it, which for an arc of an
 * ellipse between the parameters t1 and t2 is 1/2 [a b (t2 - t1) + cx (y2 - y1) - cy (x2 - x1)] (a circle is a = b). One pass gives
 * every region's exact area and whether any arc bounds it.
 * @param {{x: number, y: number, r?: number, a?: number, b?: number, phi?: number}[]} circles
 * @returns {{areas: number[], exists: boolean[], arcs: Object[][]}} indexed by the bit code (1 to 2^k - 1); index 0 is unused
 */
// export-unused-ok: the layout's tests hold the arrangement's areas against a count of grid points
export function arrange(circles) {
    arranged++;
    const k = circles.length, all = (1 << k) - 1;
    const shapes = circles.map(shapeOf);
    const areas = new Array(all + 1).fill(0);
    const bounded = new Array(all + 1).fill(false);
    const arcs = Array.from({ length: all + 1 }, () => []);
    const live = shapes.map((c) => c.a > 0 && c.b > 0);
    const allRound = shapes.every((c) => c.round);
    // every pair's crossings once, as parameters on each of the two
    const cutsOf = shapes.map(() => []);
    for (let i = 0; i < k; i++) {
        for (let j = i + 1; j < k; j++) {
            if (!live[i] || !live[j]) continue;
            if (shapes[i].round && shapes[j].round) {
                // each circle's own cuts from its own side, in the arithmetic circles always had: the layouts of circles do not move
                for (const p of crossings(shapes[i], shapes[j])) cutsOf[i].push(Math.atan2(p.y - shapes[i].y, p.x - shapes[i].x));
                for (const p of crossings(shapes[j], shapes[i])) cutsOf[j].push(Math.atan2(p.y - shapes[j].y, p.x - shapes[j].x));
            } else {
                for (const t of crossingsOf(shapes[i], shapes[j])) {
                    const p = pointAt(shapes[i], t);
                    cutsOf[i].push(t); cutsOf[j].push(paramOf(shapes[j], p.x, p.y));
                }
            }
        }
    }
    for (let i = 0; i < k; i++) {
        const ci = shapes[i];
        if (!live[i]) continue;
        const cuts = allRound ? cutsOf[i] : cutsOf[i].map((t) => ((((t + Math.PI) % TAU) + TAU) % TAU) - Math.PI);
        cuts.sort((p, q) => p - q);
        const at = [];
        for (const t of cuts) if (!at.length || t - at[at.length - 1] > 1e-12) at.push(t);
        if (at.length > 1 && at[0] + TAU - at[at.length - 1] < 1e-12) at.pop();
        const spans = at.length ? at.map((t, n) => [t, n + 1 < at.length ? at[n + 1] : at[0] + TAU]) : [[0, TAU]];
        for (const [t1, t2] of spans) {
            const tm = (t1 + t2) / 2;
            const mid = pointAt(ci, tm), mx = mid.x, my = mid.y;
            let inside = 0;
            for (let j = 0; j < k; j++) {
                const cj = shapes[j];
                if (j === i || !live[j]) continue;
                const same = Math.hypot(ci.x - cj.x, ci.y - cj.y) < EPS && Math.abs(ci.a - cj.a) < EPS && Math.abs(ci.b - cj.b) < EPS
                    && (ci.round || Math.abs(Math.sin(ci.phi - cj.phi)) < EPS);
                if (same ? j < i : within(cj, mx, my)) inside |= 1 << j;
            }
            const p1 = pointAt(ci, t1), p2 = pointAt(ci, t2);
            const v = 0.5 * (ci.a * ci.b * (t2 - t1) + ci.x * (p2.y - p1.y) - ci.y * (p2.x - p1.x));
            const into = inside | (1 << i);
            areas[into] += v; bounded[into] = true; arcs[into].push({ i, t1, t2, side: 1, v, p1, p2 });
            if (inside) { areas[inside] -= v; bounded[inside] = true; arcs[inside].push({ i, t1, t2, side: -1, v: -v, p1: p2, p2: p1 }); }
        }
    }
    let total = 0;
    for (let c = 1; c <= all; c++) { areas[c] = Math.max(0, areas[c]); total += areas[c]; }
    const exists = areas.map((a, c) => c > 0 && bounded[c] && a > 1e-10 * total);
    for (let c = 1; c <= all; c++) if (!exists[c]) areas[c] = 0;
    return { areas, exists, arcs, pieces: arcs.map((list) => piecesOf(list)) };
}

/** The number of pieces of a region from its arcs: the boundary cycles (arcs that meet end to end) whose signed area is positive; a hole's is negative. */
function piecesOf(list) {
    const n = list.length;
    if (n < 2) return n;
    const parent = list.map((_, i) => i);
    const find = (i) => { while (parent[i] !== i) { parent[i] = parent[parent[i]]; i = parent[i]; } return i; };
    const near = (p, q) => Math.abs(p.x - q.x) < 1e-6 && Math.abs(p.y - q.y) < 1e-6;
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
        const a = list[i], b = list[j];
        if (near(a.p1, b.p1) || near(a.p1, b.p2) || near(a.p2, b.p1) || near(a.p2, b.p2)) parent[find(i)] = find(j);
    }
    const sums = new Map();
    for (let i = 0; i < n; i++) sums.set(find(i), (sums.get(find(i)) || 0) + list[i].v);
    let out = 0;
    for (const v of sums.values()) if (v > 0) out++;
    return out;
}

/** Nelder-Mead minimum of `f` from `x0` (a fixed number of rounds at most; deterministic). */
function minimise(f, x0, step, rounds = 600) {
    const n = x0.length;
    let simplex = [x0.slice()];
    for (let i = 0; i < n; i++) { const p = x0.slice(); p[i] += step; simplex.push(p); }
    let values = simplex.map(f);
    const order = () => {
        const idx = values.map((_, i) => i).sort((a, b) => values[a] - values[b]);
        simplex = idx.map((i) => simplex[i]); values = idx.map((i) => values[i]);
    };
    const mix = (a, b, t) => a.map((v, i) => v + t * (b[i] - v));
    for (let r = 0; r < rounds; r++) {
        order();
        if (values[n] - values[0] < 1e-18) break;
        const centroid = simplex[0].map((_, i) => simplex.slice(0, n).reduce((a, p) => a + p[i], 0) / n);
        const worst = simplex[n];
        const reflected = mix(centroid, worst, -1), fr = f(reflected);
        if (fr < values[0]) {
            const expanded = mix(centroid, worst, -2), fe = f(expanded);
            if (fe < fr) { simplex[n] = expanded; values[n] = fe; } else { simplex[n] = reflected; values[n] = fr; }
        } else if (fr < values[n - 1]) { simplex[n] = reflected; values[n] = fr; } else {
            const contracted = mix(centroid, worst, fr < values[n] ? -0.5 : 0.5), fc = f(contracted);
            if (fc < Math.min(fr, values[n])) { simplex[n] = contracted; values[n] = fc; } else {
                for (let i = 1; i <= n; i++) { simplex[i] = mix(simplex[0], simplex[i], 0.5); values[i] = f(simplex[i]); }
            }
        }
    }
    order();
    return simplex[0];
}


// ================================================================================================ the constants

/** A visible gap between two sets with no cell in common, as a fraction of the larger radius (two sets: exact). */
const GAP = 0.06;
/** The least gap the fit keeps between circles of two sets with no cell in common, as a fraction of the larger radius. */
const MIN_GAP = 0.02;
/**
 * The loss (set against the canonical cases of the tests, written down so it can be changed with them): the regions' errors in
 * an 8-norm, which is the squared error (eulerr's) with the largest error counting for most, as the largest error is what the
 * plot reports; then a small term on the log of drawn over counted share, which keeps a region from being drawn several times
 * its share when that costs little elsewhere (its weight is what the cases tolerate: more of it costs the largest error).
 */
const NORM = 8;
/** The weak spring that keeps two sets without cells in common at the visible gap, in the loss's units (radii of the first set are 1). */
const SPRING = 1e-3;
const SMALL_WEIGHT = 0.0005;
const SMALL_FLOOR = 0.002;
/** What a violated rule costs, so that any layout without a violation beats any with one: a region without cells that exists, a region with cells that does not. */
const ZERO_WALL = 1e4;
const MISSING_WALL = 1e3;
/** Tolerances of the statement (3.1 of the design): a region is off beyond ONE_POINT of the cells in the sets, or a third of itself (and 0.25 points). */
export const MATCH_AT = 0.01;
export const APPROX_AT = 0.05;
const OFF_POINTS = 0.01;
const OFF_FRACTION = 1 / 3;
const OFF_FLOOR = 0.0025;
/** Three ellipses (V2): the longest semi-axis over the shortest stays under this, because a needle fits numbers and reads as nothing. */
// export-unused-ok: the tests hold that every ellipse keeps within it
export const ASPECT_MAX = 2.5;
/** Ellipses are kept only when they cut the circles' largest error to at most this share of it. */
const ELLIPSE_GAIN = 0.5;
/** Nelder-Mead rounds of each start, and its first step as a fraction of the largest radius. */
const ROUNDS = 400;
const ELLIPSE_ROUNDS = 500;
/** Where the ellipses' fit has room (seven regions, eleven numbers), the layout nearest the circles' wins: a weak pull toward them, so one cell more does not move the picture. */
const RIDGE = 1e-3;
const STEP = 0.08;

/** The equal-circle Venn's centres of three sets (draw-sets.js `VENN`), the arrangement a near-tie is settled toward. */
const EQUAL_CENTRES = [[-0.55, 0.32], [0.55, 0.32], [0, -0.62]];

const memo = new Map();

/** Circles moved so that A is at the origin, B on the positive x axis (A, B in place when they coincide), C not above the line, scaled to the largest radius 1, centred. */
function canonical(circles) {
    const [a, b] = circles;
    const angle = Math.hypot(b.x - a.x, b.y - a.y) < EPS ? 0 : Math.atan2(b.y - a.y, b.x - a.x);
    const cos = Math.cos(-angle), sin = Math.sin(-angle);
    let moved = circles.map((c) => ({ x: (c.x - a.x) * cos - (c.y - a.y) * sin, y: (c.x - a.x) * sin + (c.y - a.y) * cos, r: c.r }));
    if (moved.length === 3 && moved[2].y > 1e-12) moved = moved.map((c) => ({ x: c.x, y: -c.y, r: c.r }));
    const big = maxOf(moved.map((c) => c.r));
    moved = moved.map((c) => ({ x: c.x / big, y: c.y / big, r: c.r / big }));
    const mx = (minOf(moved.map((c) => c.x - c.r)) + maxOf(moved.map((c) => c.x + c.r))) / 2;
    const my = (minOf(moved.map((c) => c.y - c.r)) + maxOf(moved.map((c) => c.y + c.r))) / 2;
    return moved.map((c) => ({ x: c.x - mx, y: c.y - my, r: c.r }));
}

/** How far a canonical arrangement of three is from the equal-circle Venn's, both normalised by the mean distance of their centres. */
function turnFromEqual(circles) {
    const norm = (pts) => {
        const cx = pts.reduce((s, p) => s + p[0], 0) / 3, cy = pts.reduce((s, p) => s + p[1], 0) / 3;
        const q = pts.map((p) => [p[0] - cx, p[1] - cy]);
        const mean = (Math.hypot(q[0][0] - q[1][0], q[0][1] - q[1][1]) + Math.hypot(q[0][0] - q[2][0], q[0][1] - q[2][1]) + Math.hypot(q[1][0] - q[2][0], q[1][1] - q[2][1])) / 3 || 1;
        return q.map((p) => [p[0] / mean, p[1] / mean]);
    };
    const a = norm(circles.map((c) => [c.x, c.y])), b = norm(EQUAL_CENTRES);
    return a.reduce((s, p, i) => s + Math.hypot(p[0] - b[i][0], p[1] - b[i][1]), 0);
}

/** The number of pieces of the region of `code`, by flood fill over a grid of points (a region in two patches cannot carry one count). */
function pieces(circles, code) {
    const shapes = circles.map(shapeOf), half = circles.map(halfExtent);
    const lo = [minOf(circles.map((c, i) => c.x - half[i][0])), minOf(circles.map((c, i) => c.y - half[i][1]))];
    const hi = [maxOf(circles.map((c, i) => c.x + half[i][0])), maxOf(circles.map((c, i) => c.y + half[i][1]))];
    const N = 90;
    const grid = new Uint8Array(N * N);
    for (let i = 0; i < N; i++) {
        for (let j = 0; j < N; j++) {
            const x = lo[0] + ((i + 0.5) * (hi[0] - lo[0])) / N, y = lo[1] + ((j + 0.5) * (hi[1] - lo[1])) / N;
            let m = 0;
            for (let s = 0; s < shapes.length; s++) if (within(shapes[s], x, y)) m |= 1 << s;
            grid[i * N + j] = m === code ? 1 : 0;
        }
    }
    let count = 0;
    const stack = [];
    for (let start = 0; start < grid.length; start++) {
        if (grid[start] !== 1) continue;
        count++;
        grid[start] = 2;
        stack.push(start);
        while (stack.length) {
            const at = stack.pop(), i = Math.floor(at / N), j = at % N;
            for (const [di, dj] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
                const ni = i + di, nj = j + dj;
                if (ni < 0 || nj < 0 || ni >= N || nj >= N || grid[ni * N + nj] !== 1) continue;
                grid[ni * N + nj] = 2;
                stack.push(ni * N + nj);
            }
        }
    }
    return count;
}

// ================================================================================================ the fit

/**
 * The best fit of three circles to the counts (the sets all have cells).
 * @param {number[]} sizes
 * @param {(mask: number) => number} inter - the cells in every set of the mask
 * @param {(code: number) => number} count
 */
function fitThree(sizes, inter, count) {
    const all = 7;
    const radii = sizes.map((s) => Math.sqrt(s / sizes[0]));
    const per = Math.PI / sizes[0];
    const N = inter(1) && [1, 2, 3, 4, 5, 6, 7].reduce((a, c) => a + count(c), 0);
    const pairs = [[0, 1, 3], [0, 2, 5], [1, 2, 6]];
    const dist = (i, j, mask) => {
        const area = inter(mask) * per;
        return area <= 0 ? radii[i] + radii[j] + GAP * Math.max(radii[i], radii[j]) : lensDistance(radii[i], radii[j], area);
    };
    const build = (p) => [{ x: 0, y: 0, r: 1 }, { x: p[2], y: 0, r: p[0] }, { x: p[3], y: p[4], r: p[1] }];
    // the violations of the topology of a layout: a region without cells that exists, a region with cells that does not
    const violations = (circles, ar) => {
        let zero = 0, missing = 0;
        for (let c = 1; c <= all; c++) {
            if (count(c) > 0 && !ar.exists[c]) missing++;
            else if (!(count(c) > 0) && ar.exists[c]) zero++;
        }
        for (const [i, j, mask] of pairs) {
            if (inter(mask) > 0) continue;
            const d = Math.hypot(circles[i].x - circles[j].x, circles[i].y - circles[j].y);
            if (d < circles[i].r + circles[j].r + MIN_GAP * Math.max(circles[i].r, circles[j].r) - 1e-12) zero++;
        }
        return { zero, missing };
    };
    const loss = (p) => {
        if (!(p[0] > 0.02) || !(p[1] > 0.02) || p[2] < 0) return 1e12;
        const circles = build(p), ar = arrange(circles);
        const A = ar.areas.reduce((a, v) => a + v, 0);
        if (!(A > 0)) return 1e9;
        let sum = 0, small = 0;
        for (let c = 1; c <= all; c++) {
            const a = ar.areas[c] / A, n = count(c) / N;
            sum += Math.abs(a - n) ** NORM;
            if (n > 0) small += Math.log((a + SMALL_FLOOR) / (n + SMALL_FLOOR)) ** 2;
        }
        // two sets with no cell in common have no pull toward each other but the wall: a weak spring to the visible gap keeps the picture compact
        let spring = 0;
        for (const [i, j, mask] of pairs) {
            if (inter(mask) > 0) continue;
            const d = Math.hypot(circles[i].x - circles[j].x, circles[i].y - circles[j].y);
            spring += (d - (circles[i].r + circles[j].r + GAP * Math.max(circles[i].r, circles[j].r))) ** 2;
        }
        const v = violations(circles, ar);
        return sum ** (2 / NORM) + SPRING * spring + SMALL_WEIGHT * small + ZERO_WALL * v.zero + MISSING_WALL * v.missing;
    };
    // the starts: the triangle of the three exact pairwise distances, and each set in the middle of a line
    const frame = (centres) => {
        const [a, b] = centres;
        const angle = Math.hypot(b[0] - a[0], b[1] - a[1]) < EPS ? 0 : Math.atan2(b[1] - a[1], b[0] - a[0]);
        const cos = Math.cos(-angle), sin = Math.sin(-angle);
        const at = (c) => [(c[0] - a[0]) * cos - (c[1] - a[1]) * sin, (c[0] - a[0]) * sin + (c[1] - a[1]) * cos];
        const q = at(centres[2]);
        return [radii[1], radii[2], Math.hypot(b[0] - a[0], b[1] - a[1]), q[0], q[1]];
    };
    const d01 = dist(0, 1, 3), d02 = dist(0, 2, 5), d12 = dist(1, 2, 6);
    const along = (d01 * d01 + d02 * d02 - d12 * d12) / (2 * Math.max(EPS, d01));
    const up = Math.sqrt(Math.max(0, d02 * d02 - along * along));
    const starts = [frame([[0, 0], [d01, 0], [along, -up]])];
    const D = [[0, d01, d02], [d01, 0, d12], [d02, d12, 0]];
    for (let m = 0; m < 3; m++) {
        const [a, b] = [0, 1, 2].filter((i) => i !== m);
        const pos = [[0, 0], [0, 0], [0, 0]];
        pos[a] = [-D[m][a], 0]; pos[b] = [D[m][b], 0];
        starts.push(frame(pos));
    }
    const found = starts.map((p0) => {
        // Nelder-Mead stalls on a flat simplex: restart it from where it stopped, with a smaller step, until it stops moving
        let p = p0, step = STEP * Math.max(1, radii[1], radii[2]);
        for (let round = 0; round < 2; round++) {
            const next = minimise(loss, p, step, ROUNDS);
            const better = loss(next) < loss(p) - 1e-15;
            p = next;
            step /= 2;
            if (!better && round > 0) break;
        }
        return { p, loss: loss(p) };
    });
    return found.map((f) => {
        const circles = canonical(build(f.p));
        const ar = arrange(circles);
        const v = violations(circles, ar);
        return { loss: f.loss, circles, ar, v, turn: turnFromEqual(circles) };
    });
}


/**
 * The fit of three ellipses (V2), started from the best circle layout: every parameter free but the position, the rotation and the
 * scale (A's centre and first semi-axis, B's height are fixed, 11 numbers) with the ratio of an ellipse's axes capped. The same loss
 * and the same walls as the circles'. Returns the shapes, in a canonical position, with the arrangement and the violations.
 */
function fitEllipses(inter, count, start) {
    const all = 7, LIM = Math.log(ASPECT_MAX);
    const N = [1, 2, 3, 4, 5, 6, 7].reduce((a, c) => a + count(c), 0);
    const pairs = [[0, 1, 3], [0, 2, 5], [1, 2, 6]];
    const build = (p) => [
        { x: 0, y: 0, a: 1, b: Math.exp(p[0]), phi: p[1] },
        { x: p[2], y: 0, a: Math.exp(p[3]), b: Math.exp(p[4]), phi: p[5] },
        { x: p[6], y: p[7], a: Math.exp(p[8]), b: Math.exp(p[9]), phi: p[10] }
    ];
    const capped = (p) => Math.abs(p[0]) > LIM || Math.abs(p[3] - p[4]) > LIM || Math.abs(p[8] - p[9]) > LIM;
    // how far a shape reaches from its centre toward a point (its support, exact for a circle)
    const reach = (c, tx, ty) => {
        if (c.a === c.b) return c.a;
        const d = Math.hypot(tx - c.x, ty - c.y) || 1, ux = (tx - c.x) / d, uy = (ty - c.y) / d;
        const lx = ux * Math.cos(c.phi) + uy * Math.sin(c.phi), ly = -ux * Math.sin(c.phi) + uy * Math.cos(c.phi);
        return Math.sqrt((c.a * lx) ** 2 + (c.b * ly) ** 2);
    };
    const violations = (ar) => {
        let zero = 0, missing = 0, split = 0;
        for (let c = 1; c <= all; c++) {
            if (count(c) > 0 && !ar.exists[c]) missing++;
            else if (!(count(c) > 0) && ar.exists[c]) zero++;
            else if (ar.pieces[c] > 1) split++;
        }
        return { zero, missing, split };
    };
    // the circle layout, moved so that A is at the origin with radius 1 and B on the x axis
    const [a, b, c] = start, scale = 1 / a.r;
    const p0 = [0, 0, (b.x - a.x) * scale, Math.log(b.r * scale), Math.log(b.r * scale), 0, (c.x - a.x) * scale, (c.y - a.y) * scale, Math.log(c.r * scale), Math.log(c.r * scale), 0];
    const loss = (p) => {
        if (capped(p)) return 1e12;
        const shapes = build(p), ar = arrange(shapes);
        const A = ar.areas.reduce((a, v) => a + v, 0);
        if (!(A > 0)) return 1e9;
        let sum = 0, small = 0;
        for (let c = 1; c <= all; c++) {
            const a = ar.areas[c] / A, n = count(c) / N;
            sum += Math.abs(a - n) ** NORM;
            if (n > 0) small += Math.log((a + SMALL_FLOOR) / (n + SMALL_FLOOR)) ** 2;
        }
        let spring = 0;
        for (const [i, j, mask] of pairs) {
            if (inter(mask) > 0) continue;
            const ci = shapes[i], cj = shapes[j], d = Math.hypot(ci.x - cj.x, ci.y - cj.y);
            spring += (d - (reach(ci, cj.x, cj.y) + reach(cj, ci.x, ci.y) + GAP * Math.max(ci.a, ci.b, cj.a, cj.b))) ** 2;
        }
        const v = violations(ar);
        return sum ** (2 / NORM) + SPRING * spring + SMALL_WEIGHT * small + ZERO_WALL * v.zero + MISSING_WALL * v.missing + MISSING_WALL * v.split + RIDGE * p.reduce((a, v, i) => a + (v - p0[i]) ** 2, 0);
    };
    let p = p0, step = STEP;
    for (let round = 0; round < 3; round++) {
        const next = minimise(loss, p, step, ELLIPSE_ROUNDS);
        const better = loss(next) < loss(p) - 1e-15;
        p = next;
        step /= 2;
        if (!better && round > 0) break;
    }
    const shapes = canonicalEllipses(build(p));
    const ar = arrange(shapes);
    return { loss: loss(p), circles: shapes, ar, v: violations(ar) };
}

/** The region code of each region with the sets A and B swapped. */
const SWAP_AB = [0, 2, 1, 3, 4, 6, 5, 7];
const swapMask = (mask) => (mask & 4) | ((mask & 1) << 1) | ((mask & 2) >> 1);
/**
 * Whether the list `a` comes after `b` (compared from the second item on, the first being unused). Counts within half a percent of
 * each other are the same here, so that counts that are almost symmetric do not turn the picture over for one cell.
 */
function lexAfter(a, b) {
    for (let i = 1; i < a.length; i++) if (Math.abs(a[i] - b[i]) > 0.005 * Math.max(a[i], b[i], 1)) return a[i] > b[i];
    return false;
}

/** Ellipses moved so that A is at the origin and B on the positive x axis, C not above, the longest semi-axis 1, centred; the rotation in (-90, 90] degrees. */
function canonicalEllipses(shapes) {
    const [a, b] = shapes;
    const angle = Math.hypot(b.x - a.x, b.y - a.y) < EPS ? 0 : Math.atan2(b.y - a.y, b.x - a.x);
    const cos = Math.cos(-angle), sin = Math.sin(-angle);
    let moved = shapes.map((c) => ({ x: (c.x - a.x) * cos - (c.y - a.y) * sin, y: (c.x - a.x) * sin + (c.y - a.y) * cos, a: c.a, b: c.b, phi: c.phi - angle }));
    if (moved[2].y > 1e-12) moved = moved.map((c) => ({ x: c.x, y: -c.y, a: c.a, b: c.b, phi: -c.phi }));
    const big = maxOf(moved.map((c) => Math.max(c.a, c.b)));
    moved = moved.map((c) => ({ x: c.x / big, y: c.y / big, a: c.a / big, b: c.b / big, phi: c.phi }));
    const half = moved.map(halfExtent);
    const mx = (minOf(moved.map((c, i) => c.x - half[i][0])) + maxOf(moved.map((c, i) => c.x + half[i][0]))) / 2;
    const my = (minOf(moved.map((c, i) => c.y - half[i][1])) + maxOf(moved.map((c, i) => c.y + half[i][1]))) / 2;
    return moved.map((c) => {
        let phi = ((c.phi % Math.PI) + Math.PI) % Math.PI;
        if (phi > Math.PI / 2) phi -= Math.PI;
        // a circle drawn as an ellipse of equal axes has no direction
        return { x: c.x - mx, y: c.y - my, a: c.a, b: c.b, phi: Math.abs(c.a - c.b) < 1e-12 ? 0 : phi, r: Math.sqrt(c.a * c.b) };
    });
}

/** What the arrangement says of a layout against the counts: each region, the largest error, stress, the regions that are off. */
function describe(circles, ar, count, k) {
    const all = (1 << k) - 1;
    const A = ar.areas.reduce((a, v) => a + v, 0);
    let N = 0;
    for (let c = 1; c <= all; c++) N += count(c);
    const regions = [];
    let diag = 0, num = 0, den = 0, sq = 0, nn = 0;
    for (let c = 1; c <= all; c++) { num += (ar.areas[c] / A) * (count(c) / N); nn += (count(c) / N) ** 2; sq += (ar.areas[c] / A) ** 2; }
    const beta = nn > 0 ? num / nn : 1;
    for (let c = 1; c <= all; c++) {
        const area = A > 0 ? ar.areas[c] / A : 0, counted = N > 0 ? count(c) / N : 0, diff = Math.abs(area - counted);
        diag = Math.max(diag, diff);
        den += (area - beta * counted) ** 2;
        const off = k === 3 && (diff > OFF_POINTS || (diff > OFF_FLOOR && diff > counted * OFF_FRACTION));
        regions.push({ code: c, area, counted, exists: ar.exists[c], off, direction: area > counted ? 'large' : 'small', pole: null, room: 0 });
    }
    return { regions, diagError: diag, stress: sq > 0 ? den / sq : 0 };
}

/**
 * The layout of `k` (1 to 3) sets from the count of each exclusive region. A function of the counts and the sets' order, nothing
 * else: the same counts give the same circles, in the same canonical position, from a memo.
 * @param {number} k
 * @param {(code: number) => number} count - the cells in the region with this bit code (1 to 2^k - 1)
 * @returns {{circles: ({x: number, y: number, r: number}|{x: number, y: number, a: number, b: number, phi: number, r: number})[], shape: 'circles'|'ellipses', circleDiagError: number, error: number, diagError: number, stress: number, exact: boolean,
 *   outcome: 'exact'|'partial'|'none', reason: string, missing: number[],
 *   regions: {code: number, area: number, counted: number, exists: boolean, off: boolean, direction: string, pole: ?{x: number, y: number}, room: number}[]} | null}
 *   the circles (the largest of radius 1, the group centred on the origin; the sets in their canonical place), the largest error of a
 *   region (a fraction of the cells in the sets), the regions as drawn (their `code`, share of the drawn area, share of the counted
 *   cells, whether any arc bounds them, whether they are off by the tolerances), the outcome ('exact': every region with cells is
 *   drawn and none without; 'partial': some regions with cells are not drawn, none without is; 'none': circles cannot draw these
 *   counts, `reason` says why) and the codes `missing`; null when no set has a cell
 */
export function eulerLayout(k, count) {
    const all = (1 << k) - 1;
    const counts = Array.from({ length: all + 1 }, (_, c) => (c ? Math.max(0, count(c) || 0) : 0));
    const key = `${k}:${counts.join(',')}`;
    if (memo.has(key)) return memo.get(key);
    const before = arranged, scansBefore = scanned;
    const out = layoutOf(k, counts);
    if (out) { out.work = arranged - before; out.scans = scanned - scansBefore; }
    if (memo.size > 128) memo.clear();
    memo.set(key, out);
    return out;
}

function layoutOf(k, counts) {
    const all = (1 << k) - 1;
    const inter = (mask) => { let n = 0; for (let c = 1; c <= all; c++) if ((c & mask) === mask) n += counts[c]; return n; };
    const sizes = Array.from({ length: k }, (_, i) => inter(1 << i));
    const biggest = maxOf(sizes);
    if (!(biggest > 0)) return null;
    const live = sizes.map((s, i) => (s > 0 ? i : -1)).filter((i) => i >= 0);
    if (live.length < k) {
        // a set with no cell has no area: lay out the others, and give it a point at the centre
        const remap = (c2) => { let c = 0; live.forEach((from, to) => { if (c2 & (1 << to)) c |= 1 << from; }); return c; };
        const sub = layoutOf(live.length, [0, ...Array.from({ length: (1 << live.length) - 1 }, (_, i) => counts[remap(i + 1)])]);
        const circles = Array.from({ length: k }, () => ({ x: 0, y: 0, r: 0 }));
        live.forEach((from, to) => { circles[from] = sub.circles[to]; });
        const ar = arrange(circles);
        const count = (c) => counts[c];
        const d = describe(circles, ar, count, k);
        return finish(circles, ar, d, count, k, sub.outcome, sub.reason);
    }
    const radii = sizes.map((s) => Math.sqrt(s / biggest));
    const per = Math.PI / biggest;
    let circles, outcome = 'exact', reason = '', shape = 'circles', circleError = null;
    if (k === 1) circles = [{ x: 0, y: 0, r: 1 }];
    else if (k === 2) {
        const area = inter(3) * per;
        const d = area <= 0 ? radii[0] + radii[1] + GAP * Math.max(radii[0], radii[1]) : lensDistance(radii[0], radii[1], area);
        circles = [{ x: 0, y: 0, r: radii[0] }, { x: d, y: 0, r: radii[1] }];
        circles = canonical(circles);
    } else {
        const cands = fitThree(sizes, inter, (c) => counts[c]);
        const bad = (c) => c.v.zero * ZERO_WALL + c.v.missing * MISSING_WALL;
        // among the layouts with the fewest violations, the best loss; layouts within 2% of it settle toward the equal-circle Venn
        const fewest = minOf(cands.map(bad));
        const pool = cands.filter((c) => bad(c) === fewest);
        const best = minOf(pool.map((c) => c.loss));
        let near = pool.filter((c) => c.loss <= best * 1.02 + 1e-12);
        // a region in two pieces cannot carry one count: prefer those without
        const whole = near.filter((c) => { for (let code = 1; code <= all; code++) if (counts[code] > 0 && pieces(c.circles, code) > 1) return false; return true; });
        if (whole.length) near = whole;
        near.sort((a, b) => a.turn - b.turn || a.loss - b.loss);
        const chosen = near[0];
        circles = chosen.circles;
        if (chosen.v.zero > 0) {
            outcome = 'none';
            const none = (mask) => inter(mask) === 0;
            const across = [[0, 1, 2], [1, 0, 2], [2, 0, 1]].some(([i, j, l]) => none((1 << j) | (1 << l)) && inter((1 << i) | (1 << j)) > 0 && inter((1 << i) | (1 << l)) > 0);
            reason = across ? 'a set lies across two sets that do not overlap' : 'an intersection without cells cannot be left out with these shapes';
        } else if (chosen.v.missing > 0) outcome = 'partial';
        // V2: where circles miss, ellipses, kept only when they cut the largest error to half or draw regions the circles cannot
        const countOf = (c) => counts[c];
        const circleFit = describe(circles, arrange(circles), countOf, k);
        circleError = circleFit.diagError;
        if (outcome !== 'exact' || circleFit.diagError > MATCH_AT || circleFit.regions.some((r) => r.off)) {
            const worse = (v) => v.zero * ZERO_WALL + (v.missing + (v.split || 0)) * MISSING_WALL;
            // one start, the best circle layout: more starts cost several times the budget for little (measured on the cases of the tests)
            // the fit takes the sets in a canonical order (the larger counts first), so that swapping A and B in the input mirrors the picture
            const flip = lexAfter(SWAP_AB.map((c) => counts[c]), counts);
            const inOrder = (c) => (flip ? SWAP_AB[c] : c);
            const e = fitEllipses((mask) => inter(flip ? swapMask(mask) : mask), (c) => counts[inOrder(c)], flip ? [circles[1], circles[0], circles[2]] : circles);
            if (flip) e.circles = canonicalEllipses([e.circles[1], e.circles[0], e.circles[2]]);
            if (flip) e.ar = arrange(e.circles);
            const eFit = describe(e.circles, e.ar, countOf, k);
            const better = e.v.zero === 0 && (worse(e.v) < worse(chosen.v) || (worse(e.v) === worse(chosen.v) && eFit.diagError <= ELLIPSE_GAIN * circleFit.diagError));
            if (better && e.v.split === 0) {
                circles = e.circles;
                shape = 'ellipses';
                outcome = e.v.missing > 0 ? 'partial' : 'exact'; reason = '';
            }
        }
    }
    const ar = arrange(circles);
    const count = (c) => counts[c];
    const d = describe(circles, ar, count, k);
    return finish(circles, ar, d, count, k, outcome, reason, shape, circleError);
}

function finish(circles, ar, d, count, k, outcome, reason, shape = 'circles', circleError = null) {
    const all = (1 << k) - 1;
    for (const r of d.regions) {
        if (!r.exists) continue;
        const p = regionPoint(circles, r.code);
        r.pole = { x: p.x, y: p.y };
        r.room = p.room;
    }
    const missing = d.regions.filter((r) => count(r.code) > 0 && !r.exists).map((r) => r.code);
    void all;
    return { circles, shape, circleDiagError: circleError === null ? d.diagError : circleError, error: d.diagError, diagError: d.diagError, stress: d.stress, exact: k <= 2, outcome, reason, missing, regions: d.regions };
}

/**
 * The best place for the label of a region: the point inside exactly the circles of its code with the most room
 * around it, found on a grid over the circles of the code that is refined twice.
 * @returns {{x: number, y: number, room: number}} `room` is the radius of the largest circle around the point that stays in
 *   the region (the distance to the nearest circle edge), 0 or less when the region has no area
 */
// export-unused-ok: the layout's tests hold that a label place is inside exactly the circles of its region
export function regionPoint(circles, code) {
    const shapes = circles.map(shapeOf), half = circles.map(halfExtent);
    const inKey = circles.map((c, i) => i).filter((i) => code & (1 << i));
    let x0 = minOf(inKey.map((i) => circles[i].x - half[i][0])), x1 = maxOf(inKey.map((i) => circles[i].x + half[i][0]));
    let y0 = minOf(inKey.map((i) => circles[i].y - half[i][1])), y1 = maxOf(inKey.map((i) => circles[i].y + half[i][1]));
    // the distance to a shape's edge, positive inside: exact for a circle, the first-order distance of the equation for an ellipse
    const depth = (c, x, y) => {
        if (c.round) return c.r - Math.hypot(x - c.x, y - c.y);
        const dx = x - c.x, dy = y - c.y, u = (dx * c.cos + dy * c.sin), v = (-dx * c.sin + dy * c.cos);
        const f = (u * u) / (c.a * c.a) + (v * v) / (c.b * c.b) - 1, g = 2 * Math.sqrt((u * u) / c.a ** 4 + (v * v) / c.b ** 4);
        return g > 0 ? -f / g : Math.min(c.a, c.b);
    };
    const room = (x, y) => shapes.reduce((a, c, i) => {
        const d = depth(c, x, y);
        return Math.min(a, code & (1 << i) ? d : -d);
    }, Infinity);
    let best = { x: (x0 + x1) / 2, y: (y0 + y1) / 2, room: -Infinity };
    const G = 48;
    for (let pass = 0; pass < 3; pass++) {
        const sx = (x1 - x0) / G, sy = (y1 - y0) / G;
        for (let i = 0; i <= G; i++) {
            for (let j = 0; j <= G; j++) {
                const x = x0 + i * sx, y = y0 + j * sy, v = room(x, y);
                if (v > best.room) best = { x, y, room: v };
            }
        }
        x0 = best.x - 2 * sx; x1 = best.x + 2 * sx; y0 = best.y - 2 * sy; y1 = best.y + 2 * sy;
    }
    return best;
}

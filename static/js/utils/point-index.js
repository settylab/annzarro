/**
 * Nearest-point lookup over millions of points, in typed arrays only.
 *
 * Large-plot mode (panels/plot-utilities/large-plot.js) gives Plotly no
 * per-point data, so hover and click find the point under the cursor here: a
 * uniform grid over the drawn positions in compressed-row form. A counting
 * sort in two passes puts the point numbers of each grid cell next to each
 * other (`order`, 4 B per point) behind a table of cell offsets (about
 * 4 B / POINTS_PER_CELL per point). Together with the dataset row of every
 * drawn point (`rows`, 4 B per point) that is 8 B per point and nothing on
 * the V8 heap; the positions are the arrays the plot already holds. The build
 * keeps each point's cell between its two passes (4 B per point, freed on
 * return): 40% faster than computing it twice.
 *
 * A point is its position in X/Y (the plot's own order); `rows[p]` says which
 * cell of the dataset it is. Pure (no DOM), tested in node.
 */

/** Average points per grid cell: at 95.6M points the cells are about a screen pixel wide. */
export const POINTS_PER_CELL = 64;

/** Points handled between two looks at the clock while building in slices. */
const CHUNK = 1 << 17;

/**
 * The build as a generator: it yields after each CHUNK points (or cells) of
 * work and returns the index, so one function serves the synchronous build
 * and the time-sliced one.
 */
function* indexSteps(X, Y, rows) {
  const n = X.length;
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (let a = 0; a < n; a += CHUNK) {
    const e = Math.min(n, a + CHUNK);
    for (let i = a; i < e; i++) {
      const x = X[i], y = Y[i];
      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (y < y0) y0 = y;
      if (y > y1) y1 = y;
    }
    yield;
  }
  if (n === 0) { x0 = y0 = 0; x1 = y1 = 1; }
  const w = Math.max(x1 - x0, 1e-30), h = Math.max(y1 - y0, 1e-30);
  const wanted = Math.max(1, Math.ceil(n / POINTS_PER_CELL));
  const gx = Math.max(1, Math.min(wanted, Math.round(Math.sqrt(wanted * w / h))));
  const gy = Math.max(1, Math.ceil(wanted / gx));
  const cells = gx * gy;
  const sx = gx / w, sy = gy / h;
  const offsets = new Uint32Array(cells + 1);
  // the cell of each point, kept between the two passes (4 B per point, freed on return)
  const where = new Uint32Array(n);
  for (let a = 0; a < n; a += CHUNK) {
    const e = Math.min(n, a + CHUNK);
    for (let i = a; i < e; i++) {
      let cx = ((X[i] - x0) * sx) | 0, cy = ((Y[i] - y0) * sy) | 0;
      if (cx >= gx) cx = gx - 1;
      if (cy >= gy) cy = gy - 1;
      const c = cy * gx + cx;
      where[i] = c;
      offsets[c + 1]++;
    }
    yield;
  }
  for (let a = 0; a < cells; a += CHUNK) {
    const e = Math.min(cells, a + CHUNK);
    for (let c = a; c < e; c++) offsets[c + 1] += offsets[c];
    yield;
  }
  // fill from a copy of the cell starts, so `offsets` stays the table of starts
  const order = new Uint32Array(n);
  const fill = offsets.slice(0, cells);           // transient, cells x 4 B
  for (let a = 0; a < n; a += CHUNK) {
    const e = Math.min(n, a + CHUNK);
    for (let i = a; i < e; i++) order[fill[where[i]]++] = i;
    yield;
  }
  return { X, Y, rows, order, offsets, gx, gy, x0, y0, sx, sy,
    bytes: order.byteLength + offsets.byteLength + rows.byteLength };
}

/**
 * @param {Float32Array} X  x of the drawn points (no NaN)
 * @param {Float32Array} Y  y of the drawn points (no NaN)
 * @param {Uint32Array} rows  dataset row of each drawn point
 * @returns {{X, Y, rows, order: Uint32Array, offsets: Uint32Array, gx: number, gy: number,
 *   x0: number, y0: number, sx: number, sy: number, bytes: number}}
 */
export function buildPointIndex(X, Y, rows) {
  const steps = indexSteps(X, Y, rows);
  for (;;) {
    const r = steps.next();
    if (r.done) return r.value;
  }
}

let _channel = null;
/** A turn of the event loop for the page's input (a MessageChannel: no timer clamp). Builds of several plots wait in line, each for a message of its own. */
function _later() {
  if (typeof MessageChannel !== 'function') return new Promise((r) => setTimeout(r, 0));
  if (!_channel) {
    const ch = _channel = { port: new MessageChannel(), waiting: [] };
    // node: a listening port keeps the process alive, so it is held only while a turn is awaited
    ch.port.port1.onmessage = () => {
      const r = ch.waiting.shift();
      if (!ch.waiting.length && ch.port.port1.unref) ch.port.port1.unref();
      if (r) r();
    };
    if (ch.port.port1.unref) ch.port.port1.unref();
  }
  return new Promise((r) => {
    _channel.waiting.push(r);
    if (_channel.port.port1.ref) _channel.port.port1.ref();
    _channel.port.port2.postMessage(0);
  });
}

/**
 * The same index, built in slices of about `sliceMs` of the main thread with a
 * turn for the page between them (pan, zoom and other input stay responsive).
 * `job.cancelled = true` stops it at the next slice and resolves to null.
 * @param {Object} job  {cancelled: boolean}
 * @param {number} [sliceMs]
 */
export async function buildPointIndexSliced(X, Y, rows, job = { cancelled: false }, sliceMs = 8) {
  const steps = indexSteps(X, Y, rows);
  for (;;) {
    const t = performance.now();
    do {
      if (job.cancelled) return null;
      const r = steps.next();
      if (r.done) return r.value;
    } while (performance.now() - t < sliceMs);
    await _later();
  }
}

/**
 * The point nearest to (cx, cy) within the ellipse of half-axes (rx, ry) (data
 * units: the pixel radius mapped through the axes), or -1. Distance is the
 * ellipse's own, i.e. pixel distance; at equal distance the smaller point
 * number wins. `skip` (optional) lists point numbers that do not count, as
 * sorted, disjoint [from, to) pairs in one flat array: the points of categories
 * hidden with the legend.
 *
 * The cells under the ellipse's bounding box are read in rings outward from
 * the pointer's cell, and the search stops once the next ring cannot hold a
 * point nearer than the best found (every point of ring k is at least k - 1
 * cells away). At 95.6M points and full view a box scan read up to 2.3M
 * points per lookup (43 ms at p99); a ring scan stops after one or two rings
 * in the dense parts (0.8 ms at p99), with the same result.
 */
export function nearestPoint(index, cx, cy, rx, ry, skip = null) {
  const { X, Y, order, offsets, gx, gy, x0, y0, sx, sy } = index;
  if (!(rx > 0) || !(ry > 0) || order.length === 0) return -1;
  const clamp = (v, hi) => (v < 0 ? 0 : v > hi ? hi : v);
  const cx0 = Math.floor((cx - rx - x0) * sx), cx1 = Math.floor((cx + rx - x0) * sx);
  const cy0 = Math.floor((cy - ry - y0) * sy), cy1 = Math.floor((cy + ry - y0) * sy);
  if (cx1 < 0 || cy1 < 0 || cx0 > gx - 1 || cy0 > gy - 1) return -1;
  const ax = clamp(cx0, gx - 1), bx = clamp(cx1, gx - 1), ay = clamp(cy0, gy - 1), by = clamp(cy1, gy - 1);
  const px = Math.min(Math.max(Math.floor((cx - x0) * sx), ax), bx);
  const py = Math.min(Math.max(Math.floor((cy - y0) * sy), ay), by);
  // one cell, in the units of the distance below (the ellipse's own)
  const cell = Math.min(1 / (sx * rx), 1 / (sy * ry));
  const ix = 1 / rx, iy = 1 / ry;
  let best = -1, bestD = 1;                         // 1 = on the ellipse
  const skipping = !!(skip && skip.length);
  const scan = (a, b) => {
    for (let j = a; j < b; j++) {
      const p = order[j];
      if (skipping && isSkipped(skip, p)) continue;
      const dx = (X[p] - cx) * ix, dy = (Y[p] - cy) * iy;
      const d = dx * dx + dy * dy;
      if (d < bestD || (d === bestD && best >= 0 && p < best)) { bestD = d; best = p; }
    }
  };
  const kmax = Math.max(px - ax, bx - px, py - ay, by - py);
  for (let k = 0; k <= kmax; k++) {
    // strictly beyond (with a hair for rounding at a cell edge): a tie at the same distance may still win by number
    if (k > 0 && ((k - 1) * cell) ** 2 > bestD * (1 + 1e-9)) break;
    const lo = Math.max(px - k, ax), hi = Math.min(px + k, bx);
    // the top and bottom rows of the ring are contiguous runs of `order`
    for (const r of k ? [py - k, py + k] : [py]) if (r >= ay && r <= by) scan(offsets[r * gx + lo], offsets[r * gx + hi + 1]);
    if (!k) continue;
    for (let r = Math.max(py - k + 1, ay); r <= Math.min(py + k - 1, by); r++) {
      for (const c of [px - k, px + k]) if (c >= ax && c <= bx) scan(offsets[r * gx + c], offsets[r * gx + c + 1]);
    }
  }
  return best;
}

/** Whether point `p` lies in one of the sorted [from, to) pairs of `ranges` (binary search). */
export function isSkipped(ranges, p) {
  let lo = 0, hi = (ranges.length >> 1) - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (p < ranges[2 * mid]) hi = mid - 1;
    else if (p >= ranges[2 * mid + 1]) lo = mid + 1;
    else return true;
  }
  return false;
}

/** The drawn point holding dataset row `row` (a native scan; no inverse table is kept), or -1. */
export function pointOfRow(index, row) {
  return index.rows.indexOf(row);
}

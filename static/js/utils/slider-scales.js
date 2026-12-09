/**
 * Slider scales: map a range input's track position to a value.
 *
 * A linear track is no use at the low end of large plots. At 95.6M cells
 * the useful point size is about 0.3-2 px (the bottom 10% of a 0.1-20
 * track), the useful opacity about 0.005-0.2, and a skewed gene keeps
 * everything worth seeing in the bottom few percent of its data range. So:
 *
 *   - point size and opacity move on a log scale;
 *   - colour min/max move in quantile space: the track position is a
 *     percentile of the coloured values.
 *
 * Only the track is rescaled. Settings, saved sessions and links keep the
 * real value (px, alpha, colour value), so old links open unchanged; a
 * value outside a track's range only pins the thumb to that end.
 *
 * Positions are fractions in [0, 1]; the range inputs run 0..SLIDER_STEPS.
 */

export const SLIDER_STEPS = 1000;

/*
 * Bounds measured in Chromium with Plotly 2.20 scattergl, on SwiftShader and
 * on the Metal GPU (same result), at device scale factor 1 and 2:
 *
 *   - size: regl-scatter2d (Plotly's scattergl) keeps a marker size in 8
 *     bits of a fixed 100 px: round(255 * size / 100). So 2D markers come in
 *     steps of 100/255 = 0.392 px (SIZE_STEP), and a size that rounds to 0
 *     (below 0.196) draws a stray larger marker: 0.1 px drew three times the
 *     ink of 0.2 px. The track starts at one step and its values, like the
 *     automatic ones, are snapped to steps (snapPointSize).
 *   - opacity: WebGL keeps alpha in 8 bits. 0.001 draws nothing, even 100
 *     points stacked; 0.002 is the smallest that draws (one alpha level).
 *     1.0 is the track's right end, so it is reached exactly.
 */
export const POINT_SIZE_RANGE = Object.freeze({ min: 100 / 255, max: 20 });
export const OPACITY_RANGE = Object.freeze({ min: 0.002, max: 1 });

const clamp01 = (p) => (p <= 0 ? 0 : p >= 1 ? 1 : p);

/**
 * A log scale over [min, max] (both > 0). The ends are exact: position 0
 * is `min` and position 1 is `max`, not exp(log(max)) with rounding error.
 */
export function logScale(min, max) {
  const lo = Math.log(min), span = Math.log(max) - lo;
  return {
    min, max,
    fromPos(p) {
      p = clamp01(p);
      if (p === 0) return min;
      if (p === 1) return max;
      return Math.exp(lo + p * span);
    },
    toPos(v) {
      if (!(v > min)) return 0;
      if (v >= max) return 1;
      return (Math.log(v) - lo) / span;
    }
  };
}

/** The size step scattergl draws in (see above). */
export const SIZE_STEP = 100 / 255;

/**
 * The size scattergl draws for `v`: a whole number of SIZE_STEPs, at least
 * one, to 3 significant digits (which still round to the same step).
 */
export function snapPointSize(v) {
  if (!Number.isFinite(v)) return v;
  const k = Math.max(1, Math.round(v / SIZE_STEP));
  return Number((k * SIZE_STEP).toPrecision(3));
}

export const pointSizeScale = logScale(POINT_SIZE_RANGE.min, POINT_SIZE_RANGE.max);
export const opacityScale = logScale(OPACITY_RANGE.min, OPACITY_RANGE.max);

/** Round to `digits` significant digits (for a value read off a track). */
export function roundSig(v, digits = 2) {
  if (!Number.isFinite(v) || v === 0) return v;
  return Number(v.toPrecision(digits));
}

/** Decimals of the finest step a track value is rounded to: a ten-thousandth of the span, as a power of ten. */
const SPAN_STEPS = 10000;
/** The most decimals a track value keeps. */
const MAX_DECIMALS = 12;

/**
 * Decimals (may be negative: tens, hundreds) a value on `scale` keeps, or null when neither rule applies: the finer of
 * three significant digits (the old rule) and a ten-thousandth of the track's span rounded down to a power of ten.
 * Never coarser than 3 significant digits; finer exactly where 3 digits cannot follow the track.
 */
export function trackDecimals(scale, v) {
  const sig = Number.isFinite(v) && v !== 0 ? 2 - Math.floor(Math.log10(Math.abs(v))) : null;
  const span = scale ? scale.max - scale.min : NaN;
  const fine = span > 0 && Number.isFinite(span) ? -Math.floor(Math.log10(span / SPAN_STEPS)) : null;
  if (sig === null && fine === null) return null;
  return Math.min(MAX_DECIMALS, Math.max(sig ?? -Infinity, fine ?? -Infinity));
}

const roundTo = (v, d) => (d >= 0 ? Number(v.toFixed(d)) : Math.round(v / 10 ** -d) * 10 ** -d) || 0;   // || 0: no -0

/**
 * Decimals of track value `t` on `scale`: the smallest d from trackDecimals up (cap MAX_DECIMALS) at which the rounded value
 * differs from both neighbouring steps' rounded values and stays inside [min, max]. So every step shows and stores a different
 * number, the ends get more digits exactly where the ease puts the precision, and the middle keeps the span rule. A step that
 * shares its value with a neighbour (a tie stretch) has nothing to tell apart and keeps the span rule.
 */
function stepDecimals(scale, t, raw) {
  const base = trackDecimals(scale, raw);
  if (base === null || !(scale.max > scale.min)) return base;
  const neighbour = (k) => (k < 0 || k > SLIDER_STEPS ? null : valueAt(scale, k));
  const lo = neighbour(t - 1), hi = neighbour(t + 1);
  const shown = (v, k, d) => (k <= 0 ? scale.min : k >= SLIDER_STEPS ? scale.max : roundTo(v, d));
  for (let d = base; d < MAX_DECIMALS; d++) {
    const r = roundTo(raw, d);
    if (r < scale.min || r > scale.max) continue;
    if (lo !== null && lo !== raw && shown(lo, t - 1, d) === r) continue;
    if (hi !== null && hi !== raw && shown(hi, t + 1, d) === r) continue;
    return d;
  }
  return MAX_DECIMALS;
}

/** The decimals a value shown at (or typed near) `scale`'s step nearest to it keeps, or null when no rule applies. */
function decimalsFor(scale, v) {
  if (!scale || typeof scale.toPos !== 'function' || !Number.isFinite(scale.min) || !Number.isFinite(scale.max)) return trackDecimals(scale, v);
  const t = Math.min(SLIDER_STEPS, Math.max(0, Math.round(scale.toPos(v, 'low') * SLIDER_STEPS)));
  return stepDecimals(scale, t, valueAt(scale, t));
}

/**
 * `v` as read off `scale` at the step nearest to it: rounded to that step's decimals (stepDecimals) and clamped to the scale's ends,
 * which are exact (the data's own minimum and maximum, never a number a hair outside). Falls back to 3 significant digits with no
 * usable scale.
 */
export function roundOnTrack(scale, v) {
  if (!Number.isFinite(v)) return v;
  if (scale && Number.isFinite(scale.min) && Number.isFinite(scale.max)) {
    if (v <= scale.min) return scale.min;
    if (v >= scale.max) return scale.max;
  }
  const d = decimalsFor(scale, v);
  if (d === null) return roundSig(v, 3);
  const r = roundTo(v, d);
  return scale && Number.isFinite(scale.min) ? Math.min(scale.max, Math.max(scale.min, r)) : r;
}

/** The value of track value `t` (0..SLIDER_STEPS) on `scale`, as the slider commits it. */
export function valueOnTrack(scale, t) {
  return roundOnTrack(scale, valueAt(scale, t));
}

/** Whether a thumb at track value `t` already stands for the stored value `v` (a redraw then leaves it where the user put it). */
export function thumbHolds(scale, t, v) {
  return !!scale && Number.isFinite(v) && Number.isFinite(Number(t)) && valueOnTrack(scale, t) === v;
}

/**
 * The notch a press in direction `dir` (+1 up, -1 down) takes a limit `v` to, on the slider scale `scale`: `{ t, value }`, or null
 * when there is none (the end is reached, or the column is constant). `count` notches in all (1 for a plain press, 10 for Shift
 * and the Page keys): the first press is the nearest notch whose value lies beyond `v` (so a value between notches snaps to
 * the neighbouring one, a tie stretch is crossed whole), the other `count - 1` follow by index, clamped at the track's ends.
 * Nothing stops at the other limit: a limit outside the data stays until it is stepped back towards the data.
 *
 * `read(t)` is the value a thumb at notch `t` gives (default `valueOnTrack`). A slider whose values are snapped (the point size in 2D
 * has 51 of them over 1001 notches) passes its own: a press then goes to the next notch whose value differs, and `count` presses
 * go to the `count`th distinct value, not the `count`th notch.
 */
export function nextNotch(scale, side, v, dir, count = 1, read = null) {
  if (!scale || !Number.isFinite(v)) return null;
  const at = read || ((k) => valueOnTrack(scale, k));
  const one = (from) => {
    const t0 = Math.round(scale.toPos(from, side) * SLIDER_STEPS);
    if (dir > 0) {
      for (let k = Math.max(0, t0 - 1); k <= SLIDER_STEPS; k++) if (at(k) > from) return k;
    } else {
      for (let k = Math.min(SLIDER_STEPS, t0 + 1); k >= 0; k--) if (at(k) < from) return k;
    }
    return null;
  };
  let t = one(v);
  if (t === null) return null;
  if (!read) {
    t = Math.min(SLIDER_STEPS, Math.max(0, t + (count - 1) * (dir > 0 ? 1 : -1)));
    return { t, value: at(t) };
  }
  for (let i = 1; i < count; i++) {
    const next = one(at(t));
    if (next === null) break;                       // the end: the value stops there
    t = next;
  }
  return { t, value: at(t) };
}

/** Decimals a number is written with (1e-7 and 1.5e-7 included). */
function decimalsOf(x) {
  if (!Number.isFinite(x) || Number.isInteger(x)) return 0;
  const [m, e] = String(x).split('e');
  const d = (m.split('.')[1] || '').length;
  return Math.max(0, d - (e ? Number(e) : 0));
}

/**
 * One step on a linear slider: the next multiple of `step` counted from `min`, beyond `v` in direction `dir` (a value off the grid
 * snaps to the neighbouring multiple, as on the quantile track), `count` multiples in all. The result stays within [min, upper] where
 * `upper` is `typedMax` when it is given (a box may be typed past its slider's `max`: the arrows go on up to it) and else `max`;
 * a value already at an end gives null. Rounded to the decimals of `step` and `min`, so 0.1 steps give 4.9, not 4.9000000000000004.
 * @param {number} v
 * @param {number} dir - +1 up, -1 down
 * @param {number} [count] - multiples to move (1, or 10 for Shift and the Page keys)
 * @param {{min?: number, max?: number, step: number, typedMax?: number}} grid
 * @returns {number|null}
 */
export function gridStep(v, dir, count = 1, { min = 0, max = Infinity, step, typedMax } = {}) {
  if (!Number.isFinite(v) || !(step > 0)) return null;
  const lo = Number.isFinite(min) ? min : 0;
  const hi = Number.isFinite(typedMax) ? typedMax : max;
  const q = (v - lo) / step;
  const r = Math.round(q);
  const onGrid = Math.abs(q - r) < 1e-9;
  // the first press lands on the neighbouring multiple (off the grid: floor + 1 up, ceil - 1 down), the others follow
  const first = dir > 0 ? (onGrid ? r : Math.floor(q)) + 1 : (onGrid ? r : Math.ceil(q)) - 1;
  const end = first + (count - 1) * (dir > 0 ? 1 : -1);
  let value = lo + end * step;
  if (dir > 0) { if (v >= hi) return null; if (value > hi) value = hi; }
  else { if (v <= lo) return null; if (value < lo) value = lo; }
  return Number(value.toFixed(Math.min(12, Math.max(decimalsOf(step), decimalsOf(lo)))));
}

/**
 * `scale` with the notch nearest 0 reading exactly 0 (the reference line's track: 0 is the usual wish, and plain rounding can step over
 * it). A scale that does not contain 0 inside its ends is returned as it is. The notch is the one `toPos(0)` falls in, so a stored 0 stands
 * there and `thumbHolds` is true for it.
 */
export function zeroMagnet(scale) {
  if (!scale || !(scale.min < 0 && scale.max > 0)) return scale;
  const notch = Math.round(scale.toPos(0, 'low') * SLIDER_STEPS);
  return { ...scale, fromPos: (p) => (Math.round(clamp01(p) * SLIDER_STEPS) === notch ? 0 : scale.fromPos(p)), toPos: (v, side) => (v === 0 ? notch / SLIDER_STEPS : scale.toPos(v, side)) };
}

/** The text of a value shown beside `scale` (typed, restored or automatic): rounded as roundOnTrack, never clamped. */
export function formatOnTrack(scale, v) {
  const n = Number(v);
  if (!Number.isFinite(n)) return '';
  const d = decimalsFor(scale, n);
  return String(d === null ? roundSig(n, 3) : roundTo(n, d));
}

/** The 0..SLIDER_STEPS track value showing `v` on `scale`. */
export function trackValue(scale, v, side) {
  return Math.round(scale.toPos(v, side) * SLIDER_STEPS);
}

/** The value at track value `t` (0..SLIDER_STEPS) on `scale`. */
export function valueAt(scale, t) {
  return scale.fromPos(Number(t) / SLIDER_STEPS);
}

/** Default number of values a quantile scale keeps. */
export const QUANTILE_SAMPLE = 100000;

/**
 * The sorted finite values of `values` (an Array or typed array), at most
 * about `maxSample` of them: an even stride through the data when it is
 * longer, plus its exact minimum and maximum, so the scale's ends are the
 * data's ends. `transform` (e.g. Math.abs) is applied to each value first.
 */
export function sortedSample(values, maxSample = QUANTILE_SAMPLE, transform = null) {
  const n = values ? values.length : 0;
  // null and '' are missing values in a plain Array (Number() would make them 0)
  const typed = ArrayBuffer.isView(values);
  const read = (i) => {
    let v = values[i];
    if (!typed) { if (v === null || v === undefined || v === '') return NaN; v = Number(v); }
    return transform ? transform(v) : v;
  };
  let lo = Infinity, hi = -Infinity, finite = 0;
  for (let i = 0; i < n; i++) {
    const v = read(i);
    if (v - v !== 0) continue;           // NaN or +-Infinity
    finite++;
    if (v < lo) lo = v;
    if (v > hi) hi = v;
  }
  if (finite === 0) return new Float64Array(0);
  const stride = Math.max(1, Math.floor(n / maxSample));
  const out = stride > 1 ? [lo, hi] : [];
  for (let i = 0; i < n; i += stride) {
    const v = read(i);
    if (v - v === 0) out.push(v);
  }
  const sorted = Float64Array.from(out).sort();
  if (stride === 1 || sorted.length < 3) return sorted;
  // the exact ends were added to the stride sample: an end that is also on the stride must not appear twice
  const from = sorted[0] === sorted[1] ? 1 : 0;
  const to = sorted[sorted.length - 1] === sorted[sorted.length - 2] ? sorted.length - 1 : sorted.length;
  return from === 0 && to === sorted.length ? sorted : sorted.subarray(from, to);
}

/** Largest share of the track one repeated value may hold. */
export const TIE_SHARE = 0.02;

/**
 * `q` (sorted) with every run of equal values cut to at most `cap` copies,
 * the largest cap under which no run is more than `share` of the result.
 * Continuous values have no runs and pass unchanged; the zeros of a sparse
 * gene do. Without this, a gene expressed in 1% of cells would read 0 over
 * 99% of the track: the low-end problem again, in quantile space.
 */
export function capTies(q, share = TIE_SHARE) {
  const runs = [];
  let longest = 0;
  for (let i = 0; i < q.length;) {
    let j = i + 1;
    while (j < q.length && q[j] === q[i]) j++;
    runs.push(j - i);
    longest = Math.max(longest, j - i);
    i = j;
  }
  // cap = share * sum(min(run, cap)) has one fixed point; iterate down to it
  let cap = q.length;
  for (;;) {
    let kept = 0;
    for (const r of runs) kept += Math.min(r, cap);
    const next = Math.max(1, Math.floor(share * kept));
    if (next >= cap) break;
    cap = next;
  }
  if (cap >= longest) return q;
  const out = [];
  let i = 0;
  for (const r of runs) {
    for (let k = 0; k < Math.min(r, cap); k++) out.push(q[i]);
    i += r;
  }
  return Float64Array.from(out);
}

/**
 * Track position -> quantile position: the share of values one step passes is a triangle over the track,
 * 0 at both ends and 2 in the middle, so the ends are shallow and the median stays at the middle.
 */
export const END_EASE = Object.freeze({
  fromPos: (t) => { t = clamp01(t); return t <= 0.5 ? 2 * t * t : 1 - 2 * (1 - t) * (1 - t); },
  toPos: (u) => { u = clamp01(u); return u <= 0.5 ? Math.sqrt(u / 2) : 1 - Math.sqrt((1 - u) / 2); }
});

/**
 * `q` (sorted, tie-capped) with a run of equal values touching either end cut to at most `share` of the track under
 * `ease`: `floor(ease.fromPos(share) * (q.length - 1))` copies, at least one. Interior runs are not touched.
 * Under END_EASE a run at an end holds a far larger part of the track than the same run in the middle.
 */
export function capEndTies(q, ease, share = TIE_SHARE) {
  const m = q.length;
  if (m < 3 || q[0] === q[m - 1]) return q;
  const keep = Math.max(1, Math.floor(ease.fromPos(share) * (m - 1)));
  let lo = 1, hi = 1;
  while (lo < m && q[lo] === q[0]) lo++;
  while (hi < m && q[m - 1 - hi] === q[m - 1]) hi++;
  if (lo <= keep && hi <= keep) return q;
  const out = [];
  for (let i = 0; i < m; i++) {
    if (i >= keep && i < lo) continue;                    // surplus copies of the low-end run
    if (i < m - keep && i >= m - hi) continue;            // surplus copies of the high-end run
    out.push(q[i]);
  }
  return Float64Array.from(out);
}

/**
 * A quantile scale over the values: position p is the p-quantile, linear
 * between neighbouring sorted values. Returns null when no value is finite.
 *
 * The track position is first eased (`ease`, END_EASE by default): the track is finer towards both ends.
 * `ease: null` is the even percentile track of 0.3.0 to 0.8.4.
 *
 * Tied values (e.g. the zeros of a sparse gene) hold a stretch of the
 * track, at most TIE_SHARE of it (capTies). `toPos(v, 'low')` puts the thumb at the stretch's left end and
 * `toPos(v, 'high')` at its right end, so a min thumb at the data minimum
 * sits at the left of the track and a max thumb at the maximum at the right.
 * `constant` is true when every value is the same.
 */
export function quantileScale(values, { maxSample = QUANTILE_SAMPLE, transform = null, ease = END_EASE } = {}) {
  let q = capTies(sortedSample(values, maxSample, transform));
  if (ease) q = capEndTies(q, ease);
  const m = q.length;
  if (m === 0) return null;
  const last = m - 1;
  return {
    min: q[0], max: q[last], constant: q[0] === q[last], size: m,
    fromPos(p) {
      p = ease ? ease.fromPos(p) : clamp01(p);
      if (last === 0) return q[0];
      const h = p * last, i = Math.floor(h);
      if (i >= last) return q[last];
      const f = h - i;
      return f === 0 || q[i] === q[i + 1] ? q[i] : q[i] + f * (q[i + 1] - q[i]);
    },
    toPos(v, side = 'low') {
      const u = rawToPos(v, side);
      return ease ? ease.toPos(u) : u;
    }
  };
  function rawToPos(v, side) {
    if (last === 0) return side === 'high' ? 1 : 0;
    if (!(v >= q[0])) return 0;
    if (v > q[last]) return 1;
    // first index with q[i] >= v
    let a = 0, b = last;
    while (a < b) { const c = (a + b) >> 1; if (q[c] < v) a = c + 1; else b = c; }
    if (q[a] === v) {
      if (side !== 'high') return a / last;
      let e = a + 1, f = m;            // first index with q[i] > v
      while (e < f) { const c = (e + f) >> 1; if (q[c] > v) f = c; else e = c + 1; }
      return (e - 1) / last;
    }
    return (a - 1 + (v - q[a - 1]) / (q[a] - q[a - 1])) / last;
  }
}

/**
 * The min thumb of a colour scale centred at 0: the mirror of `absScale`
 * (a quantile scale of |value|). The track runs from -max|value| on the
 * left to 0 on the right, so the min thumb at position 1 - p shows exactly
 * minus what the max thumb shows at p.
 */
export function mirroredScale(absScale) {
  return {
    min: -absScale.max, max: -absScale.min, constant: absScale.constant,
    fromPos: (p) => { const v = absScale.fromPos(1 - clamp01(p)); return v === 0 ? 0 : -v; },
    toPos: (v, side = 'low') => 1 - absScale.toPos(-v, side === 'high' ? 'low' : 'high')
  };
}

/**
 * The track scales of a colour range's two thumbs, `{ min, max }`, with an optional centre.
 *
 * Without a centre one quantile scale serves both thumbs. With a centre `c` the Max thumb runs over `c + |v - c|`
 * (a quantile scale of the distance from `c`) and the Min thumb is its mirror, so the min thumb at position 1 - p
 * shows exactly as far below `c` as the max thumb at p shows above it. Centre 0 is the Cell Plot's "Center at 0".
 * The thumbs do not follow each other: a limit left automatic follows the set one through the draw, not here.
 * Returns null when no value is finite.
 * @param {ArrayLike<number>} values
 * @param {number|null} [center]
 */
export function colorTrackScales(values, center = null) {
  if (center == null || !Number.isFinite(center)) {
    const scale = quantileScale(values);
    return scale && { min: scale, max: scale };
  }
  const c = center;
  const abs = quantileScale(values, { transform: (v) => Math.abs(v - c) });
  if (!abs) return null;
  if (c === 0) return { min: mirroredScale(abs), max: abs };
  return {
    min: {
      min: c - abs.max, max: c - abs.min, constant: abs.constant,
      fromPos: (p) => c - abs.fromPos(1 - clamp01(p)),
      toPos: (v, side = 'low') => 1 - abs.toPos(c - v, side === 'high' ? 'low' : 'high')
    },
    max: {
      min: c + abs.min, max: c + abs.max, constant: abs.constant,
      fromPos: (p) => c + abs.fromPos(p),
      toPos: (v, side = 'low') => abs.toPos(v - c, side)
    }
  };
}

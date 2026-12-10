/**
 * The per-point arrays of the Cell and Gene Plot's point traces (x, y, z, text, customdata, hovertext, marker.color) pair by POSITION.
 * Any two of them written under different masks, or cut to different lengths, put values on the wrong points: wrong colours, wrong
 * positions. This module holds the one rule that keeps them whole: a trace's arrays are written under one mask (identified by a
 * signature the figure remembers), a lone write is allowed only under the same mask, and a trace whose arrays disagree is reported.
 */

export const SORTED_ATTRS = ['x', 'y', 'z', 'text', 'customdata', 'hovertext', 'marker.color'];

/** One per-point attribute of a trace by its Plotly name. */
export function pointAttr(trace, attr) {
  return attr === 'marker.color' ? (trace.marker && trace.marker.color) : trace[attr];
}

/**
 * Whether a mask drops any point (null: none). The rule for whether a drawn point trace is cut: it always holds the points with no x, y or z.
 * Categorical colour is the exception (plot-make.js createPlot): its traces are written by name, so a point with no axis value stays in its trace.
 */
export function maskDrops(indexMask) {
  if (!indexMask) return false;
  for (let i = 0; i < indexMask.length; i++) if (!indexMask[i]) return true;
  return false;
}

/**
 * The identity of a mask: the number of points kept and a hash of which; 'all' when it drops none (the trace holds every point).
 */
export function maskSignature(indexMask) {
  if (!maskDrops(indexMask)) return 'all';
  let h = 2166136261, kept = 0;
  for (let i = 0; i < indexMask.length; i++) {
    if (indexMask[i]) { kept++; h = Math.imul(h ^ (i + 1), 16777619); }
  }
  return `${kept}:${(h >>> 0).toString(16)}`;
}

/** The number of points a mask signature keeps, of `n` points ('all' keeps n). */
function keptBy(signature, n) {
  return signature === 'all' ? n : Number(String(signature).split(':')[0]);
}

/** '' when the figure's one point trace has as many points as the mask `signature` keeps (undefined: nothing recorded), else what is wrong. */
export function countMismatch(gd, signature, n) {
  const t = gd.data && gd.data[0];
  if (signature === undefined || !t || !list(t.customdata)) return '';
  const kept = keptBy(signature, n);
  return t.customdata.length === kept ? '' : `${t.customdata.length} points drawn, the mask kept ${kept}`;
}

const drawnUnder = new WeakMap();
/** Remember the mask a figure's single point trace was written under (undefined: no single trace to keep). */
export function noteMask(gd, signature) {
  if (signature === undefined) drawnUnder.delete(gd); else drawnUnder.set(gd, signature);
}
/** The mask the figure's point trace was written under, or undefined. */
export function drawnMask(gd) { return drawnUnder.get(gd); }

const list = (a) => Array.isArray(a) || (ArrayBuffer.isView(a) && !(a instanceof DataView));

/** The per-point arrays of a trace that do not have the trace's length (its customdata's): [{ attr, length, expected }]. */
export function misalignedArrays(trace) {
  if (!trace || trace.mode !== 'markers' || !list(trace.customdata)) return [];
  const n = trace.customdata.length;
  const bad = [];
  for (const attr of SORTED_ATTRS) {
    const arr = pointAttr(trace, attr);
    if (list(arr) && arr.length !== n) bad.push({ attr, length: arr.length, expected: n });
  }
  return bad;
}

/** What a figure's point traces say is out of step, one entry per trace; '' when every trace is whole. */
export function misalignedReport(gd) {
  const lines = [];
  for (const [i, t] of (gd && gd.data ? gd.data : []).entries()) {
    const bad = misalignedArrays(t);
    if (bad.length) lines.push(`trace ${i} ${t.name}: ${bad.map(b => `${b.attr} ${b.length} of ${b.expected}`).join(', ')}`);
  }
  return lines.join('; ');
}

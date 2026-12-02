/**
 * Drops the selection shapes of a plot that enclose nothing.
 *
 * Plotly keeps a lasso or box selection as a shape in `layout.selections`, and a shape can be edited by dragging its
 * vertex. A path of one or two points (a lasso of two points, a box dragged onto its own corner) selects nothing, and
 * Plotly's `castMultiPolygon` (components/selections/select.js, run by every later redraw that re-selects, such as any
 * restyle) reads `a[3][1]` of such a polygon and throws "Cannot read properties of undefined (reading '1')". The shape is
 * removed as soon as it is stored, before the next redraw reads it.
 */

const POINT = /[ML]\s*(-?[\d.]+(?:e[-+]?\d+)?)[\s,]+(-?[\d.]+(?:e[-+]?\d+)?)/gi;

/** The number of distinct points of an SVG path of M and L commands. */
export function pathPointCount(path) {
  const seen = new Set();
  if (typeof path !== 'string') return 0;
  for (const m of path.matchAll(POINT)) seen.add(`${m[1]},${m[2]}`);
  return seen.size;
}

/** Whether a selection shape encloses nothing (a path of fewer than three distinct points). */
export function isEmptySelection(selection) {
  return !!selection && selection.type === 'path' && pathPointCount(selection.path) < 3;
}

/**
 * Removes the empty selection shapes of the plot, with one relayout; resolves to the number removed.
 * @param {object} gd - the Plotly graph div
 * @param {object} Plotly
 */
export async function dropEmptySelections(gd, Plotly = window.Plotly) {
  const all = gd && gd.layout && gd.layout.selections;
  if (!Array.isArray(all) || !all.some(isEmptySelection)) return 0;
  const kept = all.filter((s) => !isEmptySelection(s));
  await Plotly.relayout(gd, { selections: kept });
  return all.length - kept.length;
}

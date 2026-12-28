/**
 * A zoom under Equal aspect is the user's: its centre and its data units per pixel. The ranges that show it in a plot of another size are
 * the page's: they are drawn and not stored, so a window, a divider or a side panel that makes a plot wider or narrower changes no view
 * (no entry in the history, no other link). Only a zoom or pan of the user's is stored (plot-make-helper.js attachViewportTracking).
 *
 * The page remembers, for a panel and a stored zoom, the centre and scale it was made with, or first drawn whole with (a link, a panel set),
 * and what of it is drawn now: a redraw, a panel built anew and a step back onto that zoom show it as it was. In memory alone: no view,
 * address or panel set holds it, and after a reload the stored rectangle is drawn whole.
 */
import { DataManager } from '../../data-manager.js';

const ASKED = new WeakMap();    // graph -> the ranges the page asked for, whose relayout event has not come yet
const MADE = new Map();         // dataset, panel, stored zoom and the axes' directions -> { zoom (equalAspectZoom), outer: [width, height], drawn: {xrange, yrange} | null }
const REMEMBERED = 200;

const outerOf = (fl) => [fl.width, fl.height];
/** Null without Equal aspect: there the rectangle counts, as it is stored. */
const keyOf = ({ id, viewport2D: v, equalAspect, flipX, flipY }) => (id && v && equalAspect
  ? JSON.stringify([DataManager.getCurrentDataset(), id, v.axes, v.xrange, v.yrange, !!flipX, !!flipY]) : null);
const made = (settings) => MADE.get(keyOf(settings));
function remember(settings, note) {
  const key = keyOf(settings);
  if (!key) return;
  MADE.delete(key);
  MADE.set(key, note);
  if (MADE.size > REMEMBERED) MADE.delete(MADE.keys().next().value);
}

/**
 * The zoom drawn on a 2D graph with Equal aspect (y anchored to x): the
 * centre and the data units per pixel of each axis, at the size it has.
 * Null when Equal aspect is off, an axis is fitted, or an axis holds text.
 * @param {Object} fl - the graph's _fullLayout
 * @returns {{centre: number[], perPixel: number[], size: number[]}|null}
 */
export function equalAspectZoom(fl) {
  const x = fl && fl.xaxis, y = fl && fl.yaxis;
  if (!x || !y || y.scaleanchor !== 'x' || x.autorange || y.autorange) return null;
  if (x.type !== 'linear' || y.type !== 'linear' || !x._length || !y._length) return null;
  if (!Array.isArray(x.range) || !Array.isArray(y.range)) return null;
  return {
    centre: [(x.range[0] + x.range[1]) / 2, (y.range[0] + y.range[1]) / 2],
    perPixel: [(x.range[1] - x.range[0]) / x._length, (y.range[1] - y.range[0]) / y._length],
    size: [x._length, y._length]
  };
}

/**
 * The ranges that show `zoom` at the size the graph has now: the same centre
 * and units per pixel, so only the extent shown grows or shrinks with the plot,
 * and the size it had gives back the ranges it had. Null when nothing changed.
 * @param {Object|null} zoom - from equalAspectZoom, before the resize
 * @param {Object} fl - the graph's _fullLayout, after it
 * @returns {Object|null} relayout keys
 */
export function rangesForSize(zoom, fl) {
  const x = fl && fl.xaxis, y = fl && fl.yaxis;
  if (!zoom || !x || !y || y.scaleanchor !== 'x' || !x._length || !y._length) return null;
  if (Math.abs(x._length - zoom.size[0]) < 1 && Math.abs(y._length - zoom.size[1]) < 1) return null;
  // perPixel is negative on a flipped axis, so the span keeps running the same way
  const span = (i, length) => [zoom.centre[i] - zoom.perPixel[i] * length / 2, zoom.centre[i] + zoom.perPixel[i] * length / 2];
  return { 'xaxis.range': span(0, x._length), 'yaxis.range': span(1, y._length) };
}

/**
 * The page is about to draw `keys` on the graph: a relayout event is told from the user's by the ranges asked for here. Every relayout of
 * the page's own that names both ranges goes through it.
 */
export function askForSize(gd, keys) {
  if (keys && keys['xaxis.range'] && keys['yaxis.range']) ASKED.set(gd, [...(ASKED.get(gd) || []), JSON.stringify([keys['xaxis.range'], keys['yaxis.range']])]);
  return keys;
}

/**
 * A relayout event of the page's own: what it drew is noted, the stored zoom stays.
 * @param {HTMLElement} gd
 * @param {Object} settings
 * @param {Object} eventData - the plotly_relayout event
 * @returns {boolean} false for a zoom or pan of the user's, however small: it is told by who asked, not by how far it moved
 */
export function drawnForSize(gd, settings, eventData) {
  const x = eventData['xaxis.range'], y = eventData['yaxis.range'], fl = gd._fullLayout;
  const asked = ASKED.get(gd) || [], at = asked.indexOf(JSON.stringify([x, y]));
  if (at < 0) return false;
  ASKED.set(gd, asked.slice(at + 1));
  if (!settings.viewport2D) return false;
  const size = [fl.xaxis._length, fl.yaxis._length], note = gd.__azZoom && made(settings);
  if (note) remember(settings, { zoom: { ...note.zoom, size }, outer: outerOf(fl), drawn: { xrange: [...x], yrange: [...y] } });
  if (gd.__azZoom) gd.__azZoom = { ...gd.__azZoom, size };
  return true;
}

/**
 * The zoom drawn on the graph, noted as its own (`gd.__azZoom`): of the user's hand (`byHand`), or as a graph has been drawn. There the note
 * that stands holds: a graph of another size than it was last drawn at gets the relayout keys that show it at that centre and scale.
 * @returns {Object|null} the keys, asked for
 */
export function noteZoom(gd, settings, byHand = false) {
  const fl = gd._fullLayout, zoom = settings.viewport2D && !settings.z ? equalAspectZoom(fl) : null;
  const note = zoom && !byHand ? made(settings) : null;
  gd.__azZoom = note ? { ...note.zoom, size: zoom.size } : zoom;      // a legend that takes room at the same outer size: no new scale
  if (zoom && !note) remember(settings, { zoom, outer: outerOf(fl), drawn: null });
  if (!note || outerOf(fl).every((length, i) => Math.abs(length - note.outer[i]) < 1)) return null;
  gd.__azZoom = note.zoom;
  return askForSize(gd, rangesForSize(note.zoom, fl));
}

/** The keys that show the stored zoom on this graph with the centre and scale noted for it, asked for; null where none is. For a step onto it. */
export function zoomAsMade(gd, settings) {
  const note = made(settings), keys = note && rangesForSize({ ...note.zoom, size: [0, 0] }, gd._fullLayout);
  if (keys) gd.__azZoom = note.zoom;
  return askForSize(gd, keys || null);
}

/** The ranges ({xrange, yrange}) a draw starts from: as this zoom was drawn last, else as it is stored. */
export const zoomAsDrawn = (settings) => (made(settings) || {}).drawn || settings.viewport2D;

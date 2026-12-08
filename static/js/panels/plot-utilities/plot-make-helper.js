import { DataManager } from '../../data-manager.js';
import { plotlyText } from '../../utils/escape-html.js';
import { RemoteNames } from '../../utils/remote-names.js';
import { trackHover } from '../../utils/hover-copy.js';
import { recordCameraOnRelease } from '../../utils/scene-camera.js';
import { roundedRange, roundCamera } from '../../utils/view-rounding.js';
import { greyMarker, styleArea } from '../../utils/point-style.js';
import { plotArea } from '../../utils/view-point-style.js';
import { scaleBar, replaceScaleBar, SCALE_BAR } from './plot-options.js';
import { categoricalColours } from '../../utils/categorical-colours.js';
import { proxyMarkerSize } from '../../utils/legend-options.js';
import { isProviderType, settingTitle } from '../../utils/source-registry.js';
import { axisOrder } from './grouping-look.js';
import { POINT_SIZE_RANGE } from '../../utils/slider-scales.js';
import { grouped, frequencyRanks, groupOf, groupLegendName, colourGroupKey } from '../../utils/categories.js';

import { takeAt, isList } from '../../utils/take-at.js';
/**
 * Generates a Plotly layout configuration based on the provided settings.
 *
 * @param {Object} settings - The settings object containing configuration for axes and grid.
 *   Expected structure:
 *     settings = {
 *       showGrid: boolean,
 *       pointSize: number,           // (optional, used elsewhere)
 *       x: { type: string, key: string, column?: string },
 *       y: { type: string, key: string, column?: string },
 *       z: { type: string, key: string, column?: string }  // Optional; if present, generate a 3D layout.
 *       viewport2D: { xrange: Array, yrange: Array },      // Optional; if present, restore 2D viewport
 *       viewport3D: { eye: Object, up: Object, center: Object } // Optional; if present, restore 3D camera position
 *     }
 *
 * @returns {Object} layout - The Plotly layout configuration.
 */
/**
 * Equal aspect: one unit on x is as long as one on y (settings.equalAspect,
 * kept in panel configs and links), so spatial coordinates are not
 * stretched to the tile's shape. In 3D the scene takes the data's own
 * proportions (`aspectmode: 'data'`: each axis as long as its range, so a
 * range the user set or a Hide NaN pin is respected); without it Plotly's
 * default draws a cube once the ranges differ by more than 4 to 1.
 * @returns {Object} relayout keys
 */
export function aspectUpdate(settings) {
  const on = !!settings.equalAspect;
  // 'auto' says so, where null would let Plotly keep the ratio it computed and read it back as a manual one
  if (settings.z) return { 'scene.aspectmode': on ? 'data' : 'auto' };
  return { 'yaxis.scaleanchor': on ? 'x' : null, 'yaxis.scaleratio': on ? 1 : null };
}

/**
 * Flipped axes (settings.flipX, settings.flipY; a view setting, per plot, kept in panel configs
 * and links): an axis that runs the other way, for spatial data that is read with y growing
 * downwards. 2D here; the 3D scene's are isSceneFlipped.
 * @param {Object} settings
 * @param {'x'|'y'} axis
 * @returns {boolean}
 */
export function isFlipped(settings, axis) {
  return !!settings && !settings.z && settings[axis === 'x' ? 'flipX' : 'flipY'] === true;
}

/**
 * Whether an axis of the 3D scene runs backwards (settings.flipX, flipY and, only there, flipZ): the same setting as the 2D flip,
 * on scene.xaxis, scene.yaxis and scene.zaxis.
 * @param {Object} settings
 * @param {'x'|'y'|'z'} axis
 * @returns {boolean}
 */
export function isSceneFlipped(settings, axis) {
  return !!settings && !!settings.z && settings[`flip${axis.toUpperCase()}`] === true;
}

/** Plotly's autorange for a scene axis: 'reversed' fits the data and runs the axis backwards. */
export function sceneAutorange(settings, axis) {
  return isSceneFlipped(settings, axis) ? 'reversed' : true;
}

/** Plotly's autorange for an axis: 'reversed' fits the data and runs the axis backwards. */
export function autorangeValue(settings, axis) {
  return isFlipped(settings, axis) ? 'reversed' : true;
}

/**
 * A numeric axis range, ordered the way the axis runs: low to high, or high to low when flipped.
 * Anything else (text or date ranges, a missing range) is returned as it is.
 */
export function orientRange(range, flipped) {
  if (!Array.isArray(range) || range.length !== 2 || !range.every(v => typeof v === 'number' && Number.isFinite(v))) return range;
  const lo = Math.min(range[0], range[1]), hi = Math.max(range[0], range[1]);
  return flipped ? [hi, lo] : [lo, hi];
}

/** Whether an event's or a layout's autorange value means "fitted" (true, or 'reversed'). */
export function isAutorange(v) {
  return v === true || v === 'reversed';
}

/**
 * The relayout that makes a drawn 2D graph run the way the settings say, after a flip was switched:
 * a fitted axis is fitted again (reversed or not), a zoomed one keeps its zoom with its ends swapped.
 * @param {Object} settings
 * @param {Object} fl - the graph's _fullLayout
 * @returns {Object} relayout keys
 */
export function flipRelayout(settings, fl) {
  const update = {};
  const scene = !!settings.z;
  for (const axis of scene ? ['x', 'y', 'z'] : ['x', 'y']) {
    const ax = scene ? fl && fl.scene && fl.scene[`${axis}axis`] : fl && fl[`${axis}axis`];
    if (!ax) continue;
    const prefix = scene ? `scene.${axis}axis` : `${axis}axis`;
    const flipped = scene ? isSceneFlipped(settings, axis) : isFlipped(settings, axis);
    const oriented = orientRange(ax.range, flipped);
    if (isAutorange(ax.autorange) || !Array.isArray(ax.range)) {
      update[`${prefix}.autorange`] = flipped ? 'reversed' : true;
      // Plotly keeps the direction a range already has when it fits with `true`: turn it first (a 3D scene's autorange alone does it, and a range
      // given with it would end the fit)
      if (Array.isArray(ax.range) && !scene) update[`${prefix}.range`] = oriented;
    } else {
      update[`${prefix}.range`] = oriented;
    }
  }
  return update;
}

/**
 * An axis title: the user's own (Plot Options, or a view link's
 * xaxisTitle / yaxisTitle / zaxisTitle), else type.key.column. As Plotly's text: the names in it
 * are text, not Plotly's tags (utils/escape-html.js).
 */
export function axisTitle(settings, axis) {
  const custom = settings[`${axis}axisTitle`];
  if (custom) return plotlyText(custom);
  const a = settings[axis];
  // a provider's source (a gene score) is named by its entity's title, not by the panel id it is stored under
  if (isProviderType(a.type)) return plotlyText(settingTitle(a, ' · '));
  return plotlyText(`${a.type}.${a.key}` + (a.column ? `.${a.column}` : ''));
}

/**
 * The Plotly axis type a loaded series needs: text (categorical, string) is
 * drawn on a category axis, everything else on a linear one. Set on every draw:
 * left to Plotly's own guess, an axis keeps the type it was first given when
 * the graph is redrawn in place, and numbers switched onto a text axis were
 * drawn as categories (and the reverse) until the page was reloaded.
 * @param {{type?: string}|null|undefined} series - as loadAxisData returns it
 * @returns {'category'|'linear'}
 */
export function axisKind(series) {
  const t = series && series.type;
  return t === 'categorical' || t === 'string' ? 'category' : 'linear';
}

/**
 * Which fields are on the axes. A kept zoom or axis range belongs to these
 * fields only: on others it is a range of different values.
 * @param {Object} settings
 * @returns {string}
 */
export function axesSignature(settings) {
  return ['x', 'y', 'z'].map((axis) => {
    const f = settings[axis];
    return f ? `${f.type}.${f.key}.${f.column || ''}` : '-';
  }).join('|');
}

/**
 * Whether the 2D zoom in `settings.viewport2D` was made on the fields now on
 * the axes. A zoom without a record of its fields (an older saved view) counts.
 */
export function viewportFitsAxes(settings) {
  const v = settings.viewport2D;
  return !!v && (v.axes === undefined || v.axes === axesSignature(settings));
}

/**
 * A 2D zoom saved before views recorded their fields (no `axes`): kept, and
 * recorded as made on the fields now on the axes, if it overlaps their extent
 * (the box around all their values, whichever points are hidden); dropped if
 * it does not. Such a zoom made on the spatial coordinates (thousands) and
 * saved with the UMAP on the axes showed no cell at all.
 * @param {Object} settings
 * @param {Object} data - holds the loaded series x, y
 */
export function adoptUnrecordedViewport(settings, data) {
  const v = settings.viewport2D;
  if (!v || v.axes !== undefined || settings.z) return;
  const xs = data && data.x && data.x.values, ys = data && data.y && data.y.values;
  // text axes have ranges in category positions, not values: left as they are
  if (!xs || !ys || axisKind(data.x) === 'category' || axisKind(data.y) === 'category') return;
  const overlaps = (range, values) => {
    if (!Array.isArray(range)) return true;
    let lo = Infinity, hi = -Infinity;
    for (const value of values) {
      if (typeof value === 'number' && Number.isFinite(value)) { if (value < lo) lo = value; if (value > hi) hi = value; }
    }
    if (lo === Infinity) return true;      // nothing to measure against
    return Math.min(range[0], range[1]) <= hi && Math.max(range[0], range[1]) >= lo;
  };
  settings.viewport2D = overlaps(v.xrange, xs) && overlaps(v.yrange, ys)
    ? { ...v, axes: axesSignature(settings) } : null;
}

/**
 * The uirevision of an axis: Plotly keeps the range the user zoomed to while
 * it stays the same. In 2D both axes are one view, revised with the fields
 * of both: a zoom kept on the axis whose field did not change held the other
 * to its span under Equal aspect, and left the new field's points out of view.
 * In 3D the camera is the view, and each axis is revised with its own field.
 */
function axisRevision(settings, axis, kind, revision) {
  const f = settings[axis];
  const fields = settings.z ? `${f.type}.${f.key}.${f.column || ''}` : axesSignature(settings);
  return `${revision}|${fields}|${kind}`;
}

/**
 * Give each axis the type of its series, and a revision that changes with its
 * field, so the range the user zoomed to on one field is not kept on another.
 * What stays as is: the 3D camera, the legend, a zoom while the fields are the same.
 * @param {Object} layout - from createLayout (2D xaxis/yaxis, or scene)
 * @param {Object} settings
 * @param {Object} data - holds the loaded series x, y, z
 * @param {string} revision - the uirevision of the plot (its dataset)
 */
export function applyAxisKinds(layout, settings, data, revision) {
  for (const axis of ['x', 'y', 'z']) {
    if (!settings[axis]) continue;
    const target = settings.z ? layout.scene && layout.scene[`${axis}axis`] : layout[`${axis}axis`];
    if (!target) continue;
    // no series (large-plot mode builds its layout before it has loaded any): numbers
    target.type = axisKind(data && data[axis]);
    // a grouping's groups lie in the grouping's order (grouping-look.js axisOrder), not in the order the cells first show them
    const order = target.type === 'category' ? axisOrder(data[axis]) : null;
    if (order) { target.categoryorder = 'array'; target.categoryarray = order; }
    else if (target.categoryorder === 'array') { delete target.categoryorder; delete target.categoryarray; }
    target.uirevision = axisRevision(settings, axis, target.type, revision);
  }
}

/** Radius (px) of the largest marker a normal plot can draw: the Size slider's maximum. The one marker term of the fit; the focus marker and Not-in-table points are left out. */
export const FIT_RADIUS = POINT_SIZE_RANGE.max / 2;

/**
 * The extent of all the points of a series, for the fit: [lo, hi] over its finite values (a category axis: its categories
 * at 0 .. n-1). Not reduced by Hide NaN, Hide Outliers, a table filter or a legend click.
 * @param {?Object} series - {values, type}
 * @returns {?{lo: number, hi: number, category: boolean}} null when no value is finite
 */
export function fitExtent(series) {
  const values = series && series.values;
  if (!values || typeof values.length !== 'number') return null;
  if (axisKind(series) === 'category') {
    const seen = new Set();
    for (let i = 0; i < values.length; i++) {
      const v = values[i];
      if (v !== null && v !== undefined && !(typeof v === 'number' && Number.isNaN(v))) seen.add(v);
    }
    return seen.size ? { lo: 0, hi: seen.size - 1, category: true } : null;
  }
  let lo = Infinity, hi = -Infinity;
  for (let i = 0; i < values.length; i++) {
    const v = values[i];
    if (typeof v === 'number' && Number.isFinite(v)) { if (v < lo) lo = v; if (v > hi) hi = v; }
  }
  return lo === Infinity ? null : { lo, hi, category: false };
}

/** The extents of a 2D plot's axes: {x, y}, each as fitExtent gives it. Kept on the graph (gd.__azExtent), so no later call scans the points again. */
export function fitExtents(data) {
  return data ? { x: fitExtent(data.x), y: fitExtent(data.y) } : { x: null, y: null };
}

/**
 * The margin (data units) on each side of an axis' extent: 5% of the span, or the radius of the largest marker in px when that
 * is more, for an axis of `length` px. Only the plot area decides, never the current point size: 22 R <= L is the normal case
 * and costs no pixel of thought. A plot as small as the marker (L <= 2R + 20) has no sensible margin: 5%.
 * @param {number} span - hi - lo
 * @param {number} length - the axis length in px (unknown or not positive: 5%)
 * @param {number} [radius]
 */
export function fitMargin(span, length, radius = FIT_RADIUS) {
  const base = 0.05 * span;
  if (!(length > 0) || 22 * radius <= length || length <= 2 * radius + 20) return base;
  return radius * span / (length - 2 * radius);
}

/**
 * The range a fitted axis shows: its extent widened by the margin on each side (a category axis: by half a category at least).
 * @param {?{lo: number, hi: number, category: boolean}} extent
 * @param {number} [length] - axis length in px
 * @returns {?number[]} [min, max]
 */
export function fitBounds(extent, length) {
  if (!extent) return null;
  const span = extent.hi - extent.lo;
  let m;
  if (extent.category) m = Math.max(0.5, fitMargin(span, length));
  else m = span > 0 ? fitMargin(span, length) : (Math.abs(extent.lo) * 0.05 || 0.5);
  return [extent.lo - m, extent.hi + m];
}

/**
 * The relayout keys that give a 2D plot its bounds; null clears an axis with no finite value.
 * @param {{x: ?Object, y: ?Object}} extents - fitExtents
 * @param {{x: number, y: number}} [lengths] - the axis lengths in px, when known
 * @returns {Object} relayout keys
 */
export function fitKeys(extents, lengths) {
  const out = {};
  for (const axis of ['x', 'y']) {
    const bounds = fitBounds(extents && extents[axis], lengths && lengths[axis]);
    out[`${axis}axis.autorangeoptions.minallowed`] = bounds ? bounds[0] : null;
    out[`${axis}axis.autorangeoptions.maxallowed`] = bounds ? bounds[1] : null;
  }
  return out;
}

/** The lengths (px) of a drawn graph's 2D axes, or undefined. */
export function axisLengths(gd) {
  const fl = gd && gd._fullLayout;
  return fl && fl.xaxis && fl.yaxis ? { x: fl.xaxis._length, y: fl.yaxis._length } : undefined;
}

/**
 * The axis lengths a resize to the graph's container size will give: the size the container has now less the margins the graph
 * has (as preFit works out the automatic point style). Plotly narrows a margin that no longer fits, and syncBounds corrects the
 * bounds then.
 * @param {HTMLElement} gd
 * @returns {?{x: number, y: number}}
 */
export function predictedLengths(gd) {
  const s = gd && gd._fullLayout && gd._fullLayout._size;
  if (!s || typeof window === 'undefined' || !window.getComputedStyle) return null;
  const style = window.getComputedStyle(gd);
  const width = parseFloat(style.width) || gd.clientWidth || 0;
  const height = parseFloat(style.height) || gd.clientHeight || 0;
  return width > 0 && height > 0 ? { x: width - s.l - s.r, y: height - s.t - s.b } : null;
}

/**
 * Put the bounds of the points (fitBounds, for a plot area of unknown size: 5%) on the 2D axes of a layout.
 * @param {Object} layout - Plotly layout, changed
 * @param {Object} data - holds the series x and y
 */
export function setFitBounds(layout, data) {
  const extents = fitExtents(data);
  for (const axis of ['x', 'y']) {
    const bounds = fitBounds(extents[axis]);
    if (bounds) layout[`${axis}axis`] = { ...layout[`${axis}axis`], autorangeoptions: { minallowed: bounds[0], maxallowed: bounds[1] } };
  }
}

/**
 * Whether the graph already holds what the relayout keys say, so the relayout (a draw) can be skipped.
 * @param {HTMLElement} gd
 * @param {Object} update - relayout keys
 * @returns {boolean}
 */
export function isDrawn(gd, update) {
  const fl = gd && gd._fullLayout;
  if (!fl) return false;
  return Object.entries(update).every(([key, want]) => {
    const have = key.split('.').reduce((o, k) => (o == null ? o : o[k]), fl);
    return JSON.stringify(have === undefined ? null : have) === JSON.stringify(want);
  });
}

/** The relayout keys of `update` the graph does not hold yet. */
export function undrawn(gd, update) {
  return Object.fromEntries(Object.entries(update).filter(([k, v]) => !isDrawn(gd, { [k]: v })));
}

/**
 * The bounds for the plot area the graph has now, drawn if they differ from the ones on it. In the normal case (22 R <= L on
 * both axes) they never differ and nothing happens. It corrects a fresh draw (its layout was made before the plot area was
 * known) and a resize whose predicted area was off. At most 3 in a row, so a margin that moves with the bounds cannot loop.
 * @param {HTMLElement} gd
 * @param {Object} settings
 */
export function syncBounds(gd, settings) {
  const fl = gd && gd._fullLayout;
  if (!gd.__azExtent || settings.z || !fl || !fl.xaxis || !fl.yaxis || typeof Plotly === 'undefined') return;
  const keys = undrawn(gd, fitKeys(gd.__azExtent, axisLengths(gd)));
  if (!Object.keys(keys).length) { gd.__azSyncs = 0; return; }
  gd.__azSyncs = (gd.__azSyncs || 0) + 1;
  if (gd.__azSyncs > 3) return;
  Promise.resolve(Plotly.relayout(gd, keys)).catch(() => {});
}

/**
 * The bounds that go into the relayout of a resize (listeners.js fitPlot), for the axis lengths it will give: nothing unless they
 * differ from the drawn ones, which in the normal case they never do.
 * @param {HTMLElement} gd
 * @returns {Object} relayout keys
 */
export function resizeBounds(gd) {
  const lengths = predictedLengths(gd);
  return gd && gd.__azExtent && lengths && !(gd.__azSettings && gd.__azSettings.z) ? undrawn(gd, fitKeys(gd.__azExtent, lengths)) : {};
}

/**
 * The relayout that makes the axes whose field just changed what the new field
 * is: its type, a new revision (so Plotly drops the range kept for the old
 * field), and its range fitted again; in 2D both axes, as one view. The caller
 * also drops the zoom.
 * @param {Object} settings
 * @param {Object} data - holds the loaded series
 * @param {string[]} axes - the axes ('x', 'y', 'z') whose field changed
 * @param {string} revision - the uirevision of the plot
 * @param {{x: number, y: number}} [lengths] - the axis lengths in px (the margin of the fit)
 * @returns {Object} relayout keys
 */
export function axisChangeRelayout(settings, data, axes, revision, lengths) {
  const update = {};
  // 2D: one view, so a change of either field refits both axes
  const refit = settings.z || !axes.length ? axes : ['x', 'y'];
  for (const axis of refit) {
    const f = settings[axis];
    if (!f || !data || !data[axis]) continue;
    const prefix = settings.z ? `scene.${axis}axis` : `${axis}axis`;
    const kind = axisKind(data[axis]);
    update[`${prefix}.type`] = kind;
    // a category axis: a grouping's order, or none (the order the cells show the categories in) when it was another field's
    if (kind === 'category') {
      const order = axisOrder(data[axis]);
      update[`${prefix}.categoryorder`] = order ? 'array' : 'trace';
      update[`${prefix}.categoryarray`] = order || null;
    }
    update[`${prefix}.uirevision`] = axisRevision(settings, axis, kind, revision);
    update[`${prefix}.autorange`] = settings.z ? sceneAutorange(settings, axis) : autorangeValue(settings, axis);
  }
  // the new field's bounds (a 2D plot only)
  if (!settings.z && refit.length) Object.assign(update, fitKeys(fitExtents(data), lengths));
  return update;
}

export function createLayout(settings) {
  // Base axis settings for both 2D and 3D axes.
  const baseAxis = {
    showgrid: settings.showGrid,
    // the axis line and the zero line have their own switches (Plot Options); the grid switch is not theirs
    showline: settings.showAxisLines !== false,
    zeroline: !!settings.showZeroLines,
    ticks: settings.showGrid ? '' : 'none',
    showticklabels: settings.showGrid
  };

  // Start with the basic layout.
  const layout = {
    autosize: true,
    margin: { l: 40, r: 40, t: 40, b: 40 },
    hovermode: 'closest',
    // Legend symbols at a readable size, not the plot's point size (3 px by
    // default made the category colours hard to match to their labels)
    legend: { itemsizing: 'constant' },
    // For 2D plots, xaxis and yaxis are defined.
    xaxis: {
      ...baseAxis,
      title: {
        text: axisTitle(settings, 'x'),
        font: {}
      }
    },
    yaxis: {
      ...baseAxis,
      title: {
        text: axisTitle(settings, 'y'),
        font: {}
      },
      ...(settings.equalAspect && !settings.z ? { scaleanchor: 'x', scaleratio: 1 } : {})
    }
  };
  // a flipped axis is fitted to the data and runs backwards (a zoom kept below overrides the fit)
  if (isFlipped(settings, 'x')) layout.xaxis.autorange = 'reversed';
  if (isFlipped(settings, 'y')) layout.yaxis.autorange = 'reversed';

  // If a z-axis is provided, assume a 3D plot and configure a scene.
  if (settings.z) {
    layout.scene = {
      ...(settings.equalAspect ? { aspectmode: 'data' } : {}),
      xaxis: {
        ...baseAxis,
        title: layout.xaxis.title
      },
      yaxis: {
        ...baseAxis,
        title: layout.yaxis.title
      },
      zaxis: {
        ...baseAxis,
        title: {
          text: axisTitle(settings, 'z'),
          font: {}
        }
      }
    };
    // a flipped axis is fitted to the data and runs backwards, as in 2D (a drawn 3D plot changes through relayout, which keeps the camera)
    for (const axis of ['x', 'y', 'z']) if (isSceneFlipped(settings, axis)) layout.scene[`${axis}axis`].autorange = 'reversed';
    
    // Restore 3D camera position if available
    if (settings.viewport3D) {
      layout.scene.camera = {
        eye: settings.viewport3D.eye,
        up: settings.viewport3D.up,
        center: settings.viewport3D.center
      };
    }
    
    // Remove the 2D axis configuration for 3D plots.
    delete layout.xaxis;
    delete layout.yaxis;
  } else if (viewportFitsAxes(settings)) {
    // Restore 2D axis ranges if available (only for the fields they were made on)
    if (settings.viewport2D.xrange) {
      layout.xaxis.range = orientRange(settings.viewport2D.xrange, isFlipped(settings, 'x'));
    }
    if (settings.viewport2D.yrange) {
      layout.yaxis.range = orientRange(settings.viewport2D.yrange, isFlipped(settings, 'y'));
    }
  }

  return layout;
}

/**
  * Attaches a click handler to the plot container.
  * @param {HTMLElement} plotContainer - The container for the plot.
  * @param {Array<Object>} traces - The traces used in the plot.
  * @param {Object} data - The data object containing cell or gene names.
  * @param {Object} settings - The settings object for the plot.
*/
/**
 * The entity a click should focus, given points that overlap on screen.
 *
 * Plotly reports the point drawn on top, so a cell under a neighbour could
 * not be clicked (the paper's example monocyte). Candidates are all data
 * points within `radiusPx` of the mouse (the focused-cell marker excluded),
 * nearest to the mouse first. The first click focuses the nearest one; a
 * click on the same spot while one of them is focused moves to the next, so
 * repeated clicks reach every point there. 2D only.
 * @param {Object} [mouse] - {x, y} in plot-area pixels; defaults to the point
 * @returns {string} entity name to focus
 */
export function nextOverlappingEntity(gd, point, clicked, current, mouse = null, radiusPx = 4) {
  const fl = gd && gd._fullLayout;
  const xa = fl && fl.xaxis, ya = fl && fl.yaxis;
  if (!xa || !ya || typeof xa.c2p !== 'function' || !point || point.x === undefined) return clicked;
  if (gd.data.some(t => t && t.type === 'scatter3d')) return clicked;
  const mx = mouse ? mouse.x : xa.c2p(point.x), my = mouse ? mouse.y : ya.c2p(point.y);
  const found = new Map();
  for (const t of gd.data) {
    if (!t || !isList(t.x) || (typeof t.name === 'string' && t.name.includes('Focused'))) continue;
    const names = Array.isArray(t.customdata) ? t.customdata : t.text;
    if (!Array.isArray(names)) continue;
    for (let i = 0; i < t.x.length; i++) {
      const dx = xa.c2p(t.x[i]) - mx, dy = ya.c2p(t.y[i]) - my;
      if (Math.abs(dx) <= radiusPx && Math.abs(dy) <= radiusPx) {
        const d = dx * dx + dy * dy;
        if (!found.has(names[i]) || d < found.get(names[i])) found.set(names[i], d);
      }
    }
  }
  if (found.size < 2) return clicked;
  const ordered = [...found.entries()].sort((a, b) => a[1] - b[1] || (a[0] < b[0] ? -1 : 1)).map(e => e[0]);
  const at = ordered.indexOf(current);
  return at >= 0 ? ordered[(at + 1) % ordered.length] : ordered[0];
}

// A click focuses only when it is quick and still. Plotly fires plotly_click
// when the button goes down (3D), so a rotation or pan used to refocus.
export const CLICK_MAX_MS = 300;
/**
 * A press whose pick pass blocks the main thread for this long right after the press (the fork picks on the press, and at tens of millions of
 * points the pass takes about 0.7 s) cannot be judged long by the clock: the release is handled after the block, whenever it was made. Its
 * time is no evidence then; only whether the pointer stayed put is.
 */
export const STALL_MS = 200;

/** Note when the main thread is free again after press `d` ({t}): the first task that runs after it. */
export function noteFree(d) {
  setTimeout(() => { d.free = performance.now(); }, 0);
}

/** Whether press `d` ({t, free?}), released at `upStamp`, was held for no longer than a click: by the clock, or not judgeable by it (a stall). */
export function quickPress(d, upStamp, now = performance.now()) {
  return upStamp - d.t <= CLICK_MAX_MS || ((d.free === undefined ? now : d.free) - d.t >= STALL_MS);
}
export const CLICK_MAX_MOVE_PX = 5;
// A 3D plotly_click that comes after the release of the press it belongs to still counts, up to this long after it (the
// 3D pick is made on the press, but its click is reported by the scene's next frame, which a short press or a busy
// main thread lets the release overtake)
export const LATE_CLICK_MS = 400;

// Plotly resets the view on a double click (3D: the camera), and each press of
// it is a click. A click focuses once the double-click window has passed
// without a second press near it; a second press is a double click and
// focuses nothing. Focusing and then undoing it would cost a second at 1M points.
const DOUBLE_CLICK_MS = 300;

/** How long a click waits for a second one: Plotly's window, none when the plot has no double click. */
function doubleClickMs(gd) {
  const c = gd && gd._context;
  if (c && c.doubleClick === false) return 0;
  const d = c && c.doubleClickDelay;
  return Number.isFinite(d) && d >= 0 ? d : DOUBLE_CLICK_MS;
}

function doubleState(gd) {
  return gd.__azDouble || (gd.__azDouble = { timer: null, t: -Infinity, x: 0, y: 0, seq: 0, dropUpTo: 0, seconds: new Set() });
}

/**
 * A primary press on the graph (call from its pointerdown); returns its
 * number, which its click carries to deferFocus. A press that follows a click
 * within the double-click window, close to it, is the second press of a
 * double click: the click it makes is dropped, and the first click's focus
 * not made, however the events of the two interleave.
 */
export function noteDoublePress(gd, ev) {
  if (!gd || !ev) return 0;
  const s = doubleState(gd);
  const seq = ++s.seq;
  const ms = doubleClickMs(gd);
  if (ms > 0 && Date.now() - s.t <= ms && Math.hypot(ev.clientX - s.x, ev.clientY - s.y) <= CLICK_MAX_MOVE_PX * 2) {
    if (s.seconds.size > 8) s.seconds.clear();
    s.seconds.add(seq);
    s.dropUpTo = seq - 1;
    if (s.timer) { clearTimeout(s.timer); s.timer = null; }
  }
  return seq;
}

/** Is press `seq` the second of a double click (or the click of the first, now known to be one)? */
export function isDoubleClick(gd, seq) {
  const s = gd && gd.__azDouble;
  return !!s && (seq <= s.dropUpTo || s.seconds.has(seq));
}

/** A click was released at `at` ({clientX, clientY}): a press soon after, near it, is a double click. */
export function noteClickRelease(gd, at) {
  const s = doubleState(gd);
  s.t = Date.now(); s.x = at.clientX; s.y = at.clientY;
}

/**
 * Run `run` (a focus by click of press `seq`, released at `at`) after the
 * double-click window, unless a second press comes (noteDoublePress). The
 * second click of a double click is dropped; the newest click replaces one
 * still waiting. Nothing runs for a graph drawn again (cancelDeferredFocus) or
 * gone.
 */
export function deferFocus(gd, at, run, seq) {
  const ms = doubleClickMs(gd);
  if (ms === 0) { run(); return; }
  const s = doubleState(gd);
  noteClickRelease(gd, at);
  if (seq <= s.dropUpTo || s.seconds.delete(seq)) return;
  if (s.timer) { clearTimeout(s.timer); s.timer = null; }
  s.timer = setTimeout(() => {
    s.timer = null;
    if (gd.isConnected === false || !gd._fullLayout) return;
    run();
  }, ms);
}

/** Drop a focus still waiting for the double-click window (the graph is drawn again or leaves). */
export function cancelDeferredFocus(gd) {
  const s = gd && gd.__azDouble;
  if (!s) return;
  if (s.timer) { clearTimeout(s.timer); s.timer = null; }
}

/**
 * Track the primary pointer on a graph div. `gd.__azGesture.settle(commit)`
 * runs `commit` once the press ends if it was a click (3D reports
 * plotly_click when the button goes down), or at once for the click that has
 * just ended (2D reports plotly_click after the release), and never for a
 * long or moving press. A 2D click is one claim, taken by the first
 * plotly_click after it; when none comes, `g.fallback(click)` gets it (Plotly
 * reports none when its hover data was cleared, e.g. by a redraw for a
 * resize). Listeners live on the div, added once; the release is caught on
 * window so a drag ending outside the plot still ends.
 *
 * The click is matched to its plotly_click by order, not by time: the time
 * from the release to plotly_click is that of Plotly's hover search and of a
 * main thread busy elsewhere (at 1M points both are tens of milliseconds, and
 * a focus change keeps the thread busy for a second), so a window of 50 ms
 * after the release dropped clicks without a word.
 */
export function trackGesture(gd) {
  if (gd.__azGesture || !gd.addEventListener) return gd.__azGesture;
  const g = gd.__azGesture = { down: null, pending: null, click: null, late: null, settle: null, fallback: null };
  const finish = (ev) => {
    const d = g.down;
    if (!d || ev.pointerId !== d.id) return;
    g.down = null;
    window.removeEventListener('pointerup', finish, true);
    window.removeEventListener('pointercancel', finish, true);
    const isClick = ev.type === 'pointerup' && quickPress(d, ev.timeStamp)
      && Math.hypot(ev.clientX - d.x, ev.clientY - d.y) <= CLICK_MAX_MOVE_PX;
    const commit = g.pending;
    g.pending = null;
    if (!isClick) return;
    if (commit) { deferFocus(gd, ev, commit, d.seq); return; }
    if (!d.onArea) {
      // a 3D click: Plotly reports it from the frame after the press's pick, which may come after this release; the
      // quick, still press waits for it a moment (settle)
      const late = g.late = { clientX: ev.clientX, clientY: ev.clientY, seq: d.seq };
      setTimeout(() => { if (g.late === late) g.late = null; }, LATE_CLICK_MS);
      return;
    }
    // Plotly's mouseup (and its plotly_click) follows this pointerup in the same task
    noteClickRelease(gd, ev);
    const click = g.click = { clientX: ev.clientX, clientY: ev.clientY, seq: d.seq };
    setTimeout(() => {
      if (g.click !== click) return;
      g.click = null;
      if (g.fallback) g.fallback(click);
    }, 0);
  };
  gd.addEventListener('pointerdown', (ev) => {
    gd.__lastPointer = { clientX: ev.clientX, clientY: ev.clientY };
    g.click = null;
    g.late = null;
    if (!ev.isPrimary || (ev.pointerType === 'mouse' && ev.button !== 0)) return;
    const seq = noteDoublePress(gd, ev);
    const onArea = !!(ev.target && ev.target.closest && ev.target.closest('.nsewdrag'));
    g.down = { id: ev.pointerId, t: ev.timeStamp, x: ev.clientX, y: ev.clientY, onArea, seq };
    noteFree(g.down);
    g.pending = null;
    window.addEventListener('pointerup', finish, true);
    window.addEventListener('pointercancel', finish, true);
  }, true);
  g.settle = (commit) => {
    if (g.down) { g.pending = commit; return; }           // pressed: decide on release
    if (g.click) { const at = g.click; g.click = null; deferFocus(gd, at, commit, at.seq); }   // the click just released
    if (g.late) { const at = g.late; g.late = null; deferFocus(gd, at, commit, at.seq); }       // a 3D click that came after its release
  };
  return g;
}

/**
 * The drawn point nearest to a pointer in a 2D plot, within `radiusPx`
 * (screen pixels), as Plotly's hover would report it: `{x, y, name}`, or
 * null. Traces hidden (the legend) or not hoverable, and the focused-cell
 * marker, do not count. One pass over the points (25 ms at 1M).
 * @param {HTMLElement} gd
 * @param {{x: number, y: number}} mouse  plot-area pixels
 * @param {number} radiusPx
 */
export function pointNear(gd, mouse, radiusPx) {
  const fl = gd && gd._fullLayout;
  const xa = fl && fl.xaxis, ya = fl && fl.yaxis;
  if (!xa || !ya || typeof xa.c2p !== 'function' || !Array.isArray(gd.data)) return null;
  let best = null, bestD = radiusPx * radiusPx;
  for (const t of gd.data) {
    if (!t || t.type === 'scatter3d' || t.visible === false || t.visible === 'legendonly'
        || t.hoverinfo === 'skip' || (typeof t.name === 'string' && t.name.includes('Focused'))) continue;
    const names = Array.isArray(t.customdata) ? t.customdata : t.text;
    if (!Array.isArray(names) || !t.x || !t.y) continue;
    for (let i = 0; i < t.x.length; i++) {
      const dx = xa.c2p(t.x[i]) - mouse.x, dy = ya.c2p(t.y[i]) - mouse.y;
      const d = dx * dx + dy * dy;
      if (d <= bestD && names[i] !== undefined && names[i] !== '') { bestD = d; best = { x: t.x[i], y: t.y[i], name: names[i] }; }
    }
  }
  return best;
}

/**
 * Names for the cells a plot holds as tokens (names fetched when needed,
 * DataManager.getCellsForPanel). The hover label reads `trace.text`, which
 * holds a cell's name once it is in the browser and '' before: when the
 * pointer lands on a point without one, its name is asked for, written into
 * the trace's text, and the label is drawn again from the pointer's position.
 * Names of points nearby are asked for with it, so moving on finds them.
 * One handler per graph.
 * @param {HTMLElement} plotContainer
 */
export function attachLazyNames(plotContainer) {
    if (!plotContainer || typeof plotContainer.on !== 'function') return;
    if (plotContainer.__azHoverNames && typeof plotContainer.removeListener === 'function') {
      plotContainer.removeListener('plotly_hover', plotContainer.__azHoverNames);
    }
    const onHover = (e) => {
      const cells = DataManager.getCells();
      if (!e || !Array.isArray(e.points) || !(cells instanceof RemoteNames)) return;
      for (const p of e.points) {
        const id = p.customdata;
        if (!RemoteNames.isToken(id)) continue;
        const i = RemoteNames.tokenIndex(id);
        const known = cells.peek(i);
        const trace = p.fullData || (plotContainer._fullData && plotContainer._fullData[p.curveNumber]);
        if (known !== undefined) {
          // the label was drawn before the name was here (an earlier hover)
          if (trace && Array.isArray(trace.text) && trace.text[p.pointNumber] !== plotlyText(known)) {
            trace.text[p.pointNumber] = plotlyText(known);
            redrawHover(plotContainer);
          }
          continue;
        }
        cells.nameAt(i).then((name) => {
          if (typeof name !== 'string') return;
          for (const t of [trace, plotContainer.data && plotContainer.data[p.curveNumber]]) {
            if (t && Array.isArray(t.text)) t.text[p.pointNumber] = plotlyText(name);
          }
          // still on that point: show the name
          const now = plotContainer._hoverdata && plotContainer._hoverdata[0];
          if (now && now.curveNumber === p.curveNumber && now.pointNumber === p.pointNumber) redrawHover(plotContainer);
        }).catch(() => {});
      }
    };
    plotContainer.__azHoverNames = onHover;
    plotContainer.on('plotly_hover', onHover);
}

/** Draw the hover label again where the pointer is (Plotly reads the trace's text when it draws). */
function redrawHover(plotContainer) {
    const at = plotContainer.__pointerAt;
    const area = plotContainer.querySelector && plotContainer.querySelector('.nsewdrag');
    if (!at || !area || typeof MouseEvent === 'undefined') return;
    area.dispatchEvent(new MouseEvent('mousemove', { clientX: at.clientX, clientY: at.clientY, bubbles: true }));
}

export function attachClickHandler(plotContainer, traces, data, settings) {
    cancelDeferredFocus(plotContainer);
    const gesture = trackGesture(plotContainer);
    if (!plotContainer.__pointerMoveTracked && plotContainer.addEventListener) {
      plotContainer.__pointerMoveTracked = true;
      plotContainer.addEventListener('pointermove', (ev) => {
        plotContainer.__pointerAt = { clientX: ev.clientX, clientY: ev.clientY };
      }, true);
    }
    attachLazyNames(plotContainer);
    trackHover(plotContainer);
    // One click handler per graph: every redraw used to add another, so a
    // click ran setFocusedCell once per redraw so far.
    if (plotContainer.__azClickHandler && typeof plotContainer.removeListener === 'function') {
      plotContainer.removeListener('plotly_click', plotContainer.__azClickHandler);
    }
    // Plotly's hover search reaches this far (20 px unless the layout says otherwise)
    const reach = () => {
      const d = plotContainer._fullLayout && plotContainer._fullLayout.hoverdistance;
      return Number.isFinite(d) && d > 0 ? d : 20;
    };
    const mouseOf = (at) => {
      const area = plotContainer.querySelector && plotContainer.querySelector('.nsewdrag');
      const box = area && area.getBoundingClientRect ? area.getBoundingClientRect() : null;
      return box && at ? { x: at.clientX - box.left, y: at.clientY - box.top } : null;
    };
    const isGenePlot = data.genes !== undefined;
    // Focus `entityName`, the point at `point` ({x, y}) under `mouse`, stepping
    // through the points overlapping there
    const focusAt = (point, entityName, mouse) => {
      // Points drawn under a neighbour could not be clicked: Plotly reports
      // the one on top. Clicking the same spot again now steps through every
      // point within a few pixels of it.
      let current = isGenePlot ? DataManager.getFocusedGene() : DataManager.getFocusedCell();
      // names fetched when needed: the plot holds tokens, the focus a name
      const cells = isGenePlot ? null : DataManager.getCells();
      const byToken = cells instanceof RemoteNames && RemoteNames.isToken(entityName);
      if (byToken) current = cells.tokenOf(current);
      entityName = nextOverlappingEntity(plotContainer, point, entityName, current, mouse);
      // The name (a token's, asked of the server) is read inside the commit: the
      // gesture decides on the release, and a wait here would outlast it.
      return async () => {
        if (byToken) {
          entityName = await DataManager.nameOfCell(entityName);
          if (!entityName) return;
        }
        if (isGenePlot) {
          DataManager.setFocusedGene(entityName, false);
        } else {
          DataManager.setFocusedCell(entityName, false);
        }
      };
    };
    // A 2D click Plotly reported nothing for: the point under it, found here
    const pick = (at) => {
      const mouse = mouseOf(at);
      const hit = mouse && pointNear(plotContainer, mouse, reach());
      return hit ? focusAt(hit, hit.name, mouse) : null;
    };
    if (gesture) {
      gesture.fallback = (click) => {
        const commit = pick(click);
        if (commit) deferFocus(plotContainer, click, () => commit().catch(err => console.warn('Focus by click failed:', err && err.message)), click.seq);
      };
    }
    const onClick = async (e) => {
      if (!e || !e.points || e.points.length === 0) return;
  
      const point = e.points[0];
      const pointIndex = point.pointIndex;
      const traceIndex = point.curveNumber;
      let entityName;
  
      // Since customdata now stores entity names directly, use it as the primary source
      if (point.customdata !== undefined) {
        entityName = point.customdata;
      } 
      // Fallback to trace text if customdata is not available
      else if (traces[traceIndex] && traces[traceIndex].text && pointIndex < traces[traceIndex].text.length) {
        entityName = traces[traceIndex].text[pointIndex];
      }
      
      if (!entityName) {
        console.warn(`No ${isGenePlot ? 'genes' : 'cells'} name found for clicked point`);
        return;
      }
      
      // scattergl click events carry no mouse event; use the last pointer
      // position recorded on the graph div
      const ev = plotContainer.__lastPointer || ((e.event && Number.isFinite(e.event.clientX)) ? e.event : null);
      const mouse = mouseOf(ev);
      // Plotly's click reports the point of its last hover search, which is
      // throttled: a click soon after the pointer moved can carry the point of
      // an earlier position. A 2D point farther from the press than Plotly
      // searches is such a stale one: the click is left to the gesture's
      // fallback, which finds the point under the press.
      const fl = plotContainer._fullLayout;
      if (gesture && mouse && fl && fl.xaxis && fl.yaxis && typeof fl.xaxis.c2p === 'function'
          && !plotContainer.data.some(t => t && t.type === 'scatter3d')
          && Math.hypot(fl.xaxis.c2p(point.x) - mouse.x, fl.yaxis.c2p(point.y) - mouse.y) > reach() + 1) return;
      const commit = focusAt(point, entityName, mouse);
      if (gesture) gesture.settle(commit); else commit();
    };
    plotContainer.__azClickHandler = onClick;
    plotContainer.on('plotly_click', onClick);
    
    // Set up viewport state tracking
    attachViewportTracking(plotContainer, settings);
}

/**
 * Keep the view the user chose (zoom, pan, 3D camera) in the plot's settings,
 * so every redraw (a recolour, a part step, a link) draws it again.
 *
 * Only edits that set the view count. A relayout of anything else (the
 * coverage annotation, a legend title) once reset the 3D camera here, and
 * one handler was added per redraw. One handler per graph now, replaced on
 * each redraw so it writes to the current settings.
 *
 * @param {HTMLElement} plotContainer - The container for the plot.
 * @param {Object} settings - The settings object for the plot.
 */
/**
 * Draw (or remove) the spatial scale bar for the x range on screen
 * (plot-options.js scaleBar). Other shapes and annotations stay. Does
 * nothing when the bar is as drawn, so the relayout it makes, which Plotly
 * announces like any other, does not come back here as a change.
 * @param {HTMLElement} gd
 * @param {Object} settings
 */
export function refreshScaleBar(gd, settings) {
  if (!gd || !gd._fullLayout || !gd.layout || typeof Plotly === 'undefined') return undefined;
  const ours = (items) => (items || []).filter(it => it && it.name === SCALE_BAR);
  const have = ours(gd.layout.shapes);
  const xaxis = gd._fullLayout.xaxis;
  const bar = settings.z ? null : scaleBar(settings, xaxis && xaxis.range);
  if (!bar && !have.length && !ours(gd.layout.annotations).length) return undefined;
  const drawn = JSON.stringify([have, ours(gd.layout.annotations)]);
  const want = JSON.stringify(bar ? [bar.shapes, bar.annotations] : [[], []]);
  if (drawn === want) return undefined;
  return Plotly.relayout(gd, {
    shapes: replaceScaleBar(gd.layout.shapes, bar ? bar.shapes : []),
    annotations: replaceScaleBar(gd.layout.annotations, bar ? bar.annotations : [])
  }).catch(() => {});
}

export function attachViewportTracking(plotContainer, settings) {
  if (typeof plotContainer.on !== 'function') return;
  // what C copies and a paste applies: which coordinates are on the axes (utils/view-copy.js)
  plotContainer.__azSettings = settings;
  // an image export at another size draws the plot again: its x range is not the one on screen, so the scale bar's length is worked out again for it (utils/plot-export.js)
  plotContainer.__azExportScaleBar = (copy) => refreshScaleBar(copy, settings);
  // a 3D turn released outside the plot is recorded too (scene-camera.js)
  recordCameraOnRelease();
  forgetInitialRanges(plotContainer);
  if (plotContainer.__azViewportHandler && typeof plotContainer.removeListener === 'function') {
    plotContainer.removeListener('plotly_relayout', plotContainer.__azViewportHandler);
  }
  if (plotContainer.__azAreaHandler && typeof plotContainer.removeListener === 'function') {
    plotContainer.removeListener('plotly_afterplot', plotContainer.__azAreaHandler);
  }
  const followView = () => { if (typeof plotContainer.__azFollowView === 'function') plotContainer.__azFollowView(); };
  // The zoom as drawn under Equal aspect: its centre and data units per pixel
  const noteZoom = () => {
    plotContainer.__azZoom = settings.viewport2D && !settings.z ? equalAspectZoom(plotContainer._fullLayout) : null;
  };
  const onRelayout = (eventData) => {
    if (!eventData) return;
    // the scale bar follows the x range on screen and the plot's size
    if (Object.keys(eventData).some(k => /^xaxis\.(range|autorange)/.test(k) || /^margin(\.|$)/.test(k) || k === 'autosize' || k === 'width' || k === 'height')) {
      refreshScaleBar(plotContainer, settings);
    }
    // The plot was resized (its pane opened, closed or moved): Plotly widens one
    // axis of a zoom to keep the aspect, and never narrows it back
    if (eventData.autosize !== undefined || eventData.width !== undefined || eventData.height !== undefined) {
      const kept = rangesForSize(plotContainer.__azZoom, plotContainer._fullLayout);
      if (kept) Plotly.relayout(plotContainer, kept).catch(() => {});
      // automatic point size and opacity for the new plot area (plot-make.js)
      followView();
      return;
    }
    // automatic point size and opacity for the points now in view (listeners.js)
    if (trackView(eventData) && !settings.z) {
      noteZoom();
      followView();
    }
  };
  const trackView = (eventData) => {
    if (settings.z) {
      const camera = eventData['scene.camera'];
      if (camera) settings.viewport3D = roundCamera(camera);
      return !!camera;
    }
    // Reset axes / double click: back to the axes Plotly fits
    if (isAutorange(eventData['xaxis.autorange']) || isAutorange(eventData['yaxis.autorange'])) {
      settings.viewport2D = null;
      return true;
    }
    const range = (axis) => eventData[`${axis}.range`]
      || (eventData[`${axis}.range[0]`] !== undefined && eventData[`${axis}.range[1]`] !== undefined
        ? [eventData[`${axis}.range[0]`], eventData[`${axis}.range[1]`]] : null);
    const xrange = range('xaxis'), yrange = range('yaxis');
    if (!xrange && !yrange) return false;
    // A zoom along one axis (a drag on its edge) keeps the other as drawn
    const fl = plotContainer._fullLayout || {};
    const shown = (axis) => (fl[axis] && Array.isArray(fl[axis].range) ? [...fl[axis].range] : null);
    // rounded to 4 digits of the span: the same view is always the same value, so float noise
    // is no new history entry and no new link
    settings.viewport2D = {
      axes: axesSignature(settings),
      xrange: roundedRange(xrange ? [...xrange] : (settings.viewport2D && settings.viewport2D.xrange) || shown('xaxis')),
      yrange: roundedRange(yrange ? [...yrange] : (settings.viewport2D && settings.viewport2D.yrange) || shown('yaxis'))
    };
    return true;
  };
  plotContainer.__azViewportHandler = onRelayout;
  plotContainer.on('plotly_relayout', onRelayout);
  // The plot area changes without a resize too: a redraw in place whose
  // legend is wider or narrower (a table search that leaves fewer
  // categories). Only then; a restyle leaves the area as it is.
  const onAfterPlot = () => {
    syncBounds(plotContainer, settings);
    if (plotArea(plotContainer, settings) !== styleArea(settings)) followView();
  };
  plotContainer.__azAreaHandler = onAfterPlot;
  plotContainer.on('plotly_afterplot', onAfterPlot);
  noteZoom();
  refreshScaleBar(plotContainer, settings);
  // the graph drawn: its plot area is known now (the legend's width with
  // it), and a redraw that keeps a zoomed view was drawn with the style for
  // every point. Restyles the markers only if a value changes.
  followView();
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
 * Double-click and Reset axes show every point. Plotly resets to the ranges an
 * axis was first drawn with, if it was drawn with fixed ones, and keeps that
 * record across redraws: after a link opened on a zoom, or the coordinates
 * were switched, it reset to that zoom (or to ranges of the old coordinates)
 * rather than fitting the data. Dropped after every draw, so it fits.
 * @param {HTMLElement} gd
 */
function forgetInitialRanges(gd) {
  if (gd.__azForgetsInitialRanges) return;
  gd.__azForgetsInitialRanges = true;
  gd.on('plotly_afterplot', () => {
    const fl = gd._fullLayout;
    // _rangeInitial is Plotly 2.20's record; 2.26 and later keep one per end
    for (const axis of ['xaxis', 'yaxis']) {
      if (!fl || !fl[axis]) continue;
      delete fl[axis]._rangeInitial;
      delete fl[axis]._rangeInitial0;
      delete fl[axis]._rangeInitial1;
    }
  });
}

/**
 * The 2D axis ranges the user zoomed or panned to, as relayout keys, or null.
 * @param {Object} settings
 * @returns {Object|null}
 */
export function keptViewRanges(settings) {
  const v = !settings.z && viewportFitsAxes(settings) && settings.viewport2D;
  if (!v) return null;
  const out = {};
  if (Array.isArray(v.xrange)) out['xaxis.range'] = orientRange(v.xrange, isFlipped(settings, 'x'));
  if (Array.isArray(v.yrange)) out['yaxis.range'] = orientRange(v.yrange, isFlipped(settings, 'y'));
  return Object.keys(out).length ? out : null;
}
  

  /** Legend name of the trace holding points with no colour value. */
  export const NO_VALUE_CATEGORY = 'NA';

  /**
   * A categorical colour value that names no category: null, undefined, NaN,
   * '' or the string 'nan'. One definition for both places that ask: the NA
   * trace here, and Hide NaN in `createFilterMask`, so a point Hide NaN would
   * remove is exactly a point that is otherwise drawn under NA.
   */
  export function isMissingCategory(v) {
    return v === null || v === undefined || v === ''
      || (typeof v === 'number' && Number.isNaN(v))
      || (typeof v === 'string' && v.toLowerCase() === 'nan');
  }

  /**
   * Processes categorical data and generates Plotly traces.
   *
   * Every point handed in lands in exactly one trace, unless it is excluded on
   * purpose (`removeNonTableEntries`, which `createFilterMask` counts). This
   * used to build one trace per known category by strict equality and nothing
   * else, so a point whose value matched no category -- a missing value
   * (`null`, or `NaN`, which equals nothing) or a value absent from the
   * server's category list -- was in no trace and Plotly never drew it. No
   * Coverage was produced for it either, so the panel reported every point on
   * screen (settylab/annzarro#38). Now:
   *
   *  - a non-blank value missing from `catValues` becomes a category of its
   *    own, appended after the listed ones (it is data, and has a name);
   *  - a missing value (`isMissingCategory`) goes to one grey `NA` trace at
   *    the end of the legend -- unless Hide NaN removed it first, which
   *    `createFilterMask` counts.
   *
   * @param {Object} settings - Settings object containing plot configurations.
   * @param {Object} data - Data object containing x, y, and color values.
   * @param {Array<string>} catValues - Array of unique category values.
   * @param {Array<string>} [customColors=null] - Optional custom colors for categories.
   * @returns {Array<Object>} - Array of Plotly trace objects for each category.
   */
  export function processCategories(settings, data, catValues, customColors = null) {
    // Resolve every point to a category slot once. `slotOf[i]` is the index
    // into `categories`, or -1 for a blank value.
    const categories = Array.isArray(catValues) ? catValues.slice() : [];
    const slotByValue = new Map();
    categories.forEach((c, i) => { if (!slotByValue.has(c)) slotByValue.set(c, i); });
    const color = Array.isArray(data.color) ? data.color : [];
    const slotOf = new Array(color.length);
    for (let idx = 0; idx < color.length; idx++) {
      const v = color[idx];
      if (isMissingCategory(v)) { slotOf[idx] = -1; continue; }
      let slot = slotByValue.get(v);
      if (slot === undefined) {
        slot = categories.length;
        categories.push(v);
        slotByValue.set(v, slot);
      }
      slotOf[idx] = slot;
    }

    // Past GROUP_COLOURS categories (utils/categories.js) they are drawn in
    // colour groups: ranked by their points, rank r in colour r mod 64, one
    // trace and one legend entry per colour. A trace and a legend entry per
    // category hung the panel at a few thousand categories.
    // ranked codes without labels (hover off, plot-make.js loadAxisData) are
    // always colour groups: the values are the ranks
    const many = !!data.colorRanked || grouped(categories.length);

    // The colours of the categories: one rule for every path (utils/categorical-colours.js). `categories` is the column's
    // own list when the plot has one, so a colour does not depend on which categories are drawn.
    const resolved = categoricalColours({ palette: settings.categoryPalette, n: categories.length, stored: customColors, many });
    const selectedPalette = resolved.colours;

    // Determine if this is a gene plot or cell plot
    const isGenePlot = data.genes !== undefined;
    const entityKey = isGenePlot ? 'genes' : 'cells';

    // Check if table filtering is active (for highlighting or removal)
    const isTableFilterActive = settings.tableFilter && settings.tableFilter !== 'none' && data.tableEntities;
    const inTable = idx => data.tableEntities.has(data[entityKey][idx]);

    // Partition the points: per category slot, blank, and not in the table.
    const bySlot = categories.map(() => []);
    const blankIndices = [];
    const nonTableIndices = [];
    for (let idx = 0; idx < slotOf.length; idx++) {
      if (isTableFilterActive && !inTable(idx)) {
        // Greyed out, or removed and counted by createFilterMask.
        if (!settings.removeNonTableEntries) nonTableIndices.push(idx);
        continue;
      }
      if (slotOf[idx] === -1) blankIndices.push(idx);
      else bySlot[slotOf[idx]].push(idx);
    }

    const makeTrace = (indices, name, markerColor, hoverLabel) => {
      const trace = {
        type: settings.z ? 'scatter3d' : 'scattergl',
        mode: 'markers',
        name: plotlyText(name),
        text: DataManager.cellLabels(indices.map(idx => data[entityKey][idx])),
        customdata: indices.map(idx => data[entityKey][idx]), // Store entity names for click handling
        hovertemplate: `%{text}<br>x: %{x}<br>y: %{y}` + (settings.z ? `<br>z: %{z}` : '')
          + (hoverLabel !== null ? `<br>${plotlyText(hoverLabel)}` : '') + `<extra></extra>`,
        x: takeAt(data.x.values, indices),
        y: takeAt(data.y.values, indices),
        marker: {
          ...(name === NOT_IN_TABLE ? greyMarker(settings, indices.length)
            : { size: settings.pointSize, opacity: settings.pointOpacity, color: markerColor })
        },
        // the greyed-out points, like the highlighted cell, get no legend entry
        showlegend: name !== NOT_IN_TABLE
      };
      // Add z-axis values for 3D plots if applicable.
      if (settings.z && data.z) {
        trace.z = indices.map(idx => data.z.values[idx]);
      }
      return trace;
    };

    const ids = Array.isArray(data.colorIds) && data.colorIds.length === categories.length ? data.colorIds : null;
    const legendRank = Array.isArray(data.colorLegendRank) && data.colorLegendRank.length === categories.length ? data.colorLegendRank : null;
    const traces = [];

    // One trace for all non-table entities, drawn first so it sits at the bottom.
    if (nonTableIndices.length > 0) {
      traces.push(makeTrace(nonTableIndices, NOT_IN_TABLE, null, null));
    }

    // Points with no value, under the categories and last in the legend.
    if (blankIndices.length > 0) {
      // a provider may name them ('Not in any group' for a grouping); a column's are 'NA' and 'no value'
      const missing = data.colorMissingLabel || null;
      const naTrace = makeTrace(blankIndices, missing || NO_VALUE_CATEGORY, 'rgba(200, 200, 200, 1.)', missing || 'no value');
      naTrace.legendrank = 1001;
      traces.push(naTrace);
    }

    if (many) {
      // Each category's rank over the WHOLE column (data.colorRankOf, from
      // the server's cached ranking) decides its colour, rank mod
      // GROUP_COLOURS: the same in every panel, subset, part and filter.
      // Without it (an older server) the points here are ranked instead.
      const ranked = !!data.colorRanked;
      const global = data.colorRankOf instanceof Map ? data.colorRankOf : null;
      const local = ranked || global ? null : frequencyRanks(Uint32Array.from(bySlot, s => s.length));
      const rankOfSlot = (i) => {
        if (ranked) return categories[i];
        if (!global) return local.rankOf[i];
        const r = global.get(categories[i]);
        return r === undefined ? -1 : r;
      };
      // per colour: its categories on this plot, by rank (the legend names
      // the largest present ones first)
      const present = selectedPalette.map(() => []);
      const byColour = selectedPalette.map(() => []);
      let unranked = categories.length;
      bySlot.forEach((indices, i) => {
        if (indices.length === 0) return;
        let r = rankOfSlot(i);
        if (r < 0) r = unranked++;     // a value the ranking does not know: after every ranked one
        const g = groupOf(r);
        present[g].push([r, i]);
        for (const idx of indices) byColour[g].push(idx);
      });
      byColour.forEach((indices, g) => {
        if (indices.length === 0) return;
        const members = present[g].sort((p, q) => p[0] - q[0]);
        // ranked: no labels were read; the legend's names came with the ranks
        const name = ranked ? (data.colorGroupNames && data.colorGroupNames[g]) || ''
          : groupLegendName(members.map(([, i]) => categories[i]));
        const trace = makeTrace(indices, name, selectedPalette[g], null);
        if (ranked) {
          // no label to show: no hover box (a template would override hoverinfo)
          trace.hoverinfo = 'none';
          trace.hovertemplate = '';
        } else {
          trace._azLabels = indices.map(idx => String(categories[slotOf[idx]]));
          trace.hovertext = trace._azLabels.map(label => `<br>${plotlyText(label)}`);
          trace.hovertemplate = trace.hovertemplate.replace('<extra></extra>', '%{hovertext}<extra></extra>');
        }
        trace.legendrank = g + 1;
        // its identity: the name lists the categories drawn, which a filter changes
        trace.legendgroup = colourGroupKey(g);
        traces.push(trace);
      });
      return withLegendProxies(traces, settings);
    }

    // Drawing order follows the grouping's order (operator, 0.8.2: "yes", to "the cell plot traces also follow this plotting
    // order (as the legend)"): the group at the top of its list is drawn on top, so its trace is drawn last. Without a
    // grouping's order the categories come in the order of the codes
    const drawOrder = categories.map((_, i) => i);
    if (legendRank) drawOrder.sort((p, q) => (legendRank[q] - legendRank[p]) || (q - p));
    drawOrder.forEach((i) => {
      const category = categories[i];
      if (bySlot[i].length === 0) return; // Skip this category if there are no points
      const trace = makeTrace(bySlot[i], category, selectedPalette[i % selectedPalette.length], category);
      // the legend lists the categories in the grouping's display order (legendrank), the points are drawn in it, last first
      if (legendRank && legendRank[i] !== undefined) trace.legendrank = legendRank[i] + 1;
      // a group is known by its id, a name is a label that may change (grouping-look.js)
      if (ids) { trace.azKey = ids[i]; trace.legendgroup = ids[i]; }
      traces.push(trace);
    });

    const out = withLegendProxies(traces, settings);
    out.categoryCount = categories.length;   // for the note when the stored colours were not used
    out.paletteSource = resolved.source;     // 'stored' says Dataset colors in the palette menu (ui/palette-select.js)
    out.paletteColours = resolved.available;     // the stored colors that fit, whichever palette is chosen: the menu keeps offering them, its strip shows them
    return out;
  }

  /** Trace `meta` of a legend proxy, and of the point traces whose legend entry it carries. */
  export const LEGEND_PROXY = 'az-legend';
  export const LEGEND_POINTS = 'az-points';
  /** Trace `meta` of the one invisible point that carries a large plot's colour bar. */
  export const COLOUR_BAR = 'az-colorbar';

  /** True for a legend proxy trace (no points; styling restyles skip it). */
  export function isLegendProxy(trace) {
    return !!trace && trace.meta === LEGEND_PROXY;
  }

  /** The trace of the points a table link greys out: behind the rest, in a style of its own (greyMarker). */
  export const NOT_IN_TABLE = 'Not in table';
  /** The points in the table, beside the greyed-out rest: one name for the first draw and an update. */
  export const IN_TABLE = 'In table';

  /** The one trace of a plot coloured by a scale or by nothing: named, and never a legend entry. */
  export const POINTS = 'Points';

  /** True for a trace the point size and opacity leave alone: a legend proxy, a colour bar's point or the greyed-out points. */
  export function keepsOwnMarker(trace) {
    return isLegendProxy(trace) || (!!trace && (trace.meta === COLOUR_BAR || trace.name === NOT_IN_TABLE));
  }

  /**
   * Legend entries at full opacity. Plotly draws a legend symbol with its
   * trace's marker opacity, so at a low point opacity the legend was as pale
   * as the points. Each trace's entry moves to a proxy trace with no points,
   * at full opacity, in the trace's legend group (clicking the entry still
   * hides and shows the points; double-click isolates them), appended after
   * the point traces so their indices do not change.
   */
  export function withLegendProxies(traces, settings) {
    const proxies = [];
    for (const t of traces) {
      if (t.showlegend === false) continue;
      t.legendgroup = t.legendgroup || t.name;
      t.showlegend = false;
      t.meta = LEGEND_POINTS;
      const p = { type: t.type, mode: 'markers', name: t.name, legendgroup: t.legendgroup, showlegend: true,
        meta: LEGEND_PROXY, x: [null], y: [null], hoverinfo: 'skip',
        marker: { size: proxyMarkerSize(settings), opacity: 1, color: t.marker && t.marker.color } };
      if (t.type === 'scatter3d') p.z = [null];
      if (t.legendrank !== undefined) p.legendrank = t.legendrank;
      if (t.azKey !== undefined) p.azKey = t.azKey;
      proxies.push(p);
    }
    return traces.concat(proxies);
  }
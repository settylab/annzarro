/**
 * Automatic point size and opacity: defaults that follow how densely the
 * points fill the plot.
 *
 * The app's default (5 px, opaque) suits thousands of cells; at tens of
 * millions it is a solid blob. Until the user sets a value, a panel draws
 * size and opacity as a smooth function of the points it draws (the subset,
 * or every cell) per plot area, recomputed whenever either changes: the
 * number (subset, filters, zoom: in a zoomed 2D view it is the points in
 * view, view-point-style.js) or the area (window resize, split-pane drag,
 * controls shown or hidden, panel maximised, an export at its own size).
 *
 * Automatic means: the panel config had no value (a new panel, or a link
 * written without one), or it was saved while automatic
 * (`autoPointSize` / `autoPointOpacity`). A value the user sets, by slider,
 * number box or an older link that names one, stays as set.
 */
import { roundSig, snapPointSize } from './slider-scales.js';
import { Config } from '../config.js';
import { PLOT_PALETTES, plotColour } from './plot-theme.js';
import { autoOpacity, AUTO_OPACITY_LEVEL } from './auto-opacity.js';

/*
 * value(N) = base * (1 + N / N_HALF) ** -EXPONENT, rounded to 2 significant
 * digits. Smooth in N, equal to base for a few thousand points or fewer, a
 * power law above. N is the count scaled to the reference plot area:
 * N_eff = N * REF_AREA / area, so a plot of the reference area draws the
 * values below, one twice as large draws what half the points would, one
 * half as large what twice the points would. Every value below is at
 * REF_AREA.
 *
 * Size (base 5 px): N_HALF 6000, EXPONENT 0.3. A power law, so every tenfold
 * in points takes the size down by the same factor (about 2) and the change
 * is visible at every scale: 5.1 px at 100 points, 3.5 at 10k, 2.0 at 100k,
 * 1.2 at 1M, 0.78 at 5M, and the smallest step scattergl draws (0.392 px) from
 * about 10M. The first calibration (Tahoe UMAP screenshots, 200 to 95.6M
 * points) chose an exponent of 0.175, which left points at 2 px at 1M and
 * 1.6 px at 10M: clusters of a few million cells were already solid, and 100
 * to 10k points hardly changed. Redone on 1M, 2M and 5M Tahoe cells (cell
 * line colours): at 1M to 5M the old sizes merge neighbouring clusters, these
 * keep their outlines and the sparse bridges between them.
 *
 * Opacity is not a curve of N: it follows the overdraw, the points per pixel, so it reads the size drawn (the
 * automatic one or one the user set) and the area; the rule and its constants are in auto-opacity.js. The size never
 * reads the opacity. `base.sizeScale` (the site setting `auto_size_scale`, default 1) multiplies the size curve of
 * crowded plots, never above the base: size = base * min(1, scale * (1 + N_eff / N_HALF) ** -EXPONENT).
 *
 * Sizes are snapped to the ones scattergl draws (scattergl rounds to steps of
 * 100/255 px; slider-scales.js snapPointSize), never below one step.
 *
 * Area: the axes' plot area in CSS px (Plotly's _fullLayout._size, w * h:
 * the paper less its margins, legend and colour bar), not the window.
 * REF_AREA is the panel all the screenshots above were taken in: one tile,
 * controls hidden, in a 900 x 700 px browser window, coloured by cell line
 * (a legend on the right), which drew a plot area of 660 x 332 px. The
 * factor area / REF_AREA is held within AREA_RANGE, 1/8 to 8: 8 is a single
 * panel filling a 2560 x 1440 window (2241 x 783 px), and 1/8 leaves room
 * below a small split pane (a fifth of that window's width and 40% of its
 * height: 310 x 181 px, about 1/4). Past either end (a thumbnail, a
 * 5000 px export) the value stays at that end. The size never exceeds
 * base however large the area: the curve is base for few points. 3D sizes
 * follow the area as 2D ones do (the scene fills the plot area), times
 * AUTO_3D_SIZE_FACTOR (3D points read larger than the same px in 2D: they
 * are drawn in perspective and overlap in depth).
 */
export const AUTO_CURVE = Object.freeze({
  size: Object.freeze({ nHalf: 6000, exponent: 0.3 })
});

/**
 * The automatic 3D size is this share of the 2D curve's value (before the
 * smallest-step floor). Only the automatic size: a size that is set stays.
 */
export const AUTO_3D_SIZE_FACTOR = 0.6;

/** The plot area (CSS px^2) the curve's values are for. */
export const REF_AREA = 660 * 332;
/** The bounds of area / REF_AREA. */
export const AREA_RANGE = Object.freeze([1 / 8, 8]);

/** The automatic value for `n` points, from the default for few points; `scale` multiplies the curve, never above `base`. */
export function autoValue(n, base, curve, scale = 1) {
  if (!(n > 0)) return base;
  return roundSig(base * Math.min(1, scale * Math.pow(1 + n / curve.nHalf, -curve.exponent)));
}

/** `n` points in a plot area of `area` CSS px^2, as a count at REF_AREA (unknown area: REF_AREA). */
export function areaCount(n, area) {
  if (!(area > 0)) return n;
  const factor = Math.min(AREA_RANGE[1], Math.max(AREA_RANGE[0], area / REF_AREA));
  return n / factor;
}

/**
 * Automatic size and opacity for `n` points in a plot area of `area` CSS
 * px^2 (default REF_AREA). `base`: the site defaults {size, opacity} and the
 * two site settings `sizeScale` and `level` (auto-opacity.js). `is3D`: a
 * scatter3d plot, whose sizes are not snapped and are AUTO_3D_SIZE_FACTOR of
 * the curve; 2D sizes are ones scattergl draws (slider-scales.js
 * snapPointSize); both are at least one step (0.392 px). `manualSize`: a size
 * the user set; the opacity then follows it.
 *
 * 3D opacity is the same rule (scatter3d blends translucent points by depth)
 * with the 3D size and area, and 1 where depth blending is not wanted or not
 * there: above `base.max3D` points (Config LARGE_3D_TRANSLUCENT_MAX_POINTS, 0:
 * no cap) and where the browser cannot blend by depth (`base.opaque3D`, set
 * by noteBlendFallback).
 */
export function autoPointStyle(n, base, is3D = false, area = REF_AREA, manualSize = undefined) {
  const nEff = areaCount(n, area);
  const scale = base.sizeScale > 0 ? base.sizeScale : 1;
  const size = autoValue(nEff, base.size, AUTO_CURVE.size, scale);
  // never below the smallest step scattergl draws, 3D too
  const drawn = is3D ? Math.max(roundSig(size * AUTO_3D_SIZE_FACTOR, 3), snapPointSize(0)) : snapPointSize(size);
  const opaque = is3D && (base.opaque3D === true || (base.max3D > 0 && n > base.max3D));
  return {
    size: drawn,
    opacity: opaque ? 1 : autoOpacity({
      n, size: manualSize > 0 ? manualSize : drawn, area: area > 0 ? area : REF_AREA, is3D, base: base.opacity,
      level: base.level > 0 ? base.level : AUTO_OPACITY_LEVEL
    })
  };
}

const isSet = (v) => v !== undefined && v !== null;

/**
 * Mark a new panel's size and opacity automatic unless `options` (its
 * config or link) sets them. Call after the options are merged in.
 */
export function initAutoPointStyle(settings, options = {}) {
  const o = options || {};
  settings.autoPointSize = o.autoPointSize === true || !isSet(o.pointSize);
  settings.autoPointOpacity = o.autoPointOpacity === true || !isSet(o.pointOpacity);
}

// Whether a panel's browser cannot blend 3D points by depth (the scene's status says 'legacy' for a reason that is the browser's):
// the automatic 3D opacity is then 1, as translucent points blended in draw order are wrong. Kept here, not in the settings.
const _fallbacks = new WeakSet();

/** Record that the browser can (false) or cannot (true) blend `settings`' 3D points by depth. Returns whether that changed. */
export function noteBlendFallback(settings, fallback) {
  if (!settings || typeof settings !== 'object' || _fallbacks.has(settings) === !!fallback) return false;
  if (fallback) _fallbacks.add(settings); else _fallbacks.delete(settings);
  return true;
}

const withFallback = (settings, base) => (_fallbacks.has(settings) ? { ...base, opaque3D: true } : base);

// The plot area each panel's style was last worked out for, by its
// settings object: the greyed-out points (greyMarker) follow it too. Kept
// here, not in the settings, which are saved and shared.
const _areas = new WeakMap();

/** The plot area `settings`' panel was last styled for (undefined before that). */
export function styleArea(settings) {
  return settings && typeof settings === 'object' ? _areas.get(settings) : undefined;
}

/**
 * Set the automatic values for `n` points drawn in a plot area of `area`
 * CSS px^2 (view-point-style.js plotArea; omitted: the area last given for
 * this panel, else REF_AREA). `base` is the app's default for few points.
 * Returns whether a value changed. `holdFlip`: a 3D opacity that would cross 1 (depth blending on or off) is left as it is: that is
 * decided once per settled layout (the follow pass), never in the middle of a resize.
 */
export function applyAutoPointStyle(settings, n, base, area, holdFlip = false) {
  if (area > 0) _areas.set(settings, area);
  const auto = autoPointStyle(n, withFallback(settings, base), !!settings.z, styleArea(settings),
    settings.autoPointSize ? undefined : settings.pointSize);
  let changed = false;
  if (settings.autoPointSize && settings.pointSize !== auto.size) {
    settings.pointSize = auto.size;
    changed = true;
  }
  if (settings.autoPointOpacity && settings.pointOpacity !== auto.opacity
      && !(holdFlip && settings.z && (settings.pointOpacity === 1) !== (auto.opacity === 1))) {
    settings.pointOpacity = auto.opacity;
    changed = true;
  }
  return changed;
}

/** The default size and opacity for few points (the app's, server, defaults) and the two settings of the automatic rule. */
export function pointStyleBase() {
  const d = (Config && Config.DEFAULTS) || {};
  return { size: d.POINT_SIZE || 5, opacity: d.POINT_OPACITY || 0.7, level: d.AUTO_OPACITY_LEVEL, sizeScale: d.AUTO_SIZE_SCALE,
    max3D: Number(d.LARGE_3D_TRANSLUCENT_MAX_POINTS) || 0 };
}

/** The grey of the points not in the table in the light theme; the dark one is in utils/plot-theme.js. */
export const NOT_IN_TABLE_COLOR = PLOT_PALETTES.light.notInTableColor;

/**
 * The marker of the grey points a table link leaves in the plot (the rows
 * not in the table, drawn first so they sit behind). They have a style of
 * their own, always derived the same way: the automatic style of their own
 * count (`nGrey` points in the panel's plot area, styleArea, the same
 * curve the main points follow), the size
 * times the panel's `notInTableScale` (1 = as the curve gives it). Neither
 * the main points' manual size nor their automatic one enters, so a few
 * chosen rows do not sit on a solid grey backdrop and a size set later
 * does not leave these behind. `notInTableOpacity` and `notInTableColor`
 * replace the curve's opacity and the default grey when set.
 */
export function greyMarker(settings, nGrey) {
  const auto = autoPointStyle(nGrey, withFallback(settings, pointStyleBase()), !!settings.z, styleArea(settings));
  const scale = settings.notInTableScale > 0 ? settings.notInTableScale : 1;
  const size = auto.size * scale;
  const opacity = settings.notInTableOpacity > 0 && settings.notInTableOpacity <= 1
    ? settings.notInTableOpacity : auto.opacity;
  return {
    size: settings.z ? Math.max(size, snapPointSize(0)) : snapPointSize(size),
    opacity,
    color: plotColour(settings, 'notInTableColor')
  };
}

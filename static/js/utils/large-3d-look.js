/**
 * How a large 3D Cell Plot (panels/plot-utilities/large-plot.js, design-next/large-3d-083.md) looks: the opacity and the point size it
 * draws, the colours it hands the fork, and what the strip says where it draws less than was asked. Pure but for the strip.
 */
import { setStatusTag } from './panel-surface.js';
import { opaqueColour } from './opaque-colour.js';
import { proxyMarkerSize } from './legend-options.js';
import { formatPoints, largeThreshold } from '../panels/plot-utilities/large-plot-controls.js';

/** The opacity a large 3D plot of n points draws: the setting, or 1 above the translucency cap (0: no cap). */
export function large3dOpacity(settings, n, defaults) {
  const cap = Number(defaults.LARGE_3D_TRANSLUCENT_MAX_POINTS) || 0;
  const o = Number(settings.pointOpacity);
  return cap > 0 && n > cap ? 1 : (o > 0 && o <= 1 ? o : 1);
}

/**
 * The largest marker a large 3D plot draws (px): a sprite over the GPU's point size limit leaves the fork's typed path. Config
 * LARGE_3D_MAX_POINT_SIZE; `limit` is what the browser's own check allows (utils/disc-canary.js).
 */
export function large3dPointSize(settings, defaults, limit = Infinity) {
  const cap = Math.min(Number(defaults.LARGE_3D_MAX_POINT_SIZE) || 20, limit);
  return Math.min(Number(settings.pointSize) || 0, cap);
}

export { opaqueColour };

/**
 * The point size and opacity of a large plot's traces, 2D and 3D, written after the last wait of its draw (large-plot.js): no redraw
 * follows a change of them, so what was read earlier would stay. Returns the marker of the point traces.
 */
export function applyPointLook(traces, settings, n, defaults, limit = Infinity) {
  const marker = settings.z ? { size: large3dPointSize(settings, defaults, limit), opacity: large3dOpacity(settings, n, defaults) }
    : { size: settings.pointSize, opacity: settings.pointOpacity };
  for (const t of traces) {
    if (t.meta === 'az-points') Object.assign(t.marker, marker);              // LEGEND_POINTS (plot-make-helper.js)
    else if (t.meta === 'az-legend') t.marker.size = proxyMarkerSize(settings);   // LEGEND_PROXY
  }
  return marker;
}

/** Whether a 3D plot of n points is drawn opaque whatever its opacity setting says (above the translucency cap). */
export function aboveTranslucencyCap(n, defaults) {
  const cap = Number(defaults.LARGE_3D_TRANSLUCENT_MAX_POINTS) || 0;
  return cap > 0 && n > cap;
}

/** The tooltip of the opacity controls above the cap. */
export function opacityTip(defaults) {
  const cap = formatPoints(Number(defaults.LARGE_3D_TRANSLUCENT_MAX_POINTS) || 0);
  return `Not applied to a 3D plot of more than ${cap} cells. Show up to ${cap} cells, or turn 3D off, to use it.`;
}

/**
 * The strip tags of what a large 3D plot draws less than was asked: `opaque` (the opacity above the cap) and `size` (a point size above
 * what the browser draws). Both off for a plot that draws what was asked. Called after a draw and after a point-style edit.
 * @param {HTMLElement} gd
 * @param {Object} settings
 * @param {number} n - the cells in the plot
 * @param {Object} defaults - Config.DEFAULTS
 * @param {number} [limit] - the browser's largest marker (px), from the disc canary
 */
export function large3dLookTags(gd, settings, n, defaults, limit = Infinity) {
  const cap = Number(defaults.LARGE_3D_TRANSLUCENT_MAX_POINTS) || 0;
  const opaque = aboveTranslucencyCap(n, defaults) && Number(settings.pointOpacity) < 1;
  const note = `Opacity is not applied to a 3D plot of more than ${formatPoints(cap)} cells: blending this many points by depth takes too long. `
    + `Show up to ${formatPoints(cap)} cells, or turn 3D off, to use it.`;
  setStatusTag(gd, 'opaque', opaque ? { text: 'Drawn opaque', title: note, severity: 'notice', pop: { text: note, actions: [['subset', 'Subset…']] } } : null);
  const drawn = large3dPointSize(settings, defaults, limit);
  const clipped = (Number(settings.pointSize) || 0) > drawn;
  const why = `Points are drawn at ${drawn} px: a 3D plot of more than ${formatPoints(largeThreshold(defaults))} cells draws sizes up to ${drawn} px.`;
  setStatusTag(gd, 'size', clipped ? { text: 'Point size limited', title: why, severity: 'notice', pop: { text: why } } : null);
}

/** Take both tags off (the plot is 2D, regular or gone). */
export function clearLarge3dLookTags(gd) {
  setStatusTag(gd, 'opaque', null);
  setStatusTag(gd, 'size', null);
}

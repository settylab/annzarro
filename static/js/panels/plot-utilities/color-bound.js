/**
 * What a colour min/max slider reads and the boxes beside it show (slider-scales.js has the rounding).
 */
import { formatRangeValue, colorBoundToData } from '../../utils/array-stats.js';
import { formatOnTrack, valueOnTrack } from '../../utils/slider-scales.js';

/**
 * A colour bound as the Min/Max boxes show it: in data units, also under a
 * log colour scale, where settings hold log10 (array-stats.js). With the
 * slider's `scale` the value keeps the track's decimals (formatOnTrack),
 * the same text on a drag and on a redraw. Under Log, or without a scale:
 * three significant digits (a step of the log10 track is not a step of the
 * data value, so the track's decimals do not carry over).
 */
export function colorBoundText(settings, v, scale = null) {
  const log = !!(settings.color && settings.color.log);
  const data = colorBoundToData(v, log);
  // the data's own ends (an automatic limit) stay in three significant digits; a value set on the track keeps the track's decimals
  return scale && !log && data !== scale.min && data !== scale.max ? formatOnTrack(scale, data) : formatRangeValue(data);
}

/**
 * The colour range a plot draws. A limit the user set is a number in settings; one nobody set is null there and follows the finite
 * `values` (those drawn). Center at 0 draws [-m, m] for the larger end. No finite value: NaN, and Plotly takes its own range.
 * @returns {number[]} [min, max], drawn units (log10 under Log)
 */
export function colourRange(settings, values) {
  let lo = settings.colorMin ?? null, hi = settings.colorMax ?? null;
  if (lo === null || hi === null) {
    let a = Infinity, b = -Infinity;
    for (const v of values || []) if (Number.isFinite(v)) { if (v < a) a = v; if (v > b) b = v; }
    if (lo === null) lo = a <= b ? a : NaN;
    if (hi === null) hi = a <= b ? b : NaN;
  }
  const m = Math.max(Math.abs(lo), Math.abs(hi));
  return settings.centeringActive && m > 0 ? [-m, m] : [lo, hi];
}

/** The scale of a colour min/max slider (jQuery, or an element). */
export function sliderScale(slider) {
  return jQuery(slider).data('scale') || null;
}

/** The colour value a min/max slider shows (its scale, else its raw value), rounded to the track's decimals. */
export function colorSliderValue(slider) {
  const scale = sliderScale(slider);
  return scale ? valueOnTrack(scale, slider.value) : parseFloat(slider.value);
}

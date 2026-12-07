/**
 * What a colour min/max slider reads and the boxes beside it show (slider-scales.js has the rounding).
 */
import { formatRangeValue, colorBoundToData } from '../../utils/array-stats.js';
import { formatOnTrack, trackDecimals, valueOnTrack } from '../../utils/slider-scales.js';

/**
 * A colour bound as the Min/Max boxes show it: in data units, also under a
 * log colour scale, where settings hold log10 (array-stats.js). With the
 * slider's `scale` the value keeps the track's decimals (formatOnTrack),
 * the same text on a drag and on a redraw; under Log the data value keeps
 * as many significant digits as the log10 track resolves. Without a scale:
 * three significant digits.
 */
export function colorBoundText(settings, v, scale = null) {
  const log = !!(settings.color && settings.color.log);
  const data = colorBoundToData(v, log);
  if (!scale) return formatRangeValue(data);
  if (!log) return formatOnTrack(scale, data);
  const d = trackDecimals(scale, 0);
  const n = Number(data);
  return Number.isFinite(n) ? String(Number(n.toPrecision(Math.max(3, (d ?? 2) + 1)))) : '';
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

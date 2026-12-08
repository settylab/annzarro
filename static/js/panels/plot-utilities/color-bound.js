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

/** The scale of a colour min/max slider (jQuery, or an element). */
export function sliderScale(slider) {
  return jQuery(slider).data('scale') || null;
}

/** The colour value a min/max slider shows (its scale, else its raw value), rounded to the track's decimals. */
export function colorSliderValue(slider) {
  const scale = sliderScale(slider);
  return scale ? valueOnTrack(scale, slider.value) : parseFloat(slider.value);
}

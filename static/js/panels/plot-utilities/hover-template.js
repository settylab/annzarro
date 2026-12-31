/**
 * The hover label of a plot's point: its name, then each value under the name its axis or colour has. plot-make.js
 * (`applyHoverInfo`) sets it on the traces and adds the Hover picker's columns.
 */
import { axisTitle } from './plot-make-helper.js';
import { colourTitle } from '../../utils/plot-titles.js';
import { isGreyTrace } from '../../utils/trace-marks.js';

export function formatHoverValue(v) {
  if (v === null || v === undefined) return 'NA';
  if (typeof v === 'number') {
    if (!Number.isFinite(v)) return 'NA';
    return Number.isInteger(v) ? String(v) : String(Number(v.toPrecision(4)));
  }
  return String(v);
}

/** The colour's name in a hover label, on one line; '' when nothing colours the points. */
export function hoverColourName(settings) {
  return colourTitle(settings.color).replace(/<br>/g, ' · ');
}

/** Whether a label of `trace` already says the hover column `source`: the same column on an axis, or as the colour. */
export function hoverSaysIt(source, settings, trace, data) {
  const same = (s) => !!s && ['type', 'key', 'column', 'layer'].every((k) => (s[k] || '') === (source[k] || ''));
  if ([settings.x, settings.y, settings.z].some(same)) return true;
  if (!same(settings.color)) return false;
  if (trace.marker && Array.isArray(trace.marker.color) && trace.marker.colorscale !== undefined) return !data.colorLog;   // log10 is another value
  return !!trace._azLabels || (data.colorType === 'categorical' && !!trace.name && !isGreyTrace(trace));
}

export function hoverTemplateFor(trace, settings, data) {
  // each value under the name its axis or colour bar has
  const axis = (a) => axisTitle(settings, a);
  const colour = hoverColourName(settings);
  let t = `%{text}<br>${axis('x')}: %{x:.4~g}<br>${axis('y')}: %{y:.4~g}`;
  if (settings.z) t += `<br>${axis('z')}: %{z:.4~g}`;
  if (trace.marker && Array.isArray(trace.marker.color) && trace.marker.colorscale !== undefined) {
    t += `<br>${data.colorLog ? 'log10 ' : ''}${colour || 'c'}: %{marker.color:.4~g}`;
  } else if (Array.isArray(trace._azLabels)) {
    // a colour group's trace (many categories): each point's category is in hovertext
    return t + '%{hovertext}<extra></extra>';
  } else if (data.colorType === 'categorical' && trace.name && !isGreyTrace(trace)) {
    t += `<br>${colour ? `${colour}: ` : ''}${trace.name}`;
  }
  if (data.hoverExtra && data.hoverExtra.length) t += '%{hovertext}';
  return t + '<extra></extra>';
}

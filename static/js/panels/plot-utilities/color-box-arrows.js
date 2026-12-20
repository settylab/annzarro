/**
 * The colour Min and Max boxes of a Cell or Gene Plot: what a typed value says about Log (the hint under the boxes), and the
 * arrows that step a box by one notch of the slider beside it (ui/notch-stepper.js; amendment 2026-12-07c).
 */
import { colorBoundFromData } from '../../utils/array-stats.js';
import { nextNotch } from '../../utils/slider-scales.js';
import { bindNotchStepper, addNotchButtons } from '../../ui/notch-stepper.js';
import { colorBoundText, sliderScale } from './color-bound.js';
import { notePlotChange } from './plot-undo.js';

/**
 * The line under the boxes where the user is looking, and the reading of a typed value.
 * `logHint(text, refused)`: a limit with no log10 is refused (red), one that is floored is explained (muted); empty clears it.
 * `typedBound(which, text)`: the boxes take data values, also under Log (settings then hold log10): typing 82 means 82, not 10^82.
 * It returns the drawn value, null for an empty or non-numeric text, undefined for a refused one.
 */
export function boundHelpers({ settings, data, $hint }) {
  const logHint = (text, refused = false) => {
    $hint.text(text || '').prop('hidden', !text)
      .toggleClass('text-danger', !!text && refused).toggleClass('text-muted', !!text && !refused);
  };
  const typedBound = (which, text) => {
    const typed = text !== '' ? parseFloat(text) : null;
    if (typed === null || !Number.isFinite(typed)) return typed;
    const log = !!(settings.color && settings.color.log);
    const { value, note, refused } = colorBoundFromData(typed, log, which, data.colorLog ? data.colorLog.floor : null);
    logHint(refused || note, !!refused);
    return refused ? undefined : value;
  };
  return { logHint, typedBound };
}

/**
 * Step the Min or Max box by the notches of its slider. A step is what typing the value of that notch does (`apply`, the typed
 * path): nothing stops at the other limit. Typed text not yet applied is applied first.
 * @param {Object} o
 * @param {'min'|'max'} o.which
 * @param {Object} o.$input - the box (it gets its buttons here) @param {Object} o.$slider
 * @param {Object} o.settings @param {string} o.id
 * @param {(which: string, value: number) => void} o.apply - the typed path of the limit (writes settings, thumbs, plot)
 * @param {(text: string, refused?: boolean) => void} o.logHint
 * @returns {() => void}
 */
export function bindColorBoxArrows({ which, $input, $slider, settings, id, apply, logHint }) {
  const key = which === 'min' ? 'colorMin' : 'colorMax';
  const input = $input[0];
  // a limit nobody set shows the end drawn (panel-ui-update.js showColorRange): going in and out of its box sets nothing
  const shown = () => colorBoundText(settings, settings[key] ?? ($input.data('drawn') || [])[which === 'min' ? 0 : 1], sliderScale($slider));
  const commit = () => { if (input.value !== shown()) $input.trigger('change'); };
  // Enter sets the number shown, also the end drawn of a limit nobody set (no change event fires for it)
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter' && settings[key] == null && input.value !== '' && input.value === shown()) $input.trigger('change'); });
  const step = (dir, count) => {
    const scale = sliderScale($slider);
    if (!scale) return;
    const at = Number.isFinite(settings[key]) ? settings[key] : which === 'min' ? scale.min : scale.max;
    const next = nextNotch(scale, which === 'min' ? 'low' : 'high', at, dir, count);
    if (!next) return;
    $slider.val(next.t);                        // the thumb stands on the notch, so a redraw leaves it there (thumbHolds)
    apply(which, next.value);
    $input.val(shown());
    logHint('');
    notePlotChange(id);
  };
  const { up, down } = addNotchButtons(input, `color ${which === 'min' ? 'minimum' : 'maximum'}`);
  return bindNotchStepper({ input, up, down, step, commit });
}

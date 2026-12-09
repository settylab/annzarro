/**
 * The Size and Opacity boxes of a Cell or Gene Plot step by one step of the slider beside them (ui/notch-stepper.js; design 0.9.1).
 *
 * The slider is a log track read through its own rounding (two significant digits; in 2D a size is also snapped to the steps scattergl
 * draws), so a step is the next notch whose VALUE differs from the box, and ten steps are ten values. A step puts the number in the
 * box and fires the box's own `change`, which is what typing does: the same settings, the end of Auto, the same redraw and undo step.
 */
import { nextNotch, valueAt, roundSig } from '../../utils/slider-scales.js';
import { bindNotchStepper, addNotchButtons } from '../../ui/notch-stepper.js';

/**
 * @param {Object} o
 * @param {Object} o.$input - the number box (it gets its buttons here)
 * @param {Object} o.scale - the slider's log scale
 * @param {(v: number, other: (x: number) => number) => number} o.snap - how a value read off the track is snapped (listeners.js)
 * @param {() => number} o.current - the value now: the setting, which an automatic one also holds
 * @param {string} o.what - "point size": the buttons' names
 * @returns {() => void} removes the listeners
 */
export function bindPointBoxArrows({ $input, scale, snap, current, what }) {
  const input = $input[0];
  const read = (t) => snap(valueAt(scale, t), roundSig);
  const commit = () => { if (input.value !== String(current())) $input.trigger('change'); };
  const step = (dir, count) => {
    const next = nextNotch(scale, 'low', current(), dir, count, read);
    if (!next) return;
    input.value = String(next.value);
    $input.trigger('change');
  };
  const { up, down } = addNotchButtons(input, what);
  return bindNotchStepper({ input, up, down, step, commit });
}

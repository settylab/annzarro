/**
 * A plain number box that belongs to a linear slider steps like the boxes of the other sliders (ui/notch-stepper.js, design 0.9.1):
 * arrows beside the box, Up/Down one step of the slider, Shift and Page Up/Down ten, no change by the wheel.
 *
 * The slider's grid is the box's own `min`, `max` and `step` attributes (a percent field's, already scaled): a step is the next multiple of
 * `step` counted from `min` (`gridStep`, utils/slider-scales.js), and the box then takes `step="any"` so a typed value off the grid is not
 * a validity error. The arrows go on past the slider's end up to the box's own `max`. An empty box steps from its `data-step-from`
 * (the default it shows as its placeholder). A step writes the number and fires the box's `change`, so the field commits exactly as
 * typing does: one undo step.
 */
import { gridStep } from '../utils/slider-scales.js';
import { bindNotchStepper, addNotchButtons } from './notch-stepper.js';

/**
 * @param {HTMLInputElement} input - the number box, already inside its row (the buttons wrap it there)
 * @param {string} what - the field's name in lower case: the buttons' names
 * @returns {() => void} removes the listeners
 */
export function stepBox(input, what) {
    const num = (v) => (v === '' || v === null || v === undefined ? NaN : Number(v));
    const lo = num(input.min), hi = num(input.max), given = num(input.step);
    const step = given > 0 ? given : Number.isFinite(hi - lo) ? (hi - lo) / 100 : 1;
    input.step = 'any';
    const take = (dir, count) => {
        const text = input.value.trim();
        const from = text === '' ? num(input.dataset.stepFrom) : Number(text);
        const at = Number.isFinite(from) ? from : Number.isFinite(lo) ? lo : 0;
        const next = gridStep(at, dir, count, { min: Number.isFinite(lo) ? lo : 0, max: Number.isFinite(hi) ? hi : Infinity, step });
        if (next === null) return;
        input.value = String(next);
        input.dispatchEvent(new Event('change', { bubbles: true }));
    };
    const { up, down } = addNotchButtons(input, what);
    return bindNotchStepper({ input, up, down, step: take });
}

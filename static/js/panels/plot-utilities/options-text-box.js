/**
 * The text or number box of a Plot Options field (options-popover.js): the input and its commit rules.
 *  - A number box commits on change and on Enter; an empty box writes the default (null); `ignoreBelow`: a value under the least
 *    is not taken (the box goes back), rather than made the least. `live`: the plot follows each keystroke (the Cell Plot and Gene
 *    Plot's boxes always did), and with `ignoreBelow` a half-typed value under the least is not taken.
 *  - A text box commits its text.
 */
import { el } from './el.js';

/**
 * @param {Object} field - a `text` or `number` field
 * @param {string} id - the input's element id
 * @param {(value: *) => void} set - commits the field's value
 * @param {() => void} paint - puts the box back to the value stored
 * @returns {HTMLInputElement}
 */
export function textOrNumberBox(field, id, set, paint) {
    const number = field.type === 'number';
    const input = el('input', { type: number ? 'number' : 'text', id, class: `form-control form-control-sm ${number ? 'az-pop-num' : 'az-pop-text'}`,
        data: { option: field.id }, autocomplete: 'off',
        ...(number ? { min: field.min, max: field.max, step: field.step ?? 'any' } : { maxlength: field.maxlength }) });
    const commitIt = () => {
        const raw = input.value.trim();
        if (!number) { set(raw); return; }
        if (raw === '') { set(null); return; }
        const v = Number(raw);
        if (!Number.isFinite(v) || (field.ignoreBelow && v < field.min)) { paint(); return; }
        set(v);
    };
    input.addEventListener('change', commitIt);
    if (field.live) input.addEventListener('input', commitIt);
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); commitIt(); } });
    return input;
}

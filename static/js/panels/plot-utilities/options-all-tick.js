/**
 * The All tick beside a number box that also takes the word "all" (`allTick` fields: Entries, at most; options-schema.js,
 * utils/legend-length.js). Ticking stores "all" and switches the box off with the reason; unticking stores the number the box
 * held (or the one it last had, or the kind's usual), and a number equal to the default is stored as absent by the schema.
 * Used by options-popover.js.
 */
import { el } from './el.js';
import { LEGEND_LENGTH_WORDS as W } from '../../utils/vocabulary-legend-length.js';
import { LEGEND_ALL } from '../../utils/legend-length.js';
import { defaultOf } from './options-schema.js';

/**
 * The tick of `field`, to sit beside its box `input`.
 * @param {Object} field
 * @param {string} id - the box's element id; the tick's is `<id>-all`
 * @param {HTMLInputElement} input - the number box
 * @param {(value: *) => void} set - commits the field's value
 * @param {() => ?number} usual - the number to store on unticking when the box has none: the kind's default, else the field's `numberDefault`
 */
export function allTickOf(field, id, input, set, usual) {
    const box = el('input', { type: 'checkbox', id: `${id}-all`, class: 'form-check-input', data: { option: `${field.id}All` } });
    const label = el('label', { class: 'az-pop-check az-pop-all-tick', for: box.id }, box, ` ${W.all}`);
    const state = { last: null };
    box.addEventListener('change', () => {
        if (box.checked) { set(LEGEND_ALL); return; }
        const typed = Number(input.value);
        set(input.value.trim() !== '' && Number.isFinite(typed) ? typed : (state.last ?? usual()));
    });
    return { box, label, state };
}

/**
 * The box and the tick as the value says (at every paint).
 * @param {Object} tick - `allTickOf`'s
 * @param {HTMLInputElement} input
 * @param {*} value - the field's value now
 * @param {number} placeholder - what the box shows while it holds no number
 * @param {boolean} off - the control is switched off for another reason
 */
export function paintAllTick(tick, input, value, placeholder, off) {
    const all = value === LEGEND_ALL;
    tick.box.checked = all;
    tick.box.disabled = !!off;
    if (typeof value === 'number') tick.state.last = value;
    input.placeholder = String(placeholder);
    if (all) {
        if (document.activeElement !== input) input.value = '';
        input.disabled = true;
        input.title = W.allOn;
        input.dataset.allOn = '1';
    } else if (input.dataset.allOn) {
        input.disabled = !!off;
        input.removeAttribute('title');
        delete input.dataset.allOn;
    }
}

/** The number an All-tick field's box shows, and stores on unticking when it has none of its own: the field's `numberDefault`, else the kind's default. */
export function numberFallback(field, kind, config) {
    const d = defaultOf(field, kind, config);
    return typeof field.numberDefault === 'number' ? field.numberDefault : typeof d === 'number' ? d : field.min;
}

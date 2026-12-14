/**
 * The Cell Count Plot's choice for values outside a stored range (design "one binning editor" A2): kept in the end bins or
 * left out, with the sentence that says how many. No cell is dropped without it being said, so the row stands wherever a
 * range is stored and the host offers the choice (`profile.outsideChoice`).
 */
import { EDITOR_WORDS as W } from '../../utils/vocabulary-binning.js';
import { outsideOf, outsideCells, setOutside } from './binning-model.js';

/**
 * @param {{h: Function, group: string, binning: Object, info: ?Object, profile: Object, apply: Function, name: string}} o
 *   `apply(binning, undoText)` commits one step
 * @returns {HTMLElement[]} the radios' row and the sentence under it
 */
export function outsideRows({ h, group, binning, info, profile, apply, name }) {
    const now = outsideOf(binning, profile);
    const radio = (how) => {
        const input = h('input', { type: 'radio', name: group, value: how, class: `pbc-outside-${how}`, checked: now === how,
            on: { change: () => { if (input.checked) apply(setOutside(binning, how, profile), W.outside.undo[how](name)); } } });
        return h('label', { class: 'pbc-radio az-pop-check', title: W.outside[how].tip }, input, ` ${W.outside[how].label}`);
    };
    const n = outsideCells(info, now);
    return [
        h('div', { class: 'pbc-row pbc-outside az-pop-field' },
            h('div', { class: 'pbc-edges', role: 'radiogroup', aria: { label: W.outside.label } }, h('span', { class: 'pbc-field__name az-pop-field__label', text: W.outside.label }),
                radio('clamp'), radio('exclude'))),
        h('div', { class: 'pbc-help pbc-outside-help az-pop-help', role: 'status', text: n === null ? '' : W.outside.sentence(n, now) })
    ];
}

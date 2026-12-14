/**
 * The population of a binned factor's edges (design "Edges from"): the Edges from radios and the sentences that say
 * whose cells the edges came from. Pure sentences first; the row takes the control's helpers so that it needs nothing
 * of the control's file.
 */
import { BINNING_WORDS as W } from '../../utils/vocabulary-binning.js';

/** The line that names the population the edges came from (SHR-16). */
export function edgesLine(info) {
    if (!info || !Number.isInteger(info.edges_n)) return '';
    return info.edges_from === 'all' || info.edges_from === 'shown' ? W.edgesLine(info.edges_n, info.edges_from) : '';
}

/** The population as a phrase, for "Frozen from equal count on ...". */
export function populationPhrase(info) {
    if (!info || !Number.isInteger(info.edges_n)) return W.populationUnknown;
    return W.population(info.edges_n, info.edges_from === 'all' ? 'all' : 'shown');
}

export const movedLine = (n) => W.moved(n);

/**
 * The Edges from radios, as a row.
 * @param {{h: Function, group: string, binning: Object, apply: Function, name: string, write: Function}} o
 *   `fallback` is the population when none is stored (all cells in a grouping, the cells shown on a count plot);
 *   `write(population)` is the stored binning with that choice; `apply(binning, undoText)` commits it
 */
export function edgesRow({ h, group, binning, apply, name, write, fallback }) {
    const radio = (value) => {
        const input = h('input', { type: 'radio', name: group, value, checked: (binning.edges_from || fallback) === value,
            on: { change: () => { if (input.checked) apply(write(value), `edges from ${W[value].undo} of ${name}`); } } });
        return h('label', { class: 'pbc-radio az-pop-check', title: W[value].tip }, input, ` ${W[value].label}`);
    };
    return h('div', { class: 'pbc-row az-pop-field' },
        h('div', { class: 'pbc-edges', role: 'radiogroup', aria: { label: W.edgesFrom } }, h('span', { class: 'pbc-field__name az-pop-field__label', text: W.edgesFrom }),
            radio('shown'), radio('all')));
}

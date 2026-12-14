/**
 * The population of a binned factor's edges (design "Edges from"): the Edges from radios and the sentences that say
 * whose cells the edges came from. Pure sentences first; the row takes the control's helpers so that it needs nothing
 * of the control's file.
 */
import { BINNING_WORDS as W } from '../../utils/vocabulary-binning.js';

import { normalizeBinning } from '../../utils/binning.js';

const keptOf = (info) => !!info && info.edges_within === 'kept';

/** The line that names the population the edges came from (SHR-16). */
export function edgesLine(info) {
    if (!info || !Number.isInteger(info.edges_n)) return '';
    return info.edges_from === 'all' || info.edges_from === 'shown' ? W.edgesLine(info.edges_n, info.edges_from, keptOf(info)) : '';
}

/** The population as a phrase, for "Frozen from equal count on ...". */
export function populationPhrase(info) {
    if (!info || !Number.isInteger(info.edges_n)) return W.populationUnknown;
    return W.population(info.edges_n, info.edges_from === 'all' ? 'all' : 'shown', keptOf(info));
}

export const movedLine = (n, within = 'population') => W.moved(n, within === 'kept');

/**
 * The cells the edges came from changed under an unchanged recipe (the cell subset moved, or a factor above did): the new
 * count, else null. Said under the cell subset and under kept, whose cells move; never under all cells alone.
 * @param {?{sig: string, n: number, from: string, within?: string}} last - the reply of the last draw
 */
export function movedNotice(last, sig, info) {
    if (!last || !info || !Number.isInteger(info.edges_n) || last.sig !== sig || last.n === info.edges_n) return null;
    const kept = keptOf(info);
    const moves = (from, within) => from === 'shown' || within === 'kept';
    return moves(last.from, last.within) && moves(info.edges_from, kept ? 'kept' : 'population') ? info.edges_n : null;
}

/** The binning with its Within choice written; a stored default is dropped by the normaliser. */
export function setEdgesWithin(binning, within, options) {
    return normalizeBinning({ ...binning, edges_within: within }, options).binning;
}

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
            radio('all'), radio('shown')));
}

/**
 * The check under Edges from: the edges within the cells that the factors above keep. A line under it says when no factor
 * above can leave cells out, so that the check changes nothing yet.
 * @param {{h: Function, binning: Object, apply: Function, name: string, write: Function, aboveLeaves: boolean}} o
 */
export function withinRow({ h, binning, apply, name, write, aboveLeaves }) {
    const input = h('input', { type: 'checkbox', class: 'pbc-edges-kept', checked: binning.edges_within === 'kept',
        on: { change: () => apply(write(input.checked ? 'kept' : 'population'), `${input.checked ? W.within.undoKept : W.within.undoAll} of ${name}`) } });
    return h('div', { class: 'pbc-row pbc-within az-pop-field' },
        h('label', { class: 'pbc-within__check az-pop-check', title: W.within.tip }, input, ` ${W.within.label}`),
        ...(aboveLeaves ? [] : [h('div', { class: 'pbc-within-help az-pop-help', text: W.within.nothing })]));
}

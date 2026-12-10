/**
 * The hint in the Count Plot's Values pop-over that says where the numbers in a heatmap's or a 2D histogram's cells are chosen: the
 * Cell-Gene Plot has a Print values box there, the Count Plot has its Labels control in the plot's own controls. The hint is a line of
 * help with a link that closes the pop-over and focuses that control. It stores nothing and shows only for the modes with cells.
 */

/** The modes whose cells can print numbers (controls-model.js `labels: true` with a rectangle). */
const HINT_MODES = Object.freeze(['heatmap', 'hist2d']);

/**
 * @param {Object} deps
 * @param {Function} deps.el - the panel's element maker
 * @param {{lead: string, link: string, tail: string}} deps.words - VOCABULARY.countPlot.colour.printHint
 * @param {Function} deps.open - called by the link: closes the pop-over and focuses the Labels control
 * @returns {{element: HTMLElement, paint: (config: Object) => void}}
 */
export function createValuesHint({ el, words, open }) {
    const link = el('button', { type: 'button', class: 'btn btn-link btn-sm p-0 align-baseline ccnt-print-hint__link', on: { click: open } }, words.link);
    const element = el('p', { class: 'az-pop-help ccnt-print-hint', hidden: true }, `${words.lead} `, link, words.tail);
    return { element, paint: (config) => { element.hidden = !HINT_MODES.includes(config && config.mode); } };
}

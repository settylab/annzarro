/**
 * What an empty panel shows in the middle of its drawing area: the steps still to do, each with the button that goes to its
 * control, ticked when done, and a sentence of help under them. Several steps are numbered; one step is a plain sentence.
 *
 * @param {Object} opts
 * @param {function} opts.el - the panel's DOM builder
 * @param {Array<{text: string, button: string, run: () => void}>} opts.steps
 * @param {string} [opts.label] - what the steps are for, read out before them
 * @param {string} [opts.note] - help under the steps
 * @returns {{element: HTMLElement, paint: (done: boolean[]) => void}} `paint` says which steps are done, in their order
 */
export function createSteps({ el, steps, label = '', note = '' }) {
    const items = steps.map(({ text, button, run }) => el('li', { data: { done: 'false' } }, el('span', { class: 'az-steps__text', text }), ' ',
        el('button', { type: 'button', class: 'btn btn-sm btn-outline-primary az-empty-action az-steps__go', on: { click: () => run() } }, button)));
    const list = el('ol', { class: 'az-steps__list', ...(label ? { aria: { label } } : {}) }, ...items);
    const element = el('div', { class: 'az-steps' }, list, ...(note ? [el('p', { class: 'az-steps__note', text: note })] : []));
    return {
        element,
        paint(done) { items.forEach((item, i) => { item.dataset.done = done[i] ? 'true' : 'false'; }); }
    };
}

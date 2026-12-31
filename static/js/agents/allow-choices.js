/**
 * What the user chooses when they allow an agent, whichever way it asked: the datasets it may read and whether it may see the view, with
 * what it reads and that it asks, said in words. The datasets offered are the ones the user has open and those they chose with "Choose datasets…"
 * (choose-datasets.js), never a list an agent supplied. Everything wider is chosen later, in the agent's row.
 */
import { h, button } from './dom.js';

const READS = 'It reads the names of columns, genes, embeddings and groups, how many cells each group has, and the lowest and highest value of a column of numbers. Group names can be sample or patient ids. It also reads the panel sets you can see.';
const VIEW = { off: 'Off: this agent does not see your view.', on: 'On: this page sends your view, with its panels\u2019 states, to AnnZarro, and the agent can read it.' };

const noImages = (policy) => !!policy && policy.images === 'off';

/** What an agent starts with, whichever way it came: said first, under who wants to connect. Where the administrator has images off, it gets none. */
export const asksWords = (policy) => h('p', { class: 'fw-semibold mb-2', text: noImages(policy) ? 'It gets no pictures: images are switched off here. It asks you before every change.' : 'It asks you before every picture and every change.' });

/** The tick for the view. Both sentences have one place, so nothing below moves as it is set. */
function viewTick(seen) {
    const input = h('input', { class: 'form-check-input', attrs: { type: 'checkbox', id: 'agents-allow-view', checked: seen, 'aria-describedby': 'agents-allow-view-about' } });
    const about = h('div', { class: 'form-text agents-one-of-two', attrs: { id: 'agents-allow-view-about' }, data: { on: seen } }, h('span', { text: VIEW.off }), h('span', { text: VIEW.on }));
    input.addEventListener('change', () => { about.dataset.on = String(input.checked); });
    return { input, nodes: [h('div', { class: 'form-check' }, input, h('label', { class: 'form-check-label', text: 'It may see my current view', attrs: { for: 'agents-allow-view' } })), about] };
}

/**
 * @param {{datasets: {path: string, label: string, off?: boolean}[], policy: object, seeView?: boolean, more: () => void}} p - `off`: its tick was cleared
 *     before; `more`: the user wants to choose others
 * @returns {{nodes: Node[], none: boolean, read: () => {datasets: string[], seeView: boolean}}} `none`: there is nothing to allow
 */
export function allowChoices({ datasets, policy, seeView = false, more }) {
    const twice = (label) => datasets.filter((d) => d.label === label).length > 1;
    const boxes = datasets.map((d, i) => {
        const input = h('input', { class: 'form-check-input', attrs: { type: 'checkbox', id: `agents-allow-ds-${i}`, checked: !d.off }, data: { path: d.path } });
        return { input, row: h('div', { class: 'form-check' }, input, h('label', { class: 'form-check-label', text: twice(d.label) ? d.path : d.label, attrs: { for: `agents-allow-ds-${i}`, title: d.path } })) };
    });
    const view = viewTick(seeView);
    const nodes = [
        h('div', { class: 'fw-semibold small', text: 'Datasets it may read' }),
        ...(boxes.length ? boxes.map((b) => b.row) : [h('div', { class: 'small text-muted', text: 'Open a dataset first, or choose some: an agent can only read the datasets you name here.' })]),
        h('div', { class: 'mt-1' }, button('Choose datasets\u2026', more, { focusKey: 'allow-choose' })),
        h('p', { class: 'small mt-2 mb-2', text: `${READS} ${noImages(policy) ? 'What it reads leaves' : 'What it reads and every picture leave'} this AnnZarro for wherever the agent runs.` }),
        ...view.nodes,
    ];
    return { nodes, none: !boxes.length, read: () => ({ datasets: boxes.filter((b) => b.input.checked).map((b) => b.input.dataset.path), seeView: view.input.checked }) };
}

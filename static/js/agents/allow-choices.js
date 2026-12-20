/**
 * What the user chooses when they allow an agent, whichever way it asked: the datasets it may read and whether it may see the view, with
 * what it can do said in words. The datasets offered are the ones the user has open, never a list an agent supplied.
 */
import { h } from './dom.js';

/**
 * @param {{datasets: {path: string, label: string}[], policy: object}} p
 * @returns {{nodes: Node[], any: boolean, read: () => {datasets: string[], seeView: boolean}}} `any`: whether a dataset is open at all
 */
export function allowChoices({ datasets, policy }) {
    const boxes = datasets.map((d, i) => {
        const input = h('input', { class: 'form-check-input', attrs: { type: 'checkbox', id: `agents-allow-ds-${i}`, checked: true }, data: { path: d.path } });
        return { input, row: h('div', { class: 'form-check' }, input, h('label', { class: 'form-check-label', text: d.label, attrs: { for: `agents-allow-ds-${i}`, title: d.path } })) };
    });
    const seeView = h('input', { class: 'form-check-input', attrs: { type: 'checkbox', id: 'agents-allow-view' } });
    const nodes = [
        h('p', { class: 'mb-1', text: 'If you allow it, it can:' }),
        h('ul', { class: 'small' },
            h('li', { text: 'read what the datasets you select contain: the names of columns, genes and embeddings, how many groups each column has and its range, and never the values of single cells.' }),
            h('li', { text: 'read the panel sets you can see and check them' }),
            h('li', { text: policy && policy.images === 'off' ? 'not receive drawings: images are switched off here' : 'ask to draw plots; each drawing asks you first, and its picture leaves this AnnZarro for wherever the agent runs' })),
        h('p', { class: 'small mb-1', text: 'It cannot change your view, accept anything for you or widen its own access.' }),
        h('div', { class: 'mt-2 fw-semibold small', text: 'Datasets it may read' }),
        ...(boxes.length ? boxes.map((b) => b.row) : [h('div', { class: 'small text-muted', text: 'Open a dataset first: an agent can only read the datasets you name here.' })]),
        h('div', { class: 'form-check mt-3' }, seeView, h('label', { class: 'form-check-label', text: 'Let this agent see my current view', attrs: { for: 'agents-allow-view' } })),
        h('div', { class: 'form-text', text: 'Off by default. With it, this page sends your view and its panels\u2019 states to AnnZarro while the agent is allowed, so the agent can read them. Without this, AnnZarro never receives your view.' }),
    ];
    return { nodes, any: boxes.length > 0, read: () => ({ datasets: boxes.filter((b) => b.input.checked).map((b) => b.input.dataset.path), seeView: seeView.checked }) };
}

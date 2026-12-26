/**
 * What the user chooses when they allow an agent, whichever way it asked: the datasets it may read and whether it may see the view, with
 * what it can do said in words. The datasets offered are the ones the user has open and those they chose with "Choose datasets…"
 * (choose-datasets.js), never a list an agent supplied.
 */
import { h, button } from './dom.js';
import { everyTick } from './every-dataset.js';

/**
 * @param {{datasets: {path: string, label: string, off?: boolean}[], policy: object, seeView?: boolean, every?: boolean, look?: () => Promise<object>, more: () => void}} p - `off`: its tick was cleared
 *     before; `more`: the user wants to choose others; `every`, `look`: see `everyTick`
 * @returns {{nodes: Node[], enable: (allow: HTMLButtonElement) => void, read: () => {datasets: string[], every?: boolean, seeView: boolean}}} `enable`: the button works only while there is something to allow
 */
export function allowChoices({ datasets, policy, seeView: seen = false, every = false, look, more }) {
    const twice = (label) => datasets.filter((d) => d.label === label).length > 1;
    const boxes = datasets.map((d, i) => {
        const input = h('input', { class: 'form-check-input', attrs: { type: 'checkbox', id: `agents-allow-ds-${i}`, checked: !d.off }, data: { path: d.path } });
        return { input, row: h('div', { class: 'form-check' }, input, h('label', { class: 'form-check-label', text: twice(d.label) ? d.path : d.label, attrs: { for: `agents-allow-ds-${i}`, title: d.path } })) };
    });
    const all = everyTick({ policy, checked: every, look });
    const seeView = h('input', { class: 'form-check-input', attrs: { type: 'checkbox', id: 'agents-allow-view', checked: seen } });
    const nodes = [
        h('p', { class: 'mb-1', text: 'If you allow it, it can:' }),
        h('ul', { class: 'small' },
            h('li', { text: 'read what the datasets you select contain: the names of columns, genes and embeddings, the names of the groups of a column, how many cells each has, and the lowest and highest value of a column of numbers. Group names can be sample or patient ids.' }),
            h('li', { text: 'read the panel sets you can see and check them' }),
            h('li', { text: policy && policy.images === 'off' ? 'not receive drawings: images are switched off here' : 'ask to draw plots; each drawing asks you first, and its picture leaves this AnnZarro for wherever the agent runs' })),
        h('p', { class: 'small mb-1', text: 'It cannot change your view, accept anything for you or widen its own access.' }),
        h('div', { class: 'mt-2 fw-semibold small', text: 'Datasets it may read' }),
        ...(boxes.length ? boxes.map((b) => b.row) : [h('div', { class: 'small text-muted', text: 'Open a dataset first, or choose some: an agent can only read the datasets you name here.' })]),
        h('div', { class: 'mt-1' }, button('Choose datasets\u2026', more, { focusKey: 'allow-choose' })),
        ...all.nodes,
        h('div', { class: 'form-check mt-3' }, seeView, h('label', { class: 'form-check-label', text: 'Let this agent see my current view', attrs: { for: 'agents-allow-view' } })),
        h('div', { class: 'form-text', text: 'Off by default. With it, this page sends your view and its panels\u2019 states to AnnZarro while the agent is allowed, so the agent can read them. Without this, AnnZarro never receives your view.' }),
        ...(all.nodes.length ? [h('div', { class: 'form-text', text: 'With every dataset ticked too, it sees the view of whichever dataset is open.' })] : []),
    ];
    return { nodes, enable: (allow) => { const set = () => { allow.disabled = !boxes.length && !all.on(); }; all.onChange(set); set(); }, read: () => ({ datasets: boxes.filter((b) => b.input.checked).map((b) => b.input.dataset.path), ...(all.nodes.length ? { every: all.on() } : {}), seeView: seeView.checked }) };
}

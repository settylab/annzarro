/**
 * The Allow dialog (amendment 1 "Pairing and approval", amendment 3 "Permissions"): what the agent will be able to do, in words, and
 * the one box that widens it. The dataset open now is selected; the view is not. The agent's name is agent text (framed); the datasets offered are the
 * ones the user has open, never a list an agent supplied.
 */
import { h, button, clock } from './dom.js';
import { agentName } from './frame.js';
import { openDialog } from './modal.js';
import { ALLOW_ONLY_AFTER, fromWords, howWords, transportWords, sameNameAs, otherWords } from './allow-facts.js';

/**
 * @param {{grant: object, datasets: {path: string, label: string}[], policy: object}} p
 * @returns {Promise<{datasets: string[], seeView: boolean} | null>} null when the user closes it
 */
export function askAllow({ grant, datasets, policy, grants = [], now = new Date() }) {
    return new Promise((resolve) => {
        let answer = null;
        const other = sameNameAs(grant, grants);
        const boxes = datasets.map((d, i) => {
            const input = h('input', { class: 'form-check-input', attrs: { type: 'checkbox', id: `agents-allow-ds-${i}`, checked: true }, data: { path: d.path } });
            return { input, row: h('div', { class: 'form-check' }, input, h('label', { class: 'form-check-label', text: d.label, attrs: { for: `agents-allow-ds-${i}`, title: d.path } })) };
        });
        const seeView = h('input', { class: 'form-check-input', attrs: { type: 'checkbox', id: 'agents-allow-view' } });
        const body = [
            h('p', {}, agentName(grant.name), ' wants to connect.'),
            h('dl', { class: 'agents-came small mb-2' },
                h('dt', { text: 'From' }), h('dd', { class: 'mb-0', text: fromWords(grant.last_address) || 'no address was recorded' }),
                ...(howWords(grant, now) ? [h('dt', { text: 'How' }), h('dd', { class: 'mb-0', text: howWords(grant, now) })] : []),
                ...(transportWords(grant) ? [h('dt', { text: 'Connection' }), h('dd', { class: 'mb-0', text: transportWords(grant) })] : []),
                h('dt', { text: 'When' }), h('dd', { class: 'mb-0', text: clock(grant.created, now) || 'now' })),
            ...(other ? [h('p', { class: 'small fw-semibold' }, 'You already have an agent named ', agentName(other.name || grant.name), `${otherWords(other, now)}. This is another one.`)] : []),
            h('p', { class: 'small fw-semibold', text: ALLOW_ONLY_AFTER }),
            h('p', { class: 'mb-1', text: 'If you allow it, it can:' }),
            h('ul', { class: 'small' },
                h('li', { text: 'read what the datasets you select contain: the names of columns, genes and embeddings, how many groups each column has and its range, and never the values of single cells.' }),
                h('li', { text: 'read the panel sets you can see and check them' }),
                h('li', { text: policy && policy.images === 'off' ? 'not receive drawings: images are switched off here' : 'ask to draw plots; each drawing asks you first, and its picture leaves this AnnZarro for wherever the agent runs' })),
            h('p', { class: 'small mb-1', text: 'It cannot change your view, accept anything for you or widen its own access.' }),
            h('div', { class: 'mt-2 fw-semibold small', text: 'Datasets it may read' }),
            ...(boxes.length ? boxes.map((b) => b.row) : [h('div', { class: 'small text-muted', text: 'Open a dataset first: an agent can only read the datasets you name here.' })]),
            h('div', { class: 'form-check mt-3' }, seeView, h('label', { class: 'form-check-label', text: 'Let this agent see my current view', attrs: { for: 'agents-allow-view' } })),
            h('div', { class: 'form-text', text: 'Off by default. With it, this page sends your view and its panels’ states to AnnZarro while the agent is allowed, so the agent can read them. Without this, AnnZarro never receives your view.' }),
        ];
        const dialog = openDialog({
            title: 'Allow this agent?',
            body,
            footer: [],
            onHidden: () => resolve(answer),
        });
        const footer = dialog.el.querySelector('.modal-footer');
        const allow = button('Allow', () => {
            const chosen = boxes.filter((b) => b.input.checked).map((b) => b.input.dataset.path);
            if (!chosen.length) { dialog.setError('Select at least one dataset.'); return; }
            answer = { datasets: chosen, seeView: seeView.checked };
            dialog.hide();
        }, { kind: 'primary', focusKey: 'allow-confirm' });
        if (!boxes.length) allow.disabled = true;
        footer.append(button('Cancel', () => dialog.hide()), allow);
        dialog.show();
    });
}

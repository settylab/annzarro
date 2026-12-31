/**
 * The Allow dialog (amendment 1 "Pairing and approval", amendment 3 "Permissions"): what the agent will be able to do, in words, and
 * the one box that widens it. The dataset open now is selected; the view is not (`allow-choices.js`). The agent's name is agent text (framed).
 */
import { h, button } from './dom.js';
import { agentName } from './frame.js';
import { openDialog } from './modal.js';
import { allowChoices, asksWords } from './allow-choices.js';
import { THIS_PAGE } from './connect-words.js';
import { ALLOW_ONLY_AFTER, cameWords, sameNameAs, otherWords } from './allow-facts.js';

/**
 * @param {{grant: object, datasets: {path: string, label: string, off?: boolean}[], policy: object, seeView?: boolean, note?: string|null}} p - `note`: why it is asked again
 * @returns {Promise<{datasets: string[], seeView: boolean, more?: boolean} | null>} null when the user closes it; `more`: they want to choose other datasets first
 */
export function askAllow({ grant, datasets, policy, grants = [], seeView = false, note = null, now = new Date() }) {
    return new Promise((resolve) => {
        let answer = null;
        const other = sameNameAs(grant, grants);
        const choices = allowChoices({ datasets, policy, seeView, more: () => { answer = { ...choices.read(), more: true }; dialog.hide(); } });
        const body = [
            h('p', {}, agentName(grant.name), ' wants to connect.'),
            asksWords(policy),
            h('p', { class: 'agents-came small text-muted mb-2', text: cameWords(grant, now, 'From an address that was not recorded') }),
            ...(other ? [h('p', { class: 'small fw-semibold' }, 'You already have an agent named ', agentName(other.name || grant.name), `${otherWords(other, now)}. This is another one.`)] : []),
            h('p', { class: 'small fw-semibold', text: ALLOW_ONLY_AFTER }),
            ...(grant.way === undefined ? [] : [h('p', { class: 'small', text: THIS_PAGE })]),
            ...choices.nodes,
        ];
        const dialog = openDialog({
            title: 'Allow this agent?',
            body,
            footer: [],
            onHidden: () => resolve(answer),
        });
        const footer = dialog.el.querySelector('.modal-footer');
        const allow = button('Allow', () => {
            const chosen = choices.read();
            if (!chosen.datasets.length) { dialog.setError('Select at least one dataset.'); return; }
            answer = chosen;
            dialog.hide();
        }, { kind: 'primary', focusKey: 'allow-confirm' });
        allow.disabled = choices.none;
        footer.append(button('Cancel', () => dialog.hide()), allow);
        if (note) dialog.setError(note);
        dialog.show();
    });
}

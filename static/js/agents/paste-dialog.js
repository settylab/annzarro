/**
 * The question after a request code was pasted (contract 0.10.0, 6.3 step 3): the code as it was read, what the agent may have, and which
 * agent it replaces. Its Allow is the Allow: the agent that comes with this code is connected without another question.
 */
import { h, button, quoted } from './dom.js';
import { openDialog } from './modal.js';
import { allowChoices } from './allow-choices.js';
import { ONLY_YOUR_OWN, THIS_PAGE } from './connect-words.js';

/**
 * @param {{code: string, datasets: {path: string, label: string}[], policy: object, agents: {id: string, name: string}[]}} p - `agents`: the allowed ones
 * @returns {Promise<{datasets: string[], seeView: boolean, replaces: string|null} | null>} null when the user closes it
 */
export function askPaste({ code, datasets, policy, agents }) {
    return new Promise((resolve) => {
        let answer = null;
        const choices = allowChoices({ datasets, policy });
        const replaces = h('select', { class: 'form-select form-select-sm', attrs: { id: 'agents-paste-replaces' } },
            h('option', { text: 'none', attrs: { value: '' } }), ...agents.map((a) => h('option', { text: quoted(a.name), attrs: { value: a.id } })));
        const body = [
            h('p', { class: 'mb-1' }, 'The request code your agent printed:'),
            h('p', { class: 'agents-code', text: code }),
            h('p', { class: 'small', text: THIS_PAGE }),
            ...choices.nodes,
            ...(agents.length ? [h('div', { class: 'mt-3' }, h('label', { class: 'form-label small fw-semibold mb-1', text: 'This agent replaces', attrs: { for: 'agents-paste-replaces' } }), replaces,
                h('div', { class: 'form-text', text: 'The agent you choose here ends when this one connects.' }))] : []),
            h('p', { class: 'small fw-semibold mt-3 mb-0', attrs: { id: 'agents-paste-own' }, text: ONLY_YOUR_OWN }),
        ];
        const dialog = openDialog({ title: 'Allow the agent with this code?', body, footer: [], onHidden: () => resolve(answer) });
        const allow = button('Allow', () => {
            const chosen = choices.read();
            if (!chosen.datasets.length) { dialog.setError('Select at least one dataset.'); return; }
            answer = { ...chosen, replaces: replaces.value || null };
            dialog.hide();
        }, { kind: 'primary', focusKey: 'paste-confirm', attrs: { 'aria-describedby': 'agents-paste-own' } });
        if (!choices.any) allow.disabled = true;
        dialog.el.querySelector('.modal-footer').append(button('Cancel', () => dialog.hide()), allow);
        dialog.show();
    });
}

/**
 * The question after a request code was pasted (contract 0.10.0, 6.3 step 3): the code as it was read, what the agent may have, and which
 * agent it replaces. Its Allow is the Allow: the agent that comes with this code is connected without another question.
 */
import { h, button, quoted, clock } from './dom.js';
import { WAY } from './connect-words.js';
import { fromWords } from './allow-facts.js';
import { openDialog } from './modal.js';
import { allowChoices } from './allow-choices.js';
import { ONLY_YOUR_OWN, THIS_PAGE } from './connect-words.js';

/** What tells an agent from another one of the same name. */
const alike = (a) => [` since ${clock(a.created, new Date(0))}`, fromWords(a.last_address) && `from ${fromWords(a.last_address)}`, WAY[a.way]].filter(Boolean).join(', ');

/**
 * @param {{code: string, datasets: {path: string, label: string, off?: boolean}[], policy: object, agents: {id: string, name: string}[], seeView?: boolean, every?: boolean,
 *     look?: () => Promise<object>, replaces?: string|null, note?: string|null}} p - `agents`: the allowed ones; `note`: why it is asked again
 * @returns {Promise<{datasets: string[], every?: boolean, seeView: boolean, replaces: string|null, more?: boolean} | null>} null when the user closes it; `more`: they want to
 *     choose other datasets first
 */
export function askPaste({ code, datasets, policy, agents, seeView = false, every = false, look, replaces: replaced = null, note = null }) {
    return new Promise((resolve) => {
        let answer = null;
        const choices = allowChoices({ datasets, policy, seeView, every, look, more: () => { answer = { ...choices.read(), replaces: replaces.value || null, more: true }; dialog.hide(); } });
        const replaces = h('select', { class: 'form-select form-select-sm', attrs: { id: 'agents-paste-replaces' } },
            h('option', { text: 'none', attrs: { value: '' } }), ...agents.map((a) => h('option', { text: agents.some((b) => b !== a && b.name === a.name) ? `${quoted(a.name)}${alike(a)}` : quoted(a.name), attrs: { value: a.id, selected: a.id === replaced } })));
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
            if (!chosen.datasets.length && !chosen.every) { dialog.setError('Select at least one dataset.'); return; }
            answer = { ...chosen, replaces: replaces.value || null };
            dialog.hide();
        }, { kind: 'primary', focusKey: 'paste-confirm', attrs: { 'aria-describedby': 'agents-paste-own' } });
        choices.enable(allow);
        dialog.el.querySelector('.modal-footer').append(button('Cancel', () => dialog.hide()), allow);
        if (note) dialog.setError(note);
        dialog.show();
    });
}

/**
 * Text an agent wrote (a name, a description, a reason) is shown only as text, in a framed block labelled with the agent's name, in a
 * style no AnnZarro message uses, with no links and no markup (amendment 1, "The button and the panel").
 */
import { h } from './dom.js';
import { oneLine, cleanBlock } from './connect-prompt.js';

/**
 * @param {string} agentName - the agent's chosen name (cleaned to one line here)
 * @param {string} text - what the agent wrote (kept as text; line breaks kept, at most `max` characters)
 * @param {{max?: number, label?: string}} [opts] `label` replaces the "<name> wrote" caption
 * @returns {HTMLElement}
 */
export function agentText(agentName, text, { max = 300, label } = {}) {
    const name = oneLine(agentName || 'An agent', 40);
    const cut = cleanBlock(text, max);
    return h('figure', { class: 'agents-frame', attrs: { role: 'group', 'aria-label': label || `Written by the agent ${name}` } },
        h('figcaption', { class: 'agents-frame-label', text: label || `${name} wrote` }),
        h('div', { class: 'agents-frame-text', text: cut }));
}

/** An agent's name as a frame of its own (the name is agent text too). */
export function agentName(name) {
    const clean = oneLine(name || 'An agent', 40);
    return h('span', { class: 'agents-frame agents-frame-inline', attrs: { 'aria-label': `Agent name: ${clean}` } }, h('span', { class: 'agents-frame-tag', text: 'agent' }), h('span', { class: 'agents-frame-text', text: clean }));
}

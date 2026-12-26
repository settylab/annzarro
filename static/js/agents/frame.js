/**
 * Text an agent wrote (a name, a description, a reason) is shown only as text, in a framed block labelled with the agent's name, in a
 * style no AnnZarro message uses, with no links and no markup (amendment 1, "The button and the panel").
 */
import { limits } from './contract.js';
import { h, framed, quoted } from './dom.js';
import { oneLine, cleanBlock } from './connect-prompt.js';

/** The caption of a frame: the name through the one framing helper, then AnnZarro's word; `label` may be parts (strings and nodes). */
const caption = (name, label) => (label ? [].concat(label) : [framed(name || 'An agent', limits.nameChars), ' wrote']);
/** The same as one string, for the aria label: the name is quoted there. */
const captionText = (name, label) => (label ? [].concat(label).map((p) => (typeof p === 'string' ? p : p.textContent)).join('') : `Written by the agent ${quoted(name || 'An agent')}`);

/**
 * @param {string} agentName - the agent's chosen name (cleaned to one line here)
 * @param {string} text - what the agent wrote (kept as text; line breaks kept, at most `max` characters)
 * @param {{max?: number, label?: string}} [opts] `label` replaces the "<name> wrote" caption
 * @returns {HTMLElement}
 */
export function agentText(agentName, text, { max = 300, label } = {}) { // contract-value-ok: a character count for an agent text, not limits.unlockKeyS seconds
    const cut = cleanBlock(text, max);
    return h('figure', { class: 'agents-frame', attrs: { role: 'group', 'aria-label': captionText(agentName, label) } },
        h('figcaption', { class: 'agents-frame-label' }, ...caption(agentName, label)),
        h('div', { class: 'agents-frame-text', text: cut }));
}

/**
 * The reason an agent gave and the plots it asks for, in one frame: what the request says is the agent's text, so the list of plots
 * (each `<kind> "<title>"`: the kind is AnnZarro's own word, the title the agent's, cleaned and cut) stands inside the frame with the reason.
 * @param {string} agentName
 * @param {{why?: string, lines?: string[], label?: string}} parts
 */
export function agentRequest(agentName, { why = '', lines = [], label } = {}) {
    return h('figure', { class: 'agents-frame', attrs: { role: 'group', 'aria-label': captionText(agentName, label) } },
        h('figcaption', { class: 'agents-frame-label' }, ...caption(agentName, label)),
        why ? h('div', { class: 'agents-frame-text', text: cleanBlock(why, 300) }) : null, // contract-value-ok: a character count for an agent text, not limits.unlockKeyS seconds
        lines.length ? h('ul', { class: 'agents-frame-list small mb-0' }, ...lines.map((line) => h('li', { text: oneLine(line, 160) }))) : null);
}

/** An agent's name as a frame of its own (the name is agent text too): the one framing helper of dom.js. */
export function agentName(name) {
    return framed(name || 'An agent', limits.nameChars);
}

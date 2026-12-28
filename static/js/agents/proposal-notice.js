/** The place of the notices about agents: bottom left, one stack for all of them. */
import { h } from './dom.js';

/** Where the notices about agents stand: a stack of their own (agents.css), clear of the toolbar, the Agents button and its panel. */
export function stack() {
    return document.getElementById('agents-notices')
        || document.body.appendChild(h('div', { attrs: { id: 'agents-notices' } }));
}

/** The place of the notices of changes made without a press: in that stack, above the notice of what waits (waiting-notice.js). */
export function changesPlace() {
    const all = stack();
    const own = all.querySelector('.agents-changes');
    if (!own) all.prepend(h('div', { class: 'agents-changes' }));
    return own || all.querySelector('.agents-changes');
}

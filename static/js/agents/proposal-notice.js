/**
 * The notice of a new proposal (M3 contract 5.1): once per proposal, only in a page whose open dataset is the proposal's, never opening the
 * panel and never taking the focus. It goes when the proposal does, and once the proposal is being previewed (it would lie over the tiles). Also the place a page first sees a proposal (`proposalArrived`).
 */
import { h, quoted, theAgent } from './dom.js';
import { agentHook } from './hooks.js';
import { isOfOpen } from './open-dataset.js';

/** Where the notices of proposals stand: a stack of their own (agents.css), clear of the toolbar, the Agents button and its panel. */
function stack() {
    return document.getElementById('agents-notices')
        || document.body.appendChild(h('div', { attrs: { id: 'agents-notices' } }));
}

/** The place of the notices of changes made without a press: in that stack, above the proposals, which may fill it. */
export function changesPlace() {
    const all = stack();
    const own = all.querySelector('.agents-changes');
    if (!own) all.prepend(h('div', { class: 'agents-changes' }));
    return own || all.querySelector('.agents-changes');
}

/** @param {{host: Function, openDataset: () => string|null, review: Function}} env */
export function createProposalNotices({ host, openDataset, review }) {
    const arrived = new Set();
    const told = new Set();
    let begun = false;              // whether this page had an answer before
    const open = new Map();         // id -> the handle of the notice on screen

    function withdraw(id) {
        const handle = open.get(id);
        open.delete(id);
        if (handle && handle.cancel) handle.cancel();
    }

    return {
        onState(state) {
            const pending = state.proposals || [];
            for (const id of [...open.keys()]) if (!pending.some((p) => p.id === id)) withdraw(id);
            const first = !begun;
            begun = true;
            for (const proposal of pending) {
                if (!arrived.has(proposal.id)) {
                    arrived.add(proposal.id);
                    const hook = agentHook('proposalArrived');
                    if (hook) hook(proposal, first);
                }
                const here = openDataset();
                if (told.has(proposal.id) || !host() || !isOfOpen(proposal, here)) continue;
                told.add(proposal.id);
                const handle = {};
                open.set(proposal.id, handle);
                host().ask('Proposal', `Proposal from ${theAgent(proposal.agent)}: ${quoted(proposal.description, 80)}`,
                    [{ key: 'review', label: 'Review', primary: true }, { key: 'dismiss', label: 'Dismiss' }], { type: 'info', handle, focus: '', into: stack() })
                    .then((choice) => { open.delete(proposal.id); if (choice === 'review') review(proposal); });
            }
        },
        /** Take down the notice of `id`; it is not raised again. */
        withdraw,
        clear() { for (const id of [...open.keys()]) withdraw(id); },
    };
}

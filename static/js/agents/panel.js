/**
 * The Agents side panel (amendment 1 "The button and the panel"): a shell that holds the sections, opens from the button, closes with
 * Escape or its close button, and repaints a section only when what it shows changed (the state arrives every 2 seconds).
 *
 * Order: owner warning, drawing status, Waiting for you, Agents, Connect an agent, Drawn for you, Activity, foot.
 */
import { h, button, repaint, clock } from './dom.js';
import { agentsSection } from './panel-agents.js';
import { waitingSection, drawingSection, drawnSection } from './panel-waiting.js';
import { createConnectSection } from './panel-connect.js';
import { createActivitySection } from './panel-activity.js';
import { GUIDE_URL } from './facts.js';
import { dialogNote } from '../ui/card-dialog.js';

const OWNER_WARNING = 'This AnnZarro has no sign-in. Other users of this machine can open it and see its data.';
const OWNER_WARNING_TAIL = 'Agents work only in a browser tab you unlocked.';

/**
 * @param {object} ctx - {api, act (an agent's or a drawing's id, or 'all'; the call), askAllowFor, draw, decline, cancel, instance, dataset, lock, onChanged, onClose}
 */
export function createPanel(ctx) {
    let state = null;
    let said = null;             // {place, text, host}: why the user's last decision is not what is shown
    const sigs = {};
    const root = h('aside', { class: 'agents-panel', attrs: { id: 'agents-panel', role: 'complementary', 'aria-label': 'Agents', hidden: true, tabindex: '-1' } });
    const warning = h('div', { class: 'agents-warning', attrs: { hidden: true, id: 'agents-owner-warning' } });
    const lockButton = button('Lock', () => ctx.lock(), { focusKey: 'lock', attrs: { title: 'Lock this page again: it needs a new key to use agents' } });
    lockButton.hidden = true;
    const header = h('div', { class: 'agents-panel-head' }, h('h2', { class: 'fs-5 mb-0 flex-grow-1', text: 'Agents' }), lockButton,
        h('button', { class: 'btn-close', attrs: { type: 'button', 'aria-label': 'Close the Agents panel' }, on: { click: () => close() } }));
    const foot = h('div', { class: 'agents-foot d-flex gap-2 flex-wrap' });
    const hosts = { drawing: h('div'), waiting: h('div'), agents: h('div'), drawn: h('div'), foot };
    const connect = createConnectSection({ api: ctx.api, getState: () => state, instance: ctx.instance, dataset: ctx.dataset, onChanged: ctx.onChanged });
    const activity = createActivitySection({ api: ctx.api, getState: () => state });
    // the order of the panel (contract 3c): owner warning, drawing status, Waiting for you, Drawn for you, Agents, Connect, Activity, foot
    root.append(header, warning, hosts.drawing, hosts.waiting, hosts.drawn, hosts.agents, connect.el, activity.el, foot);
    const keys = typeof window === 'undefined' ? document : window;      // Node tests have no window
    // Escape closes the panel wherever the focus is, except where Escape means something else: a dialog, an open menu, a field outside it
    const onEscape = (e) => {
        if (e.key !== 'Escape' || e.defaultPrevented || document.querySelector('.modal.show, .dropdown-menu.show')) return;
        // a dialog's own Escape: it has already dropped its `show` class by the time the key gets here
        if (e.target && e.target.closest && e.target.closest('.modal')) return;
        if (e.target && e.target.closest && !root.contains(e.target) && e.target.closest('input, select, textarea, [contenteditable="true"]')) return;
        e.stopPropagation();
        close();
    };
    document.body.appendChild(root);

    function section(name, host, slice, build) {
        const sig = JSON.stringify(slice);
        if (sigs[name] === sig) return;
        sigs[name] = sig;
        repaint(host, build);
        if (said && said.place.name === name) saySo();
    }

    const itemsOf = (host) => [...host.querySelectorAll('[data-grant], [data-render]')];
    /** The sentence stands in the row or card it is about, else (the card is gone, or it is about all agents) at the end of its section. */
    function saySo() {
        const { name, id } = said.place;
        said.host = itemsOf(hosts[name]).find((n) => n.dataset.grant === id || n.dataset.render === id) || hosts[name].appendChild(h('div', { class: 'w-100' }));
        dialogNote(said.host, said.text);
    }
    /** Say why the user's last decision is not what is shown, until the next one; no text takes the sentence back. */
    function say(place, text) {
        if (said) dialogNote(said.host, '');
        said = text ? { place, text } : null;
        if (!said || !state) return;
        for (const name of ['waiting', 'agents', 'foot']) delete sigs[name];      // a control may still show the choice that did not count
        refresh(state);
    }

    function paintFoot() {
        const { version, paused } = state;
        const grants = (state.grants || []).filter((g) => g.status === 'allowed' || g.status === 'pending');
        const unlocked = state.owner && !(state.policy && state.policy.reach && state.policy.reach.desktop) ? state.owner.expires : null;
        section('foot', foot, [state.paused, state.version, grants.length, unlocked], () => {
            const pause = button(state.paused ? 'Resume all agents' : 'Pause all agents', () => ctx.act('all', (api) => api.pauseAll(!paused, paused ? version : undefined)), { focusKey: 'pause-all' });
            const revoke = button('Revoke all', () => ctx.revokeAll(), { kind: 'danger', focusKey: 'revoke-all' });
            pause.disabled = revoke.disabled = !grants.length;
            // the date is always said: a time alone would read as today's
            const until = unlocked && h('p', { class: 'small text-muted w-100 mb-0 agents-unlocked-until', text: `This page stays unlocked until ${clock(unlocked, new Date(0))}.` });
            return [until, pause, revoke];
        });
    }

    function refresh(next) {
        state = next;
        warning.hidden = !state.owner_warning;
        if (state.owner_warning && !warning.firstChild) {
            warning.append(h('strong', { text: OWNER_WARNING }), ' ', OWNER_WARNING_TAIL, ' ',
                h('a', { text: 'Learn more', attrs: { href: GUIDE_URL, target: '_blank', rel: 'noopener noreferrer' } }));
        }
        lockButton.hidden = state.login !== false || !!(state.policy && state.policy.reach && state.policy.reach.desktop);
        const context = { ...ctx, names: state.dataset_names };
        section('drawing', hosts.drawing, [state.renders], () => drawingSection(state, context));
        section('waiting', hosts.waiting, [state.grants && state.grants.filter((g) => g.status === 'pending' || (state.renders || []).some((r) => r.grant === g.id)), state.renders, state.proposals, ctx.proposalsKey(), state.dataset_names], () => waitingSection(state, context));
        const openPath = ctx.openPath ? ctx.openPath() : null;
        section('agents', hosts.agents, [state.grants, state.policy, state.paused, state.dataset_names, openPath], () => agentsSection(state, { ...context, openPath }));
        section('drawn', hosts.drawn, [state.drawn, state.dataset_names], () => drawnSection(state, context));
        const connectSig = JSON.stringify([state.pairing, state.policy]);
        if (sigs.connect !== connectSig) { sigs.connect = connectSig; connect.refresh(); }
        activity.refresh();
        paintFoot();
    }

    let opener = null;
    function open() {
        opener = document.activeElement;
        // the panel starts below the header's buttons, so the Agents button stays reachable to close it
        const anchor = document.getElementById('btn-agents');
        root.style.top = anchor ? `${Math.ceil(anchor.getBoundingClientRect().bottom + 6)}px` : '0';
        root.hidden = false;
        if (state) refresh(state);
        root.focus({ preventScroll: true });
        // on the window: every listener on the document has had the key by then, whenever it was added
        keys.addEventListener('keydown', onEscape);
        ctx.onOpen && ctx.onOpen(true);
    }
    function close() {
        root.hidden = true;
        say(null);
        keys.removeEventListener('keydown', onEscape);
        ctx.onOpen && ctx.onOpen(false);
        if (opener && opener.focus) opener.focus();
    }
    /** Open the panel at a proposal's card (the notice's Review). */
    function review(proposalId) {
        open();
        const card = [...root.querySelectorAll('[data-proposal]')].find((el) => el.dataset.proposal === proposalId);
        if (card) card.scrollIntoView({ block: 'nearest' });
    }
    /** Where a decision about to be taken stands: the section and the place of the card or row of `id` (a grant's or a drawing's). */
    function placeOf(id) {
        if (id === 'all') return { name: 'foot', at: -1, id };
        for (const name of ['waiting', 'agents']) {
            const items = itemsOf(hosts[name]);
            const at = items.findIndex((n) => n.dataset.grant === id || n.dataset.render === id);
            if (at >= 0) return { name, at, id };
        }
        return id ? { name: 'agents', at: -1, id } : null;       // no row or card of its own (Cancel): the heading
    }

    /** After the decision is drawn: keep the focus in the panel. The agent's row if it has one now, else the next one, else the heading. */
    function focusAfter(place) {
        if (!place || root.hidden) return;
        const active = document.activeElement;
        if (active && active !== document.body && root.contains(active)) return;
        const row = place.id && [...hosts.agents.querySelectorAll('[data-grant]')].find((n) => n.dataset.grant === place.id);
        const host = hosts[place.name === 'foot' ? 'agents' : place.name];
        const items = itemsOf(host);
        const target = row || items[Math.min(place.at, items.length - 1)] || host.querySelector('.agents-heading') || root;
        target.focus({ preventScroll: true });
    }
    return { el: root, refresh, say, review, open, close, placeOf, focusAfter, isOpen: () => !root.hidden, setLockVisible: (v) => { lockButton.hidden = !v; } };
}

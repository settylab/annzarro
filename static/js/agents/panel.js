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
import { DOCS_URL } from './facts.js';

const OWNER_WARNING = 'This AnnZarro has no sign-in. Other users of this machine can open it and see its data.';
const OWNER_WARNING_TAIL = 'Agents work only on pages you unlocked.';

/**
 * @param {object} ctx - {api, act, askAllowFor, draw, decline, cancel, instance, dataset, lock, onChanged, onClose}
 */
export function createPanel(ctx) {
    let state = null;
    const sigs = {};
    const root = h('aside', { class: 'agents-panel', attrs: { id: 'agents-panel', role: 'complementary', 'aria-label': 'Agents', hidden: true, tabindex: '-1' } });
    const warning = h('div', { class: 'agents-warning', attrs: { hidden: true, id: 'agents-owner-warning' } });
    const lockButton = button('Lock', () => ctx.lock(), { focusKey: 'lock', attrs: { title: 'Lock this page again: it needs a new key to use agents' } });
    lockButton.hidden = true;
    const header = h('div', { class: 'agents-panel-head' }, h('h2', { class: 'fs-5 mb-0 flex-grow-1', text: 'Agents' }), lockButton,
        h('button', { class: 'btn-close', attrs: { type: 'button', 'aria-label': 'Close the Agents panel' }, on: { click: () => close() } }));
    const hosts = { drawing: h('div'), waiting: h('div'), agents: h('div'), drawn: h('div') };
    const connect = createConnectSection({ api: ctx.api, getState: () => state, instance: ctx.instance, dataset: ctx.dataset, onChanged: ctx.onChanged });
    const activity = createActivitySection({ api: ctx.api, getState: () => state });
    const foot = h('div', { class: 'agents-foot d-flex gap-2 flex-wrap' });
    // the order of the panel (contract 3c): owner warning, drawing status, Waiting for you, Drawn for you, Agents, Connect, Activity, foot
    root.append(header, warning, hosts.drawing, hosts.waiting, hosts.drawn, hosts.agents, connect.el, activity.el, foot);
    root.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !document.querySelector('.modal.show')) { e.stopPropagation(); close(); } });
    document.body.appendChild(root);

    function section(name, host, slice, build) {
        const sig = JSON.stringify(slice);
        if (sigs[name] === sig) return;
        sigs[name] = sig;
        repaint(host, build);
    }

    function paintFoot() {
        const grants = (state.grants || []).filter((g) => g.status === 'allowed' || g.status === 'pending');
        const unlocked = state.owner && !(state.policy && state.policy.reach && state.policy.reach.desktop) ? state.owner.expires : null;
        section('foot', foot, [state.paused, grants.length, unlocked], () => {
            const pause = button(state.paused ? 'Resume all agents' : 'Pause all agents', () => ctx.act(null, (api) => api.pauseAll(!state.paused)), { focusKey: 'pause-all' });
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
                h('a', { text: 'Learn more', attrs: { href: DOCS_URL, target: '_blank', rel: 'noopener noreferrer' } }));
        }
        lockButton.hidden = state.login !== false || !!(state.policy && state.policy.reach && state.policy.reach.desktop);
        section('drawing', hosts.drawing, [state.renders], () => drawingSection(state, ctx));
        section('waiting', hosts.waiting, [state.grants && state.grants.filter((g) => g.status === 'pending'), state.renders, state.proposals, ctx.proposalsKey()], () => waitingSection(state, ctx));
        const openPath = ctx.openPath ? ctx.openPath() : null;
        section('agents', hosts.agents, [state.grants, state.policy, state.paused, openPath], () => agentsSection(state, { ...ctx, openPath }));
        section('drawn', hosts.drawn, [state.drawn], () => drawnSection(state, ctx));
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
        ctx.onOpen && ctx.onOpen(true);
    }
    function close() {
        root.hidden = true;
        ctx.onOpen && ctx.onOpen(false);
        if (opener && opener.focus) opener.focus();
    }
    /** Open the panel at a proposal's card (the notice's Review). */
    function review(proposalId) {
        open();
        const card = [...root.querySelectorAll('[data-proposal]')].find((el) => el.dataset.proposal === proposalId);
        if (card) card.scrollIntoView({ block: 'nearest' });
    }
    return { el: root, refresh, review, open, close, isOpen: () => !root.hidden, setLockVisible: (v) => { lockButton.hidden = !v; } };
}

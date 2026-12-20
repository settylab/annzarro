/**
 * The state of the Agents button (amendment 1 "The button and the panel", amendment 3 "Status in the interface").
 *
 * A pure function of what the server's state answer holds and the clock, so every row of the states table is a Node test. The button
 * and its accessible name carry the state; a change of state is announced politely (the caller compares `announce`).
 *
 * Order, strongest first: acting (a change applied without asking, for 3 seconds), paused, waiting (an agent to allow, a drawing to consent to, a proposal to decide), drawing (the ring),
 * connected (a grant used in the last 5 minutes), allowed but none active, none connected.
 */
import { quoted } from './dom.js';
import { enums } from './contract.js';
import { named } from './enum-names.js';

const RENDER = named(enums.renderActive);

const ACTIVE_MS = 5 * 60 * 1000;

/** The agent's name as it may stand in a label: agent-chosen text, so one short plain line. */
const agentLabel = (name) => quoted(name || 'An agent');

const live = (grant) => grant && (grant.status === 'allowed' || grant.status === 'pending');

/** Whether a grant was used within `ACTIVE_MS` before `now` (ms). */
export function isActive(grant, now) {
    const at = Date.parse(grant && grant.last_used);
    return grant && grant.status === 'allowed' && Number.isFinite(at) && now - at <= ACTIVE_MS && now >= at - 60000;
}

/**
 * @param {{grants?: object[], renders?: object[], proposals?: object[], paused?: boolean}} state - the server's state answer
 * @param {number} now - ms since the epoch
 * @param {string|null} [acted] - the agent whose change was just applied without asking
 * @param {number} [messages] - lines of the panel that wait for the user's word (panel-requests.js `messageCount`)
 * @returns {{state: string, label: string, badge: number|null, dot: 'none'|'grey'|'green'|'bar', ring: number|null, announce: string}}
 */
export function buttonState(state, now, acted = null, messages = 0) {
    const grants = ((state && state.grants) || []).filter(live);
    const allowed = grants.filter((g) => g.status === 'allowed');
    const pending = grants.filter((g) => g.status === 'pending');
    const renders = (state && state.renders) || [];
    const consent = renders.filter((r) => r.status === RENDER.waiting_for_user);
    const drawing = renders.filter((r) => r.status === RENDER.drawing);
    const proposals = ((state && state.proposals) || []).filter((p) => p.status === 'pending');
    const result = (kind, label, extra = {}) => ({ state: kind, label: `Agents: ${label}`, badge: null, dot: 'none', ring: null, announce: `Agents: ${label}`, ...extra });

    if (acted) return result('acting', `${agentLabel(acted)} changed this view`, { dot: 'green' });
    // a pause keeps the pending cards (M3 contract 4.2), and what the panel has to say: they still wait for the user
    if (!proposals.length && !messages) {
        if (state && state.paused && grants.length) return result('paused', 'paused', { dot: 'bar' });
        if (allowed.length && allowed.every((g) => g.paused) && !pending.length) return result('paused', 'paused', { dot: 'bar' });
    }

    const waiting = pending.length + consent.length + proposals.length + messages;
    if (waiting) {
        const word = proposals.length === waiting ? 'proposal' : messages === waiting ? 'message' : 'request';
        return result('waiting', waiting === 1 ? `1 ${word} is waiting` : `${waiting} ${word}s are waiting`, { badge: waiting });
    }
    if (drawing.length) {
        const r = drawing[0];
        const total = Math.max(1, Number(r.total) || 1);
        const done = Math.min(total, Math.max(0, Number(r.done) || 0));
        const at = Math.min(total, Math.max(1, Number(r.current && r.current.index) || done + 1));
        return result('drawing', `drawing ${at} of ${total} plot${total === 1 ? '' : 's'} for ${agentLabel(r.agent)}`, { ring: done / total }); // enum-scan-ok: 'drawing' is the button's own state name, not a render status
    }
    const active = allowed.filter((g) => isActive(g, now));
    if (active.length) {
        return result('connected', active.length === 1 ? `${agentLabel(active[0].name)} is connected` : `${active.length} agents are connected`, { dot: 'green' });
    }
    if (allowed.length) return result('allowed', `${allowed.length} allowed, none active`, { dot: 'grey' });
    return result('idle', 'none connected');
}

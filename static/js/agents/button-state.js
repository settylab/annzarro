/**
 * The state of the Agents button (amendment 1 "The button and the panel", amendment 3 "Status in the interface").
 *
 * A pure function of what the server's state answer holds and the clock, so every row of the states table is a Node test. The button
 * and its accessible name carry the state; a change of state is announced politely (the caller compares `announce`).
 *
 * Order, strongest first: paused, waiting (an agent to allow, a drawing to consent to), drawing (the ring), connected (a grant used in
 * the last 5 minutes), allowed but none active, none connected. M2 has no proposals and no level above Ask, so "Acting" does not occur.
 */
import { oneLine } from './connect-prompt.js';

export const ACTIVE_MS = 5 * 60 * 1000;

/** The agent's name as it may stand in a label: agent-chosen text, so one short plain line. */
export const agentLabel = (name) => oneLine(name || 'An agent', 40);

const live = (grant) => grant && (grant.status === 'allowed' || grant.status === 'pending');

/** Whether a grant was used within `ACTIVE_MS` before `now` (ms). */
export function isActive(grant, now) {
    const at = Date.parse(grant && grant.last_used);
    return grant && grant.status === 'allowed' && Number.isFinite(at) && now - at <= ACTIVE_MS && now >= at - 60000;
}

/**
 * @param {{grants?: object[], renders?: object[], paused?: boolean}} state - the server's state answer
 * @param {number} now - ms since the epoch
 * @returns {{state: string, label: string, badge: number|null, dot: 'none'|'grey'|'green'|'bar', ring: number|null, announce: string}}
 */
export function buttonState(state, now) {
    const grants = ((state && state.grants) || []).filter(live);
    const allowed = grants.filter((g) => g.status === 'allowed');
    const pending = grants.filter((g) => g.status === 'pending');
    const renders = (state && state.renders) || [];
    const consent = renders.filter((r) => r.status === 'waiting_for_user');
    const drawing = renders.filter((r) => r.status === 'drawing');
    const result = (kind, label, extra = {}) => ({ state: kind, label: `Agents: ${label}`, badge: null, dot: 'none', ring: null, announce: `Agents: ${label}`, ...extra });

    if (state && state.paused && grants.length) return result('paused', 'paused', { dot: 'bar' });
    if (allowed.length && allowed.every((g) => g.paused) && !pending.length) return result('paused', 'paused', { dot: 'bar' });

    const waiting = pending.length + consent.length;
    if (waiting) {
        return result('waiting', waiting === 1 ? '1 request is waiting' : `${waiting} requests are waiting`, { badge: waiting });
    }
    if (drawing.length) {
        const r = drawing[0];
        const total = Math.max(1, Number(r.total) || 1);
        const done = Math.min(total, Math.max(0, Number(r.done) || 0));
        const at = Math.min(total, Math.max(1, Number(r.current && r.current.index) || done + 1));
        return result('drawing', `drawing ${at} of ${total} plot${total === 1 ? '' : 's'} for ${agentLabel(r.agent)}`, { ring: done / total });
    }
    const active = allowed.filter((g) => isActive(g, now));
    if (active.length) {
        return result('connected', active.length === 1 ? `${agentLabel(active[0].name)} is connected` : `${active.length} agents are connected`, { dot: 'green' });
    }
    if (allowed.length) return result('allowed', `${allowed.length} allowed, none active`, { dot: 'grey' });
    return result('idle', 'none connected');
}

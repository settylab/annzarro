/**
 * The state of the Agents button (amendment 1 "The button and the panel", amendment 3 "Status in the interface").
 *
 * A pure function of what the server's state answer holds and the clock, so every row of the states table is a Node test. The button
 * and its accessible name carry the state; a change of state is announced politely (the caller compares `announce`).
 *
 * Order, strongest first: acting (a change applied without asking, for 3 seconds), waiting (an agent to allow, a drawing to consent to, a proposal or a guide to decide), paused, drawing (the ring),
 * connected (a grant used in the last 5 minutes), allowed but none active, none connected.
 */
import { quoted } from './dom.js';
import { enums, wordsFor } from './contract.js';
import { named } from './enum-names.js';

const RENDER = named(enums.renderActive);

/** What an agent may do in this page without asking, by the level it has. */
const MAY = wordsFor(enums.levels.slice(1), { add: 'add panels', change: 'change this view' });
const ACTIVE_MS = 5 * 60 * 1000;

/** The agent's name as it may stand in a label: agent-chosen text, so one short plain line. */
const agentLabel = (name) => quoted(name || 'An agent');

const live = (grant) => grant && (grant.status === 'allowed' || grant.status === 'pending');

/** Whether a grant was used within `ACTIVE_MS` before `now` (ms). */
export function isActive(grant, now) {
    const at = Date.parse(grant && grant.last_used);
    return grant && grant.status === 'allowed' && Number.isFinite(at) && now - at <= ACTIVE_MS && now >= at - 60000;
}

/** The guides the user has not decided on: one they started has the page that shows it. The server leaves out those of a paused agent. */
export const waitingGuides = (state) => ((state && state.guides) || []).filter((guide) => !guide.page);

const waits = (state) => ({
    pending: ((state && state.grants) || []).filter((g) => g && g.status === 'pending').length,
    consent: ((state && state.renders) || []).filter((r) => r.status === RENDER.waiting_for_user).length,
    proposals: ((state && state.proposals) || []).filter((p) => p.status === 'pending').length,
    guides: waitingGuides(state).length,
});

/** How much waits for the user: the one count of the button, and the panel's part "For you". `messages` as in `buttonState`. */
export function waitingCount(state, messages = 0) {
    const { pending, consent, proposals, guides } = waits(state);
    return pending + consent + proposals + guides + messages;
}

/** What waits for the user, in the words of the button and the panel's line: "1 proposal is waiting"; empty when nothing does. */
export function waitingWords(state, messages = 0) {
    const n = waitingCount(state, messages);
    if (!n) return '';
    const kinds = waits(state);
    const word = kinds.proposals === n ? 'proposal' : kinds.guides === n ? 'guide' : messages === n ? 'message' : 'request';
    return n === 1 ? `1 ${word} is waiting` : `${n} ${word}s are waiting`;
}

/**
 * @param {{grants?: object[], renders?: object[], proposals?: object[], guides?: object[], paused?: boolean}} state - the server's state answer
 * @param {number} now - ms since the epoch
 * @param {string|null} [acted] - the agent whose change was just applied without asking
 * @param {number} [messages] - lines of the panel that wait for the user's word (panel-requests.js `messageCount`)
 * @param {string} [level] - the strongest level this page holds (levels-hold.js): what an agent may do here without asking is said behind every state, and has a sign
 * @returns {{state: string, label: string, badge: number|null, dot: 'none'|'grey'|'green'|'bar', ring: number|null, acts: boolean, announce: string}}
 */
export function buttonState(state, now, acted = null, messages = 0, level = undefined) {
    const grants = ((state && state.grants) || []).filter(live);
    const allowed = grants.filter((g) => g.status === 'allowed');
    const renders = (state && state.renders) || [];
    const drawing = renders.filter((r) => r.status === RENDER.drawing);
    const draws = allowed.some((g) => g.level === level && g.images && g.images.lifted);
    const may = level ? `. An agent may ${draws ? 'draw images and ' : ''}${MAY[level]} without asking.` : '';
    const result = (kind, label, extra = {}) => ({ state: kind, label: `Agents: ${label}${may}`, badge: null, dot: 'none', ring: null, acts: !!level, announce: `Agents: ${label}`, ...extra });

    if (acted) return result('acting', `${agentLabel(acted)} changed this view`, { dot: 'green' });
    // a pause keeps what waits (M3 contract 4.2), so it is counted before the pause is said
    const waiting = waitingCount(state, messages);
    if (waiting) return result('waiting', waitingWords(state, messages), { badge: waiting });
    if ((state && state.paused && grants.length) || (allowed.length && allowed.every((g) => g.paused))) return result('paused', 'paused', { dot: 'bar' });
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

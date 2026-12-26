/**
 * How often the page asks the server for the agents' state (amendment 1 "How the page learns of it").
 *
 * Every 2 seconds while one of the user's grants was used in the last 5 minutes, every 20 seconds while the user has grants, and every 30
 * seconds otherwise: an open page is one the server hears of (contract 0.10.0, 3.3), also before its user has an agent. Nothing is held
 * open: a held connection per tab would take a server thread each. One addition, named in the report: while a pairing code is live the page
 * asks every 2 seconds, or the agent that pairs with it would not show up for the user to allow.
 *
 * M3 (5.1) adds: 2 s while this page previews a proposal (a withdrawal must be seen promptly).
 * A pasted request that waits: 2 s, so that its agent shows up at once.
 * Contract C8 adds: 2 s while the panel is open; 20 s also on an unlocked page with login off.
 *
 * `cadence` is pure. `createPoller` is the loop around it, with the clock, the timers and the request passed in so a test drives it.
 */
import { isActive } from './button-state.js';
import { enums, ms } from './contract.js';

/** A drawing of this user that is not over (contract C8: queued or claimed) is one whose status is not a final one. */
const OVER = new Set(enums.renderFinal);
const FAST_MS = 2000;
const SLOW_MS = 20000;
const OPEN_MS = ms('pageAskS');
const BACKOFF_MAX_MS = 60000;

/** @returns {number} milliseconds until the next request */
// export-unused-ok: the cadence rule is unit-tested on its own (agents-button-poll-owner.test.mjs)
export function cadence(state, now, { panelOpen = false, previewing = false } = {}) {
    const grants = ((state && state.grants) || []).filter((g) => g.status === 'allowed' || g.status === 'pending');
    const pairing = state && state.pairing && Date.parse(state.pairing.expires) > now;
    const busy = ((state && state.renders) || []).some((r) => !OVER.has(r.status));
    const awaited = ((state && state.requests) || []).some((r) => r.status === 'waiting' && !r.came);
    if (panelOpen || previewing || pairing || busy || awaited || grants.some((g) => isActive(g, now))) return FAST_MS;
    // login off and unlocked: the page asks even with no grant yet, or an agent that paired with `--local` would never show up (contract C8)
    return grants.length || (state && state.login === false) ? SLOW_MS : OPEN_MS;
}

/**
 * @param {object} env
 * @param {(etag: string|null) => Promise<{status: 'changed', state: object, etag: string|null} | {status: 'unchanged'} | {status: 'locked', sent?: object} | {status: 'off', unreadable?: object} | {status: 'old'}>} env.read -
 *   `old`: another answer was shown since this one was asked for, so it is dropped with its ETag and the state is asked again
 * @param {(state: object) => void} env.onState
 * @param {(sent?: object) => void} env.onLocked - told the proof that was refused; the questions end here unless it calls `kick`
 * @param {(unreadable?: object) => void} [env.onOff] - agents are off on the server, or cannot work since a file (`unreadable`) cannot be read; the page goes on asking, for they may be on again
 * @param {() => {panelOpen?: boolean}} [env.context] - what the cadence also depends on
 * @param {() => number} [env.now]
 * @param {(fn: Function, ms: number) => any} [env.setTimer]
 * @param {(handle: any) => void} [env.clearTimer]
 */
export function createPoller({ read, onState, onLocked, onOff = () => {}, context = () => ({}), now = Date.now, setTimer = (fn, ms) => globalThis.setTimeout(fn, ms), clearTimer = (h) => globalThis.clearTimeout(h) }) {
    let timer = null;
    let etag = null;
    let last = null;
    let failures = 0;
    let running = false;
    let stopped = false;
    let again = false;
    let run = Promise.resolve();       // the questions that are out

    const arm = (ms) => {
        if (timer !== null) clearTimer(timer);
        timer = ms === null || stopped ? null : setTimer(() => { timer = null; tick(); }, ms);
    };

    function tick() {
        if (running) { if (!stopped) again = true; return Promise.resolve(); }
        run = question();
        return run;
    }

    async function question() {
        if (stopped) return;
        running = true;
        let answered = false;
        try {
            const r = await read(etag);
            answered = true;
            failures = 0;
            if (r.status === 'locked') { stopped = true; onLocked(r.sent); }
            if (r.status === 'old') again = true;
            if (stopped) return;           // stopped while the request was out (Lock): its answer must not unlock the button again
            if (r.status === 'off') { etag = null; last = null; onOff(r.unreadable); }
            if (r.status === 'changed') { etag = r.etag; last = r.state; onState(r.state); }
        } catch (error) {
            failures += 1;
            if (answered) {         // a fault of the page, not of the connection: it has not shown this answer, so the whole one is asked for
                etag = null;
                console.error('The page failed on the state of the agents:', error);
            }
        } finally {
            running = false;
        }
        if (stopped) return;
        if (again) { again = false; return question(); }
        const ms = failures ? Math.min(BACKOFF_MAX_MS, SLOW_MS * 2 ** (failures - 1)) : cadence(last, now(), context());
        arm(ms);
    }

    return {
        /** Ask now (the panel opened, the user decided something) and carry on at the cadence. */
        kick: () => { stopped = false; return tick(); },
        /** When every question that is out has its answer. */
        settled: () => run,
        stop: () => { stopped = true; arm(null); },
        /** The state the last answer held, or null. */
        last: () => last,
        /** Whether a next request is armed (for tests). */
        armed: () => timer !== null,
    };
}

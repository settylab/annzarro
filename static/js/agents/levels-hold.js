/**
 * The levels this page holds (M3 contract 8.1): which agents may apply a proposal here without asking. The server keeps the lease and
 * decides; this module holds what the last shown answer says is this page's, keeps it alive at the server's renewal interval and gives it
 * back when the page goes. A renewal says `renew`, which creates nothing: a Stop in another tab, a Pause or a restart stays.
 *
 * An agent that the user moved to another page leaves its level here: this page neither renews nor uses it, and the lease lapses. It is not
 * given back by a request, which would count as a decision of the user while they decide in the other page.
 */
import { enums, ms } from './contract.js';
import { named } from './enum-names.js';

const LEVEL = named(enums.levels);

export const RENEW_MS = ms('levelRenewS'); // export-unused-ok: the Node test counts renewals against it, and agents-contract-levels.test.mjs holds it to the contract

/** Whether the agent's page is this one; an agent with a token from before has none, and any page may hold its level. */
const belongsHere = (grant) => grant.page === undefined || grant.page === 'here';

/**
 * @param {object} env - {api, page (16 hex), ask (sends a call and shows its answer, `controller.js`), target (where `pagehide` is heard),
 *   setTimer, clearTimer}
 */
export function createLevelHolder({ api, page, ask, target = globalThis, setTimer = (fn, ms) => globalThis.setTimeout(fn, ms), clearTimer = (id) => globalThis.clearTimeout(id) }) {
    let held = new Map();       // grant id -> level
    let timer = null;

    function arm() {
        if (held.size && timer === null) timer = setTimer(renew, RENEW_MS);
        if (!held.size && timer !== null) { clearTimer(timer); timer = null; }
    }

    async function renew() {
        const mine = timer;
        for (const [grant, level] of [...held]) {
            if (held.get(grant) !== level) continue;       // an answer that came meanwhile took it away
            // refused for good (revoked, locked, not this user's): nothing to keep. No answer: the lease holds or lapses by itself.
            try { await ask(() => api.level(grant, level, page, { renew: true })); } catch (error) { if (error && error.status >= 400 && error.status < 500) held.delete(grant); }
        }
        if (timer === mine) timer = null;
        arm();
    }

    /** Forget every level (Lock: the server ends them itself). */
    function clear() { held = new Map(); arm(); }

    target.addEventListener('pagehide', () => {
        for (const grant of held.keys()) api.level(grant, LEVEL.ask, page, { renew: true, keepalive: true }).catch(() => {});
        clear();
    });

    return {
        /** An answer of the server is shown: what it says this page holds is what it holds. */
        shown(grants) { held = new Map(grants.filter((g) => g.level_page === page && g.level !== LEVEL.ask && belongsHere(g)).map((g) => [g.id, g.level])); arm(); },
        /** The level this page holds for `grant`, or undefined. */
        holds: (grant) => held.get(grant),
        /** The strongest level this page holds for any agent, or undefined. */
        strongest: () => enums.levels.filter((level) => [...held.values()].includes(level)).pop(),
        clear,
    };
}

/**
 * The levels this page holds (M3 contract 8.1): which agents may apply a proposal here without asking. The server keeps the lease and
 * decides; this module keeps it alive at the server's renewal interval, gives it back when the page goes, and forgets it the moment the server says it is
 * no longer this page's. A renewal says `renew`, which creates nothing: a Stop in another tab, a Pause or a restart stays.
 */
import { enums, ms } from './contract.js';
import { named } from './enum-names.js';

const LEVEL = named(enums.levels);

export const RENEW_MS = ms('levelRenewS'); // export-unused-ok: the Node test counts renewals against it, and agents-contract-levels.test.mjs holds it to the contract

/**
 * @param {object} env - {api, page (16 hex), target (where `pagehide` is heard), setTimer, clearTimer}
 */
export function createLevelHolder({ api, page, target = globalThis, setTimer = (fn, ms) => globalThis.setTimeout(fn, ms), clearTimer = (id) => globalThis.clearTimeout(id) }) {
    const held = new Map();       // grant id -> level
    let timer = null;

    function arm() {
        if (timer !== null) clearTimer(timer);
        timer = held.size ? setTimer(renew, RENEW_MS) : null;
    }

    async function renew() {
        timer = null;
        for (const [grant, level] of [...held]) {
            try {
                const answer = await api.level(grant, level, page, { renew: true });
                if (held.get(grant) === level && (answer.level !== level || answer.level_page !== page)) held.delete(grant);
            } catch (error) {
                // refused for good (revoked, locked, not this user's): nothing to keep. No answer: the lease holds or lapses by itself.
                if (error && error.status >= 400 && error.status < 500) held.delete(grant);
            }
        }
        arm();
    }

    function release() {
        for (const grant of held.keys()) api.level(grant, LEVEL.ask, page, { keepalive: true }).catch(() => {});
        held.clear();
        arm();
    }
    target.addEventListener('pagehide', release);

    return {
        /** The user's choice from the row's menu. Throws the server's refusal. */
        async choose(grant, level) {
            await api.level(grant, level, page);
            if (level === LEVEL.ask) held.delete(grant); else held.set(grant, level);
            arm();
        },
        /** The level this page holds for `grant`, or undefined. */
        holds: (grant) => held.get(grant),
        /** Forget every level (Lock: the server ends them itself). */
        clear() { held.clear(); arm(); },
    };
}

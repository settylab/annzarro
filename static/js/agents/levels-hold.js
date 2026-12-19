/**
 * The levels this page holds (M3 contract 8.1): which agents may apply a proposal here without asking. The server keeps the lease and
 * decides; this module keeps it alive at the server's renewal interval, gives it back when the page goes, and forgets it the moment the server says it is
 * no longer this page's. A renewal says `renew`, which creates nothing: a Stop in another tab, a Pause or a restart stays.
 */
import { enums, ms } from './contract.js';
import { named } from './enum-names.js';

const LEVEL = named(enums.levels);
const rank = (level) => enums.levels.indexOf(level);

export const RENEW_MS = ms('levelRenewS'); // export-unused-ok: the Node test counts renewals against it, and agents-contract-levels.test.mjs holds it to the contract

/**
 * @param {object} env - {api, page (16 hex), target (where `pagehide` is heard), setTimer, clearTimer}
 */
export function createLevelHolder({ api, page, target = globalThis, setTimer = (fn, ms) => globalThis.setTimeout(fn, ms), clearTimer = (id) => globalThis.clearTimeout(id) }) {
    const held = new Map();       // grant id -> level
    const sending = new Map();    // grant id -> {out, last}: how many choices are on their way, and the user's last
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
        /**
         * The user's choice from the row's menu. Throws the server's refusal. Two choices may reach the server in either order, so one that
         * was overtaken by another looks again when it settles, and the last one is said again where it lowers. A repeat never raises:
         * a Stop, a Pause or a Lock given meanwhile stays, and the row shows the level the server has.
         */
        async choose(grant, level) {
            const turn = sending.get(grant) || { out: 0, last: level };
            sending.set(grant, turn);
            turn.out += 1;
            turn.last = level;
            try {
                try { await api.level(grant, level, page); } catch (error) { if (turn.last === level) throw error; }
                let said = level, kept = level !== LEVEL.ask;
                while (said !== turn.last) {          // also where the user chose again during the repeat
                    said = turn.last;
                    if (said === LEVEL.ask) { await api.level(grant, said, page); kept = false; continue; }
                    const at = await api.level(grant, said, page, { renew: true });      // creates nothing; says what is in force
                    const wider = at.level_page === page && rank(at.level) > rank(said);
                    if (wider) await api.level(grant, said, page);
                    kept = wider || (at.level === said && at.level_page === page);
                }
                if (kept) held.set(grant, said); else held.delete(grant);
                arm();
            } finally {
                turn.out -= 1;
                if (!turn.out) sending.delete(grant);
            }
        },
        /** Whether a choice for `grant` is still on its way. */
        choosing: (grant) => sending.has(grant),
        /** The level this page holds for `grant`, or undefined. */
        holds: (grant) => held.get(grant),
        /** Forget every level (Lock: the server ends them itself). */
        clear() { held.clear(); arm(); },
    };
}

/**
 * @module agents/view-watch
 * Whether the view on screen is still the one a proposal came to. The number of a history entry does not tell: after an Undo another view gets the
 * same number, and one gesture rewrites its entry. So the view itself is compared, without what the page fills in; and a view that differs
 * although nobody acted since is one the page went on filling in (a plot that settled, a table that wrote its filter in its own form).
 */

const ACTS = ['pointerdown', 'pointerup', 'touchstart', 'keydown', 'wheel', 'input', 'drop', 'popstate'];
/** What a user does reaches the view this late at most (a search field waits for the next letter): an act so shortly before a look counts as after it. */
export const REACH_MS = 3000; // export-unused-ok: the test of this module measures against it

/**
 * @param {object} env
 * @param {EventTarget} env.target - where the user's acts are heard (the page's window)
 * @param {() => string} env.view - the view on screen as one text (app/proposal-host.js `view`)
 */
export function createViewWatch({ target, view, now = Date.now }) {
    let acted = -Infinity;
    let held = null;
    let changes = 0;
    for (const name of ACTS) target.addEventListener(name, () => { acted = now(); }, { capture: true, passive: true });
    const look = () => ({ view: view(), acted, at: now() });
    const same = (from, to = look()) => from.view === to.view || to.acted < from.at - REACH_MS;
    return {
        /** The view now, for `same`. */
        look,
        /** Whether nobody changed the view between two looks. */
        same,
        /** An agent's change is on screen, unasked: an act for every look before it. Returns the look after it, for which it is none. */
        applied() { acted = now(); return { ...look(), at: acted + REACH_MS + 1 }; },
        /** A number that grows when the view was changed: what is drawn from a comparison with the view holds as long as it stays. */
        count() {
            const seen = look();
            if (held && !same(held, seen)) changes += 1;
            held = seen;
            return changes;
        },
    };
}

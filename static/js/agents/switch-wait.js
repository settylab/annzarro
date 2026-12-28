/**
 * What ends the opening of a proposal: what the user opens (a dataset, a link, a panel set) waits for it only so long, and a stopped agent's
 * does not come at all. With what the page says of it.
 */

/** Chosen: the other waits of the interface. */
export const SWITCH_WAIT_MS = 5000;
export const LEFT_WORDS = 'AnnZarro had not answered yet, so the dataset was switched without waiting. The proposal is not opened here.';
/** Said at the press, and once the limit has passed. */
export const WAITS_WORDS = 'A proposal is still opening. It is closed first, which takes a few seconds at most, and then what you chose opens.';
export const TOO_LONG_WORDS = 'The proposal took too long to open, so it was closed. It stays listed as long as it waits.';
/** On the bar, where the user's own cells do not come again either; the proposal was never on screen. */
export const NEVER_CAME_WORDS = 'The proposal did not open, and your own view could not be loaded again. What you change now is not saved. Discard tries once more.';
/** The agent was stopped, or the proposal ended, while it opened. */
export const STOPPED_WORDS = 'The proposal was closed before it opened: its agent was stopped, or it no longer waits.';

/** Whether the agent of a proposal was stopped (revoked, or paused) between two states of the server; one paused before is not. */
export function isStopped(then, now, { grant }) {
    const row = (state) => ((state && state.grants) || []).find((g) => g.id === grant && g.status !== 'revoked');      // the server keeps the row of one that was
    const paused = (state) => !!state && !!(state.paused || (row(state) || {}).paused);
    return (!!row(then) && !row(now)) || (paused(now) && !paused(then));
}

/** Resolves false once `running` has ended, true after the limit; `on()`: whether to wait on all the same, for as long again. */
export function endedInTime(running, on) {
    let timer = null;
    const late = new Promise((done) => { timer = setTimeout(done, SWITCH_WAIT_MS, true); });
    return Promise.race([running.then(() => false), late]).then((gone) => (gone && on() ? endedInTime(running, on) : gone)).finally(() => clearTimeout(timer));
}

/** A discard that nobody pressed for gives way to what the user opens for so long: as long as a step may be under way (app/preview-entry.js). */
const GIVES_WAY_MS = 30000;      // contract-value-ok: how long the page waits for a view, not how often a level is renewed
const LOOK_AGAIN_MS = 100;

/**
 * What the user opens (a link, a panel set, a dataset) over a proposal that could not be left ends that proposal once it stands. The page's own discard of it, after a
 * Lock or where the proposal has ended, waits for that, and is done where the view does not come, or not in time.
 * @param {{shown: () => ?Object, leaving: () => boolean, discard: (how: Object) => Promise<void>}} env - `shown`: the preview; `leaving`: one is still being taken off the screen
 */
export function createGiveWay({ shown, leaving, discard }) {
    let coming = 0;
    const stuckOne = () => { const preview = shown(); return preview && preview.stuck ? preview : null; };
    const underWay = () => coming > 0 || leaving();
    return {
        /** A view of the user's is on its way, until what this returns is called; each has its own. */
        hold() { let one = 1; coming += 1; return () => { coming -= one; one = 0; }; },
        /** Whether a discard now would come over a view of the user's. */
        now: () => !!stuckOne() && underWay(),
        async unasked(how) {
            const first = shown();
            if (first && !first.stuck) { await discard(how); return; }
            if (!first) await discard(how);      // a step under way is given up on; the proposal it takes off the screen may still come back
            const until = Date.now() + GIVES_WAY_MS;
            while (underWay() && Date.now() < until) await new Promise((done) => { setTimeout(done, LOOK_AGAIN_MS); });
            const left = stuckOne();
            if (left && (!first || left.proposal.id === first.proposal.id)) await discard(how);
        },
    };
}

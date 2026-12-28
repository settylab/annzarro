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

/** Whether the agent of `proposal` is paused in the server's `state`. */
export const isPaused = (state, proposal) => !!state && (!!state.paused || (state.grants || []).some((g) => g.id === proposal.grant && g.paused));

/** Resolves false once `running` has ended, true after the limit; `on()`: whether to wait on all the same, for as long again. */
export function endedInTime(running, on) {
    let timer = null;
    const late = new Promise((done) => { timer = setTimeout(done, SWITCH_WAIT_MS, true); });
    return Promise.race([running.then(() => false), late]).then((gone) => (gone && on() ? endedInTime(running, on) : gone)).finally(() => clearTimeout(timer));
}

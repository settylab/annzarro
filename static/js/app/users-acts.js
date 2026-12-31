/**
 * What the user does to the view: they open one or a dataset, or step in the history. What nobody pressed for gives way to it: an opening that waits
 * (a link for the list of datasets, a switch for the server's answer) goes on unless the user did something since. Each act counts once, at the press.
 *
 * Counted                                                       at
 *   a link, also the default set's offer, and its Retry          openLink (app/open-view.js); `viewOpening` holds it from the press until its panels stand
 *   a panel set that replaces the view, and its Retry            _applyPanelSet (main.js)
 *   a dataset chosen, here or in the desktop app                 _openDataset (main.js), sources `user` and `external`; what comes of it (the view that
 *                                                                a step was bringing, one open without data) is that same act
 *   Preview, Accept                                              openProposal (app/open-view.js)
 *   the Retry of a view                                          _applyView (main.js)
 *   Cancel of an opening                                         main.js, installOpenCancel
 *   Back, Forward, Undo (the notice's too), Redo, the Retry of a step   as the step lands (app/proposal-host.js); with it the step that the page adds to a press that
 *                                                                was queued, or that only took back a change not written yet
 *
 * Not counted, the page's own
 *   the step out of a proposal, and the view it shows            app/proposal-host.js, app/preview-entry.js; `step`, `counted` in _applyView
 *   the step back from an opening that failed                    app/step-ledger.js, `wayBackTo`
 *   a proposal applied without a press                           `unasked` in openProposal; it is not begun while an opening of the user's waits
 *   the dataset a view opens (`view`), and a Refresh             main.js; a Refresh still ends a switch that waits (`_byPage`)
 * At the page's start (its address, the autosave, the first dataset) nothing waits yet.
 * tests/static/test_users_acts_table.py lists every place in the code, each as one or the other.
 */
let opened = 0;
let stepped = 0;
let waiting = 0;

export function userOpens() { opened += 1; }
export function userSteps() { stepped += 1; }
/** Says whether the user did anything between two moments. */
export const usersActs = () => `${opened}.${stepped}`;

/** An opening of the user's is under way from the press on until `opening` has ended. Resolves as it does. */
export async function whileOpening(opening) {
    waiting += 1;
    try { return await opening; } finally { waiting -= 1; }
}
export const usersOpeningWaits = () => waiting > 0;

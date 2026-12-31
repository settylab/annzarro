/**
 * The view that the entry on screen asks for, until its panels stand. A link, a panel set or a proposal has its entry as it begins to open (view-history.js
 * `begin`), while the page has no panels yet that a capture could hold. Other cells chosen in that time get an entry too: it names
 * this view with them, for an entry without a view would lose them at the next Undo and Redo. (Another dataset chosen then opens without plots: a link's are not
 * taken along.)
 */

export const hasPanels = (view) => !!(view && view.layout && Object.keys(view.layout.panelConfigs || {}).length);

/** @param {() => number} position - where the browser stands in the history */
export function createAskedView(position) {
    let asked = null;       // {at, path, view, of}
    return {
        /** The entry on screen was written for `view` on the dataset `path`; `of`: the undecided proposal it is of, null for the user's own. */
        note(path, view, of = null) { asked = hasPanels(view) ? { at: position(), path, view, of } : null; },
        /** What the entry on screen asks for, where the captured view `own` has no panels: `{at, view}`; else null, also where the view on screen is not `of` that proposal. */
        over: (own, path, of = null) => (asked && !hasPanels(own) && asked.at === position() && asked.path === path && asked.of === of ? asked : null),
    };
}

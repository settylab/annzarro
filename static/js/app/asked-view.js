/**
 * The view that the entry on screen asks for, until its panels stand. A link or a panel set has its entry as it begins to open (view-history.js `begin`), while
 * the page has no panels yet that a capture could hold. Other cells chosen in that time get an entry too: it names this view with them, for an entry without a
 * view would lose them at the next Undo and Redo.
 */
import { DataManager } from '../data-manager.js';

export const hasPanels = (view) => !!(view && view.layout && Object.keys(view.layout.panelConfigs || {}).length);

/**
 * A view opened on the dataset on screen that says nothing of the cells keeps those shown (_applyView in main.js), so its entry names them. In a copy: the view
 * itself stays as it was given. A `subset` of null says "every cell", and is kept; a small dataset with every cell shown names none, as in every address.
 */
export function withCellsShown(view) {
    const shown = hasPanels(view) && !('subset' in view) ? DataManager.getSubsetForView() : undefined;
    return shown === undefined ? view : { ...view, subset: shown };
}

/** @param {() => number} position - where the browser stands in the history */
export function createAskedView(position) {
    let asked = null;       // {at, path, view}
    return {
        /** The entry on screen was written for `view` on the dataset `path`. */
        note(path, view) { asked = hasPanels(view) ? { at: position(), path, view } : null; },
        /** What the entry on screen asks for, where the captured view `own` has no panels: `{at, view}`; else null. */
        over: (own, path) => (asked && !hasPanels(own) && asked.at === position() && asked.path === path ? asked : null),
    };
}

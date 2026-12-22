/**
 * Where a view arrives. What replaces the screen (the history entry, closing the panels, the view's style, leaving the
 * without-data state) runs only once the view's dataset is in: an open that fails, is canceled or is overtaken leaves
 * the page as it was. The dataset load calls `dataIn` when everything that can fail has been read, before any panel is told.
 */
import { replaceSessionStyles, saveSessionStylesTo, viewStyleChange } from '../utils/session-style.js';

/**
 * A view opened with its panels sets the session's default plot style (utils/session-style.js
 * viewStyleChange): its own, or none when it has plots on Default, so they look as they did for the sender.
 */
export function adoptViewStyle(view, restyle) {
    const change = viewStyleChange(view);
    if (!change) return;
    replaceSessionStyles(change.styles);
    saveSessionStylesTo(window.sessionStorage);
    restyle();
}

/** While a view's dataset is read, what is on screen is of the dataset before: it takes no input, or it would ask the new one. */
function holdPanels(on) {
    for (const el of document.querySelectorAll('#tile-container, .focus-col')) el.inert = on;
}

/** @param {{currentDataset: () => ?string, hold?: (on: boolean) => void}} host */
export function createArrival({ currentDataset, hold = holdPanels }) {
    let pending = null;
    return {
        /**
         * Run `load` of `path` for a view: `steps` run from the load, once; `gone()` turns true when the view is overtaken.
         * Resolves to whether they ran.
         */
        async open(path, load, steps, gone) {
            const mine = pending = { path, steps, gone, done: false };
            hold(true);
            try {
                await load();
            } finally {
                if (pending === mine) { pending = null; hold(false); }
            }
            return mine.done;
        },
        /** The data of `path` is in. */
        dataIn(path) {
            const view = pending;
            if (!view || view.done || view.path !== path || view.gone() || currentDataset() !== path) return;
            view.done = true;
            hold(false);
            view.steps();
        }
    };
}

/** `fn`, run by the first call only. */
export function once(fn) {
    let done = false;
    return () => { if (!done) { done = true; fn(); } };
}

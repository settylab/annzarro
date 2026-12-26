/**
 * Where a view arrives. What replaces the screen (closing the panels, the view's style, leaving the without-data
 * state) runs only once the view's dataset is in: an open that fails, is canceled or is overtaken leaves
 * the page as it was. The dataset load calls `dataIn` once structure, cells and genes are read, before any panel is told.
 */
import { beginWork } from '../utils/settle-bus.js';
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

/**
 * While a view's dataset is read, what is on screen is of the dataset before: it takes no input, or it would ask the new
 * one, and it is neither saved nor linked, or it would name the new one. An export meanwhile waits.
 */
let endHold = null;
function holdPanels(on) {
    if (on && !document.querySelector('#tile-container .tile[data-tile-id]')) return;      // no view on screen: the welcome screen stays usable
    for (const el of document.querySelectorAll('#tile-container, .focus-col, #btn-save-session, #btn-share-link')) el.inert = on;
    if (on && !endHold) endHold = beginWork('another view');
    else if (!on && endHold) { endHold(); endHold = null; }
}

/**
 * @param {{currentDataset: () => ?string, loading?: (path: string) => ?Promise, hold?: (on: boolean) => void}} host
 *   loading(): the end of the load of `path` that runs now (a Refresh reads it in the view's place), else null
 */
export function createArrival({ currentDataset, loading = () => null, hold = holdPanels }) {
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
                for (let running; !mine.done && !gone() && (running = loading(path));) await running;
            } finally {
                if (pending === mine) { pending = null; hold(false); }
            }
            return mine.done;
        },
        /** A view arrives on its own (one without data): one still waited for is overtaken and holds nothing. */
        release() {
            pending = null;
            hold(false);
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

let drawing = 0;
/** How many of the views being applied are on screen: their panels stand, with their settings, and only draw. */
export const viewsDrawing = () => drawing;

/** Waits for the panels of a view, which stand from now on (`shown` is called), to draw. */
export async function whileDrawing(drawn, shown) {
    drawing += 1;
    shown();
    try { await drawn; } finally { drawing -= 1; }
}

/**
 * "Every cell" in a view. A link or a panel set says it by a `subset` of null; one that says nothing of the cells keeps those shown. Here: what is
 * written into a view that goes out, what null means where it opens, and the question before many more cells load by it.
 */
import { DataManager } from '../data-manager.js';
import { DatasetState } from '../utils/dataset-state.js';
import { cellsAsk, subsampleSize } from '../utils/growth-guard.js';
import { maxSubsetCells } from '../utils/memory-guard-ui.js';
import { isStoreOf } from '../utils/names-of-dataset.js';
import { savedStoreOf } from '../utils/view-store.js';

/** A view for others (a link, a panel set): with every cell shown it says so, whatever the size of the dataset. The address of the page itself says nothing there. */
export function nameEveryCell(view) {
    if (!('subset' in view) && DataManager.getSubsetReply() && !DataManager.getSubset()) view.subset = null;
    return view;
}

/**
 * The user's own last session, whose autosave says nothing of the cells where every cell was shown: over a part, and in a `file`, it says so now.
 * Where no part is shown it opens as any view that names none: a dataset that has grown since is not loaded whole.
 */
export const lastSessionCells = (session, file = false) => ((file || DataManager.getSubset()) && session.view && !('subset' in session.view) ? { ...session, view: { ...session.view, subset: null } } : session);

/** Whether the view just opened names no cells and a part is shown: said, with the way to every cell; a view without data shows none. `pushed`: what view-history.js begin() gave. */
export const keptAPart = (pushed) => pushed === 'cells kept' && DatasetState.get().status !== 'nodata' && !!DataManager.getSubset();
export const keptWords = (what, aside = false) => `The ${what} ${aside ? 'does not say for certain that it was saved on this dataset' : 'names no cells'}: the cells you had shown stay.`;

/**
 * @param {Object} host
 * @param {() => {threshold: number, seed: number}} host.defaults
 * @param {() => number} host.largePoints
 * @param {(cells: number, large: number, view: ?Object) => Object} host.memoryOf
 * @param {() => ?number} host.shownNow - the cells on screen, null when no dataset is open
 * @param {(question: Object) => Promise<?Object>} host.ask - the growth question (main.js _askGrowth)
 * @param {() => void} host.withdraw - takes the question back
 * @param {{asked: () => boolean, stop: () => void}} host.skip - "Don't ask again in this session"
 * @param {(spec: ?Object) => void} host.change - the change of the cells shown
 */
export function createEveryCell({ defaults, largePoints, memoryOf, shownNow, ask, withdraw, skip, change }) {
    /**
     * Before every cell of `path` is loaded: undefined when the user stays, else the subset to load, null for every cell. `picked`: the dataset was
     * chosen for the view; with none on screen its cells are weighed against the part the server would open. `still`: is the answer wanted yet;
     * `left` (a promise): what asked is given up, its question with it.
     */
    async function wanted(path, view = null, { picked = false, still = () => true, left = null } = {}) {
        const structure = await DataManager.getDatasetStructure(path).catch(() => null), after = structure && structure.n_obs;
        if (!Number.isFinite(after)) return null;       // the load fails the usual way
        if (!still()) return undefined;                 // left while the dataset was read: no question comes late, and none in place of a newer one
        const before = DatasetState.get().status === 'nodata' ? null : shownNow(), limits = defaults(), large = largePoints(), memory = memoryOf(after, large, view);
        if (!cellsAsk({ before, after, defaults: limits, largeThreshold: large, memory, skip: skip.asked(), picked })) return null;
        const subsample = subsampleSize({ eligible: after, after, before, defaults: limits, largeThreshold: large, maxCells: maxSubsetCells(after, large) });
        let stands = true;
        if (left) left.then(() => stands && withdraw());
        const choice = await ask({ path, before: before || 0, after, total: after, large, losses: [], memory, nObs: after, subsample });
        stands = false;
        if (!choice) return undefined;
        if (choice.skipRatio) skip.stop();
        return choice.pick === 'subsample' ? { n: choice.size, seed: limits.seed } : null;
    }
    /**
     * The plan of a view about to open at `located`, with what "every cell" comes to there; null when the user stays. Every cell is of the dataset
     * that opens, whatever the view names. Only a panel set loaded onto the dataset that is open already (`onto`), and that names another one, says
     * nothing of its cells. `unasked`: no question; `picked`, `still`, `left`: see wanted().
     */
    async function planned(plan, { located, onto = null, unasked = false, ...asking }) {
        if (!plan.view || plan.view.subset !== null) return plan;
        const view = { ...plan.view }, saved = onto && savedStoreOf(plan.view, plan.datasetPath);
        delete view.subset;
        if (saved && !isStoreOf(saved, onto, located.probe && located.probe.relPath)) return { ...plan, view, aside: true };
        if (!located.path) return plan;
        const subset = unasked ? null : await wanted(located.path, plan.view, asking);
        return subset === undefined ? null : { ...plan, view: { ...view, subset } };
    }
    /** The button beside `keptWords`. */
    const button = () => ({ label: 'Show every cell', run: async () => {
        const path = DataManager.getCurrentDataset(), spec = await wanted(path);
        if (spec !== undefined && path === DataManager.getCurrentDataset()) change(spec);
    } });
    return { planned, button };
}

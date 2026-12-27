/**
 * What the Agents modules ask of the page to show a proposal (M3 contract 6 and 7). The page (main.js) builds it once, with what lives in its
 * closure; the Agents modules, loaded only when agents are on, take it from `proposalHost()`. This module draws no interface of its own and
 * does nothing until one of those modules calls it: with agents off nothing here shows or is written.
 */
import { carried, reconcileClosed } from '../utils/closed-restore.js';
import { DataManager } from '../data-manager.js';
import { SessionManager } from '../session-manager.js';
import { closePlanPanels, panelSetToView } from '../utils/deeplink.js';
import { intentAfterProposal } from '../utils/subset-carry.js';
import { openDatasetFacts } from './kept-filter.js';
import { createIntentEntries, intentAfterStep, filterPart } from './proposal-intent.js';
import { stepLanded, stillOnPreview, stepOutAsked, stepOutAwaited, stepUnderWay, stepsOutOfPreview, viewBusyWhen, viewSettled } from './preview-entry.js';
import { viewOpening } from './open-view.js';
import { viewsDrawing } from './view-arrival.js';
import { DatasetState } from '../utils/dataset-state.js';
import { viewJson, withoutFilledIn } from '../utils/url-history.js';

let host = null;
let viewWrites = 0;

/** main.js says each time an applied view wrote the intent's filter: a history step at a proposal's entry asks whether it did (7.3). */
export function noteViewFilterWrite() { viewWrites += 1; }

/** The page's proposal host, or null before the page made one. */
export const proposalHost = () => host;

const position = () => (window.history.state || {}).azIdx || 0;
/** A step that has not landed is not waited for longer than this; one being applied is, until preview-entry.js gives it up (30 s). Neither is taken for back. */
const STEP_WAIT_MS = 5000;

/**
 * @param {{open: Function, history: {subscribe: Function}, keptIntent: Function, saveIntent: Function, addPanelSet: Function,
 *   applyView: Function, notify: Function, ask: Function, panels: Object}} page - `open` is the opener's `openProposal`
 */
export function createProposalHost(page) {
    const entries = createIntentEntries();
    // a link, a set or a restore is applying (its marker holds), or a dataset is being opened
    const applying = (drawing) => SessionManager.restoreMarker()?.hold > drawing || DatasetState.get()?.status === 'opening';
    viewBusyWhen(() => applying(0));
    let last = position();
    let step = null;                    // a Back or Forward under way: where it started, and the intent and write count then
    const landed = new Set();
    /** The stored intent with its filter replaced. */
    const writeFilter = (filter) => {
        const { size } = page.keptIntent();
        page.saveIntent({ ...(size === undefined ? {} : { size }), ...filter });
    };
    // capture: before the view history's own listener applies anything, which may write the intent
    window.addEventListener('popstate', () => {
        stepOutAsked(false);
        if (!step) step = { from: last, snapshot: page.keptIntent(), writes: viewWrites };
        last = position();
    }, true);
    page.history.subscribe((detail) => {
        if (detail && 'said' in detail) stepLanded();       // the step's view is on screen
        if (step && detail && 'said' in detail) {       // the step has landed (app/view-history.js emits `said` then only)
            const filter = intentAfterStep({ from: step.from, to: last, entries: entries.list(), snapshot: step.snapshot, mainWrote: viewWrites !== step.writes });
            if (filter) writeFilter(filter);
            step = null;
        } else if (!step && position() > last) {
            entries.pushed(position());
        }
        if (!step) last = position();
        // what was still to be written can have made the entry a step ends on one of the preview's own: the view before is not back
        const told = detail && 'said' in detail && stillOnPreview() ? { ...detail, failed: true } : detail;
        for (const fn of [...landed]) fn(told);
    });

    host = {
        position,
        /** The view on screen as one text, without what the page fills in itself, its history entry, and whether nothing is on its way: a view is, until its panels stand, and what they draw then is no other view (agents/view-watch.js). */
        seen: () => (!page.panels.isReady() ? { view: '', position: position(), still: false } : { view: withoutFilledIn(`${DataManager.getCurrentDataset() || ''}\n${viewJson(SessionManager.captureView())}`), position: position(),
            still: viewSettled(() => applying(viewsDrawing())) && !viewOpening() && !page.history.underWay() }),       // before the panels have their place: not known
        /** The dataset on screen, or null. */
        dataset: () => DataManager.getCurrentDataset() || null,
        keptWhere: () => page.keptIntent().where,
        /** Call `fn` when the history entry on screen changes; returns what stops it. */
        onStep(fn) { landed.add(fn); return () => landed.delete(fn); },
        notify: page.notify,
        /** Write a state on the entry on screen, its address as it is. */
        putState: page.history.putState,
        ask: page.ask,

        /** Open a proposal's checked document on the open dataset; `before` is the view it replaces, `brought` takes the ids of the panels it adds; `into`: see `openDataset`. Nothing is written to the intent. */
        async open(document, { preview = null, brought, into = null } = {}) {
            const before = SessionManager.captureView();
            const done = await page.open({ datasetPath: DataManager.getCurrentDataset(), document, preview, brought, into });
            if (done.status === 'ok' && done.position) entries.record(done.position, page.keptIntent());
            return { ...done, before };
        },

        /**
         * Open the dataset at `path` as the user's own choice of it does, with what that asks. Resolves to `{into}`, the position of the history
         * entry it made (null where it made none), which what follows can join (`open`, `join`); or to null where the dataset on screen is the
         * one before: it did not open, or the user stayed. Which dataset is on screen then is the server's to say (agents/open-dataset.js).
         */
        async openDataset(path) {
            const before = host.dataset(), from = position(), steps = page.history.steps();
            await DatasetState.open(path, { source: 'user' });
            if (!host.dataset() || host.dataset() === before || DatasetState.get().status !== 'open') return null;
            return { into: steps === page.history.steps() && position() > from ? position() : null };
        },
        /** What is changed next, in the same turn, is one step with the entry `into` (`openDataset`). */
        join: (into) => (into === null ? Promise.resolve(false) : page.history.join(into)),

        /** The proposal whose entry is `at` is kept: the intent takes what it applied, and keeps what this dataset lacks (7.4). */
        async keep(at, pruned) {
            if (!pruned) return;
            const entry = at ? entries.get(at) : null;
            const now = page.keptIntent();
            const facts = await openDatasetFacts([...(now.where || []), ...((entry && entry.before.where) || [])]);
            const merged = intentAfterProposal(now, pruned, facts);
            if (merged) writeFilter(filterPart(merged));
            const after = entry && intentAfterProposal(entry.before, pruned, facts);
            if (after) entries.record(at, entry.before, after);
        },

        /** Resolves when what changed on screen since the last entry of the history has its own. */
        written: () => page.history.writeNow({ key: {} }),

        /** Return to the view before the entry at `at`, however many steps were made since (Discard). Resolves false, or rejects, where that view failed to load or never came. */
        back(at, before) {
            const by = at ? at - 1 - position() : stepsOutOfPreview();      // what was done on a proposal that could not be left has entries of its own
            // steps add up: with one still to come, a second would leave the view before as well. And where the page stands on that view's entry
            // already, no step shows it. So it is put on screen here
            if (stepOutAwaited() || !by) {
                return page.applyView({ datasetPath: DataManager.getCurrentDataset(), view: before }, { exact: true, keepFilter: false, retry: false }).then((applied) => {
                    if (applied && applied.failed) return false;
                    host.closeAsBefore(before, new Set());
                    return true;
                });
            }
            return new Promise((resolve) => {
                const stop = host.onStep((detail) => { if (detail && 'said' in detail) finish(!detail.failed); });
                const late = () => { if (stepUnderWay()) timer = setTimeout(late, STEP_WAIT_MS); else finish(false); };      // only a landing says that the view is back
                let timer = setTimeout(late, STEP_WAIT_MS);
                function finish(shown) { clearTimeout(timer); stop(); resolve(shown); }
                stepOutAsked(true);
                window.history.go(by);
            });
        },

        /** Every panel's id, closed ones and those only kept (utils/closed-restore.js) included: what an `add` brought is told by the difference. */
        panelIds: () => [...page.panels.getAllPanels().map((p) => p.getId()), ...carried.ids()],
        removePanels(ids) {
            for (const id of ids) if (page.panels.getPanel(id)) page.panels.deletePanel(id);
            carried.drop(new Set(carried.ids().filter((id) => !ids.includes(id))));
        },

        /** The panels of `before` that are closed now have the settings they had there, not a proposal's; those in `except` are another view's. */
        closeAsBefore(before, except) {
            const { add, replace } = reconcileClosed(closePlanPanels({ view: before }).closedPanels.filter(({ id }) => !except.has(id)), page.panels.panelStates());
            page.panels.restoreClosedPanels([...add, ...replace]);
        },

        /** Those of `ids` that are not open go: a panel on screen belongs to the view shown. */
        removeClosed(ids) {
            const open = new Set(page.panels.getActivePanels().map((p) => p.getId()));
            host.removePanels(ids.filter((id) => !open.has(id)));
        },

        /** An `add` proposal: the set's panels arrive closed in Current panels, as "Add panels closed" does. `madeFor`: the name of the other dataset it was made for. */
        addPanels(document, name, { madeFor = null } = {}) {
            const plan = panelSetToView(document);
            if (!plan) throw new Error('not a panel set');
            return page.addPanelSet({ ...plan, datasetPath: null }, name, madeFor);
        },
    };
    return host;
}

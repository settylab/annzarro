/**
 * What the Agents modules ask of the page to show a proposal (M3 contract 6 and 7). The page (main.js) builds it once, with what lives in its
 * closure; the Agents modules, loaded only when agents are on, take it from `proposalHost()`. This module draws no interface of its own and
 * does nothing until one of those modules calls it: with agents off nothing here shows or is written.
 */
import { carried, closedPanelsOfView, reconcileClosed } from '../utils/closed-restore.js';
import { DataManager } from '../data-manager.js';
import { SessionManager } from '../session-manager.js';
import { closePlanPanels, encodeView, encodeViewPayload, panelSetToView, syncedLocation } from '../utils/deeplink.js';
import { intentAfterProposal } from '../utils/subset-carry.js';
import { openDatasetFacts } from './kept-filter.js';
import { createIntentEntries, intentAfterStep, filterPart } from './proposal-intent.js';
import { anyStepLanded, BY, onPreviewsEntry, proposalCame, stepLanded, stepOutAsked, stepOutAwaited, stepsOutOfPreview, usersViewStands, viewBusyWhen, viewSettled, viewStood } from './preview-entry.js';
import { viewOpening } from './open-view.js';
import { userSteps, usersOpeningWaits } from './users-acts.js';
import { wayBackTo } from './step-ledger.js';
import { viewsDrawing } from './view-arrival.js';
import { DatasetState } from '../utils/dataset-state.js';
import { describeFrom } from '../utils/step-label.js';
import { unrecordedChange, viewJson, withoutFilledIn } from '../utils/url-history.js';

let host = null;
let viewWrites = 0;

/** main.js says each time an applied view wrote the intent's filter: a history step at a proposal's entry asks whether it did (7.3). */
export function noteViewFilterWrite() { viewWrites += 1; }

/** The page's proposal host, or null before the page made one. */
export const proposalHost = () => host;

const position = () => (window.history.state || {}).azIdx || 0;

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
    let users = {};                     // {before, at, written}: the entry of the user's view that a proposal was opened over
    let own = null;                     // {path, payload, label, mine, landed}: a change of the user's made since, for an entry of its own right behind that one, as the step out of the proposal lands
    let step = null;                    // a Back or Forward under way: where it started, and the intent and write count then
    const landed = new Set();
    /** The stored intent with its filter replaced. */
    const writeFilter = (filter) => {
        const { size } = page.keptIntent();
        page.saveIntent({ ...(size === undefined ? {} : { size }), ...filter });
    };
    // capture: before the view history's own listener applies anything, which may write the intent
    window.addEventListener('popstate', () => {
        if (!stepOutAwaited() && position() !== wayBackTo()) userSteps();
        anyStepLanded();
        if (own && position() <= own.mine.at) own.landed = true;      // above it the page is still on the proposal
        if (!step) step = { from: last, snapshot: page.keptIntent(), writes: viewWrites };
        last = position();
    }, true);
    /** The change gets its entry, where the page stands on that of the view it was made on. */
    const enter = ({ path, payload, label, mine }) => {
        if (position() !== mine.at) { page.notify('Change not kept', 'You went further back while a proposal was left. What you had changed while it opened is not in the history.', 'warning'); return; }
        const url = syncedLocation(window.location.href, path, payload);      // against the address of that entry, not of the proposal's, which may be the same change
        if (url) { page.history.push(url, label); entries.pushed(position()); }      // else that entry holds it already
        Object.assign(mine, { at: position(), written: true });
    };
    page.history.subscribe((detail) => {
        if (own && own.landed) {      // before the address is read: the step shows this entry, and what opens next comes behind it
            const change = own, there = position(), known = entries.list();
            own = null;
            enter(change);
            if (step && position() !== there) step.over = { at: position(), there, known };      // the proposal's place is the change's now: what the step does to the filter is reckoned as if it had landed below
        }
        if (detail && 'said' in detail) stepLanded();       // the step's view is on screen
        if (step && detail && 'said' in detail) {       // the step has landed (app/view-history.js emits `said` then only)
            const { at, there, known } = step.over || {};
            const filter = intentAfterStep({ from: step.from, to: position() === at ? there : position(), entries: known || entries.list(), snapshot: step.snapshot, mainWrote: viewWrites !== step.writes });
            if (filter) writeFilter(filter);
            step = null;
        } else if (!step && position() > last) {
            entries.pushed(position());
        }
        if (!step) last = position();
        // the entry says whose view a step has shown: one of the preview's own, also where what was still to be written made it that
        if (detail && 'said' in detail && !detail.failed && !detail.overtaken) { if (onPreviewsEntry()) proposalCame(); else usersViewStands(BY.step); }
        for (const fn of [...landed]) fn(detail);
    });

    /** Resolves once the next step has landed, to whether its view is on screen: only a landing says so; not where the user opened something else over it. */
    const stepShown = () => new Promise((resolve) => { const stop = host.onStep((detail) => { if (detail && 'said' in detail) { stop(); resolve(!detail.failed && !detail.overtaken); } }); });

    host = {
        position,
        /** Whether the page steps forward again after a Back that only took back an unwritten change: the entry on screen is not where the user went. */
        turning: () => page.history.turning(),
        /** The view on screen as one text, without what the page fills in itself, its history entry, and whether nothing is on its way: a view is, until its panels stand, and what they draw then is no other view (agents/view-watch.js). */
        seen: () => (!page.panels.isReady() ? { view: '', position: position(), still: false } : { view: withoutFilledIn(`${DataManager.getCurrentDataset() || ''}\n${viewJson(SessionManager.captureView())}`), position: position(),
            still: viewSettled(() => applying(viewsDrawing())) && !viewOpening() && !usersOpeningWaits() && !page.history.underWay() }),       // before the panels have their place: not known
        /** How many steps of the user's this page took. */
        steps: () => page.history.steps(),
        /** What changes with each view, dataset or step the user asks for, from the press on. */
        chosen: page.chosen,
        /** Whether something the user opens is on its way: nothing is begun unasked then. */
        opens: () => viewOpening() || usersOpeningWaits(),
        /** The dataset on screen, or null. */
        dataset: () => DataManager.getCurrentDataset() || null,
        keptWhere: () => page.keptIntent().where,
        /** Call `fn` when the history entry on screen changes; returns what stops it. */
        onStep(fn) { landed.add(fn); return () => landed.delete(fn); },
        notify: page.notify,
        /** Write a state on the entry on screen, its address as it is. */
        putState: page.history.putState,
        ask: page.ask,

        /** Open a proposal's checked document on the open dataset; `before` is the view it replaces, `changed` whether the user changed it and their entry lacks that, `brought` takes the ids of the panels it adds; `into`: see `openDataset`; `since`: `steps()` when it was asked for: a later one ends the opening; `still`: whether it may still open. Nothing is written to the intent. */
        async open(document, { preview = null, brought, into = null, since = null, still, unasked = false } = {}) {
            const before = SessionManager.captureView();
            const done = await page.open({ datasetPath: DataManager.getCurrentDataset(), document, preview, brought, into, since, still, unasked });
            if (done.status === 'ok' && done.position) entries.record(done.position, page.keptIntent());
            // the cells are those of the view it was asked on: as it arrives they may be the proposal's
            const theirs = done.before && unrecordedChange(done.before, before) ? { ...before, layout: done.before.layout, constants: done.before.constants } : before;
            return { ...done, before: theirs, changed: theirs !== before && host.unwritten(theirs, before, done.position) };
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

        /**
         * Whether `now` holds a change of the user's that `before` lacks, and that no entry has. One made just before a proposal was asked for can be missing in `before`
         * (a close still on its way), yet it was written as the proposal's entry was made, at `position`: the views are asked, for an entry's address may say the same in other words.
         */
        unwritten: (now, before, position) => unrecordedChange(now, before) && (!position || page.history.changedSinceBegun(now)),

        /**
         * Return to the view before the entry at `at`, however many steps were made since (Discard). Resolves false, or rejects, where that view failed to load; not at all where
         * its step never lands: who waits says how long. `stood`: the entry of that view. `changed`: `before` has a change that no entry has yet: it gets one of its own.
         */
        async back(at, before, changed, stood) {
            if (!before || typeof stood !== 'number') throw new Error('back() needs the view it returns to, and its entry');
            if (users.before !== before) users = { before, at: stood, written: false };
            const mine = users;
            let change = null;
            if (changed && !mine.written) {
                const path = page.labelOf(DataManager.getCurrentDataset());
                const none = !Object.keys(before.layout?.panelConfigs || {}).length;      // the address of a view without panels names none, as view-history.js writes it
                change = { mine, path, label: describeFrom(null, before, path), payload: none ? null : encodeView(before) };
                if (!own) own = change;      // a Back of theirs that lands in this wait takes it along, before its view is read
                if (!none) change.payload = await encodeViewPayload(before);
                if (change.landed) return true;      // one did: what it shows is on its way
                if (own === change) own = null;
            }
            // from here to the step in one turn: where the user stands is asked now, not before the wait
            const by = at ? at - 1 - position() : stepsOutOfPreview();      // what was done on a proposal that could not be left has entries of its own
            // below that entry the user went on back: the view they went to stands, and none is put over it, however late this one comes
            const there = () => position() >= mine.at;
            if (!there()) { if (change) enter(change); return true; }
            // steps add up: with one still to come, a second would leave the view before as well. And where the page stands on that view's entry
            // already, no step shows it. So it is put on screen here
            if (stepOutAwaited() || !by) {
                if (change && stepOutAwaited()) own = own || change;
                else if (change) enter(change);
                const applied = await page.applyView({ datasetPath: DataManager.getCurrentDataset(), view: before }, { exact: true, keepFilter: false, retry: false, counted: true, still: there });
                return !there() || viewStood(applied);
            }
            const back = stepShown();
            own = change;
            stepOutAsked(position() + by);
            window.history.go(by);
            return back;
        },

        /** The user's Undo of the change on the entry `at`, where the page still stands on it and no other step is still to land, for two would add up (one whose view only loads is ended by this): a Back of theirs, and counted as one. Resolves as `back`; false: none was taken. */
        async undo(at) {
            if (position() !== at || stepOutAwaited() || wayBackTo() !== null || page.history.stepAsked()) return false;
            const back = stepShown();
            window.history.back();
            return back;
        },

        /** Every panel's id, closed ones and those only kept (utils/closed-restore.js) included: what an `add` brought is told by the difference. */
        panelIds: () => [...page.panels.getAllPanels().map((p) => p.getId()), ...carried.ids()],
        removePanels(ids) {
            for (const id of ids) if (page.panels.getPanel(id)) page.panels.deletePanel(id);
            carried.drop(new Set(carried.ids().filter((id) => !ids.includes(id))));
        },

        /** Whether the page stands on the entry of the user's view `before`: `stood`, or the one its change got as the proposal was left. */
        onEntryOf: (before, stood) => position() === (users.before === before ? users.at : stood),

        /** The panels of `before`, open or closed in it, that are closed now have the settings they had there, not a proposal's; `except(id)`: another view's. */
        closeAsBefore(before, except) {
            const theirs = [...closePlanPanels({ view: before }).closedPanels, ...closedPanelsOfView(before).closed];
            const { add, replace } = reconcileClosed(theirs.filter(({ id }) => !except(id)), page.panels.panelStates());
            page.panels.restoreClosedPanels([...add, ...replace]);
        },

        /** Whether a view is being applied or a dataset opened. */
        busy: () => applying(0),
        /** Whether the view the page opened with has an entry in the history: before that no step returns to it. */
        recorded: () => page.history.recorded(),

        /** What `act` does to the panels is the page's own doing: no step of the user's. */
        setRight: (act) => page.history.setRight(act),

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

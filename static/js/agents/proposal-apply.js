/**
 * The user's decisions on a proposal (M3 contract 5 and 6): Preview, Keep, Discard, Accept, Add, Decline, and what ends a preview without a
 * button. The page decides about one document: the text it received is hashed and that same text is parsed and opened, and the accept
 * names the hash. `acceptProposal(proposal, {auto})` is the function behind Accept (and the seam of the levels above Ask).
 */
import { theAgent } from './dom.js';
import { withUsersCells } from './users-cells.js';
import { enums, wordsFor } from './contract.js';
import { named } from './enum-names.js';
import { pageRecords, panelIdsOf } from './view-upload.js';
import { checkedDocument, outlineIds, filtersOnScreen, changeTold, addedTold } from './proposal-check.js';
import { isOfOpen } from './open-dataset.js';
import { datasetWords } from './dataset-name.js';
import { forAnother, anotherWords } from './other-dataset.js';
import { beginPreview, keepPreview, closePreview, previewSettled, previewEnding, onceUsersView, isUsersPanel, BY, beforeSwitch, proposalCame, stepOutAwaited, stepUnapplied, stepUnderWay, onPreviewsEntry, onPassedOver, usersViewOn, viewSettled } from '../app/preview-entry.js';
import { createPreviewBar } from './proposal-bar.js';
import { unanswered, refusedWords } from './refused-words.js';
import { SWITCH_WAIT_MS, LEFT_WORDS, WAITS_WORDS, TOO_LONG_WORDS, NEVER_CAME_WORDS, STOPPED_WORDS, createGiveWay, endedInTime, isStopped } from './switch-wait.js';
import { panelSetToView } from '../utils/deeplink.js';
import { asksForNames, diffOnScreen } from '../app/kept-filter.js';
import { SessionManager } from '../session-manager.js';
import { Config } from '../config.js';
import { DatasetState } from '../utils/dataset-state.js';

const PHASE = named(enums.proposalPhases);
const ENDED = named(enums.proposalEnded);
const MODE = named(enums.proposalModes);

const STUCK_WORDS = 'Your own view could not be shown again, so the proposal is still on screen. What you change now is not saved. Discard tries once more.';

// export-unused-ok: held to the contract by annzarro/tests/js/agents-contract-levels.test.mjs
export const ENDED_WORDS = wordsFor(enums.proposalEnded, {
    withdrawn: 'The agent withdrew this proposal, so the preview was closed.',
    expired: 'This proposal expired, so the preview was closed.',
    declined: 'This proposal was declined in another tab, so the preview was closed.',
    closed: 'This proposal was closed in another tab, so the preview was closed.',
    superseded: 'The agent replaced this proposal with a newer one, so the preview was closed.',
    accepted: 'This proposal was accepted in another tab, so the preview was closed.',
});
const UNKNOWN_WORDS = 'AnnZarro did not answer, so this proposal may or may not have been accepted. The preview stays; Keep asks again.';
const NOT_READ = 'This proposal could not be read, so nothing was added.';
const CLOSED_WORDS = 'AnnZarro did not take this proposal, so the preview was closed.';
const NOT_ON_SCREEN = 'Not kept: your own view was on screen, not the proposal. It stays listed as long as it waits.';
const CHANGING = 'Your view is changing. Try again in a moment.';
const LOADING = 'The page is still loading. Try again in a moment.';
/** The view before a proposal is waited for this long from the press on, where no switch waits: then the bar's Discard is there again (chosen: a slow store may end by itself). */
const VIEW_WAIT_MS = 15000;
/** How soon it is asked again whether a view is still on its way. */
const ASK_AGAIN_MS = 250;

let active = null;

/** How the user takes a proposal whose dataset is not the open one: open that one first, or add it to the open one. */
export const WAY = Object.freeze({ open: 'open', here: 'here' });

/** What differs between two views of the dataset on screen, an agent's one the second; `from` null: the view on screen. */
export const compareViews = async (from, to) => active.compare(from, to);

/** Accept `proposal` (the card form of `state.proposals`). `auto`: applied by a level above Ask; `still`: asked once the server has said yes, whether it may open; `undisturbed`: the same, from then until its entry is made. */
export function acceptProposal(proposal, { auto = false, still, undisturbed } = {}) {
    if (!active) return Promise.resolve({ status: 'unavailable' });
    return active.accept(proposal, { auto, still, undisturbed });
}

/**
 * @param {object} env
 * @param {object} env.api - agents/api.js
 * @param {string} env.page - this page load's id (16 hex)
 * @param {() => object|null} env.host - app/proposal-host.js `proposalHost`
 * @param {() => void} env.changed - the state on screen changed (a preview began or ended): repaint and ask the server again
 * @param {() => void} env.closePanel
 * @param {(id: string) => Promise<object|null>} env.fresh - the card form of a waiting proposal, asked of the server now; null when it waits no more
 * @param {() => object} env.names - `dataset_names` of the last state
 * @param {() => string} env.openName - what the last state calls the dataset on screen
 */
export function createProposals(env) {
    const { api, page } = env;
    const documents = new Map();        // id:sha256 -> the checked document
    let preview = null;                 // {proposal, dataset, position, since, before, brought, pruned, subset}
    let busy = false;
    let leaving = null;                 // the proposal a Discard is taking off the screen: it counts as previewed until that is over
    let stopStep = null;
    let running = Promise.resolve();      // the preview step under way: a switch waits for it
    let asking = 0;                     // requests the step under way waits on, not answered yet (a report sent aside does not count)
    const ask = async (request) => { asking += 1; try { return await request; } finally { asking -= 1; } };
    let gaveUp = 0;                     // switches and locks that did not wait: a step begun before one does not go on
    let letGo = () => {};               // a step that is given up on counts as under way only until what is given to this resolves
    const tracked = (step) => (...args) => {
        const done = step(...args);
        running = Promise.race([done.catch(() => {}), new Promise((resolve) => { letGo = resolve; })]);
        return done;
    };
    const bar = createPreviewBar({ keep: tracked(() => keep()), discard: tracked(() => discard()) });
    // the user switches dataset during a preview: a Discard, as a reload is. A preview being opened or kept is waited for first
    let switching = null;
    let opening = null;        // the preview that is being opened: {on: its dataset, proposal, then: the server's state at the press, stopped}
    let known = null;          // the server's last state
    let stopOpening = null;    // ends that opening, from its history entry on, and resolves once the user's view stands
    let ending = null;         // {over, hurry}: the end of a proposal that is being left (`end`), which a switch waits for: it would take the proposal along
    const giveWay = createGiveWay({ shown: () => preview, leaving: () => !!(switching || ending || leaving), discard: tracked((how) => discard(how)) });
    beforeSwitch((path) => {
        const under = preview ? preview.dataset : opening && opening.on;
        if (switching) return switching.then(stays);       // a second link or switch: after the same Discard, in the order of the presses
        if (!(under || ending) || path === (under || host().dataset())) return null;
        if (ending) ending.hurry();
        if (opening && !preview) say(WAITS_WORDS);
        // only an unanswered request and a preview being opened are given up on: what else the page is doing itself (a view being applied) is waited for
        switching = (under ? endedInTime(running, () => !asking && !opening).then((late) => (late ? leave() : discard({ tell: false, then: PHASE.discarded }))) : ending.over)
            .then(async () => { if (ending) await ending.over; }).finally(() => { switching = null; });      // the step back of one that was stopped may still be on its way; still there: its view before did not load
        return switching.then(stays);
    });

    /** What a view of the user's needs of a proposal it opens over: `over` is for when that view has the screen, with the ids it brings, `gone` for when it opens no more. */
    const stays = (_, held = preview) => held && { before: held.before, over() { if (preview === held) settle(clear(), BY.view); }, gone: giveWay.hold() };

    /** The step under way does not go on; a preview that is being opened never comes on screen. */
    function giveUp() {
        gaveUp += 1;
        const stood = stopOpening ? stopOpening() : null;
        if (stood) letGo(stood);
        return stood;
    }

    /** The switch goes on without the server: the preview comes off the screen now; a Keep answered later opens nothing and is said. */
    async function leave() {
        const stopped = giveUp();
        if (stopped) { await stopped; if (!preview) say(TOO_LONG_WORDS, 'warning'); return; }      // else the bar says it
        if (!preview) return;           // nothing on screen: a document still loading, or a result still being sent
        const ended = clear();
        closePreview();
        await end(ended, goBack(ended));
        say(LEFT_WORDS, 'warning');
    }

    function load(proposal) {
        const key = `${proposal.id}:${proposal.sha256}`;
        let found = documents.get(key);
        if (!found) {
            found = checkedDocument(api, proposal);
            documents.set(key, found);
            found.catch(() => documents.delete(key));
        }
        // the checked document is kept as it came; the user's own cells are those of the view on screen now
        return found.then((got) => (got.document ? { ...got, document: withUsersCells(got.document, SessionManager.captureView()) } : got));
    }

    const host = () => env.host();
    const say = (message, type = 'info') => host().notify(`Proposal`, message, type);
    const from = (proposal) => theAgent(proposal.agent);
    const compare = async (before, after) => diffOnScreen(host().dataset(), after, undefined, host().keptWhere(), before ? { captureView: () => before } : SessionManager, 'proposal');

    /** `on`: the dataset that `subset` and `records` were read on (the server keeps none of another one's); null where there are none. */
    async function send(proposal, phase, subset, records, on) {
        try {
            await api.proposalResult(proposal.id, { sha256: proposal.sha256, page, phase, panels: records, subset, dataset: on });
        } catch (error) {
            console.warn('The result of a proposal was not sent:', error);
        }
    }

    const sendSettled = async (proposal, phase, subset, on) => {
        const there = () => host().dataset() === on && DatasetState.get().status !== 'opening';
        let records = null;
        try { records = there() ? await pageRecords(SessionManager.captureView()) : null; } catch (error) { console.warn('The panels could not be inspected:', error); }
        if (!there()) records = null;      // another dataset was opened meanwhile: its panels are not the proposal's
        // a preview ended meanwhile is not reported as one still looked at
        if (phase === PHASE.preview && !(preview && preview.proposal.id === proposal.id)) return;
        await send(proposal, phase, subset, records, on);
    };

    const outline = (ids) => {
        const wanted = new Set(ids);
        for (const tile of document.querySelectorAll('.tile[data-tile-id]')) tile.classList.toggle('agents-proposed', wanted.has(tile.dataset.tileId));
    };

    /**
     * The outlines go, and the page stops watching; the view stays as it is. The bar stays, its buttons off, until `removeBar()` of what is
     * returned: a proposal is not on screen without its bar.
     */
    function clear() {
        const ended = { ...preview, removeBar: bar.leaving() };
        preview = null;
        if (stopStep) { stopStep(); stopStep = null; }
        outline([]);
        env.changed();
        return ended;
    }

    /**
     * The proposal has been left, by whatever way: it is over once a view of the user's stands (app/preview-entry.js knows), and at the latest at one limit, counted
     * from the press: the proposal is on screen still, and Discard is there again. That comes sooner where no view is on its way, and where a switch waits (`hurry`).
     * @param {?Promise} way - the way back that was asked for: a view is on its way until it has ended
     * @returns {Promise<void>} resolves once that is decided
     */
    function end(ended, way = null) {
        if (stepUnapplied() && onPreviewsEntry()) proposalCame();      // a step was bringing it again: the view of the user's that stood before it is no longer known to stand, and no clock makes it so
        let until = Date.now() + VIEW_WAIT_MS;
        let coming = !!way;
        let timer = null;
        let watched = null;      // what stops the watch for a view of the user's
        let done;
        const over = new Promise((resolve) => { done = resolve; });
        const mine = ending = { over, hurry() { until = Math.min(until, Date.now() + SWITCH_WAIT_MS); } };
        if (switching) mine.hurry();
        // a step out that never landed is no more waited for once another way back was asked for
        const onItsWay = () => coming || (way ? stepUnderWay() && !stepOutAwaited() : stepUnapplied()) || host().busy();
        const finish = (how) => {
            clearTimeout(timer);
            unstep();
            if (watched) watched();
            ending = null;
            done();
            how();
        };
        const look = () => {
            clearTimeout(timer);
            if (ending !== mine) return;
            const late = Date.now() >= until;      // one that stood before a step under way is not what that step brings
            if (!watched && (late || !usersViewOn() || !stepUnapplied())) watched = onceUsersView((by) => finish(() => settle(ended, by)));
            if (ending !== mine) return;      // one stands already
            if (late || !onItsWay()) finish(() => stuck(ended));
            else timer = setTimeout(look, ASK_AGAIN_MS);
        };
        const unstep = host().onStep(look);
        if (way) way.then(() => { coming = false; look(); });
        look();
        return over;
    }

    /**
     * A view of the user's is on screen: the panels the proposal brought go for good, and one of theirs that is closed has its settings back, as a
     * step has from its entry; the page reads that of a view without open panels as no list. One the user had, or made meanwhile, or that their view brings, is none of them.
     */
    function settle({ before, stood, brought, removeBar = () => {} }, by) {
        try {
            if (by === BY.view) host().closeAsBefore(before, isUsersPanel); else if (host().onEntryOf(before, stood)) host().closeAsBefore(before, () => false);
            host().removeClosed(brought.filter((id) => !isUsersPanel(id)));
        } finally { previewSettled(); removeBar(); }      // whatever became of those panels, the view is saved again
    }

    /**
     * The view before did not load, or the step to it has not landed: the proposal is still on screen and still not the user's view (`previewSettled` is not called). The bar
     * says so and offers Discard, which tries again; a view of the user's that stands, whatever brings it, ends it too.
     */
    function stuck(ended) {
        preview = { ...ended, position: null, stuck: true };
        bar.show(from(ended.proposal), [ended.never ? NEVER_CAME_WORDS : STUCK_WORDS], false);
        stopStep = onceUsersView((by) => settle(clear(), by));
        env.changed();
    }

    /** A proposal opens only on the dataset it was made for (invariant 11), whoever asks: the card, or a level above Ask. */
    const onItsDataset = (proposal) => isOfOpen(proposal, host().dataset());

    async function startPreview(proposal) {
        if (busy || preview) return;
        // the one before is still on screen, or a step of the user's: its view would take the proposal's place
        if (previewEnding() || stepUnderWay()) { say(CHANGING, 'warning'); return; }
        if (!host().recorded() && host().busy()) { say(LOADING, 'warning'); return; }      // not where the page has loaded and cannot write its address
        busy = true;
        const since = host().steps(), mine = gaveUp;
        let over = false;      // given up on, and left already: what comes of it now is nobody's
        if (onItsDataset(proposal)) opening = { on: host().dataset(), proposal, then: known };      // from here a switch has a preview to wait for
        try {
            const got = await ask(load(proposal));
            if (!got.document || mine !== gaveUp) return;
            // what will change is read from the view BEFORE the open: afterwards every tile reads Unchanged
            const diff = await diffOnScreen(host().dataset(), panelSetToView(got.document).view, undefined, host().keptWhere(), SessionManager, 'proposal');
            if (!onItsDataset(proposal) || mine !== gaveUp) return;
            if (since !== host().steps()) { say(CHANGING, 'warning'); return; }
            if (Config.AUTOSAVE.ENABLED) SessionManager.saveToLocalStorage();      // none is made until the preview is over
            const at = host().position();
            const before = SessionManager.captureView();
            const brought = [], id = beginPreview();      // from here what is on screen is not the user's view
            let done = null;
            stopOpening = () => {
                const never = usersViewOn(), now = SessionManager.captureView(), position = host().position() > at ? host().position() : null;
                const ended = { proposal, dataset: host().dataset(), position, stood: position ? position - 1 : at, brought, never, changed: never && host().unwritten({ ...before, layout: now.layout, constants: now.constants }, before, position), before: never ? { ...before, layout: now.layout, constants: now.constants } : before };
                over = true;
                stopOpening = opening = null;
                busy = false;
                closePreview();
                env.changed();
                const way = position || !never || host().busy();
                if (way) proposalCame();      // only a view that comes from now on counts as the user's
                return end(ended, way ? goBack(ended) : null);
            };
            try { done = await host().open(got.document, { preview: id, brought, since }).finally(() => { if (!over) stopOpening = opening = null; }); } catch (error) {
                if (over) return;
                console.error('A preview did not open:', error);
                preview = { proposal, dataset: host().dataset(), position: host().position() > at ? host().position() : null, stood: at, before, brought };
                busy = false;
                proposalCame();
                await discard({ say: `The proposal from ${from(proposal)} could not be opened.`, tell: false });      // part of it may be on screen
                return;
            }
            if (over) return;
            if (done.status !== 'ok') {      // overtaken: by a Back, or by another view of the user's, whose panels these may be; or `failed`: nothing of it came on screen
                closePreview();
                end({ proposal, dataset: host().dataset(), stood: done.position ? done.position - 1 : at, before, brought });
                if (done.status === 'cancelled' && !done.failed && mine === gaveUp) say(CHANGING, 'warning');      // enum-scan-ok: how the page's own opening of a view ended, no status of a drawing
                return;
            }
            preview = { proposal, dataset: host().dataset(), position: done.position, stood: done.position ? done.position - 1 : at, since, before: done.before, changed: done.changed, brought, pruned: done.pruned, subset: done.subset };
            if (mine !== gaveUp) { busy = false; await discard({ tell: false }); return; }      // a lock did not wait for it
            outline(outlineIds(diff));
            bar.show(from(proposal), [...done.losses, done.tooMany ? `It has ${done.tiles} panels, so they are listed closed; reopen the ones you want.` : ''].filter(Boolean));
            stopStep = host().onStep(() => left());
            env.closePanel();
            env.changed();
            sendSettled(proposal, PHASE.preview, done.subset, preview.dataset);
        } finally {
            if (!over) { opening = null; busy = false; left(); }      // a step that landed meanwhile was not heard
        }
    }

    /** The user went Back past the preview's entry, or to another dataset: the bar goes, the proposal stays pending. */
    function left() {
        if (!preview || (busy && !preview.stuck)) return;      // stuck and busy: a Keep the switch did not wait for
        const elsewhere = DatasetState.get().status !== 'opening' && host().dataset() !== preview.dataset;      // one that is opening may still fail
        // without an entry of its own any step puts another view in its place, but for one between the entries of what the user changed in it
        const back = preview.position ? host().position() < preview.position : !preview.stuck && host().steps() !== preview.since && !onPreviewsEntry();
        const over = (back && !host().turning()) || elsewhere;
        if (!over) return;
        const ended = clear();
        closePreview();
        end(ended);
        send(ended.proposal, PHASE.discarded, null, null, null);
    }

    /** Go back to the view before a preview; resolves when that has ended, well or not (`end` asks which view is on screen). */
    const goBack = ({ position, before, changed, stood }) => host().back(position, before, changed, stood)
        .catch((error) => { console.error('The view before a preview did not load:', error); });

    async function discard({ say: sentence = null, tell = true, then = null } = {}) {
        if (busy) { giveUp(); return; }      // the step under way asks
        if (!preview) return;
        busy = true;
        leaving = preview.proposal.id;
        try {
            const ended = clear(), { proposal } = ended;
            closePreview();      // before the step back: a Forward pressed while it applies is stepped out of
            await end(ended, goBack(ended));
            if (tell) await ask(send(proposal, PHASE.discarded, null, null, null));
            if (then) send(proposal, then, null, null, null);      // not waited for: a switch is not held up by the server
            if (sentence) say(sentence);
        } finally {
            busy = false;
            leaving = null;
            env.changed();
        }
    }

    const acceptedNotice = (proposal, losses = []) => say([`Proposal from ${from(proposal)} accepted. Undo returns to the view you had.`, ...losses].join(' '));

    async function keep() {
        if (!preview || busy || preview.kept) return;
        if (usersViewOn()) {      // the bar was left over a view of the user's own: that is no yes to the proposal, which has been left
            const ended = clear();
            closePreview();
            await end(ended);
            say(NOT_ON_SCREEN, 'warning');
            send(ended.proposal, PHASE.discarded, null, null, null);
            return;
        }
        const held = preview;
        const { proposal, dataset, position, pruned, subset } = held;
        const mine = gaveUp;
        busy = true;
        env.answered?.(proposal.id);      // in the bar, not on its card
        try {
            await ask(api.acceptProposal(proposal.id, { sha256: proposal.sha256, page, dataset: host().dataset() }));
        } catch (error) {
            if (!(error && error.code === 'not_pending' && error.data && error.data.status === ENDED.accepted)) {
                busy = false;
                if (preview !== held) { env.changed(); return; }       // a switch took it off the screen already
                if (unanswered(error) && mine === gaveUp) { held.asked = true; say(UNKNOWN_WORDS, 'warning'); return; }
                await discard({ say: ENDED_WORDS[error && error.data && error.data.status] || CLOSED_WORDS });
                return;
            }
        }
        busy = false;
        held.kept = true;
        if (preview === held && onPassedOver()) await host().written();      // on another proposal's entry: this one gets its own first
        if (preview !== held) {          // a switch did not wait, or a step out landed meanwhile: accepted, and nothing to open it on
            const { document } = await load(proposal);
            await notOpened(proposal, document, dataset);
            env.changed();
            return;
        }
        keepPreview(host().putState);
        clear().removeBar();
        await host().keep(position, pruned);
        acceptedNotice(proposal);
        await ask(sendSettled(proposal, PHASE.accepted, subset, dataset));
    }

    /** The server has the acceptance and nothing was opened: the user is told, then the agent, panel by panel. */
    async function notOpened(proposal, document, on, why = 'the view changed meanwhile.') {
        say(`The proposal from ${from(proposal)} was accepted but not opened: ${why}`, 'warning');
        const plan = panelSetToView(document);
        const ids = [...new Set([...panelIdsOf(plan.view), ...(plan.closedPanels || []).map((p) => p.id)])].filter(Boolean);
        const records = Object.fromEntries(ids.map((id) => [id, { panel: id, state: 'error', message: 'Accepted, but the page did not open it.' }]));
        await send(proposal, PHASE.accepted, null, records, on);      // the page's own words, and nothing of what is open
    }

    const nameOf = (path) => datasetWords(path, env.names());

    /**
     * The first half of "Open X and accept": the user's own switch to the proposal's dataset, then the server is asked again. Resolves to
     * `{proposal, into, chosen}`, or null where nothing may be added (said): it did not open, or the proposal ended or another dataset came meanwhile.
     */
    async function openFirst(proposal) {
        const opened = await host().openDataset(proposal.dataset);
        const chosen = host().chosen();
        const now = opened && await env.fresh(proposal.id);
        if (now && onItsDataset(now)) return { proposal: now, into: opened.into, chosen };
        const name = nameOf(proposal.dataset);
        if (!opened) say(`${name} was not opened, so nothing was added.`, 'warning');
        else say(now ? `Another dataset than ${name} is open now, so nothing was added.` : 'This proposal has ended, so only the dataset was opened. Undo returns to the view you had.', 'warning');
        return null;
    }

    /** "Add to this dataset": the server closes the proposal first, then it opens over the dataset on screen. The agent gets no result of it. */
    async function acceptHere(proposal) {
        const on = host().dataset(), chosen = host().chosen(), still = () => host().chosen() === chosen;
        const got = await load(proposal);
        if (!got.document) { say(NOT_READ, 'warning'); return { status: got.problem }; }
        const another = forAnother(got.document, { made: proposal.dataset, open: on, shown: proposal.mode === MODE.add ? null : SessionManager.captureView() });
        try {
            await api.acceptProposal(proposal.id, { sha256: proposal.sha256, page, dataset: on, here: true });
        } catch (error) {
            say(refusedWords(error, 'Not added'), 'warning');
            return { status: (error && error.code) || 'failed' };
        }
        const made = nameOf(proposal.dataset), open = env.openName();
        const failed = (why) => { say(`The proposal from ${from(proposal)} was not opened: ${why}`, 'warning'); return { status: 'cancelled' }; };
        if (host().dataset() !== on || !still()) return failed(host().dataset() !== on ? 'another dataset was opened meanwhile.' : 'the view changed meanwhile.');
        try {
            if (proposal.mode === MODE.add) {
                await host().addPanels(another.document, `from ${from(proposal)}`, { madeFor: made });
                say(anotherWords(another, { made, open }).join(' '));
                return { status: 'here', position: null };
            }
            const done = await host().open(another.document, { still });
            if (done.status !== 'ok') return failed(done.failed ? 'its data could not be loaded. Your view is unchanged.' : 'the view changed meanwhile.');
            await host().keep(done.position, done.pruned);
            say([`Proposal from ${from(proposal)} added.`, ...anotherWords(another, { made, open }), ...done.losses, 'Undo returns to the view you had.'].join(' '));
            return { status: 'here', position: done.position };
        } catch (error) {
            console.error('A proposal did not open over another dataset:', error);
            return failed('opening it failed. If your view changed, Undo returns to it.');
        }
    }

    /** `way` (WAY): the button the user pressed where the proposal is for another dataset than the one on screen; never with `auto`. */
    async function accept(proposal, { auto = false, still, undisturbed, way = null } = {}) {
        if (busy || preview) return { status: 'busy' };
        // one that is being left is still on screen: its end would take this one for it, and the view that comes back would put it away
        if (previewEnding() && auto) return { status: 'busy' };
        if (previewEnding() || (way && !viewSettled())) { say(CHANGING, 'warning'); return { status: 'busy' }; }
        if (way && !auto) {
            busy = true;
            let first = null;
            try {
                if (way === WAY.here) return await acceptHere(proposal);
                first = await openFirst(proposal);
            } catch (error) {
                console.error('A proposal was not accepted:', error);
                say(refusedWords(error, 'Not accepted'), 'warning');
            } finally {
                busy = false;
                if (!first) env.changed();
            }
            return first ? acceptOpen(first.proposal, first) : { status: 'other_dataset' };
        }
        return acceptOpen(proposal, { auto, still, undisturbed });
    }

    /** Accept a proposal of the dataset on screen. `into`: the history entry it joins (app/proposal-host.js `openDataset`); `chosen`: what the user had chosen at the press. */
    async function acceptOpen(proposal, { auto = false, still = () => true, undisturbed = () => true, into = null, chosen = host().chosen() } = {}) {
        if (!onItsDataset(proposal)) return { status: 'other_dataset' };
        busy = true;
        const on = host().dataset(), mine = gaveUp, then = known;
        // nobody pressed for a level: once its agent is stopped, or the page locked, nothing of it comes on screen
        const stopped = () => auto && (mine !== gaveUp || isStopped(then, known, proposal));
        const goes = () => host().chosen() === chosen && !stopped() && undisturbed();
        // a press is an acceptance, whatever becomes of it; unasked, the proposal waits for the user again (the server has it as pending until it is on screen)
        const failed = async (document, why = 'the view changed meanwhile.') => {
            if (!auto) { await notOpened(proposal, document, on, why); return; }
            await send(proposal, PHASE.discarded, null, null, null);
            if (stopped()) { if (mine === gaveUp) say(STOPPED_WORDS); return; }
            say(`The proposal from ${from(proposal)} was not opened: ${why} It waits for you in the Agents panel.`, 'warning');
        };
        try {
            const got = await load(proposal);
            if (!got.document) return { status: got.problem };
            const plan = auto && proposal.mode === MODE.replace ? panelSetToView(got.document) : null;
            // read before the open, as for a preview
            const diff = plan ? await compare(null, plan.view).catch((error) => { console.warn('What a proposal changes could not be listed:', error); return null; }) : null;
            if (!onItsDataset(proposal)) return { status: 'other_dataset' };
            // a name says what a group is: none is given, changed or taken away without a press, nor a color another group has
            if (auto && asksForNames(panelSetToView(got.document).view, SessionManager, { adds: proposal.mode === MODE.add })) return { status: 'names' };
            if (plan && !diff) return { status: 'not_compared' };      // nobody pressed, and nobody could be told what changes: the user decides
            if (auto && api.stopping?.(proposal.grant)) return { status: 'changed' };      // the user pressed a stop meanwhile
            // the server first: nothing on screen is touched until it has said yes
            const before = plan && SessionManager.captureView();
            const filters = plan && filtersOnScreen(before);
            let said = null;
            try {
                said = await api.acceptProposal(proposal.id, { sha256: proposal.sha256, page, dataset: host().dataset(), ...(auto ? { auto: true, names_compared: true } : {}), ...(plan ? { filters } : {}) });
            } catch (error) {
                if (!auto) say(refusedWords(error, 'Not accepted'), 'warning');
                return { status: (error && error.code) || 'failed', why: error && error.data && error.data.why };
            }
            if (!onItsDataset(proposal)) {          // switched while the server answered: accepted, and nothing to open it on
                await failed(got.document);
                return { status: 'other_dataset' };
            }
            if (auto && !still()) {
                await send(proposal, PHASE.discarded, null, null, null);
                return { status: 'changed' };
            }
            if (!goes()) { await failed(got.document); return { status: 'cancelled' }; }
            const adds = proposal.mode === MODE.add;
            let done = null;
            try {
                if (adds && into !== null) await host().join(into);
                done = adds ? await host().addPanels(got.document, `from ${from(proposal)}`) : await host().open(got.document, { into, still: goes, unasked: auto });
            } catch (error) {
                console.error('An accepted proposal did not open:', error);
                await failed(got.document, 'opening it failed. If your view changed, Undo returns to it.');
                return { status: 'cancelled' };
            }
            if (adds) {
                await send(proposal, PHASE.accepted, null, null, on);
                return { status: PHASE.accepted, position: null, told: addedTold(panelSetToView(got.document).view), said: [] };
            }
            if (done.status !== 'ok') {
                await failed(got.document, done.failed ? 'its data could not be loaded. Your view is unchanged.' : undefined);
                return { status: 'cancelled' };
            }
            if (auto) await send(proposal, PHASE.accepted, null, null, on);      // at once: until then the agent hears "pending"
            await host().keep(done.position, done.pruned);
            if (!auto) acceptedNotice(proposal, done.losses);
            sendSettled(proposal, PHASE.accepted, done.subset, on);
            const filtered = (said && said.filters) || [];
            return { status: PHASE.accepted, position: done.position, said: filtered, told: diff ? changeTold(diff, filtered, { view: before }, plan, done.losses) : null };
        } finally {
            busy = false;
            env.changed();
        }
    }

    async function decline(proposal) {
        const refused = api.declineProposal(proposal.id, { dataset: host().dataset() }).then(() => null, (error) => error);      // first: the step back may take long
        if (preview && preview.proposal.id === proposal.id) await discard({ tell: false });
        const error = await refused;
        if (error) say(refusedWords(error, 'Not declined'), 'warning');
        env.changed();
    }

    /** The server's state: a previewed proposal that is no longer pending has ended. */
    async function onState(state) {
        known = state;
        // stopped while it opened: the user does not want to see it any more, not for a moment. One paused before is the user's to look at
        if (opening && !opening.stopped && !preview && (!(state.proposals || []).some((p) => p.id === opening.proposal.id) || isStopped(opening.then, state, opening.proposal))) {
            opening.stopped = true;
            giveUp();
            say(STOPPED_WORDS);
        }
        if (!preview || busy) return;
        left();
        if (!preview) return;
        const { proposal } = preview;
        if ((state.proposals || []).some((p) => p.id === proposal.id)) return;
        let status = null;
        try { status = (await api.proposal(proposal.id)).status; } catch { /* gone from the store */ }
        if (!preview || preview.proposal.id !== proposal.id || status === 'pending') return;
        if (preview.asked && status === ENDED.accepted) { await keep(); return; }      // by the Keep whose answer never came
        await giveWay.unasked({ say: ENDED_WORDS[status] || CLOSED_WORDS, tell: false });
    }

    const stopDataset = DatasetState.subscribe ? DatasetState.subscribe(() => left()) : null;

    active = {
        load,
        preview: tracked(startPreview),
        keep: tracked(keep),
        discard: tracked(discard), giveWay,
        accept,
        compare,
        decline,
        onState,
        /** The proposal being previewed, or still being taken back, or null. */
        previewing: () => (preview ? preview.proposal.id : leaving),
        /** Whether a step is under way: the view on screen may be neither the old one nor the new one. */
        opening: () => busy,
        /** A preview on screen is discarded: without its view before, what it shows would stand there as the user's. */
        stop: async () => { if (stopDataset) stopDataset(); await discard({ tell: false }); active = null; },
    };
    return active;
}

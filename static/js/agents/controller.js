/**
 * The Agents interface, wired: the button, the panel, the polling, the owner proof, and what the user's decisions do. One instance per
 * page, made by `startAgents` (boot.js). Nothing here decides anything for the user: every route it calls is the user's own decision
 * (Allow, Deny, Pause, Revoke, Draw, Decline), and the agent's words are only ever passed on as text.
 */
import { datasetWords } from './dataset-name.js';
import { buttonState } from './button-state.js';
import { createPoller } from './polling.js';
import { createPanel } from './panel.js';
import { askAllow } from './allow-dialog.js';
import { createStopNotice, whatStops } from './stop-line.js';
import { openUnlockDialog, EXPIRED_NOTE } from './unlock-dialog.js';
import { agentHook, setAgentHook } from './hooks.js';
import { createLevelHolder } from './levels-hold.js';
import { createAutoApply } from './proposal-auto.js';
import { proposalWaits, drawingWaits } from './why-waits.js';
import { createIdleGate } from './draw-gate.js';
import { createViewWatch } from './view-watch.js';
import { loadsInFlight } from '../utils/load-scope.js';
import { isLoopbackHost } from './connect-prompt.js';
import { askInCard } from '../ui/card-dialog.js';
import { createViewUploader, newPageId } from './view-upload.js';
import { createDormantCounter } from './dormant.js';
import { h } from './dom.js';
import { closeQuestions, openDialog } from './modal.js';
import { CANNOT_GO_ON, cannotStartParts } from './cannot-start.js';
import { createPageLife } from './page-life.js';
import { createPasting } from './pasting.js';
import { createTold } from './told.js';
import { createEnded } from './ended.js';
import { messageCount } from './panel-requests.js';
import { STATE_MOVED, REQUEST_GONE, ASKS_OTHERWISE } from './connect-words.js';
import { chooseToKeepOut, allowWithDatasets, chooseForAgent } from './choose-datasets.js';
import { imagesOfNew } from './panel-levels.js';
import { endChoosing } from '../utils/dataset-choosing.js';
import { isOfOpen, stillHeld } from './open-dataset.js';
import { createGuides } from './guide-run.js';
import { guideCard } from './guide-card.js';
import { enums } from './contract.js';
import { noAnswer } from './api.js';
import { named } from './enum-names.js';
import { createLock } from './lock.js';

const PHASE = named(enums.proposalPhases);

/**
 * Proposals need the running page (its session, its panels), so they are passed in (`env.proposalPage`, boot.js) and this module imports
 * without one. A controller that was not handed them cannot show or apply a proposal, and says so: an error on the console, and a card in
 * place of each proposal.
 */
const NO_PROPOSALS = {
    proposalHost: () => null,
    acceptProposal: async () => ({ status: 'unavailable' }),
    compareViews: async () => null,
    proposalCard: (proposal) => h('div', { class: 'agents-card', data: { proposal: proposal.id } }, h('p', { class: 'small text-danger mb-0', attrs: { role: 'alert' },
        text: 'An agent proposed a change, but this page cannot show it: a part of AnnZarro did not load. Reload the page.' })),
    createProposals: () => ({ previewing: () => null, onState() {}, discard: async () => {} }),
    createWaitingNotice: () => ({ onState() {}, paint() {}, panelTurned() {}, clear() {} }),
};

/** What the panel says of a decision that does not stand as the user made it. */
function notDone(error) {
    if (error.code === 'state_moved') return STATE_MOVED;
    if (noAnswer(error)) return `AnnZarro did not answer, so this choice may or may not have arrived. What is shown here once AnnZarro answers again is what counts.${error.stop ? whatStops([error.stop.kind], error.stop.own) : ''}`;
    if (error.data && error.data.next) return error.data.next;
    if (error.status === 409 || error.status === 404) return 'This was no longer possible, so nothing was done.';
    return error.status === 503 ? 'This was not kept. Try again.' : 'That did not work. Try again.';
}

/**
 * @param {object} env
 * @param {object} env.api
 * @param {object} env.button - mountAgentsButton's result
 * @param {object|null} env.ownerStore - null when login is on and no owner token is used
 * @param {object|null} [env.visitorStore] - of a visitor's secret; null where visitors may have no agents
 * @param {boolean} [env.unlockOff] - no command gives an unlock key here
 * @param {() => {path: string, label: string}[]} env.openDatasets
 * @param {(fn: () => void) => void} [env.onDataset] - calls `fn` when what the page has open changes
 * @param {{hostname: string}} [env.location]
 * @param {() => number} [env.now]
 * @param {string} env.instance
 * @param {object} [env.identity] - which page this is (page-identity.js); without it the page has only the id of its load
 * @param {{request: object, agent: object}} [env.told] - what the user dismissed (told.js)
 * @param {boolean} [env.desktop] - the desktop app's page: it has no lock and no unlock dialog (the app holds the owner token)
 * @param {(state: object) => void} [env.reportLane] - the desktop app is told when a drawing window is wanted
 */
export function createController(env) {
    const { api, button, ownerStore, visitorStore = null, unlockOff = false, instance } = env;
    const loc = env.location || globalThis.location;
    const now = env.now || Date.now;
    const later = env.later || ((fn, ms) => globalThis.setTimeout(fn, ms));
    const OFFER_MS = 1000;       // chosen
    let latest = null;
    let mode = 'init';
    let shown = 0;             // how many answers were shown
    let visit = 0;             // how often the page was locked
    let user = 0;              // how often what was shown of a user was forgotten: a question asked before is not answered after
    const watch = () => { const at = user; return () => at === user; };
    let stopStage = null;
    const stopSaid = createStopNotice({ notify: (...said) => env.notify?.(...said), isOpen: () => panelOpen });
    let opening = false;       // the user unlocked to reach Agents: the panel opens with the first state
    const countDormant = createDormantCounter({ me: () => api.me(), openDataset: () => env.openDatasets()[0] });
    const pageId = env.identity ? env.identity.load : newPageId();       // one per page load: the uploads and a proposal's accept and result carry it
    const ownPage = () => (env.identity ? env.identity.id() : null);       // the page an agent belongs to: the same after a reload
    const told = env.told || { request: createTold(null, instance), agent: createTold(null, instance) };
    const ended = createEnded(told.request);
    let dismissed = 0;
    const showButton = () => button.show(buttonState(latest, now(), auto.acting(), messageCount(latest, told), holder.strongest()));
    const uploader = createViewUploader({
        send: (body) => api.putView(body), readDormant: countDormant, now, isLocked: () => mode === 'locked', page: pageId,
        // what the page has applied, and only while a dataset is open and restored and no card waits for an Open (M2-CONTRACT 3h item 2)
        readView: async () => (env.readView ? env.readView() : null),
        readDrawn: () => (env.readDrawn ? env.readDrawn() : {}),
        readDataset: () => { const d = env.openDatasets()[0]; return d && (!env.ready || env.ready()) ? d.path : null; },
        cardShowing: () => (env.cardShowing ? env.cardShowing() : false),
        // a page that is still opening its dataset would else wait for the next question, up to 20 s: its agent asks for the view before that
        soon: () => { if (!offering) offering = later(() => { offering = null; if (latest && mode === 'ready') uploader.onState(latest); }, OFFER_MS); },
    });
    let offering = null;

    if (!env.proposalPage) console.error('Agents: the proposal modules were not handed to the controller (env.proposalPage, boot.js); proposals cannot be shown or applied.');
    const { createProposals, proposalCard, createWaitingNotice, proposalHost, acceptProposal, compareViews } = env.proposalPage || NO_PROPOSALS;
    const openDataset = () => { const host = proposalHost(); const d = env.openDatasets()[0]; return d && host ? host.dataset() : null; };
    const openName = () => {
        const name = (latest && latest.open_name) || (env.openDatasets()[0] || {}).label || '';
        return datasetWords(name, { ...(latest && latest.dataset_names), [name]: name });
    };
    const proposals = createProposals({
        api, page: pageId, host: proposalHost, closePanel: () => panel.close(), names: () => (latest && latest.dataset_names) || {}, openName, fresh: (id) => freshRow('proposals', id),
        answered: (id) => panel.answered(id),
        changed: () => { if (latest) panel.refresh(latest); poller.kick(); },
    });
    const win = globalThis.window || new EventTarget();      // Node tests have no window
    const guides = createGuides({
        api, page: pageId, dataset: openDataset, switchTo: (path) => proposalHost().openDataset(path), closePanel: () => panel.close(),
        declined: async () => { await poller.kick(); panel.focusAfter({ name: 'waiting', at: 0, id: null }); },
        changed: () => { if (latest) panel.refresh(latest); poller.kick(); },
        say: (text) => { const host = proposalHost(); if (host) host.notify('Guide', text, 'info'); },
    });
    win.addEventListener('pagehide', guides.leave);
    const holder = createLevelHolder({ api, page: pageId, ask, target: win });
    const onScreen = createViewWatch({ target: win, view: () => { const host = proposalHost(); return host ? host.seen() : { view: '', position: 0, still: false }; } });
    const auto = createAutoApply({
        api, page: pageId, holder: { holds: holder.holds, choose: (grant, level) => ask((a) => a.level(grant, level, pageId)) },
        gate: createIdleGate({ target: win, loads: loadsInFlight }), watch: onScreen, state: () => latest, host: proposalHost,
        accept: async (proposal, options) => {
            let result = null;
            panel.applied(proposal.id);      // before the answer: the card may go sooner
            try { result = await acceptProposal(proposal, options); } finally { if (!result || result.status !== PHASE.accepted) panel.applied(proposal.id, false); }
            return result;
        },
        compare: compareViews, now,
        visible: () => document.visibilityState === 'visible',
        // a preview bar, a dialog or a question in a card: the user is being asked something, so nothing changes under it; nor under a guide, nor from the press on Lock
        guiding: () => !!guides.running(),
        blocked: () => lock.waits() || !!guides.running() || !!document.querySelector('.modal.show, .session-card-ask, #agents-preview-bar, .az-popover .az-filter-builder')      // the last: a table's open filter
            || (panelOpen && (latest.grants || []).some((g) => g.status === 'pending')) || (latest.renders || []).some((r) => r.consent_needed),
        changed: () => { if (latest) showButton(); notices.paint(); poller.kick(); },
        noted: () => { if (latest) panel.refresh(latest); },
    });
    const cards = new Map();
    const came = new Map();      // proposal id -> the view it came to (`onScreen.look`), where its dataset was open then
    setAgentHook('proposalArrived', (proposal, waited) => {
        if (isOfOpen(proposal, openDataset())) came.set(proposal.id, onScreen.look());
        auto.arrived(proposal, waited);
    });
    /** What the card of an agent's request is judged by (why-waits.js). */
    const allows = (request) => ({ grant: ((latest && latest.grants) || []).find((g) => g.id === request.grant), paused: !!latest && !!latest.paused, accounts: !!latest && latest.login !== false, pageId });
    const cardEnv = {
        waits: (proposal, found) => proposalWaits(proposal, { ...allows(proposal), came: auto.why(proposal.id), unanswered: !!api.unanswered?.(proposal.grant), ...found }), showAgent: (grant) => panel.showAgent(grant),
        api, proposals, openDataset, cache: cards, moved: (id) => came.has(id) && onScreen.differs(came.get(id)), keptWhere: () => { const host = proposalHost(); return host ? host.keptWhere() : undefined; },
        get names() { return latest && latest.dataset_names; },
        get key() { return `${openDataset()}|${onScreen.count()}`; },
    };
    const kept = async (call) => { await ask(call); await poller.kick(); };
    const notices = createWaitingNotice({
        host: proposalHost, openDataset, told, trying: auto.trying, panelOpen: () => panelOpen, show: (item) => panel.review(item.id, item.kind),
        later: (body) => kept((a) => a.later(body)), endLater: () => kept((a) => a.endLater()), now, setTimer: later, target: win,
    });
    let stopStep = null;
    let paintedKey = null;

    let panelOpen = false;
    const poller = createPoller({
        context: () => ({ panelOpen, previewing: !!proposals.previewing() || !!guides.running() }),
        // the view changes without the state changing (and a dataset may open after the first answer): every poll, answered or not, offers it
        read: async (etag) => {
            const at = shown;
            const answer = await api.state(latest ? etag : null, pageId);      // a page that shows nothing needs the whole answer
            if (at !== shown) return { status: 'old' };
            if (answer.status === 'unchanged' && latest) { uploader.onState(latest); panel.looked(); showButton(); }      // an agent goes quiet without a change
            return answer;
        },
        onState: (s) => { const fault = apply(s); if (fault) throw fault.error; },      // the poller asks for the whole state again; a press that was answered goes on (ask)
        onLocked: (sent) => refusedHere(sent),
        onOff: (unreadable) => gotOff(unreadable),
        now,
    });

    /**
     * Send one decision and show the answer: the agent, or all of them, as the server has them now (a refusal says so too). Answers may come
     * in any order, so one is shown only if no other was shown since its request went out: nothing older ever replaces what is shown.
     */
    async function ask(call) {
        const at = shown;
        const show = (told) => {
            if (at !== shown || !latest || !told) return;
            const { dataset_names: said, ...answer } = told;         // the rows and the names of their datasets are shown at once
            const rows = answer.grants || [answer.grant || answer];
            const now = (g) => { const row = rows.find((r) => r.id === g.id); return row ? stillHeld(row, g) : g; };
            const grants = latest.grants.map(now);
            if (told.grants || grants.some((g, i) => g !== latest.grants[i])) apply({ ...latest, grants, dataset_names: { ...latest.dataset_names, ...said }, ...(told.grants ? { paused: told.paused, version: told.version } : {}) });
        };
        try {
            const answer = await call(api);
            show(answer);
            return answer;
        } catch (error) {
            if (error.code === 'locked') {
                if (at === shown) refusedHere(error.sent);
                if (mode !== 'locked') error.code = null;      // the page goes on, and this choice did not count: the user is told
            }
            show(error.data);
            throw error;
        }
    }

    /** Ask for the state and wait for it, also where a question is out already: its answer can be older than this call. */
    async function look() {
        await poller.kick();
        await poller.settled();
    }

    /** The row `id` of `state[key]` as the server says it now, held against the dataset open now; null where it is gone or the page was locked. */
    async function freshRow(key, id) {
        await look();
        return (mode === 'ready' && latest && (latest[key] || []).find((row) => row.id === id)) || null;
    }

    async function act(about, call) {
        const place = panel.placeOf(about);
        const unlocked = visit;
        panel.say(null);
        try { await ask(call); } catch (error) {
            if (error.code !== 'locked' && unlocked === visit) panel.say(place, notDone(error));
        }
        if (unlocked !== visit) return;            // locked meanwhile: the page shows nothing of it
        await poller.kick();
        panel.focusAfter(place);
    }

    const panel = createPanel({
        api, instance: () => instance, dataset: () => { const d = env.openDatasets()[0]; return d ? d.label : ''; },
        act,
        askAllowFor: async (grant) => {
            if (document.querySelector('.agents-dialog')) return;      // one question at a time
            const place = panel.placeOf(grant.id);
            const still = watch();
            await allowWithDatasets(env.openDatasets(), {
                still,
                // the request itself, as the server has it now: what the question shows is what Allow is given for
                again: async () => {
                    await look();
                    if (!still() || !latest) return null;
                    const held = latest.grants.find((g) => g.id === grant.id && g.status === 'pending');
                    if (!held) { panel.say(place, REQUEST_GONE); panel.focusAfter(place); return null; }
                    const other = ['name', 'way', 'last_address'].some((k) => held[k] !== grant[k]);
                    grant = held;
                    return other ? { note: ASKS_OTHERWISE } : {};
                },
                ask: (kept) => askAllow({ grant, policy: (latest && latest.policy) || {}, grants: (latest && latest.grants) || [], look: () => api.everyFound(), ...kept }),
                send: async (answer) => {
                    let refused = null;
                    panel.answered(grant.id);       // in the dialog, not on its card
                    await act(grant.id, async (a) => {
                        try { return await a.allow(grant.id, { ...answer, version: grant.version, page: grant.way === undefined ? null : ownPage() }); } catch (error) {
                            if (!(error.data && error.data.refused)) throw error;
                            refused = error.data.refused;      // asked again in the dialog
                            return null;
                        }
                    });
                    return refused;
                },
            });
        },
        chooseFor: async (grant) => {
            const place = panel.placeOf(grant.id);
            const still = watch();
            let { version } = grant;
            const imagesOf = (row) => imagesOfNew(row, { policy: (latest && latest.policy) || {} });
            await chooseForAgent(grant, {
                images: imagesOf(grant), names: latest && latest.dataset_names,
                add: async (paths) => {
                    panel.say(null);
                    try { await ask((a) => a.addDatasets(grant.id, paths, version)); return null; } catch (error) {
                        if (error.code === 'locked') return null;
                        if (error.data && error.data.refused) return { refused: error.data.refused };
                        // the next press is made on what the user has been told: the version and the words of one row
                        if (!still()) return null;
                        let now = error.code === 'state_moved' && latest && latest.grants.find((g) => g.id === grant.id);
                        if (now && now.version !== error.data?.grant?.version) now = await Promise.race([freshRow('grants', grant.id), new Promise((none) => later(none, FRESH_MS))]);      // another state was shown while the answer was out
                        if (!still()) return null;
                        if (now) version = now.version;
                        return { ...(now ? { images: imagesOf(now) } : {}), message: error.code === 'too_many_datasets' ? 'Nothing was added: that is more than one agent may have.' : notDone(error) };
                    }
                },
            });
            await poller.kick();
            panel.focusAfter(place);
        },
        keepOut: async (grant) => {
            const place = panel.placeOf(grant.id);
            const still = watch();
            panel.say(null);
            try {
                const { out, dataset_names: names } = await api.everyLists(grant.id);
                if (!still()) return;
                await chooseToKeepOut(grant, { out, names,
                    keep: async (paths) => {
                        try { await ask((a) => a.keepOut(grant.id, paths, grant.version)); return null; } catch (error) {
                            if (error.code === 'locked') return null;
                            if (error.data && error.data.refused) return { refused: error.data.refused };
                            return { message: error.code === 'too_many_kept_out' ? 'Nothing was kept out: that is more than AnnZarro can keep out for one agent.' : notDone(error) };
                        }
                    } });
            } catch (error) { if (still()) panel.say(place, notDone(error)); return; }
            await poller.kick();
            panel.focusAfter(place);
        },
        everyLists: (grant) => api.everyLists(grant.id),
        everyFound: () => api.everyFound(),
        told, ended, toldKey: () => dismissed,
        repaint: (about) => {
            const place = panel.placeOf(about);
            dismissed += 1;
            if (latest) panel.refresh(latest);
            showButton();
            panel.focusAfter(place);
        },
        usePage: (grant) => act(grant.id, (a) => a.usePage(grant.id, ownPage(), grant.version)),
        paste: createPasting({ found: () => api.everyFound(), state: () => latest, datasets: () => env.openDatasets(), page: () => ownPage(), ask, look, notDone, shown: (id) => panel.showRequest(id), watch }),
        draw: (render) => act(render.id, (a) => a.consent(render.id)),
        decline: (render) => act(render.id, (a) => a.decline(render.id)),
        pageId,
        freshDrawn: (id) => freshRow('drawn', id), openName,
        openPath: () => { const d = env.openDatasets()[0]; return d ? d.path : null; },
        chooseLevel: (grant, level, images = false) => act(grant.id, (a) => a.level(grant.id, level, pageId, { version: grant.version, images, ...(enums.levels.indexOf(level) < enums.levels.indexOf(grant.level) ? { less: true } : {}) })),
        // two decisions of one press: the images follow, and the level the page holds is chosen again with the images in it, on the state the first one made
        followAndDraw: (grant, send) => act(grant.id, async (a) => {
            const answer = await send(a);
            return a.level(grant.id, grant.level, pageId, { version: (answer.grant || answer).version, images: true });
        }),
        addDataset: (grant, dataset) => act(grant.id, (a) => a.addDataset(grant.id, dataset, grant.version)),
        cancel: (render) => act(render.id, (a) => a.cancelRender(render.id)),
        proposalCard: (proposal) => proposalCard(proposal, cardEnv),
        // with what the sentence of each card depends on, so that it goes when the reason does
        proposalsKey: () => `${cardEnv.key}|${proposals.previewing()}|${!!proposals.opening?.()}|${JSON.stringify(((latest && latest.proposals) || []).map((p) => cardEnv.waits(p, { names: false, said: false })))}`,
        waits: (render) => drawingWaits(render, { ...allows(render), images: ((latest && latest.policy) || {}).images }), showAgent: (grant) => panel.showAgent(grant),
        guideCard: (guide) => guideCard(guide, { guides, openDataset, names: latest && latest.dataset_names }),
        guidesKey: () => `${openDataset()}|${guides.running()}`,
        revokeAll: async () => {
            const host = document.querySelector('.agents-foot');
            if (!await askInCard(host, 'Revoke every agent? They are disconnected at once.', 'Revoke all', 'danger', true)) return;
            panel.stopped('all');
            await act('all', (a) => a.revokeAll());
        },
        lock: () => lock.press(), stopUnanswered: stopSaid, stopTurned: () => { if (latest) panel.refresh(latest); },
        unlock: () => openUnlock(),
        canUnlock: () => mayUnlock,
        onChanged: () => poller.kick(),
        onOpen: (open) => { panelOpen = open; button.setExpanded(open); notices.panelTurned(open); stopSaid(); if (open) { poller.kick(); poller.settled().then(() => panel.opened()); } },
    });

    /** @returns {?{error: Error}} what of the panel could not be drawn */
    function apply(state) {
        if (mode === 'locked' || lock.waits()) return null;
        if (mode === 'off' && tellOn && (state.grants || []).length) say(state.paused ? ON_AGAIN_PAUSED : ON_AGAIN);
        if (latest && !latest.visitor !== !state.visitor) { forget(); latest = null; }      // a visitor unlocked the page, here or in another tab: another user's agents
        ended.note(latest, state);
        latest = state;
        shown += 1;
        holder.shown(state.grants || []);
        mode = 'ready';
        if (!stopStage) startStage(); else if (stopStage.wake) stopStage.wake();
        showButton();
        if (opening) { opening = false; later(() => { if (mode === 'ready' && !panel.isOpen()) panel.open(); }, 0); }
        if (env.reportLane) env.reportLane(state);
        uploader.onState(state);
        const fault = panel.refresh(state);
        proposals.onState(state);
        notices.onState(state);
        guides.onState(state);
        if (!stopStep && proposalHost()) stopStep = proposalHost().onStep(repaintCards);
        return fault;
    }

    // Another history entry or dataset: what a card compares is another view. The history also reports on every press (it writes the pending
    // change first), so a repaint then would replace the button under the pointer and the click would be lost.
    function repaintCards() {
        const { key } = cardEnv;
        if (!latest || key === paintedKey) return;
        paintedKey = key;
        panel.refresh(latest);
    }

    function startStage() {
        const stage = agentHook('stage');
        if (stage && !stopStage) stopStage = stage({ state: () => latest, api, load: pageId, turned: () => { if (mode === 'ready' && !lock.waits()) poller.kick(); }, owner: ownerStore ? ownerStore.get() : null, visitor: visitorStore ? visitorStore.get() : null }) || null;
    }
    function endStage() { if (stopStage) { stopStage(); stopStage = null; } }

    const RELOOK_MS = 2000;      // chosen: the app's handshake takes less
    const FRESH_MS = 5000;       // chosen: a refused press waits that long for the state the next one is made on; without it that one is refused as well, and asks anew

    const held = () => ({ owner: ownerStore ? ownerStore.get() : null, visitor: visitorStore ? visitorStore.get() : null });

    /**
     * The server does not know the proof of a request any more: that one is forgotten, the owner's before the visitor's. Another one may have been
     * stored since the request went out (another tab unlocked): it stays, and the page goes on with it.
     */
    function refusedHere(sent = held()) {
        const { owner, visitor } = held();
        if (sent.owner && owner === sent.owner) ownerStore.clear();
        if (!sent.owner && sent.visitor && visitor === sent.visitor) visitorStore.clear();
        const newer = (owner && owner !== sent.owner) || (!sent.owner && visitor && visitor !== sent.visitor);
        if (newer) goOnWithNewer(); else gotLocked();
    }

    /** What was shown was asked for with another proof: the state is asked for as on a new page. */
    function goOnWithNewer() {
        forget();
        mode = 'init';
        latest = null;
        shown += 1;
        poller.kick();
    }

    /** Not waited for, and the agent is not told: the page may not say so any more. It gives way to a view the user opens. */
    const leavePreview = () => { (proposals.giveWay ? proposals.giveWay.unasked : proposals.discard)({ tell: false }); };

    /** Nothing of the user whose agents were shown stays. A preview cannot be accepted any more: the view from before it comes back (M3 contract 6.3). */
    function forget() {
        ended.clear();
        panel.forget();
        guides.stop();
        leavePreview();
        notices.clear();
        cards.clear();
        holder.clear();
        endStage();
        user += 1;
        closeQuestions();
        endChoosing();
    }

    function gotLocked() {
        const ends = latest && latest.owner && Date.parse(latest.owner.expires);
        if (ends && now() >= ends - 60000) lockNote = EXPIRED_NOTE;       // a minute's slack for the two clocks
        forget();
        mode = 'locked';
        opening = false;
        latest = null;
        shown += 1;                // an answer to what was asked before is not shown any more
        visit += 1;
        panel.close();
        if (env.desktop) {
            // the app adds the header and replaces a token that ended: nothing for the user to do, so nothing is shown meanwhile
            button.hide();
            later(() => { mode = 'init'; poller.kick(); }, RELOOK_MS);
            return;
        }
        // the lock icon shows only on a loopback page; elsewhere nothing is shown at all (amendment 4), unless visitors may have agents
        if (visitorStore || isLoopbackHost(loc.hostname)) button.lock(); else button.hide();
    }

    const TURNED_OFF = 'An administrator has turned agents off here.';
    const ON_AGAIN = 'Agents are on again here.';
    const ON_AGAIN_PAUSED = `${ON_AGAIN} Yours are paused: open Agents and press Resume all agents to go on.`;
    let said = null;
    /** That they are off stays until the user closes it, who may be away now. That they are on again goes by itself: it lies over the button it names. */
    const say = (text) => {
        const before = said && document.getElementById(said);
        if (before) before.remove();
        said = env.notify ? env.notify('Agents', text, 'info', text === TURNED_OFF ? 0 : undefined) : null;
    };
    let tellOn = false;
    let broken = null;                 // what the server said of a file of the agents that it cannot read

    /** Agents went off on the server while this page was open: nothing of them stays in it. Said once, and only to a user who had something of it. */
    function gotOff(unreadable = null) {
        broken = unreadable;
        const to = unreadable ? 'unreadable' : 'off';
        if (mode === to) return;
        const had = panelOpen || !!(latest && (latest.grants || []).length);
        forget();
        mode = to;
        opening = false;
        latest = null;
        shown += 1;
        visit += 1;
        panel.close();
        tellOn = had && !unreadable;
        if (unreadable) { button.cannotStart('Agents: a file cannot be read'); return; }
        button.hide();
        if (had) say(TURNED_OFF);
    }

    let lockNote = null;
    const lock = createLock({ api, ownerStore, visit: () => visit,
        // an answer that is on its way changes nothing any more
        begun() { poller.stop(); lockNote = null; shown += 1; panel.locking(true); leavePreview(); },
        locked(note) { lockNote = note; poller.stop(); gotLocked(); },      // a question that was out may have gone on with a newer key meanwhile
        late(note, so) { if (lockNote === note) lockNote = so; }, done: () => panel.locking(false) });

    // Lock in another tab of this browser clears the shared token: this tab goes to the locked state at once, unless that tab was unlocked again since
    if (ownerStore) ownerStore.watch(() => {
        poller.stop();
        lockNote = null;
        if (ownerStore.get()) goOnWithNewer(); else gotLocked();
    });

    /** @param {() => boolean} [accepted] - told that the server took the key; false where the user cancelled meanwhile: the token is dropped, nothing else was done */
    async function unlock(key, accepted = () => true) {
        const result = await api.exchangeKey(key);
        if (!result || typeof result.token !== 'string') throw new Error('no token');
        if (!accepted()) return false;
        ownerStore.set(result.token);
        ownerStore.dropOthers();
        await proven();
        return true;
    }

    /** The page has a proof again: it asks for the state. */
    function proven() {
        lockNote = null;
        mode = 'init';
        button.show({ state: 'idle', label: 'Agents: unlocked, waiting for AnnZarro', badge: null, dot: 'none', ring: null, announce: 'Agents: unlocked' });
        return poller.kick();
    }

    /** The unlock dialog's: the user clicked to reach Agents, so the panel follows. A key from the address opens nothing. */
    async function unlockAndOpen(key, accepted) {
        await unlock(key, () => accepted() && (opening = true));
    }

    /** Go on as a visitor: with the secret this browser has, and with a new one where it has none or that one ended. */
    async function goOn(wanted) {
        if (visitorStore.get()) {
            opening = true;
            await proven();
            if (mode !== 'locked') return;
        }
        const secret = await api.makeVisitor();
        if (!wanted()) return;
        visitorStore.set(secret);
        visitorStore.dropOthers();
        opening = true;
        await proven();
    }

    /** An unlock key is not sent where the connection is open to everyone on the way (L2). */
    const mayUnlock = !unlockOff && (loc.protocol !== 'http:' || isLoopbackHost(loc.hostname));

    function openUnlock() {
        if (!ownerStore || document.querySelector('.agents-dialog')) return;
        openUnlockDialog(unlockAndOpen, lockNote, { visitors: !!visitorStore, mayUnlock, unlockOff, goOn: visitorStore && mode === 'locked' ? goOn : null });
    }

    button.onOpen(() => {
        if (mode === 'unreadable') { openDialog({ title: CANNOT_GO_ON, body: cannotStartParts(broken, { running: true }), footer: [] }).show(); return; }
        if (mode === 'locked' || button.isLocked()) { openUnlock(); return; }
        if (mode === 'init') { opening = true; poller.kick(); return; }      // unlocked, and the first state is still on its way
        if (panel.isOpen()) panel.close(); else panel.open();
    });

    // a locked page has no proof to speak with, and is no open page
    const life = env.identity && createPageLife({ identity: env.identity, bye: (...a) => api.bye(...a), ask: () => { poller.kick(); return poller.settled(); }, known: () => mode === 'ready', win, doc: document });

    // what the rows say of the open dataset holds for the one they were asked about: another one is asked about at once
    let openThen = openDataset();
    if (env.onDataset) env.onDataset(() => {
        if (openDataset() === openThen) return;
        openThen = openDataset();
        uploader.forget();
        if (mode !== 'locked') poller.kick();
    });

    return {
        /** This tab took a new page id: it is another page now, and leaves the one it was (page-identity.js). */
        moved: (old) => { if (life) life.left(old); },
        start: () => poller.kick(),
        unlock,
        mode: () => mode,
        /** File ▸ Agents… of the app's menu. False before the interface is ready. */
        openPanel: () => { if (mode !== 'ready') return false; panel.open(); return true; },
        panel,
        poller,
    };
}

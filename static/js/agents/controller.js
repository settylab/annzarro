/**
 * The Agents interface, wired: the button, the panel, the polling, the owner proof, and what the user's decisions do. One instance per
 * page, made by `startAgents` (boot.js). Nothing here decides anything for the user: every route it calls is the user's own decision
 * (Allow, Deny, Pause, Revoke, Draw, Decline), and the agent's words are only ever passed on as text.
 */
import { buttonState } from './button-state.js';
import { createPoller } from './polling.js';
import { createPanel } from './panel.js';
import { askAllow } from './allow-dialog.js';
import { openUnlockDialog, EXPIRED_NOTE } from './unlock-dialog.js';
import { dialogNote } from '../ui/card-dialog.js';
import { agentHook, setAgentHook } from './hooks.js';
import { createLevelHolder } from './levels-hold.js';
import { createAutoApply } from './proposal-auto.js';
import { createIdleGate } from './draw-gate.js';
import { loadsInFlight } from '../utils/load-scope.js';
import { isLoopbackHost } from './connect-prompt.js';
import { askInCard } from '../ui/card-dialog.js';
import { createViewUploader, newPageId } from './view-upload.js';
import { createProposals, acceptProposal } from './proposal-apply.js';
import { proposalCard } from './proposal-card.js';
import { createProposalNotices } from './proposal-notice.js';
import { proposalHost } from '../app/proposal-host.js';
import { createDormantCounter } from './dormant.js';


/**
 * @param {object} env
 * @param {object} env.api
 * @param {object} env.button - mountAgentsButton's result
 * @param {object|null} env.ownerStore - null when login is on and no owner token is used
 * @param {() => {path: string, label: string}[]} env.openDatasets
 * @param {{hostname: string}} [env.location]
 * @param {() => number} [env.now]
 * @param {string} env.instance
 * @param {boolean} [env.desktop] - the desktop app's page: it has no lock and no unlock dialog (the app holds the owner token)
 * @param {(state: object) => void} [env.reportLane] - the desktop app is told when a drawing window is wanted
 */
export function createController(env) {
    const { api, button, ownerStore, instance } = env;
    const loc = env.location || globalThis.location;
    const now = env.now || Date.now;
    let latest = null;
    let mode = 'init';
    let stopStage = null;
    const countDormant = createDormantCounter({ me: () => api.me(), openDataset: () => env.openDatasets()[0] });
    const pageId = newPageId();       // one per page load: the uploads and a proposal's accept and result carry it
    const uploader = createViewUploader({
        send: (body) => api.putView(body), readDormant: countDormant, now, isLocked: () => mode === 'locked', page: pageId,
        // what the page has applied, and only while a dataset is open and restored and no card waits for an Open (M2-CONTRACT 3h item 2)
        readView: async () => (env.readView ? env.readView() : null),
        readDataset: () => { const d = env.openDatasets()[0]; return d && (!env.ready || env.ready()) ? d.path : null; },
        cardShowing: () => (env.cardShowing ? env.cardShowing() : false),
    });

    const openDataset = () => { const host = proposalHost(); const d = env.openDatasets()[0]; return d && host ? host.dataset() : null; };
    const proposals = createProposals({
        api, page: pageId, host: proposalHost, closePanel: () => panel.close(),
        changed: () => {
            if (proposals.previewing()) notices.withdraw(proposals.previewing());
            if (latest) panel.refresh(latest);
            poller.kick();
        },
    });
    const holder = createLevelHolder({ api, page: pageId });
    const auto = createAutoApply({
        api, page: pageId, holder, gate: createIdleGate({ target: window, loads: loadsInFlight }), state: () => latest, host: proposalHost,
        accept: acceptProposal, now,
        visible: () => document.visibilityState === 'visible',
        // a preview bar, a dialog or a question in a card: the user is being asked something, so nothing changes under it
        blocked: () => !!document.querySelector('.modal.show, .session-card-ask, #agents-preview-bar')
            || (panelOpen && (latest.grants || []).some((g) => g.status === 'pending')) || (latest.renders || []).some((r) => r.consent_needed),
        changed: () => { if (latest) button.show(buttonState(latest, now(), auto.acting())); poller.kick(); },
    });
    setAgentHook('proposalArrived', (proposal) => auto.arrived(proposal));
    const cards = new Map();
    const cardEnv = {
        api, proposals, openDataset, cache: cards, keptWhere: () => { const host = proposalHost(); return host ? host.keptWhere() : undefined; },
        get key() { const host = proposalHost(); return `${openDataset()}|${host ? host.position() : 0}`; },
    };
    const notices = createProposalNotices({ host: proposalHost, openDataset, review: (proposal) => panel.review(proposal.id) });
    let stopStep = null;
    let paintedKey = null;

    let panelOpen = false;
    const poller = createPoller({
        context: () => ({ panelOpen, previewing: !!proposals.previewing() }),
        // the view changes without the state changing (and a dataset may open after the first answer): every poll, answered or not, offers it
        read: async (etag) => {
            const answer = await api.state(etag);
            if (answer.status === 'unchanged' && latest) uploader.onState(latest);
            return answer;
        },
        onState: (s) => apply(s),
        onLocked: () => gotLocked(),
        now,
    });

    async function act(grant, call, card) {
        try { await call(api); } catch (error) {
            if (card) dialogNote(card, error && error.code === 'locked' ? 'This page is locked.' : 'That did not work. Try again.');
            if (error && error.code === 'locked') { gotLocked(); return; }
        }
        await poller.kick();
    }

    const panel = createPanel({
        api, instance: () => instance, dataset: () => { const d = env.openDatasets()[0]; return d ? d.label : ''; },
        act,
        askAllowFor: async (grant) => {
            const answer = await askAllow({ grant, datasets: env.openDatasets(), policy: (latest && latest.policy) || {}, grants: (latest && latest.grants) || [] });
            if (answer) await act(grant, (a) => a.allow(grant.id, answer));
        },
        draw: (render, always) => act(null, (a) => a.consent(render.id, { always })),
        decline: (render) => act(null, (a) => a.decline(render.id)),
        pageId,
        openPath: () => { const d = env.openDatasets()[0]; return d ? d.path : null; },
        chooseLevel: (grant, level, card) => act(grant, () => holder.choose(grant.id, level), card),
        addDataset: (grant, dataset, card) => act(grant, (a) => a.addDataset(grant.id, dataset), card),
        cancel: (render) => act(null, (a) => a.cancelRender(render.id)),
        proposalCard: (proposal) => proposalCard(proposal, cardEnv),
        proposalsKey: () => `${cardEnv.key}|${proposals.previewing()}`,
        revokeAll: async () => {
            const host = document.querySelector('.agents-foot');
            if (await askInCard(host, 'Revoke every agent? Their tokens stop working now.', 'Revoke all')) await act(null, (a) => a.revokeAll(), host);
        },
        lock: () => lockNow(),
        onChanged: () => poller.kick(),
        onOpen: (open) => { panelOpen = open; button.setExpanded(open); if (open) poller.kick(); },
    });

    function apply(state) {
        if (mode === 'locked') return;
        latest = state;
        if (mode !== 'ready') {
            mode = 'ready';
            startStage();
        }
        button.show(buttonState(state, now(), auto.acting()));
        if (env.reportLane) env.reportLane(state);
        uploader.onState(state);
        panel.refresh(state);
        proposals.onState(state);
        notices.onState(state);
        if (!stopStep && proposalHost()) stopStep = proposalHost().onStep(repaintCards);
    }

    // Another history entry or dataset: what a card compares is another view. The history also reports on every press (it writes the pending
    // change first), so a repaint then would replace the button under the pointer and the click would be lost.
    function repaintCards() {
        if (!latest || cardEnv.key === paintedKey) return;
        paintedKey = cardEnv.key;
        panel.refresh(latest);
    }

    function startStage() {
        const stage = agentHook('stage');
        if (stage && !stopStage) stopStage = stage({ state: () => latest, api, owner: ownerStore ? ownerStore.get() : null }) || null;
    }

    const later = env.later || ((fn, ms) => globalThis.setTimeout(fn, ms));
    const RELOOK_MS = 2000;      // chosen: the app's handshake takes less

    function gotLocked() {
        // a preview cannot be accepted any more: the view from before it comes back (M3 contract 6.3)
        proposals.discard({ tell: false });
        notices.clear();
        cards.clear();
        holder.clear();
        const ends = latest && latest.owner && Date.parse(latest.owner.expires);
        if (ends && now() >= ends - 60000) lockNote = EXPIRED_NOTE;       // a minute's slack for the two clocks
        if (ownerStore) ownerStore.clear();
        mode = 'locked';
        latest = null;
        if (stopStage) { stopStage(); stopStage = null; }
        panel.close();
        if (env.desktop) {
            // the app adds the header and replaces a token that ended: nothing for the user to do, so nothing is shown meanwhile
            button.hide();
            later(() => { mode = 'init'; poller.kick(); }, RELOOK_MS);
            return;
        }
        // the lock icon shows only on a loopback page; elsewhere nothing is shown at all (amendment 4)
        if (isLoopbackHost(loc.hostname)) button.lock(); else button.hide();
    }

    const NOT_ANSWERED = 'AnnZarro did not answer. The key this page held is no longer kept in this browser; it ends when AnnZarro stops.';
    let lockNote = null;

    /** Lock (contract 3b): the server ends this page's token, then the page forgets it and shows the locked state whatever the answer was. */
    async function lockNow() {
        poller.stop();
        lockNote = null;
        await proposals.discard();          // while the page may still say so
        try { await api.lockOwner(); } catch (error) { if (!error || error.status === undefined) lockNote = NOT_ANSWERED; }
        gotLocked();
    }

    // Lock in another tab of this browser clears the shared token: this tab goes to the locked state at once
    if (ownerStore) ownerStore.watch(() => { poller.stop(); lockNote = null; gotLocked(); });

    async function unlock(key) {
        const result = await api.exchangeKey(key);
        if (!result || typeof result.token !== 'string') throw new Error('no token');
        ownerStore.set(result.token);
        ownerStore.dropOthers();
        lockNote = null;
        mode = 'init';
        await poller.kick();
    }

    button.onOpen(() => {
        if (mode === 'locked' || button.isLocked()) { if (ownerStore) openUnlockDialog(unlock, lockNote); return; }
        if (panel.isOpen()) panel.close(); else panel.open();
    });

    return {
        start: () => poller.kick(),
        unlock,
        mode: () => mode,
        /** File ▸ Agents… of the app's menu. False before the interface is ready. */
        openPanel: () => { if (mode !== 'ready') return false; panel.open(); return true; },
        panel,
        poller,
    };
}

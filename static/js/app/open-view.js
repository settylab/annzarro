/**
 * The one way a view replaces the view on screen: a pasted link, a dataset's default panel set, and an agent's proposal (M3 contract 6.1).
 * Each writes one history entry, closes every open panel, removes the incoming ids and applies the view, so a proposal opens exactly as the
 * same document pasted as a link would, and the card's comparison, which models that path, is right for it. What lives in the main.js
 * closure reaches this module through `host`.
 *
 * A proposal differs in three things only: the history label; its filter is applied as a carried spec (what this dataset lacks is pruned and
 * said, filter-intent R4) and writes no intent; and it says nothing itself (the preview bar or the accept notice does).
 */
import { PanelManager } from '../panel-manager.js';
import { DataManager } from '../data-manager.js';
import { VIEW_SCHEMA_VERSION, collectTileIds, closePlanPanels, panelSetToView } from '../utils/deeplink.js';
import { endLoadGrant, grantLoad } from '../utils/memory-guard-ui.js';
import { withSubsetSize } from '../utils/link-confirm.js';
import { lossSentences, noticeContext } from '../utils/subset-carry.js';
import { subsetRecord } from '../utils/subset-record.js';
import { withKeptNamesOf } from '../utils/names-of-dataset.js';
import { SessionManager } from '../session-manager.js';
import { BACK_SENTENCE, withBackHint } from '../utils/back-hint.js';
import { leaveForView, previewEnding, previewRuns, proposalCame, proposalShown, usersViewBrings, usersViewOn } from './preview-entry.js';
import { once } from './view-arrival.js';
import { userOpens, usersActs } from './users-acts.js';

/** A pasted link opens this many panels as they were; above it they come closed, as a panel set's do. */
// export-unused-ok: the proposal card's threshold is this rule (agents/proposal-card.js)
export const MAX_PANELS = 24;

let opening = 0;
/** Whether a view is being opened, from the press on (its dataset is looked for before anything on screen changes) until its panels stand; they may still draw. */
export const viewOpening = () => opening > 0;

/**
 * @param {{history: Object, labelOf: Function, locateStore: Function, listedPath: Function, applyView: Function, makeRoom: Function, requestKeptSize: Function, linkSeed: Function,
 *   notify: Function, aboutIt: Function, keptIntent: Function}} host
 */
export function createViewOpener(host) {
    /**
     * Replace the view on screen by `view` on `datasetPath`.
     * @returns {Promise<{status: 'ok'|'cancelled', failed: ?boolean, left: ?boolean, tooMany: boolean, tiles: number, position: ?number}>} `left`: the user went elsewhere; `position`: the history position of
     *   the entry written, null when none was pushed. `brought` takes the ids of the panels that only this view brought to the page;
     *   `ready` is called when the entry is made and the view is about to open
     */
    async function replace(given) {
        opening += 1;
        const shown = once(() => { opening -= 1; }), over = {};      // `over.stuck`: the proposal it opens over
        try { return await replaceNow(given, shown, over); } finally { shown(); if (over.stuck) over.stuck.gone(); }
    }
    async function replaceNow({ datasetPath, view, closedPanels = [], label, keepFilter = true, preview = null, brought = [], what, retry, ready = null, into = null, since = null, still = null, acts = usersActs() }, shown, over) {
        let plan = { datasetPath, view, closedPanels };
        const tiles = view.layout ? collectTileIds(view.layout.hierarchy).length : 0;
        const tooMany = tiles > MAX_PANELS;
        if (tooMany) plan = closePlanPanels(plan);
        const found = await host.locateStore(datasetPath, plan.view);
        // the user's own view leaves a proposal's preview first: its entry follows the view before, and no step back out of that preview, which is no choice of the user's, falls into
        // what is waited for below
        const stuck = over.stuck = what === 'proposal' ? null : await leaveForView();
        // asked before the entry is made: on the dataset that is open, with the same cells, nothing is waited for from there until the view arrives, so what the user
        // changes meanwhile has its own entry. A wait added between the two would lose it: other cells chosen then get no entry (begin() makes none behind a proposal's)
        const located = found.path ? { ...found, listed: await host.listedPath(found.path, found.probe && found.probe.relPath) } : found;
        // `acts`: noted at the press. Of the user's alone: the step back out of that preview may still be on its way, and open its dataset late
        if (usersActs() !== acts || (still && !still())) return { status: 'cancelled', left: true, tooMany, tiles, position: null };
        // the pending change is its own entry, then this one: both exist at once, not once its load has settled; a Back meanwhile ends it
        const pushed = await host.history.begin({ path: located.path ? host.labelOf(located.path) : '', view: plan.view, label, preview, own: !!stuck || (what !== 'proposal' && previewEnding()), into, since, still });
        if (pushed === null || (still && !still())) return { status: 'cancelled', left: usersActs() !== acts, tooMany, tiles, position: null };
        if (ready) ready();
        const position = pushed ? (window.history.state || {}).azIdx || null : null;
        const incoming = new Set([
            ...(plan.view.layout ? collectTileIds(plan.view.layout.hierarchy) : []),
            ...plan.closedPanels.map(p => p.id).filter(Boolean)
        ]);
        let had = new Map(), before = null;      // `before`: the user's view as a preview arrives, with what they changed while it opened
        const applied = await host.applyView({ datasetPath, view: plan.view }, { located, closedPanels: plan.closedPanels, keepFilter, what, retry, counted: true,
            onArrive: () => { if (preview) { if (usersViewOn()) before = SessionManager.captureView(); proposalCame(); } else usersViewBrings(incoming); had = PanelManager.panelStates(); host.makeRoom(incoming); if (stuck) stuck.over(); },      // the view on screen stays until the dataset is in
            onBuilt: (ids) => { shown(); brought.push(...ids.filter((id) => !had.has(id))); } });
        if (applied && applied.status === 'cancelled') {
            if (applied.failed) host.history.takeBack(pushed, position);      // nothing of it was applied: back to the entry of the view on screen
            return { status: 'cancelled', failed: !!applied.failed, left: usersActs() !== acts, tooMany, tiles, position };
        }
        PanelManager.updateSourcePanelSelection();
        PanelManager.ensureWelcomeFallback();
        return { status: 'ok', tooMany, tiles, position, before };
    }

    const closedWords = (tooMany, tiles) => (tooMany ? ` It has ${tiles} panels, so they are listed closed; reopen the ones you want.` : '');

    /**
     * Open a link the preview accepted: it replaces the view on screen, in the page, as one history step. The change of the view before
     * it is written first, so the view on screen is its own entry and Back returns to it; a notice says where the link came from.
     * @param {{datasetPath: string, view: Object|null, host: string|null}} handle
     */
    async function openLink({ datasetPath, view: linkView, host: from }, choice = {}) {
        userOpens();
        const acts = usersActs();
        // a heavy link's "Open N cells": the same view, on a subset of that size
        const view = choice.size && linkView ? withSubsetSize(linkView, choice.size, host.linkSeed()) : linkView;
        // the card was a memory block that the user opened anyway: the plots it draws pass the guard once each, 2D, without a second question
        endLoadGrant();
        if (choice.grant) grantLoad(choice.grant);
        const done = await replace({ datasetPath, view: view || { v: VIEW_SCHEMA_VERSION }, closedPanels: choice.closed || [], label: choice.label || 'open link',
            ready: view ? null : host.requestKeptSize,      // once the entry is made: a link that Back ended leaves no request behind
            what: 'link', acts, retry: () => openLink({ datasetPath, view: linkView, host: from }, choice) });
        if (done.status === 'cancelled') {
            // a load that failed has said why
            if (!done.failed && !choice.notice) host.notify('Link not opened', `${done.left ? 'You went to another view while it was opening.' : 'The page went back to your view before it opened.'} Open the link again to see it.`, 'info');
            return;
        }
        const said = from && from !== window.location.host ? `Link from ${from} opened ${host.onHere()}.` : `Link opened ${host.onHere()}.`;
        const extra = host.aboutIt(view && view.description, closedWords(done.tooMany, done.tiles));
        // only the notice's own words are read for the Back sentence, never the description in `extra`
        const [title, message] = choice.notice ? [choice.notice.title, choice.notice.message] : ['Link opened', `${said} ${BACK_SENTENCE}`];
        host.notify(title, `${await withBackHint(message)}${extra}`.trim(), 'info');
        host.history.soon();
    }

    /** The document's filter carried onto the open dataset: the view to open and what the dataset did not take. */
    async function carry(datasetPath, view) {
        const requested = view.subset;
        if (!requested) return { view, pruned: requested, losses: [] };    // no key: the cells shown stay; null: every cell
        const reply = await DataManager.previewSubset(datasetPath, requested, { carry: true });
        const pruned = (reply && reply.subset) || null;
        const ctx = noticeContext(reply, host.keptIntent(), host.labelOf(datasetPath));
        return { view: { ...view, subset: pruned }, pruned, losses: lossSentences(reply && reply.carry, ctx) };
    }

    /**
     * Open a proposal's checked document on the open dataset (M3 contract 6.1). `proposal.document` is the parsed document whose hash the
     * caller has checked. `into`, `since`: see `begin` (app/view-history.js); `still`: asked after each wait, whether it may still open. Nothing is written to the filter intent here (7.3 and 7.4 do that at Keep and Accept).
     * @returns {Promise<{status: string, position: ?number, losses: string[], pruned: ?Object, subset: ?Object, tooMany: boolean, tiles: number}>}
     *   `pruned`: the spec applied (undefined: the document had no `subset`); `subset`: the result's record
     */
    async function openProposal({ datasetPath, document: doc, preview = null, brought, into = null, since = null, still: may = () => true, unasked = false }) {
        if (!unasked) userOpens();
        const plan = panelSetToView(doc);
        if (!plan) throw new Error('not a panel set');
        endLoadGrant();
        const requested = plan.view && 'subset' in plan.view ? plan.view.subset : undefined;
        // the server may answer late: what the user asked for since then, or a preview that was given up on, has won
        const chosen = host.chosen();
        const still = () => host.chosen() === chosen && may() && (!preview || previewRuns(preview));
        const carried = await carry(datasetPath, plan.view);
        if (!still()) return { status: 'cancelled', tooMany: false, tiles: 0, position: null, losses: [], pruned: undefined, subset: null };
        const done = await replace({ datasetPath, view: withKeptNamesOf(carried.view, SessionManager.captureView()), closedPanels: plan.closedPanels, label: 'agent proposal', keepFilter: false, preview, brought, into, since, still,
            what: 'proposal', retry: false, ready: preview ? () => proposalShown() : null });      // it opens again by its own buttons only
        if (done.status === 'cancelled') return { ...done, losses: [], pruned: undefined, subset: null };
        host.history.soon();
        const record = requested === undefined ? null : subsetRecord(requested, DataManager.getSubset() || DataManager.getSubsetReply());
        return { ...done, losses: carried.losses, pruned: carried.pruned, subset: record };
    }

    return { openLink, openProposal, closedWords, chosen: host.chosen };
}

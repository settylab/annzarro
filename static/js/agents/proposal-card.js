/**
 * The card of a proposal in "Waiting for you" (M3 contract 5.2): who proposed and when; the agent's description and reason in one framed
 * block; then, in AnnZarro's own style, what will change (the link card's own comparison, `changesOnScreen`), the panels with their marks,
 * the check's findings, the picture the agent drew first, and Preview, Accept, Decline. Nothing here compares two views a second time.
 */
import { cellsUnknown } from './users-cells.js';
import { h, button, clock, quoted, framed, framedBlock } from './dom.js';
import { datasetElement, datasetWords } from './dataset-name.js';
import { twoWays } from './two-ways.js';
import { WAY } from './proposal-apply.js';
import { titled, titleIn } from './proposal-check.js';
import { isOfOpen } from './open-dataset.js';
import { changesOnScreen, diffOnScreen, namesInSet } from '../app/kept-filter.js';
import { PanelManager } from '../panel-manager.js';
import { SessionManager } from '../session-manager.js';
import { panelSetToView, closePlanPanels } from '../utils/deeplink.js';
import { panelIconStrip, savedSetPanels } from '../ui/panel-entry.js';
import { savedSummaries } from '../utils/panel-summary.js';
import { referencesWithin } from '../utils/panel-references.js';
import { STATUS_WORDS } from '../ui/change-card.js';
import { enums, wordsFor } from './contract.js';
import { named } from './enum-names.js';
import { MAX_PANELS } from '../app/open-view.js';

/** A proposal with more tiles than this opens with its panels closed (the link's own rule, app/open-view.js, which the server's unaskedPanels limit is held equal to by a test). */
// export-unused-ok: held to the contract by annzarro/tests/js/agents-contract-levels.test.mjs
export const MANY = MAX_PANELS;
const MODE = named(enums.proposalModes);
const INSECURE = 'This page cannot check proposals over an unprotected connection. Open AnnZarro over HTTPS.';
const NOT_INTACT = 'This proposal did not arrive intact and cannot be opened.';
const MOVED = 'Your view has changed since this proposal came. Accept puts the proposed view in its place.';
const NOT_FETCHED = 'This proposal could not be read. It may have ended.';

// export-unused-ok: held to the contract by annzarro/tests/js/agents-contract-levels.test.mjs
export const MODE_WORDS = wordsFor(enums.proposalModes, { replace: 'Replaces this view', add: 'Adds panels, closed' });

/** The panels a comparison lists, each an icon with AnnZarro's word for what happens to it. */
function strip(diff) {
    const items = diff.panels.filter((p) => p.status !== 'unchanged');
    if (!items.length) return null;
    return h('ul', { class: 'agents-proposal-strip', attrs: { 'aria-label': 'Panels' } }, ...items.map((p) => {
        const li = h('li', { data: { panelId: p.id, status: p.status } });
        li.append(panelIconStrip([p]), h('span', { class: 'agents-proposal-mark', text: STATUS_WORDS[p.status] }));
        return li;
    }));
}

const findingRow = (f) => h('li', {}, String(f.message || f.code || ''), f.value ? h('span', { class: 'agents-proposal-value', text: ` ${quoted(f.value, 80)}` }) : null);

function picture(api, proposal) {
    const img = h('img', { class: 'agents-proposal-image', attrs: { alt: 'What the agent drew before proposing' } });
    api.proposalImage(proposal.id).then((blob) => {
        img.addEventListener('load', () => URL.revokeObjectURL(img.src), { once: true });
        img.src = URL.createObjectURL(blob);
    }).catch(() => { img.closest('figure')?.remove(); });
    return h('figure', { class: 'agents-proposal-picture' }, h('figcaption', { class: 'small text-muted' }, 'Drawn by ', framed(proposal.agent),
        ' before proposing. It shows the proposal, not your screen.'), img);
}

/** The names and colors a set to add gives by itself, in words, before the press. */
function namesOf(panels) {
    const lines = [...namesInSet(panels, SessionManager.captureView())].flatMap(([id, given]) => [...given.names, ...given.colours].map((line) => `${quoted(titled(panels.find((p) => p.id === id)))}: ${line}`));
    return lines.length ? [h('ul', { class: 'agents-proposal-names small', attrs: { 'aria-label': 'Names it gives' } }, ...lines.map((text) => h('li', { text })))] : [];
}

/** What the card holds that depends on the checked document and on the view on screen. */
function body(proposal, got, ctx) {
    const { page, document: doc } = got;
    const plan = panelSetToView(doc);
    const out = h('div');
    if (proposal.mode === MODE.add) {
        const panels = closePlanPanels(plan).closedPanels;      // every panel of the set, the open ones first
        out.append(h('p', { class: 'mb-1', text: `Adds ${panels.length} panel${panels.length === 1 ? '' : 's'} to Current panels, closed. Nothing on screen changes.` }),
            savedSetPanels(savedSummaries(panels, referencesWithin(panels))), ...namesOf(panels));
    } else {
        const dataset = ctx.openDataset();
        out.append(changesOnScreen(dataset, plan.view, undefined, ctx.keptWhere(), SessionManager, 'proposal'));
        const marks = h('div');
        out.append(marks);
        diffOnScreen(dataset, plan.view, undefined, ctx.keptWhere(), SessionManager, 'proposal').then((diff) => { const s = diff && strip(diff); if (s) marks.append(s); })
            .catch((error) => console.warn('The panels of a proposal were not marked:', error));
    }
    const unknown = proposal.mode === MODE.add ? '' : cellsUnknown(doc);
    if (unknown) out.append(h('p', { class: 'small text-danger', text: unknown }));
    if (page.findings && page.findings.length) out.append(h('ul', { class: 'agents-proposal-findings small', attrs: { 'aria-label': 'Check notes' } }, ...page.findings.map(findingRow)));
    if (proposal.render) out.append(picture(ctx.api, proposal));
    if (proposal.mode !== MODE.add && proposal.panels.length > MANY) {
        out.append(h('p', { class: 'small', text: `It has ${proposal.panels.length} panels, so they are listed closed; reopen the ones you want.` }));
    }
    return out;
}

/**
 * @param {object} ctx - {api, proposals (agents/proposal-apply.js), openDataset(): path|null, keptWhere(), names (`dataset_names`), cache: Map, key: string}
 *   `cache` keeps what was drawn of each proposal; `key` says for which dataset and view it still holds; `moved(id)`: the view was changed since the proposal came
 */
export function proposalCard(proposal, ctx) {
    const { proposals } = ctx;
    const open = ctx.openDataset();
    const here = isOfOpen(proposal, open);
    const previewing = proposals.previewing();
    const card = h('div', { class: 'agents-card agents-proposal', data: { proposal: proposal.id, mode: proposal.mode } },
        h('div', {}, framed(proposal.agent), ` proposes · ${MODE_WORDS[proposal.mode] || MODE_WORDS.replace}`),
        h('div', { class: 'small text-muted', text: clock(proposal.created) }),
        framedBlock(`${proposal.description}\n\nWhy: ${proposal.reason}`, proposal.agent));
    const view = proposal.unseen_filters && here && PanelManager.isReady() ? SessionManager.captureView() : null;
    for (const id of proposal.unseen_filters || []) {
        const title = view && titleIn(view, id);
        if (title) card.append(h('p', { class: 'small mb-1 agents-unseen-filter', text: `${quoted(title)} has a filter this agent has not seen.` }));
    }
    const decline = button('Decline', () => proposals.decline(proposal), { focusKey: `decline-p-${proposal.id}` });
    if (!here) {
        card.append(h('p', { class: 'small agents-proposal-elsewhere', }, 'For ', datasetElement(proposal.dataset, ctx.names), ', which is not open in this tab.'), h('div', { class: 'd-flex flex-wrap gap-2 mt-1' }, ...twoWays(datasetWords(proposal.dataset, ctx.names), {
            open: () => proposals.accept(proposal, { way: WAY.open }), here: () => proposals.accept(proposal, { way: WAY.here }),
            add: proposal.mode === MODE.add, key: proposal.id, off: !!previewing || !globalThis.crypto?.subtle }), decline));
        return card;
    }
    // of several, one accepted changes the view the others were made for: said, for a proposal that replaces the view
    if (proposal.mode !== MODE.add && !previewing && ctx.moved?.(proposal.id)) card.append(h('p', { class: 'small agents-proposal-moved', text: MOVED }));
    const host = h('div', { class: 'agents-proposal-body' });
    const problem = h('p', { class: 'small text-danger agents-proposal-problem', attrs: { role: 'status', hidden: true } });
    const buttons = [];
    if (proposal.mode !== MODE.add) buttons.push(button('Preview', () => proposals.preview(proposal), { focusKey: `preview-${proposal.id}` }));
    buttons.push(button(proposal.mode === MODE.add ? 'Add' : 'Accept', () => proposals.accept(proposal), { kind: 'primary', focusKey: `accept-${proposal.id}` }));
    for (const b of buttons) b.disabled = true;      // until the document is here and its hash checks
    card.append(host, problem, h('div', { class: 'd-flex gap-2 mt-1' }, ...buttons, decline));

    const say = (text) => { problem.textContent = text; problem.removeAttribute('hidden'); };
    const drawn = ctx.cache.get(proposal.id);
    proposals.load(proposal).then((got) => {
        if (!got.document) { say(got.problem === 'insecure' ? INSECURE : NOT_INTACT); return; }
        // while this proposal is previewed the view on screen is the proposal's: the comparison drawn before stays
        // while a view opens, what is on screen may be half of it: nothing compared then is kept
        const opening = !!proposals.opening?.();
        if (drawn && (drawn.key === ctx.key || previewing === proposal.id || opening)) host.replaceChildren(drawn.node);
        else {
            const node = body(proposal, got, ctx);
            if (!opening) ctx.cache.set(proposal.id, { key: ctx.key, node });
            host.replaceChildren(node);
        }
        for (const b of buttons) b.disabled = !!previewing;       // one preview at a time
    }).catch((error) => { console.warn('A proposal was not read:', error); say(NOT_FETCHED); });
    return card;
}

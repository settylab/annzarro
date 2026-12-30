/**
 * "Waiting for you" (amendment 1 item 1, amendment 3 "Permissions"): what needs the user's decision now. In M2 that is an agent that
 * has paired and awaits Allow, and a drawing that needs consent. The consent card says plainly that a drawing is a picture of the
 * user's data that leaves this AnnZarro. Agent-written reasons are framed text. Also the place of the drawing status line ("Drawing for
 * Claude Code… (2 of 3)" with Cancel), which the drawing lane's hook draws (draw-boot.js).
 */
import { h, button, clock, framed, quoted, conditionLines } from './dom.js';
import { agentRequest, agentName } from './frame.js';
import { kindLabel } from './panel-kinds.js';
import { agentHook } from './hooks.js';
import { cameWords, ALLOW_ONLY_AFTER } from './allow-facts.js';
import { datasetElement } from './dataset-name.js';
import { enums } from './contract.js';
import { allowedLines, arrivalCards, elsewhereLines } from './panel-requests.js';
import { THIS_PAGE } from './connect-words.js';
import { waitingGuides } from './button-state.js';
import { hasRow } from './draw-rows.js';
import { holds } from './drawing-status.js';
import { waitsLine } from './show-setting.js';
import { IMAGES_SHOW } from './images-select.js';
import { inOrder } from './proposal-check.js';
import { NEWCOMERS } from './card-places.js';

import { named } from './enum-names.js';

const STATUS = named(enums.renderActive);
const STATUS_PENDING = 'pending';

/** `Cell Plot “UMAP by cell type”`: the kind is AnnZarro's word for the type (never the raw id), the title is the agent's (cleaned, cut to 100). */
const panelWords = (p) => `${kindLabel(p.type)} ${quoted(p.title, 100)}`;

function consentCard(render, ctx) {
    const count = (render.panels || []).length || render.total || 0;
    const draw = button('Draw', () => ctx.draw(render), { kind: 'primary', focusKey: `draw-${render.id}` }), named = h('div');
    agentHook('names')?.(named, { drawing: render, plots: render.panels || [], buttons: [draw] });
    const card = h('div', { class: 'agents-card', attrs: { tabindex: '-1' }, data: { render: render.id, status: render.status } },
        h('div', {}, agentName(render.agent), ` wants to draw ${count} plot${count === 1 ? '' : 's'} of `, datasetElement(render.dataset, ctx.names), ' and receive the images.'),
        h('div', { class: 'small text-muted', text: `A drawing is a picture of your data. It leaves this AnnZarro, to wherever the agent runs. ${IMAGES_SHOW}` }),
        ...conditionLines(render),
        agentRequest(render.agent, { why: render.why, lines: (render.panels || []).map((p) => panelWords(p)), label: [framed(render.agent), render.why ? '’s reason' : '’s plots'] }),
        named,
        waitsLine(ctx.waits?.(render), { grant: render.grant, key: render.id, show: ctx.showAgent }),
        h('div', { class: 'd-flex gap-2' },
            draw,
            button('Decline', () => ctx.decline(render), { focusKey: `decline-${render.id}`, attrs: { 'data-stops': '' } })));
    return card;
}

function pendingCard(grant, ctx) {
    return h('div', { class: 'agents-card', attrs: { tabindex: '-1' }, data: { grant: grant.id } },
        h('div', {}, agentName(grant.name), ' wants to connect.'),
        h('div', { class: 'small text-muted' }, cameWords(grant)),
        h('div', { class: 'small' }, ALLOW_ONLY_AFTER),
        grant.way === undefined ? null : h('div', { class: 'small', text: THIS_PAGE }),
        h('div', { class: 'd-flex gap-2 mt-1' }, button('Review…', () => ctx.askAllowFor(grant), { kind: 'primary', focusKey: `review-${grant.id}` }), button('Deny', () => ctx.act(grant.id, (api) => api.deny(grant.id)), { focusKey: `deny-w-${grant.id}`, attrs: { 'data-stops': '' } })));
}

/** The status of a drawing in progress, and of one that waits for its turn or for a page, with Cancel, at the panel's foot. What stands in `host` is mended where it can be. */
export function drawingSection(state, ctx, host = null) {
    const drawing = (state.renders || []).filter(hasRow);
    if (!drawing.length) {
        if (host) holds(host, 0);
        return [];
    }
    const stood = host && host.querySelector('.agents-drawing'), mount = stood || h('div', { class: 'agents-drawing', attrs: { role: 'status' } });
    // the desktop app draws in a window of its own, so what a tab would be told about itself does not apply (M3-CONTRACT 10.3)
    const inTheApp = state.policy && state.policy.reach && state.policy.reach.desktop ? [h('p', { class: 'small text-muted mb-0', text: 'AnnZarro draws in the background.' })] : [];
    agentHook('drawing')(mount, { renders: drawing, api: ctx.api, cancel: ctx.cancel });
    if (host) holds(host, mount.childNodes.length);
    return stood && host.childNodes.length === 1 + inTheApp.length ? host : [mount, ...inTheApp];
}

/** One line for what ended while it waited (ended.js). It asks nothing, so it stands below what does. */
const endedCard = (line, ctx) => h('div', { class: 'agents-card agents-ended', attrs: { tabindex: '-1' }, data: { render: line.id } },
    h('div', { class: 'small', attrs: { role: 'status' } }, agentName(line.agent), line.text),
    button('Dismiss', () => { ctx.ended.dismiss(line.id); ctx.repaint(line.id); }, { focusKey: `dismiss-${line.id}` }));

/** Who sends what a card asks: the agent, or where it is not allowed yet one of those who ask to connect. */
function senderIn(state) {
    const sent = new Map([...(state.renders || []), ...(state.proposals || []), ...(state.guides || [])].map((row) => [row.id, row.grant]));
    return (key) => {
        const grant = (state.grants || []).find((g) => g.id === (sent.get(key) || key));
        return grant && grant.status !== STATUS_PENDING ? { who: grant.id, name: grant.name, says: !sent.has(key) } : { who: NEWCOMERS, name: null };
    };
}

/** What nobody sees in a card and no press on it sends. All else that it is made from makes it another card, a field that is new here too. */
const UNSEEN = ['last_used'];
const madeFrom = new WeakMap();      // card -> what it was made from

/** The card of `row` that stands, where it was made from the same as `make` would make it from now: its buttons do what the user read, and a press that is on goes on. `more`: what else its kind is made from. */
const keeper = (state, ctx) => (row, make, more = null) => {
    const grant = (state.grants || []).find((g) => g.id === (row.grant || row.id));
    // the day too: a time is told without its date only on the day it is of
    const from = JSON.stringify(inOrder([row, grant, more, state.policy, state.paused, state.login, state.dataset_names, new Date().toDateString()]), (key, value) => (UNSEEN.includes(key) ? undefined : value));
    const stands = ctx.eyes?.standing?.(row.id);
    // one that says what went wrong is made anew, which tries again; and a question in it is about the state it was written from
    if (stands && madeFrom.get(stands) === from && !stands.querySelector('.text-danger[role=status]:not([hidden]), .session-card-ask')) return stands;
    const card = make();
    madeFrom.set(card, from);
    return card;
};

export function waitingSection(state, ctx) {
    const pending = (state.grants || []).filter((g) => g.status === 'pending');
    const consent = (state.renders || []).filter((r) => r.status === STATUS.waiting_for_user);
    const keep = keeper(state, ctx);
    const cards = [...(ctx.told ? arrivalCards(state, ctx, keep) : []), ...allowedLines(state, ctx), ...pending.map((g) => keep(g, () => pendingCard(g, ctx))), ...consent.map((r) => keep(r, () => consentCard(r, ctx), ctx.waits?.(r))),
        ...(state.proposals || []).map((p) => keep(p, () => ctx.proposalCard(p), ctx.proposalsKey?.())), ...waitingGuides(state).map((guide) => keep(guide, () => ctx.guideCard(guide), ctx.guidesKey?.()))];
    const lines = elsewhereLines(state, ctx), ended = ctx.ended ? ctx.ended.shown() : [], { places } = ctx;
    const placed = places ? places.arrange(cards, { ...ctx.eyes, senderOf: senderIn(state), show: ctx.moveOn, why: (key) => (ended.find((line) => line.id === key) || {}).text }) : cards;
    return [
        h('div', { class: 'agents-waiting-head' }, h('h3', { class: 'agents-heading', text: 'Waiting for you', attrs: { tabindex: '-1' } }),
            places && places.kept ? button('Put away', ctx.moveOn, { kind: 'link', focusKey: 'put-away', attrs: { title: 'Take away what no longer waits' } }) : null),
        ...lines, ...(placed.length || lines.length ? placed : [h('p', { class: 'small text-muted', text: 'Nothing is waiting.' })]),
        ...ended.filter((line) => !places || !places.holds(line.id)).map((line) => endedCard(line, ctx)),
    ];
}

/** "Drawn for you": the drawing lane's hook (draw-boot.js) draws the thumbnails. */
export function drawnSection(state, ctx) {
    const drawn = (state.drawn || []).filter((d) => d.purpose !== 'check');       // those stand in Activity
    if (!drawn.length) return [];                 // no heading and no empty text while nothing was drawn (contract 3c)
    const mount = h('div', { class: 'agents-drawn' });
    agentHook('drawn')(mount, { drawn, state, api: ctx.api, names: ctx.names, fresh: ctx.freshDrawn, openName: ctx.openName });
    return [h('h3', { class: 'agents-heading', text: 'Drawn for you' }), mount];
}

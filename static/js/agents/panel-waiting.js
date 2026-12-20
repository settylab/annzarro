/**
 * "Waiting for you" (amendment 1 item 1, amendment 3 "Permissions"): what needs the user's decision now. In M2 that is an agent that
 * has paired and awaits Allow, and a drawing that needs consent. The consent card says plainly that a drawing is a picture of the
 * user's data that leaves this AnnZarro. Agent-written reasons are framed text. Also the drawing status line ("Drawing for Claude
 * Code… (2 of 3)" with Cancel), unless the drawing lane's hook draws it.
 */
import { h, button, clock, framed, quoted } from './dom.js';
import { agentText, agentRequest, agentName } from './frame.js';
import { kindLabel } from './panel-kinds.js';
import { agentHook } from './hooks.js';
import { fromWords, howWords, transportWords, ALLOW_ONLY_AFTER } from './allow-facts.js';
import { datasetElement } from './dataset-name.js';
import { enums } from './contract.js';
import { arrivalCards } from './panel-requests.js';
import { THIS_PAGE } from './connect-words.js';

import { named } from './enum-names.js';

const PHASE = named(enums.drawPhases);
const STATUS = named(enums.renderActive);

/** `Cell Plot “UMAP by cell type”`: the kind is AnnZarro's word for the type (never the raw id), the title is the agent's (cleaned, cut to 100). */
const panelWords = (p, max = 100) => `${kindLabel(p.type)} ${quoted(p.title, max)}`;

function consentCard(render, version, ctx) {
    // the server decides whether "always" is on offer (the admin cap `ask` ignores it): the tick shows only when the render record says so
    const alwaysOffered = render.always_offered === true;
    const count = (render.panels || []).length || render.total || 0;
    const always = h('input', { class: 'form-check-input', attrs: { type: 'checkbox', id: `agents-always-${render.id}` } });
    const card = h('div', { class: 'agents-card', attrs: { tabindex: '-1' }, data: { render: render.id, status: render.status } },
        h('div', {}, agentName(render.agent), ` wants to draw ${count} plot${count === 1 ? '' : 's'} of `, datasetElement(render.dataset, ctx.names), ' and receive the images.'),
        h('div', { class: 'small text-muted', text: 'A drawing is a picture of your data. It leaves this AnnZarro, to wherever the agent runs.' }),
        agentRequest(render.agent, { why: render.why, lines: (render.panels || []).map((p) => panelWords(p)), label: [framed(render.agent), render.why ? '’s reason' : '’s plots'] }),
        alwaysOffered ? h('div', { class: 'form-check mb-1' }, always, h('label', { class: 'form-check-label small', text: 'Always allow images of this dataset for this agent', attrs: { for: `agents-always-${render.id}` } })) : null,
        h('div', { class: 'd-flex gap-2' },
            button('Draw', () => ctx.draw(render, alwaysOffered && always.checked, version), { kind: 'primary', focusKey: `draw-${render.id}` }),
            button('Decline', () => ctx.decline(render), { focusKey: `decline-${render.id}` })));
    return card;
}

function pendingCard(grant, ctx) {
    const from = fromWords(grant.last_address);
    const how = howWords(grant);
    return h('div', { class: 'agents-card', attrs: { tabindex: '-1' }, data: { grant: grant.id } },
        h('div', {}, agentName(grant.name), ' wants to connect.'),
        h('div', { class: 'small text-muted' }, [from ? `From ${from}` : '', how, transportWords(grant), clock(grant.created)].filter(Boolean).join(' · ')),
        h('div', { class: 'small' }, ALLOW_ONLY_AFTER),
        grant.way === undefined ? null : h('div', { class: 'small', text: THIS_PAGE }),
        h('div', { class: 'd-flex gap-2 mt-1' }, button('Review…', () => ctx.askAllowFor(grant), { kind: 'primary', focusKey: `review-${grant.id}` }), button('Deny', () => ctx.act(grant.id, (api) => api.deny(grant.id)), { focusKey: `deny-w-${grant.id}` })));
}

/** The status of a drawing in progress, with Cancel, at the top of the panel. */
export function drawingSection(state, ctx) {
    const drawing = (state.renders || []).filter((r) => enums.drawPhases.includes(r.status));
    if (!drawing.length) return [];
    const mount = h('div', { class: 'agents-drawing', attrs: { role: 'status' } });
    // the desktop app draws in a window of its own, so what a tab would be told about itself does not apply (M3-CONTRACT 10.3)
    const inTheApp = state.policy && state.policy.reach && state.policy.reach.desktop ? [h('p', { class: 'small text-muted mb-0', text: 'AnnZarro draws in the background.' })] : [];
    const hook = agentHook('drawing');
    if (hook) { hook(mount, { renders: drawing, api: ctx.api, cancel: ctx.cancel }); return [mount, ...inTheApp]; }
    for (const r of drawing) {
        const total = Math.max(1, Number(r.total) || 1);
        const where = r.current ? ` ${panelWords({ type: r.current.type || ((r.panels || []).find((x) => x.id === r.current.panel) || {}).type, title: r.current.title }, 40)} (${Math.min(total, Math.max(1, Number(r.current.index) || 1))} of ${total})` : '';
        mount.append(h('div', { class: 'd-flex align-items-center gap-2' },
            h('span', { class: 'flex-grow-1 small' }, ...(r.status === PHASE.waiting_idle ? [`${total} plot${total === 1 ? '' : 's'} for `, framed(r.agent), ' will be drawn when you pause.'] : ['Drawing for ', framed(r.agent), `…${where}`])),
            button('Cancel', () => ctx.cancel(r), { focusKey: `cancel-${r.id}` })));
    }
    return [mount, ...inTheApp];
}

export function waitingSection(state, ctx) {
    const pending = (state.grants || []).filter((g) => g.status === 'pending');
    const consent = (state.renders || []).filter((r) => r.status === STATUS.waiting_for_user);
    const cards = [...(ctx.told ? arrivalCards(state, ctx) : []), ...pending.map((g) => pendingCard(g, ctx)), ...consent.map((r) => consentCard(r, ((state.grants || []).find((g) => g.id === r.grant) || {}).version, ctx)), ...(state.proposals || []).map((p) => ctx.proposalCard(p))];
    return [
        h('h3', { class: 'agents-heading', text: 'Waiting for you', attrs: { tabindex: '-1' } }),
        ...(cards.length ? cards : [h('p', { class: 'small text-muted', text: 'Nothing is waiting.' })]),
    ];
}

/** "Drawn for you": the drawing lane's hook draws the thumbnails; without it the list is text only. */
export function drawnSection(state, ctx) {
    const drawn = state.drawn || [];
    if (!drawn.length) return [];                 // no heading and no empty text while nothing was drawn (contract 3c)
    const mount = h('div', { class: 'agents-drawn' });
    const hook = agentHook('drawn');
    if (hook) hook(mount, { drawn, state, api: ctx.api, names: ctx.names });
    else for (const d of drawn) mount.append(h('div', { class: 'agents-card' }, h('div', { class: 'small text-muted' }, datasetElement(d.dataset, ctx.names), ` · ${clock(d.at)}`), agentText(d.agent, d.description)));
    return [h('h3', { class: 'agents-heading', text: 'Drawn for you' }), mount];
}

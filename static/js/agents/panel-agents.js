/**
 * The Agents section of the panel (amendment 1 item 2, amendment 3 "Permissions"): one row per agent. Name, address and dataset
 * names are text from outside, set as text. Only allowed agents have a row: a pending one is under Waiting for you. Revoke asks once.
 */
import { h, button, clock, framed, quoted } from './dom.js';
import { agentName } from './frame.js';
import { levelLines } from './panel-levels.js';
import { askInCard } from '../ui/card-dialog.js';
import { agentCalls, datasetElement, datasetWords } from './dataset-name.js';
import { fromWords } from './allow-facts.js';
import { WAY } from './connect-words.js';
import { pageLine } from './panel-requests.js';
import { everyLines, takeAway } from './every-dataset.js';

/** Where the tick would be, on an AnnZarro that offers Values to no agent. */
const VALUES_NOT_OFFERED = 'Values (exact coordinates and the numbers of plots): not offered on this AnnZarro. Its administrator can allow them (agent.values).';
const IMAGE_CHOICES = { off: 'Off', ask: 'Ask each time', on: 'Always' };

function scopeRow(grant, dataset, policy, act, names) {
    const { version } = grant;
    const scope = (grant.scopes && grant.scopes[dataset]) || { images: 'ask', values: false };
    // a grant at `on` under the administrator's cap `ask` works as `ask`: show what applies
    const choices = policy.images === 'ask' ? ['off', 'ask'] : ['off', 'ask', 'on'];
    const id = `agents-scope-${grant.id}-${dataset}`.replace(/[^A-Za-z0-9_-]/g, '_');
    const images = h('select', { class: 'form-select form-select-sm agents-scope-select', attrs: { id: `${id}-images`, 'aria-label': `Images of ${datasetWords(dataset, names)} for ${quoted(grant.name)}` }, data: { focusKey: `${id}-images` } },
        ...choices.map((c) => h('option', { text: IMAGE_CHOICES[c], attrs: { value: c, selected: (policy.images === 'ask' && scope.images === 'on' ? 'ask' : scope.images) === c } })));
    images.addEventListener('change', () => act(grant.id, (api) => api.scope(grant.id, { dataset, images: images.value, version })));
    const called = agentCalls(grant, dataset);
    const cells = [h('div', { class: 'agents-scope-name' }, datasetElement(dataset, names), called ? h('div', { class: 'small text-muted agents-calls', text: `The agent calls it ${called}.` }) : null),
        h('div', { class: 'small text-muted', text: scope.values ? 'Can read: column, gene and group names, and the values (exact coordinates, the numbers of plots included)' : 'Can read: column, gene and group names, how many cells each group has, and a column\u2019s lowest and highest value; not the values cell by cell' })];
    if (policy.images !== 'off') cells.push(' ', h('label', { class: 'me-2', text: 'Images', attrs: { for: `${id}-images` } }), images, h('div', { class: 'small text-muted agents-images-note', text: 'Images can show the values of single cells.' }));
    if (policy.values) {
        const values = h('input', { class: 'form-check-input', attrs: { type: 'checkbox', id: `${id}-values`, checked: !!scope.values }, data: { focusKey: `${id}-values` } });
        values.addEventListener('change', () => act(grant.id, (api) => api.scope(grant.id, { dataset, values: values.checked, version })));
        cells.push(' ', h('div', { class: 'form-check' }, values, h('label', { class: 'form-check-label', text: 'Values (exact coordinates and the numbers of plots)', attrs: { for: `${id}-values` } })));
    } else cells.push(h('div', { class: 'small text-muted agents-values-off', text: VALUES_NOT_OFFERED }));
    return h('div', { class: 'agents-scope' }, ...cells);
}

function row(grant, ctx) {
    const { act, policy, names } = ctx;
    const card = h('div', { class: 'agents-row', attrs: { tabindex: '-1' }, data: { grant: grant.id, status: grant.status } });
    const lines = [];
    {
        const used = grant.last_used ? ` · last active ${clock(grant.last_used)}${grant.last_address ? ` from ${fromWords(grant.last_address)}` : ''}` : ' · not used yet';
        lines.push(h('div', { class: 'small text-muted' }, `allowed ${clock(grant.created)}${used}`));
        const elsewhere = pageLine(grant, ctx, card);
        if (elsewhere) lines.push(elsewhere);
        for (const d of grant.datasets || []) lines.push(h('div', {}, scopeRow(grant, d, policy, act, names), takeAway(grant, d, ctx, card)));
        lines.push(h('div', { class: 'mt-1' }, button('Choose datasets\u2026', () => ctx.chooseFor(grant), { focusKey: `choose-${grant.id}` })), ...everyLines(grant, ctx, card));
        // the row's tick after Allow: a scope of its own, `{see_view}` alone (contract C9)
        const tick = h('input', { class: 'form-check-input', attrs: { type: 'checkbox', id: `agents-view-${grant.id}` }, data: { focusKey: `view-${grant.id}` } });
        tick.checked = grant.see_view === true;
        tick.addEventListener('change', () => act(grant.id, (api) => api.seeView(grant.id, tick.checked, grant.version)));
        // "my current view" is the view of the agent's own page: there is no tick in another one
        if (!elsewhere) lines.push(h('div', { class: 'form-check small' }, tick, h('label', { class: 'form-check-label', text: 'Can see my current view', attrs: { for: `agents-view-${grant.id}` } })));
        if (grant.paused || ctx.allPaused) lines.push(h('div', { class: 'small fw-semibold', text: 'Paused: its requests are refused.' }));
        lines.push(...levelLines(grant, ctx, card));
    }
    const actions = [];
    const pauseButton = button(grant.paused ? 'Resume' : 'Pause', () => act(grant.id, (api) => (grant.paused ? api.resume(grant.id, grant.version) : api.pause(grant.id))), { focusKey: `pause-${grant.id}` });
    if (ctx.allPaused) { pauseButton.disabled = true; pauseButton.title = 'Resume all agents first'; }
    actions.push(pauseButton);
    actions.push(button('Revoke', async () => {
        const yes = await askInCard(card, ['Revoke access for ', framed(grant.name), '? It is disconnected at once.'], 'Revoke');
        if (yes) act(grant.id, (api) => api.revoke(grant.id));
    }, { kind: 'danger', focusKey: `revoke-${grant.id}` }));
    card.append(h('div', { class: 'agents-row-head' }, agentName(grant.name), grant.way ? h('span', { class: `agents-way agents-way-${grant.way}`, text: ` \u00b7 ${WAY[grant.way]}` }) : null), ...lines, h('div', { class: 'd-flex gap-2 mt-1' }, ...actions));
    return card;
}

/** @returns {HTMLElement[]} the section's nodes */
export function agentsSection(state, ctx) {
    const shown = (state.grants || []).filter((g) => g.status === 'allowed');
    return [
        h('h3', { class: 'agents-heading', text: 'Connected agents', attrs: { tabindex: '-1' } }),
        ...(shown.length ? shown.map((g) => row(g, { ...ctx, policy: state.policy || {}, allPaused: !!state.paused })) : [h('p', { class: 'small text-muted', text: 'No agent is connected yet. Connect one below.' })]),
    ];
}

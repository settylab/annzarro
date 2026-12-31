/**
 * The Agents section of the panel (amendment 1 item 2, amendment 3 "Permissions"): one row per agent. Name, address and dataset
 * names are text from outside, set as text. Only allowed agents have a row: a pending one is under Waiting for you. Revoke asks once.
 */
import { h, button, clock, framed, quoted } from './dom.js';
import { agentName } from './frame.js';
import { addLine, givesImages, levelLines } from './panel-levels.js';
import { scopeKey, standing } from './images-reach.js';
import { foldOf } from './show-setting.js';
import { askInCard } from '../ui/card-dialog.js';
import { agentCalls, datasetElement, datasetWords } from './dataset-name.js';
import { fromWords } from './allow-facts.js';
import { WAY } from './connect-words.js';
import { pageLine } from './panel-requests.js';
import { everyLines, takeAway } from './every-dataset.js';
import { FOLLOW, IMAGES_SHOW, imagesSelect } from './images-select.js';

/** Where the tick would be, on an AnnZarro that offers Values to no agent. */
const VALUES_NOT_OFFERED = 'Values (exact coordinates and the numbers of plots): not offered on this AnnZarro. Its administrator can allow them (agent.values).';

/** What is the same for every dataset, once above their list. */
const READS = 'Of each dataset it can read: column, gene and group names, how many cells each group has, and a column\u2019s lowest and highest value; not the values cell by cell.';
const READS_VALUES = 'Also the values: exact coordinates and the numbers of plots.';
const IN_SHORT = { off: 'images off', ask: 'images ask', [FOLLOW]: 'images as above', on: 'images always' };

/** One line for a dataset, with its choices below when it is opened. */
function scopeRow(grant, dataset, ctx, card) {
    const { act, policy, names } = ctx, { version } = grant;
    const scope = (grant.scopes && grant.scopes[dataset]) || { images: 'ask', values: false };
    const id = scopeKey(grant, dataset), box = h('div', { class: 'agents-scope' });
    // the user's own Ask or Off for all of them counts for this one too: the server says that no level would lift it
    const apart = !!scope.apart || standing(grant, 'by_level').datasets[dataset] === 'ask'; // enum-scan-ok: how the images of a dataset stand (off, ask, level, always), not a level
    const images = imagesSelect({ id: `${id}-images`, label: `Images of ${datasetWords(dataset, names)} for ${quoted(grant.name)}`, chosen: scope.images, apart, policy, gives: givesImages(grant, ctx, box, dataset),
        set: (chosen) => act(grant.id, (api) => api.scope(grant.id, { dataset, images: chosen, version })) });
    const called = agentCalls(grant, dataset), cells = [];
    if (scope.values && policy.values) cells.push(h('div', { class: 'small text-muted', text: READS_VALUES }));
    if (policy.images !== 'off') cells.push(h('label', { class: 'me-2', text: 'Images:', attrs: { for: `${id}-images` } }), images);
    if (policy.values) {
        const values = h('input', { class: 'form-check-input', attrs: { type: 'checkbox', id: `${id}-values`, checked: !!scope.values }, data: { focusKey: `${id}-values` } });
        values.addEventListener('change', () => act(grant.id, (api) => api.scope(grant.id, { dataset, values: values.checked, version })));
        cells.push(' ', h('div', { class: 'form-check' }, values, h('label', { class: 'form-check-label', text: 'Values (exact coordinates and the numbers of plots)', attrs: { for: `${id}-values` } })));
    }
    const short = [...(policy.images === 'off' ? [] : [IN_SHORT[images.shown]]), ...(policy.values ? [`Values ${scope.values ? 'on' : 'off'}`] : [])];
    box.append(...cells, takeAway(grant, dataset, ctx, card));
    return foldOf(id, [h('span', { class: 'agents-scope-name' }, datasetElement(dataset, names)), ...(short.length ? [`: ${short.join(', ')}`] : []),
        ...(called ? [h('div', { class: 'small text-muted agents-calls', text: `The agent calls it ${called}.` })] : [])], box);
}

const PAUSED = 'Paused: its requests are refused.';

function row(grant, ctx) {
    const { act, policy } = ctx;
    const card = h('div', { class: 'agents-row', attrs: { tabindex: '-1' }, data: { grant: grant.id, status: grant.status } });
    const lines = [];
    {
        const used = grant.last_used ? ` · last active ${clock(grant.last_used)}${grant.last_address ? ` from ${fromWords(grant.last_address)}` : ''}` : ' · not used yet';
        lines.push(h('div', { class: 'small text-muted' }, `allowed ${clock(grant.created)}${used}`));
        const elsewhere = pageLine(grant, ctx, card);
        if (elsewhere) lines.push(elsewhere);
        lines.push(...levelLines(grant, ctx, card));
        // the row's tick after Allow: a scope of its own, `{see_view}` alone (contract C9)
        const tick = h('input', { class: 'form-check-input', attrs: { type: 'checkbox', id: `agents-view-${grant.id}` }, data: { focusKey: `view-${grant.id}` } });
        tick.checked = grant.see_view === true;
        tick.addEventListener('change', () => act(grant.id, (api) => api.seeView(grant.id, tick.checked, grant.version)));
        // "my current view" is the view of the agent's own page: there is no tick in another one
        if (!elsewhere) lines.push(h('div', { class: 'form-check small' }, tick, h('label', { class: 'form-check-label', text: 'Can see my current view', attrs: { for: `agents-view-${grant.id}` } })));
        const datasets = grant.datasets || [];
        const about = foldOf(`about-${grant.id}`, ['More'], h('div', { text: READS }), policy.images === 'off' ? null : h('div', { class: 'agents-images-note', text: IMAGES_SHOW }));
        about.className = 'small text-muted agents-about-datasets';
        lines.push(h('div', { class: 'small fw-semibold mt-2', text: 'Datasets' }), about,
            ...(policy.values ? [] : [h('div', { class: 'small text-muted agents-values-off', text: VALUES_NOT_OFFERED })]),
            ...datasets.map((dataset) => scopeRow(grant, dataset, ctx, card)),
            h('div', { class: 'mt-1' }, button('Choose datasets\u2026', () => ctx.chooseFor(grant), { focusKey: `choose-${grant.id}` })), ...addLine(grant, ctx, card), ...everyLines(grant, ctx, card));
    }
    const actions = [];
    const pauseButton = ctx.pauseButton({ about: grant.id, paused: !!grant.paused, words: { pause: 'Pause', resume: 'Resume' }, focusKey: `pause-${grant.id}`,
        stop: () => act(grant.id, (api) => api.pause(grant.id)), go: () => act(grant.id, (api) => api.resume(grant.id, grant.version)) });
    if (ctx.allPaused) { pauseButton.disabled = true; pauseButton.title = 'Resume all agents first'; }
    actions.push(pauseButton);
    actions.push(button('Revoke', async () => {
        const yes = await askInCard(card, ['Revoke access for ', framed(grant.name), '? It is disconnected at once.'], 'Revoke', 'danger', true);
        if (!yes) return;
        ctx.places.stopped(grant.id);
        act(grant.id, (api) => api.revoke(grant.id));
    }, { kind: 'danger', focusKey: `revoke-${grant.id}`, attrs: { 'data-stops': '' } }));
    card.append(h('div', { class: 'agents-row-head' }, agentName(grant.name), grant.way ? h('span', { class: `agents-way agents-way-${grant.way}`, text: ` \u00b7 ${WAY[grant.way]}` }) : null), h('div', { class: 'agents-row-text' }, ...lines),
        h('div', { class: 'agents-row-actions', data: { focusKey: `acts-${grant.id}` }, attrs: { role: 'group', tabindex: '-1', 'aria-label': `The agent ${quoted(grant.name || 'agent')}${grant.paused || ctx.allPaused ? ', paused' : ''}` } }, ...actions,
            h('span', { class: 'small fw-semibold agents-row-paused', text: grant.paused || ctx.allPaused ? PAUSED : '', data: { words: PAUSED } })));      // its room is there from the start
    return card;
}

/** Whether the user is who sets this AnnZarro's settings: an administrator, or whoever runs one without sign-in. */
const ownsSettings = (state) => (state.login === false && !state.visitor) || !!(state.policy && state.policy.every_of_all_users);

/** @returns {HTMLElement[]} the section's nodes */
export function agentsSection(state, ctx) {
    const shown = (state.grants || []).filter((g) => g.status === 'allowed');
    return [
        h('h3', { class: 'agents-heading', text: 'Connected agents', attrs: { tabindex: '-1' } }),
        ...(shown.length ? shown.map((g) => row(g, { ...ctx, policy: state.policy || {}, allPaused: !!state.paused, ownsSettings: ownsSettings(state) })) : [h('p', { class: 'small text-muted', text: 'No agent is connected yet. Connect one below.' })]),
    ];
}

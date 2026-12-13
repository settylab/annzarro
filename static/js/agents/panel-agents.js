/**
 * The Agents section of the panel (amendment 1 item 2, amendment 3 "Permissions"): one row per agent. Name, address and dataset
 * names are text from outside, set as text. Pending agents have Allow and Deny. Revoke asks once.
 */
import { h, button, clock, framed, quoted } from './dom.js';
import { agentName } from './frame.js';
import { levelLines } from './panel-levels.js';
import { askInCard } from '../ui/card-dialog.js';
import { oneLine } from './connect-prompt.js';

const IMAGE_CHOICES = { off: 'Off', ask: 'Ask each time', on: 'Always' };

function scopeRow(grant, dataset, policy, act) {
    const scope = (grant.scopes && grant.scopes[dataset]) || { images: 'ask', values: false };
    // a grant at `on` under the administrator's cap `ask` works as `ask`: show what applies
    const choices = policy.images === 'ask' ? ['off', 'ask'] : ['off', 'ask', 'on'];
    const id = `agents-scope-${grant.id}-${dataset}`.replace(/[^A-Za-z0-9_-]/g, '_');
    const images = h('select', { class: 'form-select form-select-sm agents-scope-select', attrs: { id: `${id}-images`, 'aria-label': `Images of ${oneLine(dataset, 60)} for ${quoted(grant.name)}` }, data: { focusKey: `${id}-images` } },
        ...choices.map((c) => h('option', { text: IMAGE_CHOICES[c], attrs: { value: c, selected: (policy.images === 'ask' && scope.images === 'on' ? 'ask' : scope.images) === c } })));
    images.addEventListener('change', () => act(grant, (api) => api.scope(grant.id, { dataset, images: images.value })));
    const cells = [h('span', { class: 'agents-scope-name', text: oneLine(dataset, 80) }), ' ', h('span', { class: 'small text-muted', text: 'Structure' })];
    if (policy.images !== 'off') cells.push(' ', h('label', { class: 'small', text: 'Images ', attrs: { for: `${id}-images` } }), images);
    if (policy.values) {
        const values = h('input', { class: 'form-check-input', attrs: { type: 'checkbox', id: `${id}-values`, checked: !!scope.values }, data: { focusKey: `${id}-values` } });
        values.addEventListener('change', () => act(grant, (api) => api.scope(grant.id, { dataset, images: scope.images, values: values.checked })));
        cells.push(' ', h('span', { class: 'form-check form-check-inline small' }, values, h('label', { class: 'form-check-label', text: 'Values (exact coordinates)', attrs: { for: `${id}-values` } })));
    }
    return h('div', { class: 'agents-scope' }, ...cells);
}

function row(grant, ctx) {
    const { act, askAllowFor, policy } = ctx;
    const card = h('div', { class: 'agents-row', data: { grant: grant.id, status: grant.status } });
    const lines = [];
    if (grant.status === 'pending') {
        lines.push(h('div', { class: 'small' }, 'wants to connect', grant.last_address ? ` from ${oneLine(grant.last_address, 60)}` : '', ` · ${clock(grant.created)}`));
    } else {
        const used = grant.last_used ? ` · last active ${clock(grant.last_used)}${grant.last_address ? ` from ${oneLine(grant.last_address, 60)}` : ''}` : ' · not used yet';
        lines.push(h('div', { class: 'small text-muted' }, `allowed ${clock(grant.created)}${used}`));
        for (const d of grant.datasets || []) lines.push(scopeRow(grant, d, policy, act));
        // the row's tick after Allow: a scope of its own, `{see_view}` alone (contract C9)
        const tick = h('input', { class: 'form-check-input', attrs: { type: 'checkbox', id: `agents-view-${grant.id}` }, data: { focusKey: `view-${grant.id}` } });
        tick.checked = grant.see_view === true;
        tick.addEventListener('change', () => act(grant, (api) => api.seeView(grant.id, tick.checked), card));
        lines.push(h('div', { class: 'form-check small' }, tick, h('label', { class: 'form-check-label', text: 'Can see my current view', attrs: { for: `agents-view-${grant.id}` } })));
        if (grant.paused || ctx.allPaused) lines.push(h('div', { class: 'small fw-semibold', text: 'Paused: its requests are refused.' }));
        lines.push(...levelLines(grant, ctx, card));
    }
    const actions = [];
    if (grant.status === 'pending') {
        actions.push(button('Allow', () => askAllowFor(grant), { kind: 'primary', focusKey: `allow-${grant.id}` }));
        actions.push(button('Deny', () => act(grant, (api) => api.deny(grant.id), card), { focusKey: `deny-${grant.id}` }));
    } else {
        const pauseButton = button(grant.paused ? 'Resume' : 'Pause', () => act(grant, (api) => (grant.paused ? api.resume(grant.id) : api.pause(grant.id)), card), { focusKey: `pause-${grant.id}` });
        if (ctx.allPaused) { pauseButton.disabled = true; pauseButton.title = 'Resume all agents first'; }
        actions.push(pauseButton);
        actions.push(button('Revoke', async () => {
            const yes = await askInCard(card, ['Revoke access for ', framed(grant.name), '? Its token stops working now.'], 'Revoke');
            if (yes) act(grant, (api) => api.revoke(grant.id), card);
        }, { kind: 'danger', focusKey: `revoke-${grant.id}` }));
    }
    card.append(h('div', { class: 'agents-row-head' }, agentName(grant.name)), ...lines, h('div', { class: 'd-flex gap-2 mt-1' }, ...actions));
    return card;
}

/** @returns {HTMLElement[]} the section's nodes */
export function agentsSection(state, ctx) {
    const shown = (state.grants || []).filter((g) => g.status === 'pending' || g.status === 'allowed');
    return [
        h('h3', { class: 'agents-heading', text: 'Agents' }),
        ...(shown.length ? shown.map((g) => row(g, { ...ctx, policy: state.policy || {}, allPaused: !!state.paused })) : [h('p', { class: 'small text-muted', text: 'No agent is connected. Connect one below.' })]),
    ];
}

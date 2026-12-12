/**
 * The agents of every user, for the administrator (M2-CONTRACT 3b, "The administrator's list"; amendment 1).
 *
 * The Users table gains an Agents column (the count of a user's pending and allowed agents), which opens a panel above the table like
 * Access does: one line per grant, with Revoke on the live ones and nothing else. An administrator cannot allow, deny, pause, resume or
 * change a scope. Where the server has no agent interface (`GET /admin/agents` answers 404) there is no column and no empty state.
 * The agent's name is the agent's own text: set as text, in a frame that says whose words they are.
 */
import { h, setChildren } from './dom.js';
import { formatTimestamp } from './admin-format.js';
import { oneLine } from '../agents/connect-prompt.js';

/** A grant is live while it is pending or allowed. */
const isLive = (row) => !!row && (row.status === 'pending' || row.status === 'allowed');

/** The rows grouped by account name; the owner of a server without sign-in (`user: null`) is under `''`. */
export function agentsByUser(rows) {
    const by = new Map();
    for (const row of Array.isArray(rows) ? rows : []) {
        const key = typeof row.user === 'string' ? row.user : '';
        if (!by.has(key)) by.set(key, []);
        by.get(key).push(row);
    }
    return by;
}

/** The framed name: the agent chose it, so it is set as text and labelled. */
function framedName(name) {
    return h('span', { class: 'border border-secondary rounded px-1 font-monospace small', data: { agentName: '1' } },
        h('span', { class: 'text-muted me-1', text: 'AGENT' }), oneLine(name, 60));
}

/**
 * The Agents cell of the Users table.
 * @param {Object[]|undefined} rows - this user's grants
 * @param {function(): void} onOpen
 */
export function agentsCell(rows, onOpen) {
    const live = (rows || []).filter(isLive).length;
    return h('span', { class: 'text-nowrap' },
        live ? h('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary', text: String(live), onclick: onOpen, data: { action: 'agents' } }) : 'none');
}

function line(row, onAsk) {
    const used = row.last_used ? ` · last active ${formatTimestamp(row.last_used)}${row.last_address ? ` from ${oneLine(row.last_address, 60)}` : ''}` : ' · not used yet';
    const datasets = (row.datasets || []).map((d) => oneLine(d, 80)).join(', ');
    return h('li', { class: 'list-group-item d-flex flex-wrap align-items-center gap-2', data: { grant: row.id, status: row.status } },
        framedName(row.name),
        h('span', { class: 'small', text: row.status }),
        h('span', { class: 'small text-muted', text: `${row.status === 'pending' ? 'asked' : 'allowed'} ${formatTimestamp(row.created)}${used}` }),
        datasets ? h('span', { class: 'small', text: datasets }) : null,
        row.paused ? h('span', { class: 'small fw-semibold', text: 'paused' }) : null,
        isLive(row) ? h('button', { type: 'button', class: 'btn btn-sm btn-outline-danger ms-auto', text: 'Revoke', onclick: () => onAsk(row), data: { action: 'revoke-agent' } }) : null);
}

/**
 * The panel above the table.
 * @param {HTMLElement} host
 * @param {{agents: {revoke: function(string): Promise<*>}}} api
 * @param {string} username - '' for the owner of a server without sign-in
 * @param {Object[]} rows
 * @param {{toast?: function, onChange: function(): (void|Promise<void>), onClose: function(): void}} ctx
 */
export function mountAgentsPanel(host, api, username, rows, ctx) {
    let asking = null;
    const who = username || 'the owner (no sign-in)';
    const say = (message, level = 'success') => { if (ctx.toast) ctx.toast(message, level); };

    let revoking = false;

    async function revoke(row) {
        if (revoking) return;                    // a double click posts once (the second would be a 409)
        revoking = true;
        try {
            try {
                await api.agents.revoke(row.id);
                say(`Revoked ${oneLine(row.name, 60)} of ${who}.`);
            } catch (e) {
                say(`Revoke: ${(e && e.message) || 'failed'}`, 'danger');
            }
            asking = null;
            await ctx.onChange();
        } finally {
            revoking = false;
        }
    }

    function draw() {
        setChildren(host,
            h('div', { class: 'd-flex align-items-center mb-2' },
                h('h3', { class: 'h6 mb-0', text: `Agents of ${who}` }),
                h('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary ms-auto', text: 'Close', onclick: ctx.onClose })),
            rows.length ? h('ul', { class: 'list-group mb-2' }, ...rows.map((row) => line(row, (r) => { asking = r; draw(); }))) : h('p', { class: 'text-muted', text: 'No agents.' }),
            asking ? h('div', { class: 'alert alert-warning d-flex flex-wrap align-items-center gap-2', role: 'alert', id: 'agents-revoke-ask' },
                h('span', { text: `Revoke access for “${oneLine(asking.name, 60)}” of ${who}? Its token stops working now.` }),
                h('span', { class: 'ms-auto' },
                    h('button', { type: 'button', class: 'btn btn-sm btn-danger me-1', text: 'Revoke', onclick: () => revoke(asking), data: { action: 'confirm-revoke-agent' } }),
                    h('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary', text: 'Cancel', onclick: () => { asking = null; draw(); } }))) : null);
    }
    draw();
}

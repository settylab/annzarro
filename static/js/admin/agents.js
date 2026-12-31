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

/**
 * What outlasts one mounting of the panel (the Users page mounts it anew with every drawing): the grants whose Revoke is out (each with
 * whether its answer is late), those this page has revoked, the question that is open, and the list of late ones on screen. By `api`, so
 * a page holds its own.
 */
const held = new WeakMap();
function heldFor(api) {
    if (!held.has(api)) held.set(api, { out: new Map(), done: new Set(), question: null, tellLate: null });
    return held.get(api);
}

// A press is a down and an up on one element, in one place. What is built anew between them gets no click, and nothing says so: so the
// drawing an answer brings waits until no press is under way. A press counts from a down in the panel.
let pressed = false;
let waiting = [];
function releaseLater() {
    if (!pressed) return;
    pressed = false;
    setTimeout(() => { if (!pressed) { const now = waiting; waiting = []; now.forEach((go) => go()); } }, 0);          // after its click
}
function watchPresses(host) {
    const down = (event) => { if (event.type !== 'keydown' || event.key === ' ') pressed = true; };
    host.addEventListener('pointerdown', down);
    host.addEventListener('keydown', down);
    const doc = globalThis.document;
    if (doc && doc.addEventListener) for (const end of ['pointerup', 'pointercancel', 'keyup']) doc.addEventListener(end, releaseLater, true);
    // a window that loses the focus with a button or Space held hears of no release
    const view = globalThis.window;
    if (view && view.addEventListener) view.addEventListener('blur', releaseLater);
}

/** Once no press is under way in the panel. */
export function noPress() {
    return pressed ? new Promise((go) => waiting.push(go)) : Promise.resolve();
}

/** How long a Revoke may wait for its answer before the panel says that nothing is known of it. */
const LATE_MS = 2000;
const UNKNOWN = 'AnnZarro has not answered, so it is not known whether the agent is revoked. Stopping AnnZarro stops the agent; after '
    + 'starting it again, look here whether it is revoked.';
/** An answer that says nothing of the request: the connection failed, or what stands before AnnZarro gave up on it. */
const unanswered = (e) => !!e && (e.reason === 'network' || e.status === 502 || e.status === 504);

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

// A row keeps its height through a Revoke: the button stays in its place, saying what goes on, and is only unseen once it is done.
function line(row, onAsk, state) {
    const used = row.last_used ? ` · last active ${formatTimestamp(row.last_used)}${row.last_address ? ` from ${oneLine(row.last_address, 60)}` : ''}` : ' · not used yet';
    const datasets = (row.datasets || []).map((d) => oneLine(d, 80)).join(', ');
    const out = state.out.has(row.id);
    const done = state.done.has(row.id);
    const button = isLive(row) || out || done ? h('button', {
        type: 'button', class: `btn btn-sm btn-outline-danger ms-auto${done ? ' invisible' : ''}`, text: out ? 'Revoking…' : 'Revoke',
        disabled: out || done, onclick: () => onAsk(row), data: { action: out || done ? 'revoking-agent' : 'revoke-agent' } }) : null;
    return h('li', { class: 'list-group-item d-flex flex-wrap align-items-center gap-2', data: { grant: row.id, status: row.status } },
        framedName(row.name),
        h('span', { class: 'small', text: row.status }),
        h('span', { class: 'small text-muted', text: `${row.status === 'pending' ? 'asked' : 'allowed'} ${formatTimestamp(row.created)}${used}` }),
        datasets ? h('span', { class: 'small', text: datasets }) : null,
        row.paused ? h('span', { class: 'small fw-semibold', text: 'paused' }) : null,
        button);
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
    const state = heldFor(api);
    const who = username || 'the owner (no sign-in)';
    const say = (message, level = 'success') => { if (ctx.toast) ctx.toast(message, level); };
    const ask = (row) => { state.question = row && { username, id: row.id }; draw(); };
    const asked = () => (state.question && state.question.username === username && !state.out.has(state.question.id)
        ? rows.find((row) => row.id === state.question.id && isLive(row)) : undefined);
    // the last thing in the panel, so that what appears there moves no button: one line for each Revoke whose answer is late
    const lateBox = h('div', { id: 'agents-late', role: 'alert' });
    const tellLate = () => setChildren(lateBox, ...[...state.out.values()].filter((sent) => sent.late)
        .map((sent) => h('p', { class: 'small fw-semibold text-danger mt-2 mb-0', text: `${sent.name}: ${UNKNOWN}` })));
    watchPresses(host);

    // One row's Revoke never holds another's: an answer may be slow, or never come.
    async function revoke(row) {
        if (state.out.has(row.id)) return;       // a double click posts once (the second would be a 409)
        const name = oneLine(row.name, 60);
        const answer = (async () => api.agents.revoke(row.id))();          // asked first: nothing that could fail stands before it
        const sent = { late: false, name };
        state.out.set(row.id, sent);
        state.question = null;
        const timer = setTimeout(() => { sent.late = true; state.tellLate(); }, LATE_MS);
        try {
            draw();
        } catch (e) {
            console.warn('The agents could not be drawn', e);
        }
        try {
            await answer;
            state.done.add(row.id);
            say(`Revoked ${name} of ${who}.`);
        } catch (e) {
            say(unanswered(e) ? `${name}: ${UNKNOWN}` : `Revoke: ${(e && e.message) || 'failed'}`, 'danger');
        }
        clearTimeout(timer);
        state.out.delete(row.id);                // before the list is read again: what is drawn then is what it says
        state.tellLate();                        // at once: the reading of the list may hang, and "not known" would stand beside the answer
        await ctx.onChange();
    }

    function draw() {
        const asking = asked();
        setChildren(host,
            h('div', { class: 'd-flex align-items-center mb-2' },
                h('h3', { class: 'h6 mb-0', text: `Agents of ${who}` }),
                h('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary ms-auto', text: 'Close', onclick: () => { state.question = null; ctx.onClose(); } })),
            rows.length ? h('ul', { class: 'list-group mb-2' }, ...rows.map((row) => line(row, ask, state))) : h('p', { class: 'text-muted', text: 'No agents.' }),
            asking ? h('div', { class: 'alert alert-warning d-flex flex-wrap align-items-center gap-2', role: 'alert', id: 'agents-revoke-ask' },
                h('span', { text: `Revoke access for “${oneLine(asking.name, 60)}” of ${who}? Its token stops working now.` }),
                h('span', { class: 'ms-auto' },
                    h('button', { type: 'button', class: 'btn btn-sm btn-danger me-1', text: 'Revoke', onclick: () => revoke(asking), data: { action: 'confirm-revoke-agent' } }),
                    h('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary', text: 'Cancel', onclick: () => ask(null) }))) : null,
            lateBox);
        tellLate();
    }
    state.tellLate = tellLate;
    draw();
}

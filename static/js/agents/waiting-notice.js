/**
 * The one notice of what waits for the user while the Agents panel is closed (DESIGN-one-control, section 13): who, and what. Nothing in it gives an agent
 * anything: "Show" opens the panel at the card, "Later" says nothing of these agents for a while (limits.laterS). It stands in the stack of the notices, takes no
 * focus, and is read out once. An agent chooses when something waits, so it moves at most every few seconds, whatever comes and goes.
 *
 * That an agent has connected is told before all else and alone: whoever used a code of the user's must not bury that under a request. While it says so
 * the notice carries `data-stranger`, and is seen where the others are hidden (agents.css).
 */
import { h, theAgent } from './dom.js';
import { agentName } from './frame.js';
import { agentHook } from './hooks.js';
import { stack } from './proposal-notice.js';
import { isOfOpen } from './open-dataset.js';
import { waitingGuides } from './button-state.js';
import { arrivals, cameLine } from './panel-requests.js';
import { CONNECTED_HERE } from './connect-words.js';
import { enums, limits, wordsFor } from './contract.js';
import { named } from './enum-names.js';

const RENDER = named(enums.renderActive);
const CHANGE_MS = 5000;       // chosen: the least time between two changes of the notice
const READ_MS = 10000;        // contract-value-ok: chosen, the least time between two readings, not limits.drawHeartbeatS
const LOOK_MS = 500;
const TYPING_MS = 2000;
const PRESS_MS = 600;         // contract-value-ok: a finger just lifted may press again, not limits.viewResendS
const DIALOGS = '.modal.show, dialog[open]';
const ASKS = `${DIALOGS}, .session-card-ask, .delete-panel-question, #notification-container .notification-ask`;

const many = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const adds = (proposal) => ` proposes to add ${many((proposal.panels || []).length, 'panel')}.`;
const PROPOSES = wordsFor(enums.proposalModes, { replace: () => ' proposes a change to your view.', add: adds });
const KINDS = [['proposal', 'proposal'], ['render', 'drawing'], ['guide', 'guide'], ['new', 'agent']];      // enum-scan-ok: the noun the notice counts by, no status of a drawing

/** Everything that waits, the newest first: {kind, id (its card's), key, agent (grant id), name, words (behind the agent's name), at}. */
export function whatWaits(state, { told, open }) {      // export-unused-ok: held to its words by agents-waiting-notice.test.mjs
    const grants = new Map((state.grants || []).map((g) => [g.id, g]));
    const paused = (id) => !!state.paused || !!grants.get(id)?.paused;
    const row = (kind, item, words) => ({ kind, id: item.id, key: `${kind} ${item.id}`, agent: item.grant, name: item.agent, at: Date.parse(item.created) || 0,
        words: words + (isOfOpen(item, open) ? '' : ' It is for another dataset.') });
    const asked = [
        ...(state.proposals || []).filter((p) => p.status === 'pending').map((p) => row('proposal', p, PROPOSES[p.mode](p))),
        ...(state.renders || []).filter((r) => r.status === RENDER.waiting_for_user).map((r) => row('render', r, ` wants to draw ${many(r.total, 'plot')} and receive the images.`)),
        ...waitingGuides(state).map((g) => row('guide', g, ` offers a guide of ${many((g.steps || []).length, 'step')}.`)),
        ...[...grants.values()].filter((g) => g.status === 'pending').map((g) => ({ kind: 'new', id: g.id, key: `new ${g.id}`, agent: g.id, name: null, at: Date.parse(g.created) || 0,
            words: 'A new agent wants to connect. Nothing is allowed yet.' })),
    ].filter((item) => !paused(item.agent));
    const came = arrivals(state, told).filter((g) => g.connected.what === 'connected')
        .map((g) => ({ kind: 'came', id: g.id, key: `came ${cameLine(g)}`, agent: g.id, name: g.name, words: CONNECTED_HERE, at: Date.parse(g.connected.at) || 0 }));
    return [...came, ...asked].reverse().sort((a, b) => b.at - a.at);      // of two made in one moment the later in the server's order
}

/** What the notice says of `items`: the newest in full and the others by kind, or an agent that has connected, alone. */
export function noticeOf(items) {      // export-unused-ok: held to its words by agents-waiting-notice.test.mjs
    if (!items.length) return null;
    const first = items.find((item) => item.kind === 'came') || items[0];
    const all = first.kind === 'came' ? [first] : items;
    const counts = KINDS.map(([kind, word]) => [all.filter((item) => item !== first && item.kind === kind).length, kind === 'new' ? ['agent to allow', 'agents to allow'] : [word, `${word}s`]])
        .filter(([n]) => n).map(([n, word]) => `${n} ${word[n === 1 ? 0 : 1]}`);
    const rest = counts.length ? ` Also waiting: ${counts.join(', ')}.` : '';
    const who = first.name === null ? '' : theAgent(first.name).replace('the', 'The');
    const agents = [...new Set(all.filter((item) => item.kind !== 'new').map((item) => item.agent))].sort();
    const body = first.kind === 'came' ? { agents: [], came: agents, new: false } : { agents, came: [], new: all.some((item) => item.kind === 'new') };
    return { first, items: all, body, text: `${who}${first.words}${rest}`, nodes: () => [first.name === null ? '' : agentName(first.name), `${first.words}${rest}`],
        sign: JSON.stringify([first.key, first.words, rest, body]) };
}

const LATER = `${Math.round(limits.laterS / 60)} minutes`;      // contract-value-ok: the seconds of a minute
const laterTitle = (notice) => (notice.first.kind === 'came' ? `No notice about this for ${LATER}, or until you open Agents. The message still waits there.`
    : `No notice about these agents for ${LATER}, or until you open Agents. They still wait there.`);
/** What of `item` a Later quiets: all agents to allow are one. */
const quietKey = (item) => (item.kind === 'new' ? 'new' : `${item.kind === 'came' ? 'came' : 'agents'} ${item.agent}`);
const quietNow = (quiet = {}) => new Set([...(quiet.agents || []).map((id) => `agents ${id}`), ...(quiet.came || []).map((id) => `came ${id}`), ...(quiet.new ? ['new'] : [])]);
const editable = (el) => !!el && !!el.closest && !!el.closest('input, select, textarea, [contenteditable="true"]');

/**
 * @param {{host: Function, openDataset: () => string|null, told: object, trying: (id: string) => boolean, panelOpen: () => boolean, show: (item: object) => void,
 *   later: (body: object) => Promise, endLater: () => Promise, now: () => number, setTimer: Function, target: EventTarget}} env - trying: a proposal that is about to be
 *   applied without a press
 */
export function createWaitingNotice(env) {
    const { host, now, setTimer } = env;
    const arrived = new Set();
    const seen = new Set();         // what stood in the open panel: no longer new here
    const sending = new Set();      // quiet from the press on, until the server's state says so
    let latest = null, begun = false;
    let shown = null;               // {notice, handle, line, el, pressed}
    let changedAt = -Infinity, readAt = -Infinity, read = '', timer = null, voice = null;
    let typedAt = -Infinity, pressAt = -Infinity;

    for (const type of ['pointerdown', 'pointerup']) env.target.addEventListener(type, () => { pressAt = now(); }, true);
    for (const type of ['keydown', 'input']) env.target.addEventListener(type, (event) => { if (editable(event.target)) typedAt = now(); }, true);

    const free = (notice) => now() - changedAt >= CHANGE_MS && (notice.first.kind === 'came' || now() - typedAt >= TYPING_MS) && now() - pressAt >= PRESS_MS
        && !document.querySelector(notice.first.kind === 'came' ? DIALOGS : ASKS);
    const lookAgain = () => { if (timer === null) timer = setTimer(() => { timer = null; paint(); }, LOOK_MS); };

    function take() {
        if (!shown) return;
        const { handle } = shown;
        shown = null;
        changedAt = now();
        handle.cancel?.();
    }

    async function quieten({ body, items }) {
        const keys = items.map(quietKey);
        for (const key of keys) sending.add(key);
        try { await env.later(body); } catch (error) { console.warn('Later was not kept:', error); }
        for (const key of keys) sending.delete(key);
        paint();
    }

    function raise() {
        const box = { handle: {}, line: h('div', { class: 'agents-waiting-line' }), pressed: null };
        const began = () => { box.pressed = box.notice; };
        box.done = host().ask('Agents', '', [{ key: 'show', label: 'Show', primary: true }, { key: 'later', label: 'Later' }],
            { type: 'info', handle: box.handle, focus: '', into: stack(), detail: box.line });
        box.el = box.line.closest('.notification');
        for (const [name, value] of [['role', 'group'], ['aria-label', 'What waits for you from agents']]) box.el?.setAttribute(name, value);
        for (const type of ['pointerdown', 'keydown']) box.el?.addEventListener(type, began, true);
        for (const type of ['pointerup', 'keyup']) box.el?.addEventListener(type, () => setTimer(() => { box.pressed = null; }, PRESS_MS), true);
        box.done.then((choice) => {
            if (shown !== box) return;              // taken down by the page
            shown = null;
            changedAt = now();
            const about = box.pressed || box.notice;      // what stood in it as the press began
            if (choice === 'show') env.show(about.first);
            else if (!box.handle.withdrawn) quieten(about);
            paint();
        });
        return box;
    }

    /** Read out once, politely, when it can be seen. */
    function readOut() {
        const { notice, el } = shown;
        if (notice.text === read || now() - readAt < READ_MS || (el?.getClientRects && !el.getClientRects().length)) return;
        if (!voice) voice = document.body.appendChild(h('div', { class: 'visually-hidden', attrs: { role: 'status', 'aria-live': 'polite', id: 'agents-notice-voice' } }));
        voice.textContent = notice.text;
        read = notice.text;
        readAt = now();
    }

    /** Beside a preview the notice of an agent that connected stands above the bar and its buttons. */
    function standClear() {
        const bar = document.querySelector('#agents-preview-bar');
        const top = bar?.getBoundingClientRect?.().top;
        const bottom = top > 0 ? `${Math.round(globalThis.innerHeight - top + 8)}px` : '';
        if (stack().style.bottom !== bottom) stack().style.bottom = bottom;
    }

    function paint() {
        if (!latest || !host()) return;
        const all = whatWaits(latest, { told: env.told, open: env.openDataset() });
        if (env.panelOpen()) {
            for (const item of all) seen.add(item.key);
            take();
            return;
        }
        const quiet = quietNow(latest.quiet);
        const notice = noticeOf(all.filter((item) => !seen.has(item.key) && !quiet.has(quietKey(item)) && !sending.has(quietKey(item)) && !(item.kind === 'proposal' && env.trying(item.id))));
        if (!notice) { take(); return; }
        if (notice.sign !== shown?.notice.sign && free(notice)) {
            shown = shown || raise();
            shown.notice = notice;
            shown.line.replaceChildren(...notice.nodes());
            shown.el?.toggleAttribute('data-stranger', notice.first.kind === 'came');
            const later = shown.el?.querySelector('[data-action="later"]');
            if (later) later.title = laterTitle(notice);
            changedAt = now();
        }
        if (shown) { standClear(); readOut(); }
        lookAgain();
    }

    return {
        onState(state) {
            latest = state;
            for (const proposal of state.proposals || []) {
                if (arrived.has(proposal.id)) continue;
                arrived.add(proposal.id);
                agentHook('proposalArrived')?.(proposal, !begun);
            }
            begun = true;
            paint();
        },
        paint,
        /** The panel was opened or closed: opened, it shows what waits, and what was quiet is told again from then on. */
        panelTurned(open) {
            if (open && latest && quietNow(latest.quiet).size) env.endLater().catch((error) => console.warn('Later did not end:', error));
            paint();
        },
        clear() { latest = null; take(); },
    };
}

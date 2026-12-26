/**
 * The Agents side panel (amendment 1 "The button and the panel"): a shell that holds the sections, opens from the button, closes with
 * Escape or its close button, and repaints a section only when what it shows changed (the state arrives every 2 seconds).
 *
 * Above the parts, always in sight: the owner warning, a running drawing with Cancel, Pause all and Revoke all. Then three parts (tabs):
 *   For you   what waits for the user (its count stands at the part), the codes the user pasted, what was drawn
 *   Agents    the connected ones with their rights, then Connect another agent, folded: the request code, and on a hosted https site the way
 *             without the annzarro program
 *   Activity
 * The part changes only by the user's press. What waits is counted in every part, on the button and on the strip the panel folds to.
 * In a wide window the view makes room for the panel, or for the strip (agents.css, `data-agents-room` of the body).
 */
import { h, button, repaint, clock } from './dom.js';
import { agentsSection } from './panel-agents.js';
import { waitingSection, drawingSection, drawnSection } from './panel-waiting.js';
import { createConnectSection } from './panel-connect.js';
import { createGiveSection } from './panel-give.js';
import { requestsSection, messageCount } from './panel-requests.js';
import { waitingCount, waitingWords } from './button-state.js';
import { NEW_KEY, VISITORS_AGENTS, VISITORS_MAY } from './connect-words.js';
import { canMakeKey } from './api.js';
import { createActivitySection } from './panel-activity.js';
import { GUIDE_URL } from './facts.js';
import { dialogNote, askInCard } from '../ui/card-dialog.js';
import { UNLOCK_WORDS } from './unlock-dialog.js';

const OWNER_WARNING = 'This AnnZarro has no sign-in. Other users of this machine can open it and see its data.';
const OWNER_WARNING_TAIL = 'Agents work only in a browser tab you unlocked.';
const PARTS = { you: 'For you', agents: 'Agents', activity: 'Activity' };
/** The part of a section; one that is not here stands above the parts. */
const PART_OF = { waiting: 'you', requests: 'you', drawn: 'you', agents: 'agents' };

/**
 * @param {object} ctx - {api, act (an agent's or a drawing's id, or 'all'; the call), askAllowFor, draw, decline, cancel, instance, dataset, lock, onChanged, onClose}
 */
export function createPanel(ctx) {
    let state = null;
    let said = null;             // {place, text, host}: why the user's last decision is not what is shown
    const sigs = {};
    const stills = {};           // the same without the time of an agent's last request
    const root = h('aside', { class: 'agents-panel', attrs: { id: 'agents-panel', role: 'complementary', 'aria-label': 'Agents', hidden: true, tabindex: '-1' } });
    const warning = h('div', { class: 'agents-warning', attrs: { hidden: true, id: 'agents-owner-warning' } });
    const lockButton = button('Lock', () => ctx.lock(), { focusKey: 'lock', attrs: { title: 'Lock this page again: it needs a new key to use agents' } });
    lockButton.hidden = true;
    // whoever started this AnnZarro and went on as a visitor can still unlock the page
    const unlockButton = button('Unlock\u2026', () => ctx.unlock(), { focusKey: 'unlock-here' });
    unlockButton.hidden = true;
    const visiting = h('p', { class: 'small', text: VISITORS_AGENTS, attrs: { hidden: true } });
    // why there is a lock at all, and who can change that (the unlock dialog says the same)
    const locks = h('div', { class: 'small text-muted agents-why-locks', attrs: { hidden: true } }, h('p', { class: 'mb-1', text: UNLOCK_WORDS.signIn }), h('details', {}, h('summary', { text: 'Who can change that' }), h('p', { class: 'mb-0', text: UNLOCK_WORDS.settings })));
    const header = h('div', { class: 'agents-panel-head' }, h('h2', { class: 'fs-5 mb-0 flex-grow-1', text: 'Agents' }), lockButton, unlockButton,
        button('Fold', () => fold(), { focusKey: 'fold', attrs: { title: 'Fold the panel to a narrow strip' } }),
        h('button', { class: 'btn-close', attrs: { type: 'button', 'aria-label': 'Close the Agents panel' }, on: { click: () => close() } }));
    const foot = h('div', { class: 'agents-foot d-flex gap-2 flex-wrap' });
    const hosts = { drawing: h('div'), waiting: h('div'), requests: h('div'), agents: h('div'), drawn: h('div'), foot };
    const connect = createConnectSection({ api: ctx.api, getState: () => state, instance: ctx.instance, dataset: ctx.dataset, onChanged: ctx.onChanged });
    const give = createGiveSection({ api: ctx.api, getState: () => state, instance: ctx.instance, isOpen: () => !root.hidden, paste: ctx.paste, hasDataset: () => !ctx.openPath || !!ctx.openPath() });
    const older = h('details', { class: 'agents-older' }, h('summary', { class: 'small', text: 'Other ways to connect' }),
        h('p', { class: 'small text-muted mb-1', text: 'For a program that speaks MCP itself, where the annzarro program is not installed.' }), connect.el);
    const activity = createActivitySection({ api: ctx.api, getState: () => state });
    const anotherTitle = h('h3', { class: 'agents-heading d-inline-block' });
    const another = h('details', { class: 'agents-another' }, h('summary', {}, anotherTitle), give.el, older);
    const contents = { you: [hosts.waiting, hosts.requests, hosts.drawn], agents: [hosts.agents, another], activity: [activity.el] };
    let shown = 'you';
    const tabs = {};
    const panes = {};
    for (const [part, label] of Object.entries(PARTS)) {
        const first = part === shown;
        tabs[part] = h('button', { class: `nav-link${first ? ' active' : ''}`, text: label, data: { part }, attrs: { type: 'button', role: 'tab', id: `agents-tab-${part}`,
            'data-bs-toggle': 'tab', 'data-bs-target': `#agents-pane-${part}`, 'aria-controls': `agents-pane-${part}`, 'aria-selected': String(first) } });
        panes[part] = h('div', { class: `tab-pane${first ? ' active' : ''}`, attrs: { id: `agents-pane-${part}`, role: 'tabpanel', 'aria-labelledby': `agents-tab-${part}`, tabindex: '0' } }, ...contents[part]);
    }
    const tablist = h('ul', { class: 'nav nav-tabs agents-tabs', attrs: { role: 'tablist', 'aria-label': 'Agents' } },
        ...Object.values(tabs).map((tab) => h('li', { class: 'nav-item', attrs: { role: 'presentation' } }, tab)));
    tablist.addEventListener('shown.bs.tab', (event) => { shown = event.target.dataset.part; paintCount(); });
    const waitsText = h('span', { class: 'flex-grow-1' });
    const waits = h('div', { class: 'agents-waits', attrs: { hidden: true } }, waitsText,
        button('Show', () => { showPart('you'); hosts.waiting.querySelector('.agents-heading').focus(); }, { kind: 'primary', focusKey: 'show-waiting' }));
    root.append(header, warning, visiting, locks, hosts.drawing, foot, tablist, waits, h('div', { class: 'tab-content' }, ...Object.values(panes)));
    const stripCount = h('span', { class: 'agents-strip-count' });
    const strip = h('button', { class: 'agents-strip', attrs: { type: 'button', id: 'agents-strip', hidden: true, 'aria-controls': 'agents-panel', 'aria-expanded': 'false' }, on: { click: () => open() } },
        stripCount, h('span', { text: 'Agents' }));
    const keys = typeof window === 'undefined' ? document : window;      // Node tests have no window
    // Escape closes the panel wherever the focus is, except where Escape means something else: a dialog, an open menu, a field outside it
    const onEscape = (e) => {
        if (e.key !== 'Escape' || e.defaultPrevented || document.querySelector('.modal.show, .dropdown-menu.show')) return;
        // a dialog's own Escape: it has already dropped its `show` class by the time the key gets here
        if (e.target && e.target.closest && e.target.closest('.modal')) return;
        if (e.target && e.target.closest && !root.contains(e.target) && e.target.closest('input, select, textarea, [contenteditable="true"]')) return;
        e.stopPropagation();
        close();
    };
    document.body.append(root, strip);
    // the arrow keys of the tabs are Bootstrap's, as in Dataset information
    for (const tab of Object.values(tabs)) globalThis.bootstrap.Tab.getOrCreateInstance(tab);

    function showPart(part) {
        if (part !== shown) globalThis.bootstrap.Tab.getOrCreateInstance(tabs[part]).show();
    }

    /** How much waits for the user, at the part, in the other two, and on the strip. */
    function paintCount() {
        const messages = state && ctx.told ? messageCount(state, ctx.told) : 0;
        const n = state ? waitingCount(state, messages) : 0;
        const words = n ? `${waitingWords(state, messages)} for you.` : '';
        const label = n ? `${PARTS.you} (${n})` : PARTS.you;
        if (tabs.you.textContent !== label) tabs.you.textContent = label;
        const held = waits.contains(document.activeElement);
        waitsText.textContent = words;
        waits.hidden = !n || shown === 'you';
        if (held && waits.hidden && !root.hidden && shown !== 'you') tabs[shown].focus({ preventScroll: true });
        stripCount.textContent = n ? String(n) : '';
        const title = `Agents: unfold the panel${n ? `. ${words}` : ''}`;
        strip.title = title;
        strip.setAttribute('aria-label', title);
    }

    function section(name, host, slice, build) {
        const sig = JSON.stringify(slice);
        if (sigs[name] === sig) return;
        // an agent at work changes its own row all the time: a question the user is reading in it stays until something else changes
        const still = JSON.stringify(slice, (key, value) => (key === 'last_used' || key === 'last_address' ? undefined : value));
        if (host.querySelector('.session-card-ask') && stills[name] === still) return;
        stills[name] = still;
        sigs[name] = sig;
        repaint(host, build);
        if (said && said.place.name === name) saySo();
    }

    const inSight = (name) => !PART_OF[name] || PART_OF[name] === shown;
    const itemsOf = (host) => [...host.querySelectorAll('[data-grant], [data-render]')];
    /** The sentence stands in the row or card it is about, else (the card is gone, or it is about all agents) at the end of its section. */
    function saySo() {
        const { name, id } = said.place;
        said.host = itemsOf(hosts[name]).find((n) => n.dataset.grant === id || n.dataset.render === id) || hosts[name].appendChild(h('div', { class: 'w-100' }));
        dialogNote(said.host, said.text);
    }
    /** Say why the user's last decision is not what is shown, until the next one; no text takes the sentence back. */
    function say(place, text) {
        if (text && place && !inSight(place.name)) place = { name: 'foot', at: -1, id: place.id };      // the user went to another part meanwhile
        if (said) dialogNote(said.host, '');
        said = text ? { place, text } : null;
        if (!said || !state) return;
        for (const name of ['waiting', 'requests', 'agents', 'foot']) delete sigs[name];      // a control may still show the choice that did not count
        refresh(state);
    }

    function paintFoot() {
        const { version, paused } = state;
        const grants = (state.grants || []).filter((g) => g.status === 'allowed' || g.status === 'pending');
        const some = grants.length + (state.requests || []).filter((r) => r.ended === null).length;       // Pause all takes back a pasted request too
        const unlocked = state.owner && !(state.policy && state.policy.reach && state.policy.reach.desktop) ? state.owner.expires : null;
        section('foot', foot, [state.paused, state.version, grants.length, some, unlocked, state.visitor], () => {
            const pause = button(state.paused ? 'Resume all agents' : 'Pause all agents', () => ctx.act('all', (api) => api.pauseAll(!paused, paused ? version : undefined)), { focusKey: 'pause-all' });
            const revoke = button('Revoke all', () => ctx.revokeAll(), { kind: 'danger', focusKey: 'revoke-all' });
            pause.disabled = !some;
            revoke.disabled = !grants.length;
            // the date is always said: a time alone would read as today's
            const until = unlocked && h('p', { class: 'small text-muted w-100 mb-0 agents-unlocked-until', text: `This page stays unlocked until ${clock(unlocked, new Date(0))}.` });
            // without sign-in the page is the owner's; whose press it is with sign-in is the route's to say
            const newKey = (ctx.canMakeKey ?? canMakeKey) && state.login === false && !state.visitor ? button('New key\u2026', async () => {
                if (await askInCard(foot, NEW_KEY, 'Make a new key')) await ctx.act('all', (api) => api.newKey());
            }, { kind: 'danger', focusKey: 'new-key' }) : null;
            return [until, pause, revoke, newKey];
        });
    }

    /** The row or card that holds the keyboard focus. */
    function focused() {
        const active = document.activeElement;
        const item = active && active !== root && root.contains(active) && active.closest && active.closest('[data-grant], [data-render]');
        return item ? placeOf(item.dataset.grant || item.dataset.render) : null;
    }

    function refresh(next) {
        state = next;
        const held = focused();
        warning.hidden = !state.owner_warning;
        if (state.owner_warning && !warning.firstChild) {
            warning.append(h('strong', { text: OWNER_WARNING }), ' ', state.policy && state.policy.visitors ? VISITORS_MAY : OWNER_WARNING_TAIL, ' ',
                h('a', { text: 'Learn more', attrs: { href: GUIDE_URL, target: '_blank', rel: 'noopener noreferrer' } }));
        }
        locks.hidden = state.login !== false || !!(state.policy && state.policy.reach && state.policy.reach.desktop);
        // a visitor has no Lock, and connects an agent by a request code alone
        visiting.hidden = !state.visitor;
        unlockButton.hidden = !state.visitor || !ctx.canUnlock();
        older.hidden = !!state.visitor || !(state.policy && state.policy.reach && state.policy.reach.hosted);
        lockButton.hidden = !!state.visitor || state.login !== false || !!(state.policy && state.policy.reach && state.policy.reach.desktop);
        const context = { ...ctx, names: state.dataset_names };
        section('drawing', hosts.drawing, [state.renders, state.dataset_names], () => drawingSection(state, context));
        section('waiting', hosts.waiting, [ctx.toldKey ? ctx.toldKey() : 0, state.grants && state.grants.filter((g) => g.status === 'pending' || (state.renders || []).some((r) => r.grant === g.id)),
            (state.grants || []).filter((g) => g.connected).map((g) => [g.id, g.name, g.status, g.page, g.way, g.connected, g.same_name_as, g.agent_calls]), state.dataset_names, state.renders, state.proposals, ctx.proposalsKey(), state.guides, ctx.guidesKey ? ctx.guidesKey() : null, state.dataset_names], () => waitingSection(state, context));
        section('requests', hosts.requests, [ctx.toldKey ? ctx.toldKey() : 0, state.requests], () => (ctx.told ? requestsSection(state, context) : []));
        const openPath = ctx.openPath ? ctx.openPath() : null;
        section('agents', hosts.agents, [state.grants, state.policy, state.paused, state.dataset_names, openPath], () => agentsSection(state, { ...context, openPath }));
        section('drawn', hosts.drawn, [state.drawn, state.dataset_names], () => drawnSection(state, context));
        const connectSig = JSON.stringify([state.pairing, state.policy]);
        if (sigs.connect !== connectSig) { sigs.connect = connectSig; connect.refresh(); }
        const connected = (state.grants || []).some((g) => g.status === 'allowed');
        anotherTitle.textContent = connected ? 'Connect another agent' : 'Connect an agent';
        paintCount();
        if (awaited) findRequest();
        give.refresh();
        activity.refresh();
        paintFoot();
        focusAfter(held);       // the card may be gone: a request whose agent came is another card now
    }

    /** The server was asked and nothing changed there; a dataset may have been opened here. */
    const looked = () => { if (!root.hidden) give.refresh(); };

    /** Beside the view the panel starts where the view does; over it, below the header's buttons, so that the Agents button stays reachable. */
    function setTop() {
        const view = document.getElementById('tile-container');
        const anchor = document.getElementById('btn-agents');
        const beside = view && globalThis.matchMedia('(min-width: 64rem)').matches;
        const top = view ? `${view.getBoundingClientRect().top}px` : '0';
        root.style.top = beside || !anchor ? top : `${Math.ceil(anchor.getBoundingClientRect().bottom + 6)}px`;
        strip.style.top = top;
    }
    // the header above may take another line, and the window another width: both change the view's size
    const sized = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(setTop);

    /** The panel, the strip or neither, and the room the view leaves for it. */
    function place(what) {
        root.hidden = what !== 'panel';
        strip.hidden = what !== 'strip';
        if (what) document.body.dataset.agentsRoom = what; else delete document.body.dataset.agentsRoom;
        const view = document.getElementById('tile-container');
        if (sized && view) { if (what) sized.observe(view); else sized.disconnect(); }
        if (what) setTop();
    }

    /** Opening ends at what waits for the user, if anything does. */
    function showWaiting() {
        if (!state || !waitingCount(state, ctx.told ? messageCount(state, ctx.told) : 0)) return;
        showPart('you');
        // in a low window (a large zoom) what stands above the parts would push the first card out of sight
        const first = panes.you.querySelector('.agents-card');
        if (first && first.scrollIntoView) first.scrollIntoView({ block: 'nearest' });
    }

    /** The server has answered the question the opening asked: it may name an agent that asked a moment ago. Unless the user went on by a press or a key. */
    const opened = () => { if (!root.hidden && untouched) showWaiting(); };
    let untouched = false;      // not told by the focus: Safari gives a pressed button none
    for (const type of ['pointerdown', 'click', 'keydown']) root.addEventListener(type, () => { untouched = false; }, true);

    let opener = null;
    function open() {
        if (root.hidden && strip.hidden) opener = document.activeElement;
        if (state) {
            const connected = (state.grants || []).some((g) => g.status === 'allowed');
            if (root.hidden) another.open = !connected;
            if (!connected) showPart('agents');
        }
        place('panel');
        untouched = true;
        if (state) refresh(state);
        root.focus({ preventScroll: true });
        showWaiting();
        // on the window: every listener on the document has had the key by then, whenever it was added
        keys.addEventListener('keydown', onEscape);
        ctx.onOpen && ctx.onOpen(true);
    }
    function leave(what) {
        place(what);
        give.forget();
        say(null);
        keys.removeEventListener('keydown', onEscape);
        ctx.onOpen && ctx.onOpen(false);
    }
    function close() {
        leave(null);
        if (opener && opener.focus) opener.focus();
    }
    /** Fold an open panel to the strip, which holds the count; `open` unfolds it. The focus goes along only if the panel had it. */
    function fold() {
        if (root.hidden) return;
        const held = root.contains(document.activeElement);
        leave('strip');
        if (held) strip.focus({ preventScroll: true });
    }
    /** Open the panel at a proposal's card (the notice's Review). */
    function review(proposalId) {
        open();
        untouched = false;      // the user said which card
        showPart('you');
        const card = [...root.querySelectorAll('[data-proposal]')].find((el) => el.dataset.proposal === proposalId);
        if (card) card.scrollIntoView({ block: 'nearest' });
    }
    /** Where a decision about to be taken stands: the section and the place of the card or row of `id` (a grant's or a drawing's). */
    function placeOf(id) {
        if (id === 'all') return { name: 'foot', at: -1, id };
        for (const name of ['waiting', 'requests', 'agents']) {
            const items = itemsOf(hosts[name]);
            const at = items.findIndex((n) => n.dataset.grant === id || n.dataset.render === id);
            if (at >= 0) return { name, at, id };
        }
        return id ? { name: 'foot', at: -1, id } : null;       // no row or card of its own (Cancel): above the parts, where it is always seen
    }

    /** After a change is drawn: keep the focus in the part that is shown. The same agent's card or row if it has one there, else the next one, else a heading. */
    function focusAfter(place) {
        if (!place || root.hidden) return;
        const active = document.activeElement;
        if (active && active !== document.body && root.contains(active)) return;
        const row = place.id && ['waiting', 'agents'].filter(inSight).flatMap((name) => itemsOf(hosts[name])).find((n) => n.dataset.grant === place.id);
        const host = inSight(place.name) ? hosts[place.name] : panes[shown];
        const items = itemsOf(host);
        const target = row || items[Math.min(place.at, items.length - 1)] || host.querySelector('.agents-heading') || (shown === 'activity' ? tabs[shown] : panes[shown].querySelector('.agents-heading'));
        target.focus({ preventScroll: true });
        if (target.scrollIntoView) target.scrollIntoView({ block: 'nearest' });       // the sections above it may have changed their height
    }
    /** The card of a request that was just pasted: there the user sees that it waits. It may come with a later answer. */
    let awaited = null;
    function showRequest(id) {
        if (root.hidden) return;
        awaited = id;
        showPart('you');
        findRequest();
    }
    function findRequest() {
        if (root.hidden || shown !== 'you') awaited = null;
        const card = awaited && itemsOf(hosts.requests).find((n) => n.dataset.grant === awaited);
        if (!card) return;
        awaited = null;
        card.focus({ preventScroll: true });
        card.scrollIntoView({ block: 'nearest' });
    }
    return { el: root, showRequest, refresh, looked, say, review, open, close, fold, opened, placeOf, focusAfter, isOpen: () => !root.hidden };
}

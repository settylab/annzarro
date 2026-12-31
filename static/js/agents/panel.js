/**
 * The Agents side panel (amendment 1 "The button and the panel"): a shell that holds the sections, opens from the button, closes with
 * Escape or its close button, and repaints a section only when what it shows changed (the state arrives every 2 seconds).
 *
 * Above the parts, always in sight: the owner warning, a running drawing with Cancel, Pause all and Revoke all. Then three parts (tabs):
 *   For you   what waits for the user (its count stands at the part), the codes the user pasted, what was drawn
 *   Agents    the connected ones with their rights, then Connect another agent, folded: the request code, and on a hosted https site the way
 *             without the annzarro program
 *   Activity
 * The part changes only by the user's press. What waits is counted in every part and on the button, which opens and closes the panel.
 * In a wide window the view makes room for the panel (agents.css, `data-agents-room` of the body).
 */
import { guardPresses } from './press-guard.js';
import { createBelow } from './panel-below.js';
import { createNoticesAside } from './panel-notices.js';
import { createPauseButtons, NO_ANSWER } from './pause-button.js';
import { cardKey, createPlaces } from './card-places.js';
import { h, button, repaint, clock } from './dom.js';
import { createKeptEnd, createRowPlaces } from './panel-rows.js';
import { bring, createSight, keepRoomAbove } from './panel-sight.js';
import { agentsSection } from './panel-agents.js';
import { waitingSection, drawingSection, drawnSection } from './panel-waiting.js';
import { showSetting } from './show-setting.js';
import { createConnectSection } from './panel-connect.js';
import { createGiveSection } from './panel-give.js';
import { requestsSection, messageCount, elsewhere, arrivals } from './panel-requests.js';
import { agentName } from './frame.js';
import { waitingCount, waitingWords } from './button-state.js';
import { CONNECTED_HERE, LOCK_LEAVES, NEW_KEY, NOT_VISITORS, QUESTION_GONE, REQUEST_GONE, REVOKE_VISITORS, STOP_QUESTION_GONE, VISITORS_AGENTS, VISITORS_MAY, revokeVisitors } from './connect-words.js';
import { canMakeKey } from './api.js';
import { createActivitySection } from './panel-activity.js';
import { GUIDE_URL, offersOtherWays } from './facts.js';
import { dialogNote, askInCard, leaveQuestions } from '../ui/card-dialog.js';
import { UNLOCK_WORDS } from './unlock-dialog.js';
import { createStopLine } from './stop-line.js';
import { inOrder } from './proposal-check.js';
import { underHand } from './hand.js';

const OWNER_WARNING = 'This AnnZarro has no sign-in: other users of this machine can open it and see its data.';
const NOT_ALL_DRAWN = 'A part of this panel could not be drawn. Reload the page.';
const OWNER_WARNING_TAIL = 'Agents work only in a browser tab you unlocked.';
const SHOW = 'Show', REVIEW = 'Review…';      // what the line of what waits offers
const PARTS = { you: 'For you', agents: 'Agents', activity: 'Activity' };
/** Of a row without what no question is about: when it was last used and from where (its `connected` says that again), and whether it is of the open dataset, where its agent is gone or it is not.
 * A question in a card of "For you" would be about that too: were one asked there, `is_open` would have to count again. */
export function withoutPassing(key, value) {      // export-unused-ok: asked by its Node test (agents-passing.test.mjs)
    if (key === 'connected' && value) return { ...value, address: undefined };
    const gone = this.status !== 'allowed';
    return key === 'last_used' || key === 'last_address' || (key === 'is_open' && gone) || (key === 'held_against' && (gone || !this.is_open)) ? undefined : value;
}
/** The part of a section; one that is not here stands above the parts. */
const PART_OF = { waiting: 'you', requests: 'you', drawn: 'you', agents: 'agents' };

const LOW_REM = 24;      // contract-value-ok: chosen, its head and the parts' names, a card, and a line in its foot

/**
 * @param {object} ctx - {api, act (an agent's or a drawing's id, or 'all'; the call), askAllowFor, draw, decline, cancel, instance, dataset, lock, onChanged, onClose}
 */
export function createPanel(ctx) {
    let state = null;
    let said = null;             // {place, text, host}: why the user's last decision is not what is shown
    const sigs = {};
    const places = createPlaces();
    const stills = {};           // the same without the time of an agent's last request
    const root = h('aside', { class: 'agents-panel', attrs: { id: 'agents-panel', role: 'complementary', 'aria-label': 'Agents', hidden: true, tabindex: '-1' } });
    const warning = h('div', { class: 'agents-warning', attrs: { hidden: true, id: 'agents-owner-warning' } });
    const lockButton = button('Lock', () => ctx.lock(), { focusKey: 'lock', attrs: { 'data-stops': '', title: `Locks every page of yours and ends “Without asking, this agent may…” for all your agents. ${LOCK_LEAVES}` } });
    lockButton.hidden = true;
    /** Lock was pressed and the server has not answered yet. */
    const locking = (on) => { lockButton.textContent = on ? 'Locking\u2026' : 'Lock'; };
    // whoever started this AnnZarro and went on as a visitor can still unlock the page
    const unlockButton = button('Unlock\u2026', () => ctx.unlock(), { focusKey: 'unlock-here' });
    unlockButton.hidden = true;
    const visiting = h('p', { class: 'small', text: VISITORS_AGENTS, attrs: { hidden: true } });
    // why there is a lock at all, and who can change that (the unlock dialog says the same)
    const whyLocks = () => [h('p', { class: 'mb-1', text: UNLOCK_WORDS.signIn }), h('p', { class: 'mb-1', text: UNLOCK_WORDS.settings })];
    const locks = h('details', { class: 'small text-muted agents-why-locks', attrs: { hidden: true } }, h('summary', { text: 'Why pages are locked' }), ...whyLocks());
    const stops = createStopLine((words) => ctx.stopUnanswered?.(words), () => ctx.stopTurned?.(), (paint) => below.say(notYet, paint));
    const notYet = h('div', {}, stops.notYet);
    const notAll = h('div', { class: 'agents-not-drawn', attrs: { role: 'alert', hidden: true } }), notDrawn = h('div', {}, notAll);
    ctx.api.watchStops?.(stops.begin);
    const all = h('div', { class: 'agents-all', attrs: { role: 'group', tabindex: '-1' } });      // the stop for all, in the head: in sight in every part, however far the user has scrolled
    const header = h('div', { class: 'agents-panel-head' }, h('div', { class: 'agents-title' }, h('h2', { class: 'fs-5 mb-0', text: 'Agents' }), stops.doing), lockButton, unlockButton,
        h('button', { class: 'btn-close', attrs: { type: 'button', 'aria-label': 'Close the Agents panel' }, on: { click: () => close() } }), all);
    const foot = h('div', { class: 'agents-foot d-flex gap-2 flex-wrap', attrs: { role: 'group', tabindex: '-1' } });
    const hosts = { drawing: h('div', { class: 'agents-drawings' }), waiting: h('div'), requests: h('div'), agents: h('div'), drawn: h('div'), foot, aside: h('div', { class: 'agents-aside' }) };
    const rowPlaces = createRowPlaces(hosts.agents, [all, foot], root), sight = createSight(root);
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
    tablist.addEventListener('shown.bs.tab', (event) => { shown = event.target.dataset.part; end.forget(); if (state) moveOn(); paintCount(); });
    const waitsText = h('span', { class: 'flex-grow-1' });
    let asks = null;             // the id of the one agent that waits to connect, whose question the line's button opens; null: the button shows what waits
    const answer = button(SHOW, () => {
        const one = asks, about = one || stranger?.id;      // as the press found it: showing the part repaints the line
        showPart('you');
        ((about && cardOf('grant', about)) || hosts.waiting.querySelector('.agents-heading')).focus();
        const row = one && (state?.grants || []).find((g) => g.id === one && g.status === 'pending');      // as it stands now
        if (row) ctx.askAllowFor(row); else if (one) say(placeOf(one), REQUEST_GONE);
    }, { kind: 'primary', focusKey: 'show-waiting' });
    const waits = h('div', { class: 'agents-waits', attrs: { hidden: true } }, waitsText, answer);
    answer.addEventListener('blur', () => paintCount());
    // told before the move that led away; a finger's comes before its click, so there the word stays
    answer.addEventListener('pointerleave', (event) => { if (event.pointerType === 'mouse') paintCount(true); });
    let stranger = null;         // the agent that connected last, until the user has said whether it is theirs: told in every part
    const waitsLine = h('div', {}, waits);
    const below = createBelow(root, notYet, notDrawn, waitsLine, hosts.drawing, hosts.aside);
    const content = h('div', { class: 'tab-content' }, ...Object.values(panes)), end = createKeptEnd(root, content);
    root.append(header, warning, visiting, locks, foot, tablist, below.el, content);
    keepRoomAbove(root, header, tablist);
    guardPresses(root, panes.you, panes.agents);
    // a press on a card that the guard lets through is the user's answer to it, but for those that only look
    panes.you.addEventListener('click', (event) => {
        const pressed = event.target.closest('button'), card = pressed && pressed.closest('.agents-card');
        if (card && !/^(preview|review|may)-/.test(pressed.dataset.focusKey || '')) places.answered(cardKey(card));
    }, true);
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
    document.body.append(root);
    // the arrow keys of the tabs are Bootstrap's, as in Dataset information
    for (const tab of Object.values(tabs)) globalThis.bootstrap.Tab.getOrCreateInstance(tab);

    const pauses = createPauseButtons((about) => say(placeOf(about), NO_ANSWER));

    const pauseButton = (it) => pauses.make({ ...it, stop: () => { places.stopped(it.about); return it.stop(); } });

    function showPart(part) {
        if (part !== shown) globalThis.bootstrap.Tab.getOrCreateInstance(tabs[part]).show();
    }

    const cardOf = (mark, id) => [...panes.you.querySelectorAll(`[data-${mark}]`)].find((el) => el.dataset[mark] === id);

    /** How much waits for the user, at the part and in the other two. `off`: the mouse has just left the line's button. */
    function paintCount(off = false) {
        const messages = state && ctx.told ? messageCount(state, ctx.told) : 0;
        const n = state ? waitingCount(state, messages) : 0;
        const came = state && ctx.told ? arrivals(state, ctx.told).filter((g) => g.connected.what === 'connected') : [];
        stranger = came[came.length - 1] || null;
        const words = n ? `${waitingWords(state, messages)} for you.` : '';
        const label = n ? `${PARTS.you} (${n})` : PARTS.you;
        if (tabs.you.textContent !== label) tabs.you.textContent = label;
        const held = waits.contains(document.activeElement);
        below.change(waitsLine, () => {
            const stood = !waits.hidden;
            waitsText.replaceChildren(...(stranger ? [agentName(stranger.name), CONNECTED_HERE] : [words]));
            waits.hidden = !n || (shown === 'you' && !stranger);
            const pending = (n === 1 && !stranger && (state.grants || []).find((g) => g.status === 'pending')?.id) || null;
            // what a press does changes only with the button's word, and neither while the user's hand or the focus is on it
            if (stood && pending !== asks && (answer === document.activeElement || (!off && answer.contains(underHand())))) return;
            asks = pending;
            const word = asks ? REVIEW : SHOW;
            if (answer.textContent !== word) answer.textContent = word;
        });
        if (held && waits.hidden && !root.hidden && shown !== 'you') tabs[shown].focus({ preventScroll: true });
    }

    let fault = null;      // {error}: the first of a drawing
    /** Draw a part. The user needs the stops whatever else cannot be drawn: a fault in one keeps no other from being drawn. */
    function attempt(draw) {
        try { draw(); } catch (error) {
            console.error('A part of the Agents panel could not be drawn:', error);
            fault ||= { error };
        }
    }

    function section(name, host, slice, build) {
        const sig = JSON.stringify(slice);
        if (sigs[name] === sig) return;
        // an agent at work changes its own row all the time: a question the user is reading in it stays until something else changes
        // (nor does the order of its fields count: the answer to a press builds the row in another order than the state)
        const still = JSON.stringify(inOrder(slice), withoutPassing);
        // nor is a row's box drawn anew for that under a focus that came by the keyboard: a screen reader would say its name again each time
        if ((host.querySelector('.session-card-ask') || document.activeElement?.matches?.('.agents-row-actions:focus-visible')) && stills[name] === still) return;
        stills[name] = still;
        sigs[name] = sig;
        const asked = host.querySelector('.session-card-ask'), about = asked && asked.closest('[data-grant], [data-render]');
        try { repaint(host, build); } catch (error) {      // not drawn: the same state is tried again
            delete sigs[name];
            delete stills[name];
            throw error;
        }
        // a question is about the state it was written from: it goes with that, and the row says so
        if (asked) {
            if (said) unsay();
            said = { place: besideRows({ name, at: -1, id: about ? about.dataset.grant || about.dataset.render : null }), text: 'takes' in asked.dataset ? STOP_QUESTION_GONE : QUESTION_GONE };
        }
        if (said && said.place.name === name) saySo(); else if (asked && said.place.name === 'aside') sayAside();
    }

    const inSight = (name) => !PART_OF[name] || PART_OF[name] === shown;
    const itemsOf = (host) => [...host.querySelectorAll('[data-grant], [data-render], [data-over]')];
    /** The sentence stands in the row or card it is about, else (the card is gone, or it is about all agents) at the end of its section. */
    function saySo() {
        const { name, id } = said.place;
        const own = itemsOf(hosts[name]).find((n) => n.dataset.grant === id || n.dataset.render === id);
        said.host = own || hosts[name].appendChild(h('div', { class: 'w-100' }));
        dialogNote(said.host, said.text);
        // away from its row or card it says whom it is about: "the button" would be the one of the agent before the user's eyes
        const about = !own && (state?.renders || []).find((r) => r.id === id)?.grant, whom = !own && (state?.grants || []).find((g) => g.id === (about || id));
        if (whom) said.host.querySelector('.dialog-note').prepend('The agent ', agentName(whom.name), ': ');
        else if (id === 'all' && name === 'aside') said.host.querySelector('.dialog-note').prepend('All agents: ');
    }
    /** Its own box goes with it: an empty one would still move what stands below it. */
    function unsay() {
        if (!said.host) return;      // it could not be drawn: the next stop is sent all the same
        dialogNote(said.host, '');
        if (!said.host.firstChild) said.host.remove();
    }
    /** Where the sentence's own place is out of sight, it stands at the panel's lower end, which is always seen and moves nothing. */
    function asideIfUnseen() {
        if (typeof ResizeObserver === 'undefined') return;       // Node tests have no layout
        const note = !root.hidden && said && said.place.name !== 'aside' && said.host?.querySelector('.dialog-note');
        if (!note || partlyInSight(note)) return;
        unsay();
        said.place = { ...said.place, name: 'aside', at: -1 };
        sayAside();
    }
    /** A sentence in an agent's row, or in the foot above the list, would move the rows below it, just where the user is about to press the next stop. */
    const besideRows = (place) => (place.name === 'agents' || place.name === 'foot' ? { ...place, name: 'aside', at: -1 } : place);
    const sayAside = () => { hosts.aside.replaceChildren(); below.say(hosts.aside, saySo); };
    /** Say why the user's last decision is not what is shown, until the next one; no text takes the sentence back. */
    function say(place, text) {
        if (text && place && !inSight(place.name)) place = { ...place, name: 'foot', at: -1 };      // the user went to another part meanwhile
        if (text && place) place = besideRows(place);
        if (said) unsay();
        said = text ? { place, text } : null;
        if (!said) return;
        if (state) {
            for (const name of ['waiting', 'requests', 'agents', 'foot', 'all']) delete sigs[name];      // a control may still show the choice that did not count
            refresh(state);
        }
        if (place.name === 'aside') sayAside(); else asideIfUnseen();
    }

    const mayUse = () => (state.grants || []).filter((g) => g.status === 'allowed' || g.status === 'pending');
    const labelled = (box, whom) => { if (box.getAttribute('aria-label') !== whom) box.setAttribute('aria-label', whom); };
    function paintAll() {
        const { version, paused } = state || {};
        const some = !state || mayUse().length + (state.requests || []).filter((r) => r.ended === null).length;       // Pause all takes back a pasted request too
        labelled(all, paused ? 'All agents, paused' : 'All agents');
        section('all', all, [!!paused, paused && version, !!some], () => {      // the version is Resume's alone: no news draws Pause anew under a press
            const pause = pauseButton({ about: 'all', paused: !!paused, words: { pause: 'Pause all agents', resume: 'Resume all agents' }, focusKey: 'pause-all',
                stop: () => ctx.act('all', (api) => api.pauseAll(true)), go: () => ctx.act('all', (api) => api.pauseAll(false, version)) });
            pause.disabled = !some;
            return [pause];
        });
    }

    let theirStop = null;        // the button that ends visitors' agents, as it stands in the foot
    function paintFoot() {
        const grants = mayUse();
        const unlocked = state.owner && !(state.policy && state.policy.reach && state.policy.reach.desktop) ? state.owner.expires : null;
        const theirs = state.visitors_agents;          // a number for the owner, where visitors may have agents
        labelled(foot, 'All agents: revoke and keys');
        section('foot', foot, [state.paused, state.version, grants.length, unlocked, state.visitor, theirs === undefined], () => {
            const revoke = button('Revoke all', () => ctx.revokeAll(), { kind: 'danger', focusKey: 'revoke-all', attrs: { 'data-stops': '' } });
            revoke.disabled = !grants.length;
            // the date is always said: a time alone would read as today's
            const until = unlocked && h('p', { class: 'small text-muted w-100 mb-0 agents-unlocked-until', text: `This page stays unlocked until ${clock(unlocked, new Date(0))}, or until AnnZarro is started again.` });
            // without sign-in the page is the owner's; whose press it is with sign-in is the route's to say
            const newKey = (ctx.canMakeKey ?? canMakeKey) && state.login === false && !state.visitor ? button('New key\u2026', async () => {
                if (await askInCard(foot, NEW_KEY, 'Make a new key', 'danger', true)) await ctx.act('all', (api) => api.newKey());
            }, { kind: 'danger', focusKey: 'new-key', attrs: { 'data-stops': '' } }) : null;
            theirStop = theirs === undefined ? null : button('', async () => {
                if (await askInCard(foot, REVOKE_VISITORS, 'Revoke visitors’ agents', 'danger', true)) await ctx.act('all', (api) => api.revokeVisitors());
            }, { kind: 'danger', focusKey: 'revoke-visitors', attrs: { 'data-stops': '' } });
            return [until, revoke, newKey, theirStop && h('p', { class: 'small text-muted w-100 mb-0', text: NOT_VISITORS }), theirStop];
        });
        // in place, and never disabled: visitors move the number, and it may take no question and no press from the owner
        if (theirs !== undefined && theirStop.textContent !== revokeVisitors(theirs)) theirStop.textContent = revokeVisitors(theirs);
    }

    attempt(paintAll);      // before any state, for a stop waits for nothing

    /** The row or card that holds the keyboard focus. */
    function focused() {
        const active = document.activeElement;
        const item = active && active !== root && root.contains(active) && active.closest && active.closest('[data-grant], [data-render]');
        const place = item && placeOf(item.dataset.grant || item.dataset.render);
        return place ? { ...place, mark: sight.atPress() } : null;
    }

    /** No part of it throws: a press calls it too, and what came about is not told as failed for what cannot be drawn. @returns {?{error: Error}} the first fault */
    function refresh(next) {
        state = next;
        fault = null;
        let held = null, openPath = null;
        attempt(() => { end.hold(); held = focused(); });
        attempt(() => { openPath = ctx.openPath ? ctx.openPath() : null; });
        attempt(() => {
            warning.hidden = !state.owner_warning;
            if (state.owner_warning && !warning.firstChild) {
                const visitors = state.policy && state.policy.visitors;      // a danger of its own: in sight
                warning.append(h('strong', { text: OWNER_WARNING }), visitors ? ` ${VISITORS_MAY}` : '', h('details', {}, h('summary', { text: 'More' }), visitors ? null : h('p', { class: 'mb-1', text: OWNER_WARNING_TAIL }),
                    ...whyLocks(), h('a', { text: 'Learn more', attrs: { href: GUIDE_URL, target: '_blank', rel: 'noopener noreferrer' } })));
            }
            locks.hidden = !state.visitor;         // the owner reads it under the warning
            // a visitor has no Lock, and connects an agent by a request code alone
            visiting.hidden = !state.visitor;
            unlockButton.hidden = !state.visitor || !ctx.canUnlock();
            older.hidden = !offersOtherWays(state);
            lockButton.hidden = !!state.visitor || state.login !== false || !!(state.policy && state.policy.reach && state.policy.reach.desktop);
        });
        const cardOf = (key) => [...hosts.waiting.querySelectorAll('.agents-card')].find((card) => cardKey(card) === key);
        let context = ctx;
        attempt(() => { context = { ...ctx, pauseButton, names: state.dataset_names, places, moveOn, eyes: { standing: cardOf, seen: !root.hidden && shown === 'you', heightOf: (key) => (cardOf(key) ? cardOf(key).offsetHeight : 0) } }; });
        attempt(() => below.change(hosts.drawing, () => section('drawing', hosts.drawing, [state.renders, state.dataset_names], () => drawingSection(state, context, hosts.drawing))));
        attempt(() => section('waiting', hosts.waiting, [ctx.toldKey ? ctx.toldKey() : 0, state.grants && state.grants.filter((g) => g.status === 'pending' || (state.renders || []).some((r) => r.grant === g.id)),
            (state.grants || []).filter((g) => g.connected).map((g) => [g.id, g.name, g.status, g.page, g.way, g.connected, g.same_name_as, g.agent_calls]), elsewhere(state).map((g) => [g.id, g.name, g.page, g.version]), state.renders, state.proposals, ctx.proposalsKey(), state.guides, ctx.guidesKey ? ctx.guidesKey() : null, state.dataset_names], () => waitingSection(state, context)));
        attempt(() => section('requests', hosts.requests, [ctx.toldKey ? ctx.toldKey() : 0, state.requests], () => (ctx.told ? requestsSection(state, context) : [])));
        // of the agents that have a row there: what the state still says of one that is gone changes by the clock
        attempt(() => rowPlaces.keep(() => attempt(() => section('agents', hosts.agents, [(state.grants || []).filter((g) => g.status === 'allowed'), state.policy, state.paused, state.dataset_names, openPath], () => agentsSection(state, { ...context, openPath })))));
        attempt(() => section('drawn', hosts.drawn, [state.drawn, state.dataset_names], () => drawnSection(state, context)));
        attempt(() => {
            const sig = JSON.stringify([state.pairing, state.policy]);
            if (sigs.connect !== sig) { connect.refresh(); sigs.connect = sig; }
        });
        attempt(() => { anotherTitle.textContent = (state.grants || []).some((g) => g.status === 'allowed') ? 'Connect another agent' : 'Connect an agent'; });
        for (const draw of [paintCount, () => { if (awaited) findRequest(); }, () => give.refresh(), () => activity.refresh(), paintFoot, paintAll]) attempt(draw);      // the foot late: a sentence of it stands above the list for a moment
        attempt(() => focusAfter(held));       // the card may be gone: a request whose agent came is another card now
        if (notAll.hidden === !!fault) attempt(() => below.say(notDrawn, () => { notAll.textContent = fault ? NOT_ALL_DRAWN : ''; notAll.hidden = !fault; }));
        attempt(() => end.fit());
        return fault;
    }

    /** The user moved on: what kept its place goes, and what waits stands in its own order. */
    function moveOn() {
        places.clear();
        delete sigs.waiting;
        refresh(state);
    }

    /** The server was asked and nothing changed there; a dataset may have been opened here. */
    const looked = () => { if (!root.hidden) give.refresh(); };

    /**
     * Beside the view the panel starts where the view does; over it, below the header's buttons, so that the Agents button stays reachable. Where that leaves
     * too little to read a card with its buttons (a low window, a large zoom) it takes the whole height, over the header, until it is closed.
     */
    function setTop() {
        const view = document.getElementById('tile-container');
        const anchor = document.getElementById('btn-agents');
        const beside = view && globalThis.matchMedia('(min-width: 64rem)').matches;
        const top = beside || !anchor ? (view ? view.getBoundingClientRect().top : 0) : Math.ceil(anchor.getBoundingClientRect().bottom + 6);
        const low = !!sized && innerHeight - top < LOW_REM * parseFloat(getComputedStyle(document.documentElement).fontSize);
        const turned = low !== (root.dataset.low !== undefined);
        if (low) root.dataset.low = ''; else delete root.dataset.low;
        root.style.top = low ? '0' : `${top}px`;
        if (turned && !root.hidden) noticesAside(true);      // where the panel ends hangs on it
    }
    // the header above may take another line, and the window another width: both change the view's size
    const sized = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(setTop);

    const noticesAside = createNoticesAside(root);

    /** Show the panel or not, and with it the room the view leaves for it. */
    function place(open) {
        root.hidden = !open;
        if (open) document.body.dataset.agentsRoom = ''; else delete document.body.dataset.agentsRoom;
        const view = document.getElementById('tile-container');
        if (sized && view) { if (open) sized.observe(view); else sized.disconnect(); }
        if (sized) { if (open) addEventListener('resize', setTop); else removeEventListener('resize', setTop); }      // its height alone
        if (open) setTop();
        noticesAside(open);
    }

    /** Opening ends at what waits for the user, if anything does. */
    function showWaiting() {
        if (!state || !waitingCount(state, ctx.told ? messageCount(state, ctx.told) : 0)) return;
        showPart('you');
        // what stands above the parts can push the first card out of sight; but where the two have no room together (a low window, notices that make the panel short)
        // "Revoke all", which scrolls away as "Pause all agents" does not, is in sight before a yes is: the user goes down to the card
        for (const el of [panes.you.querySelector('.agents-card'), root.querySelector("[data-focus-key='revoke-all']:enabled")]) bring(el);
    }

    /** The server has answered the question the opening asked: it may name an agent that asked a moment ago. Unless the user went on by a press or a key. */
    const opened = () => { if (!root.hidden && untouched) showWaiting(); };
    let untouched = false;      // not told by the focus: Safari gives a pressed button none
    for (const type of ['pointerdown', 'click', 'keydown']) root.addEventListener(type, () => { untouched = false; }, true);

    let opener = null;
    function open() {
        if (root.hidden) opener = document.activeElement;
        if (state) {
            const connected = (state.grants || []).some((g) => g.status === 'allowed');
            if (root.hidden) another.open = !connected;
            if (!connected) showPart('agents');
        }
        place(true);
        untouched = true;
        if (state) moveOn();
        root.focus({ preventScroll: true });
        showWaiting();
        // on the window: every listener on the document has had the key by then, whenever it was added
        keys.addEventListener('keydown', onEscape);
        ctx.onOpen && ctx.onOpen(true);
    }
    function close() {
        leaveQuestions(root);
        place(false);
        give.forget();
        pauses.forget();
        say(null);
        keys.removeEventListener('keydown', onEscape);
        ctx.onOpen && ctx.onOpen(false);
        if (opener && opener.focus) opener.focus();
    }
    /** Open the panel at the card of what a notice told of: a proposal's Review, or Show. */
    function review(id, kind = 'proposal') {
        open();
        untouched = false;      // the user said which card
        showPart('you');
        const card = cardOf({ new: 'grant', came: 'grant', guide: 'offer' }[kind] || kind, id);
        if (!card) return;
        card.focus({ preventScroll: true });
        bring(card);
    }

    /** The agent's row, at the choice that holds now: a press that changes nothing by itself. */
    function showAgent(id) {
        open();
        untouched = false;
        showPart('agents');
        const row = itemsOf(hosts.agents).find((n) => n.dataset.grant === id), grant = state && (state.grants || []).find((g) => g.id === id);
        if (row && grant) showSetting(row, `level-${grant.level}-${id}`);
    }
    /** Where a decision about to be taken stands: the section and the place of the card or row of `id` (a grant's or a drawing's). */
    function placeOf(id) {
        const mark = sight.now();
        if (id === 'all') return { name: 'foot', at: -1, id, mark };
        for (const name of ['waiting', 'requests', 'agents']) {
            const items = itemsOf(hosts[name]);
            const at = items.findIndex((n) => n.dataset.grant === id || n.dataset.render === id);
            if (at >= 0) return { name, at, id, mark };
        }
        return id ? { name: 'foot', at: -1, id, mark } : null;       // no row or card of its own (Cancel): above the parts, where it is always seen
    }

    /** Whether some of `el` can be seen: not what lies under the panel's head or its foot, which stay (agents.css, scroll-padding). */
    function partlyInSight(el) {
        const at = el.getBoundingClientRect(), all = root.getBoundingClientRect(), { scrollPaddingTop, scrollPaddingBottom } = getComputedStyle(root);
        return at.top < all.bottom - (parseFloat(scrollPaddingBottom) || 0) && at.bottom > all.top + (parseFloat(scrollPaddingTop) || 0);
    }
    /**
     * After a change is drawn: keep the focus in the part that is shown. The same agent's card or row if it has one there, else the next one, else a heading.
     * In an agent's row the user has just pressed and reads on: it moves only where what stands above pushed it out of sight.
     */
    function focusAfter(place) {
        if (!place || root.hidden) return;
        const active = document.activeElement;
        if (active && active !== document.body && root.contains(active)) return;
        const row = place.id && ['waiting', 'agents'].filter(inSight).flatMap((name) => itemsOf(hosts[name])).find((n) => n.dataset.grant === place.id);
        const host = inSight(place.name) ? hosts[place.name] : panes[shown];
        const items = itemsOf(host);
        const target = row || items[Math.min(place.at, items.length - 1)] || host.querySelector('.agents-heading') || (shown === 'activity' ? tabs[shown] : panes[shown].querySelector('.agents-heading'));
        target.focus({ preventScroll: true });
        if (hosts.agents.contains(target) && partlyInSight(target)) return;
        sight.bringSince(target, place.mark);       // the sections above it may have changed their height
    }
    /** The card of a request that was just pasted: there the user sees that it waits. It may come with a later answer. */
    let awaited = null, since;      // `since`: what the user had done as it was pasted
    function showRequest(id) {
        if (root.hidden) return;
        awaited = id;
        since = sight.now();
        showPart('you');
        findRequest();
    }
    function findRequest() {
        if (root.hidden || shown !== 'you') awaited = null;
        const card = awaited && itemsOf(hosts.requests).find((n) => n.dataset.grant === awaited);
        if (!card) return;
        awaited = null;
        card.focus({ preventScroll: true });
        sight.bringSince(card, since);
    }
    return { el: root, answered: places.answered, applied: places.applied, stopped: places.stopped, forget: places.clear, showRequest, refresh, looked, say, review, showAgent, open, close, opened, placeOf, focusAfter, locking, isOpen: () => !root.hidden };
}

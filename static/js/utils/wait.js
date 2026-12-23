/**
 * The one loading display: what a host waits for. Where nothing is drawn yet it is a line (a sentence, the amount, the button that
 * stops it) with a thin bar over the full width, along the top of the empty area or in the flow (`line`). Where something is drawn
 * already (a plot, a table with rows, a result) that stays exactly as it is, readable and usable, and a badge in the bottom bar
 * says it: "Updating…" with the count where there is one, or "Out of date" for a question nobody has answered yet, a status tag
 * (panel-surface.js) whose pop-over holds the sentence, the detail, the buttons and the tick. The badge is where the plot's strip
 * is; a table's is at the end of its info row, and a result with no bar gets it in its corner (both float: nothing is laid out
 * again). Both show 250 ms after the work starts (the line: css `az-wait-in`; the badge: a timer), so quick work shows nothing.
 *
 * `wait(host, say, key)`: `say` is null (this caller waits no more) or
 *   {text, detail?, count?, done?, total?, cancel?, cancelLabel?, also?: [[label, fn], ...], ask?: [[label, fn, primary?, name?], ...], tick?: {id, ticked}, line?}.
 * `done` and `total` fill the bar; without them a band moves. `ask` (also `[]`, a state that waits for the page and not for
 * work) is a question or a rest; `tick` is the question's box "Don't ask again for this panel" (panel-surface.js runs it). `line`
 * is a place in the flow (the track stands still and the host is not busy). `under`: an edit that has waited long enough already, so its
 * badge is put at once; whatever else is said is said before it. `early`: such an edit before its time: it puts no badge and only keeps one that
 * is on. `apart`: work that other panels wait for too (a table's build). One display per host; each caller (an operation, the
 * painter) is a `key`, the last one said is shown, and the display goes when none is left. Returns, for what this call said, 'badge' when the badge says
 * it (the painter then leaves its own tag out), 'line' for the line, else null.
 */

import { WAIT } from './wait-words.js';
import { setStatusTag, renderCoverageNotice, clearCoverageNotice } from './panel-surface.js';
import { Coverage } from './coverage.js';

/** host -> Map(key -> say) */
const SAID = new WeakMap();
/** The buttons of a line as last said: a click reads them, so a repaint needs no new listeners. */
const WAYS = new WeakMap();

/** host -> {anchor, timer, shown}: where its badge is, and whether it is on. */
const BADGES = new WeakMap();
const BADGE_AFTER_MS = 250;
/** anchor -> the badges of the hosts that are on it: a tile and the table in it share the table's info line. */
const ON = new WeakMap();

/** A badge leaves its anchor: the tag is another host's then, or goes. */
function leave(state) {
    const on = ON.get(state.anchor);
    if (on) on.delete(state);
    const other = on && [...on].pop();
    if (other) { other.put(); return; }
    setStatusTag(state.anchor, 'wait', null);
    TAGWAYS.delete(state.anchor);      // its buttons hold on to the panel
}
/** The anchors (a table's info line, a corner) already set up to carry tags with no count of their own. */
const PREPARED = new WeakSet();
/** anchor -> the buttons of its badge's pop-over [name, label, fn], as last said: the strip draws their names, a click runs the function. */
const TAGWAYS = new WeakMap();

if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
    document.addEventListener('click', (e) => {
        const button = e.target.closest && e.target.closest('.ps-pop[data-pop="wait"] [data-ps-action]');
        const strip = button && button.closest('.plot-status');
        const way = strip && strip._host && (TAGWAYS.get(strip._host) || []).find((w) => w[0] === button.dataset.psAction);
        if (way) { button.dataset.psAction = 'wait-done'; way[2](); }      // runs once: the strip's own listener then only closes the pop-over (an unknown name is a no-op)
    }, true);
}

/** Whether something is drawn in the host: a plot (Plotly has laid it out), rows, a result; a line, a notice or a placeholder is not. */
function drawn(host) {
    const gd = host._fullLayout ? host : host.querySelector && host.querySelector('.js-plotly-plot');
    if (gd) return !!gd._fullLayout;
    return Array.from(host.children).some((c) => !/\b(az-wait|coverage-placeholder|filter-notice|score-notice|az-badge-anchor|plot-status)\b/.test(c.getAttribute('class') || ''));
}

/** What a badge hangs on: the plot itself (its strip is always there), a table's info line, or a corner of the host. */
function anchorOf(host, make) {
    if (host._fullLayout) return host;
    const plot = host.querySelector && host.querySelector('.js-plotly-plot');      // a tile or a section that holds a plot
    if (plot) return plot;
    const info = host.querySelector && host.querySelector('.dataTables_info');
    if (info) return info;
    let corner = Array.from(host.children).find((c) => c.classList.contains('az-badge-anchor'));
    if (!corner && make) {
        corner = host.ownerDocument.createElement('span');
        corner.setAttribute('class', 'az-badge-anchor');
        host.classList.add('az-badge-host');
        host.appendChild(corner);
    }
    return corner || null;
}

/** The buttons of what is said: the question's, or Cancel; then any other way (`also`). */
const waysOf = (now) => [...(now.ask || (now.cancel ? [[now.cancelLabel || 'Cancel', now.cancel, false, 'cancel']] : [])), ...(now.also || [])];

/**
 * The badge's buttons. Its pop-over says every wait of the panel (`named`), so its Cancel stops each of them that can be stopped, the latest first, except one that is
 * `apart` while the panel has its own: that one stays in the badge, and the next Cancel is its. A question keeps its own buttons.
 */
function badgeWays(host, now, named) {
    const all = [...SAID.get(host)].reverse().filter(([, one]) => one.cancel && named.includes(one)), own = all.filter(([, one]) => !one.apart);
    const stops = own.length ? own : all, keys = stops.map(([key]) => key);
    if (now.ask || !keys.length) return waysOf(now);
    const label = stops.map(([, one]) => one.cancelLabel).find((words) => words && words !== 'Cancel');      // "Cancel for 3 plots"
    // by key: a wait that ended with the one before it (two steps of one load) is not stopped again
    const cancel = () => { for (const key of keys) SAID.get(host).get(key)?.cancel?.(); };
    return waysOf({ ...now, cancel, cancelLabel: label });
}

/** The badge: put (after 250 ms) or taken away at once. */
function badge(host, now, rest = [], due = false) {
    const state = BADGES.get(host) || { anchor: null, timer: null, shown: false, now: null };
    BADGES.set(host, state);
    state.now = now || state.now;
    if (now) state.rest = rest;
    const put = () => {
        state.timer = null;
        const now = state.now;
        const anchor = anchorOf(host, true);
        if (state.anchor && state.anchor !== anchor) leave(state);
        state.anchor = anchor;
        if (!ON.has(anchor)) ON.set(anchor, new Set());
        ON.get(anchor).add(state);
        state.put = put;
        if (anchor !== host && !PREPARED.has(anchor)) {      // a table's line or a corner has no count to state: only its tags speak
            PREPARED.add(anchor);
            renderCoverageNotice(anchor, Coverage.complete(0, 'rows'), 'rows');
            clearCoverageNotice(anchor);
        }
        const named = [now, ...(state.rest || [])];
        const ways = badgeWays(host, now, named);
        state.shown = true;
        TAGWAYS.set(anchor, ways.map(([label, fn, , name], i) => [name || `wait-${i}`, label, fn]));
        setStatusTag(anchor, 'wait', { text: now.ask ? 'Out of date' : `Updating…${now.count ? ` ${now.count}` : ''}`,
            severity: now.ask ? 'warning' : 'notice', title: now.text,
            pop: { text: named.flatMap((one) => [one.text, one.detail]).filter(Boolean).join(' '),      // each wait of the panel is said
                actions: TAGWAYS.get(anchor),
                tick: now.tick && now.tick.id, ticked: !!(now.tick && now.tick.ticked) } });
    };
    if (!now) {
        if (state.timer) clearTimeout(state.timer);
        state.timer = null;
        if (state.shown && state.anchor) leave(state);
        state.shown = false;
        state.now = null;            // the last wait is not kept: its Cancel closes over the panel
        state.rest = null;
    } else if (state.shown || due) { clearTimeout(state.timer); put(); }
    else if (!state.timer) state.timer = setTimeout(put, BADGE_AFTER_MS);
}

const elementOf = (host) => Array.from(host.children).find((c) => c.classList.contains('az-wait')) || null;

function make(document) {
    const el = document.createElement('div');
    const part = (tag, cls, attrs = {}) => {
        const e = document.createElement(tag);
        e.setAttribute('class', cls);
        for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
        el.appendChild(e);
        return e;
    };
    part('span', 'az-wait__text', { role: 'status' });
    part('span', 'az-wait__detail');
    part('span', 'az-wait__do');
    const tick = part('label', 'az-wait__tick');
    tick.appendChild(document.createElement('input')).setAttribute('type', 'checkbox');
    tick.appendChild(document.createTextNode(` ${WAIT.dontAsk}`));
    const bar = part('div', 'az-wait__bar', { role: 'progressbar', 'aria-valuemin': '0', 'aria-valuemax': '100' });
    bar.appendChild(document.createElement('i'));
    return el;
}

/** The buttons, made again only when their words change, so a repaint keeps the focus on one. */
function paintButtons(box, ways, el) {
    const sig = ways.map((w) => w[0] + (w[3] || '')).join('\u0001');
    if (box.getAttribute('data-ways') === sig && box.children.length === ways.length) return;
    box.setAttribute('data-ways', sig);
    for (const old of Array.from(box.children)) box.removeChild(old);
    ways.forEach(([label, , primary, name], i) => {
        const b = el.ownerDocument.createElement('button');
        b.setAttribute('type', 'button');
        b.setAttribute('class', `btn btn-sm ${primary ? 'btn-primary' : 'btn-outline-secondary'}`);
        b.textContent = label;
        if (name) b.setAttribute('data-wait-action', name);
        b.addEventListener('click', () => WAYS.get(el)[i][1]());
        box.appendChild(b);
    });
}

export function wait(host, say, key = '') {
    if (!host || !host.children) return;      // not an element (a panel that is gone, a test's stand-in)
    let said = SAID.get(host);
    if (!said) SAID.set(host, said = new Map());
    said.delete(key);
    if (say) said.set(key, say);
    const on = (BADGES.get(host) || {}).shown;
    const all = [...said.values()].filter((one) => on || !one.early);
    const now = all.filter((one) => !one.under).pop() || all.at(-1) || null;
    let el = elementOf(host);
    const set = (name, on, value = '') => (on ? host.setAttribute(name, value || 'true') : host.removeAttribute(name));
    set('aria-busy', !!now && !now.ask);
    const asBadge = !!now && !now.line && drawn(host);
    set('data-wait', !!now && !now.line && !asBadge, 'over');
    badge(host, asBadge ? now : null, all.filter((one) => one !== now && !one.under).reverse(), all.some((one) => one.under));
    if (!now || asBadge) {
        if (el) host.removeChild(el);
        return asBadge && now === say ? 'badge' : null;
    }
    if (!el) {
        el = make(host.ownerDocument);
        host.appendChild(el);
    }
    const [text, detail, buttons, tick, bar] = Array.from(el.children);
    el.setAttribute('class', now.line ? 'az-wait' : 'az-wait az-wait--over');
    el.setAttribute('data-state', now.ask ? 'ask' : 'working');
    // written only when it changes: a screen reader hears the sentence once, not on every tick
    if (text.textContent !== now.text) {
        text.textContent = now.text;
        text.setAttribute('title', now.text);
        bar.setAttribute('aria-label', now.text);
    }
    detail.textContent = now.detail || '';
    tick.hidden = !now.tick;
    if (now.tick) {
        tick.firstChild.setAttribute('data-ps-tick', now.tick.id);
        tick.firstChild.checked = !!now.tick.ticked;
    }
    if (now.detail) bar.setAttribute('aria-valuetext', now.detail); else bar.removeAttribute('aria-valuetext');
    const fill = bar.children[0];
    if (!now.ask && now.total > 0) {
        const pct = Math.round(100 * Math.min(1, Math.max(0, now.done / now.total)));
        bar.setAttribute('aria-valuenow', String(pct));
        fill.style.width = `${pct}%`;
    } else {
        bar.removeAttribute('aria-valuenow');
        fill.style.width = '';
    }
    const ways = waysOf(now);
    WAYS.set(el, ways);
    paintButtons(buttons, ways, el);
    return now === say ? 'line' : null;
}

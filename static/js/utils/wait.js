/**
 * The one loading display: what a host waits for, said in one line (a sentence, the amount, the button that stops it) with a
 * thin bar over the full width. Over a plot, a table or a section it lies along the top and what is under it is faded and out
 * of reach (css: `[data-wait="over"]`), so nothing old can be read as the present state; in the flow (`line`) it is a line like
 * any other. The 250 ms before it shows is css (`az-wait-in`), so quick work shows nothing.
 *
 * `wait(host, say, key)`: `say` is null (this caller waits no more) or
 *   {text, detail?, done?, total?, cancel?, cancelLabel?, ask?: [[label, fn, primary?, name?], ...], tick?: {id, ticked}, line?}.
 * `done` and `total` fill the bar; without them a band moves. `ask` (also `[]`, a state that waits for the page and not for
 * work) is a question or a rest; `tick` is the question's box "Don't ask again for this panel" (panel-surface.js runs it). The line is the track stands still and the host is not busy. One element per host; each caller (an
 * operation, the painter) is a `key`, the last one said is shown, and the display goes when none is left.
 */

import { WAIT } from './wait-words.js';

/** host -> Map(key -> say) */
const SAID = new WeakMap();
/** The buttons of a line as last said: a click reads them, so a repaint needs no new listeners. */
const WAYS = new WeakMap();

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
    const now = [...said.values()].pop() || null;
    let el = elementOf(host);
    const set = (name, on, value = '') => (on ? host.setAttribute(name, value || 'true') : host.removeAttribute(name));
    set('aria-busy', !!now && !now.ask);
    set('data-wait', !!now && !now.line, 'over');
    if (!now) {
        if (el) host.removeChild(el);
        return;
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
    const ways = now.ask || (now.cancel ? [[now.cancelLabel || 'Cancel', now.cancel, false, 'cancel']] : []);
    WAYS.set(el, ways);
    paintButtons(buttons, ways, el);
}

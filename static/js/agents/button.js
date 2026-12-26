/**
 * The Agents button in the header after "Open link…", and the lock icon that stands in for it where the page is not yet unlocked
 * (amendment 1 states table; amendment 3 ring; amendment 4 locked state). The accessible name carries the state; a change is
 * announced politely through a status region.
 */
import { h } from './dom.js';

const SVG = 'http://www.w3.org/2000/svg';
const RING_R = 9;
const RING_LEN = 2 * Math.PI * RING_R;

function ringSvg() {
    const svg = document.createElementNS(SVG, 'svg');
    svg.setAttribute('class', 'agents-ring');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    const track = document.createElementNS(SVG, 'circle');
    const arc = document.createElementNS(SVG, 'circle');
    for (const [c, cls] of [[track, 'agents-ring-track'], [arc, 'agents-ring-arc']]) {
        c.setAttribute('class', cls);
        c.setAttribute('cx', '12'); c.setAttribute('cy', '12'); c.setAttribute('r', String(RING_R));
    }
    arc.setAttribute('stroke-dasharray', String(RING_LEN));
    svg.append(track, arc);
    return { svg, arc };
}

/** The header fits its buttons by measuring on a window resize: tell it that its buttons changed (the button appears after the page). */
const refitHeader = () => requestAnimationFrame(() => globalThis.dispatchEvent(new Event('resize')));

/**
 * Mount the button after `anchor` (the Open link button, inside the header's button group).
 * @returns {{button: HTMLElement, show: (view: object) => void, lock: (onOpen: () => void) => void, onOpen: (fn: () => void) => void, hide: () => void}}
 */
export function mountAgentsButton(anchor) {
    const ring = ringSvg();
    const dot = h('span', { class: 'agents-dot', attrs: { 'aria-hidden': 'true' } });
    const badge = h('span', { class: 'agents-badge', attrs: { hidden: true, 'aria-hidden': 'true' } });
    const label = h('span', { class: 'btn-label', text: 'Agents' });
    const icon = h('i', { class: 'fas fa-robot', attrs: { 'aria-hidden': 'true' } });
    const live = h('span', { class: 'visually-hidden', attrs: { role: 'status', 'aria-live': 'polite' } });
    const padlock = h('i', { class: 'fas fa-lock agents-lock', attrs: { 'aria-hidden': 'true', hidden: true } });
    const acts = h('i', { class: 'fas fa-pen agents-acts', attrs: { 'aria-hidden': 'true', hidden: true } });
    const el = h('button', { class: 'btn btn-outline-secondary agents-button', attrs: { id: 'btn-agents', type: 'button', 'aria-controls': 'agents-panel', 'aria-expanded': 'false' } }, icon, padlock, acts, ring.svg, dot, badge, ' ', label);
    let opener = () => {};
    let lastAnnounce = '';
    let locked = false;
    el.addEventListener('click', () => opener());
    anchor.after(el);
    el.after(live);
    el.hidden = true;

    return {
        button: el,
        onOpen: (fn) => { opener = fn; },
        hide: () => { if (!el.hidden) { el.hidden = true; refitHeader(); } },
        /** The panel's open state, for `aria-expanded`. */
        setExpanded: (open) => el.setAttribute('aria-expanded', open ? 'true' : 'false'),
        show(view) {
            locked = false;
            if (el.hidden) { el.hidden = false; refitHeader(); }
            el.dataset.state = view.state;
            el.dataset.dot = view.dot;
            icon.className = 'fas fa-robot';
            padlock.hidden = true;
            acts.hidden = !view.acts;
            label.textContent = 'Agents';
            el.title = view.label;
            el.setAttribute('aria-label', view.label);
            badge.hidden = view.badge === null;
            badge.textContent = view.badge === null ? '' : String(view.badge);
            if (view.ring === null) { el.removeAttribute('data-ring'); } else {
                el.dataset.ring = String(Math.round(view.ring * 100));
                ring.arc.setAttribute('stroke-dashoffset', String(RING_LEN * (1 - view.ring)));
            }
            if (view.announce !== lastAnnounce) { live.textContent = view.announce; lastAnnounce = view.announce; }
        },
        /** The locked state: the Agents button with a small lock on it, which opens the unlock dialog. */
        lock() {
            locked = true;
            if (el.hidden) { el.hidden = false; refitHeader(); }
            el.dataset.state = 'locked';
            el.removeAttribute('data-ring');
            el.removeAttribute('data-dot');
            icon.className = 'fas fa-robot';
            padlock.hidden = false;
            acts.hidden = true;
            label.textContent = 'Agents';
            badge.hidden = true;
            const text = 'Agents (locked). Click to unlock.';
            el.title = text;
            el.setAttribute('aria-label', text);
        },
        /** Agents are switched on and the server could not start them: the button says so (blocked.js opens the reason). */
        cannotStart(text = 'Agents: could not start') {
            if (el.hidden) { el.hidden = false; refitHeader(); }
            el.dataset.state = 'cannot-start';
            el.removeAttribute('data-ring');
            el.removeAttribute('data-dot');
            icon.className = 'fas fa-triangle-exclamation';
            padlock.hidden = true;
            label.textContent = 'Agents';
            badge.hidden = true;
            el.title = text;
            el.setAttribute('aria-label', text);
        },
        isLocked: () => locked,
    };
}

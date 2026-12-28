/**
 * The foot of the Agents panel: what is being drawn, and how much waits for the user, only while there is something to say. An agent chooses when these
 * lines come and go, so they move nothing: the foot lies over the panel's lower end, the list gets as much room below, and that room goes only when
 * the list does not have to slide for it. Where a line has gone its place takes the presses a moment longer: the finger was on its button.
 */
import { h } from './dom.js';
import { STILL_MS } from './press-guard.js';

const MOST = 0.6;      // of what the head and the parts' names leave: in a low window its lines scroll, and some of the list stays in sight

export function createBelow(root, ...lines) {
    const el = h('div', { class: 'agents-below' }, ...lines);
    const keeps = new Map();      // line -> {own: its height without the kept place, timer}
    let room = 0;

    function fit() {
        if (typeof ResizeObserver === 'undefined') return;       // Node tests have no layout
        el.style.maxHeight = `${Math.round((root.clientHeight - parseFloat(getComputedStyle(root).scrollPaddingTop)) * MOST)}px`;
        const height = el.offsetHeight;
        const end = root.scrollHeight - room - root.clientHeight;      // as far as the list could be scrolled without the room
        const next = root.scrollTop > 0 ? Math.max(height, Math.min(room, Math.ceil(root.scrollTop - end))) : height;
        if (next === room) return;
        room = next;
        root.style.setProperty('--agents-below', `${room}px`);
    }
    root.addEventListener('scroll', fit, { passive: true });
    if (typeof ResizeObserver !== 'undefined') {
        const sized = new ResizeObserver(fit);
        sized.observe(el);
        sized.observe(root);
    }

    function release(line) {
        const kept = keeps.get(line);
        if (!kept) return;
        clearTimeout(kept.timer);
        keeps.delete(line);
        line.style.minHeight = '';
        fit();
    }

    /**
     * Let `paint` change what stands in `line`; where the line gets lower by it, it keeps its height for a moment. The panel is painted with every
     * state, so a place that is kept already keeps its first clock: only what goes now begins a new one.
     */
    function change(line, paint) {
        const kept = keeps.get(line);
        const place = line.offsetHeight, before = kept ? kept.own : place;
        paint();
        line.style.minHeight = '';
        const own = line.offsetHeight;
        if (own >= place) release(line);
        else {
            line.style.minHeight = `${place}px`;
            if (kept) kept.own = own;
            if (own < before) {
                clearTimeout(kept?.timer);
                keeps.set(line, { own, timer: setTimeout(() => release(line), STILL_MS) });
            }
        }
        fit();
    }
    return { el, change };
}

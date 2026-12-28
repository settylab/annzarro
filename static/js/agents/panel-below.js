/**
 * The foot of the Agents panel: what is being drawn, how much waits for the user, and that the server does not answer, only while there is something to say. Nobody chooses when these
 * lines come and go, so they move nothing: the foot lies over the panel's lower end, the list gets as much room below, and that room goes only when
 * the list does not have to slide for it. Where a line has gone its place takes the presses a moment longer: the finger was on its button.
 */
import { afterAwake } from './awake.js';
import { h } from './dom.js';
import { HAND_MS, RESTS_MS, underHand } from './hand.js';
import { ROOM, STILL_MS, UNCOVERED } from './press-guard.js';

const MOST = 0.6;             // of what the head and the parts' names leave: in a low window its lines scroll, and some of the list stays in sight
const WITH_A_SENTENCE = 1 / 3;      // contract-value-ok: a part of the panel's height: a sentence stands for long, the newest on top, and the list stays in sight

export function createBelow(root, ...lines) {
    const el = h('div', { class: 'agents-below' }, ...lines);
    const keeps = new Map();      // line -> {own: its height without the kept place, timer}
    const sentences = new Set();  // lines that `say` has shown
    let room = 0;
    let edge = 0;                 // where its upper edge stands in the window; 0 while the panel is shut

    function fit() {
        if (typeof ResizeObserver === 'undefined') return;       // Node tests have no layout
        const most = [...sentences].some((line) => line.offsetHeight) ? root.clientHeight * WITH_A_SENTENCE : (root.clientHeight - parseFloat(getComputedStyle(root).scrollPaddingTop)) * MOST;
        if (el.style.maxHeight !== `${Math.round(most)}px`) el.style.maxHeight = `${Math.round(most)}px`;      // at every scroll: a style that is set again may be told as a change
        const height = el.offsetHeight, was = edge, now = el.getBoundingClientRect().top;
        if (!was || now < was || now - was >= 1) edge = now;             // parts of a pixel uncover nothing, but they add up
        if (was && edge > was) root.dispatchEvent(new CustomEvent(UNCOVERED, { detail: { from: was, to: edge } }));      // whatever brought it down: nobody saw what lies there now
        const end = root.scrollHeight - room - root.clientHeight;      // as far as the list could be scrolled without the room
        const next = root.scrollTop > 0 ? Math.max(height, Math.min(room, Math.ceil(root.scrollTop - end))) : height;
        if (next === room) return;
        room = next;
        root.style.setProperty('--agents-below', `${room}px`);
    }
    root.addEventListener('scroll', () => { fit(); root.dispatchEvent(new Event(ROOM)); }, { passive: true });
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

    /** Whether the lower end, `high` as it would be, lies over the stop under the user's hand. */
    function covers(under, high) {
        return !!under && root.contains(under) && !el.contains(under) && !!under.closest('[data-stops]') && under.getBoundingClientRect().bottom > el.getBoundingClientRect().bottom - high;
    }

    /** A sentence comes on top of the others. Where it would cover the stop under the user's hand it waits for as long as the hand is there, RESTS_MS at the most. */
    function say(line, paint) {
        const comes = !line.offsetHeight, under = comes && underHand();
        sentences.add(line);
        if (comes) el.prepend(line);
        change(line, paint);
        const high = el.offsetHeight;
        if (!comes || !covers(under, high)) return;
        line.style.display = 'none';
        fit();
        const wait = (ms, waited) => afterAwake(ms, () => {
            if (waited + ms < RESTS_MS && covers(underHand(), high)) { wait(HAND_MS / 8, waited + ms); return; }
            line.style.display = '';
            fit();
        });
        wait(HAND_MS, 0);
    }
    return { el, change, say };
}

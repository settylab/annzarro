/**
 * The foot of the Agents panel: what is being drawn, how much waits for the user, and that the server does not answer, only while there is something to say. Nobody chooses when these
 * lines come and go, so they move nothing: the foot lies over the panel's lower end, the list gets as much room below, and that room goes only when
 * the list does not have to slide for it. Where a line has gone its place takes the presses a moment longer: the finger was on its button. A line that
 * would come over the stop under the user's hand waits for as long as the hand is there, RESTS_MS at the most.
 */
import { afterAwake } from './awake.js';
import { h } from './dom.js';
import { HAND_MS, RESTS_MS, underHand } from './hand.js';
import { COVERED, ROOM, STILL_MS, UNCOVERED } from './press-guard.js';

const MOST = 0.6;             // of what the head and the parts' names leave: in a low window its lines scroll, and some of the list stays in sight
const WITH_A_SENTENCE = 1 / 3;      // contract-value-ok: a part of the panel's height: a sentence stands for long, the newest on top, and the list stays in sight

export function createBelow(root, ...lines) {
    const el = h('div', { class: 'agents-below' }, ...lines);
    const keeps = new Map();      // line -> {own: its height without the kept place, timer}
    const sentences = new Set();  // lines that `say` has shown
    const waiting = new Set();    // lines that wait for the user's hand
    let room = 0;
    let pressed = null;           // the drawing whose Cancel was pressed last
    el.addEventListener('click', (event) => { pressed = event.target.closest?.('[data-line]') || pressed; }, true);
    let edge = 0;                 // where its upper edge stands in the window; 0 while the panel is shut

    /** Its greatest height. */
    function bound() {
        const most = [...sentences].some((line) => line.offsetHeight) ? root.clientHeight * WITH_A_SENTENCE : (root.clientHeight - parseFloat(getComputedStyle(root).scrollPaddingTop)) * MOST;
        if (el.style.maxHeight === `${Math.round(most)}px`) return;      // at every scroll: a style that is set again may be told as a change
        el.style.maxHeight = `${Math.round(most)}px`;
        el.style.setProperty('--agents-foot', el.style.maxHeight);
        const lines = el.contains(pressed) && pressed.closest('.agents-drawings');
        if (!lines) return;
        const its = pressed.getBoundingClientRect(), all = lines.getBoundingClientRect();      // of several drawings the one whose Cancel was pressed stays in sight
        lines.scrollTop += Math.max(0, Math.ceil(its.bottom - all.bottom)) + Math.min(0, Math.floor(its.top - all.top));      // WebKit scrolls by whole pixels
    }
    function fit() {
        if (typeof ResizeObserver === 'undefined') return;       // Node tests have no layout
        bound();
        const height = el.offsetHeight, was = edge, now = el.getBoundingClientRect().top;
        if (!was || now < was || now - was >= 1) edge = now;             // parts of a pixel uncover nothing, but they add up
        if (was && edge > was) root.dispatchEvent(new CustomEvent(UNCOVERED, { detail: { from: was, to: edge } }));      // whatever brought it down: nobody saw what lies there now
        if (now && now < was) root.dispatchEvent(new CustomEvent(COVERED, { detail: { from: now, to: was } }));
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

    /** It stands where it is, without a kept place and without waiting for the hand. */
    function plain(line, error) {
        console.error('A line at the lower end of the Agents panel could not be placed:', error);
        waiting.delete(line);
        clearTimeout(keeps.get(line)?.timer);
        keeps.delete(line);
        line.style.display = line.style.minHeight = '';
    }

    /** Let `paint` change what stands in `line`. The stops are drawn after it: a fault in finding its place keeps neither the line nor them from being drawn. */
    function change(line, paint) {
        let begun = false, done = false;
        try { settle(line, () => { begun = true; paint(); done = true; }); } catch (error) {
            if (begun && !done) throw error;      // of what it says, not of its place
            plain(line, error);
            if (!done) paint();
        }
    }

    /**
     * Have `paint` change what stands in `line`; where the line gets lower by it, it keeps its height for a moment. The panel is painted with every
     * state, so a place that is kept already keeps its first clock: only what goes now begins a new one.
     */
    function settle(line, paint) {
        if (waiting.has(line)) { paint(); return; }
        const comes = !line.offsetHeight, under = comes && underHand();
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
        if (comes && line.offsetHeight) keepClear(line, under);
        fit();
    }

    /** Whether the lower end, `high` as it would be, lies over the stop under the user's hand. */
    function covers(under, high) {
        return !!under && root.contains(under) && !el.contains(under) && !!under.closest('[data-stops]') && under.getBoundingClientRect().bottom > el.getBoundingClientRect().bottom - high;
    }

    /** Let a line that has just come wait where it would cover the stop under the user's hand. */
    function keepClear(line, under) {
        bound();
        const high = el.offsetHeight;
        if (!covers(under, high)) return;
        waiting.add(line);
        line.style.display = 'none';
        const wait = (ms, waited) => afterAwake(ms, () => {
            try {
                if (waited + ms < RESTS_MS && covers(underHand(), high)) { wait(HAND_MS / 8, waited + ms); return; }
                waiting.delete(line);
                line.style.display = '';
                fit();
            } catch (error) { plain(line, error); }
        });
        wait(HAND_MS, 0);
    }

    /** A sentence comes on top of the others, and begins in sight however the lines were scrolled. */
    function say(line, paint) {
        sentences.add(line);
        if (!line.offsetHeight) {
            el.prepend(line);
            el.scrollTop = 0;      // a drawing's Cancel sticks to the lower edge
        }
        change(line, paint);
    }
    return { el, change, say };
}

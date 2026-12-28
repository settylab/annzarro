/**
 * The only place where the page scrolls the Agents panel by itself (tests/static/test_agents_stops_marked.py). press-guard.js hears of it, for that is no scrolling of
 * the user's: what gives something and comes under their hand by it takes no press at once.
 */
import { MOVED } from './press-guard.js';

export function bring(el) {
    if (!el || !el.scrollIntoView) return;       // Node tests have no layout
    el.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    el.closest('#agents-panel')?.dispatchEvent(new Event(MOVED));
}

const GRACE_PX = 8;      // chosen: a mouse that lies there trembles

/** What the user does in the panel: once they have scrolled, moved or pressed there since a press, its answer scrolls nothing. They have gone on. */
export function createSight(root) {
    let acts = 0, pressed = 0, now = [0, 0], from = now;       // `now`, `from`: where the pointer is, and was at the last press
    const act = () => { acts += 1; };
    for (const type of ['wheel', 'touchmove', 'pointerdown', 'keydown']) root.addEventListener(type, act, { capture: true, passive: true });
    root.addEventListener('pointermove', (event) => {
        now = [event.clientX, event.clientY];
        if (Math.hypot(now[0] - from[0], now[1] - from[1]) > GRACE_PX) act();
    }, { capture: true, passive: true });
    root.addEventListener('click', (event) => {
        pressed = acts;
        from = event.detail ? [event.clientX, event.clientY] : now;      // a key's click has no place of its own
    }, true);
    return {
        now: () => acts,
        /** As it was at the user's last press here. */
        atPress: () => pressed,
        /** Bring `el` into sight, unless the user has done something here since `mark` (none: always). Returns whether it did. */
        bringSince(el, mark) {
            if (mark !== undefined && mark !== acts) return false;
            bring(el);
            return true;
        },
    };
}

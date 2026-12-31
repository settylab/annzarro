/**
 * Where the user's hand is on the page: what the page changes by itself keeps clear of what they are about to press.
 */
import { sinceAwake } from './awake.js';

export const HAND_MS = 2000;      // chosen: so long after a press or a movement the hand is still taken to be there, and the next press to be on its way
export const RESTS_MS = 10000;           // contract-value-ok: chosen, the same for a pointer that rests on a list, so that the news is not held back for as long as it lies there

const at = sinceAwake(HAND_MS);      // the last press
let x = 0, y = 0, moved = false;      // `moved`: whether the last pointermove was one, for a browser tells of one too where only the page moved under the pointer
let by = '';                      // 'mouse', 'pen' or 'touch' as the browser says it, or 'key'
/** What a browser tells of a pointer has a place; what a script makes up may have none. */
const placed = (event) => Number.isFinite(event.clientX) && Number.isFinite(event.clientY);
globalThis.addEventListener?.('pointermove', (event) => { if (!placed(event)) { moved = false; return; } moved = event.clientX !== x || event.clientY !== y; x = event.clientX; y = event.clientY; if (!by || by === 'touch') by = event.pointerType; }, { capture: true, passive: true });
for (const type of ['pointerdown', 'pointerup']) globalThis.addEventListener?.(type, (event) => { at.begin(); if (!placed(event)) return; x = event.clientX; y = event.clientY; by = event.pointerType; }, true);
globalThis.addEventListener?.('keydown', () => { at.begin(); by = 'key'; }, true);

/** Whether the last press was so short a time ago that another may follow it. */
const justPressed = () => at.ms() < HAND_MS;

/** What lies under the hand, or null: a pointer rests where it is, a finger and a key are gone some time after their press. */
export function underHand() {
    if (by === 'key' && justPressed()) return document.activeElement;
    return !by || (by === 'touch' && !justPressed()) ? null : document.elementFromPoint(x, y);
}

/** Whether the hand is at `host`: a press, a movement or a key there, or a press on one of `beside`, whose presses change what stands in it. */
export function handAt(host, beside) {
    const last = sinceAwake(RESTS_MS);      // a page that stands still for long takes in no press meanwhile, and the next one is on its way all the same
    const here = (event) => { if (event.type !== 'pointermove' || moved) last.begin(); };
    for (const type of ['pointerdown', 'pointermove', 'touchmove', 'wheel', 'keydown', 'click']) host.addEventListener(type, here, { capture: true, passive: true });
    for (const el of beside) for (const type of ['pointerdown', 'click']) el.addEventListener(type, here, true);
    return () => last.ms() < (host.matches(':hover') ? RESTS_MS : HAND_MS);
}

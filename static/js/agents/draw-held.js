/**
 * The requests this page holds (it claimed them): only the holder can open its idle gate, so only the holder shows "Draw now" (amendment 3,
 * M2-CONTRACT 3c item 4). No route: the press opens the gate here and the server learns of it from the next heartbeat.
 */
const held = new Map();      // request id -> release function
const listeners = new Set();

export const holds = (id) => held.has(id);
export function hold(id, release) { held.set(id, release); for (const fn of listeners) fn(); }
export function drop(id) { if (held.delete(id)) for (const fn of listeners) fn(); }
/** Draw now: returns whether this page held the request. */
export function drawNow(id) { const release = held.get(id); if (release) release(); return !!release; }
export function onChange(fn) { listeners.add(fn); return () => listeners.delete(fn); }

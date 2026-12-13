/**
 * The history entries an undecided preview writes (M3 contract 6.2, 6.3). A preview is not the user's view until Keep: each entry it writes
 * carries `azPreview {id, back, path}` in its history state. An entry so marked that is reached without its preview's bar (Forward after
 * Discard or Back, a reload) is not shown: the page steps back to the view before the preview. While the preview runs, and on such an entry,
 * no view is uploaded. Kept ids are remembered for the tab, as its history is.
 */
const KEPT = 'annzarro.previewsKept';
const NO_INTENT = 'annzarro.noIntentOnce';
const WALL = 'annzarro.previewWall';      // {at, id}: the lowest history position ahead that holds a preview nobody decided
/** A step the browser does not take is not waited for longer than this (chosen). */
const STEP_WAIT_MS = 3000;

let active = null;      // the preview this page shows (or is opening, or is taking back)
let serial = 0;         // counts previews begun: what was read before one is not the user's view after it
const keptNow = new Set();

const store = () => { try { return window.sessionStorage; } catch { return null; } };
const kept = () => { try { return JSON.parse(store().getItem(KEPT)) || []; } catch { return []; } };
const datasetIn = (url) => new URL(url, window.location.href).searchParams.get('dataset_path');
const markOf = (state) => (state && state.azPreview) || null;

/** A preview starts; returns its id. */
export function beginPreview() {
    serial += 1;
    active = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    return active;
}

/** The preview is over, decided or taken back. */
export function endPreview() { active = null; }

/** Keep: the preview's entries are the user's now. */
export function keepPreview() {
    if (!active) return;
    keptNow.add(active);
    setWall(null);
    try { store().setItem(KEPT, JSON.stringify([...kept(), active].slice(-20))); } catch { /* storage blocked: this page remembers */ }
    active = null;
}

const setWall = (wall) => {
    try { if (wall) store().setItem(WALL, JSON.stringify(wall)); else store().removeItem(WALL); } catch { /* storage blocked: Redo stays enabled, and steps out */ }
};
const readWall = () => { try { return JSON.parse(store().getItem(WALL)); } catch { return null; } };

/**
 * The position Redo may not reach from `position` (the step ledger's question), or null: a preview that was discarded or left stands there,
 * and a step into it is stepped out of, so Redo would do nothing.
 */
export function redoWall(position) {
    const wall = readWall();
    return wall && wall.id !== active && position < wall.at ? wall.at : null;
}

/** An entry was pushed at `position`: what stood there and above is gone. */
export function forgetWall(position) {
    const wall = readWall();
    if (wall && !active && position <= wall.at) setWall(null);
}

/** How far to step from the entry with `state` to leave a preview nobody decided; 0 when the entry may be shown. */
function stepsOutOfPreview(state = window.history.state, url = window.location.href) {
    const mark = markOf(state);
    if (!mark || mark.id === active || mark.path !== datasetIn(url) || keptNow.has(mark.id) || kept().includes(mark.id)) return 0;
    return mark.back - (state.azIdx || 0);
}

/**
 * The state an entry written from `old` to `url` starts from (app/view-history.js, its one write). `preview`: the preview whose entry this
 * push is, which marks it. A mark otherwise stays only on entries the running preview writes on its dataset.
 */
export function stateFor(old, url, preview = null) {
    if (preview) {
        setWall({ at: (old.azIdx || 0) + 1, id: preview });
        return { ...old, azPreview: { id: preview, back: old.azIdx || 0, path: datasetIn(url) } };
    }
    const mark = markOf(old);
    if (!mark || (mark.id === active && mark.path === datasetIn(url))) return old;
    const rest = { ...old };
    delete rest.azPreview;
    return rest;
}

// Back or Forward onto a preview nobody decided: nothing shows it, the page steps back out. Added when the module loads, so before the view
// history's own listener, which then never sees the step.
if (typeof window !== 'undefined' && window.addEventListener) {
    window.addEventListener('popstate', (event) => {
        const out = stepsOutOfPreview(event.state);
        if (!out) return;
        event.stopImmediatePropagation();
        window.history.go(out);
    });
}

/** Whether what is on screen may not be the user's view: a preview runs, or its entry is under it. */
export const viewUndecided = () => !!active || stepsOutOfPreview() !== 0;
export const previewSerial = () => serial;

/**
 * At page load, before the address is read: a reload during a preview lands on the view from before it, and that open writes no filter
 * intent (6.3).
 */
export function leaveUndecidedPreview() {
    const steps = stepsOutOfPreview();
    if (!steps) return Promise.resolve();
    try { store().setItem(NO_INTENT, '1'); } catch { /* storage blocked */ }
    return new Promise((resolve) => {
        const done = () => { clearTimeout(timer); window.removeEventListener('popstate', done); resolve(); };
        const timer = setTimeout(done, STEP_WAIT_MS);
        window.addEventListener('popstate', done);
        window.history.go(steps);
    });
}

/** Whether the view being applied is the one a reload left a preview for; asked once per apply, true once. */
export function takeNoIntent() {
    try {
        const was = store().getItem(NO_INTENT) === '1';
        store().removeItem(NO_INTENT);
        return was;
    } catch { return false; }
}

/**
 * The history entries an undecided preview writes (M3 contract 6.2, 6.3). A preview is not the user's view until Keep: each entry it writes
 * carries `azPreview {id, back, path}` in its history state. An entry so marked that is reached without its preview's bar (Forward after
 * Discard or Back, a reload) is not shown: the page steps back to the view before the preview. Kept ids are remembered for the tab, as its
 * history is.
 *
 * A reload can lose the history state: when the page writes its address while the browser is already reloading, the new page starts on the
 * entry with an older address of it and no state at all. The last marked entry is therefore also kept in the tab's storage (`OPEN`), with
 * the addresses it had, and a reload that finds no state takes it from there. The user's own entry gets its number back in the same way
 * (`ENTRY`); the name of its step is not kept: it may speak of a panel of a proposal that was discarded.
 *
 * `viewSettled` is the one test of whether what is on screen may be read as the user's view (M2 contract 3h): not while a preview runs or is
 * being taken back, not while a history step or a view is being applied, not on an undecided preview's entry.
 *
 * A Back or Forward counts as under way until the history says its view is applied. A step it never says so of (a popstate while the page
 * still boots, a step back out that the browser does not take, an entry the history drops) keeps `viewSettled` false for
 * `STEP_GIVE_UP_MS`, 30 s: uploads of the view are delayed that long, never made of a view in between.
 */
import { hashString, navigationType } from '../utils/last-sessions.js';
import { bareUrl } from '../utils/site-storage.js';

const KEPT = 'annzarro.previewsKept';
const NO_INTENT = 'annzarro.noIntentOnce';
const OPEN = 'annzarro.previewOpen';      // {id, back, idx, links}: the undecided preview's entry on screen, and the hashes of the addresses written to it
const ENTRY = 'annzarro.entry';      // {idx, links}: the user's entry written last, and the hashes of the addresses it may show: its own, and the one it was pushed from
const WALL = 'annzarro.previewWall';      // [{at, id, past}]: for each preview nobody decided its first history position, and the first behind it that is the user's
const MAX_LINKS = 50;      // addresses kept of one entry (chosen: far more than a preview is rewritten)
/** A step the browser does not take is not waited for longer than this (chosen). */
const STEP_WAIT_MS = 3000;
/** A step's view is said to be applied by the history; one that never is (chosen: far above an apply) does not stop uploads for good. */
const STEP_GIVE_UP_MS = 30000;

/**
 * Whose view the page last put on screen: null for the user's, else the undecided proposal `{id, leaving, home}`. It is the user's again
 * by Keep, or once a view of theirs has been applied in its place; no entry, no time and no missing answer makes it so. The write of an entry, the
 * autosave, panel sets, links and uploads ask it. `leaving`: the bar has gone, or Discard was pressed. `home`: the address
 * of the user's view, from when the user's last change was written (`proposalShown`).
 */
let shown = null;
/** How the view that came on screen last came there, `BY.step` or `BY.view`, where it is one of the user's; null: it is the proposal's. One that was overtaken, or did not open, changes nothing. */
export const BY = Object.freeze({ step: 'step', view: 'view' });
let theirs = BY.step;
const waiting = new Set();
const usersPanels = new Set();      // of the views of theirs that came since the preview began, whatever their ids
let stepping = null;    // a Back or Forward not yet applied (the timer that gives it up)
let listening = false;  // the view history applies the steps; not yet while the page boots
let started = false;    // the start has dealt with a preview the tab was left on (`leaveUndecidedPreview`)
let unapplied = false;  // a step landed and its view is not on screen yet
let serial = 0;         // counts transitions begun: what was read before one is not the user's view after it
const keptNow = new Set();
let applying = () => false;      // the page's part: a view being applied, a dataset being opened

const store = () => { try { return window.sessionStorage; } catch { return null; } };
const kept = () => { try { return JSON.parse(store().getItem(KEPT)) || []; } catch { return []; } };
const datasetIn = (url) => new URL(url, window.location.href).searchParams.get('dataset_path');
const markOf = (state) => (state && state.azPreview) || null;
const unmarked = (state) => {
    const rest = { ...state };
    delete rest.azPreview;
    return rest;
};

/** Whether `mark` is of a preview that is over and that nobody decided: its entry is shown to nobody. */
const passedOver = (mark) => !!mark && mark.id !== running() && !keptNow.has(mark.id) && !kept().includes(mark.id);

/** Whether the page stands on such an entry. */
export const onPassedOver = () => passedOver(markOf(window.history.state));

/** What is refused, and said, where the view on screen would be saved or shared as the user's. */
export const KEEP_FIRST = 'Keep or discard the proposal first.';

/** The id of the preview that runs; null once it is being taken back. */
const running = () => (shown && !shown.leaving ? shown.id : null);

/** Whether the preview `id` still runs: one that was given up on while it opened makes no entry when its answer comes after all. */
export const previewRuns = (id) => running() === id;

/** The proposal's view comes on screen. */
export const proposalCame = () => { theirs = null; };
/** A view of the user's comes, with these panels. */
export const usersViewBrings = (panels) => { for (const id of panels) usersPanels.add(id); };
/** A view of the user's stands. */
export function usersViewStands(by = BY.view) {
    theirs = by;
    for (const fn of [...waiting]) fn();
}
/** Whether a view of the user's is on screen, as far as is known: one that a step under way replaces is until that has ended. */
export const usersViewOn = () => !!theirs;
/** Whether a panel is one a view of the user's brought. */
export const isUsersPanel = (id) => usersPanels.has(id);
/** Call `fn` with how it came once a view of the user's is on screen, now where one is; returns what stops the wait. */
export function onceUsersView(fn) {
    if (theirs) { fn(theirs); return () => {}; }
    const once = () => { waiting.delete(once); fn(theirs); };
    waiting.add(once);
    return () => waiting.delete(once);
}

/** A preview starts; returns its id. The change the user made last is still to be written, as theirs. */
export function beginPreview() {
    serial += 1;
    usersPanels.clear();
    theirs = BY.step;
    shown = { id: `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`, leaving: false, home: null };
    return shown.id;
}

/** The user's last change is written, and the proposal's view is about to be applied: what is written from here is the proposal. */
export function proposalShown() {
    if (!shown || shown.home) return;
    const another = passedOver(markOf(window.history.state));      // that address holds another proposal
    shown.home = another ? bareUrl(window.location) : window.location.href;
}

/** The address of the user's view: not the proposal's, while one is on screen. */
export const usersAddress = () => (shown && shown.home) || window.location.href;

/** The proposal that what is on screen is taken from now: its id here, null for the user's view, and for their last change while a preview only begins. */
const proposalOnScreen = () => (shown && shown.home ? shown.id : null);
/**
 * Whether a view taken while `from` was on screen (null: a view of the user's) is not to be written now. A preview has its entry before its view arrives: until then
 * what is on screen, and what the user changes there, is theirs, and that entry never holds it.
 */
export const notToBeWritten = (from) => (from ? proposalGone(from) : !!(shown && shown.home));
/** The proposal a view taken now is of, null for a view of the user's, also where a preview's entry exists already. */
export const viewIsOf = () => (theirs ? null : proposalOnScreen());
/** Whether a view taken while `id` was on screen is no longer to be written: that proposal has gone, and nobody kept it. */
export const proposalGone = (id) => !!id && !(shown && shown.id === id) && !keptNow.has(id);

/** The preview's bar goes: from here a step onto its entries is stepped out of. The view is not yet the user's (`previewSettled`). */
export function closePreview() {
    serial += 1;
    if (shown) shown.leaving = true;
}

/** A view of the user's has been applied in place of the proposal that was being left. */
export function previewSettled() { if (shown && shown.leaving) shown = null; }

/** Discard's step is on its way: a change not yet written belongs to the preview, and goes with it. */
export const previewEnding = () => !!(shown && shown.leaving);
/** Whether what `applyView` resolved to means that the view is on screen, its data or its layout alone; nothing else does. */
export const viewStood = (applied) => !!applied && ['success', 'no-data'].includes(applied.status);
/** Whether the page stands on an entry of the preview: a step that ends there has shown the proposal, not the user's view. */
export const onPreviewsEntry = () => !!shown && (markOf(window.history.state) || {}).id === shown.id;

/** How the page takes a preview back before the user's switch to the dataset at `path` (agents/proposal-apply.js). */
let takeBack = null;
export function beforeSwitch(fn) { takeBack = fn; }

/**
 * A promise of the Discard a switch to `path` waits for, or null when there is nothing to take back. Where the view before did not load it
 * gives `{before, over}`: that view, and what ends the preview once another view of the user's stands.
 */
export const leaveForSwitch = (path) => (takeBack ? takeBack(path) : null);
/** The same before a link or a panel set of the user's makes its history entry, on whatever dataset. */
export const leaveForView = () => leaveForSwitch(null);

/** Whether a Back or Forward is not applied yet, as far as it is waited for. */
export const stepUnderWay = () => !!stepping;

/** A step back was asked of the browser and has not landed (`stepOutAsked`): it may still come, and a second step would add to it. */
let asked = false, askedTo = 0;
/** `to`: the entry it should land on. */
export function stepOutAsked(to) { asked = true; askedTo = to; }
export const stepOutAwaited = () => asked;
/** Whether the step that landed last was that one: the user's view comes back by no act of theirs, so its filter is not kept anew for the next switch. Further below, a Back of the user's is in it. */
let outLanded = false;
export function anyStepLanded() { outLanded = asked && ((window.history.state || {}).azIdx || 0) >= askedTo; asked = false; }
export const stepOutLanded = () => outLanded;
/**
 * Whether the page stands on an entry it is stepping out of. No step shows that entry, whenever it runs (one put off reads the address of a later moment), and none that
 * ends there says that its view is on screen: the step out does, when it lands. An entry of the preview that is still recorded, with no step out asked for, is none.
 */
export const steppingOut = () => stepsOutOfPreview() !== 0 && (asked || !onPreviewsEntry());
/** Whether one has not been applied, however long ago it was. */
export const stepUnapplied = () => unapplied;

/** The step under way has been applied (app/view-history.js says so to its subscribers). */
export function stepLanded() {
    clearTimeout(stepping);
    stepping = null;
    unapplied = false;
}

/** The view history listens from now on. Returns whether a step landed before, which it then has to apply. */
export function stepMissed() {
    listening = true;
    return unapplied;
}

/**
 * Keep: the preview's entries are the user's now. The one on screen loses its mark by `write` (as `leaveUndecidedPreview`'s); the list of kept ids is for
 * the others, and holds the last 20 of the tab, none where its storage is blocked. The entry of another proposal keeps its mark. Redo reaches the first
 * entry of the one kept over those of proposals before it.
 */
export function keepPreview(write) {
    const id = running();
    if (!id) return;
    keptNow.add(id);
    const walls = readWalls(), began = walls.find((wall) => wall.id === id);
    setWalls(walls.filter((wall) => wall.id !== id).map((wall) => (began && wall.at < began.at && !(wall.past < began.at) ? { ...wall, past: began.at } : wall)));
    setOpen(null);
    try { store().setItem(KEPT, JSON.stringify([...kept(), id].slice(-20))); } catch { /* storage blocked: this page remembers */ }
    shown = null;
    theirs = BY.step;
    try { if ((markOf(window.history.state) || {}).id === id) write(unmarked(window.history.state)); } catch { /* a frame that may not write: the list has it */ }
}

const write = (key, value) => {
    try { if (value) store().setItem(key, JSON.stringify(value)); else store().removeItem(key); } catch { /* storage blocked: Redo stays enabled, and steps out */ }
};
const read = (key) => { try { return JSON.parse(store().getItem(key)); } catch { return null; } };
const setWalls = (walls) => write(WALL, walls.length ? walls : null);
const readWalls = () => { const walls = read(WALL); return Array.isArray(walls) ? walls : []; };
const setOpen = (open) => write(OPEN, open);

/**
 * How many of `n` steps of Redo there are from `position`, `top` the last entry, and how far they go (the step ledger's question). A preview that
 * was discarded or left is none: a step into it is stepped out of. Redo passes over it to the user's own entry behind it (their view was put on
 * screen without a step back, and they went on from there), and ends before it where there is none.
 */
export function redoSteps(position, n, top = Infinity) {
    const walls = readWalls();
    let at = position, steps = 0;
    for (; steps < n; steps += 1) {
        const wall = walls.find((one) => one.at === at + 1 && one.id !== running());
        const next = wall ? wall.past : at + 1;
        if (!next || next > top) break;
        at = next;
    }
    return { steps, by: at - position };
}

/** An entry was pushed at `position`: what stood there and above is gone. */
export function forgetWall(position) {
    if (!shown) setWalls(readWalls().filter((wall) => wall.at < position));
}

/** How far to step from the entry with `state` to leave a preview nobody decided; 0 when the entry may be shown. */
export function stepsOutOfPreview(state = window.history.state, url = window.location.href) {
    const mark = markOf(state);
    if (!passedOver(mark) || mark.path !== datasetIn(url)) return 0;
    return mark.back - (state.azIdx || 0);
}

/** The proposal `of`, where nobody kept it: what is taken from one that was kept is the user's. */
const undecided = (of) => (of && !keptNow.has(of) ? of : null);

/**
 * The state an entry written from `old` to `url` starts from (app/view-history.js, its one write). `of`: the proposal the view that is written was taken
 * from (`viewIsOf`, asked as it was taken), null for a view of the user's. That alone decides whether the entry is marked, never the address: a dataset has
 * several spellings there, and before the page's first write none may stand in it. A proposal that has no entry yet, or shows while the page stands on the
 * user's, is marked too (`needsOwnEntry`). From the entry of another proposal, nobody's, the way back is that one's: to the user's.
 */
export function stateFor(old, url, of = null) {
    const id = undecided(of), mark = markOf(old), path = datasetIn(url);
    if (!id) return mark ? unmarked(old) : old;
    if (mark && mark.id === id) return mark.path === path ? old : { ...old, azPreview: { ...mark, path } };
    proposalShown();
    const at = (old.azIdx || 0) + 1;
    setWalls([...readWalls().filter((wall) => wall.at < at), { at, id }]);
    return { ...old, azPreview: { id, back: passedOver(mark) ? mark.back : old.azIdx || 0, path } };
}

/** Whether a write of a view taken from `of` would put a proposal nobody decided on an entry that is not its own, the user's or another proposal's: it has to be a new one. */
export const needsOwnEntry = (old, of) => !!undecided(of) && (markOf(old) || {}).id !== of;

/** The user's entry about to be written or stepped onto (number `idx`; null: none of theirs) is the one whose number a reload may need. A copy of the app in a frame shares the tab's storage and has no say. */
function remember(idx, url) {
    if (window.self !== window.top) return;
    const here = hashString(window.location.href), had = read(ENTRY), pushed = ((window.history.state || {}).azIdx || 0) !== idx;
    const links = !pushed && had && had.idx === idx ? had.links : [here];
    write(ENTRY, idx === null ? null : { idx, links: [...links, hashString(new URL(url, window.location.href).href)].slice(-MAX_LINKS) });
}

/** The state an entry is about to be written with, as it is; it is remembered with its address, before the write: the reload may have begun (see the top). */
export function noted(state, url) {
    const mark = markOf(state);
    const at = state.azIdx || 0;      // the user's own: no preview's any more, or the first behind one: the lowest, for a push there ends those above
    remember(mark ? null : at, url);
    if (!mark) setWalls(readWalls().filter((wall) => wall.at !== at).map((wall) => (wall.at < at && !(wall.past < at) ? { ...wall, past: at } : wall)));
    if (mark) {
        const open = read(OPEN);
        const idx = state.azIdx || 0;
        const links = open && open.idx === idx && open.id === mark.id ? open.links : [];
        setOpen({ id: mark.id, back: mark.back, idx, links: [...links, hashString(new URL(url, window.location.href).href)].slice(-MAX_LINKS) });
    } else if (read(OPEN)) {
        setOpen(null);
    }
    return state;
}

/**
 * Whether what is on screen is a preview nobody decided, being opened, shown or taken back: a reload leaves it, and it is no session of the user's.
 * Of a page that starts the entry's mark says so, until the preview is left or its address given up: no such view is opened after that.
 */
export const onUndecidedPreview = () => {
    if (shown || started) return !!shown;
    const mark = markOf(window.history.state);
    return !!mark && !keptNow.has(mark.id) && !kept().includes(mark.id);
};

/** A reload that lost the state of the user's own entry: the entry gets its number back. */
function recoverNumber(write) {
    const entry = read(ENTRY), here = hashString(window.location.href);
    if (!entry || window.history.state || navigationType(window.performance) !== 'reload' || !entry.links.includes(here)) return;
    write({ azIdx: entry.idx });
}

/** A reload that lost the state of a preview's entry: the entry gets it back, by `write`. */
function recoverState(write) {
    if (window.self !== window.top) return;      // the mark is the tab's page's: a copy of the app in a frame of it has no say
    recoverNumber(write);
    const open = read(OPEN);
    if (!open || markOf(window.history.state)) return;      // kept until the step out has landed (the popstate listener): this page may be reloaded too
    if (window.history.state || navigationType(window.performance) !== 'reload' || !open.links.includes(hashString(window.location.href))) {
        setOpen(null);      // an entry or a link of the user's, not the preview
        return;
    }
    const azPreview = { id: open.id, back: open.back, path: datasetIn(window.location.href) };
    write({ azIdx: open.idx, azPreview });
}

// Back or Forward onto a preview nobody decided: nothing shows it, the page steps back out. Added when the module loads, so before the view
// history's own listener, which then never sees the step.
if (typeof window !== 'undefined' && window.addEventListener) {
    window.addEventListener('popstate', (event) => {
        if (event.state && event.state.azPage) {      // the view history applies these; until it has, the screen is between two views
            serial += 1;
            stepLanded();
            unapplied = true;
            stepping = setTimeout(() => { stepping = null; }, STEP_GIVE_UP_MS);
        }
        const out = stepsOutOfPreview(event.state);
        if (!out) {
            const users = event.state && event.state.azPage && !markOf(event.state);
            remember(users ? event.state.azIdx || 0 : null, window.location.href);      // the entry kept for a reload is always the one on screen
            if (!markOf(event.state)) setOpen(null);      // the address is no longer the preview's
            return;
        }
        event.stopImmediatePropagation();
        stepOutAsked((event.state.azIdx || 0) + out);
        window.history.go(out);
    });
}

/** How the page says that a view is being applied (app/proposal-host.js). */
export function viewBusyWhen(test) { applying = test; }

/** The one test of whether the view on screen may be read as the user's (see the top of this file). `busy`: another test of whether a view is being applied. */
export function viewSettled(busy = applying) {
    if (typeof window === 'undefined') return true;
    if (shown || stepping || (unapplied && !listening) || (!started && stepsOutOfPreview() !== 0)) return false;
    return !busy();
}
export const viewEpoch = () => serial;

/**
 * At page load, before the address is read: a reload during a preview lands on the view from before it, and that open writes no filter
 * intent (6.3). Resolves false where the step out has not landed in time: the page then opens without the address, which loses the
 * proposal it held; the entry stays a preview's, stepped out of when it is reached again. The step may land later: the view history shows
 * its view, from its own start on if it landed before that (`stepMissed`).
 * @param {(state: Object, url?: string) => void} write - puts a state, and an address, on the entry on screen (app/view-history.js, which
 *   makes the history writes)
 */
export function leaveUndecidedPreview(write) {
    recoverState(write);
    const steps = stepsOutOfPreview();
    if (!steps) { started = true; return Promise.resolve(true); }
    try { store().setItem(NO_INTENT, '1'); } catch { /* storage blocked */ }
    return new Promise((resolve) => {
        const done = () => {
            clearTimeout(timer);
            window.removeEventListener('popstate', done);
            stepLanded();
            const { state } = window.history;
            const left = stepsOutOfPreview() === 0;
            if (!left) write({ ...state, azPreview: { ...state.azPreview, path: null } }, bareUrl(window.location));
            started = true;
            resolve(left);
        };
        const timer = setTimeout(done, STEP_WAIT_MS);
        window.addEventListener('popstate', done);
        window.history.go(steps);
    });
}

/** Whether the view being applied is the one a reload left a preview for; asked once per apply, true once. */
export function takeNoIntent() {
    try {
        if (store().getItem(NO_INTENT) !== '1') return false;      // nothing marked: no write (the boot asks once, whatever a stage frame's host is doing)
        store().removeItem(NO_INTENT);
        return true;
    } catch { return false; }
}

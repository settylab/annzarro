/**
 * "Let this agent see my current view" (amendment 1, "What the agent may know about the open view"; M2 contract 3a).
 *
 * Only while one allowed, unpaused grant has the user's tick does the page send anything: the view the page has APPLIED (`captureView()`,
 * never what the address says: a link waiting for Open is not the user's view, M2-CONTRACT 3h item 2) and the per-panel records `annzarroHeadless.inspect()` makes, as `PUT view`. No tick, no request: `viewSharing` is the one
 * test of that, and the uploader asks it before every send. A panel with no record yet is sent as null. A request goes only when what
 * would be sent changed, or the server says it holds none (`state.view_held` false, contract 3e item 3), or the last send is old.
 */
import { collectTileIds } from '../utils/deeplink.js';
import { ms, bodyOf, refusal } from './contract.js';
import { viewSettled, viewEpoch } from '../app/preview-entry.js';

/**
 * Whether the user has let an agent see the view of this page: an allowed, unpaused grant that has the tick, and agents are not paused. An
 * agent that belongs to another page sees that one's; one from before pages (no `page`) sees any.
 */
// export-unused-ok: the guard is unit-tested on its own (agents-view-upload.test.mjs)
export function viewSharing(state) {
    return sharing(state).length > 0;
}

const sharing = (state) => (!state || state.paused ? []
    : (state.grants || []).filter((g) => g.status === 'allowed' && g.see_view === true && !g.paused && (g.page === undefined || g.page === 'here')));

/** What the agents that see the view may do, as far as the user has decided it: another value when the user decided something on one of them. */
const rightsIn = (state) => JSON.stringify(sharing(state).map((g) => [g.id, g.version]));

/**
 * The body of `PUT view` from a view, the panel records (`inspect()`'s object keyed by panel id, or null when the page cannot say) and
 * `dormant`: how many parts of the user's kept filter this dataset lacks. Only that count goes: never the parts themselves (filter-intent design, M2).
 * `drawn`: the open plots the user added from an agent's drawing (`{panel id: drawing id}`), left out where there are none. `page` is this page load's id (16 hex) and `dataset` the open dataset's path as the listing spells it; the view has no such key and gains none.
 */
// export-unused-ok: the body's shape is unit-tested on its own
export function viewBody(view, ids, records, dormant, page, dataset, drawn = {}) {
    const added = Object.fromEntries(Object.entries(drawn).filter(([id]) => ids.includes(id)));
    const body = { page, dataset, view, panels: panelRecords(ids, records), dormant, ...(Object.keys(added).length ? { drawn: added } : {}) };
    // the contract's shape judges the body; a refused key keeps the sentence of the check it replaced, and the first failing key stays the same
    const refused = REFUSED[refusal(bodyOf('view_put'), { ...body, page: String(page) })];
    if (refused) throw new Error(refused);
    return body;
}

const REFUSED = {
    page: 'the page id is 16 hex characters',
    dataset: 'the dataset is the open dataset\'s path',
    dormant: `the dormant count is a whole number from 0 to ${bodyOf('view_put').properties.dormant.maximum}`,
};

/** The panel records a body carries (`PUT view`, a proposal's result): for each tile what `inspect()` says of it, null when it says nothing. */
// export-unused-ok: held by annzarro/tests/js/agents-proposals.test.mjs
export function panelRecords(ids, records) {
    // inspect() answers an object keyed by panel id; a list of records is read the same way
    const byId = Array.isArray(records) ? Object.fromEntries(records.filter(Boolean).map((r) => [r.panel, r])) : (records || {});
    const panels = {};
    for (const id of ids) {
        const r = byId[id];
        panels[id] = r ? { state: r.state ?? null, message: r.message ?? null, coverage: r.coverage ?? null, notices: r.notices ?? [] } : null;
    }
    return ids.length ? panels : null;
}

/** This page load's id: 16 hex, made once (the server keeps the newest upload of each page, M2-CONTRACT 3h L16). */
// export-unused-ok: unit-tested on its own
export function newPageId(random = globalThis.crypto) {
    const bytes = new Uint8Array(8);
    random.getRandomValues(bytes);
    return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

/** The panel ids a view names, in layout order (the one definition the page's restore uses). */
// export-unused-ok: unit-tested on its own
export const panelIdsOf = (view) => (view && view.layout && Array.isArray(view.layout.hierarchy) ? collectTileIds(view.layout.hierarchy) : []);

/** The server forgets an upload after 30 minutes (C5): an unchanged view is sent again after this long (chosen: well under that, 10 minutes). */
const RESEND_MS = ms('viewResendS');

/**
 * @param {object} env
 * @param {(body: object) => Promise<void>} env.send
 * @param {() => Promise<object|null>} env.readView - the applied view (`captureView()`), null when none is applied; no default: the address is never read
 * @param {() => Promise<object[]|null>} [env.readRecords] - inspect() of every open tile
 * @param {() => string|null} env.readDataset - the open dataset's path as the listing spells it, null when none is open and restored
 * @param {() => boolean} [env.cardShowing] - whether a link card or a set card (a question to open something) is showing: nothing goes while it is
 * @param {() => boolean} [env.settled] - whether the screen holds a settled, applied, decided view (app/preview-entry.js)
 * @param {() => number} [env.epoch] - changes when a transition begins: a view read before it is not sent
 * @param {string} [env.page] - this page load's id (made here when absent)
 * @param {() => number} [env.now] - the clock (a test passes its own)
 * @param {() => boolean} [env.isLocked] - whether this page is locked: a locked page sends nothing, whatever the server holds
 * @param {() => void} [env.soon] - called when a view should go but cannot yet (no dataset open, not settled, a card): the caller offers the state again shortly
 * @param {() => object} [env.readDrawn] - `{panel id: drawing id}` of the plots added from an agent's drawing
 * @param {() => Promise<number>} env.readDormant - the count of the kept filter's parts this dataset lacks (no default: a wrong 0 is worse than no upload)
 */
export function createViewUploader({ send, readDormant, readView, readDataset, cardShowing = () => false, readDrawn = () => ({}), settled = viewSettled, epoch = viewEpoch, page = newPageId(), readRecords = defaultReadRecords, now = Date.now, soon = () => {}, isLocked = () => false }) {
    if (typeof readView !== 'function' || typeof readDataset !== 'function') throw new Error('a wrong view is worse than none: the applied view and the open dataset are required');
    let last = null;
    let heldAnswer = null;
    let lastAt = 0;
    let refused = null;   // a view the server refused (409: no grant holds its dataset), and the rights then: not sent again until one of the two changes
    let busy = false;
    // only a settled, applied, decided view is read, and nothing while a card waits (3h item 2): asked on every path, by the uploader itself
    const waits = () => isLocked() || cardShowing() || !settled();
    return {
        /** Another dataset is open, or none: the server no longer gives the view it has, so the next one goes also where it is the same. */
        forget() { last = null; },
        /**
         * Called with each state answer: sends when sharing is on and the view changed, the last send is old, or the server says it holds
         * none (`view_held` false: Lock elsewhere, Pause all, a restart); forgets what it sent when sharing is off. One send per answer.
         */
        async onState(state) {
            if (!viewSharing(state)) { last = null; lastAt = 0; heldAnswer = null; return false; }
            if (busy) return false;
            const notYet = () => { if (!isLocked()) soon(); return false; };
            if (waits()) return notYet();
            busy = true;
            let sig = null;
            const rights = rightsIn(state);
            const readAt = epoch();
            try {
                const dataset = readDataset();
                if (!dataset) return notYet();
                const view = await readView();
                if (!view) return notYet();
                const body = viewBody(view, panelIdsOf(view), await readRecords(), await readDormant(), page, dataset, readDrawn());
                sig = JSON.stringify(body);
                if (refused && sig === refused.sig && rights === refused.rights) return false;
                // `=== false`: a server that does not say (an older one) never triggers it. One send per answer: the same answer offered again
                // (an unchanged poll) is not read as "still none held" while the send it caused may be on its way.
                const noneHeld = state.view_held === false && heldAnswer !== state;
                if (sig === last && now() - lastAt < RESEND_MS && !noneHeld) return false;
                // a transition began while this was read, or another dataset is open: what was read may be neither view
                if (waits() || epoch() !== readAt || readDataset() !== dataset) return notYet();
                if (noneHeld) heldAnswer = state;
                await send(body);
                last = sig;
                lastAt = now();
                return true;
            } catch (error) {
                heldAnswer = null;
                if (error && error.status === 409) refused = { sig, rights };
                return false;
            } finally {
                busy = false;
            }
        },
    };
}

async function defaultReadRecords() {
    const headless = globalThis.annzarroHeadless;
    return headless && typeof headless.inspect === 'function' ? headless.inspect() : null;
}

/** How long the page is given to draw before its result is sent as it stands (chosen). */
const SETTLE_MS = 60000;

/** `inspect()` of every open tile of `view`, the one on screen, once the page has drawn, in the body's form; null when the page cannot say. */
export async function pageRecords(view) {
    const headless = globalThis.annzarroHeadless;
    if (!headless || typeof headless.inspect !== 'function') return null;
    const ids = panelIdsOf(view);
    if (headless.settled) await headless.settled(ids, { timeoutMs: SETTLE_MS });
    return panelRecords(ids, await headless.inspect());
}

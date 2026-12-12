/**
 * "Let this agent see my current view" (amendment 1, "What the agent may know about the open view"; M2 contract 3a).
 *
 * Only while one allowed, unpaused grant has the user's tick does the page send anything: its view (the one it already writes into the
 * address) and the per-panel records `annzarroHeadless.inspect()` makes, as `PUT view`. No tick, no request: `viewSharing` is the one
 * test of that, and the uploader asks it before every send. A panel with no record yet is sent as null. A request goes only when what
 * would be sent changed, or the server says it holds none (`state.view_held` false, contract 3e item 3), or the last send is old.
 */
import { parseDeepLinkLocation, decodeViewPayload, collectTileIds } from '../utils/deeplink.js';

/** Whether the user has let an agent see the view: an allowed, unpaused grant that has the tick, and agents are not paused. */
// export-unused-ok: the guard is unit-tested on its own (agents-view-upload.test.mjs)
export function viewSharing(state) {
    if (!state || state.paused) return false;
    return (state.grants || []).some((g) => g.status === 'allowed' && g.see_view === true && !g.paused);
}

/**
 * The body of `PUT view` from a view, the panel records (`inspect()`'s object keyed by panel id, or null when the page cannot say) and
 * `dormant`: how many parts of the user's kept filter this dataset lacks. Only that count goes: never the parts themselves (filter-intent design, M2).
 */
// export-unused-ok: the body's shape is unit-tested on its own
export function viewBody(view, ids, records, dormant) {
    if (!Number.isInteger(dormant) || dormant < 0) throw new Error('the dormant count is a whole number');
    // inspect() answers an object keyed by panel id; a list of records is read the same way
    const byId = Array.isArray(records) ? Object.fromEntries(records.filter(Boolean).map((r) => [r.panel, r])) : (records || {});
    const panels = {};
    for (const id of ids) {
        const r = byId[id];
        panels[id] = r ? { state: r.state ?? null, message: r.message ?? null, coverage: r.coverage ?? null, notices: r.notices ?? [] } : null;
    }
    return { view, panels: ids.length ? panels : null, dormant };
}

/** The panel ids a view names, in layout order (the one definition the page's restore uses). */
// export-unused-ok: unit-tested on its own
export const panelIdsOf = (view) => (view && view.layout && Array.isArray(view.layout.hierarchy) ? collectTileIds(view.layout.hierarchy) : []);

/** The server forgets an upload after 30 minutes (C5): an unchanged view is sent again after this long (chosen: well under that, 10 minutes). */
const RESEND_MS = 10 * 60 * 1000;

/**
 * @param {object} env
 * @param {(body: object) => Promise<void>} env.send
 * @param {() => Promise<object|null>} [env.readView] - the view in the address, decoded
 * @param {() => Promise<object[]|null>} [env.readRecords] - inspect() of every open tile
 * @param {() => number} [env.now] - the clock (a test passes its own)
 * @param {() => boolean} [env.isLocked] - whether this page is locked: a locked page sends nothing, whatever the server holds
 * @param {() => Promise<number>} env.readDormant - the count of the kept filter's parts this dataset lacks (no default: a wrong 0 is worse than no upload)
 */
export function createViewUploader({ send, readDormant, readView = defaultReadView, readRecords = defaultReadRecords, now = Date.now, isLocked = () => false }) {
    let last = null;
    let heldAnswer = null;
    let lastAt = 0;
    let refused = null;   // a view the server refused (409: no grant holds its dataset): not sent again until the view changes
    let busy = false;
    return {
        /**
         * Called with each state answer: sends when sharing is on and the view changed, the last send is old, or the server says it holds
         * none (`view_held` false: Lock elsewhere, Pause all, a restart); forgets what it sent when sharing is off. One send per answer.
         */
        async onState(state) {
            if (!viewSharing(state)) { last = null; lastAt = 0; heldAnswer = null; return false; }
            if (busy || isLocked()) return false;
            busy = true;
            let sig = null;
            try {
                const view = await readView();
                if (!view) return false;
                const body = viewBody(view, panelIdsOf(view), await readRecords(), await readDormant());
                sig = JSON.stringify(body);
                if (sig === refused) return false;
                // `=== false`: a server that does not say (an older one) never triggers it. One send per answer: the same answer offered again
                // (an unchanged poll) is not read as "still none held" while the send it caused may be on its way.
                const noneHeld = state.view_held === false && heldAnswer !== state;
                if (sig === last && now() - lastAt < RESEND_MS && !noneHeld) return false;
                if (isLocked()) return false;
                if (noneHeld) heldAnswer = state;
                await send(body);
                last = sig;
                lastAt = now();
                return true;
            } catch (error) {
                heldAnswer = null;
                if (error && error.status === 409) refused = sig;
                return false;
            } finally {
                busy = false;
            }
        },
    };
}

async function defaultReadView() {
    const link = parseDeepLinkLocation(globalThis.location);
    return link && link.payload ? decodeViewPayload(link.payload) : null;
}

async function defaultReadRecords() {
    const headless = globalThis.annzarroHeadless;
    return headless && typeof headless.inspect === 'function' ? headless.inspect() : null;
}

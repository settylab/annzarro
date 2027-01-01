/**
 * The page side of a derived source on its consumers' hosts (a plot's or a table's container), written once for every
 * provider: the gene score (utils/score-source.js), the cell grouping (G8a), and the tables' score columns.
 *
 * TWO PARTS.
 *
 * - `createHostBinding(spec)`: one provider's RECORDS, one per (host, role): the handle a role reads, the setting it
 *   was made for, what the plot last drew, the waiters of a load that keeps the drawing. With them, what every
 *   provider needs and nobody should copy: whether the host is on screen (one IntersectionObserver per host, whoever
 *   asks), whether the host still reads the record (`stillUsed`), a repaint batched over a burst of progress frames, a
 *   redraw of the panel when the values it drew changed, and a load that waits for a pending value while the plot has
 *   a drawing to keep (`loadWhenReady`).
 *
 * - THE PAINTER (`painter`, one for the page): what a host says. Every provider is a source of notices
 *   (`painter.register({id, entries, placeholder})`; a binding registers itself); `painter.paint(host)` collects what
 *   EVERY provider has on that host, shows the worst (utils/source-notices.js `worstNotice`) and remembers whose notice it
 *   shows. Work on its way and a question are said by the loading display (utils/wait.js), over what the host holds: with
 *   the count the source has, or a moving band where it has none; every other notice is a card. The
 *   action registry (utils/source-actions.js) routes a notice's button to that provider, by its id. So a plot with a
 *   score on x and a grouping on colour shows one notice, the grouping's Compute computes the grouping, and a score's
 *   event never wipes the grouping's notice.
 *
 * A provider's painter id and its action provider id are the same string ('plot-score', 'table-score').
 */
import { worstNotice, paintNotice, progressBar, withTry, paintUnasked, isWork, isQuestion } from './source-notices.js';
import { askPolicy } from './ask-policy.js';
import { VOCABULARY } from './vocabulary.js';
import { actions } from './source-actions.js';
import { beginWork, reportWork, isDrawing, onSettleChange } from './settle-bus.js';
import { wait } from './wait.js';
import { WAIT } from './wait-words.js';
import { onSourceEdit, inPause, waitsForValue } from './derived-sources.js';
import { dependsOn } from './panel-references.js';
import { restsUnseen } from './rests-unseen.js';

/** The axes a source can be an x, y or z of; their notice may block the plot (a placeholder instead of a drawing). */
const AXIS_ROLES = Object.freeze(['x', 'y', 'z']);

/** States that pass by themselves: asked for, queued or computed. The others last until the user acts. */
export const PENDING = Object.freeze(['idle', 'estimating', 'queued', 'computing', 'updating']);

/** Hover entries have a role each (`hover:<source>:<option>`): they say nothing over the plot. */
export const isHover = (role) => typeof role === 'string' && role.startsWith('hover');

/** Whether a plot shows a drawing now (not a placeholder): a switch keeps it until the new data is there. */
function hasDrawing(host) {
    return !!(host && host._fullLayout && Array.isArray(host.data) && host.data.length && !host.querySelector('.coverage-placeholder'));
}

/** The panel id of a host: a plot's container id, or what a table's container carries. */
export function panelIdOf(host) {
    return host && typeof host.id === 'string' && host.id.startsWith('plot-container-')
        ? host.id.slice('plot-container-'.length) : (host && host.__azPanelId) || null;
}

// ---------------------------------------------------------------------------------------------- the painter

/**
 * @typedef {Object} NoticeSource
 * @property {string} id - the provider's id, the same as its action provider's
 * @property {(host: HTMLElement) => Array<{role: string, snap: Object, notice: (Object|null), rec?: Object}>} entries
 *   what it has to say on this host now: one entry per role it serves there (a notice of null says nothing)
 * @property {(host: HTMLElement, notice: Object) => void} [placeholder] - draws an axis that cannot be drawn
 */

/** The key of the painter's say in the loading display: an operation of the panel has its own (panels/plot-utilities/plot-make.js). */
const SAY = 'painter';

/**
 * What the loading display says for a notice, or null for a notice that is a card: work on its way (with Cancel, and the
 * count when the source has one) or a question (with its buttons, the first one filled). A state that waits for the page
 * (`wait.rest`) is a line with no button.
 * @param {HTMLElement} host
 * @param {Object} notice
 * @param {Object} snap
 * @param {{covers: (panelId: string, level: string) => boolean}} policy - the panel ticks (utils/ask-policy.js)
 */
function sayOf(host, notice, snap, policy) {
    const work = isWork(notice);
    if (!work && !isQuestion(notice)) return null;
    // a table's build is every panel's that reads the table: one panel's Cancel leaves it while that panel has a wait of its own (utils/wait.js)
    const say = { ...(notice.wait || { text: notice.headline }), ...(notice.state === 'building' ? { apart: true } : {}) };
    const ways = (notice.actions || []).filter(([name]) => actions.available(name, host));
    const go = ([name]) => () => actions.run(name, host);
    const tick = !work && notice.tick ? { tick: { id: notice.tick, ticked: policy.covers(panelIdOf(host), notice.tick) } } : {};
    if (!work || say.rest) return { ...say, ...tick, ask: ways.map((way, i) => [way[1], go(way), !work && i === 0, way[0]]) };
    const cancel = ways.find(([name]) => name === 'score-cancel');
    return { ...say, ...progressBar(snap), ...(cancel ? { cancel: go(cancel), cancelLabel: cancel[1] } : {}) };
}

/**
 * A painter of hosts. The page has one (`painter`); a test makes its own.
 * @param {Object} [options]
 * @param {(host: HTMLElement, notice: (Object|null), opts: Object) => void} [options.paint] - source-notices.js paintNotice
 * @param {(host: HTMLElement, say: (Object|null), key: string) => void} [options.say] - the loading display: utils/wait.js
 * @param {(host: HTMLElement, level: (string|null)) => void} [options.unasked] - the strip's tag "Runs without asking":
 *   source-notices.js paintUnasked
 * @param {{get: (panelId: string) => (string|null), onChange: Function}} [options.policy] - the panel ticks (utils/ask-policy.js)
 */
// export-unused-ok: the page's painter is made here; a test makes one with its own recorders
export function createPainter({ paint = paintNotice, say = wait, unasked = paintUnasked, policy = askPolicy } = {}) {
    /** @type {Map<string, NoticeSource>} */
    const sources = new Map();
    /** host -> {shown: whose notice the host shows} */
    const states = new WeakMap();
    /** The hosts painted, to paint again when a panel's tick changes (the ones gone from the page are forgotten). */
    const seen = new Set();

    function paintHost(host) {
        if (!host) return;
        const all = [];
        for (const source of sources.values()) {
            for (const e of source.entries(host) || []) all.push({ ...e, provider: source.id, source });
        }
        const blocking = all.filter(e => AXIS_ROLES.includes(e.role) && e.notice && e.notice.blocksAxis);
        const axisNotice = worstNotice(blocking.map(e => e.notice));
        const axisEntry = blocking.find(e => e.notice === axisNotice) || null;
        const worst = worstNotice(all.map(e => e.notice));
        const shownEntry = all.find(e => e.notice === worst) || null;
        states.set(host, { shown: shownEntry ? { provider: shownEntry.provider, role: shownEntry.role, rec: shownEntry.rec || null } : null });
        // the work or the question is the loading display's; the buttons run after `shown` is set, so they go to this provider
        const saying = shownEntry && sayOf(host, shownEntry.notice, shownEntry.snap, policy);
        const how = say(host, saying, SAY);
        // an axis that cannot be drawn: nothing truthful can be shown, so the plot area says it, as a placeholder
        paint(host, worst, { overlay: !axisEntry && !saying && !(worst && (worst.tagOnly || worst.noCard)), tag: how !== 'badge' });
        // the panel's tick, in its strip, whatever the host says now
        seen.add(host);
        unasked(host, policy.get(panelIdOf(host)));
        if (axisEntry) {
            const placed = host.__sourcePlaceholder || (typeof host.querySelector === 'function' && host.querySelector('.coverage-placeholder'));
            if (!saying && placed && axisEntry.source.placeholder) axisEntry.source.placeholder(host, axisEntry.notice);
            return;
        }
        host.__sourcePlaceholder = false;
    }

    policy.onChange(() => {
        for (const host of [...seen]) {
            if (!host.isConnected) seen.delete(host); else paintHost(host);
        }
    });

    return {
        /**
         * Add a source of notices. @returns {() => void} the way to remove it
         * @param {NoticeSource} source
         */
        register(source) {
            if (sources.has(source.id)) throw new Error(`Notice source '${source.id}' is already registered`);
            sources.set(source.id, source);
            return () => { if (sources.get(source.id) === source) sources.delete(source.id); };
        },
        /** Say what every provider on this host has to say: the worst of it. */
        paint: paintHost,
        /** Whose notice the host shows: {provider, role, rec}, or null. */
        shownOf: (host) => (host && states.has(host) ? states.get(host).shown : null),
        ids: () => [...sources.keys()]
    };
}

/** The page's painter. */
export const painter = createPainter();

// a notice's button goes to the provider whose notice it is
actions.routeBy((host) => { const shown = painter.shownOf(host); return shown ? shown.provider : null; });

// ---------------------------------------------------------------------------------------------- visibility

/** host -> {visible, observer, listeners: Set<() => void>}: one observer per host, whichever providers ask. */
const SEEN = new WeakMap();
/** The hosts with an observer (SEEN cannot be walked), and whether every host counts as seen (a headless export: the page is no window). */
const WATCHED = new Set();
let _allSeen = false;

/**
 * A headless export draws every panel of a set whether or not its tile is inside the window: with `on`, every connected host counts
 * as on screen, and the plots that were waiting for their place are told.
 * @param {boolean} on
 */
export function seeEverything(on) {
    _allSeen = !!on;
    for (const host of [...WATCHED]) {
        const seen = SEEN.get(host);
        if (seen) for (const fn of [...seen.listeners]) fn();
    }
}
/** Whether every host counts as seen (`seeEverything`): nobody is at the page, so a table's filter computes its score off screen too. */
export const everythingSeen = () => _allSeen;

/**
 * Whether a host is on screen: what its observer last reported, false until it first reports (a plot is not asked for
 * before the page knows it is seen, or an off-screen plot would be computed at its first pump), and true where there is no
 * observer.
 */
export function isVisible(host) {
    if (!host || !host.isConnected) return false;
    if (_allSeen) return true;
    const seen = SEEN.get(host);
    return !seen || seen.visible !== false;
}

// export-unused-ok: the visibility test drives it with a fake observer
export function watchVisibility(host, listener) {
    let seen = SEEN.get(host);
    if (!seen) {
        seen = { visible: typeof IntersectionObserver === 'undefined', observer: null, listeners: new Set(), unsaid: new Set() };
        SEEN.set(host, seen);
        WATCHED.add(host);
        if (typeof IntersectionObserver !== 'undefined') {
            seen.observer = new IntersectionObserver((entries) => {
                const now = !!entries[entries.length - 1].isIntersecting;
                const first = seen.unsaid;
                seen.unsaid = null;
                if (now === seen.visible) { for (const fn of first || []) fn(); return; }
                seen.visible = now;
                for (const fn of [...seen.listeners]) fn();
            });
            seen.observer.observe(host);
        }
    }
    seen.listeners.add(listener);
}

/** Whether a host is known to be off screen; before its observer's first report nothing is known, and `listener` hears when it is. */
function offScreen(host, listener) {
    const seen = SEEN.get(host);
    if (isVisible(host)) return false;
    if (!seen || !seen.unsaid) return true;
    seen.unsaid.add(listener);
    return false;
}

function unwatchVisibility(host, listener) {
    const seen = SEEN.get(host);
    if (!seen) return;
    seen.listeners.delete(listener);
    if (seen.unsaid) seen.unsaid.delete(listener);
    if (seen.listeners.size) return;
    if (seen.observer) seen.observer.disconnect();
    SEEN.delete(host);
    WATCHED.delete(host);
}

// ---------------------------------------------------------------------------------------------- one provider's records

/** Every binding made on this page: a plot that draws again asks each to let go of what it no longer reads. */
const BINDINGS = new Set();

/**
 * A plot is about to draw: every provider's record the plot no longer reads goes, and with it the notice it said. A
 * record that ended in a refusal never changes again, so nothing else would tell it that the axis moved on.
 * @param {HTMLElement} host
 */
export function sweepStaleRecords(host) {
    for (const binding of BINDINGS) binding.sweep(host);
}

// a plot on screen drawn from values its source no longer has is drawn again: work under way until it is
reportWork(() => ([...BINDINGS].some((b) => b.hosts().some((host) => isVisible(host) && b.drawnFromEarlier(host))) ? ['a plot to draw from new values'] : []));
// one off screen computes nothing until it is seen, so nobody waits for it; asked for itself (its file, its copy), it says what it shows
reportWork((host) => (host && !isVisible(host) && (waitsForValue(panelIdOf(host), true)
    || [...BINDINGS].some((b) => b.drawnFromEarlier(host)) || [...chainOf(panelIdOf(host))].some(inPause)) ? [VOCABULARY.progress.offScreenWork] : []));

/** From an edit to the badge of a plot it changes: the pause after an edit (350 ms) and the badge's own wait (250 ms). */
const EDIT_BADGE_MS = 600;
/** The plots an edit is changing -> {due}: whether their badge is due. An edit that goes through several panels has one clock, from its start. */
const EDITED = new Map();
let _looking = false;

/** The panel and every panel it is computed from. */
function chainOf(panelId) {
    const chain = new Set([panelId]);
    for (const id of chain) for (const up of dependsOn(id)) chain.add(up);
    return chain;
}

/** Whether an edit is still on its way to the plot. What was refused, failed, was stopped, asks first or is off screen is not. */
const stillChanging = (host) => hasDrawing(host) && isVisible(host)
    && (isDrawing(host) || waitsForValue(panelIdOf(host)) || [...chainOf(panelIdOf(host))].some(inPause));

function lookAtEdited() {
    _looking = false;
    for (const [host, { due }] of [...EDITED]) {
        const on = stillChanging(host);
        if (!on) EDITED.delete(host);
        if (due) wait(host, on ? { text: WAIT.updating, under: true } : null, 'edit');
    }
}

function lookSoon() {
    if (_looking || !EDITED.size) return;
    _looking = true;
    setTimeout(lookAtEdited, 0);      // after the turn: one step of a chain has then told the next
}

onSettleChange(lookSoon);
onSourceEdit((id) => {
    for (const host of new Set([...BINDINGS].flatMap((b) => b.hosts()))) {
        if (EDITED.has(host) || !hasDrawing(host) || !chainOf(panelIdOf(host)).has(id)) continue;
        const edit = { due: false };
        EDITED.set(host, edit);
        setTimeout(() => { if (EDITED.get(host) === edit) { edit.due = true; lookAtEdited(); } }, EDIT_BADGE_MS);
    }
});

/**
 * One provider's records on the page's hosts, registered with the painter.
 * @param {Object} spec
 * @param {string} spec.id - the provider's id: its notices' and its actions'
 * @param {(host: HTMLElement, role: string, setting: Object, onChange: (snap: Object) => void) => Object} spec.open -
 *   a record's own fields for this setting, with at least `handle` (read, release, sharers): what the role reads, and
 *   `consumer` ({kind, role, panelId, host}): who reads it, which `describe` is given
 * @param {(rec: Object, setting: Object) => boolean} spec.matches - whether a record still serves this setting
 * @param {(snap: Object, ctx: {role: string, sharers: number, consumer?: Object}) => (Object|null)} spec.describe - the notice
 *   of a snapshot; `consumer` is the watch's consumer ({kind, role, panelId, host}) when `open` returns it as the record's
 *   `consumer`, so a provider can word a notice from what its panel knows
 * @param {(rec: Object) => boolean} [spec.stillUsed] - whether the host still reads what the record holds
 * @param {(rec: Object, snap: Object) => boolean} [spec.stale] - whether what the plot drew for a record that has no
 *   value says something the new state does not (its coverage in the strip): the plot is drawn again
 * @param {(host: HTMLElement) => void} [spec.refresh] - draw the panel again (its values changed)
 * @param {(host: HTMLElement, rec: Object, snap: Object) => boolean} [spec.update] - what changed is a look the figure can take
 *   in place (a rename, an order, a color): it does that and says true, and the panel is not drawn again; false: `refresh`
 * @param {() => void} [spec.visibilityChanged] - a host of this provider came on screen or left it
 * @param {(host: HTMLElement, notice: Object) => void} [spec.placeholder] - draws an axis that cannot be drawn
 * @param {ReturnType<typeof createPainter>} [spec.painter] - the page's by default
 * @param {number} [spec.paintMs] - a burst of changes is painted once, this long after the first
 * @param {Function} [spec.setTimer]
 */
export function createHostBinding({ id, open, matches, describe, stillUsed = () => true, stale = () => false, refresh = () => {}, update = () => false,
    visibilityChanged = () => {},
    placeholder = null, painter: own = painter, paintMs = 120, setTimer = (fn, ms) => setTimeout(fn, ms) }) {
    /** host -> Map(role -> record) */
    const HOSTS = new WeakMap();
    /** hosts with records */
    const live = new Set();
    /** hosts with a paint or a refresh due */
    const due = new WeakMap();

    /** One listener per host: the provider's own, and a repaint (the notice of a plot that waits for the screen changes with it). */
    const seenListeners = new WeakMap();
    function onSeen(host) {
        let fn = seenListeners.get(host);
        if (!fn) {
            fn = () => { visibilityChanged(); restIfUnseen(host); schedulePaint(host); };
            seenListeners.set(host, fn);
        }
        return fn;
    }

    /** A load that waits here for a value out of sight: whoever told the panel does not wait with it. */
    function restIfUnseen(host) {
        if ([...recordsOf(host).values()].some((rec) => rec.waiters.length) && offScreen(host, onSeen(host))) restsUnseen(panelIdOf(host));
    }

    const roleWord = (role) => (role === 'color' ? 'colour' : (isHover(role) ? 'hover' : role));

    function recordsOf(host) {
        let map = HOSTS.get(host);
        if (!map) {
            map = new Map();
            HOSTS.set(host, map);
        }
        return map;
    }

    /**
     * What a plot that waits only for its own place on the page says: the page asks for nothing for a plot that is not on
     * screen (utils/derived-store.js: a job none of whose dependants is visible waits), so "waiting for the server" would be
     * untrue and there is nothing to cancel. It proceeds when the plot is scrolled into view.
     */
    function offScreenNotice() {
        const text = VOCABULARY.progress.offScreen;
        return { state: 'queued', severity: 'notice', tag: { text: VOCABULARY.progress.offScreenTag, title: text }, headline: text,
            text: '', actions: [], blocksAxis: false, wait: { text, rest: true } };
    }

    function noticeOf(rec, host) {
        const snap = rec.handle.read();
        if (host && snap && ['idle', 'estimating', 'queued'].includes(snap.state) && offScreen(host, onSeen(host))) {
            return { role: rec.role, snap, notice: offScreenNotice(), rec };
        }
        const notice = withTry(snap, describe(snap, { role: roleWord(rec.role), sharers: rec.handle.sharers(), consumer: rec.consumer, record: rec }));
        return { role: rec.role, snap, notice, rec };
    }

    const paint = (host) => own.paint(host);

    function schedulePaint(host) {
        const d = due.get(host) || {};
        if (d.paint) return;
        const end = beginWork('a notice to show');
        d.paint = setTimer(() => { d.paint = null; try { paint(host); } finally { end(); } }, paintMs);
        due.set(host, d);
    }

    function refreshSoon(host) {
        const d = due.get(host) || {};
        if (d.refresh) return;
        const end = beginWork('a plot to draw again', host);
        d.refresh = setTimer(() => { d.refresh = null; try { refresh(host); } finally { end(); } }, 30);
        due.set(host, d);
    }

    function release(host, role) {
        const map = HOSTS.get(host);
        const rec = map && map.get(role);
        if (!rec) return;
        rec.handle.release();
        map.delete(role);
        // a load waiting on this record ends with it: it must not reopen what was let go (that is a loop the moment the
        // reason for letting go is still there), a new load for the next setting makes its own record
        for (const wake of rec.waiters.splice(0)) wake(true);
        if (!map.size) {
            live.delete(host);
            unwatchVisibility(host, onSeen(host));
        }
        paint(host);
    }

    function changed(host, rec, snap) {
        // a record nothing reads any more goes, and what waits on it ends with it (release wakes the waiters as dropped)
        if (!host.isConnected || !stillUsed(rec)) {
            if (recordsOf(host).get(rec.role) === rec) release(host, rec.role);
            return;
        }
        if (rec.waiters.length) for (const wake of rec.waiters.splice(0)) wake();
        const showing = snap.values ? (snap.shownKey || snap.key) : null;
        const moved = (rec.drawnKey !== undefined && showing !== rec.drawnKey) || stale(rec, snap);
        if (!rec.quiet && snap.state !== 'updating' && moved) {
            let inPlace = false;
            try { inPlace = !!update(host, rec, snap); } catch (error) { console.error('A look could not be applied in place:', error); }
            if (!inPlace) refreshSoon(host);
        }
        schedulePaint(host);
    }

    /** The record of (host, role) for this setting: the one there, or a new one when there is none or it serves another. */
    function recordFor(host, role, setting) {
        const map = recordsOf(host);
        let rec = map.get(role);
        if (rec && !matches(rec, setting)) {
            release(host, role);
            rec = null;
        }
        if (!rec) {
            rec = { role, setting, panelId: panelIdOf(host), drawnKey: undefined, quiet: false, waiters: [], handle: null };
            const mine = rec;
            // watched before the first job is asked for: until the observer reports, the host is not seen
            watchVisibility(host, onSeen(host));
            try {
                Object.assign(rec, open(host, role, setting, (snap) => changed(host, mine, snap)));
            } catch (error) {
                if (!map.size) unwatchVisibility(host, onSeen(host));
                throw error;
            }
            map.set(role, rec);
            live.add(host);
        }
        rec.setting = setting;
        return rec;
    }

    /**
     * Wait for the next change of a record; an abort rejects, and its listener goes with the wait. Resolves true when the
     * record was let go (or there is none) instead of changing: what waited on it is over.
     */
    function nextChange(host, role, signal) {
        const rec = recordsOf(host).get(role);
        return new Promise((resolve, reject) => {
            if (!rec) { resolve(true); return; }
            const onAbort = () => reject(new DOMException('Aborted', 'AbortError'));
            rec.waiters.push((dropped = false) => { if (signal) signal.removeEventListener('abort', onAbort); resolve(dropped); });
            if (signal) signal.addEventListener('abort', onAbort, { once: true });
        });
    }

    /**
     * Load a role's values, waiting while they are pending when the plot has a drawing to keep: the old drawing stays,
     * with the loading display's badge, until the state is known to last.
     * With no drawing yet, or in a lasting state, it throws as `load` does.
     * @param {(quiet: boolean) => Promise<*>} load - one attempt; throws a SourceUnavailable with its `state`
     * @param {{host: HTMLElement, role: string, wait?: boolean}} at - `wait`: wait while pending even with no drawing to keep
     *   (the notice says what it waits for, as when nothing waits): a large plot, whose draw in the meantime would be the
     *   whole drawing again, drawn uncoloured
     * @param {AbortSignal|null} [signal]
     */
    async function loadWhenReady(load, { host, role, wait = false }, signal = null) {
        const keep = hasDrawing(host);
        for (;;) {
            try {
                const got = await load(keep);
                const done = host ? recordsOf(host).get(role) : null;
                if (done) done.quiet = false;
                return got;
            } catch (error) {
                if (!(keep || wait) || !error || error.name !== 'SourceUnavailable' || !PENDING.includes(error.state)) {
                    // it lasts (or there is nothing to keep): say so
                    const rec = host ? recordsOf(host).get(role) : null;
                    if (rec) { rec.quiet = false; paint(host); }
                    throw error;
                }
                if (signal && signal.aborted) throw new DOMException('Aborted', 'AbortError');
                // the record this attempt waits on, and nothing else: if it is let go while we wait the load is over (a
                // generation: each reopening is an attempt's own, never a wake's)
                const change = nextChange(host, role, signal);
                restIfUnseen(host);
                if (await change) throw new DOMException('Aborted', 'AbortError');
            }
        }
    }

    own.register({
        id,
        entries: (host) => {
            const map = HOSTS.get(host);
            return map ? [...map.values()].filter(r => !isHover(r.role)).map((r) => noticeOf(r, host)) : [];
        },
        placeholder: placeholder || undefined
    });

    const api = {
        id,
        recordsOf,
        recordFor,
        release,
        /** Let go of the records the host no longer reads (its axis was set to another source). */
        sweep(host) {
            const map = HOSTS.get(host);
            if (!map) return;
            for (const [role, rec] of [...map]) if (!stillUsed(rec)) release(host, role);
        },
        /** A host closes: its records go, and a value nothing else needs stops computing. */
        releaseHost(host) {
            const map = HOSTS.get(host);
            if (!map) return;
            for (const role of [...map.keys()]) release(host, role);
        },
        paint,
        schedulePaint,
        refreshSoon,
        loadWhenReady,
        /** The record whose notice the host shows, or its first record. */
        shownRecord(host) {
            const map = HOSTS.get(host);
            if (!map) return null;
            const shown = own.shownOf(host);
            return (shown && shown.provider === id && map.get(shown.role)) || [...map.values()][0] || null;
        },
        /** `figureKey`: what a plot that draws its record by itself (a count plot) drew; `drawnKey`: what a load gave the drawing. */
        drawnFromEarlier: (host) => [...recordsOf(host).values()].some((rec) => {
            const from = rec.figureKey || rec.drawnKey;
            if (!from || isHover(rec.role) || !stillUsed(rec)) return false;
            const snap = rec.handle.read();
            return !!snap && snap.state === 'ready' && !!snap.values && (snap.shownKey || snap.key) !== from;
        }),
        /** The hosts this provider has records on. */
        hosts: () => [...live],
        /** The notice a record would say now, for a host's own use (an axis placeholder of a load that failed). */
        describe: (snap, role, sharers = 1) => withTry(snap, describe(snap, { role: roleWord(role), sharers }))
    };
    BINDINGS.add(api);
    return api;
}

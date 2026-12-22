/**
 * When is a figure final? The answer a headless export (app/headless.js) waits for, without a sleep or a quiet window.
 *
 * `settledVerdict(facts)` is the decision, a pure function of facts the page reads. `settled(ids, deps)` waits for it: it
 * looks again at every `notifySettle()` (utils/settle-bus.js), never on a timer, and confirms once after two animation frames
 * because a draw can start a restyle that was not pending a frame ago.
 *
 * A panel is final when it has drawn and no automatic size or opacity is pending, or when it is in a state that will not draw
 * and says why: a load error, a refusal by the memory guard, a question waiting for an answer, no data. The command never
 * answers the page's questions for the user; it reports them.
 *
 * This module is a leaf: it imports nothing.
 */

/** The states a panel ends in. 'ready' draws; the others come with the text the panel shows. */
export const PANEL_STATES = Object.freeze(['ready', 'error', 'refused', 'question', 'cancelled', 'nodata']); // export-unused-ok: the vocabulary annzarro/export.py reads

/** What a notice's kind (a source's state, or a placeholder's kind) means: work that is queued or under way, which is waited for. */
const WORKING = Object.freeze(['idle', 'estimating', 'queued', 'computing', 'updating', 'building', 'drawing']);
const ENDS = Object.freeze({ failed: 'error', error: 'error', ask: 'question', awaiting: 'question', refused: 'refused', stopped: 'refused', warning: 'refused', cancelled: 'cancelled' });

/**
 * What a panel's notice (the placeholder where its graph would be) comes to, by its kind and never by its words.
 * @param {string} kind - the source's state (`computing`, `refused`, `cancelled`...) or the placeholder's kind (`error`, `warning`...)
 * @param {{asks?: boolean}} [options] - `asks`: a computation that waits for the user's go-ahead (`awaiting`: "will take about 1 second", with
 *   [Compute]) is an end, as `question`, instead of work to wait for; for a caller that never answers (a check, a figure made in a frame)
 * @returns {null|string} null while the work goes on (wait for it); else the panel's final state: 'error', 'question', 'refused',
 *   'cancelled', or 'nodata' for a state that stays and is not one of those (no layer, no genes, off...)
 */
export function noticeEnd(kind, { asks = false } = {}) {
    if (asks && kind === 'awaiting') return 'question';
    if (WORKING.includes(kind)) return null;
    return ENDS[kind] || 'nodata';
}

/**
 * Whether the figures of the panels in `facts.panels` are final.
 * @param {Object} facts
 * @param {boolean} facts.opened         the open() promise has resolved
 * @param {boolean} facts.loadingDataset the dataset is still loading
 * @param {boolean} facts.noData         the page shows its no-data view: nothing will draw
 * @param {number}  facts.loads          loads in flight on the page (utils/load-scope.js loadsInFlight)
 * @param {number}  [facts.asking]       how many of those loads are parked on a question to the user
 * @param {string[]} [facts.work]        work under way that will change a figure, in words (utils/settle-bus.js workUnderWay): a plot that
 *    keeps its old drawing meanwhile is not final
 * @param {boolean} facts.fonts          the page's fonts are in
 * @param {Object<string, {drawn: boolean, pending: boolean, terminal: ({state: string, message?: string}|null)}>} facts.panels
 *    `drawn`: the graph has a layout; `pending`: an automatic size or opacity is waiting or being applied;
 *    `terminal`: a state that will not draw, or null; `why` (optional): what `pending` is, in words; `note` (optional): what a panel that is not drawn yet says it is doing
 * @returns {{settled: boolean, waiting: Array<{panel: (string|null), why: string}>,
 *    panels: Object<string, {state: string, message: string, coverage?: *}>}}
 */
export function settledVerdict(facts) {
    const f = facts || {};
    const panels = {};
    const waiting = [];
    const ids = Object.keys(f.panels || {});
    if (f.noData) {
        for (const id of ids) panels[id] = { state: 'nodata', message: 'The dataset could not be opened.' };
        return { settled: true, waiting, panels };
    }
    if (!f.opened) waiting.push({ panel: null, why: 'the panel set is still being applied' });
    if (f.loadingDataset) waiting.push({ panel: null, why: 'the dataset is loading' });
    const busy = Math.max(0, (Number(f.loads) || 0) - (Number(f.asking) || 0));
    if (busy > 0) waiting.push({ panel: null, why: `${busy} load${busy === 1 ? '' : 's'} in flight` });
    for (const why of f.work || []) waiting.push({ panel: null, why });
    if (!f.fonts) waiting.push({ panel: null, why: 'the fonts are loading' });
    for (const id of ids) {
        const p = f.panels[id] || {};
        if (p.terminal) {
            panels[id] = { state: p.terminal.state, message: p.terminal.message || '', ...(p.terminal.noYes ? { noYes: true } : {}) };
            continue;
        }
        if (!p.drawn) { waiting.push({ panel: id, why: p.note ? `not drawn yet: ${p.note}` : 'not drawn yet' }); continue; }
        if (p.pending) { waiting.push({ panel: id, why: p.why || 'its automatic size or opacity is pending' }); continue; }
        panels[id] = { state: 'ready', message: '' };
    }
    return { settled: waiting.length === 0, waiting, panels };
}

/**
 * Resolves with the verdict's panels when the figures of `ids` are final: `settledVerdict` holds, and holds again after
 * two animation frames. Waits for the page's own change events, never for a time; the caller's deadline ends a wait that
 * never comes (`deadline` resolves when time is up, and the rejection carries the last verdict's `waiting` list).
 * @param {string[]} ids
 * @param {Object} deps
 * @param {(ids: string[]) => Object} deps.facts   reads the facts now
 * @param {(fn: () => void) => (() => void)} deps.subscribe   onSettleChange
 * @param {() => Promise<void>} deps.frame   resolves at the next animation frame
 * @param {Promise<void>} [deps.deadline]   resolves when the caller's time is up
 * @returns {Promise<Object<string, {state: string, message: string}>>}
 */
export async function settled(ids, { facts, subscribe, frame, deadline = null }) {
    let wake = null;
    const unsubscribe = subscribe(() => { if (wake) { const w = wake; wake = null; w(); } });
    let last = null;
    let late = false;
    if (deadline) deadline.then(() => { late = true; if (wake) { const w = wake; wake = null; w(); } });
    const check = () => { last = settledVerdict(facts(ids)); return last; };
    try {
        for (;;) {
            if (late) throw _late(last);
            const first = check();
            if (first.settled) {
                await frame();
                await frame();
                if (check().settled) return last.panels;
                continue;
            }
            await new Promise((resolve) => { wake = resolve; });
        }
    } finally {
        unsubscribe();
    }
}

function _late(verdict) {
    const error = new Error('The figures were not final in time');
    error.late = true;
    error.waiting = verdict ? verdict.waiting : [];
    return error;
}

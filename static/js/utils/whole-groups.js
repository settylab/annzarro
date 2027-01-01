/**
 * ALL the groups of a grouping, for "Shades of <first factor>": a group's shade is its place among its parent's groups in the whole
 * grouping, and a reply leaves out the groups with no cell in the subset, and the small ones where they are collected or hidden. So with
 * that choice and one of these, the same recipe is asked once without the subset, its small groups kept. Its keys are kept by recipe and
 * dataset: another subset, another threshold, a redraw or a second plot asks nothing.
 * While it is out and a plot that needs it is on screen, no image is made (utils/settle-bus.js `reportWork`); a plot off screen refuses its own
 * (utils/shade-tags.js `shadesDue`).
 */
import { effectiveSmall } from './cell-grouping.js';
import { allOf } from './held-dataset.js';
import { reportWork, notifySettle } from './settle-bus.js';
import { SHADES, shadesFactor } from './shades.js';
import { SHADE_WORDS } from './vocabulary-shades.js';

/** The store's states that end by themselves. Any other (it asks first, was refused, failed, was stopped) is no answer. */
const COMING = ['idle', 'estimating', 'queued', 'computing'];
const READING = Object.freeze({ state: 'reading', groups: null });
const SHOWN = Object.freeze({ state: 'shown', groups: null });
const KEPT = 20;

/**
 * @param {Object} deps
 * @param {Object} deps.store - utils/group-store.js
 * @param {() => {dataset: string, subset: ?string}} deps.context
 * @param {(resolved: Object) => ({recipe: Object, hash: string}|null)} deps.requestOf - the request of a resolved recipe, small groups kept, null for one
 *   that has no answer over all cells (a table's cells are known for the cells shown only)
 * @param {(hash: string, dataset: string) => string} deps.keyOf - the store's key without a subset
 * @param {(id: string) => boolean} deps.visible
 * @param {(id: string) => void} deps.tell - the answer of source `id` is there, or will not come: its readers draw again
 */
export function createWholeGroups({ store, context, requestOf, keyOf, visible, tell }) {
    const kept = new Map();       // store key -> {state: 'ready', groups: [{key}]}
    const jobs = new Map();       // source id -> {key, owner, now, out}, `out`: its readers have not drawn the answer yet
    const said = new Map();       // source id -> 'reading' | 'shown', what its plots say

    const say = (id, state) => {
        if ((said.get(id) || null) === state) return;
        if (state) said.set(id, state); else said.delete(id);
        notifySettle();
    };

    function leave(id) {
        const job = jobs.get(id);
        if (!job) return;
        jobs.delete(id);
        store.detach(job.key, job.owner);
        if (job.out) notifySettle();
    }

    function look(id, job) {
        const snap = store.snapshot(job.key);
        if (snap.state === 'ready' && snap.values) {
            if (!kept.has(job.key)) kept.set(job.key, { state: 'ready', groups: snap.values.reply.groups.map((g) => ({ key: g.key })) });
            if (kept.size > KEPT) kept.delete(kept.keys().next().value);
            return kept.get(job.key);
        }
        return COMING.includes(snap.state) ? READING : SHOWN;
    }

    // asked each time, not held: a plot scrolled away or closed holds back no other plot's image, and one scrolled into sight does at once
    reportWork(() => ([...jobs].some(([id, job]) => job.out && visible(id)) ? [SHADE_WORDS.work] : []));

    store.on((key) => {
        for (const [id, job] of [...jobs]) {
            if (job.key !== key || jobs.get(id) !== job) continue;
            const now = look(id, job);
            const was = job.now;
            job.now = now;
            if (now === READING) job.out = true;
            if (now === was) continue;
            tell(id);                                  // the readers draw first, then images may be made
            if (jobs.get(id) !== job) continue;
            if (now.state === 'ready') leave(id);
            else if (now === SHOWN && job.out) { job.out = false; notifySettle(); }
        }
    });

    return {
        /**
         * What the shades of source `id` are numbered by, beside its own reply: null (nothing is needed), else `{state, groups}`:
         * 'ready' with the groups over all cells, 'reading', or 'shown' (no answer: by the groups shown).
         * @param {string} id
         * @param {Object} resolved - the resolved recipe that made the reply
         * @param {?Object} colors - the grouping's colors as they are now
         */
        of(id, resolved, colors) {
            const ctx = context(), dataset = allOf(ctx.dataset);
            const parts = resolved.recipe && resolved.recipe.partitionings;
            const every = !ctx.subset && (!parts || effectiveSmall(resolved.recipe).mode === 'keep');       // the reply has every group itself
            if (every || !colors || colors.by !== SHADES || shadesFactor(parts) < 0) { leave(id); say(id, null); return null; }
            const request = requestOf(resolved);
            if (!request) { leave(id); say(id, 'shown'); return SHOWN; }
            const key = keyOf(request.hash, dataset);
            let job = jobs.get(id);
            if (job && job.key !== key) { leave(id); job = null; }
            if (kept.has(key)) { say(id, null); return kept.get(key); }
            if (!job) {
                job = { key, owner: { visible: () => visible(id) }, now: READING, out: false };
                jobs.set(id, job);
                store.attach(key, { recipe: request.recipe, dataset, subset: null, hash: request.hash }, job.owner);
                job.now = look(id, job);
                job.out = job.now === READING;
                if (job.now.state === 'ready') leave(id);
            }
            say(id, job.now.state === 'ready' ? null : job.now.state);
            return job.now;
        },
        leave(id) { leave(id); say(id, null); },
        /** The dataset or the cells shown changed: what was asked for the old ones is stopped, what is known stays. */
        contextChanged() { for (const id of [...jobs.keys()]) leave(id); for (const id of [...said.keys()]) say(id, null); },
        /** The disk is read again: nothing known holds. */
        forget() { kept.clear(); },
        /** The sources whose plots have something to say: [id, 'reading' | 'shown']. */
        said: () => [...said]
    };
}

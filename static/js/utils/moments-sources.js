/**
 * THE MOMENTS OF EVERY GENE over one group (SO-8b; the Gene Plot's `group-stat`): the group sources of utils/group-sources.js
 * read in an option `{group, layer}`. The request is the grouping's own with the group, the layer and the grouping's
 * Expressed above, so an edit that moves the groups or the threshold is an edit here, and an edit of a name or a colour is none.
 *
 * The moments wait for the groups: an edit of the grouping is asked for its groups first, so a group the edit took away
 * is found gone before anything is asked of it (the consumer keeps what it shows meanwhile, as behind any gate).
 * So the moments never run ahead: while an edit waits for the groups' estimate or for "Update groups", their recipe is the
 * one the groups show, whichever of the two estimates answers first.
 */
import { createDerivedSources } from './derived-sources.js';
import { serverRequest } from './cell-grouping.js';
import { genesRequest, memberRequest, momentsHash, thresholdOf, tableOfCells } from './group-stat-model.js';
import { clipOf } from './group-statistics.js';

/**
 * @param {Object} options
 * @param {ReturnType<import('./derived-store.js').createDerivedStore>} options.store - where the moments live
 * @param {ReturnType<import('./group-store.js').createGroupStore>} options.groupStore - where the groups live
 * @param {ReturnType<typeof createDerivedSources>} options.groups - the derived sources of the groups
 * @param {{get: (id: string) => ?Object, off: (id: string) => boolean}} options.readers - what the groups are read through
 * @param {(resolved: Object) => Object} options.ctxOf - what a resolved recipe's request reads of the panels upstream
 * @param {(resolved: Object) => string} options.keyOf - a resolved recipe's key
 * @param {() => {dataset: string, subset: (string|null), cells?: (number|null)}} options.context
 * @param {number} options.liveDelayMs
 * @param {Function} options.setTimer
 * @param {Function} options.clearTimer
 * @param {(id: string) => *} options.press - what Update does (utils/derived-sources.js)
 */
export function createMomentsSources({ store, groupStore, groups, readers, ctxOf, keyOf, context, liveDelayMs, setTimer, clearTimer, press }) {
    const behindGroups = {
        get(id) {
            const src = readers.get(id);
            if (!src) return null;
            // a table's cells need no grouping resolved: the bitset is the group
            if (tableOfCells(id)) return src;
            return { ...src, recipe: () => groups.shownWhileWaiting(id) || src.recipe(), gate: (dependant) => src.gate(dependant) || (groups.isReady(id, {})
                ? null : { state: 'computing', progress: null, estimate: null, message: null, reason: null }) };
        },
        off: readers.off
    };
    const moments = createDerivedSources({
        store,
        sources: behindGroups,
        context, liveDelayMs, setTimer, clearTimer, press,
        variantOf(resolved, option) {
            const threshold = thresholdOf(resolved.recipe);
            const clip = clipOf(resolved.recipe);
            const grouping = serverRequest(resolved.recipe, ctxOf(resolved), { codes: false, histograms: [] });
            // a table's cells go as the route's `sets` and `member`: nothing is resolved there
            return { recipe: option.member === true && grouping.sets ? memberRequest(grouping, option.layer, threshold, option.transform, clip, option.universe === true)
                : genesRequest(grouping, option.group, option.layer, threshold, option.transform, clip, option.universe === true),
                hash: momentsHash(keyOf(resolved), option.group, option.layer, threshold, option.transform, clip, option.universe === true) };
        },
        editHashOf: (resolved) => `${keyOf(resolved)}\u0001${thresholdOf(resolved.recipe)}\u0001${clipOf(resolved.recipe)}`,
        keyOf: ({ hash, dataset, subset }) => `${hash}\u0001${dataset || ''}\u0001${subset || ''}`,
        countOf: (values) => values.reply.n_shown,
        kind: 'genes', thing: 'statistic'
    });
    // a grouping whose groups arrive lifts the gate of the moments that wait for them
    const ready = new Set();
    groupStore.on((key, snap) => {
        if (snap.state !== 'ready') { ready.delete(key); return; }
        if (ready.has(key)) return;
        ready.add(key);
        moments.contextChanged();
    });
    return moments;
}

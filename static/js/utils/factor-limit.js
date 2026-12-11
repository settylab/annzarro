/**
 * A factor over the level limit (design-091-cgene-levels.md, Amendment 3d): a categorical obs column with more levels than a grouping holds
 * cannot be listed by the server, so only its `ticked` levels apply (a fixed list, whatever the stored mode), and with none ticked it is inactive:
 * the whole grouping waits ("needs levels") and nothing is asked. What is over is told by the server's `too_many_levels` refusal (it carries the count
 * of levels that hold a cell and the limit); the structure's `n_categories` counts declared categories, an upper bound that a column with many
 * empty ones exceeds without being over. `known(p)` gives what the page has learned of a factor: `{count, cap}` or null. Pure.
 */
import { limitOf, levelState, checkOf, effectiveOf } from './plot-levels.js';

const isColumn = (p) => !!p && !!p.source && p.source.type === 'obs' && !p.binning;

/** The limit of one factor now: `{over, count, cap}` (utils/plot-levels.js `limitOf`). Only a categorical column the server refused for its levels is over it. */
export function factorLimit(p, known) {
    const told = isColumn(p) && known ? known(p) : null;
    return told ? limitOf(told.count, told.cap) : limitOf(null, null);
}

/**
 * The recipe a request is made from: a factor over the limit becomes a kept list of its ticked levels (`levels`), with the remembered sets and the mode
 * left out, so the server sees what it has always accepted. The same object when no factor is over.
 */
// export-unused-ok: the Node test (factor-levels.test.mjs) drives it; createOverKnowledge's `computeFor` is what the panel calls
export function computeRecipe(recipe, known) {
    let changed = false;
    const partitionings = recipe.partitionings.map((p) => {
        const lim = factorLimit(p, known);
        if (!lim.over) return p;
        changed = true;
        // `rest: 'exclude'`: a kept list of N levels plus the rest group is N + 1 groups, over a cap of N (the server would refuse it); the unticked levels of an over-limit column are left out
        const kept = { ...p, levels: effectiveOf(p, lim).levels, rest: 'exclude' };
        for (const key of ['ticked', 'unticked', 'fixed']) delete kept[key];
        return kept;
    });
    return changed ? { ...recipe, partitionings } : recipe;
}

/**
 * The first factor that makes the grouping wait: over its limit with none of its levels ticked, or with more ticked than the cap allows. Null when
 * every factor can be computed.
 * @returns {?{index: number, count: number, cap: number, ticked: number, tooMany: boolean}}
 */
export function needsLevels(recipe, known) {
    for (let i = 0; i < recipe.partitionings.length; i++) {
        const p = recipe.partitionings[i];
        const lim = factorLimit(p, known);
        if (!lim.over) continue;
        const state = levelState(p);
        const check = checkOf(state, lim, state.ticked);
        if (check.inactive) return { index: i, count: lim.count, cap: lim.cap, ticked: check.ticked, tooMany: check.tooMany };
    }
    return null;
}

/**
 * Whether the upstream grouping `up` is about to learn from the server's refusal of one of its obs columns for its levels (`snap`: the refusal it has now,
 * not yet the gate): a dependant waits for that instead of showing the refusal for a moment.
 */
export function waitsToLearn(snap, up, recipeOf) {
    if (!up || !up.shape || snap.state !== 'refused' || snap.reason !== 'too_many_levels' || snap.message === 'needs levels') return false;
    return up.shape.sources(recipeOf(up)).some((src) => !!src && src.type === 'obs');
}

/**
 * The server's refusal of a grouping's categorical obs column for its levels, as the gate that waits for levels (Amendment 3d, the one sentence with the
 * column's name): the refusal arrives before the grouping has learned from it, and the old "a factor holds up to" sentence must not show meanwhile.
 * @param {Object} snap - a refused snapshot with its figures in `refused`
 * @param {Object} recipe - the grouping's recipe
 */
export function needsFromRefusal(snap, recipe) {
    const r = snap.refused;
    if (!r || r.reason !== 'too_many_levels' || !Number.isInteger(r.partitioning) || snap.message === 'needs levels') return snap;
    const p = (recipe.partitionings || [])[r.partitioning];
    if (!isColumn(p)) return snap;
    return { ...snap, reason: 'too_many_levels', message: 'needs levels', partitioning: r.partitioning, name: p.source.key, count: r.count, limit: r.limit, ticked: 0, tooMany: false };
}

/** The gate of a grouping that waits for levels: a refusal the status and the notices read as "needs levels", never as a failure. */
export function needsGate(need) {
    return { state: 'refused', reason: 'too_many_levels', partitioning: need.index, name: need.name, count: need.count, limit: need.cap, ticked: need.ticked, tooMany: need.tooMany, message: 'needs levels' };
}

/**
 * What the page has learned of the columns over the limit, from the server's refusals (a column's key -> {count, cap}), and the recipe a request is made
 * from. `learn` is true when a refusal told something new (the next request is then made of the ticked subset).
 */
export function createOverKnowledge() {
    const told = new Map();
    let was = new Set();          // the columns that were over in the dataset before this one (clear)
    let said = null;              // the under-again line of the recipe it was first shown for: {recipe, items}
    let memo = null;
    const known = (p) => told.get(p.source.key) || null;
    return {
        known,
        clear() { was = new Set([...was, ...told.keys()]); told.clear(); },
        /**
         * I4, over to under: the factors that were over and are not now, said once the grouping is ready, for as long as the recipe is the one it was said for.
         * @returns {{index: number, fixed: boolean}[]}
         */
        underAgain(recipe, ready) {
            if (said && said.recipe !== recipe) said = null;
            if (!said && ready && was.size) {
                const items = [];
                recipe.partitionings.forEach((p, index) => { if (isColumn(p) && was.has(p.source.key) && !told.has(p.source.key)) items.push({ index, fixed: levelState(p).fixed }); });
                was = new Set();
                said = items.length ? { recipe, items } : null;
            }
            return said ? said.items : [];
        },
        learn(refused, recipe) {
            const p = refused && refused.reason === 'too_many_levels' && Number.isInteger(refused.partitioning) ? recipe.partitionings[refused.partitioning] : null;
            if (!p || told.has(p.source.key)) return false;
            told.set(p.source.key, { count: refused.count, cap: refused.limit });
            was.delete(p.source.key);
            said = null;
            return true;
        },
        /** `computeRecipe` of `recipe`, the same object while neither the recipe nor what is known changes. */
        computeFor(recipe) {
            if (!memo || memo.recipe !== recipe || memo.seen !== told.size) memo = { recipe, seen: told.size, out: computeRecipe(recipe, known) };
            return memo.out;
        }
    };
}

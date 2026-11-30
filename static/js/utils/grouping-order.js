/**
 * Group order (category-order-082.md): the one place the order of a grouping's final groups is decided, as
 * utils/grouping-colours.js is for colours. Every consumer reads it through `groupSources().orderOf(id, reply)`
 * (utils/group-sources.js); nothing else sorts a grouping's groups.
 *
 * The order is a DISPLAY field. It lives in `recipe.order` (a manual list of group keys, a rule `by: 'size'|'name'`, or
 * `reverse` alone) and in a factor's `partitioning.order` (a rule, never a list). It is no part of the hash and the
 * server never sees it: an edit of it asks for nothing, recomputes nothing, and reaches every consumer at once.
 *
 * `groupingOrder` is the model: from a recipe, the reply as named by `readingOf`, and the names, it gives the groups in
 * display order, with the EMPTY groups the grouping knows (no cell shown has them) in their places, one state, "0 cells".
 * The edits are pure functions that return a PATCH, `{field: value}` of the recipe (`undefined` removes the field), with
 * the `count` of what they touched; `null` says there is nothing to do. `applyPatch` makes the recipe of a patch.
 *
 * Pure, so Node tests cover it.
 */
import { RESERVED, parseLevelId, groupLevelId, canonLabel } from './level-id.js';
import { GROUPING_LIMITS, generatedGroupNames, groupNames, keyNamer, levelLabeller } from './cell-grouping.js';
import { groupOverridesOf } from './group-overrides.js';
import { VOCABULARY } from './vocabulary.js';
import { keyText, isSmallKey, normalizeOrder, normalizeFactorOrder, ruleOf, validKey } from './order-schema.js';
import { isColourString } from './uns-palette.js';

// export-unused-ok: the seam and the tests read the stored form through this module
export { normalizeOrder, normalizeFactorOrder, ruleOf, keyText, isSmallKey };

/** The fixed locale that makes one link give one order everywhere: natural order, `T2` before `T10`, no case. */
const COLLATOR = new Intl.Collator('en', { numeric: true, sensitivity: 'base' });
const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const isColour = (c) => isColourString(c);

/** Other, no value and the collected small group: they stay last in every factor order and are never empty groups. */
const TAIL = new Set([RESERVED.other, RESERVED.na, RESERVED.small]);
function isTailId(id) {
    if (TAIL.has(id)) return true;
    const level = parseLevelId(id);
    return !!level && level.kind === 'group' && level.key.length > 0 && level.key.every((k) => TAIL.has(k));
}
const isTailKey = (key) => key.every(isTailId);

// ================================================================================================ the factor's order

/** The cells of each level of factor `i`: the reply's counts, else the sum of its groups'. */
function levelCounts(info, groups, i, ids) {
    const counts = Array.isArray(info.counts) && info.counts.length === ids.length && info.counts.every((c) => typeof c === 'number') ? info.counts : null;
    if (counts) return new Map(ids.map((id, k) => [id, counts[k]]));
    const sums = new Map();
    for (const g of groups) if (Array.isArray(g.key) && !isSmallKey(g.key)) sums.set(g.key[i], (sums.get(g.key[i]) || 0) + (g.n || 0));
    return new Map(ids.map((id) => [id, sums.get(id) || 0]));
}

/**
 * The level ids of factor `i` in its order (2.3): its rule, else the order of the grouping it is made of, else the
 * engine's. Other and no value stay last.
 * @param {Object} recipe
 * @param {Object} reading - the reply as `readingOf` has it: `partitionings[i].{levels, counts?, order?}`
 * @param {number} i
 * @param {(i: number, id: string) => string} label - a level's shown label, for By name
 * @returns {string[]}
 */
// export-unused-ok: WP-C lists a factor's levels in its order
export function factorLevelOrder(recipe, reading, i, label) {
    const info = (reading.partitionings && reading.partitionings[i]) || {};
    const part = recipe.partitionings[i] || {};
    const ids = Array.isArray(info.levels) ? info.levels : [];
    let base = ids;
    if (Array.isArray(info.order) && info.order.length) {
        const at = new Map(info.order.map((id, k) => [id, k]));
        base = ids.map((id, k) => ({ id, k })).sort((a, b) => (at.has(a.id) ? at.get(a.id) : Infinity) - (at.has(b.id) ? at.get(b.id) : Infinity)
            || a.k - b.k).map((x) => x.id);
    }
    const { rule, reverse } = part.binning ? { rule: null, reverse: false } : ruleOf(part.order);
    if (!rule && !reverse) return base;
    const tail = base.filter(isTailId);
    let plain = base.filter((id) => !isTailId(id));
    const place = new Map(plain.map((id, k) => [id, k]));
    if (rule === 'name') {
        plain = [...plain].sort((a, b) => (reverse ? -1 : 1) * COLLATOR.compare(label(i, a), label(i, b)) || place.get(a) - place.get(b));
    } else if (rule === 'size') {
        const counts = levelCounts(info, reading.groups || [], i, base);
        plain = [...plain].sort((a, b) => (reverse ? counts.get(a) - counts.get(b) : counts.get(b) - counts.get(a)) || place.get(a) - place.get(b));
    } else if (reverse) {
        plain = [...plain].reverse();
    }
    return [...plain, ...tail];
}

// ================================================================================================ the model

/**
 * @typedef {Object} OrderedGroup
 * @property {string[]} key - the group's key (level ids)
 * @property {number} index - its place in the reply's groups, -1 for an empty group
 * @property {number} n - its cells shown, 0 for an empty group
 * @property {string} name - its shown name
 * @property {string} generated - its generated name, what its settings are keyed by
 * @property {?string} colour - its colour, null when it has none
 * @property {'derived'|'custom'} origin - nothing saved for it / something saved for it (a custom group persists, with 0 cells when the data lacks it)
 * @property {string[]} saved - what is saved for it: 'name', 'colour', 'off', 'added' (an entry that sets nothing else), 'position', 'level-name', 'level-colour'
 * @property {boolean} off - the group is turned off: left out of every plot that uses the grouping, tables keep its cells in no group (its own switch, or an inner grouping's)
 * @property {string[]} offBy - the titles of the inner groupings that turned a level of it off (empty when only its own switch, or none, is on)
 * @property {?Object} entry - its `groupOverrides` entry
 * @property {boolean} small - the collected small group
 */

/**
 * The order of a grouping's groups, with its empty groups.
 * @param {Object} recipe - the grouping's recipe, as `readingOf` names the reply (`namedRecipe`)
 * @param {Object} reading - the reply, its parts that are groupings carrying `names`, `order` and `colors`
 * @param {string[]} [names] - the name of each group of the reply (`groupNames`); made when not given
 * @param {{generated?: string[], colours?: {groups: (string|null)[], factors: Map<string, string>[]}, titleOf?: Function}} [extra]
 * @returns {{groups: Int32Array, rank: Int32Array, all: OrderedGroup[], levels: string[][], status: Object}}
 *   `groups`: the reply's index at each display position (groups with cells, the small group last); `rank`: its inverse;
 *   `all`: every group in display order, the empty ones with `index` -1; `levels`: each factor's level ids in its order;
 *   `drawn`: `all` without the groups that are off (what a consumer shows; the reply is what it counts); `off`: the key texts of
 *   the groups that are off; `status.offGroups` and `status.offCells`: how many of them have cells, and those cells
 */
// export-unused-ok: the seam makes it, WP-C to WP-E read it
export function groupingOrder(recipe, reading, names, extra = {}) {
    const titleOf = extra.titleOf;
    const parts = recipe.partitionings || [];
    const infos = Array.isArray(reading.partitionings) ? reading.partitionings : [];
    const groups = Array.isArray(reading.groups) ? reading.groups : [];
    const generated = extra.generated || generatedGroupNames(recipe, reading, titleOf);
    const shown = names || groupNames(recipe, reading, titleOf);
    const colours = extra.colours || null;
    const order = isObject(recipe.order) ? recipe.order : null;
    const nameOf = keyNamer(recipe, reading, titleOf, false);
    const generatedOf = keyNamer(recipe, reading, titleOf, true);
    const defaultLabel = levelLabeller(recipe, reading, titleOf, false);
    const label = (i, id) => {
        const renamed = recipe.partitionings[i] && recipe.partitionings[i].labels;
        return (renamed && typeof renamed[id] === 'string' && renamed[id] !== '' ? renamed[id] : null) || defaultLabel(i, id);
    };
    const levels = parts.map((_, i) => factorLevelOrder(recipe, reading, i, label));
    const oneFactor = parts.length === 1;

    // --- the entries: what the recipe holds for a group, by key or by name
    const overrides = Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides : [];
    const matched = groupOverridesOf(recipe, groups, generated);
    const entryByKey = new Map();
    for (const o of overrides) if (Array.isArray(o.key)) entryByKey.set(keyText(o.key), o);
    const listed = new Set(order && Array.isArray(order.keys) ? order.keys.map(keyText) : []);
    const savedOf = (key, entry) => {
        const out = [];
        if (entry && typeof entry.label === 'string' && entry.label !== '') out.push('name');
        if (entry && isColour(entry.color)) out.push('colour');
        if (entry && entry.off === true) out.push('off');
        if (entry && !out.length) out.push('added');
        if (listed.has(keyText(key))) out.push('position');
        if (oneFactor) {
            const p = parts[0];
            if (p.labels && typeof p.labels[key[0]] === 'string') out.push('level-name');
            if (p.colors && isObject(p.colors.overrides) && isColour(p.colors.overrides[key[0]])) out.push('level-colour');
        }
        return out;
    };
    const offOf = (entry, offBy) => ({ off: !!(entry && entry.off === true) || offBy.length > 0, offBy });
    const originOf = (entry, saved) => (entry || saved.length ? 'custom' : 'derived');
    // a level of an inner grouping that is off puts every group of this one that has it off, which only the inner grouping can undo
    const offByOf = (key) => {
        const by = [];
        key.forEach((id, i) => {
            const info = infos[i];
            if (info && Array.isArray(info.off) && info.off.includes(id)) by.push(typeof info.offIn === 'string' ? info.offIn : '');
        });
        return by;
    };

    // --- the real groups
    const real = groups.map((g, index) => {
        const small = isSmallKey(g.key);
        const saved = savedOf(g.key, matched[index]);
        return { key: g.key, index, n: g.n || 0, name: shown[index], generated: generated[index],
            colour: colours && colours.groups ? (colours.groups[index] || null) : null,
            origin: originOf(matched[index], saved), saved, entry: matched[index] || null, small,
            ...offOf(matched[index], small ? [] : offByOf(g.key)) };
    });
    const realKeys = new Set(real.map((g) => keyText(g.key)));

    // --- the empty groups (2.5.1): one entry per key, in the order the recipe first names them
    const found = new Map();
    const unticked = (key) => key.some((id, i) => {
        const info = infos[i];
        return info && Array.isArray(info.categories) && info.categories.includes(id) && !(info.levels || []).includes(id);
    });
    const add = (key) => {
        if (!Array.isArray(key) || key.length !== parts.length || isTailKey(key) || isSmallKey(key)) return;
        const text = keyText(key);
        if (found.has(text) || realKeys.has(text) || unticked(key)) return;
        found.set(text, key);
    };
    if (oneFactor) {
        const info = infos[0] || {};
        // a level that has cells and is no group was hidden as a small group (it has cells): not an empty group
        const levels = Array.isArray(info.levels) ? info.levels : [];
        levels.forEach((id, k) => { if (!(Array.isArray(info.counts) && info.counts[k] > 0)) add([id]); });
    }
    for (const key of order && Array.isArray(order.keys) ? order.keys : []) add(key);
    // every entry with a key places its group; one that a group with cells has is that group's, and `add` skips it
    for (const o of overrides) if (Array.isArray(o.key)) add(o.key);
    if (oneFactor) {
        const p = parts[0];
        const info = infos[0] || {};
        const listedIds = new Set(info.levels || []);
        const extraIds = [...Object.keys(p.labels || {}), ...Object.keys((p.colors && p.colors.overrides) || {})];
        for (const id of extraIds) if (!listedIds.has(id)) add([id]);
    }
    const taken = new Set(shown);
    const takenGenerated = new Set(generated);
    const unique = (text, set) => {
        let out = text;
        for (let n = 2; set.has(out); n++) out = VOCABULARY.phrase.suffixed(text, n);
        set.add(out);
        return out;
    };
    const factorColour = (k, id) => {
        const map = colours && colours.factors && colours.factors[k];
        const fromMap = map && map.get(id);
        if (fromMap) return fromMap;
        const own = parts[k] && parts[k].colors && isObject(parts[k].colors.overrides) ? parts[k].colors.overrides[id] : null;
        return isColour(own) ? own : null;
    };
    const empties = [...found.values()].map((key) => {
        const entry = entryByKey.get(keyText(key)) || null;
        const label = entry && typeof entry.label === 'string' && entry.label !== '' ? entry.label : nameOf(key);
        const by = isObject(recipe.colors) && Number.isInteger(recipe.colors.by) && recipe.colors.by < parts.length ? recipe.colors.by : null;
        let colour = entry && isColour(entry.color) ? entry.color : null;
        if (!colour && oneFactor) colour = factorColour(0, key[0]);
        else if (!colour && by !== null) colour = factorColour(by, key[by]);
        const saved = savedOf(key, entry);
        return { key, index: -1, n: 0, name: unique(label, taken), generated: unique(generatedOf(key), takenGenerated), colour,
            origin: originOf(entry, saved), saved, entry, small: false, ...offOf(entry, offByOf(key)) };
    });

    // --- the default order (2.3): by each factor's order; an id the data lacks after the factor's levels, before other and no value
    const ranks = parts.map((_, i) => {
        const known = levels[i];
        const plain = known.filter((id) => !isTailId(id));
        const tail = known.filter(isTailId);
        const knownSet = new Set(known);
        const absent = [];
        for (const g of empties) {
            const id = g.key[i];
            if (!knownSet.has(id) && !absent.includes(id)) absent.push(id);
        }
        const ext = [...plain, ...absent.filter((id) => !isTailId(id)), ...tail, ...absent.filter(isTailId)];
        return new Map(ext.map((id, k) => [id, k]));
    });
    const rankOf = (i, id) => (ranks[i].has(id) ? ranks[i].get(id) : Infinity);
    const compare = (a, b) => {
        for (let i = 0; i < parts.length; i++) {
            const d = rankOf(i, a.key[i]) - rankOf(i, b.key[i]);
            if (d !== 0 && !Number.isNaN(d)) return d;
        }
        return 0;
    };
    const modified = parts.some((p, i) => {
        const r = p.binning ? null : ruleOf(p.order);
        return (r && (r.rule || r.reverse)) || (infos[i] && Array.isArray(infos[i].order) && infos[i].order.length);
    });
    const bodies = real.filter((g) => !g.small);
    const small = real.filter((g) => g.small);
    const fromReal = modified ? [...bodies].sort((a, b) => compare(a, b) || a.index - b.index) : bodies;
    const sortedEmpties = [...empties].sort((a, b) => compare(a, b));
    const merged = [];
    for (let r = 0, e = 0; r < fromReal.length || e < sortedEmpties.length;) {
        if (e >= sortedEmpties.length || (r < fromReal.length && compare(fromReal[r], sortedEmpties[e]) <= 0)) merged.push(fromReal[r++]);
        else merged.push(sortedEmpties[e++]);
    }
    const spot = new Map(merged.map((g, k) => [keyText(g.key), k]));
    const inDefault = (a, b) => spot.get(keyText(a.key)) - spot.get(keyText(b.key));

    // --- the stored order over it (2.1)
    const rule = ruleOf(order);
    let sequence = merged;
    let status;
    if (order && Array.isArray(order.keys)) {
        const by = new Map(merged.map((g) => [keyText(g.key), g]));
        const listedGroups = [];
        const used = new Set();
        for (const key of order.keys) {
            const text = keyText(key);
            if (by.has(text) && !used.has(text)) { listedGroups.push(by.get(text)); used.add(text); }
        }
        sequence = [...listedGroups, ...merged.filter((g) => !used.has(keyText(g.key)))];
        const haveCells = order.keys.filter((k) => realKeys.has(keyText(k)) && !isSmallKey(k)).length;
        const unlisted = bodies.filter((g) => !listed.has(keyText(g.key))).length;
        const state = haveCells === 0 ? 'none' : (haveCells < order.keys.length || unlisted > 0 ? 'partial' : 'manual');
        status = { state, stored: order.keys.length, withCells: haveCells, unlisted,
            unfit: order.keys.filter((k) => k.length !== parts.length).length };
    } else if (rule.rule === 'size') {
        const cells = merged.filter((g) => g.index >= 0).sort((a, b) => (rule.reverse ? a.n - b.n : b.n - a.n) || inDefault(a, b));
        sequence = [...cells, ...merged.filter((g) => g.index < 0)];
        status = { state: 'size', reverse: rule.reverse };
    } else if (rule.rule === 'name') {
        sequence = [...merged].sort((a, b) => (rule.reverse ? -1 : 1) * COLLATOR.compare(a.name, b.name) || inDefault(a, b));
        status = { state: 'name', reverse: rule.reverse };
    } else if (rule.reverse) {
        sequence = [...merged].reverse();
        status = { state: 'reversed', reverse: true };
    } else {
        status = { state: order && !rule.known ? 'unknown' : 'default' };
    }
    const all = [...sequence, ...small];
    const ordered = all.filter((g) => g.index >= 0);
    const groupsIndex = Int32Array.from(ordered.map((g) => g.index));
    const rank = new Int32Array(groups.length);
    groupsIndex.forEach((index, position) => { rank[index] = position; });
    const offOnes = all.filter((g) => g.off);
    status = { ...status, stored: status.stored || (order ? 1 : 0), groups: bodies.length, empty: empties.length, small: small.length > 0,
        offGroups: offOnes.filter((g) => g.index >= 0).length, offCells: offOnes.reduce((sum, g) => sum + g.n, 0) };
    return { groups: groupsIndex, rank, all, drawn: all.filter((g) => !g.off), off: new Set(offOnes.map((g) => keyText(g.key))), levels, status };
}

/**
 * What a saved order says when there is no reply to place it on (a refused grouping, a factor this dataset lacks, a
 * closed panel): that one is saved, and of what kind.
 * @returns {?{kind: 'list'|'size'|'name'|'reverse'|'unknown', count: number, reverse: boolean}} null for the default order
 */
// export-unused-ok: WP-C's indicator reads it
export function storedOrder(recipe) {
    const order = recipe && isObject(recipe.order) ? recipe.order : null;
    if (!order) return null;
    if (Array.isArray(order.keys)) return { kind: 'list', count: order.keys.length, reverse: false };
    const { rule, reverse, known } = ruleOf(order);
    if (!known) return { kind: 'unknown', count: 0, reverse: false };
    return { kind: rule || 'reverse', count: 0, reverse };
}

// ================================================================================================ edits

/** The recipe a patch makes: its fields set, `undefined` removing one. */
// export-unused-ok: WP-C applies a patch through the panel's `set`; the tests apply it here
export function applyPatch(recipe, patch) {
    const out = { ...recipe };
    for (const [field, value] of Object.entries(patch)) {
        if (value === undefined) delete out[field]; else out[field] = value;
    }
    return out;
}

const result = (patch, count, more = {}) => (count > 0 ? { patch, count, ...more } : null);
const listOrUndefined = (list) => (list.length ? list : undefined);
// an entry with a key stays (a custom group); one with neither a key nor a label nor a colour goes
const hasSetting = (o) => (typeof o.label === 'string' && o.label !== '') || isColour(o.color) || Array.isArray(o.key);
const keysOf = (recipe) => (recipe.order && Array.isArray(recipe.order.keys) ? recipe.order.keys : null);

function withFactor(recipe, i, change) {
    return recipe.partitionings.map((p, k) => (k === i ? change(p) : p));
}
const withoutField = (obj, field) => {
    const out = { ...obj };
    delete out[field];
    return out;
};

/** A factor without the rename and the colour override of levels `ids` (all when `ids` is null). */
function withoutLevelSettings(p, ids, { names = true, colours = true } = {}) {
    let out = p;
    if (names && p.labels) {
        const kept = Object.fromEntries(Object.entries(p.labels).filter(([id]) => ids && !ids.has(id)));
        out = Object.keys(kept).length ? { ...out, labels: kept } : withoutField(out, 'labels');
    }
    if (colours && p.colors && isObject(p.colors.overrides)) {
        const kept = Object.fromEntries(Object.entries(p.colors.overrides).filter(([id]) => ids && !ids.has(id)));
        let c = Object.keys(kept).length ? { ...p.colors, overrides: kept } : withoutField(p.colors, 'overrides');
        if (!Object.keys(c).length) c = null;
        out = c ? { ...out, colors: c } : withoutField(out, 'colors');
    }
    return out;
}

/** The recipe's list of group keys with `keys` taken out, as a patch field. */
function orderWithout(recipe, texts) {
    const keys = keysOf(recipe);
    if (!keys) return {};
    const kept = keys.filter((k) => !texts.has(keyText(k)));
    if (kept.length === keys.length) return {};
    return { order: kept.length ? { ...recipe.order, keys: kept } : undefined };
}

/**
 * A manual list that holds every group shown, in the order shown: what a move, a freeze or a rule's end starts from.
 * Keys the data lacks keep their place between their neighbours.
 */
function completedKeys(recipe, ord) {
    const keys = keysOf(recipe);
    const shown = ord.all.filter((g) => !g.small).map((g) => g.key);
    if (!keys) return shown;
    const have = new Set(keys.map(keyText));
    return [...keys, ...shown.filter((k) => !have.has(keyText(k)))];
}

/**
 * Move a group in the stored order (2.1): the list is completed from what is shown first (under a rule or `reverse` it
 * is made from what is shown and the rule ends), then the key is put before `beforeKey`, or last.
 * @param {Object} recipe
 * @param {ReturnType<typeof groupingOrder>} ord
 * @param {string[]} key
 * @param {?string[]} beforeKey - null: to the end
 */
// export-unused-ok: WP-C's drag and Alt+Up/Down
export function moveInOrder(recipe, ord, key, beforeKey) {
    if (isSmallKey(key) || (beforeKey && isSmallKey(beforeKey))) return null;
    const text = keyText(key);
    const before = beforeKey ? keyText(beforeKey) : null;
    if (before === text) return null;
    const list = completedKeys(recipe, ord);
    if (!list.some((k) => keyText(k) === text)) return null;
    const rest = list.filter((k) => keyText(k) !== text);
    const at = before === null ? -1 : rest.findIndex((k) => keyText(k) === before);
    const next = at < 0 ? [...rest, key] : [...rest.slice(0, at), key, ...rest.slice(at)];
    // a move to the place it is in changes nothing: it does not write a list, and does not end a rule
    if (next.every((k, i) => keyText(k) === keyText(list[i]))) return null;
    return result({ order: { ...(isObject(recipe.order) ? withoutField(withoutField(recipe.order, 'by'), 'reverse') : {}), keys: next } }, 1);
}

/**
 * Set the order of `scope` ('groups' or a factor's index) to `rule`: `{by: 'size'}`, `{by: 'name'}`, `{reverse: true}`
 * (add `reverse: true` to a by-rule), or null for the default order. One order is active, so a rule replaces a list.
 * A binned factor takes none.
 */
// export-unused-ok: WP-C's sort actions
export function setOrder(recipe, scope, rule) {
    const bad = () => {};
    if (scope === 'groups') {
        const order = rule ? normalizeOrder(rule, bad) : null;
        if (!order && !recipe.order) return null;
        return result({ order: order || undefined }, 1);
    }
    const p = recipe.partitionings[scope];
    if (!p || (rule && p.binning)) return null;
    const order = rule ? normalizeFactorOrder(rule, bad, false) : null;
    if (!order && !p.order) return null;
    return result({ partitionings: withFactor(recipe, scope, (q) => (order ? { ...q, order } : withoutField(q, 'order'))) }, 1);
}

/**
 * Reverse the order of `scope`: the flag of a rule or of the default order; the list itself when it is a list.
 */
// export-unused-ok: WP-C's Reverse
export function reverseOrder(recipe, scope) {
    const current = scope === 'groups' ? recipe.order : (recipe.partitionings[scope] || {}).order;
    if (isObject(current) && Array.isArray(current.keys)) {
        return result({ order: { ...current, keys: [...current.keys].reverse() } }, 1);
    }
    const next = isObject(current) ? { ...current } : {};
    if (next.reverse) delete next.reverse; else next.reverse = true;
    return setOrder(recipe, scope, Object.keys(next).length ? next : null);
}

/** Remove the saved keys that no group with cells has (Drop unused). */
// export-unused-ok: WP-C's indicator
export function dropUnused(recipe, ord) {
    const keys = keysOf(recipe);
    if (!keys) return null;
    const present = new Set(ord.all.filter((g) => g.index >= 0).map((g) => keyText(g.key)));
    const gone = new Set(keys.filter((k) => !present.has(keyText(k))).map(keyText));
    return result(orderWithout(recipe, gone), gone.size);
}

/**
 * Rewrite the saved keys and the keys of the group settings when factor `i` becomes a grouping of its own (5.2): the
 * level id at its place is a group of that grouping now, `g:["<id>"]`. No label is read.
 */
// export-unused-ok: WP-C's Edit names and order (WP-E shares the helper)
export function rekeyOrder(recipe, i) {
    const rekey = (key) => (key.length > i ? key.map((id, k) => (k === i ? groupLevelId([id]) : id)) : key);
    const patch = {};
    const keys = keysOf(recipe);
    if (keys) patch.order = { ...recipe.order, keys: keys.map(rekey) };
    if (Array.isArray(recipe.groupOverrides) && recipe.groupOverrides.some((o) => Array.isArray(o.key))) {
        patch.groupOverrides = recipe.groupOverrides.map((o) => (Array.isArray(o.key) ? { ...o, key: rekey(o.key) } : o));
    }
    return Object.keys(patch).length ? { patch, count: Object.keys(patch).length } : null;
}

// ---------------------------------------------------------------------------------------------- add, freeze, drop

/**
 * The level id of a value the user typed for a level the data lacks (2.6). Written only through `canonLabel`, the
 * function pinned to the engine's by tests/data/level_id_vectors.json.
 * @param {string} text
 * @param {{numeric?: boolean}} [opts] - the column's categories are numbers
 * @returns {{id: string, kind: 'text'|'number', value: string|number|bigint, spaces?: boolean}|{error: 'empty'|'not_a_number'}}
 */
// export-unused-ok: WP-C's Add group dialog
export function typedLevelId(text, opts = {}) {
    if (typeof text !== 'string' || text === '') return { error: 'empty' };
    if (!opts.numeric) {
        return { id: canonLabel(text), kind: 'text', value: text, ...(text !== text.trim() ? { spaces: true } : {}) };
    }
    const t = text.trim();
    if (!/^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/.test(t)) return { error: 'not_a_number' };
    if (/^[+-]?\d+$/.test(t)) {
        const big = BigInt(t);
        const value = big > BigInt(Number.MAX_SAFE_INTEGER) || big < -BigInt(Number.MAX_SAFE_INTEGER) ? big : Number(t);
        return { id: canonLabel(value), kind: 'number', value };
    }
    const value = Number(t);
    if (!Number.isFinite(value)) return { error: 'not_a_number' };
    return { id: canonLabel(value), kind: 'number', value };
}

/**
 * Whether a group with `key` exists or is known already, or the grouping is at its group limit: Add group is then
 * disabled, with the reason.
 * @returns {?{reason: 'exists', group: OrderedGroup}|{reason: 'limit', limit: number}}
 */
// export-unused-ok: WP-C's Add group dialog
export function duplicateOf(ord, key) {
    const text = keyText(key);
    const found = ord.all.find((g) => keyText(g.key) === text);
    if (found) return { reason: 'exists', group: found };
    const limit = GROUPING_LIMITS.groups;
    if (ord.all.filter((g) => !g.small).length >= limit) return { reason: 'limit', limit };
    return null;
}

/** A group's `groupOverrides` entry made explicit (Freeze): its key and the name and colour it shows now. */
function frozenEntry(group) {
    const base = group.entry ? { ...group.entry } : { name: group.generated };
    const out = { ...base, key: group.key };
    if (!(typeof out.label === 'string' && out.label !== '')) out.label = group.name;
    if (!isColour(out.color) && isColour(group.colour)) out.color = group.colour;
    if (group.off) out.off = true;                      // an automatic group is off only through an inner grouping: Freeze makes that its own
    return out;
}

/** What identifies an entry: its key when it has one, else its name (as `groupOverridesOf` matches them). */
const entryId = (o) => (Array.isArray(o.key) ? `k${keyText(o.key)}` : `n${o.name}`);

/** The list of overrides with `entries` in the place of the ones they extend, the rest appended. */
function mergeEntries(recipe, groups, entries) {
    const list = Array.isArray(recipe.groupOverrides) ? [...recipe.groupOverrides] : [];
    entries.forEach((entry, n) => {
        const text = keyText(entry.key);
        const at = list.findIndex((o) => (groups[n].entry && entryId(o) === entryId(groups[n].entry)) || (Array.isArray(o.key) && keyText(o.key) === text));
        if (at >= 0) list[at] = entry; else list.push(entry);
    });
    return list;
}

/**
 * Add group (2.6): an empty named group, custom, made by choosing one level per factor. One entry of `groupOverrides`
 * with the generated name and the key; its place is the default's unless it is moved.
 * @param {Object} recipe
 * @param {ReturnType<typeof groupingOrder>} ord
 * @param {string[]} key - one level id per factor (`typedLevelId` for a typed value)
 * @param {{label?: string, color?: string}} [settings]
 * @param {(key: string[]) => string} [generatedOf] - the generated name of a key (`keyNamer(recipe, reply, titleOf, true)`)
 * @returns {{patch: Object, count: 1}|{error: 'duplicate'|'limit'|'bad_key', of?: OrderedGroup}}
 */
// export-unused-ok: WP-C's Add group
export function addGroup(recipe, ord, key, settings = {}, generatedOf) {
    const checked = validKey(key);
    if (!checked || checked.length !== recipe.partitionings.length || isSmallKey(checked)) return { error: 'bad_key' };
    const dup = duplicateOf(ord, checked);
    if (dup) return dup.reason === 'exists' ? { error: 'duplicate', of: dup.group } : { error: 'limit' };
    const entry = { name: generatedOf ? generatedOf(checked) : checked.join(' | '), key: checked };
    if (typeof settings.label === 'string' && settings.label !== '') entry.label = settings.label;
    if (isColour(settings.color)) entry.color = settings.color;
    const list = Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides : [];
    return { patch: { groupOverrides: [...list, entry] }, count: 1 };
}

/** The order's patch that holds the freshly frozen keys: a manual list is completed first, a rule stores nothing. */
function frozenPlace(recipe, ord) {
    return keysOf(recipe) ? { order: { ...recipe.order, keys: completedKeys(recipe, ord) } } : {};
}

/**
 * Freeze (2.7.2): make an automatic group custom by saving what it shows now (its key, name and colour) as explicit values,
 * so it is kept, found by its levels, when the data changes. Offered for an automatic group only; a custom one is left
 * as it is.
 */
// export-unused-ok: WP-C's Freeze
export function freezeGroup(recipe, ord, key) {
    const text = keyText(key);
    const group = ord.all.find((g) => keyText(g.key) === text);
    if (!group || group.small || group.origin !== 'derived') return null;
    return result({ groupOverrides: mergeEntries(recipe, [group], [frozenEntry(group)]), ...frozenPlace(recipe, ord) }, 1);
}

/** Freeze all (2.7.2): every automatic group with cells, one patch; at most `max` of them (the room the group limit leaves). */
// export-unused-ok: WP-C's bulk menu
export function freezeAll(recipe, ord, max = Infinity) {
    const groups = ord.all.filter((g) => g.index >= 0 && !g.small && g.origin === 'derived').slice(0, Math.max(0, max));
    if (!groups.length) return null;
    return result({ groupOverrides: mergeEntries(recipe, groups, groups.map(frozenEntry)), ...frozenPlace(recipe, ord) }, groups.length);
}

/**
 * Turn a group off or on (group-states-082.md 2): `off: true` in the group's entry, which is made when it has none; turning it
 * on takes `off` out and leaves the entry, so the group stays custom until Reset or Drop. Nothing is asked of the server and
 * nothing is in the hash. The collected small group has no switch (Settings, Small groups is its control), and a group that
 * is off only through an inner grouping is turned on there.
 * @param {Object} recipe
 * @param {ReturnType<typeof groupingOrder>} ord
 * @param {string[]} key
 * @param {boolean} off
 * @returns {?{patch: Object, count: 1}} null when there is nothing to do
 */
// export-unused-ok: the group list's row menu
export function setGroupOff(recipe, ord, key, off) {
    const text = keyText(key);
    const group = ord.all.find((g) => keyText(g.key) === text);
    if (!group || group.small) return null;
    const own = !!(group.entry && group.entry.off === true);
    if (off === own) return null;
    const list = Array.isArray(recipe.groupOverrides) ? [...recipe.groupOverrides] : [];
    if (off) {
        const entry = group.entry ? { ...group.entry, key: group.key, off: true } : { name: group.generated, key: group.key, off: true };
        const at = group.entry ? list.findIndex((o) => entryId(o) === entryId(group.entry)) : -1;
        if (at >= 0) list[at] = entry; else list.push(entry);
    } else {
        const at = list.findIndex((o) => entryId(o) === entryId(group.entry));
        if (at < 0) return null;
        list[at] = withoutField(list[at], 'off');
    }
    return { patch: { groupOverrides: list }, count: 1 };
}

/** Turn all groups on: `off` out of every entry that has it, the entries left (so the groups stay custom). Null when none is off. */
// export-unused-ok: the All groups menu
export function turnAllOn(recipe) {
    const list = Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides : [];
    const count = list.filter((o) => o.off === true).length;
    if (!count) return null;
    return { patch: { groupOverrides: list.map((o) => (o.off === true ? withoutField(o, 'off') : o)) }, count };
}

/** Entries of `groupOverrides` without the ones whose `entryId` is in `gone`, as a patch field (ids are unique in a normalised list). */
function withoutEntries(recipe, gone) {
    const list = Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides : [];
    return listOrUndefined(list.filter((o) => !gone.has(entryId(o))));
}

/**
 * Drop (an empty group) or Reset (a group with cells), one operation (2.6, 2.7.2): remove what is saved for the group,
 * its entry, its place in the manual list and, for one factor, its level's rename and colour. Back to derived.
 */
// export-unused-ok: WP-C's row actions
export function dropGroup(recipe, ord, key) {
    const text = keyText(key);
    const group = ord.all.find((g) => keyText(g.key) === text);
    if (!group || !group.saved.length && !(group.entry)) return null;
    const entries = new Set((recipe.groupOverrides || []).filter((o) => (group.entry && entryId(o) === entryId(group.entry)) || (Array.isArray(o.key) && keyText(o.key) === text)).map(entryId));
    const patch = { ...orderWithout(recipe, new Set([text])) };
    if (entries.size) patch.groupOverrides = withoutEntries(recipe, entries);
    if (recipe.partitionings.length === 1 && (group.saved.includes('level-name') || group.saved.includes('level-colour'))) {
        patch.partitionings = withFactor(recipe, 0, (p) => withoutLevelSettings(p, new Set([key[0]])));
    }
    return Object.keys(patch).length ? { patch, count: 1 } : null;
}

/**
 * Drop all empty groups (2.7.4): for every group with no cells its entry, its place in the list and, for one factor, its
 * level's rename and colour; and every setting that matches no group with cells and cannot be placed. Groups with cells
 * and everything that is not an entry of a group stay.
 * @returns {?{patch: Object, count: number, groups: number, settings: number}}
 */
// export-unused-ok: WP-C's bulk menu
export function dropEmptyGroups(recipe, ord) {
    const empty = ord.all.filter((g) => g.index < 0);
    const list = Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides : [];
    const onGroups = new Set(ord.all.filter((g) => g.index >= 0 && g.entry).map((g) => entryId(g.entry)));
    const gone = new Set(list.filter((o) => !onGroups.has(entryId(o))).map(entryId));
    const placed = new Set(empty.map((g) => g.entry).filter(Boolean).map(entryId));
    const settings = [...gone].filter((name) => !placed.has(name)).length;
    const texts = new Set(empty.map((g) => keyText(g.key)));
    const patch = { ...orderWithout(recipe, texts) };
    if (gone.size) patch.groupOverrides = withoutEntries(recipe, gone);
    if (recipe.partitionings.length === 1) {
        const ids = new Set(empty.map((g) => g.key[0]));
        const p = recipe.partitionings[0];
        const touches = [...ids].some((id) => (p.labels && id in p.labels) || (p.colors && isObject(p.colors.overrides) && id in p.colors.overrides));
        if (touches) patch.partitionings = withFactor(recipe, 0, (q) => withoutLevelSettings(q, ids));
    }
    const groups = empty.filter((g) => g.saved.length || g.entry).length;
    if (!Object.keys(patch).length) return null;
    return { patch, count: groups + settings, groups, settings };
}

// ---------------------------------------------------------------------------------------------- the bulk resets (2.7.5)

const entriesWith = (recipe, test) => (Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides.filter(test) : []);

/** Reset group names: the `label` of every entry, and for one factor the level renames. */
// export-unused-ok: WP-C's bulk menu
export function resetGroupNames(recipe) {
    const named = entriesWith(recipe, (o) => typeof o.label === 'string' && o.label !== '');
    const levels = recipe.partitionings.length === 1 && recipe.partitionings[0].labels ? Object.keys(recipe.partitionings[0].labels).length : 0;
    const count = named.length + levels;
    if (!count) return null;
    const list = (recipe.groupOverrides || []).map((o) => withoutField(o, 'label')).filter(hasSetting);
    const patch = { groupOverrides: listOrUndefined(list) };
    if (levels) patch.partitionings = withFactor(recipe, 0, (p) => withoutField(p, 'labels'));
    return { patch, count };
}

/** Reset group colors: the `color` of every entry, and for one factor the level colour overrides. Palettes stay. */
// export-unused-ok: WP-C's bulk menu
export function resetGroupColors(recipe) {
    const coloured = entriesWith(recipe, (o) => isColour(o.color));
    const p0 = recipe.partitionings.length === 1 ? recipe.partitionings[0] : null;
    const levels = p0 && p0.colors && isObject(p0.colors.overrides) ? Object.keys(p0.colors.overrides).length : 0;
    const count = coloured.length + levels;
    if (!count) return null;
    const list = (recipe.groupOverrides || []).map((o) => withoutField(o, 'color')).filter(hasSetting);
    const patch = { groupOverrides: listOrUndefined(list) };
    if (levels) patch.partitionings = withFactor(recipe, 0, (p) => withoutLevelSettings(p, null, { names: false }));
    return { patch, count };
}

/** Reset order: the grouping's order and every factor's rule. */
// export-unused-ok: WP-C's bulk menu, the indicator
export function resetOrder(recipe) {
    const rules = recipe.partitionings.filter((p) => p.order).length;
    const order = recipe.order ? 1 : 0;
    if (!rules && !order) return null;
    const patch = {};
    if (order) patch.order = undefined;
    if (rules) patch.partitionings = recipe.partitionings.map((p) => (p.order ? withoutField(p, 'order') : p));
    return { patch, count: rules + order, rules, order: order === 1 };
}

/** Reset all: every group derived again: all settings of groups, the order and the rules. Factors, bins and palettes stay. */
// export-unused-ok: WP-C's bulk menu
export function resetAll(recipe) {
    const entries = Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides.length : 0;
    const reset = resetOrder(recipe);
    const p0 = recipe.partitionings.length === 1 ? recipe.partitionings[0] : null;
    const levelNames = p0 && p0.labels ? Object.keys(p0.labels).length : 0;
    const levelColours = p0 && p0.colors && isObject(p0.colors.overrides) ? Object.keys(p0.colors.overrides).length : 0;
    const count = entries + (reset ? reset.count : 0) + levelNames + levelColours;
    if (!count) return null;
    const patch = { groupOverrides: undefined, ...(reset ? reset.patch : {}) };
    if (levelNames || levelColours) {
        const parts = patch.partitionings || recipe.partitionings;
        patch.partitionings = parts.map((p, k) => (k === 0 ? withoutLevelSettings(p, null) : p));
    }
    return { patch, count };
}

/**
 * Every bulk action of the menu (2.7.5) as it would run now: its result with the count, or null (disabled at zero).
 * @returns {{resetNames: ?Object, resetColors: ?Object, resetOrder: ?Object, resetAll: ?Object, dropEmpty: ?Object, freezeAll: ?Object, turnAllOn: ?Object}}
 */
// export-unused-ok: WP-C's bulk menu
export function bulkActions(recipe, ord) {
    return { resetNames: resetGroupNames(recipe), resetColors: resetGroupColors(recipe), resetOrder: resetOrder(recipe),
        resetAll: resetAll(recipe), dropEmpty: dropEmptyGroups(recipe, ord), freezeAll: freezeAll(recipe, ord), turnAllOn: turnAllOn(recipe) };
}

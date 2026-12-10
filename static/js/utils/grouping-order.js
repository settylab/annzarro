/**
 * Group order (category-order-082.md, group-order-anchors-082.md): the one place the order of a grouping's final groups is
 * decided, as utils/grouping-colours.js is for colours. Every consumer reads it through `groupSources().orderOf(id, reply)`
 * (utils/group-sources.js); nothing else sorts a grouping's groups.
 *
 * The order is a DISPLAY field. It lives in `recipe.order` (a rule `by: 'size'|'name'` and `reverse`, and over it the
 * anchors of the groups that were moved or frozen, applied in Manual mode: utils/order-anchors.js) and in a factor's
 * `partitioning.order` (a rule only). A full list of group keys (`order.keys`, test builds) is read as anchors and never
 * written. It is no part of the hash and the server never sees it: an edit of it asks for nothing, recomputes nothing, and
 * reaches every consumer at once.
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
import { limit } from './limits.js';
import { keyText, isSmallKey, normalizeOrder, normalizeFactorOrder, ruleOf, validKey, anchorsOf, isManual } from './order-schema.js';
import { resolveAnchors, anchorsOfOrder, settleAnchors } from './order-anchors.js';
import { isColourString } from './uns-palette.js';
import { ownOffOf, visibleFor, rekeyVisible } from './group-visible.js';
import { rememberedIds } from './factor-levels.js';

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
 * @property {string[]} saved - what is saved for it: 'name', 'colour', 'added' (an entry that sets nothing, on a group that exists only through it), 'position', 'level-name', 'level-colour'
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
    const legacy = !!order && Array.isArray(order.keys);
    const manualIn = isManual(order);
    // the groups that have an anchor (applying or dormant) are custom by position; known once the anchors are laid
    const anchoredTexts = new Set();
    // a level the data lists (a group with 0 cells that is a row without any entry)
    const listedIds = new Set(oneFactor && infos[0] && Array.isArray(infos[0].levels) ? infos[0].levels : []);
    // an entry that sets nothing makes a group custom ('added') only when the row exists through it: a group with no cell that the data
    // does not list. On a group that exists anyway it is inert (0.8.3: being off, which 0.8.2 kept in such an entry, is not custom)
    const savedOf = (key, entry, empty = false) => {
        const out = [];
        if (entry && typeof entry.label === 'string' && entry.label !== '') out.push('name');
        if (entry && isColour(entry.color)) out.push('colour');
        if (entry && !out.length && empty && !(oneFactor && listedIds.has(key[0]))) out.push('added');
        if (anchoredTexts.has(keyText(key))) out.push('position');
        if (oneFactor) {
            const p = parts[0];
            if (p.labels && typeof p.labels[key[0]] === 'string') out.push('level-name');
            if (p.colors && isObject(p.colors.overrides) && isColour(p.colors.overrides[key[0]])) out.push('level-colour');
        }
        return out;
    };
    // which groups are shown: `recipe.visible` only (an old entry's `off` is moved there when the recipe is normalized)
    const ownOff = ownOffOf(recipe.visible);
    const offOf = (key, small, offBy) => { const own = !small && ownOff(key); return { off: own || offBy.length > 0, offOwn: own, offBy }; };
    const originOf = (entry, saved) => (saved.length ? 'custom' : 'derived');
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
            ...offOf(g.key, small, small ? [] : offByOf(g.key)) };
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
    // a legacy list names groups, and an applying anchor makes its group known: either puts a group the data lacks in the list
    const listOnly = [];
    const onlyAnchor = new Set();     // empty groups the data lacks that are known only through their anchor: without it they are gone
    if (legacy) {
        for (const key of order.keys) {
            const before = found.size;
            add(key);
            if (found.size > before) listOnly.push(key);
        }
    } else if (manualIn) {
        for (const a of order.anchors) {
            const before = found.size;
            add(a.key);
            if (found.size > before) onlyAnchor.add(keyText(a.key));
        }
    }
    // every entry with a key places its group; one that a group with cells has is that group's, and `add` skips it
    for (const o of overrides) if (Array.isArray(o.key)) add(o.key);
    if (oneFactor) {
        const p = parts[0];
        const listedIds = new Set((infos[0] || {}).levels || []);
        const remembered = rememberedIds(p);      // a level the factor remembers as ticked or unticked and the data lacks is inert (Amendment 3, F5): its name and color stay stored, and it makes no group, not even an empty one
        for (const id of [...Object.keys(p.labels || {}), ...Object.keys((p.colors && p.colors.overrides) || {})]) if (!listedIds.has(id) && !remembered.has(id)) add([id]);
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
        const saved = savedOf(key, entry, true);
        return { key, index: -1, n: 0, name: unique(label, taken), generated: unique(generatedOf(key), takenGenerated), colour,
            origin: originOf(entry, saved), saved, entry, small: false, ...offOf(key, false, offByOf(key)) };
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

    // --- the rule's order (the base), then the anchors over it (group-order-anchors-082.md 1.2)
    const ruleSequence = (rule) => {
        if (rule.rule === 'size') {
            const cells = merged.filter((g) => g.index >= 0).sort((a, b) => (rule.reverse ? a.n - b.n : b.n - a.n) || inDefault(a, b));
            return { sequence: [...cells, ...merged.filter((g) => g.index < 0)], state: 'size' };
        }
        if (rule.rule === 'name') {
            return { sequence: [...merged].sort((a, b) => (rule.reverse ? -1 : 1) * COLLATOR.compare(a.name, b.name) || inDefault(a, b)), state: 'name' };
        }
        if (rule.reverse) return { sequence: [...merged].reverse(), state: 'reversed' };
        return { sequence: merged, state: !rule.known ? 'unknown' : 'default' };
    };
    const rule = ruleOf(order);
    const base = ruleSequence(rule);
    const baseKeys = base.sequence.map((g) => g.key);
    const byText = new Map(merged.map((g) => [keyText(g.key), g]));
    // the order as it applies: a legacy list is read as anchors over the default order (5)
    let effective = {};
    if (order) for (const f of ['by', 'reverse']) if (order[f] !== undefined) effective[f] = order[f];
    let anchors = anchorsOf(order);
    if (legacy) {
        const used = new Set();
        const target = [];
        for (const key of order.keys) {
            const text = keyText(key);
            if (byText.has(text) && !used.has(text)) { target.push(byText.get(text)); used.add(text); }
        }
        const full = [...target, ...merged.filter((g) => !used.has(keyText(g.key)))];
        anchors = anchorsOfOrder(baseKeys, full.map((g) => g.key), { forced: listOnly });
        effective = { mode: 'manual', anchors };
    } else if (anchors.length) {
        effective.anchors = anchors;
        if (manualIn) effective.mode = 'manual';
    }
    const manual = legacy || manualIn;
    const laid = manual ? resolveAnchors(baseKeys, anchors) : null;
    const sequence = manual ? laid.sequence.map((k) => byText.get(keyText(k))) : base.sequence;
    if (laid) for (const t of [...laid.applying, ...laid.dormant]) anchoredTexts.add(t);
    // what is saved for a group is known now: its place counts when it has an anchor
    for (const g of [...real, ...empties]) {
        g.saved = savedOf(g.key, g.entry, g.index < 0);
        g.origin = originOf(g.entry, g.saved);
        // an entry that sets nothing on a group that exists without it holds nothing: the next write drops it (`inertEntryIds`)
        g.inert = !!(g.entry && !(typeof g.entry.label === 'string' && g.entry.label !== '') && !isColour(g.entry.color) && !g.saved.includes('added'));
    }
    let status;
    // every anchor is a missing record's: no stored place applies or waits in this list, so it is the rule's (4.7). The stored order stays
    // Manual, so a move still adds its anchor and keeps the missing ones
    const held = manual && !legacy && anchors.length > 0 && laid.applying.size + laid.dormant.size === 0;
    if (held) {
        status = { state: base.state, moved: 0, dormant: 0, inactive: 0, held: anchors.length, legacy: false };
        if (['size', 'name', 'reversed'].includes(base.state)) status.reverse = rule.reverse;
    } else if (manual) {
        status = { state: 'manual', base: base.state, reverse: rule.reverse, moved: laid.applying.size, dormant: laid.dormant.size, inactive: 0, legacy };
    } else {
        status = { state: base.state, moved: 0, dormant: 0, inactive: anchors.length, legacy: false };
        if (['size', 'name', 'reversed'].includes(base.state)) status.reverse = rule.reverse;
    }
    const all = [...sequence, ...small];
    const ordered = all.filter((g) => g.index >= 0);
    const groupsIndex = Int32Array.from(ordered.map((g) => g.index));
    const rank = new Int32Array(groups.length);
    groupsIndex.forEach((index, position) => { rank[index] = position; });
    const offOnes = all.filter((g) => g.off);
    status = { ...status, stored: manual ? anchors.length : (order ? 1 : 0), groups: bodies.length, empty: empties.length, small: small.length > 0,
        offGroups: offOnes.filter((g) => g.index >= 0).length, offCells: offOnes.reduce((sum, g) => sum + g.n, 0) };
    // the stored switch list: its mode, its keys, and the keys no row has now (a group the cells shown do not have)
    const rowTexts = new Set(all.map((g) => keyText(g.key)));
    const vis = recipe.visible && Array.isArray(recipe.visible.keys) ? recipe.visible : null;
    status.visible = vis ? { mode: vis.mode, stored: vis.keys.length, stale: vis.keys.filter((k) => !rowTexts.has(keyText(k))).length } : null;
    for (const t of [...onlyAnchor]) if (entryByKey.has(t)) onlyAnchor.delete(t);
    // --- what is saved for a group that is no row: its entry, its anchor, or both, one record per key (order-only-custom-082.md 3)
    // (a legacy list has no stored anchors of its own: its keys are read as anchors only to lay it out)
    const missing = missingRecords({ overrides, anchors: legacy ? [] : anchors, all, parts, generatedOf, separator: recipe.separator === undefined ? ' | ' : recipe.separator });
    status.missing = missing.length;
    const baseUnder = (r) => ruleSequence({ rule: r.rule || null, reverse: r.reverse === true, known: true }).sequence;
    return { groups: groupsIndex, rank, all, drawn: all.filter((g) => !g.off), off: new Set(offOnes.map((g) => keyText(g.key))), levels, status,
        base: base.sequence, baseUnder, onlyAnchor, order: effective, resolution: laid, missing };
}

/** What an entry saves, in the words of a row's `saved` (an entry that sets nothing else is an added group). */
function entrySaved(entry) {
    const out = [];
    if (typeof entry.label === 'string' && entry.label !== '') out.push('name');
    if (isColour(entry.color)) out.push('colour');
    if (!out.length) out.push('added');
    return out;
}

/**
 * The saved records whose group is no row of the list: one per key, an entry, an anchor, or both (a keyless entry is by name). An
 * entry is missing when no row has it; an anchor, when its key is no row, in either mode.
 * @returns {Array<{id: string, key: ?string[], name: string, entry: ?Object, anchor: ?Object, saved: string[]}>}
 */
function missingRecords({ overrides, anchors, all, parts, generatedOf, separator }) {
    const rows = new Set(all.map((g) => keyText(g.key)));
    const placed = new Set(all.map((g) => g.entry).filter(Boolean));
    const out = new Map();
    for (const o of overrides) {
        if (placed.has(o)) continue;
        const id = Array.isArray(o.key) ? `k${keyText(o.key)}` : `n${o.name}`;
        if (!out.has(id)) out.set(id, { id, key: o.key || null, name: o.name, entry: o, anchor: null });
    }
    for (const a of anchors) {
        const text = keyText(a.key);
        if (rows.has(text)) continue;
        const id = `k${text}`;
        if (out.has(id)) { out.get(id).anchor = a; continue; }
        // the name of a key the grouping has the factors for is its generated name; any other is its level ids as text
        const name = a.key.length === parts.length ? generatedOf(a.key) : a.key.map((x) => x.replace(/^[a-z]+:/, '')).join(separator);
        out.set(id, { id, key: a.key, name, entry: null, anchor: a });
    }
    return [...out.values()].map((r) => ({ ...r, saved: [...(r.entry ? entrySaved(r.entry) : []), ...(r.anchor ? ['position'] : [])] }));
}

/**
 * What a saved order says when there is no reply to place it on (a refused grouping, a factor this dataset lacks, a
 * closed panel): that one is saved, and of what kind.
 * @returns {?{kind: 'manual'|'list'|'size'|'name'|'reverse'|'unknown', count: number, reverse: boolean}} null for the default order
 */
// export-unused-ok: WP-C's indicator reads it
export function storedOrder(recipe) {
    const order = recipe && isObject(recipe.order) ? recipe.order : null;
    if (!order) return null;
    if (Array.isArray(order.keys)) return { kind: 'list', count: order.keys.length, reverse: false };
    if (isManual(order)) return { kind: 'manual', count: order.anchors.length, reverse: ruleOf(order).reverse };
    const { rule, reverse, known } = ruleOf(order);
    if (!known) return { kind: 'unknown', count: 0, reverse: false };
    if (!rule && !reverse) return null;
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
const keysOf = (recipe) => (recipe.order && Array.isArray(recipe.order.keys) ? recipe.order.keys : null);   // a legacy list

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

// ---------------------------------------------------------------------------------------------- anchors: the edits (group-order-anchors-082.md 2, 3, 6)

/** Fields of an order that this module writes; any other field of a stored order is carried along. */
const ORDER_OWN = ['keys', 'by', 'reverse', 'mode', 'anchors'];

/**
 * The order to store: the rule (`by`, `reverse`) and the anchors, in Manual or not, over the unknown fields of what is stored.
 * `undefined` when nothing is left (the default order, no anchor), which removes the field. `keys` is never written.
 */
function storedFrom(recipe, { by, reverse, anchors = [], manual = false }) {
    const out = {};
    const had = isObject(recipe.order) ? recipe.order : {};
    for (const k of Object.keys(had)) if (!ORDER_OWN.includes(k)) out[k] = had[k];
    if (by !== undefined) out.by = by;
    if (reverse === true) out.reverse = true;
    if (anchors.length) {
        out.anchors = anchors;
        if (manual) out.mode = 'manual';
    }
    return Object.keys(out).length ? out : undefined;
}

/** The rule of an order as the model resolved it: `{by?, reverse?}`. */
const ruleFields = (ord) => ({ by: ord.order.by, reverse: ord.order.reverse === true });

/** How many times the check of a move failed and the fallback ran: a property test keeps it at 0. */
// export-unused-ok: the property test reads the counter
export const ANCHOR_DEBUG = { fallbacks: 0 };

const sameList = (a, b) => a.length === b.length && a.every((k, i) => keyText(k) === keyText(b[i]));

/** The anchor that puts `list[i]` where it is: first, last (when `sticky`) or right after the group above it; `pin` is carried. */
function anchorAt(list, i, { sticky = false, pin = false } = {}) {
    const out = { key: list[i] };
    if (i === list.length - 1 && sticky) out.last = true; else out.after = i === 0 ? null : list[i - 1];
    if (pin) out.pin = true;
    return out;
}

/** The groups of the order as shown, the collected small group left out. */
const shownKeys = (ord) => ord.all.filter((g) => !g.small).map((g) => g.key);

/**
 * Every anchor with a target in the resolution (applying, or dormant by a cycle) rewritten to sit right after its predecessor in `list`,
 * which reproduces `list` whatever the rest and cannot form a cycle: the fallback of a move that failed its check (2, step 4). An anchor
 * dormant because its neighbour is missing from the data has no target and stays as it is.
 */
function anchorsFollowing(anchors, laid, list) {
    const at = new Map(list.map((k, i) => [keyText(k), i]));
    return anchors.map((a) => {
        const t = keyText(a.key);
        if (!laid.target.has(t) || !at.has(t)) return a;
        return anchorAt(list, at.get(t), { pin: a.pin === true });
    });
}

/** Whether `anchors` over the base give `list`. */
const gives = (ord, anchors, list) => sameList(resolveAnchors(listBase(ord), anchors).sequence, list);
const listBase = (ord) => ord.base.map((g) => g.key);

/**
 * `anchors` in the settled form (one first, one last, no two after the same group; `settleAnchors`) over `list`, when the form gives
 * the same list; the anchors as they are otherwise. The anchors of a group the resolution left dormant (a neighbour the data lacks)
 * are not touched, and the ones this edit makes new (no mark in the resolution) are.
 */
function settled(ord, anchors, list, last = null) {
    const laid = ord.resolution;
    const applies = (t) => !laid || laid.target.has(t) || !(laid.dormant.has(t) || laid.absent.has(t));
    const out = settleAnchors(anchors, list, { applies, last });
    return gives(ord, out, list) ? out : anchors;
}

/**
 * The patch that makes `list` the order: `anchors` as stored (Manual when there is one), settled, checked, and rewritten by the
 * fallback when the check fails.
 * @param {Set<string>} [last] - key texts that take `last` when they end the list (`settleAnchors`)
 */
function manualPatch(recipe, ord, anchors, list, rule, last = null) {
    let use = settled(ord, anchors, list, last);
    if (!gives(ord, use, list)) {
        ANCHOR_DEBUG.fallbacks++;
        use = anchorsFollowing(anchors, resolveAnchors(listBase(ord), anchors), list);
    }
    return { order: storedFrom(recipe, { ...rule, anchors: use, manual: use.length > 0 }) };
}

/**
 * Whether a stored order would keep more places than a grouping may hold (`limit('groups')`, the administrator's). The normalizer
 * cuts the list at that limit, so a writer that stored more would lose its last places without a word (a move at the cap).
 * @param {?Object} order - the order a patch would store
 * @param {ReturnType<typeof groupingOrder>} ord
 * @returns {?{cap: number, held: number}} `held`: the stored places whose group is no row (Not in these groups); null when it fits
 */
function overCap(order, ord) {
    const anchors = order && Array.isArray(order.anchors) ? order.anchors : [];
    const cap = limit('groups');
    if (anchors.length <= cap) return null;
    const rows = new Set(ord.all.map((g) => keyText(g.key)));
    return { cap, held: anchors.filter((a) => !rows.has(keyText(a.key))).length };
}

/** The refusal of a writer that would store more places than the limit: no patch, so nothing changes. */
const refusedAtCap = (cap) => ({ refused: 'cap', cap: cap.cap, held: cap.held });

/**
 * Move a group (2): one function for every edit of the place of a group. Under Manual only the group, and the anchors that were
 * glued to it, are rewritten; under a rule the order becomes manual with this one anchor, and the earlier (inactive) anchors go.
 * @param {Object} recipe
 * @param {ReturnType<typeof groupingOrder>} ord
 * @param {string[]} key
 * @param {?string[]} beforeKey - null: to the end
 * @param {{pin?: boolean}} [opts] - `pin`: the anchor is kept even where the group would be in its natural place (Freeze)
 * @returns {?{patch: Object, count: 1, from: 'rule'|'manual', dropped: number}|{refused: 'cap', cap: number, held: number}} null when the group stays
 *   where it is; `refused` (no patch) when the move would store more places than the groups limit
 */
function placeGroup(recipe, ord, key, beforeKey, opts = {}) {
    if (isSmallKey(key) || (beforeKey && isSmallKey(beforeKey))) return null;
    const text = keyText(key);
    const before = beforeKey ? keyText(beforeKey) : null;
    if (before === text) return null;
    const list = shownKeys(ord);
    if (!list.some((k) => keyText(k) === text)) return null;
    const rest = list.filter((k) => keyText(k) !== text);
    const found = before === null ? -1 : rest.findIndex((k) => keyText(k) === before);
    const moved = found < 0 ? [...rest, key] : [...rest.slice(0, found), key, ...rest.slice(found)];
    // a move to the place it is in changes nothing: it does not write an anchor, and does not end a rule
    if (sameList(moved, list)) return null;
    const rule = ruleFields(ord);
    const at = moved.findIndex((k) => keyText(k) === text);
    const cur = ord.order;
    const manual = cur.mode === 'manual';
    const mine = (cur.anchors || []).find((a) => keyText(a.key) === text);
    const own = anchorAt(moved, at, { sticky: true, pin: opts.pin === true || (mine && mine.pin === true) });
    if (!manual) {
        const dropped = (cur.anchors || []).length;
        const order = storedFrom(recipe, { ...rule, anchors: [own], manual: true });
        const over = overCap(order, ord);
        if (over) return refusedAtCap(over);
        return { patch: { order }, count: 1, from: 'rule', dropped };
    }
    const laid = ord.resolution;
    // 1. the anchors glued to the group stay where they are; 2. its own anchor goes last; 3. prune; 4. check
    let next = cur.anchors.filter((a) => keyText(a.key) !== text);
    const glued = new Set();
    next = next.map((a) => {
        const t = keyText(a.key);
        const target = laid.target.get(t);
        if (!target || target.after !== text) return a;
        glued.add(t);
        return anchorAt(moved, moved.findIndex((k) => keyText(k) === t), { pin: a.pin === true });
    });
    next.push(own);
    const candidates = [text, ...glued];
    for (let again = true; again;) {
        again = false;
        for (const t of candidates) {
            const i = next.findIndex((a) => keyText(a.key) === t);
            if (i < 0 || next[i].pin === true) continue;
            // the group the user moved is custom, even when the anchors of the groups that sat after it carry the move: its own anchor
            // goes only when it had one (moving back to its natural place) or when no anchor is left at all
            if (t === text && !mine && next.length > 1) continue;
            // a group with no cell and nothing else saved is known by its anchor alone: without it the group is gone, not "natural"
            if (ord.onlyAnchor.has(t)) continue;
            const without = next.filter((_, k) => k !== i);
            if (gives(ord, without, moved)) { next = without; again = true; }
        }
    }
    // the group that ends the list takes `last` over when the one moved was last (the custom group above its old place), and the one
    // moved to the end is last already (its own anchor)
    const takes = new Set();
    if (mine && mine.last === true && keyText(list[list.length - 1]) === text) takes.add(keyText(moved[moved.length - 1]));
    const made = manualPatch(recipe, ord, next, moved, rule, takes);
    const over = overCap(made.order, ord);
    if (over) return refusedAtCap(over);
    return { ...result(made, 1), from: 'manual', dropped: 0 };
}

/** The same as `placeGroup`, under the name the drag, the keys and the row menu know it by (`beforeKey`: null is the end). */
// export-unused-ok: WP-C's drag and Alt+Up/Down
export function moveInOrder(recipe, ord, key, beforeKey) {
    return placeGroup(recipe, ord, key, beforeKey);
}

const jsonEqual = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/**
 * Set the order of `scope` ('groups' or a factor's index) to `rule`: `{by: 'size'}`, `{by: 'name'}`, `{reverse: true}`
 * (add `reverse: true` to a by-rule), or null for the default order. For the grouping this is Rule mode: the anchors stay
 * stored and stop applying (3). A binned factor takes no rule.
 */
// export-unused-ok: WP-C's sort actions
export function setOrder(recipe, scope, rule) {
    const bad = () => {};
    if (scope === 'groups') {
        const anchors = anchorsOf(recipe.order);
        const base = rule ? normalizeOrder(rule, bad) : null;
        const order = anchors.length ? { ...(base || {}), anchors } : base;
        if (!order && !recipe.order) return null;
        if (jsonEqual(order || undefined, recipe.order)) return null;
        const had = isObject(recipe.order) ? recipe.order : {};
        const carried = {};
        for (const k of Object.keys(had)) if (!ORDER_OWN.includes(k)) carried[k] = had[k];
        return result({ order: order ? { ...carried, ...order } : (Object.keys(carried).length ? carried : undefined) }, 1, { kept: anchors.length });
    }
    const p = recipe.partitionings[scope];
    if (!p || (rule && p.binning)) return null;
    const order = rule ? normalizeFactorOrder(rule, bad, false) : null;
    if (!order && !p.order) return null;
    return result({ partitionings: withFactor(recipe, scope, (q) => (order ? { ...q, order } : withoutField(q, 'order'))) }, 1);
}

/** Choose Manual in the menu: the stored anchors apply again over the rule that is active now. Null with no anchor, or when it applies already. */
// export-unused-ok: the Order menu's Manual
export function setManual(recipe) {
    const o = recipe.order;
    if (!isObject(o) || Array.isArray(o.keys) || o.mode === 'manual') return null;
    const anchors = anchorsOf(o);
    if (!anchors.length) return null;
    return result({ order: { ...o, mode: 'manual' } }, anchors.length);
}

/** Put moved groups back: every anchor out, active or not; the rule stays. */
// export-unused-ok: the Order menu's Put moved groups back
export function clearAnchors(recipe, ord) {
    const count = ord ? (ord.order.anchors || []).length : anchorsOf(recipe.order).length;
    if (!count) return null;
    return result({ order: storedFrom(recipe, ord ? ruleFields(ord) : { by: (recipe.order || {}).by, reverse: (recipe.order || {}).reverse }) }, count);
}

/**
 * Reverse the order of `scope`: the flag of a rule or of the default order. Under Manual (Q4) the whole shown order is
 * mirrored and stays Manual: the flag flips and the moved groups are written again from the reversed list, `first` turning
 * to `last`.
 */
// export-unused-ok: WP-C's Reverse
export function reverseOrder(recipe, scope, ord) {
    if (scope === 'groups' && ord && ord.order.mode === 'manual') {
        const list = shownKeys(ord).reverse();
        const at = new Map(list.map((k, i) => [keyText(k), i]));
        const laid = ord.resolution;
        // the moved groups are written again from the mirrored list; the others follow the reversed rule. The list on screen is the
        // mirror of the one before, but for what the rule's own ties are (equal counts, and empty groups under By cells, are not mirrored)
        const anchors = ord.order.anchors.map((a) => {
            const t = keyText(a.key);
            if (!laid.applying.has(t)) return a;
            return anchorAt(list, at.get(t), { sticky: a.last === true || a.after === null, pin: a.pin === true });
        });
        return result({ order: storedFrom(recipe, { ...ruleFields(ord), reverse: ord.order.reverse !== true, anchors, manual: true }) }, 1, { mirrored: true });
    }
    const current = scope === 'groups' ? recipe.order : (recipe.partitionings[scope] || {}).order;
    const next = {};
    if (isObject(current) && typeof current.by === 'string') next.by = current.by;
    if (!(isObject(current) && current.reverse === true)) next.reverse = true;
    return setOrder(recipe, scope, Object.keys(next).length ? next : null);
}

/**
 * "Use this order in the grouping" (4): a plot's drawn order of this grouping's groups, written once and never followed (PER-2), as
 * the fewest anchors over the default order. The plot's groups (with cells, on) take, in the plot's order, the places they hold now;
 * the rows it does not draw keep theirs. Anchors stored before are replaced, a pinned one keeps its pin.
 * @param {Object} recipe
 * @param {ReturnType<typeof groupingOrder>} ord
 * @param {string[][]} keys - the group keys in the plot's order
 * @returns {?{patch: Object, count: number, moved: number, anchors: Object[]}} null when nothing would change
 */
// export-unused-ok: the Cell Count and Cell-Gene plots push their order through the panel
export function orderFromPlot(recipe, ord, keys) {
    if (!Array.isArray(keys) || !keys.length) return null;
    const list = ord.all.filter((g) => !g.small);
    const byText = new Map(list.map((g) => [keyText(g.key), g]));
    const seen = new Set();
    const plot = [];
    for (const k of keys) {
        const t = keyText(k);
        const g = byText.get(t);
        if (!g || g.index < 0 || g.off || seen.has(t)) continue;
        seen.add(t);
        plot.push(g);
    }
    if (!plot.length) return null;
    const target = list.map((g) => g.key);
    let n = 0;
    list.forEach((g, i) => { if (seen.has(keyText(g.key))) target[i] = plot[n++].key; });
    const base = ord.baseUnder({ rule: null, reverse: false }).map((g) => g.key);
    const old = ord.order.anchors || [];
    const forced = list.filter((g) => g.index < 0 && g.saved.includes('position')).map((g) => g.key);
    const at = new Map(target.map((k, i) => [keyText(k), i]));
    let anchors = anchorsOfOrder(base, target, { forced, anchored: old.map((a) => a.key) });
    for (const a of old.filter((x) => x.pin === true && at.has(keyText(x.key)))) {
        const t = keyText(a.key);
        const j = anchors.findIndex((m) => keyText(m.key) === t);
        if (j >= 0) anchors[j] = { ...anchors[j], pin: true };
        else anchors.push(anchorAt(target, at.get(t), { sticky: a.last === true || a.after === null, pin: true }));
    }
    anchors.sort((x, y) => at.get(keyText(x.key)) - at.get(keyText(y.key)));
    // a missing record keeps what its place SAYS: the end it held ({last}) is still the end (the fewest-anchors pass writes every
    // place as "after the group above", which would turn the end into one more neighbour: never change a stored place silently)
    const held = new Set(forced.map(keyText));
    const ends = new Set(old.filter((a) => a.last === true && held.has(keyText(a.key))).map((a) => keyText(a.key)));
    if (ends.size) anchors = settleAnchors(anchors, target, { applies: (t) => ends.has(t), last: ends });
    if (!sameList(resolveAnchors(base, anchors).sequence, target)) {
        ANCHOR_DEBUG.fallbacks++;
        anchors = anchorsFollowing(anchors, resolveAnchors(base, anchors), target);
    }
    const order = storedFrom(recipe, { anchors, manual: anchors.length > 0 });
    if (jsonEqual(order, recipe.order)) return null;
    const over = overCap(order, ord);
    if (over) return refusedAtCap(over);
    return { patch: { order }, count: 1, moved: anchors.length, anchors };
}

/**
 * Old links with `order.keys` (5): the order read as anchors, in the recipe's own form. Null when the order is not a list. Run on a
 * grouping's first reply; no undo step, no message, no request.
 */
// export-unused-ok: the panel converts on its first reply
export function convertKeys(recipe, ord) {
    if (!ord.status.legacy) return null;
    const anchors = ord.order.anchors;
    return { patch: { order: storedFrom(recipe, { anchors, manual: anchors.length > 0 }) }, count: anchors.length };
}

/**
 * A stored manual order read once on load (the operator's rule: one first, one last, no two anchors after the same group): several
 * `last` or first anchors, or two after one group, are written in the settled form over the order they resolve to, so the list on
 * screen does not change (the one that ends the list keeps `last`, the others are `after` the group above them). Null when the order
 * is settled already, is not Manual, or the form would not give the same list.
 */
// export-unused-ok: the panel settles a stored order on its first reply
export function settleStoredOrder(recipe, ord) {
    if (!ord || ord.status.legacy || ord.order.mode !== 'manual' || !(ord.order.anchors || []).length) return null;
    const list = shownKeys(ord);
    const laid = ord.resolution;
    const out = settleAnchors(ord.order.anchors, list, { applies: (t) => laid.target.has(t) });
    if (jsonEqual(out, ord.order.anchors) || !gives(ord, out, list)) return null;
    return { patch: { order: storedFrom(recipe, { ...ruleFields(ord), anchors: out, manual: true }) }, count: 1 };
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
    else if (anchorsOf(recipe.order).length) {
        patch.order = { ...recipe.order, anchors: recipe.order.anchors.map((a) => ({ ...a, key: rekey(a.key), ...(Array.isArray(a.after) ? { after: rekey(a.after) } : {}) })) };
    }
    if (Array.isArray(recipe.groupOverrides) && recipe.groupOverrides.some((o) => Array.isArray(o.key))) {
        patch.groupOverrides = recipe.groupOverrides.map((o) => (Array.isArray(o.key) ? { ...o, key: rekey(o.key) } : o));
    }
    if (recipe.visible) patch.visible = rekeyVisible(recipe.visible, rekey);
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

/**
 * A frozen group that is off only through an inner grouping gets its own switch (it stays off on its own), as `visible`. `{}` when none
 * of the groups is such a one.
 */
function frozenSwitch(recipe, ord, groups) {
    const inherited = groups.filter((g) => g.off && !g.offOwn);
    if (!inherited.length) return {};
    const wanted = new Set(switchRows(ord).filter((g) => g.offOwn).map((g) => keyText(g.key)));
    for (const g of inherited) wanted.add(keyText(g.key));
    return visiblePatch(recipe, ord, wanted).patch;
}

/** A group's `groupOverrides` entry made explicit (Freeze): its key and the name and colour it shows now. */
function frozenEntry(group) {
    const base = group.entry ? { ...group.entry } : { name: group.generated };
    const out = { ...base, key: group.key };
    if (!(typeof out.label === 'string' && out.label !== '')) out.label = group.name;
    if (!isColour(out.color) && isColour(group.colour)) out.color = group.colour;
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

/**
 * The order's patch for freshly frozen groups (6): each gets a pinned anchor at the place it has now, so its place is explicit and
 * survives a change of the data. Under Manual the anchors are added to the stored ones; under a rule the order becomes manual
 * with only these (the earlier, inactive anchors are replaced).
 * @returns {{order: ?Object, from: 'rule'|'manual', dropped: number}}
 */
function frozenPlaces(recipe, ord, groups) {
    const list = shownKeys(ord);
    const at = new Map(list.map((k, i) => [keyText(k), i]));
    const frozen = new Set(groups.map((g) => keyText(g.key)));
    const pins = groups.map((g) => anchorAt(list, at.get(keyText(g.key)), { sticky: true, pin: true }));
    const manual = ord.order.mode === 'manual';
    const kept = manual ? ord.order.anchors.filter((a) => !frozen.has(keyText(a.key))) : [];
    const patch = manualPatch(recipe, ord, [...kept, ...pins], list, ruleFields(ord));
    return { order: patch.order, from: manual ? 'manual' : 'rule', dropped: manual ? 0 : (ord.order.anchors || []).length };
}

/**
 * The parts of a group still automatic (order-only-custom-082.md 9): `name`, `colour` (when it shows one) and `position`, in that
 * order. A group is frozen when none is left: its entry holds its key, a name and a color, and it has a pinned anchor that applies
 * or is dormant.
 * @param {Object} group - a row of `ord.all`
 * @param {ReturnType<typeof groupingOrder>} ord
 * @returns {Array<'name'|'colour'|'position'>}
 */
export function unsavedParts(group, ord) {
    const e = group.entry;
    const out = [];
    if (!(e && Array.isArray(e.key) && typeof e.label === 'string' && e.label !== '')) out.push('name');
    if (!(e && isColour(e.color)) && group.colour) out.push('colour');
    const text = keyText(group.key);
    const anchor = (ord.order.anchors || []).find((x) => keyText(x.key) === text);
    // an anchor that applies or waits (is dormant) is a saved place; one under a rule is inactive and saves none
    if (!(anchor && anchor.pin === true && ord.order.mode === 'manual' && group.saved.includes('position'))) out.push('position');
    return out;
}

/**
 * Freeze (2.7.2): save every part of a group that is still automatic: its key, name and colour as explicit values, so it is kept,
 * found by its levels, when the data changes; and its place, as a pinned anchor at the place it has now, whatever the rule
 * (group-order-anchors-082.md 6). What is saved already is kept. Offered for every group but the collected small one, while a part
 * is left.
 */
// export-unused-ok: WP-C's Freeze
export function freezeGroup(recipe, ord, key) {
    const text = keyText(key);
    const group = ord.all.find((g) => keyText(g.key) === text);
    if (!group || group.small || !unsavedParts(group, ord).length) return null;
    const places = frozenPlaces(recipe, ord, [group]);
    const over = overCap(places.order, ord);
    if (over) return refusedAtCap(over);
    return result({ groupOverrides: mergeEntries(recipe, [group], [frozenEntry(group)]), order: places.order, ...frozenSwitch(recipe, ord, [group]) }, 1, { from: places.from, dropped: places.dropped });
}

/**
 * The order of Freeze all (order-only-custom-082.md 9.3): one pinned anchor per row of the list, a chain in list order (the first
 * `after: null`, every other `after` the row above it); no `last`, except the end of the list when it is "Other" or "no value".
 * The anchors of saved records no row has stay, in front.
 */
function frozenOrder(recipe, ord) {
    const list = shownKeys(ord);
    let tail = list.length;
    while (tail > 0 && isTailKey(list[tail - 1])) tail--;
    // only the end of the list is `last`: the rest of the trailing run is `after` the group above it
    const chain = list.map((key, i) => (i >= tail && i === list.length - 1 ? { key, last: true, pin: true } : { key, after: i === 0 ? null : list[i - 1], pin: true }));
    const rows = new Set(ord.all.map((g) => keyText(g.key)));
    const held = (ord.order.anchors || []).filter((a) => !rows.has(keyText(a.key)));
    const manual = ord.order.mode === 'manual';
    const inactive = manual ? 0 : (ord.order.anchors || []).length - held.length;
    const patch = manualPatch(recipe, ord, [...held, ...chain], list, ruleFields(ord));
    return { order: patch.order, from: manual ? 'manual' : 'rule', dropped: inactive };
}

/**
 * Whether Freeze all would store more places than the groups limit lets a grouping keep: one anchor per row of the list, and the
 * anchors of the saved records no row has stay in front. The limit is the one in force (`limit('groups')`, the administrator's).
 * @returns {?{need: number, cap: number}} null when it fits
 */
export function freezeCap(recipe, ord) {
    const rows = new Set(ord.all.filter((g) => !g.small).map((g) => keyText(g.key)));
    const held = (ord.order.anchors || []).filter((a) => !rows.has(keyText(a.key))).length;
    const need = rows.size + held;
    const cap = limit('groups');
    return need > cap ? { need, cap } : null;
}

/**
 * Freeze all (2.7.2, order-only-custom-082.md 9): every row but the collected small group that has a part still automatic, empty
 * rows included, and the whole order as a pinned chain. The group limit counts saved groups: every row that has a record is frozen
 * and, of those that have none, the first `max` in list order. Missing records are left as they are.
 */
// export-unused-ok: WP-C's bulk menu
export function freezeAll(recipe, ord, max = Infinity, { check = true } = {}) {
    // never write more places than a grouping may hold: the normalizer cuts the stored list at the groups limit, and a cut chain would
    // put the groups after the cut under the rule on the next load (the menu says why Freeze all is off instead, `freezeCap`)
    if (check && freezeCap(recipe, ord)) return null;
    const todo = ord.all.filter((g) => !g.small && unsavedParts(g, ord).length);
    let room = Math.max(0, max);
    const groups = todo.filter((g) => {
        if (g.entry || g.saved.includes('position')) return true;
        if (room > 0) { room--; return true; }
        return false;
    });
    if (!groups.length) return null;
    const places = frozenOrder(recipe, ord);
    return result({ groupOverrides: mergeEntries(recipe, groups, groups.map(frozenEntry)), order: places.order, ...frozenSwitch(recipe, ord, groups) }, groups.length, { from: places.from, dropped: places.dropped });
}

/** The rows that have a switch: every row but the collected small group (rows with 0 cells included). */
const switchRows = (ord) => ord.all.filter((g) => !g.small);

/** The patch of `visible` for the wanted set of off rows, with what the click should say (`flipped`, `lost`). */
function visiblePatch(recipe, ord, offTexts) {
    const { visible, flipped, lost } = visibleFor(recipe.visible || null, switchRows(ord).map((g) => g.key), offTexts);
    return { patch: { visible: visible || undefined }, flipped, lost };
}

/**
 * Turn a group off or on (group-states-082.md 2, panels-groups-083.md 3): the group joins or leaves the shorter of the two lists in
 * `recipe.visible`, and no entry is made or touched, so being off never makes a group custom. Nothing is asked of the server and
 * nothing is in the hash. The collected small group has no switch (Settings, Small groups is its control), and a group that
 * is off only through an inner grouping is turned on there.
 * @param {Object} recipe
 * @param {ReturnType<typeof groupingOrder>} ord
 * @param {string[]} key
 * @param {boolean} off
 * @returns {?{patch: Object, count: 1, flipped: ?('only'|'except'), lost: number}} null when there is nothing to do; `flipped`: the list
 *   that is stored changed its mode (a new group now starts off or on); `lost`: named keys that are no row, dropped to fit the limit
 */
// export-unused-ok: the group list's row menu
export function setGroupOff(recipe, ord, key, off) {
    const text = keyText(key);
    const group = ord.all.find((g) => keyText(g.key) === text);
    if (!group || group.small) return null;
    if (off === !!group.offOwn) return null;
    const wanted = new Set(switchRows(ord).filter((g) => g.offOwn).map((g) => keyText(g.key)));
    if (off) wanted.add(text); else wanted.delete(text);
    const out = visiblePatch(recipe, ord, wanted);
    return { patch: out.patch, count: 1, flipped: out.flipped, lost: out.lost };
}

/**
 * Show only this group: every row with a switch but `key` is off. Null when that is the state already, for the collected group, or
 * when `key` is no row.
 */
// export-unused-ok: V2's Alt+click, Shift+E and the row menu
export function showOnly(recipe, ord, key) {
    const text = keyText(key);
    const group = ord.all.find((g) => keyText(g.key) === text);
    if (!group || group.small) return null;
    const rows = switchRows(ord);
    const wanted = new Set(rows.filter((g) => keyText(g.key) !== text).map((g) => keyText(g.key)));
    const same = rows.every((g) => !!g.offOwn === wanted.has(keyText(g.key)));
    if (same) return null;
    const out = visiblePatch(recipe, ord, wanted);
    return { patch: out.patch, count: 1, flipped: out.flipped, lost: out.lost };
}

/**
 * Turn all groups on: `visible` out, whatever its mode. `count` is the rows that are off by it plus, under `except`, the named keys that
 * are no row. Null when none is stored. What an inner grouping turned off stays off.
 */
// export-unused-ok: the All groups menu
export function turnAllOn(recipe, ord) {
    const vis = recipe.visible;
    if (!vis) return null;
    const own = switchRows(ord).filter((g) => g.offOwn).length;
    const named = vis.mode === 'except' ? vis.keys.length - switchRows(ord).filter((g) => vis.keys.some((k) => keyText(k) === keyText(g.key))).length : 0;
    return { patch: { visible: undefined }, count: Math.max(1, own + named) };
}

/**
 * The entries that hold nothing: no name, no color, on a group that exists without them (a 0.8.2 entry that only kept a switch). They
 * are inert: no mark, no Reset. The ids are `entryId`s.
 */
// export-unused-ok: the Cell Grouping panel drops them on its next write
export function inertEntryIds(ord) {
    return new Set(ord.all.filter((g) => g.inert).map((g) => entryId(g.entry)));
}

/** The recipe without its inert entries (`inertEntryIds`), the same object when there is none. */
// export-unused-ok: the Cell Grouping panel drops them on its next write
export function withoutInertEntries(recipe, ord) {
    const list = Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides : [];
    if (!list.length || !ord) return recipe;
    const ids = inertEntryIds(ord);
    const kept = list.filter((o) => !(ids.has(entryId(o)) && !(typeof o.label === 'string' && o.label !== '') && !isColour(o.color)));
    if (kept.length === list.length) return recipe;
    const out = { ...recipe };
    if (kept.length) out.groupOverrides = kept; else delete out.groupOverrides;
    return out;
}

/** Entries of `groupOverrides` without the ones whose `entryId` is in `gone`, as a patch field (ids are unique in a normalised list). */
function withoutEntries(recipe, gone) {
    const list = Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides : [];
    return listOrUndefined(list.filter((o) => !gone.has(entryId(o))));
}

/**
 * The order patch for groups going back to their natural place (2, Reset and Drop): their anchors out, and every applying anchor
 * glued to one of them rewritten to sit after its predecessor in the list without them, so no other row moves. `{}` when
 * none of them has an anchor. Under a rule only their (inactive) anchors go.
 */
function orderWithout(recipe, ord, gone, missing = new Set()) {
    const anchors = ord.order.anchors || [];
    const mine = anchors.filter((a) => gone.has(keyText(a.key)) || missing.has(keyText(a.key)));
    if (!mine.length) return {};
    const laid = ord.resolution;
    const list = shownKeys(ord).filter((k) => !gone.has(keyText(k)));
    const at = new Map(list.map((k, i) => [keyText(k), i]));
    const rows = new Map(shownKeys(ord).map((k) => [keyText(k), k]));
    const appliedGone = new Set(mine.map((a) => keyText(a.key)).filter((t) => laid && laid.applying.has(t) && gone.has(t)));
    const next = [];
    for (const a of anchors) {
        const t = keyText(a.key);
        if (gone.has(t) || missing.has(t)) continue;
        const target = laid && laid.applying.has(t) ? laid.target.get(t) : null;
        // placed through the anchor of a missing record (the chain of group-order-anchors 1.2 step 1): it is rewritten to the target
        // it resolved to, keeping its pin, so its row stays where it is
        const through = target && Array.isArray(a.after) && missing.has(keyText(a.after));
        if (through && !(target.after !== undefined && gone.has(target.after))) {
            const out = { key: a.key };
            if (target.last) out.last = true; else out.after = target.first ? null : (rows.get(target.after) || null);
            if (a.pin === true) out.pin = true;
            next.push(out);
            continue;
        }
        next.push((target && target.after !== undefined && appliedGone.has(target.after) || through) && at.has(t) ? anchorAt(list, at.get(t), { pin: a.pin === true }) : a);
    }
    // the check every order edit has: the list must not change (the rows that stay keep their sequence)
    if (laid && missing.size && next.length) {
        const want = list.map(keyText).join('\n');
        if (resolveAnchors(listBase(ord), next).sequence.map(keyText).filter((t) => at.has(t)).join('\n') !== want) {
            ANCHOR_DEBUG.fallbacks++;
            const fixed = next.map((a) => (at.has(keyText(a.key)) && laid.target.has(keyText(a.key)) ? anchorAt(list, at.get(keyText(a.key)), { pin: a.pin === true }) : a));
            next.splice(0, next.length, ...fixed);
        }
    }
    const manual = ord.order.mode === 'manual' && next.length > 0;
    return { order: storedFrom(recipe, { ...ruleFields(ord), anchors: next, manual }) };
}

/**
 * Drop (an empty group) or Reset (a group with cells), one operation (2.6, 2.7.2): remove what is saved for the group,
 * its entry, its anchor and, for one factor, its level's rename and colour. Back to derived, at its natural place.
 */
// export-unused-ok: WP-C's row actions
export function dropGroup(recipe, ord, key) {
    const text = keyText(key);
    const group = ord.all.find((g) => keyText(g.key) === text);
    if (!group || !group.saved.length && !(group.entry)) return null;
    const entries = new Set((recipe.groupOverrides || []).filter((o) => (group.entry && entryId(o) === entryId(group.entry)) || (Array.isArray(o.key) && keyText(o.key) === text)).map(entryId));
    const patch = { ...orderWithout(recipe, ord, new Set([text])) };
    if (entries.size) patch.groupOverrides = withoutEntries(recipe, entries);
    if (recipe.partitionings.length === 1 && (group.saved.includes('level-name') || group.saved.includes('level-colour'))) {
        patch.partitionings = withFactor(recipe, 0, (p) => withoutLevelSettings(p, new Set([key[0]])));
    }
    return Object.keys(patch).length ? { patch, count: 1 } : null;
}

/**
 * Drop what is saved for groups that are no row of the list (order-only-custom-082.md 4.3): for each record its entry and its anchor
 * go together, one patch. An applying anchor placed through a dropped anchor is rewritten to the target it resolved to, so no row moves.
 * @param {Object} recipe
 * @param {ReturnType<typeof groupingOrder>} ord
 * @param {?Set<string>} [ids] - the record ids to drop (`ord.missing[].id`); null: all of them
 * @returns {?{patch: Object, count: number}} null when there is none
 */
// export-unused-ok: the "Not in these groups" list's Drop
export function dropMissing(recipe, ord, ids = null) {
    const records = (ord.missing || []).filter((r) => !ids || ids.has(r.id));
    if (!records.length) return null;
    const entries = new Set(records.map((r) => r.entry).filter(Boolean).map(entryId));
    const patch = { ...orderWithout(recipe, ord, new Set(), new Set(records.filter((r) => r.anchor).map((r) => keyText(r.key)))) };
    if (entries.size) patch.groupOverrides = withoutEntries(recipe, entries);
    return { patch, count: records.length };
}

/**
 * How many groups something is saved for, by key: an entry and an anchor of one key are one, an order-only key is one, a keyless entry
 * is one (the group limit counts these, not the entries).
 */
// export-unused-ok: the bulk menu's freeze room
export function savedGroupCount(recipe) {
    const keys = new Set();
    for (const o of Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides : []) keys.add(entryId(o));
    const order = recipe.order;
    if (isObject(order) && Array.isArray(order.anchors) && !Array.isArray(order.keys)) for (const a of order.anchors) keys.add(`k${keyText(a.key)}`);
    return keys.size;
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
    // the records no row has (an entry, an anchor, or both) go with the empty groups: one count of saved records, not of entries
    const missingRecs = ord.missing || [];
    const settings = missingRecs.length;
    const texts = new Set(empty.map((g) => keyText(g.key)));
    const patch = { ...orderWithout(recipe, ord, texts, new Set(missingRecs.filter((r) => r.anchor).map((r) => keyText(r.key)))) };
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
    const count = entries + (reset ? reset.count : 0) + levelNames + levelColours + (recipe.visible ? 1 : 0);
    if (!count) return null;
    // every group automatic again: every group on too (which groups are shown is saved with them)
    const patch = { groupOverrides: undefined, visible: undefined, ...(reset ? reset.patch : {}) };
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
        resetAll: resetAll(recipe), dropEmpty: dropEmptyGroups(recipe, ord), freezeAll: freezeAll(recipe, ord, Infinity, { check: false }), turnAllOn: turnAllOn(recipe, ord) };
}

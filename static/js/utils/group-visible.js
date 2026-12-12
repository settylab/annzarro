/**
 * Which groups of a grouping are shown: the stored form of the eye (panels-groups-083.md 3).
 *
 * `recipe.visible` replaces the per-group `off: true` of an entry (0.8.2). One list, the shorter of the two ways to say it:
 *
 *   absent                         every group is on
 *   { mode: 'except', keys: [k] }  the named groups are off; every other group is on, a new one too
 *   { mode: 'only',   keys: [k] }  the named groups are on; every other group is off, a new one too
 *
 * `k` is a group key (a list of level ids), compared by `keyText`. `{mode: 'except', keys: []}` is the same as absent and is never
 * stored; `{mode: 'only', keys: []}` is valid (every group is off). The collected small group is never named: Settings, Small groups
 * is its control. Only a click writes the field (`visibleFor`), so the mode changes only inside the click's own patch, and a read
 * never rewrites it. It is a display field: not in the hash, never sent.
 */
import { keyText, validKey, isSmallKey } from './order-schema.js';
import { limit } from './limits.js';

export const MODES = Object.freeze(['except', 'only']);
const KNOWN = Object.freeze(['mode', 'keys']);
const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);

/**
 * `visible` in its stored form, or null when nothing is stored (every group on). A bad key is dropped and reported
 * (`bad_visible`), an unknown mode drops the field (every group on), more keys than `limit('groups')` are cut, one entry per key
 * (the first wins), unknown fields are kept.
 * @param {*} raw
 * @param {(field: string, reason: string) => void} bad
 * @returns {?{mode: 'except'|'only', keys: string[][]}}
 */
export function normalizeVisible(raw, bad) {
    if (!isObject(raw) || !MODES.includes(raw.mode)) {
        bad('visible', 'bad_visible');
        return null;
    }
    const seen = new Set();
    const keys = [];
    for (const item of Array.isArray(raw.keys) ? raw.keys : []) {
        const key = validKey(item);
        if (!key || isSmallKey(key)) { bad('visible.keys', 'bad_visible'); continue; }
        const text = keyText(key);
        if (!seen.has(text)) { seen.add(text); keys.push(key); }
    }
    if (!Array.isArray(raw.keys)) bad('visible.keys', 'bad_visible');
    const cap = limit('groups');
    if (keys.length > cap) {
        bad('visible.keys', 'bad_visible');
        keys.length = cap;
    }
    if (raw.mode === 'except' && !keys.length) return null;
    const out = { mode: raw.mode, keys };
    for (const k of Object.keys(raw)) if (!KNOWN.includes(k)) out[k] = raw[k];
    return out;
}

/**
 * Old links: the groups an entry of 0.8.2 turned off (`off: true` with a key) join `visible`. None stored: an `except` list of those.
 * An `except` list: the union. An `only` list (a hand-made link): those keys are taken out of it, since the entry said off.
 * @param {?Object} visible - from `normalizeVisible`
 * @param {string[][]} offKeys
 * @returns {?Object}
 */
export function withMigratedOff(visible, offKeys) {
    if (!offKeys.length) return visible;
    const texts = new Set(offKeys.map(keyText));
    const cap = limit('groups');
    if (!visible) {
        const keys = [];
        const seen = new Set();
        for (const k of offKeys) if (!seen.has(keyText(k))) { seen.add(keyText(k)); keys.push(k); }
        return { mode: 'except', keys: keys.slice(0, cap) };
    }
    if (visible.mode === 'only') return { ...visible, keys: visible.keys.filter((k) => !texts.has(keyText(k))) };
    const have = new Set(visible.keys.map(keyText));
    const keys = [...visible.keys];
    for (const k of offKeys) if (!have.has(keyText(k))) { have.add(keyText(k)); keys.push(k); }
    return { ...visible, keys: keys.slice(0, cap) };
}

/** `(key) => boolean`: the group is off by this field (the collected small group never is). */
export function ownOffOf(visible) {
    if (!visible) return () => false;
    const named = new Set(visible.keys.map(keyText));
    if (visible.mode === 'only') return (key) => !isSmallKey(key) && !named.has(keyText(key));
    return (key) => !isSmallKey(key) && named.has(keyText(key));
}

/**
 * The field a click writes. `rows` are the keys of the rows that have a switch (every row but the collected group, rows with 0 cells
 * included); `offTexts` is the wanted set of off rows (key texts). The mode stays unless the other list is strictly shorter, a tie
 * keeps it, and none stored starts as `except`. Named keys that are no row stay while the mode stays and go at a change (a key that
 * is no row is off under `except` and not named, so off, under `only`, so nothing is lost). Past `limit('groups')` the oldest of those
 * go, and `lost` counts them.
 * @param {?Object} prev - the stored field
 * @param {string[][]} rows
 * @param {Set<string>} offTexts
 * @returns {{visible: ?Object, flipped: ?('only'|'except'), lost: number}} `visible` null: nothing is to be stored
 */
export function visibleFor(prev, rows, offTexts) {
    const rowTexts = new Set(rows.map(keyText));
    const off = rows.filter((k) => offTexts.has(keyText(k)));
    const on = rows.filter((k) => !offTexts.has(keyText(k)));
    const was = prev ? prev.mode : 'except';
    let mode = was;
    if (was === 'except' && on.length < off.length) mode = 'only';
    else if (was === 'only' && off.length < on.length) mode = 'except';
    const stale = prev && mode === was ? prev.keys.filter((k) => !rowTexts.has(keyText(k))) : [];
    let keys = [...stale, ...(mode === 'except' ? off : on)];
    let lost = 0;
    const cap = limit('groups');
    if (keys.length > cap) {
        const cut = Math.min(stale.length, keys.length - cap);
        lost = cut;
        keys = keys.slice(cut);
        if (keys.length > cap) keys.length = cap;
    }
    const flipped = mode !== was ? mode : null;
    if (mode === 'except' && !keys.length) return { visible: null, flipped, lost };
    return { visible: { ...(prev && mode === was ? prev : {}), mode, keys }, flipped, lost };
}

/** `visible` with every key rewritten by `rekey` (a factor became a grouping of its own); null when nothing is stored. */
export function rekeyVisible(visible, rekey) {
    return visible ? { ...visible, keys: visible.keys.map(rekey) } : null;
}

const sourcesOf = (recipe) => (Array.isArray(recipe && recipe.partitionings) ? recipe.partitionings : []).map((p) => JSON.stringify(p && p.source));

/**
 * The recipe of an edit that changes the factors. Under `only`, a change of the factors (their number, a factor's source, or their
 * order) leaves no key that matches a group of the new list, and every group would be off: the selection is cleared (every group on
 * again) in the same step. An `except` list is kept: its keys match nothing and are harmless, as stale entries are. A tick of a level
 * is no change of the factors.
 * @param {Object} before - the recipe now
 * @param {Object} next - the recipe the edit makes
 * @returns {{recipe: Object, cleared: boolean}}
 */
export function visibleWithoutFactors(before, next) {
    if (!next.visible || next.visible.mode !== 'only') return { recipe: next, cleared: false };
    const a = sourcesOf(before);
    const b = sourcesOf(next);
    if (a.length === b.length && a.every((x, i) => x === b[i])) return { recipe: next, cleared: false };
    const out = { ...next };
    delete out.visible;
    return { recipe: out, cleared: true };
}

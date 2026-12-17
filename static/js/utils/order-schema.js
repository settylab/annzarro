/**
 * The stored form of a group order (category-order-082.md 2.1, 4.1): what `recipe.order` and a factor's
 * `partitioning.order` may hold, and the group-override fields `key` and `keep`. Split from utils/grouping-order.js so
 * the recipe's normaliser (utils/cell-grouping.js) can use it without a cycle; grouping-order.js re-exports it.
 *
 *   recipe.order         {by?: 'size'|'name', reverse?: true,   the rule (none: the default order)
 *                         mode?: 'manual',                       the anchors apply (absent: the rule alone, anchors inactive)
 *                         anchors?: [{key, after: key|null, pin?}   right after that group, or first (`after: null`)
 *                                   |{key, last: true, pin?}]}      last
 *                        group-order-anchors-082.md 1.1. Only a moved or frozen group has an anchor; every other group follows the rule.
 *                        {keys: [[levelId, ...], ...]}   LEGACY (test builds): a full list, read and converted in memory, never written
 *   partitioning.order   {by: 'size'|'name', reverse?} or {reverse: true}: rules only; none on a binned factor
 *
 * An anchor is stored once per group key (a second for the same key replaces the first and takes the last place). `mode`
 * without an anchor is dropped. With `keys` a `by`, `reverse`, `mode` or `anchors` beside it is dropped (a legacy list is
 * the whole order). A `by` this build does not know is kept as stored and read as the default order, so a later rule does
 * not break an older build. Unknown fields are kept. The order is a display field: it is no part of the hash and never
 * goes to the server.
 *
 * Pure, so Node tests cover it.
 */
import { RESERVED, canonKey } from './level-id.js';
import { limit } from './limits.js';

const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
export const KNOWN_RULES = Object.freeze(['size', 'name']);
const ORDER_FIELDS = ['keys', 'by', 'reverse', 'mode', 'anchors'];

// A key is made once and never changed (every writer spreads or maps a new one), and the order code asks its text millions of
// times in a sweep and 2,000 times per read at the groups limit: the text is kept with the array.
const keyTexts = new WeakMap();

/** The canonical text of a group key, what two keys are compared by. */
export const keyText = (key) => {
    if (!Array.isArray(key)) return canonKey(key);
    let text = keyTexts.get(key);
    if (text === undefined) { text = canonKey(key); keyTexts.set(key, text); }
    return text;
};

/** Whether `key` is the collected small group's, which has no place of its own. */
export const isSmallKey = (key) => Array.isArray(key) && key.length === 1 && key[0] === RESERVED.small;

const unknownFields = (raw, into) => {
    for (const k of Object.keys(raw)) if (!ORDER_FIELDS.includes(k)) into[k] = raw[k];
    return into;
};

/** A group key as stored: a non-empty list of non-empty strings; null otherwise. */
export function validKey(raw) {
    return Array.isArray(raw) && raw.length > 0 && raw.every((id) => typeof id === 'string' && id !== '') ? [...raw] : null;
}

/** One anchor as stored: `{key, after: key|null, pin?}` or `{key, last: true, pin?}`; null when it is not one. */
function normalizeAnchor(raw) {
    if (!isObject(raw)) return null;
    const key = validKey(raw.key);
    if (!key || isSmallKey(key)) return null;
    const out = { key };
    if (raw.last !== undefined) {
        if (raw.last !== true || raw.after !== undefined) return null;
        out.last = true;
    } else if (raw.after === null) {
        out.after = null;
    } else {
        const after = validKey(raw.after);
        if (!after || isSmallKey(after) || keyText(after) === keyText(key)) return null;
        out.after = after;
    }
    if (raw.pin !== undefined) {
        if (raw.pin === true) out.pin = true;
        else if (raw.pin !== false) return null;
    }
    return out;
}

/** The anchors of an order: a bad one is dropped and reported; one per key, the last wins and takes the last place; capped at the group limit. */
function normalizeAnchors(raw, bad, field) {
    if (!Array.isArray(raw)) {
        bad(field, 'bad_order');
        return [];
    }
    const byKey = new Map();
    for (const item of raw) {
        const anchor = normalizeAnchor(item);
        if (!anchor) {
            bad(field, 'bad_order');
            continue;
        }
        const text = keyText(anchor.key);
        byKey.delete(text);
        byKey.set(text, anchor);
    }
    const list = [...byKey.values()];
    const cap = limit('groups');
    if (list.length > cap) {
        bad(field, 'bad_order');
        list.length = cap;
    }
    return list;
}

/** The anchors an order holds (applying or not); `[]` for none. */
export function anchorsOf(order) {
    return isObject(order) && !Array.isArray(order.keys) && Array.isArray(order.anchors) ? order.anchors : [];
}

/** Whether the order applies its anchors (Manual): `mode: 'manual'` over at least one anchor. */
export function isManual(order) {
    return isObject(order) && order.mode === 'manual' && anchorsOf(order).length > 0;
}

/**
 * An order in its stored form.
 * @param {*} raw
 * @param {(field: string, reason: string) => void} bad - called once per invalid part, with reason 'bad_order'
 * @param {{factor?: boolean}} [opts] - `factor`: a factor's rule (no `keys`)
 * @returns {Object|null} null when the order is the default
 */
export function normalizeOrder(raw, bad, opts = {}) {
    const field = opts.factor ? 'partitioning.order' : 'order';
    if (!isObject(raw)) {
        bad(field, 'bad_order');
        return null;
    }
    const out = {};
    if (raw.keys !== undefined) {
        if (opts.factor) {
            bad(`${field}.keys`, 'bad_order');
        } else if (!Array.isArray(raw.keys)) {
            bad(`${field}.keys`, 'bad_order');
        } else {
            const seen = new Set();
            const keys = [];
            for (const item of raw.keys) {
                const key = validKey(item);
                if (!key || isSmallKey(key)) {
                    bad(`${field}.keys`, 'bad_order');
                    continue;
                }
                const text = keyText(key);
                if (seen.has(text)) continue;
                seen.add(text);
                keys.push(key);
            }
            const cap = limit('groups');
            if (keys.length > cap) {
                bad(`${field}.keys`, 'bad_order');
                keys.length = cap;
            }
            if (keys.length) out.keys = keys;
        }
    }
    if (out.keys) {
        if (raw.by !== undefined || raw.reverse !== undefined || raw.mode !== undefined || raw.anchors !== undefined) bad(field, 'bad_order');
    } else {
        if (raw.by !== undefined) {
            if (typeof raw.by === 'string' && raw.by !== '') out.by = raw.by;
            else bad(`${field}.by`, 'bad_order');
        }
        if (raw.reverse !== undefined) {
            if (raw.reverse === true) out.reverse = true;
            else if (raw.reverse !== false) bad(`${field}.reverse`, 'bad_order');
        }
        if (raw.anchors !== undefined || raw.mode !== undefined) {
            if (opts.factor) {
                bad(`${field}.${raw.anchors !== undefined ? 'anchors' : 'mode'}`, 'bad_order');
            } else {
                const anchors = raw.anchors !== undefined ? normalizeAnchors(raw.anchors, bad, `${field}.anchors`) : [];
                if (anchors.length) out.anchors = anchors;
                if (raw.mode !== undefined && raw.mode !== 'manual') bad(`${field}.mode`, 'bad_order');
                else if (raw.mode === 'manual' && anchors.length) out.mode = 'manual';
            }
        }
    }
    unknownFields(raw, out);
    return Object.keys(out).length ? out : null;
}

/** A factor's order rule: `normalizeOrder` for a factor, and none at all on a binned one (its bins are ascending). */
export function normalizeFactorOrder(raw, bad, binned) {
    const out = normalizeOrder(raw, bad, { factor: true });
    if (out && binned) {
        bad('partitioning.order', 'bad_order');
        return null;
    }
    return out;
}

/** The rule an order stands for: `{rule: 'size'|'name'|null, reverse, known}`; a `by` this build does not know reads as none. */
export function ruleOf(order) {
    if (!isObject(order) || Array.isArray(order.keys)) return { rule: null, reverse: false, known: true };
    const known = order.by === undefined || KNOWN_RULES.includes(order.by);
    return { rule: known && order.by ? order.by : null, reverse: known && order.reverse === true, known };
}

/**
 * A group override entry as stored (decision 38 and 0.8.2): `{name, label?, color?, key?, off?}`. `key` is the key of the group
 * it was set on: an entry that has one belongs to the group of that key. `off: true` turns the group off (display only; absent
 * when on). `keep` (0.8.2 builds before the two origins:
 * kept on purpose) is read and ignored, never written: the entry's key does what it did.
 * @returns {{key?: string[], off?: true}} the fields that are valid; a bad `key` or `off` is reported through `bad`
 */
export function overrideKeyFields(entry, bad) {
    const out = {};
    if (entry.key !== undefined) {
        const key = validKey(entry.key);
        if (key && !isSmallKey(key)) out.key = key;
        else bad('groupOverrides.key', 'bad_group_overrides');
    }
    if (entry.off !== undefined) {
        if (entry.off === true) out.off = true;
        else if (entry.off !== false) bad('groupOverrides.off', 'bad_group_overrides');
    }
    return out;
}

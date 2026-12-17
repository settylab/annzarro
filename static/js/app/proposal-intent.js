/**
 * History steps at a proposal's entry keep the filter intent whole (M3 contract 7.3, Q19). A step that lands on a view with a filter of its
 * own writes it as the intent's (main.js `_applyViewNow`, `intentAfterView`): that stays for every entry of the user's own. For the entry a
 * proposal wrote the page remembers `{before, after}`, the intent's `where` and `balance` before the proposal and as Keep or Accept left them
 * (page memory, the last 10, chosen). `size` is never compared and never written.
 */
const LIMIT = 10;

/** The part of an intent this rule reads and writes. */
export const filterPart = (intent) => ({ ...(intent && intent.where ? { where: intent.where } : {}), ...(intent && intent.balance ? { balance: intent.balance } : {}) });

const canon = (v) => JSON.stringify(v, (_, x) => (x && typeof x === 'object' && !Array.isArray(x)
    ? Object.fromEntries(Object.keys(x).sort().map((k) => [k, x[k]])) : x));
const same = (a, b) => canon(filterPart(a)) === canon(filterPart(b));

/**
 * The filter to write after a history step has landed, or null to leave what the step did.
 * @param {{from: number, to: number, entries: Array<{at: number, before: Object, after: Object}>, snapshot: Object, mainWrote: boolean}} step
 *   `snapshot`: the stored intent before the step was applied; `mainWrote`: the step wrote the landed view's filter
 * @returns {?{where?: Object[], balance?: string}}
 */
export function intentAfterStep({ from, to, entries, snapshot, mainWrote }) {
    let write = null;
    // 1. crossed downward: undo the proposals gone below, highest first, while the filter is still theirs
    let value = snapshot;
    for (const e of entries.filter((x) => from >= x.at && to < x.at).sort((a, b) => b.at - a.at)) {
        if (!same(value, e.after)) break;
        value = e.before;
        write = filterPart(value);
    }
    // 2. landed on a proposal's entry: main's write of the pruned spec gives way to what the entry had
    const landed = entries.find((x) => x.at === to);
    if (landed && mainWrote) write = filterPart(landed.after);
    return write;
}

/** The remembered entries, by history position. */
export function createIntentEntries() {
    const entries = new Map();
    return {
        record(at, before, after = before) {
            entries.delete(at);
            entries.set(at, { at, before: filterPart(before), after: filterPart(after) });
            while (entries.size > LIMIT) entries.delete(entries.keys().next().value);
        },
        get: (at) => entries.get(at) || null,
        /** A new entry was pushed at `position`: whatever stood there and above is gone. */
        pushed(position) {
            for (const k of [...entries.keys()]) if (k >= position) entries.delete(k);
        },
        list: () => [...entries.values()],
    };
}

/**
 * Undo of an accepted proposal restores the filter intent (M3 contract 7.3). For each history entry a proposal wrote the page remembers
 * `{before, after}`: the intent it replaced and the one it wrote (page memory, the last 10, chosen). A step is judged by the intent as it was
 * BEFORE the step was applied, because applying a view with a filter of its own writes the intent (main.js `_applyViewNow`); the result is
 * written after the step has landed, so ordinary steps behave as they always did.
 */
const LIMIT = 10;

const same = (a, b) => canon(a) === canon(b);
const canon = (v) => JSON.stringify(v, (_, x) => (x && typeof x === 'object' && !Array.isArray(x)
    ? Object.fromEntries(Object.keys(x).sort().map((k) => [k, x[k]])) : x));

export function createIntentLog() {
    const records = new Map();      // history position of the proposal's entry -> {before, after}
    return {
        /** The entry at `position` replaced the intent `before` by `after` (a preview: both the same). */
        record(position, before, after) {
            records.delete(position);
            records.set(position, { before, after });
            while (records.size > LIMIT) records.delete(records.keys().next().value);
        },
        /** A new entry was pushed at `position`: whatever stood there and above is gone. */
        pushed(position) {
            for (const k of [...records.keys()]) if (k >= position) records.delete(k);
        },
        /**
         * The intent to write after a step from position `from` to `to`, or undefined to leave what the step did.
         * @param {*} snapshot - the intent before the step was applied
         */
        after(from, to, snapshot) {
            const low = Math.min(from, to);
            const high = Math.max(from, to);
            // crossed: the step goes over the entry's own transition (from before it to at or after it, or back)
            const crossed = [...records.keys()].filter((k) => low < k && k <= high).sort((a, b) => (to > from ? a - b : b - a));
            let value = snapshot;
            let moved = false;
            for (const k of crossed) {
                const { before, after } = records.get(k);
                const [was, will] = to > from ? [before, after] : [after, before];
                if (same(value, was)) { value = will; moved = true; }
            }
            if (moved) return value;
            if (crossed.length) return undefined;       // the user has changed it since: not ours to write
            // landing on, or leaving upwards, an entry without crossing it: the step's apply must not rewrite what the proposal wrote
            const touched = [from, to].some((k) => records.has(k) && same(records.get(k).after, snapshot));
            return touched ? snapshot : undefined;
        },
    };
}

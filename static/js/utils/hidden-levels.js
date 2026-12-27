/**
 * The levels a plot leaves out, stored on a row's setting as `hiddenLevels` (grouping-top-level-082.md 3.2, 4.5): the ids of the
 * unticked levels of a categorical Color row (a group's key, a column level's name). Absent or empty: nothing is hidden, so a link
 * that has none draws as before. It is a HIDDEN list, not a kept one, on purpose: a level that appears later (a new group, a
 * grouping edited) shows by default.
 *
 * The legend and the Choose groups / Choose levels list are two views of this one list; both write it through these functions.
 * An id that is not among the entries now (a group merged away) is kept as it is: it does nothing, and it hides the group if it
 * comes back, as the plot's choice outlives the grouping's.
 *
 * Pure, so Node tests cover it.
 */

/** @returns {string[]} the ids the setting hides (a copy; none when it hides nothing) */
export function hiddenOf(setting) {
    return setting && Array.isArray(setting.hiddenLevels) ? setting.hiddenLevels.filter((id) => typeof id === 'string') : [];
}

/** The list after `id` is toggled: hidden becomes shown and the reverse. */
export function toggledLevel(list, id) {
    return list.includes(id) ? list.filter((h) => h !== id) : [...list, id];
}

/**
 * The list after a double click on `id`: when it is the only entry shown, all entries are shown again; else only it is shown.
 * @param {string[]} list - the ids hidden now
 * @param {string[]} entries - the ids of every entry of the legend
 * @param {string} id
 */
export function isolatedLevel(list, entries, id) {
    const others = entries.filter((e) => e !== id);
    const alone = !list.includes(id) && others.every((e) => list.includes(e));
    // what is hidden and not an entry (an inert id) stays
    const inert = list.filter((h) => !entries.includes(h));
    return alone ? inert : [...inert, ...others];
}

/** The legend's line of the cells without a value of a column, and its id. */
export const NO_VALUE = 'NA';

/**
 * That line beside the column's groups `names`: its `label`, which is its id too, and `both`, null unless a group's name reads the
 * same. Then `both` is the id of the group named 'NA' (`c:` marks a name of the data) and the line's; each is no name of the column,
 * so every other group keeps its name for its id.
 * @param {string[]} names
 * @returns {{label: string, both: ?[string, string]}}
 */
export function noValueLine(names) {
    const taken = new Set(names.map(String));
    if (![...taken].some((name) => name.trim() === NO_VALUE)) return { label: NO_VALUE, both: null };
    const free = (id, next) => { let out = id; for (let n = 2; taken.has(out); n++) out = next(n); return out; };
    const label = free('NA (no value)', (n) => `NA (no value ${n})`);
    return { label, both: [free(`c:${NO_VALUE}`, (n) => 'c:'.repeat(n) + NO_VALUE), label] };
}

/** Note `both` (noValueLine) on the traces of the two, for `ownIds`. Edits `traces` in place. */
export function noteBoth(traces, both) {
    if (both) for (const t of traces) if (both.includes(t.legendgroup)) t.azBoth = both;
    return traces;
}

/**
 * The hidden `list` in the ids of the entries drawn. 'NA' was the id of both, a group of that name and the cells without a value: a
 * list that has it hides both, as it did when it was stored.
 * @param {string[]} list
 * @param {Array<Object>} traces
 */
export function ownIds(list, traces) {
    const noted = list.includes(NO_VALUE) && (traces || []).find((t) => t && t.azBoth);
    return noted ? [...new Set(list.flatMap((id) => (id === NO_VALUE ? noted.azBoth : [id])))] : list;
}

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

/** The list after `ids` are ticked (shown) or unticked (hidden). */
export function setLevels(list, ids, shown) {
    return shown ? list.filter((h) => !ids.includes(h)) : [...list, ...ids.filter((id) => !list.includes(id))];
}

/**
 * The cells an axis row leaves out because their level is unticked (Choose groups / Choose levels): a mask of the series' cells,
 * 1 = not drawn, null when none (the series' own `hide` mask, a grouping's off groups, is not this one).
 * @param {{type: string, values: Array, categories: ?string[], ids?: ?string[]}} series - a categorical series as a plot holds it
 * @param {string[]} list - the hidden ids
 * @returns {?Uint8Array}
 */
// export-unused-ok: the Node test reads the mask
export function hideMaskOf(series, list) {
    if (!list.length || !series || series.type !== 'categorical' || !Array.isArray(series.values) || !Array.isArray(series.categories)) return null;
    const idOf = new Map(series.categories.map((name, i) => [String(name), Array.isArray(series.ids) && series.ids.length === series.categories.length ? series.ids[i] : String(name)]));
    const hidden = new Set(list);
    const out = new Uint8Array(series.values.length);
    let any = false;
    for (let i = 0; i < series.values.length; i++) {
        const v = series.values[i];
        if (v === null || v === undefined) continue;
        const id = idOf.get(String(v));
        if (id !== undefined && hidden.has(id)) { out[i] = 1; any = true; }
    }
    return any ? out : null;
}

/**
 * A categorical axis series with the cells of its unticked levels in a mask of their own, `hideLevels` (a new series; the loaded one
 * is not changed). It is apart from `hide`, the cells of the groups turned off in the grouping, so the plot can say which is which.
 * `hideLevelsInfo` says how many levels are unticked and in what.
 */
export function withHiddenLevels(series, setting) {
    const list = hiddenOf(setting);
    const mask = hideMaskOf(series, list);
    if (!mask) return series;
    const idsNow = new Set(Array.isArray(series.ids) ? series.ids : (series.categories || []).map(String));
    return { ...series, hideLevels: mask, hideLevelsInfo: { levels: list.filter((id) => idsNow.has(id)).length, title: (setting && (setting.label || setting.key)) || '' } };
}

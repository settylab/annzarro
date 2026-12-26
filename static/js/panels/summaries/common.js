/** Helpers the summarizers share: names for sources, counts, and "differs from the default". Pure; no page, no data. */

export const isObject = (v) => !!v && typeof v === 'object' && !Array.isArray(v);

/** "1 gene", "3 genes". */
export function count(n, one, many = `${one}s`) {
    return `${n} ${n === 1 ? one : many}`;
}

/** The first `max` items joined, then "+N": "a, b, c, +2". */
export function listText(items, max = 3) {
    const shown = items.slice(0, max).join(', ');
    return items.length > max ? `${shown}, +${items.length - max}` : shown;
}

/**
 * The name of a source setting ({type, key, column, label?}) the way the panel's selects show it: its own label when it
 * has one, a panel's title for a source that is a panel, else the key (and the column of a table's column).
 */
export function sourceName(setting, ctx = {}) {
    if (!isObject(setting) || !setting.type || setting.type === 'none') return '';
    const own = setting.labelFull || setting.label;
    if (own) return String(own).replace(/\n/g, ' · ');
    const key = setting.key == null ? '' : String(setting.key);
    const title = key && ctx.titleOf ? ctx.titleOf(key) : null;
    if (title) return title;
    if (setting.type === 'obsm') return key;
    return [key, setting.column].filter(v => v !== undefined && v !== null && v !== '').join(' · ') || String(setting.type);
}

/** The axes of a plot: "X_umap", "X_umap 3D", or "a × b" when they are not one embedding. */
export function axesText(x, y, z, ctx = {}) {
    if (isObject(x) && isObject(y) && x.type === 'obsm' && y.type === 'obsm' && x.key === y.key) {
        const dims = (x.column === '0' || x.column === 0 || x.column === undefined) && (y.column === '1' || y.column === 1 || y.column === undefined)
            ? '' : ` (${x.column}, ${y.column})`;
        return `${x.key}${z ? ' 3D' : ''}${dims}`;
    }
    return [x, y, z].map(s => sourceName(s, ctx)).filter(Boolean).join(' × ');
}

/** A settings row when `value` differs from `fallback`: pushes {label, value: text}. */
export function changed(rows, label, value, fallback, text = String) {
    if (value === undefined || value === null) return;
    if (JSON.stringify(value) === JSON.stringify(fallback)) return;
    rows.push({ label, value: text(value) });
}

/**
 * The rows of a summary, each told which top-level keys of the panel's configuration it shows (design 0100-view-diff 4, 11.3): `table` maps a row's
 * label (a trailing number reads as "#": "Gene 2" is "Gene #") to its keys. The card names a differing key under "Other settings" unless a differing
 * row accounts for it; the panel's own lists ignore `keys`. Returns the same list.
 */
export function keyed(rows, table) {
    for (const row of rows) {
        const keys = table[row.label] || table[row.label.replace(/ \d+$/, ' #')];
        if (keys) row.keys = keys;
    }
    return rows;
}

/** The hidden levels of a colour row, as "N hidden", when the row has them. */
export function hiddenText(setting) {
    const hidden = isObject(setting) && Array.isArray(setting.hiddenLevels) ? setting.hiddenLevels.length : 0;
    return hidden ? `${hidden} hidden` : '';
}

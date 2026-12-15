/**
 * What a table's add row keeps when its chooser is rebuilt (the focus moving rebuilds the tab). The layer or matrix stays
 * as it was. The item stays only if the user picked it: the first entry is "the focused one", which must follow the focus,
 * not stay on the name it showed at the last build (a column added from it now holds that name, and it would be offered
 * again in the focused entry's place).
 */

/**
 * Put back the choice the chooser held before it was rebuilt, and watch the item select for the next rebuild.
 * @param {HTMLSelectElement} item - the item select (a gene or a cell)
 * @param {HTMLSelectElement} layer - the layer or matrix select
 * @param {HTMLElement} pane - the tab's pane, which carries the previous state in `__keptAdd` (table-data.js refreshColumnChooser)
 * @returns {{picked: () => boolean, reset: () => void}} picked: whether the user chose the item; reset: after a column was added
 */
export function keepAddChoice(item, layer, pane) {
    let picked = false;
    item.addEventListener('change', () => { picked = true; });
    const kept = pane.__keptAdd;
    pane.__keptAdd = null;
    if (kept) {
        if (kept.picked && [...item.options].some(o => o.value === kept.item)) { item.value = kept.item; picked = true; }
        if ([...layer.options].some(o => o.value === kept.layer)) layer.value = kept.layer;
    }
    return { picked: () => picked, reset: () => { picked = false; } };
}

/**
 * The model of the item chooser (ui/item-chooser.js), pure so Node can test it: the entries a layer row's select lists, what a
 * choice does to the row's lock, and the merge of the sets with the genes the search found.
 */
import { ITEM_CHOOSER_WORDS as W } from '../utils/vocabulary-item-chooser.js';

/** How many of a row's last picks the select lists. */
const RECENT_MAX = 5;

/** The recent picks with `name` first, without a repeat, at most RECENT_MAX. */
export function pushRecent(list, name) {
    if (!name) return list.slice(0, RECENT_MAX);
    return [name, ...list.filter((n) => n !== name)].slice(0, RECENT_MAX);
}

/**
 * The item a layer row keeps (a locked row; a set's condition always), '' when it follows the focus. A row that follows is given
 * the focused item as its column.
 * @param {Object} settings - the axis setting (read and, for the column, written)
 * @param {{asSet: boolean, follow: boolean, focused: string}} o
 */
export function heldItem(settings, { asSet, follow, focused }) {
    if (asSet) return '';
    const held = settings.history?.layer;
    if (settings.column && settings.type === 'layer' && (settings.locked || !follow)) return settings.column;
    if (held?.columns?.[settings.key] && (held.locked || !follow)) return (settings.column = held.columns[settings.key]);
    settings.column = focused;
    return '';
}

/**
 * The entries of the Genes (Cells) section and which of them is chosen.
 * @param {Object} o
 * @param {string} o.focused - the focused item now, or ''
 * @param {string} o.kept - the item the setting holds ('' when none)
 * @param {boolean} o.locked - the row keeps `kept` instead of following the focus
 * @param {boolean} o.follow - the row can follow the focus at all (false for a set's condition: a fixed gene)
 * @param {string[]} o.recents - this row's last picks, newest first
 * @param {(name: string, kind: 'focus'|'kept') => string} o.label - the entry's text
 * @returns {{entries: Array<{value: string, text: string, kind: string}>, chosenKind: string, chosen: string}}
 */
export function chooserEntries({ focused, kept, locked, follow, recents, label }) {
    const entries = [];
    if (focused) entries.push({ value: focused, text: label(focused, 'focus'), kind: 'focus' });
    // a locked item that is the focus too is still listed apart: choosing "Focused" is the way back to following
    const keptListed = !!kept && (follow ? locked : kept !== focused);
    if (keptListed) entries.push({ value: kept, text: label(kept, 'kept'), kind: 'kept' });
    for (const name of recents.filter((n) => n !== focused && !(keptListed && n === kept)).slice(0, RECENT_MAX)) {
        entries.push({ value: name, text: name, kind: 'recent' });
    }
    if (keptListed) return { entries, chosenKind: 'kept', chosen: kept };
    return { entries, chosenKind: focused ? 'focus' : '', chosen: focused || '' };
}

/** What a choice does to the row's lock: true (keep it), false (follow the focus) or undefined (not an item: a set, a note). */
export function lockOfKind(kind) {
    if (kind === 'focus') return false;
    if (kind === 'kept' || kind === 'recent' || kind === 'picked') return true;
    return undefined;
}

/** The hits among a list of local entries (the sets): `{name, value, tag}` in the drop-down's shape. */
export function localHits(entries, query) {
    const q = String(query || '').trim().toLowerCase();
    const out = [];
    for (const e of entries) {
        if (!e.value || e.disabled) continue;
        if (q && !String(e.text).toLowerCase().includes(q) && !String(e.alt || '').toLowerCase().includes(q)) continue;
        out.push({ name: e.text, value: e.value, tag: W.setTag });
    }
    return out;
}

/** The drop-down's answer: the local set hits, then the server's, with the server's flags. */
export function mergeHits(local, remote) {
    const r = remote || { matches: [], truncated: false };
    return { ...r, matches: [...local, ...(r.matches || [])] };
}

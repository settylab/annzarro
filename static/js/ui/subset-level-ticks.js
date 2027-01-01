/**
 * The tick list of a "is one of" / "is not one of" condition in the subset dialog: the levels of a categorical column as the Count Plot's
 * Choose levels lists them (ui/level-list.js, prefix `sub`): a tick for each level, a search field above SEARCH_FROM levels, "showing n of m",
 * Tick all and Tick none. No "New levels" control and no "Unticked levels" choice: the operator select already says which of the two it is.
 *
 * The ticks write the condition's `values`, an array, never text split at commas, so a level named "CD4+ T cell, naive" is one value.
 * The values a dataset lacks are not here: they stay in the "Not in this dataset" block (ui/subset-dormant.js), which the dialog puts under this list.
 */

import { levelList } from './level-list.js';
import { levelLabel, namedBy, wordsOf } from '../utils/truth-words.js';

/** More levels than this show the search field; the list draws at most LEVEL_ROWS_MAX rows at once (the search narrows them). */
const SEARCH_FROM = 12;
const LEVEL_ROWS_MAX = 200;

const WORDS = Object.freeze({
    searchPlaceholder: 'Search levels',
    showing: (n, m) => `showing ${n} of ${m}`,
    offHeading: () => '',
    openGrouping: '',
    untickEmpty: '',
    untickEmptyTitle: ''
});

/**
 * The button's text: how many levels are ticked, of how many, and the first names.
 * @param {string[]} words - the condition's values
 * @param {Array|null} levels - the column's levels, or null while they are read
 */
export function summaryText(words, levels) {
    const values = levels ? [...new Set(words.map(wordsOf(levels).label))] : words;
    const n = values.length, total = levels && levels.length;
    if (!n) return total === null ? 'Choose levels' : `Choose levels (${total.toLocaleString('en-US')})`;
    const names = values.slice(0, 3).join(', ');
    return `${n.toLocaleString('en-US')} of ${total === null ? '?' : total.toLocaleString('en-US')} levels: ${names}${n > 3 ? ', …' : ''}`;
}

/** The rows of the list: every level, then the ticked values that are not levels of the column (so that they can be unticked). */
function rowsOf(levels, values) {
    const ticked = namedBy(values);
    const known = wordsOf(levels);
    const all = [...levels, ...[...new Set(values.map(String))].filter(v => !known.has(v))];
    return all.map(level => ({ id: String(level), level, label: levelLabel(level), n: null, ticked: ticked(level), tickable: true, empty: false, off: false }));
}

/**
 * The list's elements for `cond` (a condition of the editor). `redraw()` draws it again (the search text changed, Tick all);
 * `changed()` says the values changed.
 * @param {Object} o
 * @param {Function} o.el - the DOM helper (D.el)
 * @param {{values?: string[]}} o.cond
 * @param {Array} o.levels
 * @param {string} o.search
 * @param {(text: string) => void} o.onSearch
 * @param {() => void} o.redraw
 * @param {() => void} o.changed
 * @returns {HTMLElement[]}
 */
export function tickList({ el, cond, levels, search, onSearch, redraw, changed }) {
    const rows = rowsOf(levels, cond.values || []);
    const q = String(search || '').trim().toLowerCase();
    const found = q ? rows.filter(r => r.label.toLowerCase().includes(q)) : rows;
    const shown = { rows: found.slice(0, LEVEL_ROWS_MAX), total: found.length, limited: found.length > LEVEL_ROWS_MAX };
    const set = (values) => { cond.values = values; changed(); };
    return levelList({
        el, prefix: 'sub', label: `Levels of ${cond.col}`, shown, rows, searchable: true, long: SEARCH_FROM, search, onSearch,
        empties: 0, words: WORDS, onOpenGrouping: () => {},
        onTick: (r, on) => {
            const now = (cond.values || []).filter(word => !namedBy([word])(r.level));       // every word for it goes
            set(on ? [...now, r.id] : now);
        },
        actions: {
            tickAll: () => { set(rows.map(r => r.id)); redraw(); },
            tickNone: () => { set([]); redraw(); },
            untickEmpty: () => {}
        }
    });
}

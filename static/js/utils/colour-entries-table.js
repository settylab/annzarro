/**
 * The colour entries a Cell or Gene Plot draws a many-category colour column with (utils/colour-entries.js), from the
 * column's rank info (panels/plot-utilities/colour-entries-load.js) and the plot's settings, and the strip's tag for it.
 *
 * One table per column and settings: `entryTableFor` keeps it by the info object (one per column and dataset
 * generation), the stored colours and the settings that decide it, so a redraw, a recolour or a second panel does not
 * rebuild it. Pure apart from the theme's grey, so Node tests cover it.
 */
import { categoricalColours } from './categorical-colours.js';
import { colourEntries, entriesTag, MAX_ENTRIES, SIMILAR_MAX_USED, readPast } from './colour-entries.js';
import { otherColour } from './plot-theme.js';
import { setStatusTag } from './panel-surface.js';
import { UNS_PALETTE_TAG } from './uns-palette.js';
import { COLOUR_ENTRY_WORDS } from './vocabulary-colour-entries.js';

/** The strip tag that says how a column with more than 64 categories is drawn. */
export const COLOUR_ENTRIES_TAG = 'colour-entries';

const tables = new WeakMap();           // info -> WeakMap(stored colours or NONE -> Map(settings key -> table))
const NONE = {};

/**
 * The table of a plot's colour column.
 * @param {Object|null} info  `loadRankInfo`'s answer, or null when it could not be read (an older server): the colours repeat
 * @param {number} usedHint  the categories the plot knows of, when there is no info
 * @param {{past?: string, palette?: string, stored?: *}} q  `settings.colorsPast`, `settings.categoryPalette`, the stored colours
 * @returns {Object} colourEntries' table, plus `entryIndex(rank)` (any rank, whatever the column's size), `used`,
 *   `nCategories` and `bare` (no info: nothing to say about it)
 */
export function entryTableFor(info, usedHint, q) {
    let { past, palette, stored } = q;
    if (info && info.grouping) { palette = 'uns'; stored = info.own; }   // a grouping's colours are its own (or, as a column's, none) whatever the plot's palette
    const bare = !info || !info.codes;
    const grey = otherColour();
    const key = `${bare ? 'repeat' : readPast(past) || ''}|${palette}|${grey}`;
    let byStored, byKey;
    if (!bare) {
        byStored = tables.get(info) || tables.set(info, new WeakMap()).get(info);
        const holder = stored && typeof stored === 'object' ? stored : NONE;
        byKey = byStored.get(holder) || byStored.set(holder, new Map()).get(holder);
        if (byKey.has(key)) return byKey.get(key);
    }
    const base = bare ? bareInfo(usedHint) : info;
    const colours = categoricalColours({ palette, n: base.nCategories, stored, many: true }).colours;
    const table = colourEntries({
        past: bare ? 'repeat' : past, palette, stored, nCategories: base.nCategories, counts: base.counts, codes: base.codes,
        colours, otherColour: grey
    });
    const length = base.codes.length;
    const entryOf = table.entryOf;
    const tail = table.choice === 'repeat' ? (r) => r % MAX_ENTRIES : () => table.entries.length - 1;
    const out = { ...table, used: base.used, nCategories: base.nCategories, bare,
        entryIndex: (r) => (r >= 0 && r < length ? entryOf[r] : tail(r)) };
    if (byKey) byKey.set(key, out);
    return out;
}

/** What `loadRankInfo` would say of a column nothing is known of: the colours repeat. */
function bareInfo(used) {
    const length = Math.min(Math.max(used, MAX_ENTRIES + 1), SIMILAR_MAX_USED + 1);
    return { used: Math.max(used, MAX_ENTRIES + 1), nCategories: used, codes: new Int32Array(length), counts: null };
}

/** The strip's tag for a table, or null: nothing is combined, or nothing is known of the column. */
export function entriesStatusTag(table) {
    const text = !table || table.bare ? null : entriesTag(table, table.used);
    if (!text) return null;
    const why = table.reason ? COLOUR_ENTRY_WORDS.fellBack[table.reason] : null;
    const help = COLOUR_ENTRY_WORDS.pastHelp[table.choice];
    return { text, title: why || help, severity: 'info', pop: { text: why ? `${why} ${help}` : help } };
}

/** A plot starts over: every tag of how its categories are coloured goes (the draw sets them again). */
export function clearColourTags(host) {
    setStatusTag(host, UNS_PALETTE_TAG, null);
    setStatusTag(host, COLOUR_ENTRIES_TAG, null);
}

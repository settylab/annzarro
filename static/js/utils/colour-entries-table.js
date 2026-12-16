/**
 * The colour entries a Cell or Gene Plot draws a many-category colour column with (utils/colour-entries.js), from the
 * column's rank info (panels/plot-utilities/colour-entries-load.js) and the plot's settings, and the strip's tag for it.
 *
 * One table per column and settings: `entryTableFor` keeps it by the info object (one per column and dataset
 * generation), the stored colours and the settings that decide it, so a redraw, a recolour or a second panel does not
 * rebuild it. Pure apart from the theme's grey, so Node tests cover it.
 */
import { categoricalColours } from './categorical-colours.js';
import { colourEntries, entriesTag, MAX_ENTRIES, SIMILAR_MAX_USED, PAST_CHOICES, readPast } from './colour-entries.js';
import { otherColour } from './plot-theme.js';
import { setStatusTag } from './panel-surface.js';
import { PAST_ACTION } from './colour-entries-action.js';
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
 *   `nCategories` and `bare` (no info: the colours repeat, and the tag says so)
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
    const out = { ...table, used: base.used, nCategories: base.nCategories, bare, labels: bare ? null : base.labels || null, counts: bare ? null : base.counts || null,
        entryIndex: (r) => (r >= 0 && r < length ? entryOf[r] : tail(r)) };
    if (byKey) byKey.set(key, out);
    return out;
}

/** What `loadRankInfo` would say of a column nothing is known of: the colours repeat. */
function bareInfo(used) {
    const length = Math.min(Math.max(used, MAX_ENTRIES + 1), SIMILAR_MAX_USED + 1);
    return { used: Math.max(used, MAX_ENTRIES + 1), nCategories: used, codes: new Int32Array(length), counts: null };
}

/** Most members one entry lists in the pop-over, and most rows the whole list holds. */
const MEMBERS_PER_ENTRY = 100;
const ROWS_MAX = 600;

/**
 * What the pop-over lists: every entry that draws more than one category (and other), each with its own colour and its members'
 * stored colours, labels and cells. A rank whose label was not read (past 2,048 used categories only the largest 63 are) is counted,
 * not listed.
 * @returns {{kinds: string[], list: Object[], unlisted: number}}
 */
function entriesPopData(table) {
    const W = COLOUR_ENTRY_WORDS;
    const labels = table.labels || [];
    const kinds = ['own', 'identical', 'blend', 'other'].filter((k) => table.kinds[k] > 0).map((k) => W.kinds[k](table.kinds[k]));
    const list = [];
    let rows = 0, unlisted = 0;
    for (const entry of table.entries) {
        const many = entry.members.length > 1 || entry.kind === 'other';
        if (!many) continue;
        const known = entry.members.filter((r) => r < labels.length);
        unlisted += entry.members.length - known.length;
        const room = Math.max(0, Math.min(MEMBERS_PER_ENTRY, ROWS_MAX - rows));
        const shown = known.slice(0, room);
        rows += shown.length;
        list.push({ colour: entry.colour, kind: entry.kind, head: W.entryHead(entry.members.length, entry.cells),
            members: shown.map((r) => ({ colour: table.memberColour(r), label: String(labels[r]), cells: table.counts ? table.counts[r] : null })),
            more: known.length - shown.length });
    }
    return { kinds, list, unlisted };
}

/**
 * The strip's tag of a column whose sizes are unknown (`bare`): the colours repeat, and the pop-over says so and that the other
 * choices need the category sizes. No choice is offered, and `drawn` is null, so the palette menu and Plot Options offer none.
 */
function bareStatusTag(table) {
    const W = COLOUR_ENTRY_WORDS;
    const help = W.pastHelp.repeat;
    return { text: entriesTag(table, table.nCategories), title: help, severity: 'info',
        pop: { text: `${W.summary(table.nCategories, table.entries.length)} ${help} ${W.needsSizes}`, actions: [] }, drawn: null };
}

/** The strip's tag for a table, or null: nothing is combined. A column of unknown sizes says its colours repeat. */
export function entriesStatusTag(table) {
    if (table && table.bare) return bareStatusTag(table);
    const text = !table ? null : entriesTag(table, table.used);
    if (!text) return null;
    const W = COLOUR_ENTRY_WORDS;
    const why = table.reason ? W.fellBack[table.reason] : null;
    const help = W.pastHelp[table.choice];
    const popText = `${W.summary(table.nCategories, table.entries.length)} ${why ? `${why} ` : ''}${help}`;
    const choose = PAST_CHOICES.map((c) => [`${PAST_ACTION}${c}`, W.choices[c]]);
    return { text, title: why || help, severity: 'info',
        pop: { text: popText, actions: choose, current: `${PAST_ACTION}${table.requested}`, entries: entriesPopData(table) },
        // what the Plot Options select and the palette menu need of what was drawn (panels/plot-utilities/colour-entries-choice.js)
        drawn: { requested: table.requested, choice: table.choice, reason: table.reason || null, categories: table.nCategories, entries: table.entries.length } };
}

/** A plot starts over: every tag of how its categories are coloured goes (the draw sets them again). */
export function clearColourTags(host) {
    setStatusTag(host, UNS_PALETTE_TAG, null);
    setStatusTag(host, COLOUR_ENTRIES_TAG, null);
}

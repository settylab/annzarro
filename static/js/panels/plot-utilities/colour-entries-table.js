/**
 * The colour table of a categorical obs/var column with more categories than colours, for a draw path that holds each cell's
 * rank (the large-plot path; design-many-colour-categories A2.3 step D): the column's counts and stored codes are read from the
 * server, utils/colour-entries.js makes the table, and the table is kept per column and settings, so a redraw (a filter, a
 * zoom, another panel of the same column) does not read or join again.
 *
 * Above TABLE_MAX_USED categories used (a barcode column) no table of members is built: the choices are `other` and
 * `repeat`, computed from the rank alone, as they were before this module.
 */
import { DataManager } from '../../data-manager.js';
import { MAX_ENTRIES, SIMILAR_MAX_USED, colourEntries, entriesTag, entryLegendName, readPast, defaultPast } from '../../utils/colour-entries.js';
import { COLOUR_ENTRY_WORDS } from '../../utils/vocabulary-colour-entries.js';
import { LEGEND_NAMES, groupLegendName, colourGroupKey } from '../../utils/categories.js';
import { check } from '../../utils/load-scope.js';
import { usableUnsPalette } from '../../utils/uns-palette.js';
import { otherColour } from '../../utils/plot-theme.js';
import { categoricalColours } from '../../utils/categorical-colours.js';
import { setStatusTag } from '../../utils/panel-surface.js';

/** The strip tag that says how a column with more categories than colours is drawn. */
export const COLOUR_ENTRIES_TAG = 'colour-entries';

/** Most used categories a table of members is made for (the server keeps no counts above it either). */
const TABLE_MAX_USED = 1_000_000;

const _tables = new Map();      // key -> Promise<table>
const KEPT = 24;

/**
 * The table of a column with `used` categories used: `{requested, choice, reason, entries, entryOf | null, entryAt(rank)}`.
 * `entryAt` is the lookup the draw uses; `entryOf` the typed array behind it (null above TABLE_MAX_USED).
 * @param {Object} q
 * @param {string} q.datasetPath
 * @param {'obs'|'var'} q.slot
 * @param {string} q.column
 * @param {number} q.nCategories  the column's categories
 * @param {number} q.used  the categories with cells
 * @param {*} [q.stored]  `uns/<column>_colors`
 * @param {string} [q.palette]  the plot's palette key
 * @param {string} [q.past]  the plot's stored `colorsPast`
 * @param {AbortSignal} [q.signal]
 */
function columnColourTable({ datasetPath, slot, column, nCategories, used, stored, palette, past, signal = null }) {
    const other = otherColour();
    const key = [DataManager.getDatasetGeneration(), datasetPath, slot, column, nCategories, used, palette || '', readPast(past) || '', other,
        stored ? usableUnsPalette(stored, nCategories) ? 'u' : 'x' : 'n'].join('|');
    let got = _tables.get(key);
    if (!got) {
        got = build({ datasetPath, slot, column, nCategories, used, stored, palette, past, other, signal });
        got.catch(() => { if (_tables.get(key) === got) _tables.delete(key); });
        _tables.set(key, got);
        if (_tables.size > KEPT) _tables.delete(_tables.keys().next().value);
    }
    return got;
}

async function build({ datasetPath, slot, column, nCategories, used, stored, palette, past, other, signal }) {
    const colours = categoricalColours({ palette, n: nCategories, stored, many: true }).colours;
    const requested = readPast(past) || defaultPast({ palette, stored, nCategories, used });
    // the ranks that matter: all of them for the joins, else the first 64 (other and the stored colours of the ones kept)
    const joins = requested === 'similar' && used <= SIMILAR_MAX_USED;
    const stats = await statsOf(datasetPath, column, joins || used <= MAX_ENTRIES ? used : MAX_ENTRIES, slot, signal);
    if (used > TABLE_MAX_USED) return bigTable(requested, used, colours, other, stats.codes, palette === 'uns' && usableUnsPalette(stored, nCategories) ? stored : null);
    let codes = stats.codes;
    if (codes.length < used) { const all = new Int32Array(used); all.set(codes); codes = all; }
    const counts = stats.counts && stats.counts.length === used ? stats.counts : null;     // not read past 2,048: similar is not offered there
    const table = colourEntries({ past, palette, stored, nCategories, counts, codes, colours, otherColour: other });
    return { ...table, used, entryAt: (r) => table.entryOf[r] };
}

/** The table of a column with more than TABLE_MAX_USED categories used: other or repeat, by rank, no members listed. */
function bigTable(requested, used, colours, other, codes, keep) {
    const repeat = requested === 'repeat';
    const entries = Array.from({ length: MAX_ENTRIES }, (_, i) => {
        if (repeat) return { index: i, key: colourGroupKey(i), colour: colours[i % colours.length], members: [], cells: null, kind: 'repeat' };
        if (i === MAX_ENTRIES - 1) return { index: i, key: 'az-colour-other', colour: other, members: [], cells: null, kind: 'other' };
        return { index: i, key: `az-colour-entry-${i}`, colour: keep ? keep[codes[i]] : colours[i % colours.length], members: [i], cells: null, kind: 'own' };
    });
    return {
        requested, choice: repeat ? 'repeat' : 'other', reason: requested === 'similar' ? 'too-many' : null,
        entries, entryOf: null, used, kinds: null,
        entryAt: repeat ? (r) => r % MAX_ENTRIES : (r) => (r < MAX_ENTRIES - 1 ? r : MAX_ENTRIES - 1)
    };
}

/** Puts the table's tag on the strip (null table: takes it away). */
export function setEntriesTag(host, table) {
    const text = table ? entriesTag(table, table.used) : null;
    setStatusTag(host, COLOUR_ENTRIES_TAG, !text ? null : {
        text, severity: 'notice', quiet: true,
        title: table.reason ? COLOUR_ENTRY_WORDS.fellBack[table.reason] : text,
        pop: table.reason ? { text: COLOUR_ENTRY_WORDS.fellBack[table.reason] } : undefined
    });
}

/**
 * What a hover says of how a rank is drawn: "(drawn with 3 others)", "(in other)", or null when it has a colour of its own (and
 * for `repeat`, which is the picture before this module).
 */
export function entryNote(table, rank) {
    if (!table || table.choice === 'none' || table.choice === 'repeat') return null;
    const e = table.entries[table.entryAt(rank)];
    if (!e) return null;
    if (e.kind === 'other') return COLOUR_ENTRY_WORDS.inOther;
    return e.members.length > 1 ? COLOUR_ENTRY_WORDS.drawnWith(e.members.length - 1) : null;
}

/** The stored code and the cells of the first `count` ranks, as arrays (counts null when the server keeps none). */
async function statsOf(datasetPath, column, count, slot, signal) {
    const { codes, counts } = await DataManager.loadCategoryLevels(datasetPath, column, Array.from({ length: count }, (_, r) => r), slot, signal);
    const none = Array.from(counts.values()).some((c) => c === null || c === undefined);
    return { codes: Int32Array.from({ length: count }, (_, r) => codes.get(r) ?? r), counts: none ? null : Float64Array.from({ length: count }, (_, r) => counts.get(r)) };
}

/** `uns/<key>_colors` as a list (a scalar is a list of one), or null. */
export async function loadStored(datasetPath, key, signal) {
    try {
        const r = await DataManager.loadUns({ datasetPath, unsKey: `${key}_colors`, signal });
        return r && r.data ? (Array.isArray(r.data) ? r.data : [r.data]) : null;
    } catch {
        check(signal);
        return null;
    }
}

/**
 * The colour table of an obs/var column drawn by ranks, and the stored colours it was made from (obs columns only).
 * @param {Object} q  datasetPath, slot, key (the column), nCategories, used, the plot's settings (palette, colorsPast), signal
 */
export async function loadColourTable({ datasetPath, slot, key, nCategories, used, settings, signal = null }) {
    const stored = slot === 'obs' ? await loadStored(datasetPath, key, signal) : null;
    const table = await columnColourTable({ datasetPath, slot, column: key, nCategories, used, stored, palette: settings.categoryPalette, past: settings.colorsPast, signal });
    if (signal) check(signal);
    return { table, stored };
}

/**
 * What the legend calls each colour group of a ranked column: per group the distinct ranks drawn (a bit set over the ranks) and the
 * lowest few, whose labels name it (a table's entries by entryLegendName, the groups of rank mod 64 by groupLegendName).
 * @param {Object} q  cs (the series), key (each cell's group), n, nc (groups), ncAll (categories used), entryOfRank, table (or null),
 *   datasetPath, color (the plot's colour setting), signal
 */
export async function legendNames({ cs, key, n, nc, ncAll, entryOfRank, table, datasetPath, color, signal }) {
    const rankOfCode = cs.rankOfCode || null;
    const seen = new Uint8Array(Math.ceil(ncAll / 8) || 1);
    const distinct = new Float64Array(nc);
    const lowest = Array.from({ length: nc }, () => []);
    for (let i = 0; i < n; i++) {
        if (key[i] >= nc) continue;                 // NA or dropped
        const r = rankOfCode ? rankOfCode[cs.codes[i]] : cs.codes[i];
        if (seen[r >> 3] & (1 << (r & 7))) continue;
        seen[r >> 3] |= 1 << (r & 7);
        const g = entryOfRank(r);
        distinct[g]++;
        const low = lowest[g];
        if (low.length < LEGEND_NAMES || r < low[low.length - 1]) {
            low.push(r);
            low.sort((a, b) => a - b);
            if (low.length > LEGEND_NAMES) low.pop();
        }
    }
    // a provider sent its labels; a column's are read for these ranks only
    let labels = cs.labelOfRank || new Map();
    if (!cs.labelOfRank) {
        try {
            labels = await DataManager.loadCategoryLabels(datasetPath, color.key, lowest.flat(), color.type === 'var' ? 'var' : 'obs', signal);
        } catch (err) {
            check(signal);
            console.warn('Legend labels not loaded:', err && err.message);
        }
    }
    return lowest.map((low, g) => {
        const names = low.map((r) => labels.get(r) ?? `#${r}`);
        if (table) return entryLegendName(table.entries[g], names, distinct[g]);
        while (names.length < distinct[g]) names.push(null);   // counted for "+N more", never shown
        return groupLegendName(names);
    });
}

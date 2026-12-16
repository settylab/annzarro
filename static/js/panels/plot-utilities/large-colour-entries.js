/**
 * The large-plot path's side of the colour entries of a many-category column (utils/colour-entries-table.js): the table and the
 * stored colours it is made from, the legend's names for the entries from the ranks the cells hold, and the hover's note.
 * The regular path draws the same table in colour-entry-traces.js.
 */
import { DataManager } from '../../data-manager.js';
import { check } from '../../utils/load-scope.js';
import { LEGEND_NAMES, groupLegendName } from '../../utils/categories.js';
import { entryLegendName } from '../../utils/colour-entries.js';
import { entryTableFor } from '../../utils/colour-entries-table.js';
import { entryNote } from './colour-entry-traces.js';
import { loadRankInfo } from './colour-entries-load.js';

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
 * The table of an obs/var column drawn by ranks, the stored colours it was made from (obs only), and a function that makes the
 * table again for other settings (a palette or choice changed on a drawn 3D plot) from the same column info.
 */
export async function loadTable({ datasetPath, slot, key, used, settings, signal, provider = null }) {
    // a provider's (a grouping's) info holds its own colours and cells; a column's is read
    const stored = provider ? provider.own : slot === 'obs' ? await loadStored(datasetPath, key, signal) : null;
    const info = provider || await loadRankInfo(datasetPath, key, slot, used);
    check(signal);
    const tableFor = (s) => entryTableFor(info, used, { past: s.colorsPast, palette: s.categoryPalette, stored });
    return { table: tableFor(settings), stored, tableFor };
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

/** A cell's hover note (how its category's entry is drawn), or null when there is no table or nothing to say. */
export function noteOf(table, cs) {
    if (!table || !cs || !cs.codes) return null;
    return (row) => {
        const c = cs.codes[row];
        return c === undefined || c === cs.MISSING ? null : entryNote(table.entries[table.entryIndex(c)]) || null;
    };
}

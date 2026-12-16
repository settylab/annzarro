/**
 * The traces of a many-category colour column: one per colour entry (utils/colour-entries-table.js), in the entry's colour,
 * at most 64 of them. The hover still names the exact category and adds how it is drawn.
 */
import { groupLegendLabel } from '../../utils/categories.js';
import { entryLegendName } from '../../utils/colour-entries.js';
import { plotlyText } from '../../utils/escape-html.js';
import { COLOUR_ENTRY_WORDS } from '../../utils/vocabulary-colour-entries.js';

/** What a hover says of how a category's entry is drawn: "(in other)", "(drawn with 3 others)", or nothing. */
// export-unused-ok: the Node test pins the notes' words
export function entryNote(entry) {
  if (entry.kind === 'other') return COLOUR_ENTRY_WORDS.inOther;
  if (entry.kind === 'repeat' || entry.members.length <= 1) return '';
  return COLOUR_ENTRY_WORDS.drawnWith(entry.members.length - 1);
}

/**
 * @param {Object} q
 * @param {Object} q.table  `entryTableFor`'s table
 * @param {string[]|null} q.labels  the column's labels by rank (`loadRankInfo`), for ranked codes that carry none
 * @param {Array} q.categories  the plot's categories: labels, or the ranks themselves when `ranked`
 * @param {number[]} q.slotOf  each point's category (an index into `categories`)
 * @param {number[][]} q.bySlot  the points of each category
 * @param {(slot: number) => number} q.rankOfSlot  the category's rank over the whole column, -1 when unknown
 * @param {boolean} q.ranked  the codes are ranks and no labels were read (no hover)
 * @param {string[]|null} q.groupNames  ranked: the legend name of each repeated colour
 * @param {(indices: number[], name: string, colour: string, hoverLabel: null) => Object} q.makeTrace
 * @returns {Object[]} the grey of `other` first, so it lies under the colours
 */
export function entryTraces({ table, labels, categories, slotOf, bySlot, rankOfSlot, ranked, groupNames, makeTrace }) {
  const present = table.entries.map(() => []);
  const points = table.entries.map(() => []);
  let unranked = categories.length;
  bySlot.forEach((indices, i) => {
    if (indices.length === 0) return;
    let r = rankOfSlot(i);
    if (r < 0) r = unranked++;     // a value the ranking does not know: after every ranked one
    const g = table.entryIndex(r);
    present[g].push([r, i]);
    for (const idx of indices) points[g].push(idx);
  });
  const labelOf = (r, i) => (ranked ? (labels && labels[r]) || String(r) : String(categories[i]));
  const order = table.entries.map((_, g) => g).sort((p, q) => (table.entries[q].kind === 'other') - (table.entries[p].kind === 'other') || p - q);
  const traces = [];
  for (const g of order) {
    const indices = points[g];
    if (indices.length === 0) continue;
    const entry = table.entries[g];
    const members = present[g].sort((p, q) => p[0] - q[0]);
    const shown = members.slice(0, 3).map(([r, i]) => labelOf(r, i));
    let name;
    if (entry.kind !== 'repeat') name = entryLegendName(entry, shown, members.length);
    else name = ranked ? (groupNames && groupNames[g]) || '' : groupLegendLabel(shown, members.length);
    const trace = makeTrace(indices, name, entry.colour, null);
    if (ranked) {
      // no label to show: no hover box (a template would override hoverinfo)
      trace.hoverinfo = 'none';
      trace.hovertemplate = '';
    } else {
      const note = entryNote(entry);
      trace._azLabels = indices.map(idx => String(categories[slotOf[idx]]));
      trace._azNote = note;      // applyHoverInfo (plot-make.js) rebuilds the hover from the labels and keeps it
      trace.hovertext = trace._azLabels.map(label => `<br>${plotlyText(label)}${note ? ` ${plotlyText(note)}` : ''}`);
      trace.hovertemplate = trace.hovertemplate.replace('<extra></extra>', '%{hovertext}<extra></extra>');
    }
    trace.legendrank = g + 1;
    // its identity: the name lists the categories drawn, which a filter changes
    trace.legendgroup = entry.key;
    traces.push(trace);
  }
  return traces;
}

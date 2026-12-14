/**
 * What the Count Plot's strip says of the cells it counts and the cells it leaves out. Split out of panels/cell-count.js to make room.
 */
import { Coverage, GAP } from '../../utils/coverage.js';
import { VOCABULARY } from '../../utils/vocabulary.js';

/**
 * What the plot shows of the cells shown (the panel surface states it): the cells counted, and the cells left out, each
 * reason apart: without a value on an input, outside an excluded range, in levels left out.
 * @param {Object} table - from countTable
 * @param {Object} names - the inputs' names
 */
export function coverageOf(table, names) {
    const gaps = [];
    let accounted = 0;
    for (const [input, n] of Object.entries(table.noValue)) {
        if (!(n > 0)) continue;
        gaps.push({ reason: GAP.FILTERED, detail: `without a value for ${names[input] || input}`, source: names[input] || '', count: n });
        accounted += n;
    }
    if (table.outside > 0) {
        gaps.push({ reason: GAP.FILTERED, detail: 'outside the range', source: '', count: table.outside });
        accounted += table.outside;
    }
    // the groups of a grouping input that are turned off: their cells are not counted, said as a gap of their own
    if (table.off && table.off.cells > 0) {
        const titles = [...new Set(table.off.by.map((b) => b.title).filter(Boolean))].join(', ');
        gaps.push({ reason: GAP.FILTERED, detail: VOCABULARY.countPlot.strip.offGap(table.off.groups, titles), source: '', count: table.off.cells });
        accounted += table.off.cells;
    }
    const rest = table.shown - table.total - accounted;
    if (rest > 0) gaps.push({ reason: GAP.FILTERED, detail: `in ${VOCABULARY.plural.level} left out`, source: '', count: rest });
    return new Coverage({ shown: table.total, total: table.shown, unit: 'cells', gaps });
}


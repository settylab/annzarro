/**
 * What the Count Plot's strip says of the cells it counts and the cells it leaves out. Split out of panels/cell-count.js to make room.
 */
import { Coverage, GAP } from '../../utils/coverage.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { EDITOR_WORDS } from '../../utils/vocabulary-binning.js';

const total = (v) => (Array.isArray(v) ? v.reduce((a, b) => a + (Number(b) || 0), 0) : Number(v) || 0);

/**
 * What the plot shows of the cells shown (the panel surface states it): the cells counted, and the cells left out, each
 * reason apart: without a value on an input, outside an excluded range, in levels left out.
 * @param {Object} table - from countTable
 * @param {Object} names - the inputs' names
 */
export function coverageOf(table, names) {
    const gaps = [];
    let accounted = 0;
    const infoOf = (input) => ((table.axes || []).find((a) => a.input === input) || {}).info || {};
    for (const [input, n] of Object.entries(table.noValue)) {
        if (!(n > 0)) continue;
        const name = names[input] || input;
        // cells with a value that no log-spaced bin takes are not cells without a value: said apart
        const notPositive = Math.min(n, total(infoOf(input).n_not_positive));
        if (n > notPositive) gaps.push({ reason: GAP.FILTERED, detail: `without a value for ${name}`, source: names[input] || '', count: n - notPositive });
        if (notPositive > 0) gaps.push({ reason: GAP.FILTERED, detail: EDITOR_WORDS.strip.notPositive(name), source: names[input] || '', count: notPositive });
        accounted += n;
    }
    // outside an excluded range, each input's own cells, said with its name
    let named = 0;
    for (const axis of table.axes || []) {
        const n = total(axis.info && axis.info.n_outside);
        if (!(n > 0)) continue;
        const name = names[axis.input] || axis.input;
        gaps.push({ reason: GAP.FILTERED, detail: EDITOR_WORDS.strip.outside(name), source: names[axis.input] || '', count: n });
        named += n;
    }
    if (table.outside > named) gaps.push({ reason: GAP.FILTERED, detail: 'outside the range', source: '', count: table.outside - named });
    accounted += Math.max(table.outside, named) || 0;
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


/**
 * The browser's side of boxes beyond the matrix limit (cellgene-box-legend-083.md A.7 tier 2b, slice A7b): above the limit of the
 * matrix the server makes the plot's boxes from each group's moments (`POST /data/cell_groups`, `shape: "boxes"`, `over: "groups"`,
 * annzarro/core/group_boxes_groups.py). Pure (no DOM, no page state).
 *
 * - `groupBoxesRequest`: the plot's plan (sections.js `planFeatures`: its features and rows for the Color channel) as the request's
 *   features, rows, statistic and arrangement. The grouping's own fields (`partitionings`, `sets`, `small`, `subset`) are added by
 *   the group sources, as for every request of a grouping.
 */
import { stableStringify } from './url-history.js';
import { BINS, EXTREMES } from './box-summary.js';

const WHISKER = 1.5;

/**
 * The request's own fields for a plan.
 * @param {Object} input
 * @param {{features: Array<{key: string, wire: Object}>, rows: Object[]}} input.plan - planFeatures' answer for the Color channel alone
 * @param {{stat: string, layer?: string, detect_above?: number}} input.color - the Color channel
 * @param {number} input.threshold - the grouping's expression threshold, for a statistic with none of its own
 * @param {'gene_groups'|'group_genes'} input.boxes
 * @param {string} input.scaling - cell-gene-model.js SCALINGS
 * @param {number|null} [input.clip] - the grouping's clip of a z-score mean (descriptive: the wires carry it)
 * @param {string[][]} [input.off] - the keys of the groups turned off, as the grouping's reply names them (`groups[i].key`): left out of every statistic
 * @returns {{features: Object[], rows: Object[], statistic: Object, boxes: string, scaling: string, groups_off: string[][], bins: number, extremes: number,
 *   whisker: number, key: string}} `key` names the request without the grouping
 */
export function groupBoxesRequest({ plan, color, threshold, clip = null, boxes, scaling, off = [] }) {
    const ids = new Map(plan.features.map((f, i) => [f.key, `f${i}`]));
    const features = plan.features.map((f) => ({ id: ids.get(f.key), ...f.wire }));
    const rows = plan.rows.map((row) => {
        if (row.kind === 'empty') return { section: row.section, kind: 'empty' };
        if (row.kind === 'gene') return row.color ? { section: row.section, kind: 'gene', feature: ids.get(row.color) } : { section: row.section, kind: 'gene' };
        const c = row.color;
        if (c.step && c.step.genes === 'count') return { section: row.section, kind: 'set', count: true };
        if (c.keys) return { section: row.section, kind: 'set', step: c.step.genes, features: c.keys.map((k) => ids.get(k)) };
        return { section: row.section, kind: 'set', feature: ids.get(c.key) };
    });
    const own = typeof color.detect_above === 'number' ? color.detect_above : threshold;
    const statistic = color.stat === 'count' ? { stat: 'count' }
        : { stat: color.stat, layer: color.layer || 'X', detect_above: own, ...(color.stat === 'zscore_mean' && typeof clip === 'number' ? { clip } : {}) };
    const request = { features, rows, statistic, boxes, scaling, groups_off: off, bins: BINS, extremes: EXTREMES, whisker: WHISKER };
    return { ...request, key: stableStringify(['boxes', 'groups', plan.features.map((f) => f.key), rows, statistic, boxes, scaling, off]) };
}

/**
 * The boxes request over groups: the grouping's request (its partitionings, sets, small group and the cells shown) with the plot's rows.
 * @param {Object} grouping - utils/cell-grouping.js `serverRequest`'s body
 * @param {Object} boxes - `groupBoxesRequest`'s answer
 */
export function boxesOverGroups(grouping, boxes) {
    if (boxes.over === 'group_cells') return cellsOverGroups(grouping, boxes);
    const body = { shape: 'boxes', over: 'groups', partitionings: grouping.partitionings, small: grouping.small, subset: grouping.subset,
        features: boxes.features, rows: boxes.rows, boxes: boxes.boxes, statistic: boxes.statistic, scaling: boxes.scaling,
        bins: boxes.bins, extremes: boxes.extremes, whisker: boxes.whisker };
    if (boxes.groups_off && boxes.groups_off.length) body.groups_off = boxes.groups_off;
    if (grouping.sets) body.sets = grouping.sets;
    return body;
}

/**
 * The most single cells the plot asks for in all its swarms (design 3.4), measured: scripts/bench_swarm_budget.py (headless Chromium, software GL, 2026-12-09)
 * builds and first-draws 50,000 points in 203 ms, 100,000 in 312 ms, 200,000 in 474 ms and 400,000 in 848 ms; the largest within 300 ms, rounded down to
 * 50,000. The operator chose 100,000 (312 ms there): the measurement is in software GL, which is pessimistic against a real GPU.
 * The server's `box_points` limit (200,000) stays above it.
 */
export const SWARM_POINTS = 100000;

/**
 * The request's own fields of the boxes of single cells in each group (`over: "group_cells"`): the plan's features (one per gene on the Value
 * layer, planBoxFeatures), the groups turned off, and the sample of cells: all the swarms of the request share a `budget` of `SWARM_POINTS`, the server
 * giving each box its share once it knows the boxes (so the request is a function of the plan alone, and a resize asks nothing).
 * @param {{plan: {features: Array<{key: string, wire: Object}>}, off?: string[][]}} input
 * @returns {Object} the fields, with `over` and `key` (the request without the grouping)
 */
export function groupCellsRequest({ plan, off = [] }) {
    const features = plan.features.map((f, i) => ({ id: `f${i}`, ...f.wire }));
    return { over: 'group_cells', features, groups_off: off, bins: BINS, extremes: EXTREMES, whisker: WHISKER, points: { max: SWARM_POINTS, budget: SWARM_POINTS, seed: 0 },
        key: stableStringify(['boxes', 'group_cells', plan.features.map((f) => f.key), off]) };
}

function cellsOverGroups(grouping, boxes) {
    const body = { shape: 'boxes', over: 'group_cells', partitionings: grouping.partitionings, small: grouping.small, subset: grouping.subset,
        features: boxes.features, bins: boxes.bins, extremes: boxes.extremes, whisker: boxes.whisker, points: boxes.points };
    if (boxes.groups_off && boxes.groups_off.length) body.groups_off = boxes.groups_off;
    if (grouping.sets) body.sets = grouping.sets;
    return body;
}

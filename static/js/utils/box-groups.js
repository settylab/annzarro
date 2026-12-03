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
    const body = { shape: 'boxes', over: 'groups', partitionings: grouping.partitionings, small: grouping.small, subset: grouping.subset,
        features: boxes.features, rows: boxes.rows, boxes: boxes.boxes, statistic: boxes.statistic, scaling: boxes.scaling,
        bins: boxes.bins, extremes: boxes.extremes, whisker: boxes.whisker };
    if (boxes.groups_off && boxes.groups_off.length) body.groups_off = boxes.groups_off;
    if (grouping.sets) body.sets = grouping.sets;
    return body;
}

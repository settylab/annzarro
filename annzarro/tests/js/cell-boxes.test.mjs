/**
 * The boxes of single cells in each group (panels/cell-gene/cell-boxes.js, utils/box-cells.js readPoints, utils/box-groups.js
 * groupCellsRequest; 0.9.1 swarm design 2 and 3.4), from ONE reply in both orientations: ticks and dodge, colours by gene name and by group,
 * the legends, Scale pooled over a gene's groups, the points, the readability counts, and the request.
 *
 * Run:  node --test annzarro/tests/js/cell-boxes.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { cellBoxItems, pooled, scaleOf, geneColours, CROWDED_PER_SLOT } = await import('../../../static/js/panels/cell-gene/cell-boxes.js');
const { summarize } = await import('../../../static/js/utils/box-summary.js');
const { readPoints, readBoxes, boxesRequest } = await import('../../../static/js/utils/box-cells.js');
const { groupCellsRequest, boxesOverGroups, SWARM_POINTS } = await import('../../../static/js/utils/box-groups.js');
const { cellsKind, splitBy, cleanArrangement } = await import('../../../static/js/panels/cell-gene/box-config.js');
const { boxFigure } = await import('../../../static/js/panels/cell-gene/draw-box.js');

// three groups of 4, 6 and 2 cells; two genes: A in a section "Markers", B beside it; and a one-row-section "Sig"
const GROUPS = [{ n: 4 }, { n: 6 }, { n: 2 }];
const VALUES = (f, g) => Array.from({ length: GROUPS[g].n }, (_, k) => f * 10 + g + k * 0.5);
const plan = {
    features: [{ key: 'A' }, { key: 'B' }, { key: 'S' }],
    rows: [{ kind: 'gene', section: 0, title: 'Markers', label: 'A', key: 'A' }, { kind: 'gene', section: 0, title: 'Markers', label: 'B', key: 'B' },
        { kind: 'empty', section: 1, title: 'Nothing', label: 'Nothing', key: null }, { kind: 'set', section: 2, title: 'Sig', label: 'Sig', key: 'S' }]
};
const reply = { over: 'group_cells', groups: GROUPS, boxes: [], features: plan.features.map(() => ({ status: 'ok' })) };
const records = [];
const offsets = [0];
const rowsAll = [];
const valuesAll = plan.features.map(() => []);
for (let g = 0; g < 3; g++) {
    for (let k = 0; k < GROUPS[g].n; k++) rowsAll.push(100 * g + k);
    offsets.push(rowsAll.length);
}
for (let f = 0; f < 3; f++) {
    for (let g = 0; g < 3; g++) {
        reply.boxes.push({ row: f, group: g });
        records.push(summarize(VALUES(f, g)));
        valuesAll[f].push(...VALUES(f, g));
    }
}
const points = { offsets: Uint32Array.from(offsets), rows: Uint32Array.from(rowsAll), values: Float32Array.from(valuesAll.flat()), total: rowsAll.length };
const groups = { names: ['B cells', 'T cells', 'NK'], colours: ['#111111', '#222222', null], rank: new Map([[0, 0], [1, 1], [2, 2]]) };
const make = (arrangement, over = {}) => cellBoxItems({ reply, records, points, plan, arrangement, scaling: 'none', groups, ...over });

test('Gene, over cells: a tick per group in a run per section, the genes side by side in their colours', () => {
    const { items, rows, legend, perSlot } = make('gene_cells');
    assert.equal(items.length, 3 * 2 + 3, 'two genes in each of three groups, then the one-row section: one box per group');
    assert.deepEqual(items.slice(0, 2).map((i) => [i.cluster, i.clusterLabel, i.dodge, i.label]), [
        ['0:0', 'B cells', { k: 0, m: 2 }, 'A · B cells'], ['0:0', 'B cells', { k: 1, m: 2 }, 'B · B cells']]);
    assert.deepEqual(items.map((i) => i.section.index), [0, 0, 0, 0, 0, 0, 2, 2, 2], 'a run of sections: the empty section has no box');
    assert.equal(perSlot, 2);
    assert.deepEqual(legend.entries.map((e) => e.label), ['A', 'B', 'Sig']);
    assert.equal(items[0].colour, items[2].colour, 'a gene keeps its color in every group');
    assert.notEqual(items[0].colour, items[1].colour);
    assert.equal(rows.length, items.length);
});

test('Group, over cells: a tick per gene, the groups side by side in the grouping\'s colours; one reply gives both', () => {
    const { items, legend, perSlot } = make('group_cells');
    assert.equal(items.length, 3 * 3);
    assert.deepEqual(items.slice(0, 3).map((i) => [i.cluster, i.clusterLabel, i.dodge.k, i.dodge.m, i.label]), [
        ['r0', 'A', 0, 3, 'B cells · A'], ['r0', 'A', 1, 3, 'T cells · A'], ['r0', 'A', 2, 3, 'NK · A']]);
    assert.deepEqual(items.slice(0, 2).map((i) => i.colour), ['#111111', '#222222'], 'the grouping\'s own colors');
    assert.ok(items[2].colour, 'a group with no color has the gap color');
    assert.equal(perSlot, 3);
    assert.deepEqual(legend.entries.map((e) => e.label), ['B cells', 'T cells', 'NK']);
    assert.equal(legend.kind, 'groups');
    assert.equal(make('gene_cells').items.length, 9, 'the same boxes either way round');
});

test('each box holds its group\'s sample, whole for a small group, with the gene\'s value at each cell', () => {
    const { items } = make('group_cells');
    const nk = items.find((i) => i.label === 'NK · A');
    assert.deepEqual(Array.from(nk.values), VALUES(0, 2));
    assert.equal(nk.drawn, 2);
    assert.equal(nk.count, 2);
    assert.equal(nk.pointName(1), 'cell 201');
    const swarm = boxFigure({ mode: 'swarm', boxes: 'group_cells', items, pixels: { width: 900, height: 600 } });
    assert.equal(swarm.data.find((t) => t.name === 'swarm points').y.length, 3 * 12);
});

test('Scale per gene pools the groups exactly, and the points follow it', () => {
    const pool = pooled(records.slice(0, 3));
    const all = [0, 1, 2].flatMap((g) => VALUES(0, g));
    const mean = all.reduce((a, b) => a + b, 0) / all.length;
    const sd = Math.sqrt(all.reduce((a, b) => a + (b - mean) ** 2, 0) / all.length);
    assert.ok(Math.abs(pool.mean - mean) < 1e-9 && Math.abs(pool.sd - sd) < 1e-9);
    assert.equal(pool.min, all.reduce((a, b) => Math.min(a, b), Infinity));
    assert.equal(scaleOf('none', pool), null);
    assert.equal(scaleOf('group', pool), null);
    const z = make('group_cells', { scaling: 'z_groups' });
    const a = z.items.filter((i) => i.label.endsWith('· A'));
    const zs = a.flatMap((i) => Array.from(i.values));
    assert.ok(Math.abs(zs.reduce((s, v) => s + v, 0) / zs.length) < 1e-5, 'a gene\'s z-scores over all its cells have mean 0');
    const lone = scaleOf('var', { n: 3, mean: 1, sd: 0, min: 1, max: 1 });
    assert.deepEqual(lone, { a: 0, b: 0 });
});

test('gene colors follow the name, in the order of first appearance in the stored rows, and a palette choice', () => {
    const a = geneColours(plan.rows);
    const flipped = geneColours([plan.rows[1], plan.rows[0], plan.rows[3]]);
    assert.equal(a.get('A'), flipped.get('B'), 'the colors come from the order of the rows, by name');
    assert.equal(a.size, 3);
    assert.notDeepEqual(geneColours(plan.rows, 'tol-bright'), a);
    assert.equal(CROWDED_PER_SLOT, 12);
});

test('readPoints and readBoxes read a group_cells reply', () => {
    const blocks = { point_offsets: points.offsets, point_rows: points.rows, point_values: points.values };
    assert.equal(readPoints(reply, blocks).total, 12);
    assert.equal(readPoints(reply, {}), null);
    assert.throws(() => readPoints(reply, { ...blocks, point_values: points.values.subarray(1) }), /points do not fit/);
    const head = { shape: 'boxes', over: 'group_cells', stats: ['n', 'n_no_value', 'n_zero', 'min', 'lower', 'q1', 'median', 'q3', 'upper', 'max', 'mean', 'sd', 'n_below', 'n_above'],
        bins: 16, extremes: 2, features: [{ status: 'ok' }, { status: 'missing' }], boxes: [{ row: 0, group: 0 }, { row: 1, group: 0 }] };
    const read = readBoxes(head, { box_stats: new Float64Array(28), box_hist: new Float64Array(32), box_extremes: new Float64Array(8) });
    assert.deepEqual(read.map((r) => r.status), ['ok', 'missing']);
});

test('the request: all swarms share one budget, a function of the plan; the same for the cells of everyone', () => {
    const one = groupCellsRequest({ plan: { features: [{ key: 'k', wire: { kind: 'gene', name: 'G', layer: 'X' } }] }, off: [['c:NK']] });
    assert.deepEqual(one.points, { max: SWARM_POINTS, budget: SWARM_POINTS, seed: 0 });
    assert.equal(one.over, 'group_cells');
    assert.deepEqual(one.groups_off, [['c:NK']]);
    const body = boxesOverGroups({ partitionings: [{ source: {} }], small: null, subset: 's' }, one);
    assert.equal(body.shape, 'boxes');
    assert.equal(body.over, 'group_cells');
    assert.deepEqual(body.points, one.points);
    assert.equal(boxesRequest({ features: [{ wire: { kind: 'gene' } }] }).points.budget, SWARM_POINTS);
    assert.notEqual(one.key, groupCellsRequest({ plan: { features: [{ key: 'k' }] }, off: [] }).key);
});

test('what a plot of single cells is, and Gene, over cells is split by the Groups when they are chosen', () => {
    const axis = { type: 'obs', key: 'cell_type' };
    assert.equal(cellsKind({ mode: 'box', boxes: 'gene_cells' }), 'all');
    assert.equal(cellsKind({ mode: 'swarm', boxes: 'gene_cells', cells: 'groups' }), 'groups');
    assert.equal(cellsKind({ mode: 'violin', boxes: 'group_cells' }), 'groups');
    assert.equal(cellsKind({ mode: 'dots', boxes: 'gene_cells' }), null);
    assert.equal(cellsKind({ mode: 'box', boxes: 'gene_groups' }), null);
    assert.equal(splitBy({ mode: 'box', boxes: 'gene_cells', cellAxis: axis }).cells, 'groups');
    assert.equal(splitBy({ mode: 'box', boxes: 'gene_cells', cellAxis: axis }, false).cells, undefined);
    assert.equal(splitBy({ mode: 'box', boxes: 'gene_cells' }).cells, undefined, 'a split needs Groups');
    assert.equal(splitBy({ mode: 'box', boxes: 'group_cells', cellAxis: axis, cells: 'groups' }).cells, undefined, 'only Gene, over cells has one');
    // a 0.9.0 link has no `cells`: it draws as it did; a bad value is dropped with a line
    const problems = [];
    const config = { boxes: 'gene_cells', cells: 'groups' };
    cleanArrangement({ boxes: 'gene_cells', cells: 'nope' }, config, problems);
    assert.equal('cells' in config, false);
    assert.equal(problems.length, 1);
    const kept = { boxes: 'group_cells', cells: 'groups' };
    cleanArrangement({ boxes: 'group_cells', cells: 'groups' }, kept, problems);
    assert.deepEqual(kept, { boxes: 'group_cells', cells: 'groups' });
});

/**
 * The rings of a pie (utils/factor-hierarchy.js): the nodes of each factor of a grouping, nested; the radii of the rings; the stored
 * fields cleaned. Pure: no figure here.
 *
 * Run:  node --test annzarro/tests/js/factor-hierarchy.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });
const H = await import('../../../static/js/utils/factor-hierarchy.js');
const { groupLevelId } = await import('../../../static/js/utils/level-id.js');

const view = (index, ordered, extra = {}) => ({ index, source: { type: 'obs', key: `f${index}` }, title: `F${index}`, levels: ordered, ordered, labelOf: (id) => id, colourOf: () => '#111111', ...extra });
const TYPES = ['c:A', 'c:B', 'c:C'];
const CONDS = ['c:ctl', 'c:trt'];
const VIEWS = [view(0, TYPES), view(1, CONDS)];
const leaf = (key, n, moments) => ({ id: groupLevelId(key), key, n, ...(moments ? { moments } : {}) });
const LEAVES = [
    leaf(['c:A', 'c:ctl'], 10), leaf(['c:A', 'c:trt'], 20), leaf(['c:B', 'c:ctl'], 30), leaf(['c:B', 'c:trt'], 5), leaf(['c:C', 'c:ctl'], 7)
];
const TOTAL = 72;
const ids = (nodes) => nodes.map((n) => n.id);
const sum = (nodes) => nodes.reduce((s, n) => s + n.n, 0);
const build = (extra = {}) => H.factorHierarchy({ leaves: LEAVES, views: VIEWS, path: [0, 1], ...extra });

test('every ring sums to the total, and a child\'s arc lies inside its parent\'s', () => {
    const h = build();
    assert.equal(h.total, TOTAL);
    assert.equal(h.rings.length, 2);
    for (const ring of h.rings) assert.equal(sum(ring.nodes), TOTAL);
    h.rings[1].nodes.forEach((node) => {
        const parent = h.rings[0].nodes[node.parent];
        assert.ok(node.from >= parent.from - 1e-12 && node.to <= parent.to + 1e-12, `${node.id} in ${parent.id}`);
    });
    assert.deepEqual(ids(h.rings[0].nodes), TYPES);
    assert.deepEqual(h.rings[0].nodes.map((n) => n.n), [30, 35, 7]);
    assert.deepEqual(ids(h.rings[1].nodes), ['c:ctl', 'c:trt', 'c:ctl', 'c:trt', 'c:ctl']);
    assert.deepEqual(h.rings[1].nodes.map((n) => n.parent), [0, 0, 1, 1, 2]);
    // every boundary of ring 1 is a boundary of ring 2 (and the turn is 0 to 1)
    const edges = (ring) => new Set(ring.nodes.flatMap((n) => [n.from, n.to]).map((x) => x.toFixed(9)));
    for (const e of edges(h.rings[0])) assert.ok(edges(h.rings[1]).has(e), `boundary ${e}`);
    assert.equal(h.rings[0].nodes[0].from, 0);
    assert.ok(Math.abs(h.rings[1].nodes.at(-1).to - 1) < 1e-12);
    assert.deepEqual(h.rings[1].nodes[1].path, ['c:A', 'c:trt']);
    assert.equal(new Set(h.rings[1].nodes.map((n) => n.key)).size, 5, 'a unique key for each node although "ctl" repeats under several parents');
    assert.equal(h.rings[0].view, VIEWS[0]);
});

test('siblings follow their factor\'s order, a level the order lacks next, other and no value last', () => {
    const views = [view(0, ['c:C', 'c:A', 'c:B']), VIEWS[1]];
    const leaves = [...LEAVES, leaf(['@na', 'c:ctl'], 4), leaf(['c:Z', 'c:ctl'], 1), leaf(['@other', 'c:trt'], 2)];
    const h = H.factorHierarchy({ leaves, views, path: [0, 1] });
    assert.deepEqual(ids(h.rings[0].nodes), ['c:C', 'c:A', 'c:B', 'c:Z', '@other', '@na']);
    assert.ok(h.rings[0].nodes.every((n) => n.kind === 'level'), 'a factor\'s own other and no value are ordinary nodes');
});

test('Sort by height sorts the siblings inside each parent, Reverse reverses them, in every ring', () => {
    const sorted = build({ sort: 'height' });
    assert.deepEqual(ids(sorted.rings[0].nodes), ['c:B', 'c:A', 'c:C']);
    // inside B (30 ctl, 5 trt) and A (10 ctl, 20 trt)
    assert.deepEqual(ids(sorted.rings[1].nodes), ['c:ctl', 'c:trt', 'c:trt', 'c:ctl', 'c:ctl']);
    assert.deepEqual(sorted.rings[1].nodes.map((n) => n.n), [30, 5, 20, 10, 7]);
    const reversed = build({ reverse: true });
    assert.deepEqual(ids(reversed.rings[0].nodes), ['c:C', 'c:B', 'c:A']);
    assert.deepEqual(reversed.rings[1].nodes.map((n) => n.n), [7, 5, 30, 20, 10]);
    for (const h of [sorted, reversed]) for (const ring of h.rings) assert.equal(sum(ring.nodes), TOTAL);
});

test('children thinner than the smallest share of the whole pie collect per parent into one grey node that is not split further, whole-depth outwards', () => {
    const many = Array.from({ length: 14 }, (_, i) => `c:T${String(i).padStart(2, '0')}`);
    const views = [view(0, many), VIEWS[1]];
    // twelve even types and two slivers (0.1% of the pie each)
    const leaves = many.flatMap((t, i) => (i < 12 ? [leaf([t, 'c:ctl'], 1000), leaf([t, 'c:trt'], 100)] : [leaf([t, 'c:ctl'], 6), leaf([t, 'c:trt'], 6)]));
    const h = H.factorHierarchy({ leaves, views, path: [0, 1] });
    const ring0 = h.rings[0].nodes;
    assert.equal(ring0.length, 13);
    const other = ring0.at(-1);
    assert.equal(other.kind, 'collected');
    assert.equal(other.id, '@other');
    assert.equal(other.levels, 2, 'the number of levels it holds');
    assert.deepEqual(ids(ring0.slice(0, 12)), many.slice(0, 12), 'the others, in their order');
    assert.equal(other.n, 24);
    // the next ring has the same arc for it, once, and no split of it
    const out = h.rings[1].nodes.filter((n) => n.parent === 12);
    assert.equal(out.length, 1);
    assert.equal(out[0].kind, 'collected');
    assert.equal(out[0].from, other.from);
    assert.equal(out[0].to, other.to);
    assert.equal(out[0].carried, true);
    assert.equal(h.rings[0].nodes.some((n) => n.carried), false);
    for (const ring of h.rings) assert.equal(sum(ring.nodes), h.total);
    // a lone thin child is kept: "other" for one level says less than the level
    const lone = H.factorHierarchy({ leaves: leaves.slice(0, 24).concat([leaf([many[12], 'c:ctl'], 6)]), views, path: [0, 1] });
    assert.equal(lone.rings[0].nodes.some((n) => n.kind === 'collected'), false);
    // Smallest slice 0 collects nothing
    assert.equal(H.factorHierarchy({ leaves, views, path: [0, 1], collect: { minShare: 0, max: null } }).rings[0].nodes.length, 14);
});

test('the share is of the whole pie in every ring: a child that is 30% of a 2% parent is collected, a 4% child of a large parent is not', () => {
    const views = [view(0, ['c:small', 'c:big']), view(1, ['c:a', 'c:b', 'c:c', 'c:d'])];
    const leaves = [leaf(['c:small', 'c:a'], 2), leaf(['c:small', 'c:b'], 3), leaf(['c:small', 'c:c'], 0),
        leaf(['c:big', 'c:a'], 960), leaf(['c:big', 'c:b'], 40), leaf(['c:big', 'c:c'], 3), leaf(['c:big', 'c:d'], 2)];
    const h = H.factorHierarchy({ leaves, views, path: [0, 1] });
    const under = (parent) => h.rings[1].nodes.filter((n) => n.parent === parent).map((n) => [n.kind, n.id, n.n]);
    assert.deepEqual(under(0), [['collected', '@other', 5]], 'the tiny parent: both children are slivers of the whole, and they are one other');
    assert.deepEqual(under(1), [['level', 'c:a', 960], ['level', 'c:b', 40], ['collected', '@other', 5]]);
});

test('Most slices caps the children of each parent past the share; a ring whose factor is binned merges its thin neighbors where they are and collects none', () => {
    const conds = view(1, ['c:ctl', 'c:trt', 'c:x']);
    const many = Array.from({ length: 6 }, (_, i) => `c:T${i}`);
    const leaves = many.flatMap((t, i) => [leaf([t, 'c:ctl'], 100 - i), leaf([t, 'c:trt'], 5), leaf([t, 'c:x'], 1)]);
    const capped = H.factorHierarchy({ leaves, views: [view(0, many), conds], path: [0, 1], collect: { minShare: 0, max: 1 } });
    assert.deepEqual(capped.rings[1].nodes.filter((n) => n.parent === 0).map((n) => [n.kind, n.id, n.n]), [['level', 'c:ctl', 100], ['collected', '@other', 6]], 'the smallest past the cap');
    const two = H.factorHierarchy({ leaves: leaves.filter((l) => l.key[1] !== 'c:x'), views: [view(0, many), conds], path: [0, 1], collect: { minShare: 0, max: 1 } });
    assert.equal(two.rings[1].nodes.filter((n) => n.parent === 0).some((n) => n.kind === 'collected'), false, 'one level past the cap is kept: "other" for one level says less than the level');
    const bins = Array.from({ length: 10 }, (_, i) => `bin:${i}`);
    const sizes = [300, 2, 2, 2, 300, 2, 300, 2, 2, 90];
    const bleaves = bins.flatMap((b, i) => [leaf([b, 'c:ctl'], sizes[i]), leaf([b, 'c:trt'], 0)]);
    const binned = H.factorHierarchy({ leaves: bleaves, views: [view(0, bins, { binned: true }), VIEWS[1]], path: [0, 1] });
    const ring = binned.rings[0].nodes;
    assert.deepEqual(ring.map((n) => [n.id, n.n, n.merged || null]), [['bin:0', 300, null], ['bin:1', 6, ['bin:1', 'bin:2', 'bin:3']], ['bin:4', 300, null], ['bin:5', 2, null], ['bin:6', 300, null],
        ['bin:7', 4, ['bin:7', 'bin:8']], ['bin:9', 90, null]], 'runs of thin bins are one node at the first one\'s place; a thin bin alone stays');
    assert.equal(ring.some((n) => n.kind === 'collected'), false);
    for (const r of binned.rings) assert.equal(sum(r.nodes), binned.total);
});

test('the small group, the plot\'s other and no value are whole-depth sectors, last, the same arc in every ring', () => {
    const leaves = [...LEAVES, leaf(['@small'], 3), { id: '@other', key: null, n: 2 }, { id: 'g:["@na"]', key: ['@na'], n: 1 }];
    const h = H.factorHierarchy({ leaves, views: VIEWS, path: [0, 1] });
    for (const ring of h.rings) {
        assert.equal(sum(ring.nodes), TOTAL + 6);
        const tail = ring.nodes.slice(-3);
        assert.deepEqual(tail.map((n) => n.kind), ['whole', 'whole', 'whole']);
    }
    assert.deepEqual(ids(h.rings[0].nodes.slice(-3)), [groupLevelId(['@small']), '@other', 'g:["@na"]']);
    const [a, b] = [h.rings[0].nodes.at(-3), h.rings[1].nodes.at(-3)];
    assert.equal(a.from, b.from);
    assert.equal(a.to, b.to);
    assert.equal(a.carried, undefined);
    assert.equal(b.carried, true, 'named once, on the outer ring');
    assert.equal(b.parent, h.rings[0].nodes.length - 3);
});

test('a subset of the factors and a reordered path merge the groups', () => {
    const only = H.factorHierarchy({ leaves: LEAVES, views: VIEWS, path: [1] });
    assert.equal(only.rings.length, 1);
    assert.deepEqual(only.rings[0].nodes.map((n) => [n.id, n.n]), [['c:ctl', 47], ['c:trt', 25]]);
    const swapped = H.factorHierarchy({ leaves: LEAVES, views: VIEWS, path: [1, 0] });
    assert.deepEqual(swapped.rings[0].view, VIEWS[1]);
    assert.deepEqual(swapped.rings[1].nodes.map((n) => [n.id, n.n, n.parent]), [['c:A', 10, 0], ['c:B', 30, 0], ['c:C', 7, 0], ['c:A', 20, 1], ['c:B', 5, 1]]);
});

test('moments are the sums of the groups\'', () => {
    const leaves = LEAVES.map((l, i) => ({ ...l, moments: [l.n, i + 1, 2 * (i + 1), 0, 0] }));
    const h = H.factorHierarchy({ leaves, views: VIEWS, path: [0, 1] });
    assert.deepEqual(Array.from(h.rings[0].nodes[0].moments), [30, 3, 6, 0, 0]);
    assert.deepEqual(Array.from(h.rings[1].nodes[1].moments), [20, 2, 4, 0, 0]);
    assert.equal(build().rings[0].nodes[0].moments, null);
});

test('a group with no cell has no slice', () => {
    const h = H.factorHierarchy({ leaves: [...LEAVES, leaf(['c:C', 'c:trt'], 0)], views: VIEWS, path: [0, 1] });
    assert.equal(h.rings[1].nodes.length, 5);
});

test('the groups ring, every factor a ring: it repeats the last ring\'s arcs one to one, in the groups\' ids', () => {
    const h = build({ groups: { order: LEAVES.map((l) => l.id) } });
    assert.equal(h.rings.length, 3);
    assert.equal(h.rings[2].view, null);
    const [last, groups] = [h.rings[1].nodes, h.rings[2].nodes];
    assert.equal(groups.length, last.length);
    groups.forEach((g, i) => {
        assert.equal(g.kind, 'group');
        assert.equal(g.id, LEAVES[i].id);
        assert.equal(g.parent, i);
        assert.equal(g.from, last[i].from);
        assert.equal(g.to, last[i].to);
        assert.deepEqual(g.leaves, last[i].leaves);
    });
    assert.equal(sum(groups), TOTAL);
});

test('the groups ring, a subset of the factors: each parent splits into its groups in the grouping\'s order, whole-depth sectors pass through', () => {
    const order = [LEAVES[1], LEAVES[0], LEAVES[3], LEAVES[2], LEAVES[4]].map((l) => l.id);
    const leaves = [...LEAVES, leaf(['@small'], 3)];
    const h = H.factorHierarchy({ leaves, views: VIEWS, path: [0], groups: { order } });
    assert.equal(h.rings.length, 2);
    assert.deepEqual(h.rings[1].nodes.map((n) => [n.kind, n.id, n.parent]), [
        ['group', LEAVES[1].id, 0], ['group', LEAVES[0].id, 0], ['group', LEAVES[3].id, 1], ['group', LEAVES[2].id, 1], ['group', LEAVES[4].id, 2],
        ['whole', groupLevelId(['@small']), 3]
    ]);
    assert.equal(h.rings[1].nodes.at(-1).carried, true);
    for (const ring of h.rings) assert.equal(sum(ring.nodes), TOTAL + 3);
    // Sort by height acts on it as on any ring
    const sorted = H.factorHierarchy({ leaves, views: VIEWS, path: [0], groups: { order }, sort: 'height' });
    assert.deepEqual(sorted.rings[1].nodes.slice(0, 2).map((n) => n.n), [30, 5], 'inside B');
});

test('pathOf matches the stored factors by source, drops one the grouping lacks and counts it', () => {
    const f = (key) => ({ type: 'obs', key });
    assert.deepEqual(H.pathOf(null, VIEWS), { path: [0, 1], missing: 0 });
    assert.deepEqual(H.pathOf([f('f1'), f('f0')], VIEWS), { path: [1, 0], missing: 0 });
    assert.deepEqual(H.pathOf([f('f1')], VIEWS), { path: [1], missing: 0 });
    assert.deepEqual(H.pathOf([f('f1'), f('gone')], VIEWS), { path: [1], missing: 1 });
    assert.deepEqual(H.pathOf([f('gone')], VIEWS), { path: [0, 1], missing: 1 }, 'with none matched every factor is a ring');
    assert.deepEqual(H.pathOf([f('f0'), f('f0')], VIEWS), { path: [0], missing: 1 }, 'a source is matched once');
    assert.deepEqual(H.pathOf([], VIEWS), { path: [0, 1], missing: 0 });
});

const near = (got, want) => assert.equal(got.length, want.length) || got.forEach((r, i) => r.forEach((v, j) => assert.ok(Math.abs(v - want[i][j]) < 0.006, `${JSON.stringify(got)} vs ${JSON.stringify(want)}`)));

test('ringRadii: the examples of the design, and one ring', () => {
    near(H.ringRadii(3, {}), [[0, 0.333], [0.333, 0.667], [0.667, 1]]);
    near(H.ringRadii(3, { hole: true, holeSize: 0.5, ratio: 1 }), [[0.5, 0.667], [0.667, 0.833], [0.833, 1]]);
    near(H.ringRadii(3, { ratio: 0.5 }), [[0, 0.571], [0.571, 0.857], [0.857, 1]]);
    near(H.ringRadii(3, { gap: 0.03 }), [[0, 0.323], [0.323, 0.647], [0.677, 1]]);
    near(H.ringRadii(1, {}), [[0, 1]]);
    near(H.ringRadii(1, { hole: true, holeSize: 0.5 }), [[0.5, 1]]);
    // the gap moves only the last ring's inner radius and takes its share off every ring
    const flat = H.ringRadii(3, {});
    const gapped = H.ringRadii(3, { gap: 0.1 });
    assert.ok(gapped[0][1] < flat[0][1] && gapped[1][1] < flat[1][1]);
    assert.ok(Math.abs(gapped[2][0] - gapped[1][1] - 0.1) < 1e-12);
    assert.equal(gapped[2][1], 1);
    assert.equal(gapped[1][0], gapped[0][1], 'rings touch');
    assert.deepEqual(H.ringRadii(0, {}), []);
});

test('ringsOf cleans the stored fields to their defaults', () => {
    assert.deepEqual(H.ringsOf({}), { on: false, groups: false, factors: null, ratio: 1, gap: 0.03, legend: true, holeSize: 0.5 });
    assert.deepEqual(H.ringsOf({ rings: { by: 'factors' } }).on, true);
    assert.equal(H.ringsOf({ rings: { groups: true } }).groups, false, 'a groups ring needs rings');
    assert.equal(H.ringsOf({ rings: { by: 'factors', groups: true } }).groups, true);
    assert.equal(H.ringsOf({ rings: { by: 'nonsense' } }).on, false);
    assert.equal(H.ringsOf({ rings: { by: 'factors', ratio: 2 } }).ratio, 2);
    assert.equal(H.ringsOf({ rings: { by: 'factors', ratio: 100 } }).ratio, 4);
    assert.equal(H.ringsOf({ rings: { by: 'factors', ratio: 'x' } }).ratio, 1);
    assert.equal(H.ringsOf({ rings: { by: 'factors', ratio: -3 } }).ratio, 0.25);
    assert.equal(H.ringsOf({ rings: { by: 'factors', gap: 0 } }).gap, 0);
    assert.equal(H.ringsOf({ rings: { by: 'factors', gap: 50 } }).gap, 0.1);
    assert.equal(H.ringsOf({ rings: { by: 'factors', gap: 'a' } }).gap, 0.03);
    assert.equal(H.ringsOf({ rings: { by: 'factors', legend: false } }).legend, false);
    assert.equal(H.ringsOf({ rings: { by: 'factors', legend: 'no' } }).legend, true);
    assert.equal(H.ringsOf({ hole: 30 }).holeSize, 0.3);
    assert.equal(H.ringsOf({ hole: 5 }).holeSize, 0.1);
    assert.equal(H.ringsOf({ hole: 99 }).holeSize, 0.9);
    assert.equal(H.ringsOf({ hole: 'x' }).holeSize, 0.5);
    const sources = [{ type: 'obs', key: 'a' }];
    assert.deepEqual(H.ringsOf({ rings: { by: 'factors', factors: sources } }).factors, sources);
    assert.equal(H.ringsOf({ rings: { by: 'factors', factors: 'a' } }).factors, null);
    assert.equal(H.ringsOf(null).on, false);
    assert.equal(H.ringsOf({ rings: 'x' }).on, false);
});

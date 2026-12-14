/**
 * Group order (static/js/utils/grouping-order.js, order-schema.js; category-order-082.md 2 and 8.4): the stored form,
 * the order of the groups with the empty groups the grouping knows, the factor rules, Add group, Freeze, Drop, the bulk
 * resets, the moves, and the status of every state. Pure; the reply is built by hand.
 *
 * Run:  node --test annzarro/tests/js/grouping-order.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const O = await import('../../../static/js/utils/grouping-order.js');
const { normalizeGrouping, groupNames, generatedGroupNames, groupingHasher, serverRequest, normalizePartitioning, keyNamer } =
    await import('../../../static/js/utils/cell-grouping.js');
const { groupingColours, NO_COLOUR } = await import('../../../static/js/utils/grouping-colours.js');
const { canonLabel, groupLevelId } = await import('../../../static/js/utils/level-id.js');
const vectors = JSON.parse(fs.readFileSync(path.join(here, '..', 'data', 'level_id_vectors.json'), 'utf8'));

const obs = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });
const recipeOf = (raw) => normalizeGrouping({ version: 1, ...raw }).recipe;
const c = (name) => `c:${name}`;
const TYPES = ['B', 'T', 'NK', 'Mono'];

/** A reading by hand: parts `{levels, counts?, categories?, order?}`, groups `[key, n]`. */
function reading(parts, groups) {
    return { partitionings: parts.map((p) => ({ counts: p.counts || p.levels.map(() => null), ...p })),
        groups: groups.map(([key, n]) => ({ key, n })) };
}
/** The order of a recipe over a reading, made the way the seam makes it. */
function orderOf(raw, parts, groups) {
    const recipe = recipeOf(raw);
    const rd = reading(parts, groups);
    const generated = generatedGroupNames(recipe, rd);
    const names = groupNames(recipe, rd);
    const got = groupingColours(recipe, rd, generated);
    const colours = { factors: got.factors, groups: got.groups };
    return { recipe, rd, names, generated, ord: O.groupingOrder(recipe, rd, names, { generated, colours }) };
}
const oneFactor = (order, counts = [50, 40, 30, 20], extra = {}, parts = {}) => {
    const levels = TYPES.map(c);
    return orderOf({ partitionings: [obs('cell_type', extra)], ...(order ? { order } : {}) },
        [{ levels, counts, ...parts }], levels.map((id, i) => [[id], counts[i]]));
};
const namesIn = (ord) => ord.all.map((g) => g.name);
const keysIn = (ord) => ord.all.map((g) => g.key.join(','));
const noProblem = (raw) => {
    const r = normalizeGrouping({ version: 1, ...raw });
    assert.deepEqual(r.problems, []);
    return r.recipe;
};

// ============================================================================================ the stored form

test('normalizeOrder: a list, a rule, reverse; the default stores nothing; unknown fields and an unknown rule stay', () => {
    const bad = [];
    const n = (raw) => O.normalizeOrder(raw, (field, reason) => bad.push([field, reason]));
    assert.deepEqual(n({ keys: [['c:a'], ['c:b', 'bin:0']] }), { keys: [['c:a'], ['c:b', 'bin:0']] });
    assert.deepEqual(n({ by: 'size' }), { by: 'size' });
    assert.deepEqual(n({ by: 'size', reverse: true }), { by: 'size', reverse: true });
    assert.deepEqual(n({ reverse: true }), { reverse: true });
    assert.equal(n({}), null);
    assert.equal(n({ reverse: false }), null);
    assert.equal(n({ keys: [] }), null);
    assert.deepEqual(n({ by: 'future', mystery: 1 }), { by: 'future', mystery: 1 });
    assert.deepEqual(bad, []);
});

test('normalizeOrder: one active order, keys win; bad parts are dropped and reported; each key once; the small group has no key', () => {
    const bad = [];
    const n = (raw) => O.normalizeOrder(raw, (field, reason) => bad.push([field, reason]));
    assert.deepEqual(n({ keys: [['c:a']], by: 'size', reverse: true }), { keys: [['c:a']] });
    assert.deepEqual(bad.map((b) => b[1]), ['bad_order']);
    bad.length = 0;
    assert.deepEqual(n({ keys: [['c:a'], ['c:a'], ['@small'], 'x', [], [1], ['c:b']] }), { keys: [['c:a'], ['c:b']] });
    assert.equal(bad.length, 4, 'the small key, a string, an empty list and a number are each reported; a repeat is not');
    bad.length = 0;
    assert.equal(n('size'), null);
    assert.deepEqual(bad, [['order', 'bad_order']]);
});

test('the list is cut at the group limit and reported', async () => {
    const { limit } = await import('../../../static/js/utils/limits.js');
    const cap = limit('groups');
    const keys = Array.from({ length: cap + 5 }, (_, i) => [`c:${i}`]);
    const bad = [];
    const out = O.normalizeOrder({ keys }, (f, r) => bad.push([f, r]));
    assert.equal(out.keys.length, cap);
    assert.equal(bad.length, 1);
});

test('a recipe: order and a factor rule are normalised; keys on a factor and any rule on a bin are dropped and reported', () => {
    const r = normalizeGrouping({ version: 1, order: { by: 'name' }, partitionings: [
        obs('a', { order: { by: 'size', reverse: true } }),
        obs('b', { order: { keys: [['c:x']] } }),
        { source: { type: 'obs', key: 'c' }, binning: { method: 'equal_count', bins: 3 }, order: { reverse: true } }] });
    assert.deepEqual(r.recipe.order, { by: 'name' });
    assert.deepEqual(r.recipe.partitionings[0].order, { by: 'size', reverse: true });
    assert.equal('order' in r.recipe.partitionings[1], false);
    assert.equal('order' in r.recipe.partitionings[2], false);
    assert.equal(r.problems.filter((p) => p.reason === 'bad_order').length, 2);
    // normalising what was stored changes nothing
    assert.deepEqual(normalizeGrouping(r.recipe).recipe, r.recipe);
    assert.deepEqual(normalizeGrouping(r.recipe).problems, []);
});

test('a count plot input is a partitioning: an order on it is an unknown field, kept and ignored', () => {
    const { partitioning, problems } = normalizePartitioning({ source: { type: 'obs', key: 'a' }, order: { keys: [['c:x']] } });
    assert.deepEqual(partitioning.order, { keys: [['c:x']] });
    assert.deepEqual(problems, []);
});

test('order is a display field: no order and no rule changes the hash or the request', () => {
    const plain = noProblem({ partitionings: [obs('a'), obs('b')] });
    const ordered = noProblem({ partitionings: [obs('a', { order: { by: 'name' } }), obs('b')], order: { keys: [['c:x', 'c:y']] } });
    assert.equal(groupingHasher(plain)(plain), groupingHasher(ordered)(ordered));
    assert.deepEqual(serverRequest(plain, {}, { codes: true }), serverRequest(ordered, {}, { codes: true }));
    const reversed = noProblem({ partitionings: [obs('a'), obs('b')], order: { by: 'size', reverse: true } });
    assert.equal(groupingHasher(plain)(plain), groupingHasher(reversed)(reversed));
});

/** The 0.8.1 hash of a recipe, with `"edges_from":"shown"` read as `"all"` where the raw binning named no population. */
function movedToAllCells(r) {
    const parts = (r.raw && Array.isArray(r.raw.partitionings) && r.raw.partitionings) || [];
    const unnamed = parts.filter((p) => p && p.binning && p.binning.edges_from === undefined && p.binning.method !== 'manual' && p.binning.method !== 'categories');
    let hash = r.hash;
    for (let i = 0; i < unnamed.length; i++) hash = hash.replace('"edges_from":"shown"', '"edges_from":"all"');
    return hash;
}

test('0.8.1 recipes normalise byte for byte as before, with the same problems and the same hash', () => {
    const doc = JSON.parse(fs.readFileSync(path.join(here, '..', 'data', 'recipes_081.json'), 'utf8'));
    assert.ok(doc.recipes.length >= 8);
    for (const r of doc.recipes) {
        const now = normalizeGrouping(r.raw === null ? undefined : r.raw);
        assert.equal(JSON.stringify(now.recipe), r.normalized, r.name);
        assert.deepEqual(now.problems, r.problems, r.name);
        // The one decided change (design "Edges from"): a binning with no edges_from means all cells now, where 0.8.1
        // meant the cells shown. The fixture is never regenerated; its hash is mapped through that change, for a raw
        // recipe that names no edges_from and a method that has edges.
        if (r.hash) assert.equal(groupingHasher(now.recipe)(now.recipe), movedToAllCells(r), r.name);
    }
});

test('a group override records its key; keep is read and not written; an entry with a key stays, one with neither key, label nor colour goes', () => {
    const r = noProblem({ partitionings: [obs('a')], groupOverrides: [
        { name: 'B', key: ['c:B'], label: 'b cells' },
        { name: 'T', key: ['c:T'] },
        { name: 'NK', key: ['c:NK'], keep: true },
        { name: 'Mono', color: '#112233' },
        { name: 'Empty' }] });
    assert.deepEqual(r.groupOverrides.map((o) => o.name), ['B', 'T', 'NK', 'Mono'], 'a key-only entry is a custom group; the entry with nothing goes');
    assert.deepEqual(r.groupOverrides[0].key, ['c:B']);
    assert.ok(r.groupOverrides.every((o) => !('keep' in o)), 'keep is never written');
    assert.deepEqual(r.groupOverrides[2], { name: 'NK', key: ['c:NK'] });
});

test('group overrides: a bad key is reported; any keep is accepted silently; two entries for one key are one, the last wins', () => {
    const r = normalizeGrouping({ version: 1, partitionings: [obs('a')], groupOverrides: [
        { name: 'A', label: 'a', key: 'c:A' },
        { name: 'B', label: 'b', keep: 'yes', key: ['c:B'] },
        { name: 'B2', label: 'b2', keep: false, key: ['c:B'] },
        { name: 'C', label: 'c', keep: true, key: ['c:C'] },
        { name: 'C2', label: 'c2', key: ['c:C'] },
        { name: 'N', label: 'by name', keep: true },
        { name: 'N', label: 'by name, later' }] });
    assert.deepEqual(r.recipe.groupOverrides.map((o) => [o.name, o.label]), [['A', 'a'], ['B2', 'b2'], ['C2', 'c2'], ['N', 'by name, later']]);
    assert.deepEqual(r.problems.map((p) => p.reason), ['bad_group_overrides'], 'only the bad key is reported');
    assert.ok(r.recipe.groupOverrides.every((o) => !('keep' in o)));
});

test('a link of an earlier 0.8.2 build (keep: true) loads the same groups, names, colors and places, as custom; freezing asks for nothing', () => {
    const levels = ['c:A', 'c:B'];
    const old = { partitionings: [obs('x')], order: { keys: [['c:Gone'], ['c:B']] },
        groupOverrides: [{ name: 'Gone', key: ['c:Gone'], keep: true, label: 'Gone group', color: '#112233' }, { name: 'A', key: ['c:A'], keep: true, label: 'Alpha' }] };
    const now = orderOf({ ...old, groupOverrides: old.groupOverrides.map((o) => Object.fromEntries(Object.entries(o).filter(([k]) => k !== 'keep'))) }, [{ levels }], [[['c:A'], 4], [['c:B'], 3]]);
    const was = orderOf(old, [{ levels }], [[['c:A'], 4], [['c:B'], 3]]);
    const view = (o) => o.ord.all.map((g) => [g.key.join(), g.name, g.colour, g.index, g.n]);
    assert.deepEqual(view(was), view(now), 'the same groups, names, colors and places as an entry without the flag');
    // Gone and A are custom through their entries; B sits in its natural place after the list is read as anchors, so it is not moved
    assert.deepEqual(was.ord.all.map((g) => g.origin), ['custom', 'derived', 'custom']);
    assert.ok(was.recipe.groupOverrides.every((o) => !('keep' in o)), 'the flag is dropped on the way in, so the next save loses it');
    // Freeze (and anything written for the groups) is a display field: the hash and the request do not change
    const { recipe, ord } = oneFactor(null);
    const frozen = noProblem(O.applyPatch(recipe, O.freezeAll(recipe, ord).patch));
    assert.equal(groupingHasher(recipe)(recipe), groupingHasher(frozen)(frozen));
    assert.deepEqual(serverRequest(recipe, {}, { codes: true }), serverRequest(frozen, {}, { codes: true }));
});

// ============================================================================================ the order of groups

test('no order: the reply\'s order, the identity permutation', () => {
    const { ord, rd } = oneFactor(null);
    assert.deepEqual([...ord.groups], [0, 1, 2, 3]);
    assert.deepEqual([...ord.rank], [0, 1, 2, 3]);
    assert.deepEqual(ord.all.map((g) => g.key), rd.groups.map((g) => g.key));
    assert.equal(ord.status.state, 'default');
    assert.deepEqual(ord.levels, [TYPES.map(c)]);
});

test('a legacy list (order.keys, read as anchors): the listed groups that are present in list order, then the rest in default order; a partial list is valid', () => {
    const { ord } = oneFactor({ keys: [['c:NK'], ['c:B']] });
    assert.deepEqual(keysIn(ord).slice(0, 4), ['c:NK', 'c:B', 'c:T', 'c:Mono']);
    assert.deepEqual([...ord.groups], [2, 0, 1, 3]);
    assert.deepEqual([...ord.rank], [1, 2, 0, 3], 'the rank is the inverse: rank[reply index] is the display position');
    for (let i = 0; i < 4; i++) assert.equal(ord.groups[ord.rank[i]], i);
});

test('the collected small group is last, always, and cannot be listed', () => {
    const levels = TYPES.map(c);
    const groups = [...levels.map((id, i) => [[id], 50 - i]), [['@small'], 3]];
    for (const order of [null, { keys: [['c:Mono'], ['c:B']] }, { by: 'size', reverse: true }, { reverse: true }, { by: 'name' }]) {
        const { ord } = orderOf({ partitionings: [obs('cell_type')], ...(order ? { order } : {}) }, [{ levels }], groups);
        assert.deepEqual(ord.all[ord.all.length - 1].key, ['@small'], JSON.stringify(order));
        assert.equal(ord.all[ord.all.length - 1].small, true);
    }
});

test('by size: most cells first, ties in default order, follows the counts; reverse: fewest first', () => {
    const levels = TYPES.map(c);
    const run = (counts, reverse) => orderOf({ partitionings: [obs('cell_type')], order: reverse ? { by: 'size', reverse: true } : { by: 'size' } },
        [{ levels }], levels.map((id, i) => [[id], counts[i]])).ord;
    assert.deepEqual(keysIn(run([10, 40, 40, 5])), ['c:T', 'c:NK', 'c:B', 'c:Mono']);
    assert.deepEqual(keysIn(run([10, 40, 40, 5], true)), ['c:Mono', 'c:B', 'c:T', 'c:NK']);
    // the counts changed, the recipe did not: another order
    assert.deepEqual(keysIn(run([1, 2, 3, 4])), ['c:Mono', 'c:NK', 'c:T', 'c:B']);
    assert.equal(run([10, 40, 40, 5]).status.state, 'size');
    assert.equal(run([10, 40, 40, 5], true).status.reverse, true);
});

test('by name: the natural order of the shown names, T2 before T10, case ignored; renames count', () => {
    const levels = ['c:T10', 'c:t2', 'c:T1', 'c:B'];
    const { ord } = orderOf({ partitionings: [obs('x', { labels: { 'c:B': 'Zeta' } })], order: { by: 'name' } }, [{ levels }],
        levels.map((id) => [[id], 5]));
    assert.deepEqual(namesIn(ord), ['T1', 't2', 'T10', 'Zeta']);
    const rev = orderOf({ partitionings: [obs('x')], order: { by: 'name', reverse: true } }, [{ levels }], levels.map((id) => [[id], 5])).ord;
    assert.deepEqual(namesIn(rev), ['T10', 't2', 'T1', 'B']);
});

test('reverse alone: the default order backwards', () => {
    const { ord } = oneFactor({ reverse: true });
    assert.deepEqual(keysIn(ord), ['c:Mono', 'c:NK', 'c:T', 'c:B']);
    assert.equal(ord.status.state, 'reversed');
});

test('an unknown rule reads as the default order and is kept', () => {
    const { ord, recipe } = oneFactor({ by: 'tomorrow', reverse: true });
    assert.deepEqual(keysIn(ord), ['c:B', 'c:T', 'c:NK', 'c:Mono']);
    assert.equal(ord.status.state, 'unknown');
    assert.deepEqual(recipe.order, { by: 'tomorrow', reverse: true });
});

// ============================================================================================ empty groups

const BINS = ['bin:0', 'bin:1', 'bin:2'];

test('empty groups: the unused levels of a one-factor grouping, in their place, with 0 cells', () => {
    const levels = ['c:A', 'c:B', 'c:C', '@other'];
    const { ord } = orderOf({ partitionings: [obs('x')] }, [{ levels, categories: ['c:A', 'c:B', 'c:C'] }], [[['c:A'], 5], [['c:C'], 2], [['@other'], 1]]);
    assert.deepEqual(keysIn(ord), ['c:A', 'c:B', 'c:C', '@other']);
    const b = ord.all[1];
    assert.equal(b.index, -1);
    assert.equal(b.n, 0);
    assert.equal(b.name, 'B');
    assert.equal(b.origin, 'derived');
    assert.deepEqual([...ord.groups], [0, 1, 2], 'the groups with cells only');
    assert.equal(ord.status.empty, 1);
});

test('empty groups: a level the data lacks, named by a rename, a colour, an order key or a group setting; one entry per key', () => {
    const levels = ['c:A'];
    const { ord } = orderOf({ partitionings: [obs('x', { labels: { 'c:Gone': 'Gone cells' }, colors: { overrides: { 'c:Hue': '#aa0000' } } })],
        order: { keys: [['c:Listed'], ['c:A']] },
        groupOverrides: [{ name: 'Added', key: ['c:Added'], label: 'Added group', color: '#00aa00' }, { name: 'Gone cells', key: ['c:Gone'], color: '#0000aa' }] },
    [{ levels, categories: ['c:A'] }], [[['c:A'], 5]]);
    const by = Object.fromEntries(ord.all.map((g) => [g.key[0], g]));
    assert.deepEqual(Object.keys(by).sort(), ['c:A', 'c:Added', 'c:Gone', 'c:Hue', 'c:Listed']);
    assert.equal(by['c:Listed'].name, 'Listed', 'a level the data lacks is named from its id');
    assert.equal(by['c:Gone'].name, 'Gone cells');
    assert.equal(by['c:Gone'].colour, '#0000aa');
    assert.equal(by['c:Hue'].colour, '#aa0000', 'a level colour override covers an absent level');
    assert.equal(by['c:Added'].name, 'Added group');
    assert.equal(by['c:Added'].origin, 'custom');
    assert.equal(by['c:Listed'].colour, null);
    assert.equal(ord.all.filter((g) => g.index < 0).length, 4);
    assert.equal(keysIn(ord).indexOf('c:Listed') < keysIn(ord).indexOf('c:A'), true, 'the saved place');
});

test('empty groups are one state whatever the reason, and the names of real groups do not move', () => {
    const levels = ['c:A', 'c:B'];
    const base = orderOf({ partitionings: [obs('x')] }, [{ levels }], [[['c:A'], 5], [['c:B'], 4]]);
    const withEmpty = orderOf({ partitionings: [obs('x')], order: { keys: [['c:Z']] }, groupOverrides: [{ name: 'A', label: 'Z', color: '#112233' }] },
        [{ levels }], [[['c:A'], 5], [['c:B'], 4]]);
    assert.deepEqual(base.names, ['A', 'B']);
    assert.deepEqual(withEmpty.names, ['Z', 'B'], 'the real group has the setting');
    const z = withEmpty.ord.all.find((g) => g.key[0] === 'c:Z');
    assert.equal(z.name, 'Z (2)', 'an empty group is named after the real ones, so no real name gains a suffix');
    assert.deepEqual(Object.keys(z).filter((k) => k === 'state'), []);
});

test('empty groups are left out: reserved ids, the small group, unticked levels, and several-factor products', () => {
    const levels = ['c:A', '@other', '@na'];
    const parts = [{ levels, categories: ['c:A', 'c:Unticked'] }];
    const one = orderOf({ partitionings: [obs('x', { levels: ['c:A'] })], order: { keys: [['@other'], ['@na'], ['c:Unticked'], ['c:A']] },
        groupOverrides: [{ name: 'U', key: ['c:Unticked'], label: 'U' }] }, parts, [[['c:A'], 5]]).ord;
    assert.deepEqual(one.all.map((g) => g.key[0]), ['c:A'], 'no empty group for other, no value, or a level the user unticked');
    // two factors: no row 1, the product of the levels is not listed
    const two = orderOf({ partitionings: [obs('x'), obs('y')] }, [{ levels: ['c:A', 'c:B'] }, { levels: ['c:1', 'c:2'] }], [[['c:A', 'c:1'], 3]]).ord;
    assert.equal(two.all.length, 1);
    // but a saved or added combination is one
    const saved = orderOf({ partitionings: [obs('x'), obs('y')], order: { keys: [['c:B', 'c:2']] } }, [{ levels: ['c:A', 'c:B'] }, { levels: ['c:1', 'c:2'] }],
        [[['c:A', 'c:1'], 3]]).ord;
    assert.deepEqual(keysIn(saved), ['c:B,c:2', 'c:A,c:1']);
    assert.equal(saved.all[0].name, 'B | 2');
});

test('keys that do not fit the factors are kept and counted, not shown as groups', () => {
    const { ord } = oneFactor({ keys: [['c:B', 'c:Extra'], ['c:T']] });
    assert.ok(ord.order.anchors.every((a) => a.key.length === 1), 'the key that does not fit is not converted');
    assert.deepEqual(keysIn(ord).slice(0, 1), ['c:T']);
    assert.equal(ord.all.length, 4);
});

test('place of an empty group: a level the data lacks falls after the known levels and before other; by size after every group with cells', () => {
    const levels = ['c:A', 'c:B', '@other'];
    const groups = [[['c:A'], 1], [['c:B'], 9], [['@other'], 5]];
    const parts = [{ levels }];
    const def = orderOf({ partitionings: [obs('x')], groupOverrides: [{ name: 'New', key: ['c:New'], label: 'New' }] }, parts, groups).ord;
    assert.deepEqual(keysIn(def), ['c:A', 'c:B', 'c:New', '@other']);
    const bySize = orderOf({ partitionings: [obs('x')], order: { by: 'size' }, groupOverrides: [{ name: 'New', key: ['c:New'], label: 'New' }] }, parts, groups).ord;
    assert.deepEqual(keysIn(bySize), ['c:B', '@other', 'c:A', 'c:New']);
    const rev = orderOf({ partitionings: [obs('x')], order: { by: 'size', reverse: true }, groupOverrides: [{ name: 'New', key: ['c:New'], label: 'New' }] }, parts, groups).ord;
    assert.deepEqual(keysIn(rev), ['c:A', '@other', 'c:B', 'c:New'], 'fewest first, empty groups still after every group with a cell');
});

test('an empty group of a bin: a bin with no cell is an empty group of a one-factor binned grouping', () => {
    const { ord } = orderOf({ partitionings: [{ source: { type: 'layer', key: 'X', column: 'G' }, binning: { method: 'equal_count', bins: 3 } }] },
        [{ levels: BINS, edges: [0, 1, 2, 3] }], [[['bin:0'], 3], [['bin:2'], 4]]);
    assert.deepEqual(keysIn(ord), ['bin:0', 'bin:1', 'bin:2']);
    assert.equal(ord.all[1].index, -1);
});

test('one binned factor is sortable, and reverse stays high to low when 4 bins become 5', () => {
    const raw = { partitionings: [{ source: { type: 'layer', key: 'X', column: 'G' }, binning: { method: 'equal_count', bins: 4 } }], order: { reverse: true } };
    const four = orderOf(raw, [{ levels: ['bin:0', 'bin:1', 'bin:2', 'bin:3'], edges: [0, 1, 2, 3, 4] }], ['bin:0', 'bin:1', 'bin:2', 'bin:3'].map((id) => [[id], 5])).ord;
    assert.deepEqual(keysIn(four), ['bin:3', 'bin:2', 'bin:1', 'bin:0']);
    const five = orderOf(raw, [{ levels: ['bin:0', 'bin:1', 'bin:2', 'bin:3', 'bin:4'], edges: [0, 1, 2, 3, 4, 5] }], ['bin:0', 'bin:1', 'bin:2', 'bin:3', 'bin:4'].map((id) => [[id], 5])).ord;
    assert.deepEqual(keysIn(five), ['bin:4', 'bin:3', 'bin:2', 'bin:1', 'bin:0']);
    // a dragged list of four matches by position: the new bin comes last in the default order
    const list = orderOf({ ...raw, order: { keys: [['bin:3'], ['bin:2'], ['bin:1'], ['bin:0']] } }, [{ levels: ['bin:0', 'bin:1', 'bin:2', 'bin:3', 'bin:4'], edges: [0, 1, 2, 3, 4, 5] }],
        ['bin:0', 'bin:1', 'bin:2', 'bin:3', 'bin:4'].map((id) => [[id], 5])).ord;
    assert.deepEqual(keysIn(list), ['bin:3', 'bin:2', 'bin:1', 'bin:0', 'bin:4']);
    assert.equal(list.status.legacy, true);
});

// ============================================================================================ the factor's order

test('a factor rule: by name, by size, reverse; other and no value stay last; a two-factor grouping moves whole blocks', () => {
    const levelsA = ['c:b', 'c:a', 'c:c', '@other'];
    const groups = [];
    for (const a of levelsA) for (const s of ['c:1', 'c:2']) groups.push([[a, s], 1]);
    const run = (rule) => orderOf({ partitionings: [obs('x', rule ? { order: rule } : {}), obs('y')] },
        [{ levels: levelsA, counts: [5, 40, 9, 1] }, { levels: ['c:1', 'c:2'] }], groups).ord;
    const blocks = (ord) => [...new Set(ord.all.map((g) => g.key[0]))];
    assert.deepEqual(blocks(run(null)), ['c:b', 'c:a', 'c:c', '@other']);
    assert.deepEqual(blocks(run({ by: 'name' })), ['c:a', 'c:b', 'c:c', '@other']);
    assert.deepEqual(blocks(run({ by: 'size' })), ['c:a', 'c:c', 'c:b', '@other']);
    assert.deepEqual(blocks(run({ by: 'size', reverse: true })), ['c:b', 'c:c', 'c:a', '@other']);
    assert.deepEqual(blocks(run({ reverse: true })), ['c:c', 'c:a', 'c:b', '@other']);
    assert.deepEqual(run({ by: 'name' }).levels[0], ['c:a', 'c:b', 'c:c', '@other']);
    // the second factor stays in its own order inside each block
    assert.deepEqual(run({ by: 'name' }).all.slice(0, 2).map((g) => g.key[1]), ['c:1', 'c:2']);
});

test('a factor without counts is ordered by its groups\' cells', () => {
    const levels = ['c:a', 'c:b', 'c:c'];
    const { ord } = orderOf({ partitionings: [obs('x', { order: { by: 'size' } }), obs('y')] }, [{ levels }, { levels: ['c:1'] }],
        [[['c:a', 'c:1'], 1], [['c:b', 'c:1'], 9], [['c:c', 'c:1'], 4]]);
    assert.deepEqual(ord.levels[0], ['c:b', 'c:c', 'c:a']);
});

test('the default order is composed from the factors\' orders, and an upstream grouping\'s display order ranks a factor', () => {
    const up = ['g:["c:z"]', 'g:["c:y"]', 'g:["c:x"]'];
    const { ord } = orderOf({ partitionings: [{ source: { type: 'cell-group', key: 'p1' } }, obs('y')] },
        [{ levels: ['g:["c:x"]', 'g:["c:y"]', 'g:["c:z"]'], order: up }, { levels: ['c:1', 'c:2'] }],
        [[['g:["c:x"]', 'c:1'], 3], [['g:["c:x"]', 'c:2'], 3], [['g:["c:y"]', 'c:1'], 3], [['g:["c:z"]', 'c:2'], 3]]);
    assert.deepEqual(ord.levels[0], up);
    assert.deepEqual(ord.all.map((g) => g.key[0]), ['g:["c:z"]', 'g:["c:y"]', 'g:["c:x"]', 'g:["c:x"]']);
    assert.deepEqual(ord.all.map((g) => g.key[1]), ['c:2', 'c:1', 'c:1', 'c:2']);
    // this factor's own rule wins over the upstream's order
    const own = orderOf({ partitionings: [{ source: { type: 'cell-group', key: 'p1' }, order: { by: 'name' } }] },
        [{ levels: ['g:["c:x"]', 'g:["c:y"]', 'g:["c:z"]'], order: up, names: { 'g:["c:x"]': 'X', 'g:["c:y"]': 'Y', 'g:["c:z"]': 'Z' } }],
        [[['g:["c:x"]'], 1], [['g:["c:y"]'], 1], [['g:["c:z"]'], 1]]).ord;
    assert.deepEqual(namesIn(own), ['X', 'Y', 'Z']);
});

test('a stored list wins over the factors\' orders', () => {
    const { ord } = orderOf({ partitionings: [obs('x', { order: { by: 'name' } })], order: { keys: [['c:b']] } },
        [{ levels: ['c:b', 'c:a'] }], [[['c:b'], 1], [['c:a'], 1]]);
    assert.deepEqual(keysIn(ord), ['c:b', 'c:a']);
});

// ============================================================================================ add, typed values, duplicates

test('typedLevelId runs the shared vectors: text taken literally, numbers by canonLabel, integers past 2^53 keep their digits', () => {
    assert.equal(O.typedLevelId('Plasmablast').id, 'c:Plasmablast');
    assert.equal(O.typedLevelId(' lead').spaces, true);
    assert.equal(O.typedLevelId('Plasmablast').spaces, undefined);
    assert.equal(O.typedLevelId('Aa Bb').id, canonLabel('Aa Bb'));
    assert.deepEqual(O.typedLevelId('', { numeric: true }), { error: 'empty' });
    for (const bad of ['abc', '1,5', '0x10', 'Infinity', 'NaN', '1e999', '--3']) assert.equal(O.typedLevelId(bad, { numeric: true }).error, 'not_a_number', bad);
    assert.equal(O.typedLevelId('3.0', { numeric: true }).id, 'c:3');
    assert.equal(O.typedLevelId('1e3', { numeric: true }).id, 'c:1000');
    assert.equal(O.typedLevelId('-0.0', { numeric: true }).id, 'c:0');
    assert.equal(O.typedLevelId('12345678901234567890', { numeric: true }).id, 'c:12345678901234567890');
    assert.equal(O.typedLevelId(' 7 ', { numeric: true }).id, 'c:7');
    let checked = 0;
    for (const v of vectors.categories) {
        if (v.only === 'python') continue;
        if (v.kind === 'int') {
            const got = O.typedLevelId(v.value, { numeric: true });
            assert.equal(got.id, v.id, v.name);
            checked++;
        } else if (v.kind === 'float' && typeof v.value === 'number') {
            assert.equal(O.typedLevelId(String(v.value), { numeric: true }).id, v.id, v.name);
            checked++;
        } else if (v.kind === 'string' && typeof v.value === 'string' && v.value !== '') {
            assert.equal(O.typedLevelId(v.value).id, v.id, v.name);
            checked++;
        }
    }
    assert.ok(checked >= 8, `${checked} vectors run`);
});

test('duplicateOf: a present group, an empty one, a saved one, and the group limit', () => {
    const { ord } = orderOf({ partitionings: [obs('x')], order: { keys: [['c:Saved']] }, groupOverrides: [{ name: 'Add', key: ['c:Add'], label: 'Add' }] },
        [{ levels: ['c:A', 'c:B'] }], [[['c:A'], 5], [['c:B'], 4]]);
    assert.equal(O.duplicateOf(ord, ['c:A']).reason, 'exists');
    assert.equal(O.duplicateOf(ord, ['c:A']).group.n, 5);
    assert.equal(O.duplicateOf(ord, ['c:Saved']).group.n, 0);
    assert.equal(O.duplicateOf(ord, ['c:Add']).group.origin, 'custom');
    assert.equal(O.duplicateOf(ord, ['c:Fresh']), null);
});

test('addGroup: one custom entry with the generated name and the key; a duplicate is refused; match by key after a rename and a new separator', () => {
    const raw = { partitionings: [obs('x'), obs('y')] };
    const parts = [{ levels: ['c:A', 'c:B'] }, { levels: ['c:1', 'c:2'] }];
    const groups = [[['c:A', 'c:1'], 5]];
    const first = orderOf(raw, parts, groups);
    const namer = keyNamer(first.recipe, first.rd, undefined, true);
    const out = O.addGroup(first.recipe, first.ord, ['c:B', 'c:2'], { label: 'Fresh', color: '#123456' }, namer);
    assert.equal(out.count, 1);
    assert.deepEqual(out.patch.groupOverrides, [{ name: 'B | 2', key: ['c:B', 'c:2'], label: 'Fresh', color: '#123456' }]);
    assert.equal(O.addGroup(first.recipe, first.ord, ['c:A', 'c:1'], {}, namer).error, 'duplicate');
    assert.equal(O.addGroup(first.recipe, first.ord, ['c:A'], {}, namer).error, 'bad_key');
    const next = noProblem({ ...raw, ...out.patch });
    assert.deepEqual(normalizeGrouping(next).recipe, next, 'what is written normalises as it is');
    // a rename of a level and a new separator do not detach it: it is matched by its levels
    const moved = orderOf({ partitionings: [obs('x', { labels: { 'c:B': 'Bee' } }), obs('y')], separator: ' / ', groupOverrides: next.groupOverrides }, parts, groups);
    const added = moved.ord.all.find((g) => g.key.join() === 'c:B,c:2');
    assert.equal(added.name, 'Fresh');
    assert.equal(added.colour, '#123456');
    assert.equal(added.index, -1);
    // when a cell has it the entry applies by key
    const real = orderOf({ ...raw, separator: ' / ', groupOverrides: next.groupOverrides }, parts, [...groups, [['c:B', 'c:2'], 2]]);
    assert.deepEqual(real.names, ['A / 1', 'Fresh']);
    assert.deepEqual(real.ord.all.map((g) => g.index), [0, 1]);
    assert.equal(real.ord.all[1].colour, '#123456');
    // Drop removes it again
    const dropped = O.dropGroup(next, moved.ord, ['c:B', 'c:2']);
    assert.equal(dropped.patch.groupOverrides, undefined);
    assert.equal(noProblem({ ...raw, ...dropped.patch }).groupOverrides, undefined);
});

test('addGroup stops at the group limit', async () => {
    const { limit } = await import('../../../static/js/utils/limits.js');
    const cap = limit('groups');
    const levels = Array.from({ length: cap }, (_, i) => `c:${i}`);
    const { recipe, ord } = orderOf({ partitionings: [obs('x')] }, [{ levels }], levels.map((id) => [[id], 1]));
    assert.equal(O.addGroup(recipe, ord, ['c:new'], {}).error, 'limit');
    assert.equal(O.duplicateOf(ord, ['c:new']).reason, 'limit');
});

test('an entry with a key matches by that key whatever the group is called; an entry with no key matches by name', () => {
    const levels = ['c:A', 'c:B'];
    const raw = { partitionings: [obs('x')], groupOverrides: [{ name: 'Not the name any more', key: ['c:A'], label: 'Alpha' }, { name: 'Old name', key: ['c:Old'], color: '#010203' }, { name: 'B', label: 'Bee' }] };
    const { ord, names } = orderOf(raw, [{ levels }], [[['c:A'], 1], [['c:B'], 1]]);
    assert.deepEqual(names, ['Alpha', 'Bee'], 'A by its key although the entry carries another name; B, an entry with no key, by its generated name');
    assert.equal(ord.all.find((g) => g.key[0] === 'c:Old').index, -1, 'an entry that matches no group is placed by its key');
    assert.equal(ord.all.find((g) => g.key[0] === 'c:Old').origin, 'custom');
    // a renamed level and a new separator do not detach a group from its entry
    const moved = orderOf({ partitionings: [obs('x', { labels: { 'c:A': 'Aleph' } })], separator: ' / ', groupOverrides: raw.groupOverrides }, [{ levels }], [[['c:A'], 1], [['c:B'], 1]]);
    assert.equal(moved.names[0], 'Alpha');
    // an entry with no key is attached by name only: another name, no group
    const lost = orderOf({ partitionings: [obs('x', { labels: { 'c:B': 'Bee-cells' } })], groupOverrides: [{ name: 'B', label: 'Bee' }] }, [{ levels }], [[['c:A'], 1], [['c:B'], 1]]);
    assert.deepEqual(lost.names, ['A', 'Bee-cells'], 'the generated name is the level label: it changed, so the keyless entry has no group');
    assert.equal(lost.ord.all.length, 2, 'and, with no key, it places nothing');
});

// ============================================================================================ origin and saved

test('origin and saved of every combination', () => {
    const levels = ['c:A', 'c:B', 'c:C', 'c:D', 'c:E'];
    const raw = { partitionings: [obs('x', { labels: { 'c:B': 'Bee' }, colors: { overrides: { 'c:C': '#112233' } } })],
        order: { keys: [['c:D'], ['c:Z']] },
        groupOverrides: [{ name: 'A', key: ['c:A'], label: 'Alpha', color: '#ffffff' }, { name: 'E', key: ['c:E'], label: 'E', color: '#000001' }, { name: 'Z', key: ['c:Z'], label: 'Z' }, { name: 'Q', key: ['c:Q'] }] };
    const { ord } = orderOf(raw, [{ levels, categories: levels }], [['c:A', 'c:B', 'c:C', 'c:D', 'c:E'].map((id) => [[id], 1])].flat());
    const by = Object.fromEntries(ord.all.map((g) => [g.key[0], g]));
    assert.deepEqual([by['c:A'].origin, by['c:A'].saved], ['custom', ['name', 'colour']]);
    assert.deepEqual([by['c:B'].origin, by['c:B'].saved], ['custom', ['level-name']]);
    assert.deepEqual([by['c:C'].origin, by['c:C'].saved], ['custom', ['level-colour']]);
    assert.deepEqual([by['c:D'].origin, by['c:D'].saved], ['custom', ['position']]);
    assert.deepEqual([by['c:E'].origin, by['c:E'].saved], ['custom', ['name', 'colour']], 'a frozen group');
    assert.deepEqual([by['c:Z'].origin, by['c:Z'].saved, by['c:Z'].index], ['custom', ['name', 'position'], -1]);
    assert.deepEqual([by['c:Q'].origin, by['c:Q'].saved, by['c:Q'].index], ['custom', ['added'], -1], 'an added group: its entry is all there is');
    assert.ok(Object.values(by).every((g) => g.origin === 'derived' || g.origin === 'custom'), 'two origins');
    const plain = oneFactor(null).ord;
    assert.ok(plain.all.every((g) => g.origin === 'derived' && g.saved.length === 0));
});

test('level renames make a group custom only in a grouping of one factor', () => {
    const { ord } = orderOf({ partitionings: [obs('x', { labels: { 'c:A': 'Alpha' } }), obs('y')] }, [{ levels: ['c:A'] }, { levels: ['c:1'] }], [[['c:A', 'c:1'], 3]]);
    assert.equal(ord.all[0].origin, 'derived');
});

// ============================================================================================ freeze

test('freezeGroup: the key, the shown name and colour written out and no keep, one pinned anchor holds its place, under every rule; a frozen group is refused', () => {
    const { recipe, ord } = oneFactor(null);
    const one = O.freezeGroup(recipe, ord, ['c:T']);
    assert.equal(one.count, 1);
    const [entry] = one.patch.groupOverrides;
    assert.deepEqual([entry.name, entry.key, entry.label, 'keep' in entry], ['T', ['c:T'], 'T', false]);
    assert.ok(/^#[0-9a-f]{6}$/i.test(entry.color), entry.color);
    assert.deepEqual(one.patch.order, { mode: 'manual', anchors: [{ key: ['c:T'], after: ['c:B'], pin: true }] }, 'its place is saved, though it is in its natural place');
    const frozen = O.applyPatch(recipe, one.patch);
    const read = orderOfRecipe(frozen).ord;
    assert.deepEqual(namesIn(read), namesIn(ord), 'nothing moves');
    assert.deepEqual(read.all.map((g) => g.origin), ['derived', 'custom', 'derived', 'derived'], 'one group is custom');
    assert.deepEqual(read.all.find((g) => g.key[0] === 'c:T').saved, ['name', 'colour', 'position'], 'custom, with what Freeze saved');
    assert.equal(O.freezeGroup(frozen, read, ['c:T']), null, 'a custom group is not frozen');

    // a legacy list is read as anchors and written as such: the keys are gone
    const withList = oneFactor({ keys: [['c:NK']] });
    const listed = O.freezeGroup(withList.recipe, withList.ord, ['c:Mono']);
    assert.equal('keys' in listed.patch.order, false);
    assert.deepEqual(listed.patch.order.anchors, [{ key: ['c:NK'], after: null }, { key: ['c:Mono'], last: true, pin: true }]);
    assert.deepEqual(namesIn(orderOfRecipe(O.applyPatch(withList.recipe, listed.patch)).ord), namesIn(withList.ord), 'nothing moves on screen');
    assert.ok(orderOfRecipe(O.applyPatch(withList.recipe, listed.patch)).ord.all.find((g) => g.key[0] === 'c:Mono').saved.includes('position'));

    // under a rule the rule stays as the base of the groups that are not frozen, and the order becomes manual
    const bySize = oneFactor({ by: 'size' });
    const sized = O.freezeGroup(bySize.recipe, bySize.ord, ['c:B']);
    assert.deepEqual(sized.patch.order, { by: 'size', mode: 'manual', anchors: [{ key: ['c:B'], after: null, pin: true }] });
    assert.equal(sized.from, 'rule');

    // 0.8.2 (order-only custom, 9): a group with a name of its own is partly custom: Freeze fills the rest and keeps the name; a group with nothing
    // left to save (frozen) is refused
    const renamed = orderOf({ partitionings: [obs('cell_type')], groupOverrides: [{ name: 'B', label: 'Bee' }] }, [{ levels: TYPES.map(c) }], TYPES.map((t, i) => [[c(t)], 10 - i]));
    const fill = O.freezeGroup(renamed.recipe, renamed.ord, ['c:B']);
    assert.equal(fill.patch.groupOverrides.find((o) => o.name === 'B').label, 'Bee', 'the saved name is kept');
    assert.equal(O.freezeGroup(patched(renamed.recipe, fill), readBack(patched(renamed.recipe, fill)), ['c:B']), null, 'frozen: nothing left');
});

/** The order of a recipe over the standard one-factor reading (for edits that must be read back). */
function orderOfRecipe(recipe) {
    const levels = TYPES.map(c);
    const rd = reading([{ levels, counts: [50, 40, 30, 20] }], levels.map((id, i) => [[id], [50, 40, 30, 20][i]]));
    const generated = generatedGroupNames(recipe, rd);
    const names = groupNames(recipe, rd);
    const got = groupingColours(recipe, rd, generated);
    const ord = O.groupingOrder(recipe, rd, names, { generated, colours: got });
    return { ord, names };
}
const readBack = (recipe) => orderOfRecipe(noProblem(recipe)).ord;
const patched = (recipe, out) => { assert.ok(out, 'an action to take'); return noProblem(O.applyPatch(recipe, out.patch)); };

test('a frozen group stays attached after a level rename and a new separator, and with 0 cells in another dataset, named and coloured as frozen', () => {
    const { recipe, ord } = oneFactor(null);
    const frozen = patched(recipe, O.freezeGroup(recipe, ord, ['c:T']));
    const colour = frozen.groupOverrides[0].color;
    // another dataset: the level is gone
    const other = orderOf(frozen, [{ levels: ['c:B', 'c:NK'] }], [[['c:B'], 1], [['c:NK'], 1]]).ord;
    const t = other.all.find((g) => g.key[0] === 'c:T');
    assert.deepEqual([t.index, t.name, t.colour, t.origin], [-1, 'T', colour, 'custom']);
    // a level rename: it keeps the name it was frozen with
    const renamed = orderOf({ ...frozen, partitionings: [obs('cell_type', { labels: { 'c:T': 'Tee' } })], separator: ' / ' }, [{ levels: TYPES.map(c) }], TYPES.map((x) => [[c(x)], 5]));
    assert.equal(renamed.names[1], 'T');
    assert.equal(renamed.ord.all[1].origin, 'custom');
    // Reset returns it to derived
    const back = O.dropGroup(frozen, readBack(frozen), ['c:T']);
    assert.equal(back.patch.groupOverrides, undefined);
    assert.ok(readBack(patched(frozen, back)).all.every((g) => g.origin === 'derived'));
});

test('freezeAll: every group of the list, one patch of pinned anchors in a chain; a group that has a place only is frozen too', () => {
    const { recipe, ord } = oneFactor({ keys: [['c:Mono']] });
    const all = O.freezeAll(recipe, ord);
    assert.equal(all.count, 4, 'Mono has a place saved, nothing else: it is partly custom and Freeze fills it (0.8.2)');
    assert.equal(all.patch.groupOverrides.length, 4);
    assert.ok(all.patch.groupOverrides.every((o) => o.label && o.key && !('keep' in o)));
    assert.deepEqual(all.patch.order.anchors, [{ key: ['c:Mono'], after: null, pin: true }, { key: ['c:B'], after: ['c:Mono'], pin: true },
        { key: ['c:T'], after: ['c:B'], pin: true }, { key: ['c:NK'], after: ['c:T'], pin: true }]);
    const next = patched(recipe, all);
    assert.equal(O.freezeAll(next, readBack(next)), null, 'nothing left to freeze');
    // under a subset: the same bars and legend, with the groups frozen
    const subset = orderOf(next, [{ levels: TYPES.map(c) }], [[['c:B'], 2], [['c:T'], 3]]).ord;
    assert.deepEqual(subset.all.map((g) => g.name), ['Mono', 'B', 'T', 'NK']);
    assert.deepEqual(subset.all.map((g) => g.index), [-1, 0, 1, -1]);
});

// ============================================================================================ freeze through a change of the data

/** Two factors (type, batch): the groups with cells of each reply, and the levels the reply lists. */
const TWO = (extra = {}) => ({ partitionings: [obs('cell_type'), obs('batch')], ...extra });
const twoOrder = (raw, levels, groups) => orderOf(raw, [{ levels: levels[0] }, { levels: levels[1] }], groups);
const A = ['c:B', 'c:b1'];
const B = ['c:T', 'c:b2'];
const groupAt = (ord, key) => ord.all.find((g) => g.key.join() === key.join());

function frozenSequence(freeze, order) {
    const full = twoOrder(TWO(order ? { order } : {}), [['c:B', 'c:T', 'c:NK'], ['c:b1', 'c:b2', 'c:b3']],
        [[A, 5], [B, 4], [['c:NK', 'c:b3'], 3]]);
    const before = groupAt(full.ord, A);
    const recipe = freeze ? noProblem(O.applyPatch(full.recipe, O.freezeGroup(full.recipe, full.ord, A).patch)) : full.recipe;
    return { full, before, recipe };
}

test('a frozen group is kept through a change of the data; an automatic one is gone', () => {
    const { before, recipe } = frozenSequence(true);
    const entry = recipe.groupOverrides.find((o) => o.key && o.key.join() === A.join());
    assert.ok(entry && Array.isArray(entry.key), 'the entry holds the key');
    assert.equal('keep' in entry, false, 'and no keep');
    assert.deepEqual([before.origin, before.index >= 0], ['derived', true]);
    const kept = (ord) => {
        const a = groupAt(ord, A);
        assert.ok(a, 'the frozen group is listed');
        assert.deepEqual([a.index, a.n, a.origin, a.name, a.colour], [-1, 0, 'custom', before.name, before.colour]);
        assert.equal(groupAt(ord, B), undefined, 'the group that was not frozen is not listed');
    };
    // another dataset: the levels are not there
    kept(twoOrder(recipe, [['c:NK'], ['c:b3']], [[['c:NK', 'c:b3'], 3]]).ord);
    // a subset in which neither group has a cell
    kept(twoOrder(recipe, [['c:B', 'c:T', 'c:NK'], ['c:b1', 'c:b2', 'c:b3']], [[['c:NK', 'c:b3'], 3]]).ord);
    // the cells are back, under a renamed level and another separator: matched by key, as frozen
    const back = twoOrder({ ...recipe, partitionings: [obs('cell_type', { labels: { 'c:B': 'B lymphocyte' } }), obs('batch')], separator: ' / ' },
        [['c:B', 'c:T', 'c:NK'], ['c:b1', 'c:b2', 'c:b3']], [[A, 5], [B, 4], [['c:NK', 'c:b3'], 3]]);
    const a = groupAt(back.ord, A);
    assert.deepEqual([a.index >= 0, a.n, a.origin, a.name, a.colour], [true, 5, 'custom', before.name, before.colour]);
    assert.equal(groupAt(back.ord, B).origin, 'derived');
    // control: without the freeze the group is simply not there
    const control = frozenSequence(false).recipe;
    assert.equal(groupAt(twoOrder(control, [['c:NK'], ['c:b3']], [[['c:NK', 'c:b3'], 3]]).ord, A), undefined);
    assert.equal(groupAt(twoOrder(control, [['c:B', 'c:T', 'c:NK'], ['c:b1', 'c:b2', 'c:b3']], [[['c:NK', 'c:b3'], 3]]).ord, A), undefined);
});

test('a frozen group keeps its place in a manual order through a change of the data', () => {
    const { recipe, before } = frozenSequence(true, { keys: [['c:NK', 'c:b3'], ['c:Mono', 'c:b3']] });
    const placed = (ord) => ord.all.map((g) => g.key.join('/'));
    const places = placed(twoOrder(frozenSequence(false, { keys: [['c:NK', 'c:b3'], ['c:Mono', 'c:b3']] }).recipe, [['c:B', 'c:T', 'c:NK', 'c:Mono'], ['c:b1', 'c:b2', 'c:b3']], [[A, 5], [B, 4], [['c:NK', 'c:b3'], 3]]).ord);
    assert.deepEqual(places.slice(0, 2), ['c:NK/c:b3', 'c:Mono/c:b3'], 'the list as it was');
    const frozen = twoOrder(recipe, [['c:NK'], ['c:b3']], [[['c:NK', 'c:b3'], 3]]).ord;
    const a = groupAt(frozen, A);
    assert.deepEqual([a.index, a.origin, a.name, a.colour], [-1, 'custom', before.name, before.colour]);
    assert.ok(a.saved.includes('position'), 'its place is saved');
    assert.ok(placed(frozen).indexOf('c:B/c:b1') > placed(frozen).indexOf('c:NK/c:b3'), 'after the group it followed');
    const again = placed(twoOrder(recipe, [['c:B', 'c:T', 'c:NK'], ['c:b1', 'c:b2', 'c:b3']], [[A, 5], [B, 4], [['c:NK', 'c:b3'], 3]]).ord);
    assert.ok(again.indexOf('c:B/c:b1') > again.indexOf('c:NK/c:b3'), 'and with its cells again');
});

test('Freeze all keeps every group with cells through a change of the data', () => {
    const { full } = frozenSequence(false);
    const all = O.freezeAll(full.recipe, full.ord);
    const recipe = noProblem(O.applyPatch(full.recipe, all.patch));
    const subset = twoOrder(recipe, [['c:B', 'c:T', 'c:NK'], ['c:b1', 'c:b2', 'c:b3']], [[['c:NK', 'c:b3'], 3]]).ord;
    assert.deepEqual(subset.all.map((g) => [g.key.join('/'), g.index]), [['c:B/c:b1', -1], ['c:T/c:b2', -1], ['c:NK/c:b3', 0]], 'in the default order, the two without cells at 0');
    assert.ok(subset.all.every((g) => g.origin === 'custom'));
});

// ============================================================================================ turning a group off

test('off: an old entry with off: true gives its key to visible and keeps the entry without it; false is absent, anything else is reported', () => {
    const r = normalizeGrouping({ version: 1, partitionings: [obs('a')], groupOverrides: [
        { name: 'A', key: ['c:A'], off: true },
        { name: 'B', key: ['c:B'], off: false, label: 'Bee' },
        { name: 'C', key: ['c:C'], off: 'yes' },
        { name: 'D', off: true }] });
    assert.deepEqual(r.recipe.groupOverrides, [{ name: 'A', key: ['c:A'] }, { name: 'B', key: ['c:B'], label: 'Bee' }, { name: 'C', key: ['c:C'] }]);
    assert.deepEqual(r.recipe.visible, { mode: 'except', keys: [['c:A']] });
    assert.deepEqual(r.problems.map((p) => p.reason), ['bad_group_overrides', 'bad_group_overrides'], 'a bad value and a switch with no key');
    const again = normalizeGrouping(r.recipe);
    assert.deepEqual(again.recipe, r.recipe, 'a round trip is the same');
    assert.deepEqual(again.problems, []);
});

test('setGroupOff writes visible and nothing else: being off does not make a group custom; turning it on leaves nothing; each is one patch', () => {
    const { recipe, ord } = oneFactor(null);
    const out = O.setGroupOff(recipe, ord, ['c:T'], true);
    assert.equal(out.count, 1);
    assert.deepEqual(out.patch, { visible: { mode: 'except', keys: [['c:T']] } });
    assert.equal(out.patch.groupOverrides, undefined, 'no entry is made');
    const off = noProblem(O.applyPatch(recipe, out.patch));
    const t = (r) => orderOfRecipe(r).ord.all.find((g) => g.key[0] === 'c:T');
    assert.deepEqual([t(off).off, t(off).offOwn, t(off).origin, t(off).saved, t(off).offBy], [true, true, 'derived', [], []]);
    assert.equal(O.setGroupOff(off, orderOfRecipe(off).ord, ['c:T'], true), null, 'already off');
    const back = O.setGroupOff(off, orderOfRecipe(off).ord, ['c:T'], false);
    assert.deepEqual(back.patch, { visible: undefined });
    const on = noProblem(O.applyPatch(off, back.patch));
    assert.equal(on.groupOverrides, undefined, 'no entry stays');
    assert.equal(on.visible, undefined);
    assert.deepEqual([t(on).off, t(on).origin, t(on).saved], [false, 'derived', []], 'on again, as it was');
    assert.equal(O.setGroupOff(recipe, ord, ['c:T'], false), null, 'an automatic group is on already');
    // a group with a name of its own keeps its entry as it is
    const named = orderOf({ partitionings: [obs('cell_type')], groupOverrides: [{ name: 'B', key: ['c:B'], label: 'Bee', color: '#112233' }] },
        [{ levels: TYPES.map(c) }], TYPES.map((x, i) => [[c(x)], 10 - i]));
    const withOff = O.setGroupOff(named.recipe, named.ord, ['c:B'], true);
    assert.equal(withOff.patch.groupOverrides, undefined, 'the entry is unchanged');
    assert.deepEqual(withOff.patch.visible, { mode: 'except', keys: [['c:B']] });
});

test('off: drawn leaves the off groups out, groups and all keep them; the status counts them and their cells', () => {
    const base = oneFactor(null);
    const off = noProblem(O.applyPatch(base.recipe, O.setGroupOff(base.recipe, base.ord, ['c:T'], true).patch));
    const { ord } = orderOfRecipe(off);
    assert.deepEqual(ord.all.map((g) => g.key[0]), ['c:B', 'c:T', 'c:NK', 'c:Mono']);
    assert.deepEqual(ord.drawn.map((g) => g.key[0]), ['c:B', 'c:NK', 'c:Mono']);
    assert.deepEqual([...ord.groups], [0, 1, 2, 3], 'the reply\'s own groups are all there: the cells stay counted');
    assert.deepEqual([...ord.off], [O.keyText(['c:T'])]);
    assert.deepEqual([ord.status.offGroups, ord.status.offCells], [1, 40]);
    assert.deepEqual(oneFactor(null).ord.drawn.map((g) => g.key[0]), ['c:B', 'c:T', 'c:NK', 'c:Mono'], 'nothing off: drawn is every group');
    // a group off with no cell is off and listed, and has no cells to count
    const gone = orderOf({ partitionings: [obs('x')], groupOverrides: [{ name: 'Z', key: ['c:Z'], off: true }] }, [{ levels: ['c:A'] }], [[['c:A'], 3]]).ord;
    const z = gone.all.find((g) => g.key[0] === 'c:Z');
    assert.deepEqual([z.index, z.off, z.origin, gone.status.offGroups, gone.status.offCells], [-1, true, 'custom', 0, 0]);
});

test('off from an inner grouping: the group is off, automatic, named by the inner grouping, and only turned on there', () => {
    const inner = 'g:["c:T"]';
    const levels = ['g:["c:B"]', inner, 'g:["c:NK"]'];
    const parts = [{ levels, off: [inner], offIn: 'Cell types' }, { levels: ['c:x', 'c:y'] }];
    const { recipe, ord } = orderOf({ partitionings: [obs('a'), obs('b')] }, parts, [[['g:["c:B"]', 'c:x'], 5], [[inner, 'c:x'], 4], [[inner, 'c:y'], 3], [['g:["c:NK"]', 'c:y'], 2]]);
    const by = Object.fromEntries(ord.all.map((g) => [g.key.join('/'), g]));
    assert.deepEqual([by[`${inner}/c:x`].off, by[`${inner}/c:x`].offBy, by[`${inner}/c:x`].origin], [true, ['Cell types'], 'derived']);
    assert.deepEqual([by[`${inner}/c:y`].off, by['g:["c:B"]/c:x'].off], [true, false]);
    assert.equal(ord.drawn.length, 2);
    assert.deepEqual([ord.status.offGroups, ord.status.offCells], [2, 7]);
    assert.equal(O.setGroupOff(recipe, ord, [inner, 'c:x'], false), null, 'it is turned on in the inner grouping, not here');
    // Freeze (an automatic group) makes that status its own: its switch is in visible, the entry has none
    const freeze = O.freezeGroup(recipe, ord, [inner, 'c:x']).patch;
    assert.deepEqual(freeze.visible, { mode: 'except', keys: [[inner, 'c:x']] });
    assert.ok(freeze.groupOverrides.every((o) => o.off === undefined));
    const frozenOrd = orderOf(O.applyPatch(recipe, freeze), parts, [[['g:["c:B"]', 'c:x'], 5], [[inner, 'c:x'], 4], [[inner, 'c:y'], 3], [['g:["c:NK"]', 'c:y'], 2]]).ord;
    const row = frozenOrd.all.find((g) => g.key.join() === `${inner},c:x`);
    assert.deepEqual([row.off, row.offOwn, row.offBy], [true, true, ['Cell types']]);
});

test('the collected small group has no switch', () => {
    const { recipe, ord } = orderOf({ partitionings: [obs('x')], small: { threshold: 10, mode: 'collect' } }, [{ levels: ['c:A', 'c:B'] }], [[['c:A'], 50], [['@small'], 6]]);
    assert.equal(O.setGroupOff(recipe, ord, ['@small'], true), null);
    assert.equal(ord.all.find((g) => g.small).off, false);
});

test('turnAllOn clears visible; Reset and Drop on a row leave the switch; Reset all clears it', () => {
    const raw = { partitionings: [obs('cell_type')], groupOverrides: [{ name: 'T', key: ['c:T'], off: true, label: 'Tee' }, { name: 'NK', key: ['c:NK'], off: true }, { name: 'B', key: ['c:B'], label: 'Bee' }] };
    const { recipe, ord } = orderOf(raw, [{ levels: TYPES.map(c) }], TYPES.map((x, i) => [[c(x)], 10 - i]));
    assert.deepEqual(recipe.visible, { mode: 'except', keys: [['c:T'], ['c:NK']] });
    const all = O.turnAllOn(recipe, ord);
    assert.equal(all.count, 2);
    assert.deepEqual(all.patch, { visible: undefined });
    assert.equal(O.turnAllOn(noProblem({ ...recipe, ...all.patch }), ord), null, 'none is off');
    // Reset (a group with cells) removes what is saved for it, its name; the switch stays
    const reset = O.dropGroup(recipe, ord, ['c:T']);
    const afterReset = noProblem(O.applyPatch(recipe, reset.patch));
    assert.deepEqual(afterReset.groupOverrides.map((o) => o.name), ['NK', 'B']);
    assert.deepEqual(afterReset.visible, recipe.visible, 'Reset leaves the switch');
    // Drop all empty groups leaves the switch of a group it drops too (the switch is no record of the group)
    const gone = orderOf({ partitionings: [obs('x')], groupOverrides: [{ name: 'Z', key: ['c:Z'], off: true }] }, [{ levels: ['c:A'] }], [[['c:A'], 3]]);
    assert.equal(O.applyPatch(gone.recipe, O.dropEmptyGroups(gone.recipe, gone.ord).patch).groupOverrides, undefined);
    // Reset all makes every group automatic and turns every group on
    const everything = O.resetAll(recipe);
    assert.equal(O.applyPatch(recipe, everything.patch).groupOverrides, undefined);
    assert.equal(O.applyPatch(recipe, everything.patch).visible, undefined);
    assert.ok(O.bulkActions(recipe, ord).turnAllOn.count === 2);
    // a Reset of names or colors leaves the switch: the group is still off
    const names = noProblem(O.applyPatch(recipe, O.resetGroupNames(recipe).patch));
    assert.equal(orderOfRecipe(names).ord.all.find((g) => g.key[0] === 'c:T').off, true);
});

test('off is no part of the hash and asks the server for nothing', () => {
    const { recipe, ord } = oneFactor(null);
    const off = noProblem(O.applyPatch(recipe, O.setGroupOff(recipe, ord, ['c:T'], true).patch));
    assert.equal(groupingHasher(recipe)(recipe), groupingHasher(off)(off));
    assert.equal(JSON.stringify(serverRequest(recipe, {}, { codes: true })), JSON.stringify(serverRequest(off, {}, { codes: true })), 'byte for byte');
});

// ============================================================================================ dropping, the bulk menu

test('dropEmptyGroups removes what 2.7.4 says and keeps the rest', () => {
    const levels = ['c:A', 'c:B', 'c:C'];
    const raw = { partitionings: [obs('x', { labels: { 'c:A': 'Alpha', 'c:Gone': 'Gone' }, colors: { palette: 'tab10', overrides: { 'c:A': '#112233', 'c:Gone': '#445566' } }, levels: ['c:A', 'c:B', 'c:C'] })],
        order: { keys: [['c:Gone'], ['c:A'], ['c:Gone2'], ['c:B']] },
        small: { threshold: 3 }, separator: ' / ',
        groupOverrides: [{ name: 'Alpha', key: ['c:A'], label: 'Alpha' }, { name: 'Gone', key: ['c:Gone'], label: 'Gone' }, { name: 'Loose', label: 'no key, matches nothing' }] };
    const { recipe, ord } = orderOf(raw, [{ levels, categories: levels }], [[['c:A'], 5], [['c:B'], 4]]);
    assert.ok(ord.all.some((g) => g.key[0] === 'c:C' && g.index < 0), 'an unused category of the data is an empty group');
    const out = O.dropEmptyGroups(recipe, ord);
    assert.equal(out.settings, 1, 'one setting that matches no group and has no key');
    const next = O.applyPatch(recipe, out.patch);
    assert.deepEqual(next.groupOverrides.map((o) => o.name), ['Alpha']);
    assert.equal(next.order, undefined, 'the two places that were saved went with their groups');
    assert.deepEqual(next.partitionings[0].labels, { 'c:A': 'Alpha' });
    assert.deepEqual(next.partitionings[0].colors, { palette: 'tab10', overrides: { 'c:A': '#112233' } });
    assert.deepEqual(next.partitionings[0].levels, levels, 'the factor\'s kept list stays');
    assert.equal(next.separator, ' / ');
    assert.deepEqual(next.small, { threshold: 3 });
    // afterwards the only empty group left is the data's unused category
    const after = orderOf(noProblem(next), [{ levels, categories: levels }], [[['c:A'], 5], [['c:B'], 4]]).ord;
    assert.deepEqual(after.all.filter((g) => g.index < 0).map((g) => g.key[0]), ['c:C']);
    assert.equal(O.dropEmptyGroups(noProblem(next), after), null);
});

test('dropEmptyGroups in a grouping of two factors leaves none', () => {
    const raw = { partitionings: [obs('x'), obs('y')], order: { keys: [['c:Q', 'c:1'], ['c:A', 'c:1']] }, groupOverrides: [{ name: 'Z | 2', key: ['c:Z', 'c:2'], label: 'Z2' }] };
    const { recipe, ord } = orderOf(raw, [{ levels: ['c:A'] }, { levels: ['c:1'] }], [[['c:A', 'c:1'], 5]]);
    const next = O.applyPatch(recipe, O.dropEmptyGroups(recipe, ord).patch);
    assert.equal(next.order, undefined);
    assert.equal(next.groupOverrides, undefined);
    assert.equal(O.dropEmptyGroups(noProblem(next), orderOf(noProblem(next), [{ levels: ['c:A'] }, { levels: ['c:1'] }], [[['c:A', 'c:1'], 5]]).ord), null);
});

test('the bulk resets, one factor: each leaves what 2.7.5 keeps and removes what it removes', () => {
    const levels = ['c:A', 'c:B', 'c:C'];
    const raw = { partitionings: [obs('x', { levels, labels: { 'c:A': 'Alpha' }, colors: { palette: 'tab10', overrides: { 'c:B': '#112233' } }, order: { by: 'name' } })],
        order: { keys: [['c:C'], ['c:A']] }, colors: { palette: 'viridis' },
        groupOverrides: [{ name: 'A', key: ['c:A'], label: 'Alpha', color: '#aa0000' }, { name: 'K', key: ['c:K'], label: 'Kept' }, { name: 'C', key: ['c:C'], color: '#00aa00' }] };
    const { recipe } = orderOf(raw, [{ levels }], levels.map((id) => [[id], 3]));
    const names = patched(recipe, O.resetGroupNames(recipe));
    assert.deepEqual(names.groupOverrides.map((o) => [o.name, o.label]), [['A', undefined], ['K', undefined], ['C', undefined]]);
    assert.equal(names.partitionings[0].labels, undefined, 'a level rename is the group\'s name in one factor');
    assert.deepEqual(names.groupOverrides.find((o) => o.name === 'A').color, '#aa0000');
    assert.deepEqual(names.order, recipe.order);
    assert.equal(O.resetGroupNames(names), null, 'disabled at zero');
    const colours = patched(recipe, O.resetGroupColors(recipe));
    assert.equal(colours.groupOverrides.find((o) => o.name === 'A').color, undefined);
    assert.deepEqual(colours.groupOverrides.find((o) => o.name === 'C'), { name: 'C', key: ['c:C'] }, 'the entry stays with its key: the group is custom until Reset all or Drop');
    assert.equal(colours.partitionings[0].colors.overrides, undefined);
    assert.equal(colours.partitionings[0].colors.palette, 'tab10', 'palettes stay');
    assert.deepEqual(colours.colors, { palette: 'viridis' });
    assert.deepEqual(colours.groupOverrides.find((o) => o.name === 'K').key, ['c:K'], 'an entry with a key stays: a custom group');
    const order = O.resetOrder(recipe);
    assert.deepEqual([order.count, order.rules, order.order], [2, 1, true]);
    const noOrder = patched(recipe, order);
    assert.equal(noOrder.order, undefined);
    assert.equal(noOrder.partitionings[0].order, undefined);
    assert.equal(noOrder.groupOverrides.length, 3);
    const all = patched(recipe, O.resetAll(recipe));
    assert.equal(all.groupOverrides, undefined);
    assert.equal(all.order, undefined);
    assert.deepEqual(all.partitionings[0].levels, levels, 'the factor\'s kept list stays');
    assert.equal(all.partitionings[0].labels, undefined);
    assert.equal(all.partitionings[0].colors.overrides, undefined);
    assert.equal(all.partitionings[0].colors.palette, 'tab10');
    assert.deepEqual(all.colors, { palette: 'viridis' });
    // after Reset all every group is derived
    const derived = orderOf(all, [{ levels }], levels.map((id) => [[id], 3])).ord;
    assert.ok(derived.all.every((g) => g.origin === 'derived'));
});

test('the bulk resets, two factors: level renames belong to many groups and stay', () => {
    const raw = { partitionings: [obs('x', { labels: { 'c:A': 'Alpha' }, order: { reverse: true } }), obs('y')], order: { by: 'size' },
        groupOverrides: [{ name: 'Alpha | 1', key: ['c:A', 'c:1'], label: 'Special', color: '#abcdef' }] };
    const { recipe } = orderOf(raw, [{ levels: ['c:A'] }, { levels: ['c:1'] }], [[['c:A', 'c:1'], 3]]);
    assert.equal(O.resetGroupNames(recipe).count, 1);
    assert.equal(patched(recipe, O.resetGroupNames(recipe)).partitionings[0].labels['c:A'], 'Alpha');
    assert.equal(O.resetGroupColors(recipe).count, 1);
    const all = patched(recipe, O.resetAll(recipe));
    assert.equal(all.groupOverrides, undefined);
    assert.equal(all.order, undefined);
    assert.equal(all.partitionings[0].order, undefined);
    assert.equal(all.partitionings[0].labels['c:A'], 'Alpha');
});

test('each cell of the 2.7.5 table: what each action does to each kind of group', () => {
    const levels = ['c:A', 'c:B', 'c:C'];
    // A: custom with cells (name+colour). B: kept with cells. C: derived, no entry. E1: empty custom (name+colour+key). E2: empty kept.
    const raw = { partitionings: [obs('x')], order: { keys: [['c:Pos'], ['c:E2']] },
        groupOverrides: [{ name: 'A', key: ['c:A'], label: 'Alpha', color: '#111111' }, { name: 'B', key: ['c:B'], label: 'Bee', color: '#222222' },
            { name: 'E1', key: ['c:E1'], label: 'Empty one', color: '#333333' }, { name: 'E2', key: ['c:E2'], label: 'Empty two', color: '#444444' }] };
    const run = (fn) => {
        const { recipe } = orderOf(raw, [{ levels }], levels.map((id) => [[id], 3]));
        const next = patched(recipe, fn(recipe));
        return Object.fromEntries(orderOf(next, [{ levels }], levels.map((id) => [[id], 3])).ord.all.map((g) => [g.key[0], g]));
    };
    const names = run(O.resetGroupNames);
    assert.deepEqual([names['c:A'].origin, names['c:A'].name, names['c:A'].colour], ['custom', 'A', '#111111'], 'custom with cells: generated name again, still custom through its colour');
    assert.deepEqual([names['c:B'].origin, names['c:B'].name], ['custom', 'B'], 'a frozen group stays custom by its key, with the generated name of its levels');
    assert.equal(names['c:E1'].name, 'E1');
    assert.equal(names['c:E2'].origin, 'custom');
    const cols = run(O.resetGroupColors);
    assert.equal(cols['c:A'].origin, 'custom');
    assert.equal(cols['c:B'].colour === '#222222', false);
    assert.equal(cols['c:B'].origin, 'custom');
    const order = run(O.resetOrder);
    assert.equal(order['c:Pos'], undefined, 'an empty group with only a place in the order is gone');
    assert.equal(order['c:E2'].origin, 'custom', 'an empty custom group stays, in its default place');
    const all = run(O.resetAll);
    assert.deepEqual(Object.keys(all), ['c:A', 'c:B', 'c:C']);
    assert.ok(Object.values(all).every((g) => g.origin === 'derived'));
    const dropEmpty = run((r) => O.dropEmptyGroups(r, readBackWith(r, levels)));
    assert.deepEqual(Object.keys(dropEmpty), ['c:A', 'c:B', 'c:C']);
    assert.equal(dropEmpty['c:A'].origin, 'custom');
    assert.equal(dropEmpty['c:B'].origin, 'custom');
    const freeze = run((r) => O.freezeAll(r, readBackWith(r, levels)));
    assert.ok(['c:A', 'c:B', 'c:C'].every((k) => freeze[k].origin === 'custom'));
    assert.equal(freeze['c:C'].saved.includes('colour'), true, 'the group that was automatic is frozen: its colour is written out');
    // 0.8.2: Freeze all leaves no part of any group automatic: a custom group with cells has its place pinned too
    assert.deepEqual(freeze['c:A'].saved, ['name', 'colour', 'position'], 'a custom group keeps its name and colour and has its place saved');
    assert.ok(freeze['c:C'].saved.includes('position'), 'a group that is frozen has its place');
    assert.ok(freeze['c:E1'].saved.includes('position'), 'an empty custom group is frozen too: its place is saved');
});

function readBackWith(recipe, levels) {
    return orderOf(recipe, [{ levels }], levels.map((id) => [[id], 3])).ord;
}

test('bulkActions gives each action with its count, null where there is nothing to do', () => {
    const { recipe, ord } = oneFactor(null);
    const none = O.bulkActions(recipe, ord);
    assert.deepEqual(Object.entries(none).filter(([k, v]) => k !== 'freezeAll' && v !== null), []);
    assert.equal(none.freezeAll.count, 4);
});

// ============================================================================================ moves, sorts, reverse

test('moveInOrder: one anchor for the moved group; a move to the natural place stores nothing; under a rule the order becomes manual', () => {
    const { recipe, ord } = oneFactor(null);
    const moved = O.moveInOrder(recipe, ord, ['c:Mono'], ['c:B']);
    assert.deepEqual(moved.patch.order, { mode: 'manual', anchors: [{ key: ['c:Mono'], after: null }] });
    assert.deepEqual(O.moveInOrder(recipe, ord, ['c:B'], null).patch.order.anchors, [{ key: ['c:B'], last: true }]);
    assert.deepEqual(O.moveInOrder(recipe, ord, ['c:B'], ['c:NK']).patch.order.anchors, [{ key: ['c:B'], after: ['c:T'] }]);
    assert.equal(O.moveInOrder(recipe, ord, ['c:B'], ['c:B']), null);
    assert.equal(O.moveInOrder(recipe, ord, ['c:B'], ['c:T']), null, 'the same place');
    assert.equal(O.moveInOrder(recipe, ord, ['@small'], ['c:B']), null);

    // under a rule the order becomes manual over the rule: the rule stays, and only the moved group is stored
    const rule = oneFactor({ by: 'size', reverse: true }, [10, 40, 40, 5]);
    const ended = O.moveInOrder(rule.recipe, rule.ord, ['c:NK'], ['c:Mono']);
    assert.deepEqual(keysIn(rule.ord), ['c:Mono', 'c:B', 'c:T', 'c:NK']);
    assert.deepEqual(ended.patch.order, { by: 'size', reverse: true, mode: 'manual', anchors: [{ key: ['c:NK'], after: null }] });
    assert.equal(ended.from, 'rule');

    // an anchor whose target is not in this data waits for it: the group is at its natural place meanwhile
    const withAbsent = oneFactor({ mode: 'manual', anchors: [{ key: ['c:Mono'], after: ['c:Gone'] }] });
    assert.deepEqual(keysIn(withAbsent.ord).slice(0, 4), ['c:B', 'c:T', 'c:NK', 'c:Mono']);
    assert.equal(withAbsent.ord.status.dormant, 1);
});

test('setOrder: a rule replaces a list; the default removes the field; a factor rule; none on a binned factor', () => {
    const { recipe } = oneFactor({ keys: [['c:B']] });
    assert.deepEqual(O.setOrder(recipe, 'groups', { by: 'size' }).patch, { order: { by: 'size' } });
    assert.deepEqual(O.setOrder(recipe, 'groups', null).patch, { order: undefined });
    assert.equal(O.setOrder(oneFactor(null).recipe, 'groups', null), null);
    const set = O.setOrder(recipe, 0, { by: 'name' });
    assert.deepEqual(set.patch.partitionings[0].order, { by: 'name' });
    assert.equal(O.setOrder(O.applyPatch(recipe, set.patch), 0, null).patch.partitionings[0].order, undefined);
    const binned = noProblem({ partitionings: [{ source: { type: 'obs', key: 'n' }, binning: { method: 'equal_count', bins: 3 } }] });
    assert.equal(O.setOrder(binned, 0, { reverse: true }), null);
});

test('reverseOrder: the flag of a rule or of the default (the whole list, mirrored, under Manual: see grouping-anchors.test.mjs)', () => {
    const plain = oneFactor(null).recipe;
    const r1 = O.reverseOrder(plain, 'groups');
    assert.deepEqual(r1.patch.order, { reverse: true });
    assert.equal(O.reverseOrder(O.applyPatch(plain, r1.patch), 'groups').patch.order, undefined);
    const size = oneFactor({ by: 'size' }).recipe;
    assert.deepEqual(O.reverseOrder(size, 'groups').patch.order, { by: 'size', reverse: true });
    assert.deepEqual(O.reverseOrder(oneFactor({ keys: [['c:B'], ['c:T']] }).recipe, 'groups').patch.order, { reverse: true }, 'a legacy list has no rule: reverse is the rule');
    assert.deepEqual(O.reverseOrder(plain, 0).patch.partitionings[0].order, { reverse: true });
});

test('there is no partial state and no Drop unused: a group with an anchor and no cells is a custom row of its own', () => {
    assert.equal(O.dropUnused, undefined);
    const { ord } = oneFactor({ mode: 'manual', anchors: [{ key: ['c:Gone'], after: null }, { key: ['c:B'], after: ['c:Gone'] }] });
    assert.equal(ord.status.state, 'manual');
    assert.deepEqual(ord.all.slice(0, 2).map((g) => [g.key[0], g.index, g.origin]), [['c:Gone', -1, 'custom'], ['c:B', 0, 'custom']]);
});

test('rekeyOrder: the id at a factor\'s place becomes a group level id, in the order and in the settings', () => {
    const recipe = noProblem({ partitionings: [obs('x'), obs('y')], order: { mode: 'manual', anchors: [{ key: ['c:B cell', 'c:1'], after: null }, { key: ['@other', 'c:2'], after: ['c:B cell', 'c:1'] }] },
        groupOverrides: [{ name: 'B cell | 1', key: ['c:B cell', 'c:1'], label: 'b' }, { name: 'x', label: 'no key' }] });
    const out = O.rekeyOrder(recipe, 0);
    assert.deepEqual(out.patch.order.anchors, [{ key: [groupLevelId(['c:B cell']), 'c:1'], after: null },
        { key: [groupLevelId(['@other']), 'c:2'], after: [groupLevelId(['c:B cell']), 'c:1'] }]);
    const legacy = O.rekeyOrder(noProblem({ partitionings: [obs('x'), obs('y')], order: { keys: [['c:B cell', 'c:1']] } }), 0);
    assert.deepEqual(legacy.patch.order.keys, [[groupLevelId(['c:B cell']), 'c:1']]);
    assert.deepEqual(out.patch.groupOverrides[0].key, [groupLevelId(['c:B cell']), 'c:1']);
    assert.deepEqual(out.patch.groupOverrides[1], { name: 'x', label: 'no key' });
    assert.equal(O.rekeyOrder(noProblem({ partitionings: [obs('x')] }), 0), null);
});

// ============================================================================================ status

test('status: a rule\'s state, or manual with the rule under it, how many groups are moved, dormant, or kept inactive', () => {
    assert.equal(oneFactor(null).ord.status.state, 'default');
    assert.equal(oneFactor({ reverse: true }).ord.status.state, 'reversed');
    assert.equal(oneFactor({ by: 'size' }).ord.status.state, 'size');
    assert.equal(oneFactor({ by: 'name' }).ord.status.state, 'name');
    const manual = oneFactor({ by: 'size', mode: 'manual', anchors: [{ key: ['c:Mono'], after: null }, { key: ['c:B'], after: ['c:Gone'] }] }).ord.status;
    assert.deepEqual([manual.state, manual.base, manual.moved, manual.dormant, manual.inactive, manual.legacy], ['manual', 'size', 1, 1, 0, false]);
    const kept = oneFactor({ by: 'name', anchors: [{ key: ['c:Mono'], after: null }] }).ord.status;
    assert.deepEqual([kept.state, kept.moved, kept.inactive], ['name', 0, 1], 'anchors without the mode are kept and apply to nothing');
    assert.equal(oneFactor({ keys: [['c:B']] }).ord.status.legacy, true);
    for (const gone of ['partial', 'none', 'withCells', 'unlisted', 'unfit']) assert.equal(gone in manual, false, gone);
});

test('storedOrder says an order is saved when there is no reply at all', () => {
    assert.equal(O.storedOrder(recipeOf({ partitionings: [obs('x')] })), null);
    assert.deepEqual(O.storedOrder(recipeOf({ partitionings: [obs('x')], order: { keys: [['c:a'], ['c:b']] } })), { kind: 'list', count: 2, reverse: false });
    assert.deepEqual(O.storedOrder(recipeOf({ partitionings: [obs('x')], order: { by: 'size', mode: 'manual', anchors: [{ key: ['c:a'], after: null }] } })), { kind: 'manual', count: 1, reverse: false });
    assert.equal(O.storedOrder(recipeOf({ partitionings: [obs('x')], order: { anchors: [{ key: ['c:a'], after: null }] } })), null, 'anchors that do not apply say nothing');
    assert.deepEqual(O.storedOrder(recipeOf({ partitionings: [obs('x')], order: { by: 'size', reverse: true } })), { kind: 'size', count: 0, reverse: true });
    assert.deepEqual(O.storedOrder(recipeOf({ partitionings: [obs('x')], order: { reverse: true } })), { kind: 'reverse', count: 0, reverse: true });
    assert.equal(O.storedOrder(recipeOf({ partitionings: [obs('x')], order: { by: 'later' } })).kind, 'unknown');
});

// ============================================================================================ link size, round trip

test('a recipe with keys or reverse survives a link, and the size of a list is recorded', async () => {
    const { encodeViewPayload, decodeViewPayload } = await import('../../../static/js/utils/deeplink.js');
    const sizes = {};
    for (const n of [20, 200, 2000]) {
        const keys = Array.from({ length: n }, (_, i) => [c(`Cell type number ${i}`)]);
        const recipe = noProblem({ partitionings: [obs('cell_type')], order: { keys } });
        const payload = await encodeViewPayload({ version: 1, configs: { g1: recipe } });
        const back = await decodeViewPayload(payload);
        assert.deepEqual(back.configs.g1, recipe);
        assert.deepEqual(noProblem(back.configs.g1), recipe);
        sizes[n] = { json: JSON.stringify(recipe.order).length, link: payload.length };
    }
    console.info('group order in a link (bytes of JSON, characters of the link):', JSON.stringify(sizes));
    assert.ok(sizes[2000].link < 60000, 'a list of 2,000 groups stays a link of tens of kilobytes at most');
    assert.ok(sizes[20].link < 600);
    for (const order of [{ reverse: true }, { by: 'size', reverse: true }]) {
        const recipe = noProblem({ partitionings: [obs('x')], order });
        assert.deepEqual((await decodeViewPayload(await encodeViewPayload({ configs: { g: recipe } }))).configs.g, recipe);
        assert.ok(JSON.stringify(order).length < 40);
    }
});

test('colours and names never change with the order: a group keeps the colour the engine\'s index gives it', () => {
    const base = oneFactor(null).ord;
    const moved = oneFactor({ mode: 'manual', anchors: [{ key: ['c:Mono'], after: null }, { key: ['c:B'], after: ['c:Mono'] }] }).ord;
    const colourOf = (ord) => Object.fromEntries(ord.all.map((g) => [g.key[0], g.colour]));
    assert.deepEqual(colourOf(base), colourOf(moved));
    assert.ok(Object.values(colourOf(base)).every((x) => typeof x === 'string' && x !== NO_COLOUR));
});

test('an old link whose levels were hand-ordered shows the engine\'s order, which is the factor\'s order here', () => {
    const levels = ['c:NK', 'c:B', 'c:T'];
    const { ord, rd } = orderOf({ partitionings: [obs('cell_type', { levels })] }, [{ levels }], levels.map((id) => [[id], 3]));
    assert.deepEqual(keysIn(ord), levels);
    assert.deepEqual(ord.all.map((g) => g.index), rd.groups.map((_, i) => i));
    assert.deepEqual(ord.levels, [levels]);
});

test('a level hidden as a small group has cells and is no empty group; a level with no cell is', () => {
    const levels = ['c:A', 'c:B', 'c:C'];
    const { ord } = orderOf({ partitionings: [obs('x')], small: { threshold: 10, mode: 'hide' } },
        [{ levels, counts: [50, 5, 0], categories: levels }], [[['c:A'], 50]]);
    assert.deepEqual(keysIn(ord), ['c:A', 'c:C'], 'B (5 cells, hidden) is not a group of any kind; C has no cell');
    assert.deepEqual(ord.all.map((g) => g.index), [0, -1]);
});

// ---- a drop lands where the line was (drag-placement-fix-082.md 5.1) ----

const DM = await import('./helpers/drag-model.mjs');

// The two exhaustive sweeps over DM.states() (every y of the drop slot, every from/to move) are the suites drag-drop-slot.test.mjs and
// drag-moves.test.mjs: each runs inside its own 120 s budget of test_js_suites.py.

test('the operator\'s Direction list: up first and pinned, neutral last, down free; every base order, every grab', () => {
    for (const base of DM.perms(['up', 'down', 'neutral'])) {
        const order = { mode: 'manual', anchors: [{ key: ['c:up'], after: null, pin: true }, { key: ['c:neutral'], last: true }] };
        const { recipe, rd } = DM.make(base, order, { groupOverrides: [{ name: 'up', key: ['c:up'], label: 'Up!', color: '#ff0000' }] });
        const before = DM.seq(DM.ordOf(recipe, rd));
        for (let from = 0; from < 3; from++) for (let target = 0; target < 3; target++) {
            if (from === target) continue;
            for (const dy of [2, 9, 14, 19, 26]) {
                const slot = DM.dropSlot({ y: target * DM.ROW + dy, rowHeight: DM.ROW, count: 3, from });
                assert.equal(slot.to, target, `base ${base} ${from} onto row ${target} at dy ${dy}`);
                const r = DM.move(recipe, rd, from, slot.to);
                assert.deepEqual(DM.seq(DM.ordOf(r.recipe, rd)), DM.expectMove(before, from, target), `base ${base} ${from} to ${target} dy ${dy}`);
            }
        }
    }
});

test('moves from every reachable state (a guard): exact landing, the fallback not taken', () => {
    const start = (order) => DM.make(['up', 'down', 'neutral'], order);
    const ANCH = (a) => ({ mode: 'manual', anchors: a });
    const starts = [
        start(ANCH([{ key: ['c:up'], after: null, pin: true }, { key: ['c:neutral'], last: true }])),
        start(null), start({ by: 'size' }),
        start(ANCH([{ key: ['c:up'], after: null, pin: true }, { key: ['c:down'], after: ['c:up'], pin: true }, { key: ['c:neutral'], after: ['c:down'], pin: true }])),
        start(ANCH([{ key: ['c:neutral'], last: true, pin: true }]))
    ];
    for (const s0 of starts) {
        const seen = new Set();
        const queue = [s0.recipe];
        const f0 = O.ANCHOR_DEBUG.fallbacks;
        while (queue.length) {
            const recipe = queue.shift();
            const id = JSON.stringify(recipe.order || null);
            if (seen.has(id)) continue;
            seen.add(id);
            const before = DM.seq(DM.ordOf(recipe, s0.rd));
            for (let from = 0; from < 3; from++) for (let to = 0; to < 3; to++) {
                if (from === to) continue;
                const r = DM.move(recipe, s0.rd, from, to);
                assert.deepEqual(DM.seq(DM.ordOf(r.recipe, s0.rd)), DM.expectMove(before, from, to));
                queue.push(r.recipe);
            }
        }
        assert.equal(O.ANCHOR_DEBUG.fallbacks, f0, 'the fallback is not taken from a reachable state');
    }
});

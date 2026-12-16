/**
 * The display order and the groups turned off of a grouping, as the page makes them (utils/grouping-order.js `groupingOrder`), written as vectors
 * for the Python port the plot specification's numbers use (annzarro/agent/plotspec/evaluators/_grouping_page.py,
 * held to these by annzarro/tests/agent/plotspec/test_grouping_page.py).
 *
 * Each vector is `{name, recipe, reply, expected}`: `reply` is what the product answers for the grouping (`partitionings[i].levels` as `{id, n}`
 * and `groups` as `{key, n}`), `expected` what the page's function gives for it: `order` (the group ids `g:<key>` of every group in display
 * order, the empty ones included), `off` (the ids turned off) and `groups` (the reply index at each place of a group with cells).
 *
 * Rewrite with `UPDATE_VECTORS=1 node --test annzarro/tests/js/grouping-page-vectors.test.mjs` after a deliberate change.
 * Run:  node --test annzarro/tests/js/grouping-page-vectors.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const { groupingOrder } = await import('../../../static/js/utils/grouping-order.js');
const { normalizeGrouping } = await import('../../../static/js/utils/cell-grouping.js');
const { groupLevelId } = await import('../../../static/js/utils/level-id.js');

const FILE = new URL('../data/grouping_page_vectors.json', import.meta.url);
const c = (name) => `c:${name}`;
const part = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });
const recipeOf = (raw) => normalizeGrouping({ version: 1, ...raw }).recipe;

/** A reply of the product: per factor its levels with their cells, the groups with their cells. */
const reply = (factors, groups) => ({
    partitionings: factors.map((levels) => ({ kind: 'categorical', levels: levels.map(([id, n]) => ({ id, n })) })),
    groups: groups.map(([key, n]) => ({ key, n }))
});

/** The reading the page's `groupingOrder` takes: levels as ids, counts as a list. */
const reading = (r) => ({ ...r, partitionings: r.partitionings.map((p) => ({ ...p, levels: p.levels.map((l) => l.id), counts: p.levels.map((l) => l.n) })) });

const ONE = [[c('a'), 40], [c('b'), 30], [c('c'), 20], [c('d'), 0], ['@na', 5]];
const ONE_GROUPS = [[[c('a')], 40], [[c('b')], 30], [[c('c')], 20], [['@na'], 5]];
const TWO = [[[c('a'), 'x'], 3], [[c('a'), 'y'], 10], [[c('b'), 'x'], 7], [[c('c'), 'y'], 1]];

const CASES = [
    ['one factor, default order, an empty level padded', { partitionings: [part('p')] }, reply([ONE], ONE_GROUPS)],
    ['one factor, by size', { partitionings: [part('p')], order: { by: 'size' } }, reply([ONE], ONE_GROUPS)],
    ['one factor, by size, reversed', { partitionings: [part('p')], order: { by: 'size', reverse: true } }, reply([ONE], ONE_GROUPS)],
    ['one factor, reversed', { partitionings: [part('p')], order: { reverse: true } }, reply([ONE], ONE_GROUPS)],
    ['one factor, a group off (except)', { partitionings: [part('p')], visible: { mode: 'except', keys: [[c('b')]] } }, reply([ONE], ONE_GROUPS)],
    ['one factor, only two on', { partitionings: [part('p')], visible: { mode: 'only', keys: [[c('a')], [c('c')]] } }, reply([ONE], ONE_GROUPS)],
    ['one factor, the empty group off and a group no cell has named', { partitionings: [part('p')], visible: { mode: 'except', keys: [[c('d')], [c('zzz')]] } }, reply([ONE], ONE_GROUPS)],
    ['one factor, size order with a group off', { partitionings: [part('p')], order: { by: 'size' }, visible: { mode: 'except', keys: [[c('a')]] } }, reply([ONE], ONE_GROUPS)],
    ['one factor, a collected small group last', { partitionings: [part('p')], small: { threshold: 25, mode: 'collect' }, order: { by: 'size', reverse: true } },
        reply([[[c('a'), 40], [c('b'), 30], [c('c'), 20], [c('d'), 3]]], [[[c('a')], 40], [[c('b')], 30], [['@small'], 23]])],
    ['two factors, default', { partitionings: [part('p'), part('q')] }, reply([[[c('a'), 13], [c('b'), 7], [c('c'), 1]], [['x', 10], ['y', 11]]], TWO)],
    ['two factors, by size', { partitionings: [part('p'), part('q')], order: { by: 'size' } },
        reply([[[c('a'), 13], [c('b'), 7], [c('c'), 1]], [['x', 10], ['y', 11]]], TWO)],
    ['two factors, a group off', { partitionings: [part('p'), part('q')], visible: { mode: 'except', keys: [[c('a'), 'y']] } },
        reply([[[c('a'), 13], [c('b'), 7], [c('c'), 1]], [['x', 10], ['y', 11]]], TWO)],
    ['two factors with a tie in size', { partitionings: [part('p'), part('q')], order: { by: 'size', reverse: true } },
        reply([[[c('a'), 10], [c('b'), 10]], [['x', 10], ['y', 10]]], [[[c('a'), 'x'], 5], [[c('a'), 'y'], 5], [[c('b'), 'x'], 5], [[c('b'), 'y'], 5]])]
];

function expectedOf(recipe, r) {
    const ord = groupingOrder(recipe, reading(r), undefined, {});
    return {
        order: ord.all.map((g) => groupLevelId(g.key)),
        off: ord.all.filter((g) => g.off).map((g) => groupLevelId(g.key)),
        groups: Array.from(ord.groups)
    };
}

test('the vectors of the display order and the groups turned off are what the page gives', () => {
    const now = CASES.map(([name, raw, r]) => {
        const recipe = recipeOf(raw);
        return { name, recipe, reply: r, expected: expectedOf(recipe, r) };
    });
    if (process.env.UPDATE_VECTORS) fs.writeFileSync(FILE, JSON.stringify(now, null, 1) + '\n');
    assert.deepEqual(JSON.parse(fs.readFileSync(FILE, 'utf8')), JSON.parse(JSON.stringify(now)));
});

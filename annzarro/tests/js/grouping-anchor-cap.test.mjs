/**
 * The stored places and the groups limit (order-only-custom-082.md 9): the normalizer keeps at most `limits.groups` anchors, the limit in
 * force (the administrator can raise it to 20,000). Freeze all writes one place per row and the places of the saved records no row has stay,
 * so it must never write more than that: a chain cut by the normalizer would put the groups after the cut under the rule on the next load.
 * Where it would, Freeze all is off and says why. A view that already holds more places loads, with the first `limit` of them.
 *
 * Run:  node --test annzarro/tests/js/grouping-anchor-cap.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const O = await import('../../../static/js/utils/grouping-order.js');
const B = await import('../../../static/js/panels/cell-grouping/bulk-actions.js');
const { normalizeGrouping, groupNames, generatedGroupNames } = await import('../../../static/js/utils/cell-grouping.js');
const { groupingColours } = await import('../../../static/js/utils/grouping-colours.js');
const { Policy } = await import('../../../static/js/policy.js');

async function serve(values) {
    globalThis.fetch = async () => ({ ok: true, status: 200, headers: { get: () => 'v-test' }, json: async () => ({ version: `v-${JSON.stringify(values)}`, values }) });
    await Policy.load();
}
test.afterEach(async () => { await serve({}); });

const c = (n) => `c:${n}`;
const x = () => ({ source: { type: 'obs', key: 'x' } });

/** A one-factor grouping of `n` groups; `anchors` as stored; the order of the list as the model gives it. */
function world(n, anchors = []) {
    const levels = Array.from({ length: n }, (_, i) => c(`g${i}`));
    const recipe = normalizeGrouping({ version: 1, partitionings: [x()], ...(anchors.length ? { order: { mode: 'manual', anchors } } : {}) }).recipe;
    const reply = { partitionings: [{ levels, categories: levels, counts: levels.map(() => 3) }], groups: levels.map((id) => ({ key: [id], n: 3 })), n_shown: 3 * n };
    const generated = generatedGroupNames(recipe, reply);
    const got = groupingColours(recipe, reply, generated);
    const ordOf = (r) => O.groupingOrder(r, reply, groupNames(r, reply), { generated, colours: { factors: got.factors, groups: got.groups } });
    return { recipe, ordOf, ord: ordOf(recipe), reply };
}
const held = (count) => Array.from({ length: count }, (_, i) => ({ key: [c(`h${i}`), c('z')], last: true }));
const listOf = (ord) => ord.all.filter((g) => !g.small).map((g) => g.key[0]);

test('with the limit raised, Freeze all on 5,000 groups keeps every place through the normalizer and the list is the same', async () => {
    await serve({ 'limits.groups': 20000 });
    const w = world(5000);
    const out = O.freezeAll(w.recipe, w.ord);
    assert.ok(out, 'Freeze all fits under the raised limit');
    const next = O.applyPatch(w.recipe, out.patch);
    assert.equal(next.order.anchors.length, 5000);
    const back = normalizeGrouping(next);
    assert.equal(back.recipe.order.anchors.length, 5000, 'the normalizer keeps them all');
    assert.deepEqual(back.problems, []);
    assert.deepEqual(listOf(w.ordOf(back.recipe)), listOf(w.ord));
});

test('at the default limit, Freeze all that would store more places than a grouping keeps is off, says why, and writes nothing', () => {
    const w = world(1990, held(30));
    assert.equal(w.ord.missing.length, 30);
    assert.deepEqual(O.freezeCap(w.recipe, w.ord), { need: 2020, cap: 2000 });
    assert.equal(O.freezeAll(w.recipe, w.ord), null, 'never writes a chain the normalizer would cut');
    const item = B.bulkItems(w.recipe, w.ord, { question() {}, run() {}, freezeNow() {} }).find((d) => d.id === 'freeze');
    assert.equal(item.enabled, false);
    assert.equal(item.label, 'Freeze all (1,990)');
    assert.equal(item.off, 'Freeze all would save 2,020 places, and a grouping keeps 2,000. Drop the groups under Not in these groups first.');
    // dropping the records brings it back under the cap
    const dropped = normalizeGrouping(O.applyPatch(w.recipe, O.dropMissing(w.recipe, w.ord).patch)).recipe;
    const again = w.ordOf(dropped);
    assert.equal(O.freezeCap(dropped, again), null);
    assert.equal(O.freezeAll(dropped, again).count, 1990);
});

test('the same grouping with exactly the limit of places freezes; one more does not', () => {
    const fits = world(1970, held(30));
    assert.equal(O.freezeCap(fits.recipe, fits.ord), null, '2,000 places');
    assert.ok(O.freezeAll(fits.recipe, fits.ord));
    const over = world(1971, held(30));
    assert.deepEqual(O.freezeCap(over.recipe, over.ord), { need: 2001, cap: 2000 });
});

test('a stored view with more places than the limit loads: the first ones are kept, the problem is reported, no group is lost', () => {
    const w = world(10, held(2500));
    assert.equal(w.recipe.order.anchors.length, 2000, 'cut at the limit');
    assert.equal(normalizeGrouping({ version: 1, partitionings: [x()], order: { mode: 'manual', anchors: held(2500) } }).problems.some((p) => p.field === 'order.anchors'), true);
    assert.equal(w.ord.all.filter((g) => !g.small).length, 10, 'every group of the list is there, once');
    assert.equal(w.ord.missing.length, 2000, 'and what is kept is listed');
});

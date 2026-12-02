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

// ============================================================================================ a move at the cap (0.8.3, C1)
// A writer never stores more places than the limit: it refuses, with no patch, so the normalizer's cut is not reachable from an edit.

const pinned = (name, after) => ({ key: [c(name)], after: after === null ? null : [c(after)], pin: true });
/** 7 rows g0..g6, a cap of 6; g0..g4 hold a pinned place each and the saved record `h0` holds the sixth. g5 and g6 hold none. */
const full = () => world(7, [pinned('g0', null), pinned('g1', 'g0'), pinned('g2', 'g1'), pinned('g3', 'g2'), pinned('g4', 'g3'), { key: [c('h0'), c('z')], last: true }]);

test('at the cap, a move that needs a new place is refused: no patch, and it names the places held by missing records', async () => {
    await serve({ 'limits.groups': 6 });
    const w = full();
    assert.equal(w.recipe.order.anchors.length, 6);
    assert.equal(w.ord.missing.length, 1);
    const out = O.moveInOrder(w.recipe, w.ord, [c('g6')], [c('g5')]);
    assert.deepEqual(out, { refused: 'cap', cap: 6, held: 1 });
    assert.equal(out.patch, undefined);
    const frozen = O.freezeGroup(w.recipe, w.ord, [c('g5')]);
    assert.deepEqual(frozen, { refused: 'cap', cap: 6, held: 1 }, 'a single Freeze needs a place too');
});

test('at the cap, with no record held, the refusal says there is none to drop', async () => {
    await serve({ 'limits.groups': 5 });
    const w = world(7, [pinned('g0', null), pinned('g1', 'g0'), pinned('g2', 'g1'), pinned('g3', 'g2'), pinned('g4', 'g3')]);
    assert.deepEqual(O.moveInOrder(w.recipe, w.ord, [c('g6')], [c('g5')]), { refused: 'cap', cap: 5, held: 0 });
});

test('at the cap, the move of a group that has its place already, and a move back that prunes one, are made', async () => {
    await serve({ 'limits.groups': 6 });
    const w = full();
    const own = O.moveInOrder(w.recipe, w.ord, [c('g2')], [c('g0')]);
    assert.ok(own.patch, 'g2 has its place: the move rewrites it');
    assert.ok(own.patch.order.anchors.length <= 6);
    // unpinned places: a move back to the natural place drops the place, so it fits under the cap
    const swaps = world(8, [{ key: [c('g1')], after: [c('g2')] }, { key: [c('g3')], after: [c('g4')] }, { key: [c('g5')], after: [c('g6')] },
        ...[0, 1, 2].map((i) => ({ key: [c(`h${i}`), c('z')], last: true }))]);
    assert.equal(swaps.recipe.order.anchors.length, 6);
    const back = O.moveInOrder(swaps.recipe, swaps.ord, [c('g1')], [c('g2')]);
    assert.ok(back.patch, 'the way back to the natural place passes');
    assert.ok(back.patch.order.anchors.length < 6);
});

test('"Use this order in the grouping" over the cap is refused', async () => {
    await serve({ 'limits.groups': 6 });
    const w = world(8, [pinned('g0', null), pinned('g1', 'g0')]);
    // the reverse of the list: every row but one moves, which needs seven places
    const keys = listOf(w.ord).slice().reverse().map((k) => [k]);
    const out = O.orderFromPlot(w.recipe, w.ord, keys);
    assert.equal(out.refused, 'cap');
    assert.equal(out.cap, 6);
});

test('the sentences name the group and the way out', async () => {
    const { VOCABULARY } = await import('../../../static/js/utils/vocabulary.js');
    const S = VOCABULARY.order.say;
    assert.equal(S.moveCap('NK cell', 2000, 3), 'NK cell was not moved: the grouping keeps 2,000 places, and all are in use. Drop the groups under Not in these groups first.');
    assert.equal(S.moveCap('NK cell', 2000, 0), 'NK cell was not moved: the grouping keeps 2,000 places, and all are in use. Reset a group that no longer needs its place first.');
    assert.equal(S.freezeOneCap('B', 6, 0), 'B was not frozen: the grouping keeps 6 places, and all are in use. Reset a group that no longer needs its place first.');
    assert.equal(S.pushCap(6, 1), 'The order was not taken over: it needs more than the 6 places a grouping keeps. Drop the groups under Not in these groups first.');
});

function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }

test('property, cap of 6: after every edit that returns a patch, the normalizer reports no bad order and keeps exactly the places the patch holds', async () => {
    await serve({ 'limits.groups': 6 });
    let refused = 0;
    let made = 0;
    for (let seed = 1; seed <= 80; seed++) {
        const r = rng(seed);
        const pick = (l) => l[Math.floor(r() * l.length)];
        const n = 4 + Math.floor(r() * 9);
        let w = world(n);
        for (let step = 0; step < 40; step++) {
            const list = listOf(w.ord);
            const kind = pick(['move', 'move', 'move', 'freeze', 'plot']);
            let out;
            if (kind === 'move') {
                const x = pick(list);
                const rest = list.filter((l) => l !== x);
                out = O.moveInOrder(w.recipe, w.ord, [x], r() < 0.2 ? null : [pick(rest)]);
            } else if (kind === 'freeze') {
                out = O.freezeGroup(w.recipe, w.ord, [pick(list)]);
            } else {
                out = O.orderFromPlot(w.recipe, w.ord, list.slice().sort(() => r() - 0.5).map((k) => [k]));
            }
            if (!out) continue;
            if (out.refused) { refused++; assert.equal(out.patch, undefined); continue; }
            made++;
            const next = O.applyPatch(w.recipe, out.patch);
            const stored = (next.order && next.order.anchors) || [];
            assert.ok(stored.length <= 6, `seed ${seed} step ${step}: ${kind} stores ${stored.length} places`);
            const back = normalizeGrouping(next);
            assert.equal(back.problems.filter((p) => p.reason === 'bad_order').length, 0, `seed ${seed} step ${step}: the normalizer cut or dropped places`);
            assert.deepEqual((back.recipe.order && back.recipe.order.anchors) || [], stored);
            w = { ...w, recipe: back.recipe, ord: w.ordOf(back.recipe) };
        }
    }
    assert.ok(refused > 20 && made > 100, `the sweep reached the cap and moved on (${refused} refused, ${made} made)`);
});

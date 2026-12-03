/**
 * Which groups are shown, stored as `recipe.visible` (panels-groups-083.md 3, slice V1): the shorter of two lists, the migration of the
 * `off: true` entries of 0.8.2, off is not custom, the writers, and a seeded property test of the stored form.
 *
 * Run:  node --test annzarro/tests/js/group-visible.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const O = await import('../../../static/js/utils/grouping-order.js');
const V = await import('../../../static/js/utils/group-visible.js');
const { normalizeGrouping, groupNames, generatedGroupNames, groupingHasher } = await import('../../../static/js/utils/cell-grouping.js');
const { groupingColours } = await import('../../../static/js/utils/grouping-colours.js');
const { keyText } = await import('../../../static/js/utils/order-schema.js');
const { summarizeGrouping } = await import('../../../static/js/panels/summaries/cell-grouping.js');

const obs = (key) => ({ source: { type: 'obs', key } });
const c = (name) => `c:${name}`;
const k = (name) => [c(name)];
const recipeOf = (raw) => normalizeGrouping({ version: 1, ...raw });

/** `n` groups g0..g{n-1} (cells 10 each, `counts` overrides) over one factor, read the way the seam reads them. */
function world(raw, n, counts = {}, extra = {}) {
    const levels = Array.from({ length: n }, (_, i) => c(`g${i}`));
    const { recipe, problems } = recipeOf({ partitionings: [obs('x')], ...raw });
    const sizes = levels.map((id) => (id in counts ? counts[id] : 10));
    const rd = { partitionings: [{ levels, counts: sizes, ...extra }], groups: levels.map((id, i) => ({ key: [id], n: sizes[i] })).filter((g) => g.n > 0) };
    const generated = generatedGroupNames(recipe, rd);
    const got = groupingColours(recipe, rd, generated);
    const ord = O.groupingOrder(recipe, rd, groupNames(recipe, rd), { generated, colours: { factors: got.factors, groups: got.groups } });
    return { recipe, problems, ord, levels };
}
const apply = (recipe, out) => normalizeGrouping(O.applyPatch(recipe, out.patch)).recipe;
const offNames = (ord) => ord.all.filter((g) => g.off).map((g) => g.key[0].slice(2));

// ============================================================================================ the stored form

test('normalizeVisible: the two modes, one key once, a bad key dropped and reported, an unknown mode drops the field', () => {
    const bad = [];
    const n = (raw) => V.normalizeVisible(raw, (f, r) => bad.push([f, r]));
    assert.deepEqual(n({ mode: 'except', keys: [k('a'), k('b'), k('a')] }), { mode: 'except', keys: [k('a'), k('b')] });
    assert.deepEqual(n({ mode: 'only', keys: [] }), { mode: 'only', keys: [] }, 'every group off is valid');
    assert.equal(n({ mode: 'except', keys: [] }), null, 'no exception is the same as absent');
    assert.deepEqual(bad, []);
    assert.deepEqual(n({ mode: 'only', keys: [k('a'), 'nope', ['@small'], []] }), { mode: 'only', keys: [k('a')] });
    assert.equal(bad.length, 3, 'each bad key is reported');
    bad.length = 0;
    assert.equal(n({ mode: 'sideways', keys: [k('a')] }), null);
    assert.equal(n('x'), null);
    assert.deepEqual(bad.map((b) => b[1]), ['bad_visible', 'bad_visible']);
    assert.deepEqual(n({ mode: 'except', keys: [k('a')], extra: 7 }), { mode: 'except', keys: [k('a')], extra: 7 }, 'unknown fields are kept');
});

test('a stored visible survives the normalizer unchanged and is a display field: not in the hash', () => {
    const raw = { partitionings: [obs('x')], visible: { mode: 'only', keys: [k('a')] } };
    const r = recipeOf(raw);
    assert.deepEqual(r.recipe.visible, raw.visible);
    assert.deepEqual(r.problems, []);
    assert.deepEqual(normalizeGrouping(r.recipe).recipe, r.recipe);
    const plain = recipeOf({ partitionings: [obs('x')] }).recipe;
    assert.equal(groupingHasher(plain)(plain), groupingHasher(r.recipe)(r.recipe));
});

// ============================================================================================ visibleFor, the rule of the shorter list

const rows10 = Array.from({ length: 10 }, (_, i) => k(`g${i}`));
const offOf = (...ids) => new Set(ids.map((i) => keyText(k(`g${i}`))));

test('visibleFor over 10 rows: the shorter list is stored, a tie keeps the mode, none starts as except', () => {
    let st = V.visibleFor(null, rows10, offOf(0));
    assert.deepEqual([st.visible.mode, st.visible.keys.length, st.flipped], ['except', 1, null]);
    st = V.visibleFor(st.visible, rows10, offOf(0, 1, 2, 3, 4));
    assert.deepEqual([st.visible.mode, st.visible.keys.length, st.flipped], ['except', 5, null], '5 off of 10 stays except');
    st = V.visibleFor(st.visible, rows10, offOf(0, 1, 2, 3, 4, 5));
    assert.deepEqual([st.visible.mode, st.visible.keys.map((x) => x[0]), st.flipped], ['only', ['c:g6', 'c:g7', 'c:g8', 'c:g9'], 'only'], '6 off: the 4 that are on');
    st = V.visibleFor(st.visible, rows10, offOf(0, 1, 2, 3, 4));
    assert.deepEqual([st.visible.mode, st.visible.keys.length, st.flipped], ['only', 5, null], 'back to 5 off stays only (a tie)');
    st = V.visibleFor(st.visible, rows10, offOf(0, 1, 2, 3));
    assert.deepEqual([st.visible.mode, st.visible.keys.map((x) => x[0]), st.flipped], ['except', ['c:g0', 'c:g1', 'c:g2', 'c:g3'], 'except'], '4 off: except again');
    assert.deepEqual(V.visibleFor(null, rows10, offOf(...Array(10).keys())).visible, { mode: 'only', keys: [] }, 'every row off');
    assert.equal(V.visibleFor({ mode: 'only', keys: [k('g1')] }, rows10, new Set()).visible, null, 'none off: nothing stored');
    assert.equal(V.visibleFor(null, rows10, new Set()).visible, null);
});

test('visibleFor: show only one of 2,000 stores one key; one of 2 keeps the mode', () => {
    const big = Array.from({ length: 2000 }, (_, i) => k(`g${i}`));
    const off = new Set(big.slice(1).map(keyText));
    const one = V.visibleFor(null, big, off);
    assert.deepEqual([one.visible.mode, one.visible.keys.length], ['only', 1]);
    const two = V.visibleFor(null, big.slice(0, 2), new Set([keyText(big[1])]));
    assert.deepEqual([two.visible.mode, two.visible.keys.length, two.flipped], ['except', 1, null], 'one of two is a tie');
});

test('visibleFor: named keys that are no row stay while the mode stays and go at a change; a list over the limit drops the oldest and counts them', () => {
    const rows = rows10.slice(0, 4);
    const prev = { mode: 'except', keys: [k('stale1'), k('stale2'), k('g0')] };
    const kept = V.visibleFor(prev, rows, new Set([keyText(k('g0')), keyText(k('g1'))]));
    assert.deepEqual(kept.visible.keys.map((x) => x[0]), ['c:stale1', 'c:stale2', 'c:g0', 'c:g1'], 'stale keys stay under the same mode');
    assert.equal(kept.lost, 0);
    const flip = V.visibleFor(prev, rows, new Set(rows.map(keyText).slice(0, 3)));
    assert.equal(flip.visible.mode, 'only');
    assert.deepEqual(flip.visible.keys.map((x) => x[0]), ['c:g3'], 'a change of the mode leaves them out');
});

test('visibleFor: past limit(groups) the oldest stale keys go and lost says how many', async () => {
    const { Policy } = await import('../../../static/js/policy.js');
    globalThis.fetch = async () => ({ ok: true, status: 200, headers: { get: () => 'v-cap' }, json: async () => ({ version: 'v-cap', values: { 'limits.groups': 4 } }) });
    await Policy.load();
    try {
        const rows = rows10.slice(0, 5);
        const prev = { mode: 'except', keys: [k('s1'), k('s2'), k('s3')] };
        const out = V.visibleFor(prev, rows, new Set([keyText(k('g0')), keyText(k('g1'))]));
        assert.equal(out.visible.keys.length, 4);
        assert.deepEqual(out.visible.keys.map((x) => x[0]), ['c:s2', 'c:s3', 'c:g0', 'c:g1'], 'the oldest stale key went');
        assert.equal(out.lost, 1);
    } finally {
        globalThis.fetch = async () => ({ ok: true, status: 200, headers: { get: () => 'v-0' }, json: async () => ({ version: 'v-0', values: {} }) });
        await Policy.load();
    }
});

test('property: 2,000 random toggles; the off rows read back through groupingOrder are the wanted ones, no key twice, the list is the shorter', () => {
    let seed = 12345;
    const rand = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
    for (let round = 0; round < 40; round++) {
        const n = 3 + Math.floor(rand() * 20);
        let recipe = recipeOf({ partitionings: [obs('x')] }).recipe;
        let want = new Set();
        for (let step = 0; step < 50; step++) {
            const { ord } = world({ ...recipe }, n);
            const i = Math.floor(rand() * n);
            const key = k(`g${i}`);
            const off = !want.has(`g${i}`);
            const out = O.setGroupOff(recipe, ord, key, off);
            if (off) want.add(`g${i}`); else want.delete(`g${i}`);
            if (out) recipe = apply(recipe, out);
            const back = world({ ...recipe }, n).ord;
            assert.deepEqual(new Set(offNames(back)), new Set([...want].map((x) => x)), `round ${round} step ${step}`);
            const keys = recipe.visible ? recipe.visible.keys.map(keyText) : [];
            assert.equal(new Set(keys).size, keys.length, 'no key twice');
            assert.ok(keys.length <= Math.max(want.size, n - want.size), `the list is the shorter (${keys.length} for ${want.size} of ${n})`);
        }
    }
});

// ============================================================================================ the migration of 0.8.2

test('migration: off entries give visible their keys and keep the entry without off; union with an except list; removal from an only list; twice is the same', () => {
    const raw = { partitionings: [obs('x')], groupOverrides: [{ name: 'A', key: k('A'), off: true }, { name: 'B', key: k('B'), off: true, label: 'Bee' }] };
    const r = recipeOf(raw);
    assert.deepEqual(r.recipe.visible, { mode: 'except', keys: [k('A'), k('B')] });
    assert.deepEqual(r.recipe.groupOverrides, [{ name: 'A', key: k('A') }, { name: 'B', key: k('B'), label: 'Bee' }]);
    assert.deepEqual(normalizeGrouping(r.recipe), { recipe: r.recipe, problems: [] }, 'normalizing again changes nothing and reports nothing');
    const union = recipeOf({ ...raw, visible: { mode: 'except', keys: [k('Z'), k('A')] } });
    assert.deepEqual(union.recipe.visible.keys, [k('Z'), k('A'), k('B')]);
    const only = recipeOf({ ...raw, visible: { mode: 'only', keys: [k('A'), k('C')] } });
    assert.deepEqual(only.recipe.visible, { mode: 'only', keys: [k('C')] }, 'an entry said off: its key is taken out of an only list');
    const keyless = recipeOf({ partitionings: [obs('x')], groupOverrides: [{ name: 'D', off: true }] });
    assert.deepEqual(keyless.problems.map((p) => p.reason), ['bad_group_overrides'], 'a switch with no key is reported as before');
    assert.equal(keyless.recipe.visible, undefined);
});

test('a 0.8.2 link: the migrated group is off, not custom, and its entry is inert; the added group that has no cell stays listed, custom, off', () => {
    const raw = { groupOverrides: [{ name: 'g1', key: k('g1'), off: true }, { name: 'g2', key: k('g2'), off: true, label: 'Two' }, { name: 'Gone', key: k('Gone'), off: true }] };
    const { recipe, ord } = world(raw, 4);
    const by = Object.fromEntries(ord.all.map((g) => [g.key[0], g]));
    assert.deepEqual([by['c:g1'].off, by['c:g1'].offOwn, by['c:g1'].origin, by['c:g1'].saved, by['c:g1'].inert], [true, true, 'derived', [], true]);
    assert.deepEqual([by['c:g2'].off, by['c:g2'].origin, by['c:g2'].saved], [true, 'custom', ['name']]);
    assert.deepEqual([by['c:Gone'].index, by['c:Gone'].off, by['c:Gone'].origin, by['c:Gone'].saved, by['c:Gone'].inert], [-1, true, 'custom', ['added'], false]);
    assert.deepEqual(recipe.visible.keys, [k('g1'), k('g2'), k('Gone')]);
    assert.equal(recipe.groupOverrides.length, 3, 'the three entries stay');
    assert.ok(recipe.groupOverrides.every((o) => o.off === undefined));
    assert.equal(O.savedGroupCount(recipe), 3, 'an inert entry still counts until it is dropped');
    // an entry that sets nothing, on a level the data lists with no cell, is inert too
    const listed = world({ groupOverrides: [{ name: 'g3', key: k('g3') }] }, 4, { 'c:g3': 0 });
    const g3 = listed.ord.all.find((g) => g.key[0] === 'c:g3');
    assert.deepEqual([g3.index, g3.saved, g3.origin, g3.inert], [-1, [], 'derived', true]);
});

test('withoutInertEntries drops the entries that set nothing on a group that exists, keeps the others, and is the same object when there is none', () => {
    const raw = { groupOverrides: [{ name: 'g1', key: k('g1'), off: true }, { name: 'g2', key: k('g2'), label: 'Two' }, { name: 'Gone', key: k('Gone') }] };
    const { recipe, ord } = world(raw, 4);
    const pruned = O.withoutInertEntries(recipe, ord);
    assert.deepEqual(pruned.groupOverrides.map((o) => o.name), ['g2', 'Gone']);
    assert.equal(pruned.visible, recipe.visible, 'the switch stays');
    const none = world({ groupOverrides: [{ name: 'g2', key: k('g2'), label: 'Two' }] }, 4);
    assert.equal(O.withoutInertEntries(none.recipe, none.ord), none.recipe);
    assert.equal(O.withoutInertEntries(world({}, 3).recipe, world({}, 3).ord).groupOverrides, undefined);
});

// ============================================================================================ off is not custom

test('off is not custom: the row is derived with nothing saved, and Reset and Drop do not apply; a custom group that is off keeps its name when Reset leaves the switch', () => {
    const { recipe, ord } = world({}, 5);
    const out = O.setGroupOff(recipe, ord, k('g2'), true);
    const next = apply(recipe, out);
    const off = world({ ...next }, 5).ord.all.find((g) => g.key[0] === 'c:g2');
    assert.deepEqual([off.off, off.offOwn, off.origin, off.saved, off.entry], [true, true, 'derived', [], null]);
    assert.equal(O.dropGroup(next, world({ ...next }, 5).ord, k('g2')), null, 'nothing is saved for it: no Reset');
    assert.equal(O.savedGroupCount(next), 0, 'and it takes no place among the saved groups');
    // renamed and off: Reset takes the name and leaves the switch
    const named = apply(next, { patch: { groupOverrides: [{ name: 'g2', key: k('g2'), label: 'Two' }] } });
    const ordN = world({ ...named }, 5).ord;
    assert.deepEqual(ordN.all.find((g) => g.key[0] === 'c:g2').saved, ['name']);
    const reset = apply(named, O.dropGroup(named, ordN, k('g2')));
    assert.equal(reset.groupOverrides, undefined);
    assert.deepEqual(reset.visible, named.visible, 'Reset leaves the switch');
    assert.equal(world({ ...reset }, 5).ord.all.find((g) => g.key[0] === 'c:g2').off, true);
});

test('freezing a group that is off keeps its switch; freezing one that an inner grouping turned off writes its own', () => {
    const { recipe, ord } = world({}, 5);
    const off = apply(recipe, O.setGroupOff(recipe, ord, k('g1'), true));
    const frozen = apply(off, O.freezeGroup(off, world({ ...off }, 5).ord, k('g1')));
    assert.deepEqual(frozen.visible, off.visible);
    assert.equal(frozen.groupOverrides[0].off, undefined);
    assert.equal(world({ ...frozen }, 5).ord.all.find((g) => g.key[0] === 'c:g1').origin, 'custom', 'frozen is custom');
    // the inherited one
    const inner = 'g:["c:T"]';
    const levels = [inner, 'g:["c:B"]'];
    const { recipe: r2, problems } = recipeOf({ partitionings: [obs('a'), obs('b')] });
    assert.deepEqual(problems, []);
    const rd = { partitionings: [{ levels, counts: [3, 3], off: [inner], offIn: 'Cell types' }, { levels: ['c:x'], counts: [6] }], groups: [{ key: [inner, 'c:x'], n: 3 }, { key: ['g:["c:B"]', 'c:x'], n: 3 }] };
    const gen = generatedGroupNames(r2, rd);
    const got = groupingColours(r2, rd, gen);
    const o2 = O.groupingOrder(r2, rd, groupNames(r2, rd), { generated: gen, colours: { factors: got.factors, groups: got.groups } });
    const row = o2.all.find((g) => g.key[0] === inner);
    assert.deepEqual([row.off, row.offOwn], [true, false]);
    assert.deepEqual(O.freezeGroup(r2, o2, [inner, 'c:x']).patch.visible, { mode: 'except', keys: [[inner, 'c:x']] });
});

test('resetAll turns every group on and counts the switch; dropGroup leaves visible; rekeyOrder rewrites its keys', () => {
    const { recipe, ord } = world({ groupOverrides: [{ name: 'g0', key: k('g0'), label: 'Zero' }] }, 5);
    const off = apply(recipe, O.setGroupOff(recipe, ord, k('g3'), true));
    const all = O.resetAll(off);
    assert.equal(all.count, 2, 'the entry and the switch');
    assert.equal(O.applyPatch(off, all.patch).visible, undefined);
    assert.equal(O.resetAll(apply(recipe, { patch: { visible: undefined } })).count, 1);
    const rekey = O.rekeyOrder({ ...off, partitionings: [obs('x'), obs('y')] }, 0);
    assert.deepEqual(rekey.patch.visible.keys[0], ['g:["c:g3"]']);
    assert.equal(rekey.patch.visible.mode, 'except');
});

test('turnAllOn clears visible whatever its mode and counts the rows that were off plus the named keys that are no row', () => {
    const { recipe, ord } = world({ visible: { mode: 'except', keys: [k('g1'), k('ghost')] } }, 4);
    const out = O.turnAllOn(recipe, ord);
    assert.deepEqual(out.patch, { visible: undefined });
    assert.equal(out.count, 2);
    const only = world({ visible: { mode: 'only', keys: [k('g0')] } }, 4);
    assert.equal(O.turnAllOn(only.recipe, only.ord).count, 3);
    assert.equal(O.turnAllOn(world({}, 4).recipe, world({}, 4).ord), null);
});

test('the collected small group is never off by visible, not even under only []', () => {
    const { recipe } = recipeOf({ partitionings: [obs('x')], small: { threshold: 10, mode: 'collect' }, visible: { mode: 'only', keys: [] } });
    const levels = [c('A'), c('B')];
    const rd = { partitionings: [{ levels, counts: [50, 4] }], groups: [{ key: [c('A')], n: 50 }, { key: ['@small'], n: 4 }] };
    const gen = generatedGroupNames(recipe, rd);
    const got = groupingColours(recipe, rd, gen);
    const ord = O.groupingOrder(recipe, rd, groupNames(recipe, rd), { generated: gen, colours: { factors: got.factors, groups: got.groups } });
    assert.deepEqual(ord.all.map((g) => [g.key[0], g.off]), [['c:A', true], ['@small', false]]);
    assert.equal(O.setGroupOff(recipe, ord, ['@small'], true), null);
});

test('showOnly: every other row off; null when it is the state already; status.visible names the stored list and its stale keys', () => {
    const { recipe, ord } = world({}, 6);
    const out = O.showOnly(recipe, ord, k('g2'));
    assert.deepEqual(out.patch.visible, { mode: 'only', keys: [k('g2')] });
    assert.equal(out.flipped, 'only');
    const next = apply(recipe, out);
    const ord2 = world({ ...next }, 6).ord;
    assert.deepEqual(ord2.all.filter((g) => !g.off).map((g) => g.key[0]), ['c:g2']);
    assert.equal(O.showOnly(next, ord2, k('g2')), null, 'already the only one on');
    assert.deepEqual(ord2.status.visible, { mode: 'only', stored: 1, stale: 0 });
    const stale = world({ visible: { mode: 'except', keys: [k('g1'), k('ghost')] } }, 3).ord;
    assert.deepEqual(stale.status.visible, { mode: 'except', stored: 2, stale: 1 });
    assert.equal(world({}, 3).ord.status.visible, null);
});

test('the panel summary reads visible and the old off entries as one list of groups that are not shown', () => {
    const f = { source: { type: 'obs', key: 'a' } };
    const sum = (config) => Object.fromEntries(summarizeGrouping({ partitionings: [f], ...config }, {}).settings.map((s) => [s.label, s.value]));
    assert.deepEqual(sum({ visible: { mode: 'except', keys: [k('a'), k('b')] } }), { Shown: 'all but 2' });
    assert.deepEqual(sum({ visible: { mode: 'only', keys: [k('a')] }, groupOverrides: [{ name: 'a', key: k('a'), label: 'A' }] }), { Groups: '1 custom', Shown: 'only 1' });
    assert.deepEqual(sum({}), {});
});

// ============================================================================================ a panel set and a link saved by 0.8.2

test('a Cell Grouping saved by 0.8.2 (a panel set, a share link: off in the entries) loads with the same groups off and is written in the new form', () => {
    // the panelConfigs of a set saved by 0.8.2: one grouping with three groups turned off, one of them renamed, one a group the data lacks
    const saved = JSON.parse(JSON.stringify({
        id: 'cell-grouping-A', title: 'Cell types', version: 1,
        partitionings: [{ source: { type: 'obs', key: 'cell_type' } }],
        groupOverrides: [
            { name: 'NK cell', key: ['c:NK cell'], off: true },
            { name: 'T cell', key: ['c:T cell'], off: true, label: 'T lymphocytes', color: '#d62728' },
            { name: 'Plasmablast', key: ['c:Plasmablast'], off: true }]
    }));
    const recipe = { ...saved };
    delete recipe.id;
    delete recipe.title;
    const { recipe: loaded, problems } = normalizeGrouping(recipe);
    assert.deepEqual(problems, [], 'nothing is reported: the old form is read, not damaged');
    assert.deepEqual(loaded.visible, { mode: 'except', keys: [['c:NK cell'], ['c:T cell'], ['c:Plasmablast']] });
    assert.deepEqual(loaded.groupOverrides, [
        { name: 'NK cell', key: ['c:NK cell'] },
        { name: 'T cell', key: ['c:T cell'], label: 'T lymphocytes', color: '#d62728' },
        { name: 'Plasmablast', key: ['c:Plasmablast'] }]);
    // what is read again is what was written: the old form never survives a read
    assert.deepEqual(normalizeGrouping(JSON.parse(JSON.stringify(loaded))), { recipe: loaded, problems: [] });
});

// ============================================================================================ Show only: the strings (V2)

test('Show only: every sentence and label, exactly', async () => {
    const { VOCABULARY } = await import('../../../static/js/utils/vocabulary.js');
    const O2 = VOCABULARY.order;
    assert.equal(O2.off.only.item, 'Show only this group');
    assert.equal(O2.off.only.itemAll, 'Show all groups');
    assert.equal(O2.row.keys.only, 'Shift+E');
    assert.equal(O2.off.said.only('NK cell', 5), 'Showing only NK cell. The other 5 groups are off, and a new group starts off.');
    assert.equal(O2.off.said.only('NK cell', 1), 'Showing only NK cell. The other group is off, and a new group starts off.');
    assert.equal(O2.off.said.only('NK cell', 1999), 'Showing only NK cell. The other 1,999 groups are off, and a new group starts off.');
    assert.equal(O2.off.said.onlyStill('NK cell', ['Cell types']), "Showing only NK cell here. It is still off in 'Cell types'. Turn it on there.");
    assert.equal(O2.off.said.onlyCollected, ' The collected small group stays (Settings, Small groups).');
    assert.equal(O2.off.said.flipOnly, ' More groups are off than on now, so a new group starts off.');
    assert.equal(O2.off.said.flipExcept, ' More groups are on than off now, so a new group starts on.');
    assert.equal(O2.off.said.lost(3), ' 3 groups that are not in the list now lost their switch.');
    assert.equal(O2.off.said.lost(1), ' 1 group that is not in the list now lost its switch.');
    assert.equal(O2.off.newOff, 'new groups start off');
    assert.equal(O2.off.undo.only('NK cell'), 'show only group NK cell');
});

test('setGroupOff reports a change of the stored list so the click can say where a new group starts', () => {
    // 6 groups: turn off 3, then the 4th flips the list to only (2 named); turning one back on keeps only (3 and 3), then 2 off flips back
    let { recipe, ord } = world({}, 6);
    const run = (i, off) => { const out = O.setGroupOff(recipe, ord, k(`g${i}`), off); recipe = apply(recipe, out); ord = world({ ...recipe }, 6).ord; return out; };
    assert.equal(run(0, true).flipped, null);
    assert.equal(run(1, true).flipped, null);
    assert.equal(run(2, true).flipped, null, '3 of 6 is a tie');
    const four = run(3, true);
    assert.equal(four.flipped, 'only');
    assert.deepEqual([recipe.visible.mode, recipe.visible.keys.length], ['only', 2]);
    assert.equal(run(3, false).flipped, null, 'back to 3 and 3 keeps only');
    assert.equal(run(2, false).flipped, 'except');
    assert.deepEqual([recipe.visible.mode, recipe.visible.keys.length], ['except', 2]);
});

test('Show only on a group that is off by an inner grouping is written and the row says it is still off', () => {
    const inner = 'g:["c:T"]';
    const { recipe: r2 } = recipeOf({ partitionings: [obs('a'), obs('b')] });
    const rd = { partitionings: [{ levels: [inner, 'g:["c:B"]'], counts: [3, 3], off: [inner], offIn: 'Cell types' }, { levels: ['c:x'], counts: [6] }], groups: [{ key: [inner, 'c:x'], n: 3 }, { key: ['g:["c:B"]', 'c:x'], n: 3 }] };
    const gen = generatedGroupNames(r2, rd);
    const got = groupingColours(r2, rd, gen);
    const o2 = O.groupingOrder(r2, rd, groupNames(r2, rd), { generated: gen, colours: { factors: got.factors, groups: got.groups } });
    const out = O.showOnly(r2, o2, [inner, 'c:x']);
    assert.deepEqual(out.patch.visible, { mode: 'except', keys: [['g:["c:B"]', 'c:x']] }, 'the other group is off; this one is named only by not being named');
    const next = normalizeGrouping(O.applyPatch(r2, out.patch)).recipe;
    const o3 = O.groupingOrder(next, rd, groupNames(next, rd), { generated: gen, colours: { factors: got.factors, groups: got.groups } });
    const row = o3.all.find((g) => g.key[0] === inner);
    assert.deepEqual([row.off, row.offOwn, row.offBy], [true, false, ['Cell types']], 'still off through the inner grouping');
});

// ============================================================================================ a change of the factors (V3)

test('visibleWithoutFactors: under only, a change of the factors clears the selection; a level tick, an except list and no change do not', () => {
    const f = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });
    const only = { mode: 'only', keys: [k('a')] };
    const before = { version: 1, partitionings: [f('x')], visible: only };
    const clear = (next) => V.visibleWithoutFactors(before, next);
    assert.deepEqual(clear({ ...before, partitionings: [f('x'), f('y')] }), { recipe: { version: 1, partitionings: [f('x'), f('y')] }, cleared: true }, 'a factor added');
    assert.equal(clear({ ...before, partitionings: [f('z')] }).cleared, true, 'a factor\'s source changed');
    assert.equal(clear({ ...before, partitionings: [] }).cleared, true, 'a factor removed');
    const two = { ...before, partitionings: [f('x'), f('y')] };
    assert.equal(V.visibleWithoutFactors(two, { ...two, partitionings: [f('y'), f('x')] }).cleared, true, 'the same sources in another order are a change');
    assert.equal(clear({ ...before, partitionings: [f('x', { levels: ['c:a'], rest: 'other' })] }).cleared, false, 'a tick of a level is no change of the factors');
    assert.equal(clear({ ...before, partitionings: [f('x', { labels: { 'c:a': 'A' } })] }).cleared, false, 'a rename is none');
    const except = { ...before, visible: { mode: 'except', keys: [k('a')] } };
    const kept = V.visibleWithoutFactors(except, { ...except, partitionings: [f('x'), f('y')] });
    assert.deepEqual([kept.cleared, kept.recipe.visible], [false, except.visible], 'an except list is kept');
    const none = { version: 1, partitionings: [f('x')] };
    assert.equal(V.visibleWithoutFactors(none, { ...none, partitionings: [f('x'), f('y')] }).cleared, false);
});

test('the sentence of a cleared selection, exactly', async () => {
    const { VOCABULARY } = await import('../../../static/js/utils/vocabulary.js');
    assert.equal(VOCABULARY.order.off.said.factorsCleared, 'The groups were set to show only some. The factors changed, so every group is on again.');
});

/**
 * Freeze saves every part of a group (order-only-custom-082.md 9): a group is frozen when its entry holds its key, a name and (when
 * it shows one) a color, and it has a pinned anchor that applies or is dormant. Freeze fills what is missing and keeps what is
 * saved; Freeze all takes every row of the list but the collected small group and stores the whole order as one pinned chain.
 *
 * Pure; Direction (up, down, neutral) and Batch (A, B) as in grouping-missing.test.mjs.
 *
 * Run:  node --test annzarro/tests/js/grouping-freeze.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const O = await import('../../../static/js/utils/grouping-order.js');
const { normalizeGrouping, groupNames, generatedGroupNames } = await import('../../../static/js/utils/cell-grouping.js');
const { groupingColours } = await import('../../../static/js/utils/grouping-colours.js');
const { keyText } = await import('../../../static/js/utils/order-schema.js');
const { RESERVED } = await import('../../../static/js/utils/level-id.js');
const B = await import('../../../static/js/panels/cell-grouping/bulk-actions.js');
const R = await import('../../../static/js/panels/cell-grouping/group-rows.js');

const c = (n) => `c:${n}`;
const k = (...n) => n.map(c);
const dir = () => ({ source: { type: 'obs', key: 'Direction' } });
const recipeOf = (raw) => normalizeGrouping({ version: 1, partitionings: [dir()], ...raw }).recipe;

/** A reply of Direction with these levels (ids), each with `n` cells; a count of 0 is a level the data lists with no cells. */
function replyOf(levels, counts = null) {
    const ids = levels.map((n) => (n.startsWith('@') ? n : c(n)));
    const cs = counts || ids.map((_, i) => 40 - i);
    return { partitionings: [{ levels: ids, categories: ids, counts: cs }],
        groups: ids.map((id, i) => ({ key: [id], n: cs[i] })).filter((g) => g.n > 0), n_shown: cs.reduce((s, x) => s + x, 0) };
}
function ordOf(recipe, reply = replyOf(['up', 'down', 'neutral'])) {
    const generated = generatedGroupNames(recipe, reply);
    const names = groupNames(recipe, reply);
    const got = groupingColours(recipe, reply, generated);
    return O.groupingOrder(recipe, reply, names, { generated, colours: { factors: got.factors, groups: got.groups } });
}
const apply = (recipe, out) => { assert.ok(out, 'an action to take'); return normalizeGrouping(O.applyPatch(recipe, out.patch)).recipe; };
const listOf = (ord) => ord.all.filter((g) => !g.small).map((g) => g.key[0].replace(/^c:/, ''));
const row = (ord, name) => ord.all.find((g) => g.key[0] === c(name));

/** The operator's state: `up` has an entry and a pinned place, `neutral` a place only (last, not pinned), `down` nothing. */
const operatorState = () => recipeOf({ groupOverrides: [{ name: 'up', key: k('up'), label: 'Up-regulated', color: '#d62728' }],
    order: { mode: 'manual', anchors: [{ key: k('up'), after: null, pin: true }, { key: k('neutral'), last: true }] } });

const freezeItem = (recipe, ord) => B.bulkItems(recipe, ord, { question() {}, run() {}, freezeNow() {} }).find((d) => d.id === 'freeze');

test('Freeze all leaves no part of any group automatic', () => {
    const recipe = operatorState();
    const ord = ordOf(recipe);
    assert.equal(freezeItem(recipe, ord).label, 'Freeze all (2)', 'neutral (a place only) and down (nothing)');
    const seen = new Map(ord.all.map((g) => [g.key[0], { name: g.name, colour: g.colour }]));
    const out = O.freezeAll(recipe, ord);
    const next = apply(recipe, out);
    const after = ordOf(next);
    assert.deepEqual(listOf(after), listOf(ord), 'the list is unchanged');
    for (const g of after.all) {
        assert.deepEqual(O.unsavedParts(g, after), [], `${g.key[0]} is frozen`);
        const e = next.groupOverrides.find((o) => keyText(o.key) === keyText(g.key));
        assert.ok(e && e.label && e.color, `${g.key[0]} has an entry with its key, name and color`);
    }
    const up = next.groupOverrides.find((o) => keyText(o.key) === keyText(k('up')));
    assert.equal(up.label, 'Up-regulated');
    assert.equal(up.color, '#d62728');
    for (const n of ['neutral', 'down']) {
        const e = next.groupOverrides.find((o) => keyText(o.key) === keyText(k(n)));
        assert.equal(e.label, seen.get(c(n)).name, `${n} keeps the name it showed`);
        assert.equal(e.color, seen.get(c(n)).colour, `${n} keeps the color it showed`);
    }
    assert.equal(freezeItem(next, after).enabled, false, 'nothing is left to freeze');
});

test('Freeze all stores the whole order as a pinned chain: no last, but the end of the list when it is "Other" or "no value"', () => {
    const recipe = operatorState();
    const ord = ordOf(recipe);
    const next = apply(recipe, O.freezeAll(recipe, ord));
    assert.deepEqual(next.order.anchors, [
        { key: k('up'), after: null, pin: true },
        { key: k('down'), after: k('up'), pin: true },
        { key: k('neutral'), after: k('down'), pin: true }]);
    assert.equal(next.order.mode, 'manual');
    // a list that ends in other and no value: only the end is last (the operator's rule, one last at most); the group above is after its neighbor
    const reply = replyOf(['up', 'down', RESERVED.other, RESERVED.na]);
    const plain = recipeOf({});
    const tail = apply(plain, O.freezeAll(plain, ordOf(plain, reply)));
    assert.deepEqual(tail.order.anchors.map((a) => [a.key[0], a.last === true, a.after === null ? 'first' : (a.after ? a.after[0] : '-')]), [
        ['c:up', false, 'first'], ['c:down', false, 'c:up'], [RESERVED.other, false, 'c:down'], [RESERVED.na, true, '-']]);
    assert.ok(tail.order.anchors.every((a) => a.pin === true));
});

test('a frozen list is the list before, whatever the anchors were, in Manual and under a rule', () => {
    const before = O.ANCHOR_DEBUG.fallbacks;
    const names = ['up', 'down', 'neutral'];
    const perms = (a) => (a.length <= 1 ? [a] : a.flatMap((x, i) => perms(a.filter((_, j) => j !== i)).map((p) => [x, ...p])));
    const opts = (g) => [null, { after: null }, { last: true }, ...names.filter((x) => x !== g).map((x) => ({ after: [c(x)] }))];
    const sets = [];
    const rec = (i, acc) => {
        if (i === names.length) { sets.push(acc); return; }
        for (const o of opts(names[i])) for (const pin of o ? [false, true] : [false]) rec(i + 1, o ? [...acc, { key: [c(names[i])], ...o, ...(pin ? { pin: true } : {}) }] : acc);
    };
    rec(0, []);
    let n = 0;
    for (const set of sets) for (const anchors of perms(set)) for (const rule of [{ mode: 'manual' }, { by: 'size', mode: 'manual' }, { by: 'name' }]) {
        const { mode, ...rest } = rule;
        const recipe = recipeOf({ order: { ...rest, ...(mode ? { mode } : {}), ...(anchors.length ? { anchors } : {}) } });
        const ord = ordOf(recipe);
        const out = O.freezeAll(recipe, ord);
        if (!out) continue;
        n++;
        const next = apply(recipe, out);
        assert.deepEqual(listOf(ordOf(next)), listOf(ord), JSON.stringify({ anchors, rule }));
    }
    assert.ok(n > 1000, `${n} starts`);
    assert.equal(O.ANCHOR_DEBUG.fallbacks, before, 'no freeze needed the fallback');
});

test('a frozen order survives the data: a group with no cells, a level unticked, other counts', () => {
    const recipe = recipeOf({});
    const frozen = apply(recipe, O.freezeAll(recipe, ordOf(recipe, replyOf(['neutral', 'down', 'up']))));
    // other counts with the rule by cells would reorder an automatic list: the frozen one holds
    const sized = { ...frozen, order: { ...frozen.order, by: 'size' } };
    const reply = replyOf(['up', 'down', 'neutral'], [10, 30, 50]);
    assert.deepEqual(listOf(ordOf(frozen, reply)), ['neutral', 'down', 'up']);
    // a group with 0 cells stays in its place, and an unticked level is skipped by the chain
    assert.deepEqual(listOf(ordOf(frozen, replyOf(['up', 'down', 'neutral'], [10, 0, 50]))), ['neutral', 'down', 'up']);
    assert.deepEqual(listOf(ordOf(frozen, replyOf(['up', 'neutral']))), ['neutral', 'down', 'up'], 'a frozen group the data lacks stays as a 0-cell row in its place');
    const unticked = { partitionings: [{ levels: [c('up'), c('neutral')], categories: [c('up'), c('down'), c('neutral')], counts: [10, 20] }],
        groups: [{ key: [c('up')], n: 10 }, { key: [c('neutral')], n: 20 }], n_shown: 30 };
    assert.deepEqual(listOf(ordOf(frozen, unticked)), ['neutral', 'up'], 'an unticked level is skipped by the chain and the rest keep their sequence');
    assert.ok(sized.order.by === 'size');
});

test('a group that appears later lands below the frozen groups, in the rule order, above the frozen "no value", and the small group last', () => {
    const recipe = recipeOf({});
    const frozen = apply(recipe, O.freezeAll(recipe, ordOf(recipe, replyOf(['neutral', 'down', 'up']))));
    const data = ['aaa', 'up', 'mixed', 'down', 'neutral', 'zzz'];
    assert.deepEqual(listOf(ordOf(frozen, replyOf(data))), ['neutral', 'down', 'up', 'aaa', 'mixed', 'zzz']);
    for (const g of ordOf(frozen, replyOf(data)).all.filter((x) => ['aaa', 'mixed', 'zzz'].includes(x.key[0].slice(2)))) assert.equal(g.origin, 'derived');
    // "no value" frozen at the end: the new ones are above it
    const withNa = recipeOf({});
    const frozenNa = apply(withNa, O.freezeAll(withNa, ordOf(withNa, replyOf(['up', 'down', RESERVED.na]))));
    assert.deepEqual(ordOf(frozenNa, replyOf(['up', 'down', 'new', RESERVED.na])).all.map((g) => g.key[0]), ['c:up', 'c:down', 'c:new', RESERVED.na]);
});

test('Freeze on a partly custom group fills the rest, keeps what is saved, and refuses a frozen one', () => {
    const recipe = operatorState();
    const ord = ordOf(recipe);
    // neutral: a place only
    const out = O.freezeGroup(recipe, ord, k('neutral'));
    const next = apply(recipe, out);
    const e = next.groupOverrides.find((o) => keyText(o.key) === keyText(k('neutral')));
    assert.ok(e.label && e.color);
    assert.deepEqual(next.order.anchors.find((a) => keyText(a.key) === keyText(k('neutral'))), { key: k('neutral'), last: true, pin: true }, 'pinned at the same place');
    assert.deepEqual(listOf(ordOf(next)), listOf(ord), 'no other row moves');
    // a color only: the name and a pinned place are added, the color kept
    const colored = recipeOf({ groupOverrides: [{ name: 'down', key: k('down'), color: '#123456' }] });
    const o2 = ordOf(colored);
    assert.deepEqual(O.unsavedParts(row(o2, 'down'), o2), ['name', 'position']);
    const f = apply(colored, O.freezeGroup(colored, o2, k('down')));
    const d = f.groupOverrides.find((o) => keyText(o.key) === keyText(k('down')));
    assert.equal(d.color, '#123456');
    assert.ok(d.label);
    assert.deepEqual(O.unsavedParts(row(ordOf(f), 'down'), ordOf(f)), []);
    // a frozen group: null
    assert.equal(O.freezeGroup(f, ordOf(f), k('down')), null);
    // each combination
    const parts = (entry, anchor) => {
        const r = recipeOf({ ...(entry ? { groupOverrides: [{ name: 'down', key: k('down'), ...entry }] } : {}), ...(anchor ? { order: { mode: 'manual', anchors: [{ key: k('down'), ...anchor }] } } : {}) });
        const og = ordOf(r);
        return O.unsavedParts(row(og, 'down'), og);
    };
    assert.deepEqual(parts(null, null), ['name', 'colour', 'position']);
    assert.deepEqual(parts({ label: 'D' }, null), ['colour', 'position']);
    assert.deepEqual(parts({ label: 'D', color: '#111111' }, null), ['position']);
    assert.deepEqual(parts({ label: 'D', color: '#111111' }, { after: null }), ['position'], 'an unpinned place is not frozen');
    assert.deepEqual(parts({ label: 'D', color: '#111111' }, { after: null, pin: true }), []);
    assert.deepEqual(parts(null, { after: null, pin: true }), ['name', 'colour']);
});

test('the limit counts groups, not parts: filling a group that has a record adds none', () => {
    const recipe = recipeOf({ groupOverrides: [{ name: 'up', key: k('up'), label: 'U' }], order: { mode: 'manual', anchors: [{ key: k('neutral'), last: true }] } });
    const ord = ordOf(recipe);
    const before = O.savedGroupCount(recipe);
    const out = O.freezeAll(recipe, ord, 0);
    assert.equal(out.count, 2, 'up and neutral have a record; down has none and there is no room');
    const next = apply(recipe, out);
    assert.equal(O.savedGroupCount(next), before + 0 + (next.order.anchors.some((a) => keyText(a.key) === keyText(k('down'))) ? 1 : 0));
    assert.equal(next.groupOverrides.some((o) => keyText(o.key) === keyText(k('down'))), false, 'down has no entry');
});

test('Freeze all leaves the missing records alone, in front of the chain', () => {
    const two = normalizeGrouping({ version: 1, partitionings: [dir()], order: { mode: 'manual', anchors: [{ key: [c('ghost'), c('x')], last: true }] } }).recipe;
    const ord = ordOf(two);
    assert.equal(ord.missing.length, 1);
    const next = apply(two, O.freezeAll(two, ord));
    assert.equal(keyText(next.order.anchors[0].key), keyText([c('ghost'), c('x')]), 'in front of the chain');
    assert.equal(ordOf(next).missing.length, 1);
});

test('a pinned place is listed with its place in the row title', () => {
    const recipe = operatorState();
    const next = apply(recipe, O.freezeAll(recipe, ordOf(recipe)));
    const reply = replyOf(['up', 'down', 'neutral']);
    const ord = ordOf(next, reply);
    const generated = generatedGroupNames(next, reply);
    const names = groupNames(next, reply);
    const got = groupingColours(next, reply, generated);
    const rows = R.orderedRows({ reply, names, colors: got.groups, small: { threshold: 0, mode: 'keep' }, generated, ord, grey: '#888' });
    const down = rows.find((r) => r.key[0] === c('down'));
    const decor = R.rowDecor(down, { total: rows.length, shown: (s) => `${s}` });
    assert.match(decor.title, /Custom: name, color, position \(after 'Up-regulated'\)\./);
});

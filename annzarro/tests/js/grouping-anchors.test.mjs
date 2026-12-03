/**
 * Group order by neighbour anchors (group-order-anchors-082.md): the stored form, the resolution, moves, Reset, the two modes
 * (a rule or Manual), Freeze, "Use this order in the grouping", old links with `order.keys`, and a seeded property test against a
 * plain list. Pure; the reply is built by hand.
 *
 * Run:  node --test annzarro/tests/js/grouping-anchors.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const O = await import('../../../static/js/utils/grouping-order.js');
const A = await import('../../../static/js/utils/order-anchors.js');
const { normalizeGrouping, groupNames, generatedGroupNames } = await import('../../../static/js/utils/cell-grouping.js');
const { groupingColours } = await import('../../../static/js/utils/grouping-colours.js');
const { keyText } = await import('../../../static/js/utils/order-schema.js');
const { moveTarget } = await import('../../../static/js/panels/cell-grouping/group-rows.js');

const obs = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });
const c = (name) => `c:${name}`;
const k = (name) => [c(name)];
const TYPES = ['B', 'T', 'NK', 'Mono'];

function reading(parts, groups) {
    return { partitionings: parts.map((p) => ({ counts: p.counts || p.levels.map(() => null), ...p })), groups: groups.map(([key, n]) => ({ key, n })) };
}
function orderOf(raw, parts, groups) {
    const recipe = normalizeGrouping({ version: 1, ...raw }).recipe;
    const rd = reading(parts, groups);
    const generated = generatedGroupNames(recipe, rd);
    const names = groupNames(recipe, rd);
    const got = groupingColours(recipe, rd, generated);
    return { recipe, rd, ord: O.groupingOrder(recipe, rd, names, { generated, colours: { factors: got.factors, groups: got.groups } }) };
}
/** One factor of the four types, with `counts`; a count of 0 is a group with no cells (a level the data lists). */
function four(order, counts = [50, 40, 30, 20], extra = {}) {
    const levels = TYPES.map(c);
    return orderOf({ partitionings: [obs('cell_type')], ...(order ? { order } : {}), ...extra }, [{ levels, counts }],
        levels.map((id, i) => [[id], counts[i]]).filter(([, n]) => n > 0));
}
const readBack = (recipe, counts = [50, 40, 30, 20]) => {
    const levels = TYPES.map(c);
    return orderOf(recipe, [{ levels, counts }], levels.map((id, i) => [[id], counts[i]]).filter(([, n]) => n > 0)).ord;
};
const names = (ord) => ord.all.map((g) => g.key[0].slice(2));
const apply = (recipe, out) => { assert.ok(out, 'an action to take'); return normalizeGrouping(O.applyPatch(recipe, out.patch)).recipe; };
const savedPositions = (ord) => ord.all.filter((g) => g.saved.includes('position')).map((g) => g.key[0].slice(2));

// ============================================================================================ the stored form

test('normalizeOrder: anchors, the mode, pins; one anchor per key, the last wins; a bad one is dropped and reported; mode without an anchor goes', () => {
    const bad = [];
    const n = (raw) => O.normalizeOrder(raw, (field, reason) => bad.push([field, reason]));
    const full = { by: 'size', reverse: true, mode: 'manual', anchors: [{ key: ['c:a'], after: null }, { key: ['c:b'], after: ['c:a'], pin: true }, { key: ['c:c'], last: true }] };
    assert.deepEqual(n(full), full);
    assert.deepEqual(bad, []);
    assert.deepEqual(n({ anchors: [{ key: ['c:a'], after: null }] }), { anchors: [{ key: ['c:a'], after: null }] }, 'anchors without the mode are inactive, and kept');
    assert.deepEqual(n({ by: 'name', mode: 'manual' }), { by: 'name' }, 'the mode needs an anchor');
    assert.deepEqual(bad, []);
    assert.deepEqual(n({ anchors: [{ key: ['c:a'], after: null }, { key: ['c:b'], after: null }, { key: ['c:a'], last: true }] }),
        { anchors: [{ key: ['c:b'], after: null }, { key: ['c:a'], last: true }] }, 'a second anchor for a key replaces the first and takes the last place');
    bad.length = 0;
    const out = n({ mode: 'manual', anchors: [{ key: ['@small'], after: null }, { key: ['c:a'], after: ['@small'] }, { key: ['c:a'], after: ['c:a'] }, { key: ['c:a'] },
        { key: ['c:a'], after: null, last: true }, { key: [], after: null }, 'x', { key: ['c:b'], after: null, pin: 'yes' }, { key: ['c:ok'], after: ['c:b'] }] });
    assert.deepEqual(out, { mode: 'manual', anchors: [{ key: ['c:ok'], after: ['c:b'] }] });
    assert.equal(bad.length, 8, 'each bad anchor is reported');
    bad.length = 0;
    n({ mode: 'auto', anchors: [{ key: ['c:a'], after: null }] });
    assert.deepEqual(bad.map((b) => b[0]), ['order.mode']);
    // idempotent: normalising what was stored changes nothing
    assert.deepEqual(n(full), full);
    // keys is the whole order: anything beside it is dropped
    bad.length = 0;
    assert.deepEqual(n({ keys: [['c:a']], mode: 'manual', anchors: [{ key: ['c:b'], after: null }] }), { keys: [['c:a']] });
    assert.deepEqual(bad.map((b) => b[1]), ['bad_order']);
});

test('a factor takes no anchors; a recipe holds them as stored and the hash does not see them', () => {
    const r = normalizeGrouping({ version: 1, partitionings: [obs('a', { order: { by: 'size', mode: 'manual', anchors: [{ key: ['c:x'], after: null }] } })],
        order: { mode: 'manual', anchors: [{ key: ['c:x'], after: null }] } });
    assert.deepEqual(r.recipe.partitionings[0].order, { by: 'size' });
    assert.equal(r.problems.filter((p) => p.reason === 'bad_order').length, 1);
    assert.deepEqual(r.recipe.order, { mode: 'manual', anchors: [{ key: ['c:x'], after: null }] });
    assert.deepEqual(normalizeGrouping(r.recipe).recipe, r.recipe);
});

test('the anchors are cut at the group limit and reported', async () => {
    const { limit } = await import('../../../static/js/utils/limits.js');
    const cap = limit('groups');
    const anchors = Array.from({ length: cap + 5 }, (_, i) => ({ key: [`c:${i}`], after: null }));
    const bad = [];
    const out = O.normalizeOrder({ mode: 'manual', anchors }, (f, r) => bad.push([f, r]));
    assert.equal(out.anchors.length, cap);
    assert.equal(bad.length, 1);
});

// ============================================================================================ the resolution

const base = (...ids) => ids.map(k);
const seq = (res) => res.sequence.map((x) => x[0].slice(2)).join(' ');

test('resolveAnchors: a chain resolves in dependency order whatever the stored order', () => {
    const b = base('a', 'b', 'c', 'd', 'e');
    const chain = [{ key: k('a'), after: k('b') }, { key: k('b'), after: k('c') }];
    assert.equal(seq(A.resolveAnchors(b, chain)), 'c b a d e');
    assert.equal(seq(A.resolveAnchors(b, [...chain].reverse())), 'c b a d e');
});

test('resolveAnchors: two groups with one neighbour: the later one is nearer it; two first, two last: the later is first, last', () => {
    const b = base('a', 'b', 'c', 'd');
    assert.equal(seq(A.resolveAnchors(b, [{ key: k('d'), after: k('a') }, { key: k('c'), after: k('a') }])), 'a c d b');
    assert.equal(seq(A.resolveAnchors(b, [{ key: k('c'), after: null }, { key: k('d'), after: null }])), 'd c a b');
    assert.equal(seq(A.resolveAnchors(b, [{ key: k('a'), last: true }, { key: k('b'), last: true }])), 'c d a b');
});

test('resolveAnchors: an unanchored group is always in base order; a first and a last are sticky', () => {
    const b = base('a', 'b', 'c', 'd', 'e');
    const res = A.resolveAnchors(b, [{ key: k('c'), after: null }, { key: k('a'), last: true }, { key: k('d'), after: k('b') }]);
    assert.equal(seq(res), 'c b d e a');
});

test('resolveAnchors: a missing target is replaced by its own anchor; with none the anchor is dormant, and applies again when the target is back', () => {
    const b = base('a', 'b', 'c', 'd');
    // x is not in the data; x is after d, c after x: c goes after d
    assert.equal(seq(A.resolveAnchors(b, [{ key: k('x'), after: k('d') }, { key: k('a'), after: k('x') }])), 'b c d a');
    // x has no anchor: a is dormant, at its natural place
    const lost = A.resolveAnchors(b, [{ key: k('a'), after: k('x') }]);
    assert.equal(seq(lost), 'a b c d');
    assert.deepEqual([...lost.dormant], [keyText(k('a'))]);
    assert.deepEqual([...lost.applying], []);
    // x first: a is first, whatever
    assert.equal(seq(A.resolveAnchors(b, [{ key: k('x'), after: null }, { key: k('c'), after: k('x') }])), 'c a b d');
    // the neighbour is back
    assert.equal(seq(A.resolveAnchors(base('a', 'b', 'x', 'c', 'd'), [{ key: k('a'), after: k('x') }])), 'b x a c d');
    // an anchor whose key is not a row is ignored
    const ignored = A.resolveAnchors(b, [{ key: k('zz'), after: null }]);
    assert.equal(seq(ignored), 'a b c d');
    assert.deepEqual([...ignored.absent], [keyText(k('zz'))]);
    // a chain through a missing group that closes on itself is dormant
    assert.equal(seq(A.resolveAnchors(b, [{ key: k('a'), after: k('x') }, { key: k('x'), after: k('a') }])), 'a b c d');
});

test('resolveAnchors: a cycle (a damaged link) gives one deterministic result: the first anchor goes to its natural place', () => {
    const b = base('a', 'b', 'c', 'd');
    const cycle = [{ key: k('b'), after: k('c') }, { key: k('c'), after: k('b') }];
    const one = A.resolveAnchors(b, cycle);
    assert.equal(one.cyclic, 1);
    assert.equal(seq(one), 'a b c d', 'b at its natural place, c after b');
    assert.equal(seq(A.resolveAnchors(b, [...cycle].reverse())), 'a c b d', 'c natural, b after c');
    assert.deepEqual(A.resolveAnchors(b, cycle).sequence, one.sequence);
    const sorted = (r) => r.sequence.map((x) => x[0]).sort();
    assert.deepEqual(sorted(one), ['c:a', 'c:b', 'c:c', 'c:d']);
});

test('the collected small group is last whatever the anchors say', () => {
    const levels = TYPES.map(c);
    const groups = [...levels.map((id, i) => [[id], 50 - i]), [['@small'], 3]];
    const { ord } = orderOf({ partitionings: [obs('cell_type')], order: { mode: 'manual', anchors: [{ key: k('Mono'), last: true }, { key: k('B'), after: null }] } }, [{ levels }], groups);
    assert.deepEqual(ord.all[ord.all.length - 1].key, ['@small']);
    assert.deepEqual(ord.all.slice(0, 4).map((g) => g.key[0]), ['c:B', 'c:T', 'c:NK', 'c:Mono']);
});

test('a target that is off, or has no cells, is a row like any other', () => {
    const off = four({ mode: 'manual', anchors: [{ key: k('Mono'), after: k('T') }] }, [50, 40, 30, 20], { groupOverrides: [{ name: 'T', key: k('T'), off: true }] });
    assert.deepEqual(names(off.ord), ['B', 'T', 'Mono', 'NK']);
    assert.equal(off.ord.status.dormant, 0);
    const empty = four({ mode: 'manual', anchors: [{ key: k('Mono'), after: k('T') }] }, [50, 0, 30, 20]);
    assert.deepEqual(names(empty.ord), ['B', 'T', 'Mono', 'NK']);
    assert.equal(empty.ord.status.dormant, 0);
});

// ============================================================================================ anchorsOfOrder

function permutations(list) {
    if (list.length <= 1) return [list];
    return list.flatMap((x, i) => permutations([...list.slice(0, i), ...list.slice(i + 1)]).map((p) => [x, ...p]));
}
const longestIncreasing = (perm) => {
    const best = perm.map(() => 1);
    for (let i = 0; i < perm.length; i++) for (let j = 0; j < i; j++) if (perm[j] < perm[i]) best[i] = Math.max(best[i], best[j] + 1);
    return best.reduce((a, b) => Math.max(a, b), 0);
};

test('anchorsOfOrder: the number of anchors is n minus the longest increasing run (brute force to n = 7), and resolving them gives the target', () => {
    for (let n = 1; n <= 7; n++) {
        const ids = Array.from({ length: n }, (_, i) => `g${i}`);
        const b = base(...ids);
        for (const perm of permutations(ids.map((_, i) => i))) {
            const target = perm.map((i) => k(ids[i]));
            const anchors = A.anchorsOfOrder(b, target);
            assert.equal(anchors.length, n - longestIncreasing(perm), perm.join());
            assert.deepEqual(A.resolveAnchors(b, anchors).sequence, target, perm.join());
        }
    }
});

test('anchorsOfOrder: a target equal to the base gives none; forced groups are moved; ties prefer the anchored groups moved, then the earliest first group', () => {
    const b = base('a', 'b', 'c', 'd');
    assert.deepEqual(A.anchorsOfOrder(b, b), []);
    assert.deepEqual(A.anchorsOfOrder(b, b, { forced: [k('c')] }), [{ key: k('c'), after: k('b') }]);
    // target b a c d: either a or b can stay (one run of length 3: a c d or b c d)
    const target = base('b', 'a', 'c', 'd');
    assert.deepEqual(A.anchorsOfOrder(b, target), [{ key: k('b'), after: null }].slice(0, 0).concat([{ key: k('a'), after: k('b') }]), 'the run whose first group is earliest in the target: b c d stays, a moves');
    assert.deepEqual(A.anchorsOfOrder(b, target, { anchored: [k('b')] }), [{ key: k('b'), after: null }], 'b is anchored: leave it moved, keep a');
    assert.deepEqual(A.anchorsOfOrder(b, base('d', 'c', 'b', 'a')).map((x) => x.key[0]), ['c:c', 'c:b', 'c:a'], 'a run of one, the earliest: d stays');
});

// ============================================================================================ the operator's report

test('one move makes one group custom: an anchor, the mode, and no key list', () => {
    const { recipe, ord } = four(null, [50, 40, 30, 20]);
    assert.deepEqual(names(ord), ['B', 'T', 'NK', 'Mono']);
    const moved = apply(recipe, O.moveInOrder(recipe, ord, k('NK'), k('B')));
    assert.deepEqual(moved.order, { mode: 'manual', anchors: [{ key: k('NK'), after: null }] });
    const after = readBack(moved);
    assert.deepEqual(names(after), ['NK', 'B', 'T', 'Mono']);
    assert.deepEqual(savedPositions(after), ['NK'], 'only the moved group is custom by position');
    assert.deepEqual(after.all.map((g) => g.origin), ['custom', 'derived', 'derived', 'derived']);
    assert.equal(after.status.state, 'manual');
    assert.equal(after.status.moved, 1);
    assert.equal('keys' in moved.order, false);
});

test('Reset returns a group to its natural place and no other row moves', () => {
    const { recipe, ord } = four(null);
    const one = apply(recipe, O.moveInOrder(recipe, ord, k('NK'), k('B')));
    const reset = apply(one, O.dropGroup(one, readBack(one), k('NK')));
    assert.equal(reset.order, undefined, 'the last anchor goes with the mode');
    assert.deepEqual(names(readBack(reset)), ['B', 'T', 'NK', 'Mono'], 'natural place, third: not at the bottom');
    // a second moved group stays where it is
    const two = apply(one, O.moveInOrder(one, readBack(one), k('Mono'), k('T')));
    assert.deepEqual(names(readBack(two)), ['NK', 'B', 'Mono', 'T']);
    const back = apply(two, O.dropGroup(two, readBack(two), k('NK')));
    assert.deepEqual(names(readBack(back)).filter((x) => x !== 'NK'), ['B', 'Mono', 'T'], 'the other groups did not move');
    assert.equal(back.order.mode, 'manual');
    assert.deepEqual(back.order.anchors.map((a) => a.key[0]), ['c:Mono']);
});

test('a group glued to a moved one stays where it is when the moved group is reset', () => {
    const { recipe, ord } = four(null);
    // Mono after NK is natural; move NK to the end, then Mono after NK: Mono follows the anchor chain
    const r1 = apply(recipe, O.moveInOrder(recipe, ord, k('NK'), null));
    assert.deepEqual(names(readBack(r1)), ['B', 'T', 'Mono', 'NK']);
    const r2 = apply(r1, O.moveInOrder(r1, readBack(r1), k('B'), null));
    assert.deepEqual(names(readBack(r2)), ['T', 'Mono', 'NK', 'B']);
    const r3 = apply(r2, O.dropGroup(r2, readBack(r2), k('NK')));
    assert.deepEqual(names(readBack(r3)).filter((x) => x !== 'NK'), ['T', 'Mono', 'B']);
});

test('moving a group back removes its anchor, and the last anchor ends Manual; a pinned anchor stays', () => {
    const { recipe, ord } = four(null);
    const one = apply(recipe, O.moveInOrder(recipe, ord, k('B'), k('NK')));       // T B NK Mono
    assert.deepEqual(names(readBack(one)), ['T', 'B', 'NK', 'Mono']);
    assert.equal(one.order.anchors.length, 1);
    // by a step
    const back = apply(one, O.moveInOrder(one, readBack(one), k('B'), k('T')));
    assert.equal(back.order, undefined, 'no anchor, no mode');
    // by a position
    const down = apply(recipe, O.moveInOrder(recipe, ord, k('B'), k('Mono')));
    const t = moveTarget(readBack(down).all, k('B'), 1);
    assert.equal(apply(down, O.moveInOrder(down, readBack(down), k('B'), t.before)).order, undefined);
    // the pair case: X below Y, then Y below X: no cycle, no mode
    const x = apply(recipe, O.moveInOrder(recipe, ord, k('B'), k('NK')));         // T B NK Mono  (B after T)
    const y = apply(x, O.moveInOrder(x, readBack(x), k('T'), k('NK')));           // B T NK Mono is the natural place of both
    assert.equal(y.order, undefined);
    // a pinned anchor is not removed by moving back
    const pinned = apply(recipe, O.freezeGroup(recipe, ord, k('T')));             // T pinned after B
    const away = apply(pinned, O.moveInOrder(pinned, readBack(pinned), k('T'), null));
    const home = apply(away, O.moveInOrder(away, readBack(away), k('T'), k('NK')));
    assert.deepEqual(home.order.anchors, [{ key: k('T'), after: k('B'), pin: true }]);
    assert.deepEqual(names(readBack(home)), ['B', 'T', 'NK', 'Mono']);
});

test('the gestures write first, last or after the row above', () => {
    const { recipe, ord } = four(null);
    const moveTo = (how, key = 'NK', from = recipe) => {
        const o = readBack(from);
        const t = moveTarget(o.all, k(key), how);
        return O.moveInOrder(from, o, k(key), t.before).patch.order.anchors;
    };
    assert.deepEqual(moveTo('top'), [{ key: k('NK'), after: null }]);
    assert.deepEqual(moveTo('bottom'), [{ key: k('NK'), last: true }]);
    assert.deepEqual(moveTo('up'), [{ key: k('NK'), after: k('B') }]);
    assert.deepEqual(moveTo('down'), [{ key: k('NK'), after: k('Mono') }].map(() => ({ key: k('NK'), last: true })), 'a step that ends at the end is last');
    assert.deepEqual(moveTo(1), [{ key: k('NK'), after: null }]);
    assert.deepEqual(moveTo(4), [{ key: k('NK'), last: true }]);
    assert.ok(ord);
});

// ============================================================================================ the two modes


test('modes: a rule, a move under it, By name, Manual again, and the list back', () => {
    const counts = [40, 50, 20, 30];                                             // B T NK Mono: by cells T B Mono NK
    const sized = four({ by: 'size' }, counts);
    assert.deepEqual(names(sized.ord), ['T', 'B', 'Mono', 'NK']);
    const dragged = apply(sized.recipe, O.moveInOrder(sized.recipe, sized.ord, k('NK'), k('T')));
    assert.deepEqual(dragged.order, { by: 'size', mode: 'manual', anchors: [{ key: k('NK'), after: null }] });
    const manualList = names(readBack(dragged, counts));
    assert.deepEqual(manualList, ['NK', 'T', 'B', 'Mono']);
    // other counts re-sort the unanchored groups, NK stays first
    assert.deepEqual(names(readBack(dragged, [60, 50, 20, 30])), ['NK', 'B', 'T', 'Mono']);
    // By name: Rule mode, the anchor kept, inactive; no group is custom by position; the order is plain by name
    const byName = apply(dragged, O.setOrder(dragged, 'groups', { by: 'name' }));
    assert.deepEqual(byName.order, { by: 'name', anchors: [{ key: k('NK'), after: null }] });
    const rule = readBack(byName, counts);
    assert.deepEqual(names(rule), ['B', 'Mono', 'NK', 'T']);
    assert.deepEqual(rule.status.inactive, 1);
    assert.deepEqual(savedPositions(rule), []);
    assert.deepEqual(rule.all.map((g) => g.origin), ['derived', 'derived', 'derived', 'derived']);
    assert.equal(rule.status.state, 'name');
    // Manual in the menu: the anchor applies again over the rule that is active now
    const again = apply(byName, O.setManual(byName));
    assert.equal(again.order.mode, 'manual');
    assert.deepEqual(names(readBack(again, counts)), ['NK', 'B', 'Mono', 'T']);
    // back to By cells, then Manual: the first list exactly
    const cells = apply(again, O.setOrder(again, 'groups', { by: 'size' }));
    assert.deepEqual(names(readBack(apply(cells, O.setManual(cells)), counts)), manualList);
    // Manual with no anchor is not an action
    assert.equal(O.setManual(sized.recipe), null);
    assert.equal(O.setManual(again), null, 'it applies already');
});

test('a move under a rule starts a new manual order: earlier inactive anchors are replaced; Undo is the patch before', () => {
    const counts = [40, 50, 20, 30];
    const one = four({ by: 'size', mode: 'manual', anchors: [{ key: k('NK'), after: null }] }, counts);
    const rule = apply(one.recipe, O.setOrder(one.recipe, 'groups', { by: 'name' }));
    const out = O.moveInOrder(rule, readBack(rule, counts), k('Mono'), k('B'));
    assert.equal(out.from, 'rule');
    assert.equal(out.dropped, 1);
    assert.deepEqual(out.patch.order, { by: 'name', mode: 'manual', anchors: [{ key: k('Mono'), after: null }] });
    assert.deepEqual(names(readBack(apply(rule, out), counts)), ['Mono', 'B', 'NK', 'T']);
});

test('Put moved groups back removes the anchors, active or not, and keeps the rule', () => {
    const counts = [40, 50, 20, 30];
    const manual = four({ by: 'size', mode: 'manual', anchors: [{ key: k('NK'), after: null }, { key: k('B'), last: true }] }, counts);
    const cleared = apply(manual.recipe, O.clearAnchors(manual.recipe, manual.ord));
    assert.deepEqual(cleared.order, { by: 'size' });
    const rule = apply(manual.recipe, O.setOrder(manual.recipe, 'groups', { by: 'size', reverse: true }));
    assert.deepEqual(apply(rule, O.clearAnchors(rule, readBack(rule, counts))).order, { by: 'size', reverse: true });
    assert.equal(O.clearAnchors(cleared, readBack(cleared, counts)), null);
});

test('choosing a rule keeps anchors that Manual can use again, also from Default', () => {
    const { recipe } = four({ mode: 'manual', anchors: [{ key: k('Mono'), after: null }] });
    const def = apply(recipe, O.setOrder(recipe, 'groups', null));
    assert.deepEqual(def.order, { anchors: [{ key: k('Mono'), after: null }] });
    assert.deepEqual(names(readBack(def)), ['B', 'T', 'NK', 'Mono']);
    assert.equal(O.setOrder(def, 'groups', null), null, 'nothing to do');
    assert.deepEqual(names(readBack(apply(def, O.setManual(def)))), ['Mono', 'B', 'T', 'NK']);
});

test('Reverse: a rule flips its flag; under Manual the whole shown list is mirrored and the order stays Manual', () => {
    const counts = [40, 50, 20, 30];
    const manual = apply(four(null, counts).recipe, O.moveInOrder(four(null, counts).recipe, four(null, counts).ord, k('Mono'), k('B')));   // Mono B T NK
    const ord = readBack(manual, counts);
    assert.deepEqual(names(ord), ['Mono', 'B', 'T', 'NK']);
    const rev = apply(manual, O.reverseOrder(manual, 'groups', ord));
    assert.equal(rev.order.mode, 'manual');
    assert.equal(rev.order.reverse, true);
    assert.deepEqual(names(readBack(rev, counts)), ['NK', 'T', 'B', 'Mono']);
    assert.equal(readBack(rev, counts).status.state, 'manual');
    const twice = apply(rev, O.reverseOrder(rev, 'groups', readBack(rev, counts)));
    assert.deepEqual(names(readBack(twice, counts)), ['Mono', 'B', 'T', 'NK']);
    // first becomes last
    assert.ok(rev.order.anchors.some((a) => a.key[0] === 'c:Mono' && a.last === true));
    // under a rule: the flag, and the anchors stay inactive
    const rule = apply(manual, O.setOrder(manual, 'groups', { by: 'size' }));
    const flipped = apply(rule, O.reverseOrder(rule, 'groups', readBack(rule, counts)));
    assert.deepEqual(flipped.order, { by: 'size', reverse: true, anchors: [{ key: k('Mono'), after: null }] });
});

// ============================================================================================ Freeze

test('Freeze pins a group where it is, under every rule; Freeze all pins every group in one chain, a moved one too', () => {
    const counts = [40, 50, 20, 30];
    for (const [order, expected] of [[null, ['B', 'T', 'NK', 'Mono']], [{ by: 'size' }, ['T', 'B', 'Mono', 'NK']], [{ by: 'name', reverse: true }, ['T', 'NK', 'Mono', 'B']]]) {
        const { recipe, ord } = four(order, counts);
        assert.deepEqual(names(ord), expected);
        const frozen = apply(recipe, O.freezeGroup(recipe, ord, k('Mono')));
        assert.equal(frozen.order.mode, 'manual');
        assert.equal(frozen.order.by, order ? order.by : undefined, 'the rule stays');
        assert.equal(frozen.order.anchors.length, 1);
        assert.equal(frozen.order.anchors[0].pin, true);
        const read = readBack(frozen, counts);
        assert.deepEqual(names(read), expected, 'nothing moves');
        assert.deepEqual(savedPositions(read), ['Mono'], 'no other group gains a position');
        // the frozen group holds its place between the same neighbours when the counts change
        const after = names(readBack(frozen, [40, 50, 20, 70]));
        const before = expected[expected.indexOf('Mono') - 1];
        assert.ok(expected.indexOf('Mono') === 0 || after.indexOf('Mono') === after.indexOf(before) + 1, `${JSON.stringify(order)} ${after}`);
        const all = apply(recipe, O.freezeAll(recipe, ord));
        assert.equal(all.order.mode, 'manual');
        assert.equal(all.order.anchors.length, 4);
        assert.ok(all.order.anchors.every((a) => a.pin === true));
        assert.deepEqual(names(readBack(all, counts)), expected);
        assert.deepEqual(savedPositions(readBack(all, counts)), expected, 'every group is custom');
        // Reset removes the pin
        const reset = apply(all, O.dropGroup(all, readBack(all, counts), k('T')));
        assert.equal(reset.order.anchors.some((a) => a.key[0] === 'c:T'), false);
        assert.deepEqual(names(readBack(reset, counts)).filter((x) => x !== 'T'), expected.filter((x) => x !== 'T'), 'and no other row moves');
    }
    const moved = four({ mode: 'manual', anchors: [{ key: k('NK'), after: null }] });
    const some = apply(moved.recipe, O.freezeAll(moved.recipe, moved.ord));
    // 0.8.2: Freeze all takes the moved group too and stores the whole order as one pinned chain
    assert.deepEqual(some.order.anchors.map((a) => [a.key[0], !!a.pin]), [['c:NK', true], ['c:B', true], ['c:T', true], ['c:Mono', true]]);
});

test('a frozen group keeps its place through a change of the data, a missing neighbour included (the chain)', () => {
    const { recipe, ord } = four(null);
    const all = apply(recipe, O.freezeAll(recipe, ord));
    // T, NK and Mono stay in sequence when B is not in the data at all
    const subset = orderOf(all, [{ levels: ['c:T', 'c:NK', 'c:Mono'] }], [[k('T'), 40], [k('NK'), 30], [k('Mono'), 20]]).ord;
    assert.deepEqual(names(subset).filter((x) => x !== 'B'), ['T', 'NK', 'Mono']);
    assert.equal(names(subset)[0], 'B', 'B is an empty custom row of its own, first as frozen');
});

// ============================================================================================ from a plot

test('from a plot: groups in their natural place stay automatic; rows the plot does not draw keep their slots; the result is Manual over the default', () => {
    const { recipe, ord } = four({ by: 'size', reverse: true }, [50, 40, 30, 20]);
    // by cells, fewest first: Mono NK T B; the plot draws T B NK Mono
    const out = O.orderFromPlot(recipe, ord, [k('T'), k('B'), k('NK'), k('Mono')]);
    assert.equal('by' in out.patch.order, false, 'the rule goes: a pushed order is written once');
    assert.equal('reverse' in out.patch.order, false);
    assert.equal(out.patch.order.mode, 'manual');
    assert.equal(out.moved, 1, 'B T NK Mono is the default order but for T B: one group moved');
    assert.deepEqual(out.patch.order.anchors, [{ key: k('B'), after: k('T') }], 'of the two runs of three, the one that starts earliest in the plot stays: T NK Mono');
    const read = readBack(apply(recipe, out));
    assert.deepEqual(names(read), ['T', 'B', 'NK', 'Mono']);
    assert.deepEqual(savedPositions(read), ['B']);
    // a plot that does not draw a row: it keeps its slot
    assert.deepEqual(names(ord), ['Mono', 'NK', 'T', 'B']);
    const partial = O.orderFromPlot(recipe, ord, [k('B'), k('NK')]);
    assert.deepEqual(names(readBack(apply(recipe, partial))), ['Mono', 'B', 'T', 'NK'], 'only the two groups the plot draws swap; T and Mono keep their slots');
    // nothing to change: null
    const def = four(null);
    assert.equal(O.orderFromPlot(def.recipe, def.ord, TYPES.map(k)), null);
    const same = O.orderFromPlot(recipe, ord, [k('Mono'), k('NK'), k('T'), k('B')]);
    assert.deepEqual(names(readBack(apply(recipe, same))), ['Mono', 'NK', 'T', 'B'], 'the plot shows the order the list has: written, so it stays');
});

test('from a plot: a row with no cells or off keeps its slot, a pinned anchor keeps its pin', () => {
    const { recipe, ord } = four(null, [50, 40, 0, 20]);
    assert.deepEqual(names(ord), ['B', 'T', 'NK', 'Mono']);
    const out = O.orderFromPlot(recipe, ord, [k('Mono'), k('T'), k('B')]);
    assert.deepEqual(names(readBack(apply(recipe, out), [50, 40, 0, 20])), ['Mono', 'T', 'NK', 'B'], 'NK has no cells: it keeps the third slot');
    const frozen = apply(recipe, O.freezeGroup(recipe, ord, k('B')));
    const read = readBack(frozen, [50, 40, 0, 20]);
    const pushed = O.orderFromPlot(frozen, read, [k('T'), k('Mono'), k('B')]);
    assert.ok(pushed.patch.order.anchors.some((a) => a.key[0] === 'c:B' && a.pin === true), 'B keeps its pin');
});

test('from a plot: the place of a missing record is not changed in what it says: last stays last, first stays first, a pin stays', () => {
    const plot = [k('Mono'), k('T'), k('B'), k('NK')];
    const placeOf = (anchors, name) => anchors.find((a) => a.key[0] === c(name));
    // a record that is not in the data holds the end ({last}): the push keeps it the end, not "after NK"
    for (const [label, own] of [['last', { key: k('Gone'), last: true }], ['pinned last', { key: k('Gone'), last: true, pin: true }]]) {
        const { recipe, ord } = four({ mode: 'manual', anchors: [own] });
        assert.deepEqual(ord.all.filter((g) => g.index < 0).map((g) => g.key[0]), ['c:Gone'], label);
        const out = O.orderFromPlot(recipe, ord, plot);
        assert.deepEqual(placeOf(out.patch.order.anchors, 'Gone'), own, `${label}: a missing record's end place is the same place`);
    }
    for (const [label, own] of [['first', { key: k('Gone'), after: null }], ['after T', { key: k('Gone'), after: k('T') }], ['pinned', { key: k('Gone'), after: k('T'), pin: true }]]) {
        const { recipe, ord } = four({ mode: 'manual', anchors: [own] });
        const out = O.orderFromPlot(recipe, ord, plot);
        assert.deepEqual(placeOf(out.patch.order.anchors, 'Gone'), own, label);
    }
});

test('from a plot: whatever order the plot draws, every missing record is still placed, its end and its pin as they were (seeded)', () => {
    let seed = 20261203;
    const rand = () => { seed = (seed * 1664525 + 1013904223) % 4294967296; return seed / 4294967296; };
    const shapes = [{ last: true }, { last: true, pin: true }, { after: null }, { after: k('T') }, { after: k('NK'), pin: true }];
    for (let run = 0; run < 60; run++) {
        const own = { key: k('Gone'), ...shapes[run % shapes.length] };
        const { recipe, ord } = four({ mode: 'manual', anchors: [own] });
        const plot = TYPES.map(k).sort(() => rand() - 0.5).slice(0, 2 + Math.floor(rand() * 3));
        const out = O.orderFromPlot(recipe, ord, plot);
        if (!out) continue;
        const gone = out.patch.order.anchors.find((a) => a.key[0] === 'c:Gone');
        assert.ok(gone, `run ${run}: the missing record is still placed`);
        assert.equal(gone.pin === true, own.pin === true, `run ${run}: its pin`);
        if (own.last === true) assert.equal(gone.last, true, `run ${run}: the end it held is still the end`);
        if (own.after === null) assert.equal(gone.after, null, `run ${run}: first stays first`);
    }
});

// ============================================================================================ old links

const golden = JSON.parse(fs.readFileSync(path.join(here, '..', 'data', 'golden', 'order_legacy_keys.json'), 'utf8'));

test('legacy: order.keys shows what 0.8.2 d090ef98 showed, through anchors, only moved groups are custom by position, and keys are never written', () => {
    for (const cs of golden.cases) {
        const { recipe, ord } = orderOf(cs.raw, cs.parts, cs.groups);
        assert.deepEqual(ord.all.map((g) => [g.key, g.name, g.n, g.index]), cs.shown.map((g) => [g.key, g.name, g.n, g.index]), cs.name);
        assert.equal(ord.status.legacy, true, cs.name);
        assert.equal(ord.status.state, 'manual', cs.name);
        const anchored = ord.all.filter((g) => g.saved.includes('position')).map((g) => keyText(g.key));
        assert.deepEqual(anchored.sort(), ord.order.anchors.map((a) => keyText(a.key)).sort(), cs.name);
        assert.ok(anchored.length <= ord.all.length, cs.name);
        // the conversion: mode and anchors, no keys, and the same list when read again
        const conv = O.convertKeys(recipe, ord);
        assert.ok('order' in conv.patch, cs.name);
        const next = normalizeGrouping(O.applyPatch(recipe, conv.patch)).recipe;
        assert.equal(next.order === undefined || !('keys' in next.order), true, cs.name);
        const again = orderOf(next, cs.parts, cs.groups).ord;
        assert.deepEqual(again.all.map((g) => g.key), ord.all.map((g) => g.key), cs.name);
        assert.equal(again.status.legacy, false, cs.name);
        assert.equal(O.convertKeys(next, again), null, 'converting twice changes nothing');
    }
});

test('legacy: the minimal anchors, an empty group known only by the list stays in the list, and every writer writes anchors', () => {
    const complete = golden.cases.find((x) => x.name === 'complete list');
    const { recipe, ord } = orderOf(complete.raw, complete.parts, complete.groups);
    assert.equal(ord.order.anchors.length < 4, true, 'NK B T Mono over B T NK Mono: NK moves, the rest stay');
    assert.deepEqual(ord.order.anchors, [{ key: k('NK'), after: null }]);
    const empty = golden.cases.find((x) => x.name === 'an empty group known only by the list');
    const known = orderOf(empty.raw, empty.parts, empty.groups).ord;
    assert.ok(known.order.anchors.some((a) => a.key[0] === 'c:Gone'), 'forced');
    assert.equal(known.all.find((g) => g.key[0] === 'c:Gone').index, -1);
    // a move on a legacy order writes anchors, not keys
    const moved = O.moveInOrder(recipe, ord, k('Mono'), k('NK'));
    assert.equal('keys' in moved.patch.order, false);
    assert.equal(moved.patch.order.mode, 'manual');
    assert.deepEqual(names(readBack(apply(recipe, moved))), ['Mono', 'NK', 'B', 'T']);
});

// ============================================================================================ the property test

function rng(seed) {
    let a = seed >>> 0;
    return () => {
        a = (a + 0x6D2B79F5) >>> 0;
        let t = a;
        t = Math.imul(t ^ (t >>> 15), t | 1);
        t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
}
const COLLATOR = new Intl.Collator('en', { numeric: true, sensitivity: 'base' });

/** The rule's order as the test computes it on its own: `levels` in the data's order, `counts` by level. */
function ruleOrder(levels, counts, rule) {
    const idx = new Map(levels.map((l, i) => [l, i]));
    const byDefault = (a, b) => idx.get(a) - idx.get(b);
    const label = (l) => l.slice(2);
    const reverse = rule.reverse === true;
    if (rule.by === 'size') {
        const withCells = levels.filter((l) => counts[l] > 0).sort((a, b) => (reverse ? counts[a] - counts[b] : counts[b] - counts[a]) || byDefault(a, b));
        return [...withCells, ...levels.filter((l) => counts[l] === 0)];
    }
    if (rule.by === 'name') return [...levels].sort((a, b) => (reverse ? -1 : 1) * COLLATOR.compare(label(a), label(b)) || byDefault(a, b));
    return reverse ? [...levels].reverse() : [...levels];
}

function run(seed, steps) {
    const rand = rng(seed);
    const pick = (list) => list[Math.floor(rand() * list.length)];
    const n = 3 + Math.floor(rand() * 38);
    const levels = Array.from({ length: n }, (_, i) => c(`g${i}`));
    const fresh = () => Object.fromEntries(levels.map((l) => [l, rand() < 0.15 ? 0 : 1 + Math.floor(rand() * 5) * 10]));
    let counts = fresh();
    let recipe = normalizeGrouping({ version: 1, partitionings: [obs('x')] }).recipe;
    const touched = new Set();
    const lack = new Set();
    const read = () => {
        const present = levels.filter((l) => !lack.has(l));
        const parts = [{ levels: present, counts: present.map((l) => counts[l]) }];
        const groups = present.filter((l) => counts[l] > 0).map((l) => [[l], counts[l]]);
        const out = orderOf(recipe, parts, groups);
        return out.ord;
    };
    const ruleNow = () => ({ by: recipe.order && recipe.order.by, reverse: recipe.order && recipe.order.reverse === true });
    const manualNow = () => !!(recipe.order && recipe.order.mode === 'manual');
    const shown = (ord) => ord.all.filter((g) => !g.small).map((g) => g.key[0]);
    const present = () => levels.filter((l) => !lack.has(l));
    const check = (ord, label, expected) => {
        const list = shown(ord);
        assert.equal(new Set(list).size, list.length, `${label}: each group once`);
        if (expected) assert.deepEqual(list, expected, `${label}: the list`);
        if (!manualNow()) {
            assert.deepEqual(list, ruleOrder(present(), counts, ruleNow()), `${label}: Rule mode is the rule's order`);
            assert.equal(savedPositions(ord).length, 0, `${label}: no position in Rule mode`);
        } else {
            const plain = list.filter((l) => !ord.all.find((g) => g.key[0] === l).saved.includes('position'));
            const full = ruleOrder(present(), counts, ruleNow());
            assert.deepEqual(plain, full.filter((l) => plain.includes(l)), `${label}: the unanchored groups are in base order`);
        }
        const anchors = (recipe.order && recipe.order.anchors) || [];
        assert.equal(new Set(anchors.map((a) => keyText(a.key))).size, anchors.length, `${label}: one anchor per group`);
        const after = new Map(anchors.filter((a) => Array.isArray(a.after)).map((a) => [keyText(a.key), keyText(a.after)]));
        for (const start of after.keys()) {
            const seen = new Set();
            for (let t = start; t; t = after.get(t)) { assert.ok(!seen.has(t), `${label}: a stored cycle`); seen.add(t); }
        }
        for (const a of anchors) assert.ok(touched.has(a.key[0]), `${label}: ${a.key[0]} is anchored without having been moved or frozen`);
        assert.equal(O.ANCHOR_DEBUG.fallbacks, 0, `${label}: the fallback of a move is never taken`);
    };
    const doIt = (out) => { if (out) recipe = normalizeGrouping(O.applyPatch(recipe, out.patch)).recipe; return out; };
    O.ANCHOR_DEBUG.fallbacks = 0;
    check(read(), `seed ${seed} start`);
    for (let step = 0; step < steps; step++) {
        const ord = read();
        const list = shown(ord);
        const label = `seed ${seed} step ${step}`;
        const kind = pick(['move', 'move', 'move', 'reset', 'drop', 'freeze', 'freezeAll', 'reverse', 'rule', 'manual', 'counts', 'off', 'putBack', 'lack', 'ruleManual']);
        if (kind === 'move') {
            const x = pick(list);
            const rest = list.filter((l) => l !== x);
            const before = rand() < 0.2 ? null : pick(rest);
            const was = manualNow();
            const out = O.moveInOrder(recipe, ord, [x], before ? [before] : null);
            const to = (() => { const i = before === null ? rest.length : rest.indexOf(before); return [...rest.slice(0, i), x, ...rest.slice(i)]; })();
            if (to.join() === list.join()) { assert.equal(out, null, label); continue; }
            touched.add(x);
            doIt(out);
            if (!was) assert.equal(recipe.order.anchors.length, 1, `${label}: a move under a rule leaves one anchor`);
            check(read(), `${label} move`, to);
        } else if (kind === 'reset' || kind === 'drop') {
            const custom = ord.all.filter((g) => g.origin === 'custom' && !g.small);
            if (!custom.length) continue;
            const x = pick(custom).key;
            const out = O.dropGroup(recipe, ord, x);
            if (!out) continue;
            doIt(out);
            const next = read();
            const others = list.filter((l) => l !== x[0]);
            assert.deepEqual(shown(next).filter((l) => l !== x[0]), others, `${label}: no other row moves when ${x[0]} is reset`);
            check(next, `${label} reset`);
        } else if (kind === 'freeze') {
            // 0.8.2 (order-only custom, 9): any row with a part still automatic, a custom one included
            const free = ord.all.filter((g) => !g.small && O.unsavedParts(g, ord).length);
            if (!free.length) continue;
            const x = pick(free);
            touched.add(x.key[0]);
            doIt(O.freezeGroup(recipe, ord, x.key));
            check(read(), `${label} freeze`, list);
        } else if (kind === 'freezeAll') {
            // every row of the list gets a pinned anchor in the chain (0.8.2): the empty and the custom ones too
            const free = ord.all.filter((g) => !g.small && O.unsavedParts(g, ord).length);
            if (!free.length) continue;
            for (const g of ord.all.filter((x) => !x.small)) touched.add(g.key[0]);
            doIt(O.freezeAll(recipe, ord));
            check(read(), `${label} freeze all`, list);
        } else if (kind === 'reverse') {
            const was = manualNow();
            doIt(O.reverseOrder(recipe, 'groups', ord));
            // the mirror is exact but for the rule's own ties: equal counts and empty groups under By cells are not mirrored
            const tied = ruleNow().by === 'size' || (recipe.order && recipe.order.by === 'size');
            const sizes = present().map((l) => counts[l]);
            const ties = tied && (sizes.includes(0) || new Set(sizes).size !== sizes.length);
            check(read(), `${label} reverse`, was && !ties ? [...list].reverse() : undefined);
        } else if (kind === 'rule') {
            const rule = pick([null, { by: 'size' }, { by: 'name' }, { reverse: true }, { by: 'size', reverse: true }, { by: 'name', reverse: true }]);
            doIt(O.setOrder(recipe, 'groups', rule));
            assert.equal(manualNow(), false, `${label}: a rule ends Manual`);
            check(read(), `${label} rule`);
        } else if (kind === 'manual') {
            doIt(O.setManual(recipe));
            check(read(), `${label} manual`);
        } else if (kind === 'ruleManual') {
            // choose a rule and Manual again, with the rule and the data as they were: the list as it was
            if (!manualNow()) continue;
            const rule = pick([null, { by: 'size' }, { by: 'name' }, { reverse: true }]);
            const before = recipe;
            doIt(O.setOrder(recipe, 'groups', rule));
            check(read(), `${label} rule for a while`);
            const back = { ...(before.order.by ? { by: before.order.by } : {}), ...(before.order.reverse ? { reverse: true } : {}) };
            doIt(O.setOrder(recipe, 'groups', Object.keys(back).length ? back : null));
            doIt(O.setManual(recipe));
            check(read(), `${label} Manual again`, list);
        } else if (kind === 'counts') {
            counts = fresh();
            check(read(), `${label} counts`);
        } else if (kind === 'off') {
            const x = pick(list);
            doIt(O.setGroupOff(recipe, ord, [x], !ord.all.find((g) => g.key[0] === x).off));
            check(read(), `${label} off`, list);
        } else if (kind === 'putBack') {
            const out = O.clearAnchors(recipe, ord);
            if (!out) continue;
            doIt(out);
            assert.equal(manualNow(), false);
            check(read(), `${label} put back`);
        } else if (kind === 'lack') {
            if (!manualNow() || present().length < 3) continue;
            const x = pick(present());
            if ((recipe.groupOverrides || []).some((o) => o.key && o.key[0] === x)) continue;       // a group with a setting stays known
            lack.add(x);
            const mid = read();
            check(mid, `${label} lacking ${x}`);
            lack.delete(x);
            check(read(), `${label} ${x} is back`, list);
        }
    }
}

test('property: seeded random runs of moves, Reset, Drop, Freeze, Reverse, rules, Manual and changes of the counts agree with a plain list', () => {
    const seeds = Array.from({ length: 60 }, (_, i) => 1000 + i);
    for (const seed of seeds) run(seed, 40);
});

test('a group the user moves is custom, also when a custom group that sat after it carries the move (reset, then move)', () => {
    // Mono was put right after NK; NK is automatic (it was reset). Moving NK below Mono is done by Mono's anchor alone, but the moved group is NK.
    const { recipe } = four({ mode: 'manual', anchors: [{ key: k('Mono'), after: k('NK') }] });
    const ord = readBack(recipe);
    assert.deepEqual(names(ord), ['B', 'T', 'NK', 'Mono']);
    const out = O.moveInOrder(recipe, ord, k('NK'), null);
    const next = apply(recipe, out);
    const read = readBack(next);
    assert.deepEqual(names(read), ['B', 'T', 'Mono', 'NK']);
    assert.ok(read.all.find((g) => g.key[0] === 'c:NK').saved.includes('position'), 'the group that was moved is custom');
    assert.ok(O.ANCHOR_DEBUG.fallbacks === 0);
});

test('a move that leaves no anchor at all is still the way back to the natural order', () => {
    const { recipe, ord } = four(null);
    const one = apply(recipe, O.moveInOrder(recipe, ord, k('B'), k('NK')));
    const back = apply(one, O.moveInOrder(one, readBack(one), k('T'), k('NK')));
    assert.equal(back.order, undefined);
});


test('a stored cycle puts every group in the list once (the group a cycle made dormant was queued twice and the list lost groups)', () => {
    const b = base('a', 'b', 'c', 'd', 'e', 'f');
    const res = A.resolveAnchors(b, [{ key: k('a'), after: k('f') }, { key: k('f'), after: k('a') }, { key: k('c'), after: k('f') }]);
    assert.equal(res.sequence.length, 6);
    assert.equal(new Set(res.sequence.map((x) => x[0])).size, 6);
    assert.equal(res.cyclic, 1);
});

test('a group with no cell that only its anchor knows is not pruned by a move: without the anchor it would be gone', () => {
    const { recipe } = four({ mode: 'manual', anchors: [{ key: k('Ghost'), after: k('B') }] });
    const ord = readBack(recipe);
    assert.deepEqual(names(ord), ['B', 'Ghost', 'T', 'NK', 'Mono']);
    // move it to where the order would put an unknown group (the end): it is still a row
    const out = O.moveInOrder(recipe, ord, k('Ghost'), null);
    const next = apply(recipe, out);
    assert.deepEqual(names(readBack(next)), ['B', 'T', 'NK', 'Mono', 'Ghost']);
    assert.ok(next.order.anchors.some((a) => a.key[0] === 'c:Ghost'));
});

function rng2(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
test('property: every move from any stored anchor set (cycles, pins, ghosts, first and last mixed) gives the list the user produced', () => {
  let bad = 0;
  for (let seed = 1; seed < 600; seed++) {
    const r = rng2(seed); const pick = (l) => l[Math.floor(r() * l.length)];
    const n = 3 + Math.floor(r() * 4);
    const levels = Array.from({ length: n }, (_, i) => `c:g${i}`);
    const counts = levels.map(() => (r() < 0.2 ? 0 : 10 + Math.floor(r() * 3) * 10));
    const extra = r() < 0.3 ? ['c:ghost'] : [];
    const anchors = [];
    for (let i = 0; i < 1 + Math.floor(r() * (n + 1)); i++) { const key = [pick([...levels, ...extra])]; const t = r(); const a = t < 0.25 ? { key, after: null } : t < 0.5 ? { key, last: true } : { key, after: [pick([...levels, ...extra, 'c:nope'])] }; if (a.after && a.after[0] === key[0]) continue; if (r() < 0.2) a.pin = true; anchors.push(a); }
    const rule = pick([null, { by: 'size' }, { by: 'name' }, { reverse: true }]);
    const recipe0 = normalizeGrouping({ version: 1, partitionings: [{ source: { type: 'obs', key: 'x' } }], order: { ...(rule || {}), mode: 'manual', anchors }, groupOverrides: r() < 0.3 ? [{ name: 'g1', key: ['c:g1'], label: 'Gee' }] : undefined }).recipe;
    const read = (recipe) => { const rd = { partitionings: [{ levels, counts }], groups: levels.map((l, i) => ({ key: [l], n: counts[i] })).filter((g) => g.n > 0) };
      const g = generatedGroupNames(recipe, rd); const nm = groupNames(recipe, rd); const c = groupingColours(recipe, rd, g); return O.groupingOrder(recipe, rd, nm, { generated: g, colours: c }); };
    const ord = read(recipe0); const list = ord.all.map((g) => g.key[0]);
    for (const x of list) for (let to = 0; to <= list.length - 1; to++) {
      const rest = list.filter((k) => k !== x); const before = to < rest.length ? [rest[to]] : null; const want = [...rest.slice(0, to), x, ...rest.slice(to)];
      if (want.join() === list.join()) continue;
      const out = O.moveInOrder(recipe0, ord, [x], before);
      if (!out) { bad++; if (bad < 6) console.log('NULL', seed, JSON.stringify(recipe0.order), list.join(), x, to); continue; }
      const next = normalizeGrouping(O.applyPatch(recipe0, out.patch)).recipe; const got = read(next).all.map((g) => g.key[0]).join();
      if (got !== want.join()) { bad++; if (bad < 6) console.log('MISMATCH', seed, JSON.stringify(recipe0.order), 'list', list.join(), 'x', x, 'to', to, 'want', want.join(), 'got', got); }
    }
  }
  assert.equal(bad, 0);
});

/**
 * The operator's rule for first and last anchors: at most one group first and one last, no two anchors after the same group, and a
 * move changes the place of the group moved and of no other. Every writer of anchors (moves, Freeze, Freeze all) and the read of a
 * stored order on load are swept over orders that mix anchored groups with groups that follow the rule.
 *
 * Run:  node --test annzarro/tests/js/group-anchor-settle.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const O = await import('../../../static/js/utils/grouping-order.js');
const A = await import('../../../static/js/utils/order-anchors.js');
const { normalizeGrouping, groupNames, generatedGroupNames } = await import('../../../static/js/utils/cell-grouping.js');
const { groupingColours } = await import('../../../static/js/utils/grouping-colours.js');
const { keyText } = await import('../../../static/js/utils/order-schema.js');
const { moveTarget } = await import('../../../static/js/panels/cell-grouping/group-rows.js');

const TYPES = ['a', 'b', 'c', 'd', 'e', 'f'];
const k = (n) => [`c:${n}`];
const COUNTS = [60, 50, 40, 30, 20, 10];

function ordOf(order, extra = {}) {
    const levels = TYPES.map((n) => `c:${n}`);
    const recipe = normalizeGrouping({ version: 1, partitionings: [{ source: { type: 'obs', key: 'cell_type' } }], ...(order ? { order } : {}), ...extra }).recipe;
    const rd = { partitionings: [{ levels, counts: COUNTS }], groups: levels.map((id, i) => ({ key: [id], n: COUNTS[i] })) };
    const generated = generatedGroupNames(recipe, rd);
    const got = groupingColours(recipe, rd, generated);
    const ord = O.groupingOrder(recipe, rd, groupNames(recipe, rd), { generated, colours: { factors: got.factors, groups: got.groups } });
    return { recipe, ord };
}
const names = (ord) => ord.all.filter((g) => !g.small).map((g) => g.key[0].slice(2));
const apply = (recipe, out) => normalizeGrouping(O.applyPatch(recipe, out.patch)).recipe;

/** The three invariants on the stored anchors of a recipe, read back over the data. */
function invariants(recipe, label) {
    const { ord } = ordOf(recipe.order, { groupOverrides: recipe.groupOverrides });
    const anchors = (ord.order.anchors || []).filter((a) => ord.all.some((g) => keyText(g.key) === keyText(a.key)));
    assert.ok(anchors.filter((a) => a.last === true).length <= 1, `${label}: one last at most ${JSON.stringify(anchors)}`);
    assert.ok(anchors.filter((a) => a.after === null).length <= 1, `${label}: one first at most ${JSON.stringify(anchors)}`);
    const afters = anchors.filter((a) => Array.isArray(a.after)).map((a) => keyText(a.after));
    assert.equal(new Set(afters).size, afters.length, `${label}: no two after one group ${JSON.stringify(anchors)}`);
    return ord;
}

// orders that mix anchored groups with groups that follow the rule, several of them stored the messy way
const STARTS = {
    'none': null,
    'one last': { mode: 'manual', anchors: [{ key: k('b'), last: true }] },
    'first and last': { mode: 'manual', anchors: [{ key: k('c'), after: null }, { key: k('a'), last: true }] },
    'three last': { mode: 'manual', anchors: [{ key: k('a'), last: true }, { key: k('c'), last: true }, { key: k('e'), last: true }] },
    'two first, two last': { mode: 'manual', anchors: [{ key: k('d'), after: null }, { key: k('e'), after: null }, { key: k('a'), last: true }, { key: k('b'), last: true }] },
    'two after one': { mode: 'manual', anchors: [{ key: k('e'), after: k('b') }, { key: k('f'), after: k('b') }] },
    'chain': { mode: 'manual', anchors: [{ key: k('f'), after: null }, { key: k('a'), after: k('f') }, { key: k('b'), after: k('a') }] },
    'by size': { by: 'size', reverse: true },
    // a group with 0 cells is a row like any other: it takes part in the moves, the settling and the invariants
    'empty row first': { mode: 'manual', anchors: [{ key: k('z'), after: null }, { key: k('c'), after: null }] },
    'empty row last': { mode: 'manual', anchors: [{ key: k('z'), last: true }, { key: k('b'), last: true }] },
    'empty row in the middle': { mode: 'manual', anchors: [{ key: k('z'), after: k('c') }, { key: k('e'), after: k('c') }] },
};

for (const [name, start] of Object.entries(STARTS)) {
    test(`every (from, to) move from "${name}" lands as asked, with the invariants and no other group moved`, () => {
        const { recipe, ord } = ordOf(start);
        const before = names(ord);
        const n = before.length;
        for (let from = 0; from < n; from++) {
            for (let to = 0; to < n; to++) {
                if (from === to) continue;
                const t = moveTarget(ord.all, k(before[from]), to + 1);
                assert.ok(t, `a move ${from} -> ${to}`);
                const out = O.moveInOrder(recipe, ord, k(before[from]), t.before);
                assert.ok(out, `${name} ${from} -> ${to}`);
                const next = apply(recipe, out);
                const want = before.filter((_, i) => i !== from);
                want.splice(to, 0, before[from]);
                const read = invariants(next, `${name} ${from} -> ${to}`);
                assert.deepEqual(names(read), want, `${name} ${from} -> ${to}`);
                // a group that follows the rule keeps having no anchor: only the ones that had one, and the mover, are stored
                const had = new Set((ord.order.anchors || []).map((a) => keyText(a.key)));
                had.add(keyText(k(before[from])));
                for (const a of read.order.anchors || []) assert.ok(had.has(keyText(a.key)), `${name} ${from} -> ${to}: ${keyText(a.key)} gained an anchor`);
            }
        }
    });
}

test('the group moved below the last group is last, and the one that was last is after the group above it', () => {
    const { recipe, ord } = ordOf({ mode: 'manual', anchors: [{ key: k('a'), last: true }] });
    assert.equal(names(ord).join(''), 'bcdefa');
    const out = O.moveInOrder(recipe, ord, k('c'), null);
    const anchors = apply(recipe, out).order.anchors;
    assert.deepEqual(anchors.find((a) => keyText(a.key) === keyText(k('c'))), { key: k('c'), last: true });
    const was = anchors.find((a) => keyText(a.key) === keyText(k('a')));
    assert.ok(was && was.last === undefined && Array.isArray(was.after), JSON.stringify(anchors));
});

test('a group placed above the first group is first, and the old first is after the new one', () => {
    const { recipe, ord } = ordOf({ mode: 'manual', anchors: [{ key: k('d'), after: null }] });
    const out = O.moveInOrder(recipe, ord, k('f'), k('d'));
    const anchors = apply(recipe, out).order.anchors;
    assert.deepEqual(anchors.find((a) => keyText(a.key) === keyText(k('f'))), { key: k('f'), after: null });
    assert.deepEqual(anchors.find((a) => keyText(a.key) === keyText(k('d'))), { key: k('d'), after: k('f') });
});

test('when the last group moves up, the custom group above its old place takes last', () => {
    const { recipe, ord } = ordOf({ mode: 'manual', anchors: [{ key: k('e'), after: k('b') }, { key: k('c'), last: true }] });
    // order: a b e d f c? the list on screen
    const list = names(ord);
    const last = list[list.length - 1];
    assert.equal(last, 'c');
    const above = list[list.length - 2];
    const out = O.moveInOrder(recipe, ord, k('c'), k(list[0]));
    const anchors = apply(recipe, out).order.anchors;
    const aboveAnchor = anchors.find((a) => keyText(a.key) === keyText(k(above)));
    if (aboveAnchor) assert.equal(aboveAnchor.last, true, JSON.stringify(anchors));
});

test('Freeze and Freeze all write one last at most and no two after one group, from every start', () => {
    for (const [name, start] of Object.entries(STARTS)) {
        const { recipe, ord } = ordOf(start);
        const all = O.freezeAll(recipe, ord);
        assert.ok(all, name);
        const frozen = apply(recipe, all);
        const read = invariants(frozen, `freeze all from ${name}`);
        assert.deepEqual(names(read), names(ord), `freeze all keeps the list (${name})`);
        for (const g of names(ord)) {
            const one = O.freezeGroup(recipe, ord, k(g));
            if (!one) continue;
            const r = invariants(apply(recipe, one), `freeze ${g} from ${name}`);
            assert.deepEqual(names(r), names(ord), `freeze ${g} keeps the list (${name})`);
        }
    }
});

test('on load several last anchors, several first and two after one group are settled over the order they resolve to', () => {
    for (const [name, start] of Object.entries(STARTS)) {
        const { recipe, ord } = ordOf(start);
        const out = O.settleStoredOrder(recipe, ord);
        if (!out) continue;
        const next = apply(recipe, out);
        const read = invariants(next, `load ${name}`);
        assert.deepEqual(names(read), names(ord), `the view looks the same (${name})`);
        // idempotent
        assert.equal(O.settleStoredOrder(next, read), null, `settled once is settled (${name})`);
    }
    const { recipe, ord } = ordOf(STARTS['three last']);
    assert.ok(O.settleStoredOrder(recipe, ord), 'three last anchors are rewritten');
    assert.equal(O.settleStoredOrder(...Object.values(ordOf(null))), null, 'no order, nothing to settle');
});

test('settleAnchors: first only at the top, last only at the end for the group that was last or is named', () => {
    const list = ['a', 'b', 'c', 'd'].map(k);
    const out = A.settleAnchors([{ key: k('c'), after: null }, { key: k('b'), last: true }, { key: k('d'), after: k('a') }], list, { last: new Set([keyText(k('d'))]) });
    assert.deepEqual(out, [{ key: k('c'), after: k('b') }, { key: k('b'), after: k('a') }, { key: k('d'), last: true }]);
    assert.deepEqual(A.settleAnchors([{ key: k('z'), after: null }, { key: k('a'), last: true }], list, { applies: (t) => t !== keyText(k('a')) }),
        [{ key: k('z'), after: null }, { key: k('a'), last: true }], 'a group the list lacks, and one that does not apply, stay');
});

test('the operator repro: three groups dragged to first, one after the other, leave one first and the others chained after it', () => {
    let { recipe, ord } = ordOf(null);
    const moved = ['d', 'b', 'e'];
    for (const g of moved) {
        const list = names(ord);
        const out = O.moveInOrder(recipe, ord, k(g), k(list[0]));
        assert.ok(out, `${g} to first`);
        recipe = apply(recipe, out);
        ord = ordOf(recipe.order).ord;
        assert.equal(names(ord)[0], g, `${g} is on top`);
        invariants(recipe, `after ${g} to first`);
    }
    const anchors = recipe.order.anchors;
    assert.deepEqual(anchors.filter((a) => a.after === null).map((a) => a.key[0]), ['c:e'], 'exactly one first');
    assert.equal(names(ord).slice(0, 3).join(''), 'ebd');
    const after = (g) => anchors.find((a) => keyText(a.key) === keyText(k(g)));
    assert.deepEqual(after('b').after, k('e'));
    assert.deepEqual(after('d').after, k('b'));
});

test('an empty row is a row: it is in the list, moves, and is settled like the others', () => {
    for (const name of ['empty row first', 'empty row last', 'empty row in the middle']) {
        const { ord } = ordOf(STARTS[name]);
        assert.ok(names(ord).includes('z'), `${name}: z is a row`);
        assert.ok(ord.all.find((g) => g.key[0] === 'c:z').index < 0, `${name}: z has no cells`);
    }
});

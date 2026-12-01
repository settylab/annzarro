/**
 * Order-only custom groups: one lifecycle for everything saved under a group key (order-only-custom-082.md, 0.8.2). A saved
 * record is an entry, an anchor, or both; every record is shown in exactly one place, every control that removes what is saved
 * for a group removes the whole record, nothing is pruned behind the user's back, and after Drop all no stored part names a key
 * that is no row (an `after` on a dormant row, which says so, excepted).
 *
 * Pure; the reply is built by hand: Direction (up, down, neutral) and Batch (A, B), every combination holding cells.
 *
 * Run:  node --test annzarro/tests/js/grouping-missing.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const O = await import('../../../static/js/utils/grouping-order.js');
const A = await import('../../../static/js/utils/order-anchors.js');
const { normalizeGrouping, groupNames, generatedGroupNames } = await import('../../../static/js/utils/cell-grouping.js');
const { groupingColours } = await import('../../../static/js/utils/grouping-colours.js');
const { keyText } = await import('../../../static/js/utils/order-schema.js');
const { removeFactor } = await import('../../../static/js/panels/cell-grouping/factors.js');
const B = await import('../../../static/js/panels/cell-grouping/bulk-actions.js');

const DIR = ['up', 'down', 'neutral'];
const BATCH = ['A', 'B'];
const c = (n) => `c:${n}`;
const k = (...n) => n.map(c);

/** The reply of a grouping: one obs factor per list of level names, every combination holding cells. */
function replyFor(recipe, hide = new Map()) {
    const lists = recipe.partitionings.map((p) => {
        const all = p.source.key === 'Direction' ? DIR : BATCH;
        const off = hide.get(p.source.key) || [];
        return { all: all.map(c), levels: all.filter((n) => !off.includes(n)).map(c) };
    });
    let keys = [[]];
    for (const l of lists) keys = keys.flatMap((key) => l.levels.map((id) => [...key, id]));
    const groups = keys.map((key, i) => ({ key, n: 60 - i }));
    return { partitionings: lists.map((l, i) => ({ levels: l.levels, categories: l.all,
        counts: l.levels.map((id) => groups.filter((g) => g.key[i] === id).reduce((s, g) => s + g.n, 0)) })),
        groups, n_shown: groups.reduce((s, g) => s + g.n, 0) };
}
function ordOf(recipe, reply = replyFor(recipe)) {
    const generated = generatedGroupNames(recipe, reply);
    const names = groupNames(recipe, reply);
    const got = groupingColours(recipe, reply, generated);
    return O.groupingOrder(recipe, reply, names, { generated, colours: { factors: got.factors, groups: got.groups } });
}
const apply = (recipe, out) => { assert.ok(out, 'an action to take'); return normalizeGrouping(O.applyPatch(recipe, out.patch)).recipe; };
const withFactor = (recipe, key) => normalizeGrouping({ ...recipe, partitionings: [...recipe.partitionings, { source: { type: 'obs', key } }] }).recipe;
const withoutFactor = (recipe, i) => normalizeGrouping({ ...recipe, partitionings: removeFactor(recipe.partitionings, i) }).recipe;
const dir = () => ({ source: { type: 'obs', key: 'Direction' } });
const recipeOf = (raw) => normalizeGrouping({ version: 1, partitionings: [dir()], ...raw }).recipe;
const listOf = (ord) => ord.all.filter((g) => !g.small).map((g) => keyText(g.key));
const customOf = (ord) => ord.all.filter((g) => g.origin === 'custom').map((g) => g.key.map((id) => id.slice(2)).join('|'));

/** The operator's stored state: an entry on `up`, `up` first and pinned, `neutral` last. */
const operatorState = () => recipeOf({ groupOverrides: [{ name: 'up', key: k('up'), label: 'Up-regulated', color: '#d62728' }],
    order: { mode: 'manual', anchors: [{ key: k('up'), after: null, pin: true }, { key: k('neutral'), last: true }] } });

/** The "empty" item of the All groups menu (Drop all), run the way the menu runs it. */
function dropAll(recipe, ord) {
    const item = B.bulkItems(recipe, ord, { question: (text, label, go) => go(), run: () => {}, freezeNow: () => {} }).find((d) => d.id === 'empty');
    let out = null;
    const how = { question: (text, label, go) => go(), run: (result) => { out = result; }, freezeNow: () => {} };
    const live = B.bulkItems(recipe, ord, how).find((d) => d.id === 'empty');
    if (live.enabled) live.run();
    return { item, out };
}

// ============================================================================================ 1. the operator's sequences

test("the operator's first sequence: add a factor, Drop all, remove the factor: no group is custom", () => {
    const start = operatorState();
    const two = withFactor(start, 'Batch');
    const ord = ordOf(two);
    assert.equal(ord.missing.length, 2, 'two saved records, neither a row');
    const up = ord.missing.find((r) => r.name === 'up' || r.name === 'Up-regulated' || (r.entry && r.entry.name === 'up'));
    const neutral = ord.missing.find((r) => r.anchor && keyText(r.anchor.key) === keyText(k('neutral')));
    assert.deepEqual(up.saved, ['name', 'colour', 'position']);
    assert.deepEqual(neutral.saved, ['position']);
    const { out } = dropAll(two, ord);
    const dropped = apply(two, out);
    assert.equal(dropped.order, undefined, 'both anchors are gone');
    assert.equal(dropped.groupOverrides, undefined, 'and the entry');
    const home = withoutFactor(dropped, 1);
    assert.deepEqual(customOf(ordOf(home)), []);
    assert.equal(home.order, undefined);
});

test("the operator's second sequence: two places only, a factor added: both are listed, Drop all is enabled and drops them", () => {
    const clean = recipeOf({ order: { mode: 'manual', anchors: [{ key: k('neutral'), after: null }, { key: k('up'), last: true }] } });
    const two = withFactor(clean, 'Batch');
    const ord = ordOf(two);
    assert.equal(ord.missing.length, 2);
    assert.deepEqual(ord.missing.map((r) => r.saved), [['position'], ['position']]);
    const { item, out } = dropAll(two, ord);
    assert.equal(item.enabled, true, 'enabled: there is a missing record');
    assert.equal(out.count, 2);
    assert.equal(ord.status.state, 'default', 'the list is the rule\'s: the button does not say "manual · 0 moved"');
    assert.equal(ord.status.held, 2);
    assert.equal(ord.order.mode, 'manual', 'the stored order keeps its mode: a move still adds its anchor');
    // kept: removing the factor brings both back, at their places, custom (the return is intended)
    const home = ordOf(withoutFactor(two, 1));
    assert.deepEqual(customOf(home).sort(), ['neutral', 'up']);
    assert.deepEqual(home.all.map((g) => g.key[0].slice(2)), ['neutral', 'down', 'up']);
    // dropped in between: nothing returns
    const back = withoutFactor(apply(two, out), 1);
    assert.deepEqual(customOf(ordOf(back)), []);
});

test('Drop on a missing row removes the whole record: its entry and its anchor; the other record stays listed', () => {
    const two = withFactor(operatorState(), 'Batch');
    const ord = ordOf(two);
    const up = ord.missing.find((r) => r.entry);
    const out = O.dropMissing(two, ord, new Set([up.id]));
    const next = apply(two, out);
    assert.equal(next.groupOverrides, undefined);
    assert.deepEqual(next.order.anchors.map((a) => keyText(a.key)), [keyText(k('neutral'))], "up's pinned anchor went with it; neutral's stays");
    assert.deepEqual(ordOf(next).missing.map((r) => r.saved), [['position']]);
    assert.deepEqual(customOf(ordOf(withoutFactor(next, 1))), ['neutral'], 'only the other group is custom when the factor is removed');
});

// ============================================================================================ 2. the invariant, exhaustively

function perms(a) { return a.length <= 1 ? [a] : a.flatMap((x, i) => perms(a.filter((_, j) => j !== i)).map((p) => [x, ...p])); }
/** Every anchor combination of the three groups: none, first, last, after another; pinned or not; every stored order. */
function* anchorStates(names) {
    const opts = (g) => [null, { after: null }, { last: true }, ...names.filter((x) => x !== g).map((x) => ({ after: [c(x)] }))];
    const rec = function* (i, acc) {
        if (i === names.length) { yield acc; return; }
        for (const o of opts(names[i])) for (const pin of o ? [false, true] : [false]) yield* rec(i + 1, o ? [...acc, { key: [c(names[i])], ...o, ...(pin ? { pin: true } : {}) }] : acc);
    };
    for (const set of rec(0, [])) for (const p of perms(set)) yield p;
}
const ENTRIES = [[], [{ name: 'up', key: k('up'), label: 'Up', color: '#d62728' }, { name: 'a 0.8.1 entry no group has', label: 'Gone' }]];
const RULES = [{ mode: 'manual' }, { by: 'name' }];
const TRANSITIONS = [
    { name: 'add a factor', to: (r) => ({ recipe: withFactor(r, 'Batch'), reply: undefined }), back: (r) => withoutFactor(r, 1) },
    { name: 'untick up', to: (r) => ({ recipe: r, reply: replyFor(r, new Map([['Direction', ['up']]])) }), back: (r) => r },
    { name: 'untick neutral', to: (r) => ({ recipe: r, reply: replyFor(r, new Map([['Direction', ['neutral']]])) }), back: (r) => r },
    { name: 'untick up and down', to: (r) => ({ recipe: r, reply: replyFor(r, new Map([['Direction', ['up', 'down']]])) }), back: (r) => r }];

/** The stored parts that name a key that is no row. An `after` that is no row is allowed on a dormant row (it says so). */
function invisible(recipe, reply) {
    const ord = ordOf(recipe, reply);
    const rows = new Map(ord.all.map((g) => [keyText(g.key), g]));
    const bad = [];
    const placed = new Set(ord.all.map((g) => g.entry).filter(Boolean));
    for (const o of recipe.groupOverrides || []) if (!placed.has(o)) bad.push(`entry ${o.key ? o.key.join('|') : o.name}`);
    for (const a of (recipe.order && recipe.order.anchors) || []) {
        const g = rows.get(keyText(a.key));
        if (!g) { bad.push(`anchor ${a.key.join('|')}`); continue; }
        if (Array.isArray(a.after) && !rows.has(keyText(a.after)) && ord.order.mode === 'manual' && !g.saved.includes('position')) bad.push(`after ${a.after.join('|')} of ${a.key.join('|')}`);
    }
    return bad;
}

test('after Drop all no stored part names a key that is no row, no remaining row moves, and nothing returns when the change is undone', () => {
    const before = O.ANCHOR_DEBUG.fallbacks;
    let states = 0;
    const failures = [];
    for (const anchors of anchorStates(DIR)) {
        for (const entries of ENTRIES) {
            for (const rule of RULES) {
                const { mode, ...rest } = rule;
                const order = anchors.length ? { ...rest, ...(mode ? { mode } : {}), anchors } : (Object.keys(rest).length ? rest : null);
                const start = recipeOf({ ...(entries.length ? { groupOverrides: entries } : {}), ...(order ? { order } : {}) });
                for (const tr of TRANSITIONS) {
                    states++;
                    const { recipe, reply } = tr.to(start);
                    const ord = ordOf(recipe, reply);
                    const out = O.dropEmptyGroups(recipe, ord);
                    const after = out ? apply(recipe, out) : recipe;
                    const bad = invisible(after, reply);
                    const now = listOf(ordOf(after, reply));
                    const kept = new Set(now);
                    const moved = listOf(ord).filter((t) => kept.has(t)).join('\n') !== now.join('\n');
                    const shownAtDrop = new Set(ord.all.map((g) => keyText(g.key)));
                    const home = tr.back(after);
                    const ordHome = ordOf(home);
                    const returned = ordHome.all.filter((g) => g.origin === 'custom' && !shownAtDrop.has(keyText(g.key)));
                    const stored = ((home.order && home.order.anchors) || []).filter((a) => !shownAtDrop.has(keyText(a.key)));
                    if (bad.length || moved || returned.length || stored.length) {
                        if (failures.length < 3) failures.push({ tr: tr.name, order, entries: entries.length, bad, moved, returned: returned.length, stored: stored.length });
                    }
                }
            }
        }
    }
    assert.ok(states > 10000, `the grid is wide (${states} states)`);
    assert.deepEqual(failures, []);
    assert.equal(O.ANCHOR_DEBUG.fallbacks, before, 'no drop needed the fallback of an order edit');
});

// ============================================================================================ 3. chains, the other direction, a rule

test('a place chained through a dropped group stays where it is', () => {
    for (const head of [{ after: null }, { last: true }]) {
        const chain = recipeOf({ order: { mode: 'manual', anchors: [{ key: k('neutral'), ...head, pin: true }, { key: k('down'), after: k('neutral'), pin: true }, { key: k('up'), after: k('down'), pin: true }] } });
        const reply = replyFor(chain, new Map([['Direction', ['down']]]));
        const ord = ordOf(chain, reply);
        const shown = listOf(ord);
        assert.deepEqual(ord.missing.map((r) => r.id), [`k${keyText(k('down'))}`], 'down is unticked: its record is missing');
        const out = O.dropMissing(chain, ord, null);
        const next = apply(chain, out);
        assert.deepEqual(listOf(ordOf(next, reply)), shown, `no row moves (head ${JSON.stringify(head)})`);
        assert.equal((next.order.anchors || []).some((a) => keyText(a.key) === keyText(k('down'))), false);
        assert.deepEqual(invisible(next, reply), []);
    }
});

test('the other direction: records made on two factors, one removed, Drop all, the factor added again: nothing is custom', () => {
    const two = normalizeGrouping({ version: 1, partitionings: [dir(), { source: { type: 'obs', key: 'Batch' } }],
        groupOverrides: [{ name: 'up | A', key: k('up', 'A'), color: '#d62728' }],
        order: { mode: 'manual', anchors: [{ key: k('neutral', 'B'), after: null }, { key: k('down', 'A'), after: k('neutral', 'B') }] } }).recipe;
    const one = withoutFactor(two, 1);
    const ord = ordOf(one);
    assert.equal(ord.missing.length, 3);
    const { out } = dropAll(one, ord);
    const dropped = apply(one, out);
    assert.deepEqual(invisible(dropped, undefined), []);
    assert.deepEqual(customOf(ordOf(withFactor(dropped, 'Batch'))), []);
});

test('under a rule: the anchor of a row is not missing, the anchor of a key that is no row is, and Drop all removes only that one', () => {
    const recipe = recipeOf({ order: { by: 'name', anchors: [{ key: k('up'), after: null }, { key: k('ghost'), after: null }] } });
    const ord = ordOf(recipe);
    assert.deepEqual(ord.missing.map((r) => r.id), [`k${keyText(k('ghost'))}`]);
    const out = O.dropMissing(recipe, ord, null);
    const next = apply(recipe, out);
    assert.deepEqual(next.order.anchors.map((a) => keyText(a.key)), [keyText(k('up'))]);
    assert.equal(next.order.by, 'name', 'the rule stays');
});

test('a dormant place is not a missing record: the group is custom and says so, and Drop all changes nothing', () => {
    const recipe = recipeOf({ order: { mode: 'manual', anchors: [{ key: k('up'), after: k('ghost') }] } });
    const ord = ordOf(recipe);
    assert.deepEqual(ord.missing || [], []);
    const up = ord.all.find((g) => keyText(g.key) === keyText(k('up')));
    assert.ok(up.saved.includes('position'));
    assert.equal(O.dropEmptyGroups(recipe, ord), null);
    assert.equal(dropAll(recipe, ord).item.enabled, false);
});

// ============================================================================================ 4. counts and the limit

test('savedGroupCount counts saved groups by key: an entry and an anchor of one key once, an order-only key once, a keyless entry once', () => {
    const recipe = recipeOf({ groupOverrides: [{ name: 'up', key: k('up'), label: 'U' }, { name: 'old' , label: 'o' }],
        order: { mode: 'manual', anchors: [{ key: k('up'), after: null }, { key: k('neutral'), last: true }] } });
    assert.equal(O.savedGroupCount(recipe), 3);
    assert.equal(O.savedGroupCount(recipeOf({})), 0);
    assert.equal(B.freezeRoom(recipe), 2000 - 3);
});

test('savedCounts includes the missing records', () => {
    const two = withFactor(operatorState(), 'Batch');
    const ord = ordOf(two);
    assert.equal(B.savedCounts(ord).saved, 2);
});

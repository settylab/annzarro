/**
 * Choose levels on a plot (utils/plot-levels.js; design-091-cgene-levels, amendment 2026-12-10): the plot stores the groups it leaves out
 * (`cellAxis.unticked`), the Count Plot's kept-list rules run through `keptOf` / `untickedOf`, stale ids survive, and `plotOrd` makes the
 * unticked groups off beside the grouping's own.
 *
 * Run:  node --test annzarro/tests/js/plot-levels.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { keptOf, diffOf, change, swapTo, staleOf, forgetStale, levelState, effectiveOf, limitOf, checkOf, withLevelState, levelFields, plotOrd, levelInfo, groupId } from '../../../static/js/utils/plot-levels.js';
import { countLevelRows, countTick, untickEmpty } from '../../../static/js/panels/cell-count/levels.js';
import { normalizeCellGene } from '../../../static/js/panels/cell-gene/sections.js';
import { offIndexes } from '../../../static/js/utils/group-shown-codes.js';
import { drawnGroups } from '../../../static/js/utils/drawn-groups.js';

const g = (name, n = 10) => ({ key: [`c:${name}`], n });
const GROUPS = [g('a'), g('b'), g('c'), g('d', 0)];
const entry = (group, index, extra = {}) => ({ key: group.key, index, n: group.n, off: false, small: false, ...extra });
const ORD = (offs = []) => {
    const all = GROUPS.map((x, i) => entry(x, x.n ? i : -1, offs.includes(i) ? { off: true } : {}));
    return { groups: Int32Array.from([0, 1, 2]), rank: Int32Array.from([0, 1, 2, 0]), all, drawn: all.filter((x) => !x.off), off: new Set(), levels: [], status: {} };
};
const TICKABLE = ['c:a', 'c:b', 'c:c', 'c:d'];

test('a group id is the level id of a single-factor group and the key text of a longer one', () => {
    assert.equal(groupId(['c:T cell']), 'c:T cell');
    assert.equal(groupId(['@na']), '@na');
    assert.equal(groupId(['c:a', 'c:x']), '["c:a","c:x"]');
});

const isTicked = (state, id) => keptOf([id], state).length === 1;
const S = (o = {}) => ({ unticked: [], ticked: [], fixed: false, ...o });
const picture = (state, ids) => ids.map((id) => isTicked(state, id));

test('the state table (H1): a level in a set has that state in both modes; a level in neither follows the mode', () => {
    for (const fixed of [false, true]) {
        assert.equal(isTicked(S({ fixed, unticked: ['x'] }), 'x'), false);
        assert.equal(isTicked(S({ fixed, ticked: ['x'] }), 'x'), true);
    }
    assert.equal(isTicked(S({ fixed: false }), 'new'), true);
    assert.equal(isTicked(S({ fixed: true }), 'new'), false);
});

test('levelState: levels alone reads as ticked + fixed; unticked alone is the default; an id in both is unticked; fixed is only true', () => {
    assert.deepEqual(levelState({ levels: ['a', 'b'] }), S({ ticked: ['a', 'b'], fixed: true }));
    assert.deepEqual(levelState({ unticked: ['a'] }), S({ unticked: ['a'] }));
    assert.deepEqual(levelState({ unticked: ['a'], ticked: ['a', 'b'] }), S({ unticked: ['a'], ticked: ['b'] }));
    assert.deepEqual(levelState({ ticked: ['a'], levels: ['z'] }), S({ ticked: ['a'] }), 'ticked wins over a stray levels, and fixed is not implied');
    assert.deepEqual(levelState({ fixed: 'yes' }), S());
    assert.deepEqual(levelState(undefined), S());
});

test('effectiveOf: the wire carries one list, by mode; an inert set changes nothing', () => {
    assert.deepEqual(effectiveOf({}), {});
    assert.deepEqual(effectiveOf({ unticked: ['a'] }), { unticked: ['a'] });
    assert.deepEqual(effectiveOf({ unticked: ['a'], ticked: ['b'] }), { unticked: ['a'] }, 'default: ticked is inert');
    assert.deepEqual(effectiveOf({ unticked: ['a'], ticked: ['b'], fixed: true }), { levels: ['b'] }, 'fixed: unticked is inert');
    assert.deepEqual(effectiveOf({ fixed: true }), { levels: [] }, 'nothing ticked is sent, an empty list included');
    assert.deepEqual(effectiveOf({ levels: ['a'] }), { levels: ['a'] });
    assert.equal(JSON.stringify(effectiveOf({ unticked: ['a'] })), JSON.stringify(effectiveOf({ unticked: ['a'], ticked: ['q', 'r'] })), 'an inert edit is no new request');
});

test('keptOf and diffOf are inverse on the tickable ids, in the grouping order', () => {
    assert.deepEqual(keptOf(TICKABLE, S({ unticked: ['c:b'] })), ['c:a', 'c:c', 'c:d']);
    assert.deepEqual(keptOf(TICKABLE, S()), TICKABLE);
    assert.deepEqual(keptOf(TICKABLE, S({ fixed: true, ticked: ['c:c'] })), ['c:c']);
    assert.deepEqual(diffOf(S(), TICKABLE, ['c:a', 'c:c', 'c:d']), { on: [], off: ['c:b'] });
    assert.deepEqual(diffOf(S({ fixed: true }), TICKABLE, ['c:a']), { on: ['c:a'], off: [] });
});

test('H4: each action puts a level in one set only; Tick all / Tick none leave absent ids alone; the latest manual action wins', () => {
    let st = S({ unticked: ['c:b', 'c:gone'], ticked: ['c:old'] });
    st = change(st, TICKABLE, { on: ['c:b'] });
    assert.deepEqual(st, S({ unticked: ['c:gone'], ticked: ['c:b', 'c:old'] }));
    st = change(st, TICKABLE, { off: ['c:b', 'c:a'] });
    assert.deepEqual(st, S({ unticked: ['c:a', 'c:b', 'c:gone'], ticked: ['c:old'] }));
    st = change(st, TICKABLE, { on: TICKABLE });
    assert.deepEqual(st, S({ unticked: ['c:gone'], ticked: [...TICKABLE, 'c:old'] }), 'Tick all: the absent ones keep their state');
    st = change(st, TICKABLE, { off: TICKABLE });
    assert.deepEqual(st, S({ unticked: [...TICKABLE, 'c:gone'], ticked: ['c:old'] }), 'Tick none');
    for (const s2 of [st, change(st, TICKABLE, { on: ['c:c'] })]) assert.equal(new Set([...s2.ticked, ...s2.unticked]).size, s2.ticked.length + s2.unticked.length, 'never in both');
});

test('the operator\'s example (H5) step by step: untick A and B, swap, tick B, swap back, a new level F, swap again', () => {
    const present = ['A', 'B', 'C', 'D', 'E'];
    let st = S();
    st = change(st, present, { off: ['A', 'B'] });
    assert.deepEqual(st, S({ unticked: ['A', 'B'] }));
    assert.deepEqual(picture(st, present), [false, false, true, true, true]);
    st = swapTo(st, present, true);
    assert.deepEqual(st, S({ fixed: true, unticked: ['A', 'B'], ticked: ['C', 'D', 'E'] }), 'the present levels in neither set are recorded as ticked');
    assert.deepEqual(picture(st, present), [false, false, true, true, true], 'the picture did not change');
    st = change(st, present, { on: ['B'] });
    assert.deepEqual(st, S({ fixed: true, unticked: ['A'], ticked: ['B', 'C', 'D', 'E'] }));
    const before = picture(st, present);
    st = swapTo(st, present, false);
    assert.deepEqual(st, S({ fixed: false, unticked: ['A'], ticked: ['B', 'C', 'D', 'E'] }), 'nothing is in neither set, so nothing is recorded');
    assert.deepEqual(picture(st, present), before);
    assert.equal(isTicked(st, 'F'), true, 'a new level F is ticked in the default mode');
    const withF = [...present, 'F'];
    st = swapTo(st, withF, true);
    assert.deepEqual(st.ticked, ['B', 'C', 'D', 'E', 'F'], 'F enters ticked at the swap');
    assert.deepEqual(picture(st, withF), [false, true, true, true, true, true]);
});

test('a swap keeps every present level\'s state, in both directions, for a full, partial and empty tick state; two swaps are stable', () => {
    const present = ['a', 'b', 'c', 'd'];
    for (const start of [S(), S({ unticked: ['b'] }), S({ unticked: present }), S({ fixed: true }), S({ fixed: true, ticked: ['a', 'c'] }), S({ fixed: true, ticked: present })]) {
        const flipped = swapTo(start, present, !start.fixed);
        assert.deepEqual(picture(flipped, present), picture(start, present), JSON.stringify(start));
        assert.equal(flipped.fixed, !start.fixed);
        assert.deepEqual(picture(swapTo(flipped, present, start.fixed), present), picture(start, present), 'a round trip draws the same');
        assert.equal(swapTo(flipped, present, flipped.fixed), flipped, 'the same mode is no change');
        assert.deepEqual(swapTo(swapTo(flipped, present, start.fixed), present, flipped.fixed), flipped, 'the second pair of swaps records nothing new');
    }
});

test('absent levels keep their remembered state in both modes through a swap; a level never seen follows the mode', () => {
    const present = ['a', 'b'];
    const st = S({ unticked: ['gone-u'], ticked: ['gone-t'] });
    for (const to of [true, false]) {
        const s2 = swapTo(st, present, to);
        assert.equal(isTicked(s2, 'gone-u'), false);
        assert.equal(isTicked(s2, 'gone-t'), true);
    }
    assert.equal(isTicked(swapTo(st, present, true), 'never'), false);
    assert.equal(isTicked(st, 'never'), true);
});

test('Forget removes a stale level from whichever set holds it, and it then follows the mode; the eye-off ids are not stale', () => {
    const st = S({ fixed: true, unticked: ['c:b', 'c:gone', 'c:eye'], ticked: ['c:a', 'c:old'] });
    const tickable = ['c:a', 'c:b', 'c:c'];
    assert.deepEqual(staleOf(st, tickable, ['c:eye']), [{ id: 'c:old', ticked: true }, { id: 'c:gone', ticked: false }]);
    const gone = forgetStale(st, tickable, ['c:eye']);
    assert.deepEqual(gone, S({ fixed: true, unticked: ['c:b', 'c:eye'], ticked: ['c:a'] }));
    assert.equal(isTicked(gone, 'c:old'), false, 'a fixed list: never seen means unticked');
    assert.deepEqual(staleOf(gone, tickable, ['c:eye']), []);
    assert.deepEqual(staleOf(S({ unticked: ['c:eye'] }), tickable, ['c:eye']), []);
});

test('through the Count Plot rules: a tick, an untick and Untick empty write the changed levels only; the rules see the kept list', () => {
    const info = levelInfo(GROUPS, ORD(), 'Types');
    const tickable = info.order;
    let st = S();
    const tick = (id, on) => {
        const kept = countTick({ levels: keptOf(tickable, st) }, info, id, on).levels;
        st = change(st, tickable, diffOf(st, tickable, kept === undefined ? tickable : kept));
    };
    tick('c:b', false);
    assert.deepEqual(st, S({ unticked: ['c:b'] }));
    tick('c:a', false);
    assert.deepEqual(st, S({ unticked: ['c:a', 'c:b'] }));
    tick('c:a', true);
    assert.deepEqual(st, S({ unticked: ['c:b'], ticked: ['c:a'] }), 'ticking again is remembered, not forgotten');
    const kept = untickEmpty({ levels: keptOf(tickable, S()) }, info).levels;
    assert.deepEqual(diffOf(S(), tickable, kept), { on: [], off: ['c:d'] });
    const rows = countLevelRows({ levels: keptOf(info.order, S({ unticked: ['c:d'] })) }, info, new Map());
    assert.equal(rows.find((r) => r.id === 'c:d').ticked, false);
    assert.deepEqual(keptOf([...tickable, 'c:new'], st), ['c:a', 'c:c', 'c:d', 'c:new'], 'a group the grouping gains later follows the mode');
    assert.deepEqual(keptOf([...tickable, 'c:new'], S({ ...st, fixed: true })), ['c:a'], 'fixed: only the remembered ticks');
});

const U = (...ids) => ({ unticked: ids });

test('plotOrd: the unticked groups are off beside the grouping\'s own; nothing stored is the same object; unknown ids do nothing', () => {
    const ord = ORD([2]);
    assert.equal(plotOrd(ord, GROUPS, undefined), ord);
    assert.equal(plotOrd(ord, GROUPS, {}), ord);
    assert.equal(plotOrd(ord, GROUPS, { ticked: ['c:a'] }), ord, 'a ticked set alone in the default mode changes nothing');
    assert.equal(plotOrd(null, GROUPS, undefined), null);
    const out = plotOrd(ord, GROUPS, U('c:b', 'c:nobody'));
    assert.deepEqual(offIndexes(out).sort(), [1, 2], 'the grouping\'s own off group (c) and this plot\'s b');
    assert.deepEqual(offIndexes(ord), [2], 'the grouping\'s order is not touched');
    assert.equal(plotOrd(ord, GROUPS, U('c:b', 'c:nobody')), out, 'the same object for the same choice: a consumer redraws only when it changes');
    assert.equal(plotOrd(ord, GROUPS, { ...U('c:b', 'c:nobody'), ticked: ['c:a'] }), out, 'an inert set is not a change');
    assert.notEqual(plotOrd(ord, GROUPS, U('c:a')), out);
    assert.deepEqual(out.status, ord.status, 'the grouping\'s own counts stay its own');
    const map = drawnGroups(out, GROUPS);
    assert.deepEqual(Array.from(map.index), [0, 3]);
});

test('plotOrd in a fixed list: only the ticked groups are drawn, none ticked draws none, a group in neither is off', () => {
    const out = plotOrd(ORD(), GROUPS, { fixed: true, ticked: ['c:a', 'c:c'] });
    assert.deepEqual(offIndexes(out).sort(), [1], 'the empty group d has no cells and no index');
    assert.deepEqual(offIndexes(plotOrd(ORD(), GROUPS, { fixed: true })).sort(), [0, 1, 2]);
    assert.deepEqual(offIndexes(plotOrd(ORD(), GROUPS, { levels: ['c:b'] })).sort(), [0, 2], 'an older link\'s levels reads as a fixed list');
    assert.deepEqual(offIndexes(plotOrd(ORD(), GROUPS, { fixed: true, ticked: ['c:a'], unticked: ['c:a'] })).sort(), [0, 1, 2], 'in both sets: unticked');
});

test('plotOrd for an obs column (no order): the plain order of the reply, with the unticked groups off', () => {
    const out = plotOrd(null, GROUPS, U('c:c'));
    assert.deepEqual(offIndexes(out), [2]);
    assert.deepEqual(Array.from(drawnGroups(out, GROUPS).index), [0, 1, 3]);
});

test('levelInfo: a grouping lists its order with the empty groups and the off ones apart; a column lists its categories', () => {
    const info = levelInfo(GROUPS, ORD([1]), 'Types');
    assert.deepEqual(info.order, TICKABLE);
    assert.deepEqual(info.off, ['c:b']);
    assert.equal(info.offIn, 'Types');
    const column = levelInfo(GROUPS, null);
    assert.equal(column.order, undefined);
    assert.deepEqual(column.categories, TICKABLE);
});

test('the normaliser: lists of ids are kept without duplicates, empty ones are absent, anything else is dropped with its line', () => {
    const axis = { type: 'obs', key: 'cell_type' };
    const norm = (extra) => normalizeCellGene({ cellAxis: { ...axis, ...extra } });
    const ok = norm({ unticked: ['c:b', 'c:b'], ticked: ['c:a'], fixed: true });
    assert.deepEqual(ok.config.cellAxis, { ...axis, unticked: ['c:b'], ticked: ['c:a'], fixed: true });
    assert.deepEqual(ok.problems, []);
    assert.deepEqual(norm({ unticked: ['c:a'], ticked: ['c:a', 'c:b'] }).config.cellAxis, { ...axis, unticked: ['c:a'], ticked: ['c:b'] }, 'an id in both stays unticked');
    assert.deepEqual(norm({ unticked: ['c:a'], ticked: ['c:a'] }).config.cellAxis, { ...axis, unticked: ['c:a'] });
    assert.deepEqual(norm({ fixed: false, unticked: [] }).config.cellAxis, axis, 'nothing to say, nothing stored');
    assert.deepEqual(norm({ fixed: 'yes' }).config.cellAxis, axis, 'fixed is only true');
    assert.deepEqual(norm({ ticked: ['c:a', 3] }).problems, ['cellAxis.ticked: not a list of level ids, left out']);
    const bad = norm({ unticked: 'c:b' });
    assert.deepEqual(bad.config.cellAxis, axis);
    assert.deepEqual(bad.problems, ['cellAxis.unticked: not a list of level ids, left out']);
    assert.deepEqual(normalizeCellGene({ cellAxis: axis }).config.cellAxis, axis, 'an older link is unchanged');
    // an older link's levels is read as a fixed list and not rewritten on open
    const old = norm({ levels: ['c:a'] });
    assert.deepEqual(old.config.cellAxis, { ...axis, levels: ['c:a'] });
    assert.deepEqual(levelState(old.config.cellAxis), { unticked: [], ticked: ['c:a'], fixed: true });
    assert.deepEqual(norm({ levels: ['c:a'], ticked: ['c:b'] }).config.cellAxis, { ...axis, ticked: ['c:b'] }, 'ticked wins over a stray levels');
    // the first change replaces levels by the three keys
    const changed = withLevelState(old.config.cellAxis, swapTo(change(levelState(old.config.cellAxis), ['c:a', 'c:b'], { on: ['c:b'] }), ['c:a', 'c:b'], false));
    assert.deepEqual(changed, { ...axis, ticked: ['c:a', 'c:b'] });
    assert.deepEqual(levelFields(changed), { ticked: ['c:a', 'c:b'] });
    // a round trip
    assert.deepEqual(normalizeCellGene(ok.config).config, ok.config);
});

test('levelsNote: what the unticked groups come to, beside the groups the grouping turned off; none when nothing is left to draw', async () => {
    const { levelsNote } = await import('../../../static/js/utils/plot-levels.js');
    assert.equal(levelsNote(ORD()), null);
    assert.equal(levelsNote(plotOrd(ORD(), GROUPS, U('c:nobody'))), null);
    const some = levelsNote(plotOrd(ORD([2]), GROUPS, U('c:b')));
    assert.deepEqual(some, { total: 2, drawn: 1, left: 1, cells: 10, none: false }, 'c is off in the grouping: not counted; the empty group d has no cells');
    const all = levelsNote(plotOrd(ORD(), GROUPS, U('c:a', 'c:b', 'c:c')));
    assert.deepEqual([all.drawn, all.left, all.cells, all.none], [0, 3, 30, true]);
});

// ---- Amendment 3d: over the level limit
const OVER = limitOf(5212, 500);
const LOW = limitOf(46, 8);

test('limitOf: over only when both numbers are known and the count is above the cap', () => {
    assert.deepEqual(limitOf(5212, 500), { over: true, count: 5212, cap: 500 });
    assert.equal(limitOf(500, 500).over, false);
    assert.equal(limitOf(null, 500).over, false, 'an unknown count is under the limit until the server says otherwise');
    assert.equal(limitOf(46, undefined).over, false);
});

test('over the limit only ticked applies; effectiveOf sends levels with the present ticked ids; unticked and fixed are inert', () => {
    const axis = { unticked: ['a', 'b'], ticked: ['c:x', 'gone'], fixed: false };
    const st = levelState(axis);
    assert.deepEqual(keptOf(['c:x', 'c:y', 'a'], st, OVER), ['c:x'], 'a level in neither set is not ticked over the limit, in any mode');
    assert.deepEqual(keptOf(['c:x', 'c:y', 'a'], { ...st, fixed: true }, OVER), ['c:x']);
    assert.deepEqual(effectiveOf(axis, OVER, ['c:x', 'c:y']), { levels: ['c:x'] });
    assert.deepEqual(effectiveOf(axis, OVER), { levels: ['c:x', 'gone'] }, 'without the present ids the whole set');
    assert.deepEqual(effectiveOf(axis), { unticked: ['a', 'b'] }, 'under the limit the stored mode returns');
});

test('inactive: over the limit with none of the present levels ticked, or more ticked than the cap; never under the limit', () => {
    const present = ['c:x', 'c:y', 'c:z'];
    assert.equal(checkOf(S({ ticked: ['gone'] }), OVER, present).inactive, true, 'a ticked id the data lacks does not count');
    assert.equal(checkOf(S(), OVER, present).inactive, true);
    const some = checkOf(S({ ticked: ['c:x'] }), OVER, present);
    assert.deepEqual([some.inactive, some.tooMany, some.ticked, some.reached], [false, false, 1, false]);
    const many = checkOf(S({ ticked: present }), limitOf(46, 2), present);
    assert.deepEqual([many.inactive, many.tooMany, many.reached], [true, true, true]);
    assert.equal(checkOf(S({ ticked: present }), limitOf(46, 3), present).reached, true, 'at the cap no more can be ticked');
    assert.equal(checkOf(S(), limitOf(10, 500), present).inactive, false);
});

test('no action over the limit writes fixed or fills unticked; a tick stops at the cap; Tick none takes ids out and writes none', () => {
    const tickable = Array.from({ length: 20 }, (_, i) => `c:${i}`);
    let st = S({ unticked: ['c:keep'] });
    st = change(st, tickable, { on: ['c:1', 'c:2'] }, LOW);
    assert.deepEqual(st, S({ unticked: ['c:keep'], ticked: ['c:1', 'c:2'] }));
    assert.equal(st.fixed, false, 'a tick over the limit does not set fixed (I1)');
    const full = change(st, tickable, { on: tickable.slice(3, 15) }, LOW);
    assert.equal(full.ticked.length, 8, 'at most the cap');
    assert.deepEqual(full.unticked, ['c:keep']);
    const none = change(full, tickable, { off: tickable }, LOW);
    assert.deepEqual(none, S({ unticked: ['c:keep'] }), 'Tick none: nothing ticked, no thousands of unticked ids written');
    assert.deepEqual(change(S(), tickable, { off: tickable }), S({ unticked: tickable }), 'under the limit Tick none records them (H4)');
});

test('a swap over the limit is refused and records nothing; the same state under the limit swaps as before', () => {
    const st = S({ unticked: ['c:a'] });
    assert.equal(swapTo(st, ['c:a', 'c:b'], true, OVER), st);
    assert.deepEqual(swapTo(st, ['c:a', 'c:b'], true).ticked, ['c:b']);
});

test('crossing the limit in each direction leaves the three keys byte for byte; under again the stored mode applies with both sets', () => {
    const axis = { unticked: ['c:a'], ticked: ['c:b'], fixed: true };
    const before = JSON.stringify(axis);
    const tickable = ['c:a', 'c:b', 'c:c'];
    assert.deepEqual(keptOf(tickable, levelState(axis), OVER), ['c:b']);
    assert.equal(JSON.stringify(axis), before, 'reading over the limit writes nothing');
    assert.deepEqual(keptOf(tickable, levelState(axis)), ['c:b'], 'under again: fixed list, c is never seen so unticked');
    const def = { unticked: ['c:a'], ticked: ['c:b'] };
    assert.deepEqual(keptOf(tickable, levelState(def), OVER), ['c:b']);
    assert.deepEqual(keptOf(tickable, levelState(def)), ['c:b', 'c:c'], 'default again: c, never chosen over the limit, is ticked (I4)');
});

test('plotOrd over the limit draws only the ticked groups', () => {
    const out = plotOrd(ORD(), GROUPS, { unticked: ['c:a'], ticked: ['c:b'] }, OVER);
    assert.deepEqual(offIndexes(out).sort(), [0, 2]);
    assert.notEqual(plotOrd(ORD(), GROUPS, { unticked: ['c:a'], ticked: ['c:b'] }), out);
});

test('Forget one absent level, or all: it leaves whichever set holds it', () => {
    const st = S({ ticked: ['c:a', 'c:old'], unticked: ['c:gone'] });
    assert.deepEqual(forgetStale(st, ['c:a'], [], ['c:old']), S({ ticked: ['c:a'], unticked: ['c:gone'] }));
    assert.deepEqual(forgetStale(st, ['c:a']), S({ ticked: ['c:a'] }));
});

test('Edit names and order…: the column axis choice becomes the new factor\'s own, and the unticked groups are left out, not made "other"', async () => {
    const { groupingOfAxis } = await import('../../../static/js/panels/cell-gene/axis-grouping.js');
    const { normalizeGrouping } = await import('../../../static/js/utils/cell-grouping.js');
    const axis = { type: 'obs', key: 'cell_type', unticked: ['c:B cell'], ticked: ['c:T cell'], fixed: true };
    const recipe = groupingOfAxis(axis);
    assert.deepEqual(normalizeGrouping(recipe).problems, []);
    const p = recipe.partitionings[0];
    assert.deepEqual([p.unticked, p.ticked, p.fixed, p.rest], [['c:B cell'], ['c:T cell'], true, 'exclude']);
    assert.equal(recipe.title, 'cell_type');
    // every level ticked: the bare column, as before
    const plain = groupingOfAxis({ type: 'obs', key: 'cell_type' }).partitionings[0];
    assert.deepEqual(plain, normalizeGrouping({ partitionings: [{ source: { type: 'obs', key: 'cell_type' } }] }).recipe.partitionings[0]);
    assert.equal(groupingOfAxis({ type: 'obs', key: 'cell_type', unticked: ['c:x'] }).partitionings[0].rest, 'exclude');
});

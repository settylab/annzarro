/**
 * Choose levels on a plot (utils/plot-levels.js; design-091-cgene-levels, amendment 2026-12-10): the plot stores the groups it leaves out
 * (`cellAxis.unticked`), the Count Plot's kept-list rules run through `keptOf` / `untickedOf`, stale ids survive, and `plotOrd` makes the
 * unticked groups off beside the grouping's own.
 *
 * Run:  node --test annzarro/tests/js/plot-levels.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { keptOf, untickedOf, staleIds, forget, plotOrd, levelInfo, groupId, cleanUnticked } from '../../../static/js/utils/plot-levels.js';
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

test('keptOf and untickedOf are inverse on the tickable ids, in the grouping order, and an empty result is absent', () => {
    assert.deepEqual(keptOf(TICKABLE, ['c:b']), ['c:a', 'c:c', 'c:d']);
    assert.deepEqual(keptOf(TICKABLE, undefined), TICKABLE);
    assert.deepEqual(untickedOf(TICKABLE, ['c:a', 'c:c', 'c:d'], undefined), ['c:b']);
    assert.equal(untickedOf(TICKABLE, TICKABLE, undefined), undefined);
    for (const un of [[], ['c:d'], ['c:c', 'c:a'], TICKABLE]) assert.deepEqual(untickedOf(TICKABLE, keptOf(TICKABLE, un), undefined) || [], TICKABLE.filter((id) => un.includes(id)));
});

test('through the Count Plot rules: unticking a group writes it, ticking it again writes nothing, a new group is drawn', () => {
    const info = levelInfo(GROUPS, ORD(), 'Types');
    const tickable = info.order.filter((id) => id !== 'c:d' || true);
    let stored;
    const tick = (id, on) => {
        const kept = countTick({ levels: keptOf(tickable, stored) }, info, id, on).levels;
        stored = untickedOf(tickable, kept === undefined ? tickable : kept, stored);
    };
    tick('c:b', false);
    assert.deepEqual(stored, ['c:b']);
    tick('c:a', false);
    assert.deepEqual(stored, ['c:a', 'c:b']);
    tick('c:a', true); tick('c:b', true);
    assert.equal(stored, undefined);
    // a group the grouping gains later is in no list, so it is ticked
    tick('c:b', false);
    const later = [...tickable, 'c:new'];
    assert.deepEqual(keptOf(later, stored), ['c:a', 'c:c', 'c:d', 'c:new']);
});

test('stale ids (a group merged away, gone, or off with the eye) survive a tick, Tick all and Untick empty; Forget them removes exactly the stale ones', () => {
    const stored = ['c:b', 'c:gone', 'c:eye'];
    const tickable = ['c:a', 'c:b', 'c:c'];
    const off = ['c:eye'];
    assert.deepEqual(staleIds(stored, tickable, off), ['c:gone']);
    assert.deepEqual(untickedOf(tickable, keptOf(tickable, stored), stored), ['c:b', 'c:gone', 'c:eye'], 'a tick that changes nothing keeps all three');
    assert.deepEqual(untickedOf(tickable, tickable, stored), ['c:gone', 'c:eye'], 'Tick all leaves the stale ids');
    assert.deepEqual(forget(stored, tickable, off), ['c:b', 'c:eye']);
    assert.equal(forget(['c:gone'], tickable, off), undefined);
    const info = levelInfo(GROUPS, ORD(), '');
    const rows = countLevelRows({ levels: keptOf(info.order, ['c:d']) }, info, new Map());
    const kept = untickEmpty({ levels: keptOf(info.order, undefined) }, info).levels;
    assert.deepEqual(untickedOf(info.order, kept, ['c:gone']), ['c:d', 'c:gone']);
    assert.equal(rows.find((r) => r.id === 'c:d').ticked, false);
});

test('plotOrd: the unticked groups are off beside the grouping\'s own; nothing unticked is the same object; unknown ids do nothing', () => {
    const ord = ORD([2]);
    assert.equal(plotOrd(ord, GROUPS, undefined), ord);
    assert.equal(plotOrd(ord, GROUPS, []), ord);
    assert.equal(plotOrd(null, GROUPS, undefined), null);
    const out = plotOrd(ord, GROUPS, ['c:b', 'c:nobody']);
    assert.deepEqual(offIndexes(out).sort(), [1, 2], 'the grouping\'s own off group (c) and this plot\'s b');
    assert.deepEqual(offIndexes(ord), [2], 'the grouping\'s order is not touched');
    assert.equal(plotOrd(ord, GROUPS, ['c:b', 'c:nobody']), out, 'the same object for the same list: a consumer redraws only when it changes');
    assert.notEqual(plotOrd(ord, GROUPS, ['c:a']), out);
    assert.deepEqual(out.status, ord.status, 'the grouping\'s own counts stay its own');
    const map = drawnGroups(out, GROUPS);
    assert.deepEqual(Array.from(map.index), [0, 3]);
});

test('plotOrd for an obs column (no order): the plain order of the reply, with the unticked groups off', () => {
    const out = plotOrd(null, GROUPS, ['c:c']);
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

test('cleanUnticked and the normaliser: a list of ids is kept without duplicates, an empty one is absent, anything else is dropped with its line, a stored levels is not read', () => {
    assert.deepEqual(cleanUnticked(['a', 'a', 'b']), { list: ['a', 'b'], problem: false });
    assert.deepEqual(cleanUnticked([]), { list: undefined, problem: false });
    assert.deepEqual(cleanUnticked('a'), { list: undefined, problem: true });
    assert.deepEqual(cleanUnticked(['a', 3]), { list: undefined, problem: true });
    const axis = { type: 'obs', key: 'cell_type' };
    const ok = normalizeCellGene({ cellAxis: { ...axis, unticked: ['c:b', 'c:b'], levels: ['c:a'] } });
    assert.deepEqual(ok.config.cellAxis, { ...axis, unticked: ['c:b'] });
    assert.deepEqual(ok.problems, []);
    const bad = normalizeCellGene({ cellAxis: { ...axis, unticked: 'c:b' } });
    assert.deepEqual(bad.config.cellAxis, axis);
    assert.deepEqual(bad.problems, ['cellAxis.unticked: not a list of level ids, left out']);
    assert.deepEqual(normalizeCellGene({ cellAxis: { ...axis, unticked: [] } }).config.cellAxis, axis);
    assert.deepEqual(normalizeCellGene({ cellAxis: axis }).config.cellAxis, axis, 'an older link is unchanged');
    // a round trip
    assert.deepEqual(normalizeCellGene(ok.config).config, ok.config);
});

test('levelsNote: what the unticked groups come to, beside the groups the grouping turned off; none when nothing is left to draw', async () => {
    const { levelsNote } = await import('../../../static/js/utils/plot-levels.js');
    assert.equal(levelsNote(ORD()), null);
    assert.equal(levelsNote(plotOrd(ORD(), GROUPS, ['c:nobody'])), null);
    const some = levelsNote(plotOrd(ORD([2]), GROUPS, ['c:b']));
    assert.deepEqual(some, { total: 2, drawn: 1, left: 1, cells: 10, none: false }, 'c is off in the grouping: not counted; the empty group d has no cells');
    const all = levelsNote(plotOrd(ORD(), GROUPS, ['c:a', 'c:b', 'c:c']));
    assert.deepEqual([all.drawn, all.left, all.cells, all.none], [0, 3, 30, true]);
});

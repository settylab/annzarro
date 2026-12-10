/**
 * The Cell-Gene Plot's Groups row over the level limit (static/js/utils/over-levels.js; design-091-cgene-levels, Amendment 3d).
 *
 * Run:  node --test annzarro/tests/js/over-levels.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { overState, createOverLevels, learnRefusal } from '../../../static/js/utils/over-levels.js';
import { axisRecipe } from '../../../static/js/panels/cell-gene/controls.js';
import { limit } from '../../../static/js/utils/limits.js';

const AXIS = { type: 'obs', key: 'sample' };
const CAP = limit('groups');

test('overState: over only after the server said so; the declared count of the structure never makes a column over', () => {
    const o = createOverLevels({ DataManager: { loadObs: async () => ({}) }, onChange: () => {} });
    assert.equal(overState(AXIS, o).lim.over, false, 'nothing learned: under the limit, whatever the structure declares');
    o.learn('sample', CAP + 1, CAP);
    assert.equal(overState(AXIS, o).lim.over, true);
    assert.equal(overState({ type: 'cell-group', key: 'g' }, o).lim.over, false, 'a grouping refuses itself');
    assert.equal(overState(null, o).lim.over, false);
});

test('overState: inactive with nothing ticked, active with a ticked present level (the column is asked for those levels only); under the limit nothing is asked', () => {
    const over = { peek: () => null, learned: () => ({ count: CAP + 5, cap: CAP }), of: () => ({ state: 'ready', ids: ['c:a', 'c:b', 'c:c'], names: ['a', 'b', 'c'] }) };
        const none = overState(AXIS, over, true);
    assert.equal(none.check.inactive, true);
    assert.deepEqual(none.levels, []);
    const some = overState({ ...AXIS, ticked: ['c:b', 'gone'], unticked: ['c:a'], fixed: false }, over, true);
    assert.equal(some.check.inactive, false);
    assert.deepEqual(some.levels, ['c:b'], 'the present ticked ids; unticked and fixed are inert');
    const under = overState({ ...AXIS, unticked: ['c:a'] }, { ...over, learned: () => null }, true);
    assert.deepEqual([under.lim.over, under.check.inactive, under.levels], [false, false, null]);
});

test('createOverLevels reads the names once, with rows: [0], and says when it is done', async () => {
    const calls = [];
    let changed = 0;
    const o = createOverLevels({ DataManager: { loadObs: async (q) => { calls.push(q); return { categories: { sample: ['x', 'y'] } }; } }, onChange: () => { changed++; } });
    assert.equal(o.peek('sample'), null);
    assert.equal(o.of('sample').state, 'loading');
    await new Promise((r) => setTimeout(r, 0));
    assert.deepEqual(o.of('sample'), { state: 'ready', ids: ['c:x', 'c:y'], names: ['x', 'y'] });
    assert.equal(createOverLevels({ DataManager: { loadObs: async () => ({ categories: { s: Array.from({ length: 12000 }, (_, i) => `n${i}`) } }) }, onChange: () => {} }).of('s').state, 'loading');
    assert.deepEqual(calls, [{ columns: ['sample'], rows: [0], categories: 'all' }]);
    assert.equal(changed, 1);
    o.clear();
    assert.equal(o.peek('sample'), null);
    const bad = createOverLevels({ DataManager: { loadObs: async () => { throw new Error('x'); } }, onChange: () => {} });
    bad.of('s');
    await new Promise((r) => setTimeout(r, 0));
    assert.equal(bad.of('s').state, 'failed');
});

test('axisRecipe: the same recipe for the same column and levels; levels make another, with the kept list on the factor', () => {
    assert.equal(axisRecipe(AXIS), axisRecipe(AXIS));
    assert.equal(axisRecipe(AXIS, ['c:a']), axisRecipe(AXIS, ['c:a']));
    assert.notEqual(axisRecipe(AXIS, ['c:a']), axisRecipe(AXIS));
    assert.deepEqual(axisRecipe(AXIS, ['c:a']).partitionings[0].levels, ['c:a']);
    assert.equal(axisRecipe(AXIS, ['c:a']).partitionings[0].rest, 'exclude', 'no group of the rest: the cap holds for the ticked levels');
    assert.equal(axisRecipe(AXIS).partitionings[0].levels, undefined);
});

test('a too_many_levels refusal is learned, and the row is over the limit from then on (I2); a declared count above the cap with cells below it draws normally', () => {
    const o = createOverLevels({ DataManager: { loadObs: async () => ({}) }, onChange: () => {} });
    assert.equal(overState(AXIS, o).lim.over, false, 'declared 2,001 levels, 1,200 with cells: the server does not refuse, so the page never says over');
    const store = { snapshot: () => ({ header: { refused: { reason: 'too_many_levels', count: 5212, limit: 500 } } }) };
    assert.equal(learnRefusal(o, AXIS, { state: 'refused', key: 'k' }, store), true);
    assert.equal(learnRefusal(o, AXIS, { state: 'refused', key: 'k' }, store), false, 'the same news is not news twice');
    const s = overState(AXIS, o);
    assert.deepEqual([s.lim.over, s.lim.count, s.lim.cap, s.check.inactive], [true, 5212, 500, true]);
    assert.equal(learnRefusal(o, AXIS, { state: 'ready' }, store), false);
    assert.equal(learnRefusal(o, { type: 'cell-group', key: 'g' }, { state: 'refused' }, store), false);
    assert.equal(learnRefusal(o, AXIS, { state: 'refused', key: 'k' }, { snapshot: () => ({ header: { refused: { reason: 'too_many_groups', count: 9, limit: 2 } } }) }), false, 'another reason is the generic refusal');
    o.clear();
    assert.equal(overState(AXIS, o).lim.over, false, 'forgotten with the dataset');
});

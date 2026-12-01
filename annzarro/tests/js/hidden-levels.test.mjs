/**
 * The stored list of the levels a Cell Plot leaves out (utils/hidden-levels.js, 0.8.2 T3).
 *
 * Run:  node --test annzarro/tests/js/hidden-levels.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { hiddenOf, toggledLevel, isolatedLevel, setLevels } = await import('../../../static/js/utils/hidden-levels.js');

const ENTRIES = ['a', 'b', 'c'];

test('a setting without the list hides nothing; a list that is not strings is read as far as it is', () => {
    assert.deepEqual(hiddenOf(undefined), []);
    assert.deepEqual(hiddenOf({}), []);
    assert.deepEqual(hiddenOf({ hiddenLevels: 'a' }), []);
    assert.deepEqual(hiddenOf({ hiddenLevels: ['a', 3, 'b'] }), ['a', 'b']);
});

test('toggle hides a shown level and shows a hidden one', () => {
    assert.deepEqual(toggledLevel([], 'b'), ['b']);
    assert.deepEqual(toggledLevel(['b', 'c'], 'b'), ['c']);
});

test('a double click shows only that entry, or all again when it is the only one shown', () => {
    assert.deepEqual(isolatedLevel([], ENTRIES, 'b').sort(), ['a', 'c']);
    assert.deepEqual(isolatedLevel(['a', 'c'], ENTRIES, 'b'), [], 'alone: show all');
    assert.deepEqual(isolatedLevel(['a', 'c'], ENTRIES, 'a').sort(), ['b', 'c'], 'another entry: only that one');
    assert.deepEqual(isolatedLevel(['gone', 'a'], ENTRIES, 'b').sort(), ['a', 'c', 'gone'], 'an id that is no entry now stays');
});

test('ticking and unticking many at once keeps an id that is no entry', () => {
    assert.deepEqual(setLevels(['a', 'b'], ['a'], true), ['b']);
    assert.deepEqual(setLevels(['a'], ['a', 'c'], false), ['a', 'c']);
});

const { hideMaskOf, withHiddenLevels } = await import('../../../static/js/utils/hidden-levels.js');

test('an axis series: the cells of unticked levels are masked, a grouping by its ids and a column by its names', () => {
    const grouping = { type: 'categorical', values: ['A', 'B', null, 'A', 'C'], categories: ['A', 'B', 'C'], ids: ['ka', 'kb', 'kc'] };
    assert.deepEqual(Array.from(hideMaskOf(grouping, ['kb', 'kc'])), [0, 1, 0, 0, 1]);
    const column = { type: 'categorical', values: ['A', 'B', 'A'], categories: ['A', 'B'] };
    assert.deepEqual(Array.from(hideMaskOf(column, ['A'])), [1, 0, 1]);
    assert.equal(hideMaskOf(column, []), null);
    assert.equal(hideMaskOf(column, ['gone']), null, 'an id that is no entry hides nothing');
    assert.equal(hideMaskOf({ type: 'numerical', values: [1] }, ['A']), null);
});

test('withHiddenLevels keeps the unticked levels in a mask of their own, apart from the off groups, and leaves the series as it was', () => {
    const series = { type: 'categorical', values: ['A', 'B', 'C'], categories: ['A', 'B', 'C'], hide: Uint8Array.from([0, 0, 1]) };
    const next = withHiddenLevels(series, { hiddenLevels: ['A', 'gone'], label: 'Cell types' });
    assert.deepEqual(Array.from(next.hideLevels), [1, 0, 0]);
    assert.deepEqual(Array.from(next.hide), [0, 0, 1], 'the off groups are not mixed in');
    assert.deepEqual(next.hideLevelsInfo, { levels: 1, title: 'Cell types' });
    assert.equal(series.hideLevels, undefined);
    assert.equal(withHiddenLevels(series, {}), series);
});

const { classifyFilterStats } = await import('../../../static/js/utils/coverage.js');

test('the cells of unticked levels are a reason of their own in the plot coverage, apart from the groups that are off', () => {
    const stats = { total: 1200, filtered: 250, xNaN: 0, yNaN: 0, zNaN: 0, offHidden: 0, levelsHidden: 250,
        levelsInfo: { axis: 'x', levels: 2, title: 'Cell types' }, exclusive: { coords: 0, table: 0, nan: 0, outliers: 0, off: 0, levels: 250 } };
    const cov = classifyFilterStats(stats, 'cells');
    assert.equal(cov.shown, 950);
    const gap = cov.gaps.find((g) => g.kind === 'levels');
    assert.ok(gap, JSON.stringify(cov.gaps));
    assert.equal(gap.count, 250);
    assert.equal(gap.detail, "cells of unticked levels of the x axis ('Cell types') are not drawn");
    assert.equal(cov.gaps.some((g) => g.kind === 'off'), false);
});

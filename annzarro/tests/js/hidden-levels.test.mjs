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

test('withHiddenLevels adds to the series own mask (an off group) and leaves the loaded series as it was', () => {
    const series = { type: 'categorical', values: ['A', 'B', 'C'], categories: ['A', 'B', 'C'], hide: Uint8Array.from([0, 0, 1]) };
    const next = withHiddenLevels(series, { hiddenLevels: ['A'] });
    assert.deepEqual(Array.from(next.hide), [1, 0, 1]);
    assert.deepEqual(Array.from(series.hide), [0, 0, 1]);
    assert.equal(withHiddenLevels(series, {}), series);
});

/**
 * The stored list of the levels a Cell Plot leaves out (utils/hidden-levels.js, 0.8.2 T3).
 *
 * Run:  node --test annzarro/tests/js/hidden-levels.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { hiddenOf, toggledLevel, isolatedLevel, allLevels, setLevels, sameLevels } = await import('../../../static/js/utils/hidden-levels.js');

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

test('Show all and Hide all keep an id that is no entry; ticking and unticking many at once', () => {
    assert.deepEqual(allLevels(['gone', 'a'], ENTRIES, true), ['gone']);
    assert.deepEqual(allLevels(['gone'], ENTRIES, false).sort(), ['a', 'b', 'c', 'gone']);
    assert.deepEqual(setLevels(['a', 'b'], ['a'], true), ['b']);
    assert.deepEqual(setLevels(['a'], ['a', 'c'], false), ['a', 'c']);
});

test('the same list in another order is the same list', () => {
    assert.equal(sameLevels(['a', 'b'], ['b', 'a']), true);
    assert.equal(sameLevels(['a'], ['a', 'b']), false);
});

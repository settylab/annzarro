/**
 * The stored colours of a categorical column (uns.<key>_colors) are used only
 * when there is one valid colour for each category; a shorter list used to be
 * repeated, so different categories shared a colour. Scanpy discards such a
 * list and generates a palette; so does AnnZarro.
 *
 * Run:  node --test annzarro/tests/js/uns-palette.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { usableUnsPalette, unsPaletteWhy, unsPaletteNote, unsPaletteTag, isColourString } from '../../../static/js/utils/uns-palette.js';

const RGB = ['#1f77b4', '#ff7f0e', '#2ca02c'];

test('as many colours as categories are used', () => {
    assert.deepEqual(usableUnsPalette(RGB, 3), RGB);
});

test('extra colours are fine', () => {
    assert.deepEqual(usableUnsPalette(RGB, 2), RGB);
});

test('fewer colours than categories are not used', () => {
    assert.equal(usableUnsPalette(RGB, 4), null);
    assert.equal(usableUnsPalette([], 1), null);
});

test('an invalid colour among those used is a mismatch', () => {
    assert.equal(usableUnsPalette(['#1f77b4', 'not a colour', '#2ca02c'], 3), null);
    assert.equal(usableUnsPalette(['#1f77b4', 7, '#2ca02c'], 3), null);
    assert.equal(usableUnsPalette(['#1f77b4', null, '#2ca02c'], 3), null);
    assert.equal(usableUnsPalette(['#12345', '#1f77b4'], 2), null);
});

test('an invalid colour beyond the categories does not matter', () => {
    assert.deepEqual(usableUnsPalette(['#1f77b4', '#ff7f0e', 'nope'], 2), ['#1f77b4', '#ff7f0e', 'nope']);
});

test('not an array is not a palette', () => {
    for (const v of [null, undefined, '#ff0000', 3, { 0: '#ff0000' }]) assert.equal(usableUnsPalette(v, 1), null);
});

test('no categories gives no palette', () => {
    assert.equal(usableUnsPalette(RGB, 0), null);
});

test('the colour notations Plotly draws are accepted', () => {
    for (const c of ['#abc', '#aabbcc', '#aabbccdd', 'rgb(1,2,3)', 'rgba(1,2,3,0.5)', 'hsl(10,50%,50%)', 'tomato'])
        assert.ok(isColourString(c), c);
    for (const c of ['', '#ggg', '12', 'a b', null]) assert.ok(!isColourString(c), String(c));
});

test('the note says what was stored and what was needed', () => {
    assert.equal(unsPaletteNote(['#aaa', '#bbb'], 5), 'The dataset stores 2 colors for 5 categories, so the default colors are used.');
    assert.equal(unsPaletteNote(['#aaa', 'x y'], 2), 'Some colors stored with the dataset are not valid, so the default colors are used.');
    assert.equal(unsPaletteTag(['#aaa', 'x y'], 2).text, 'Default colors: see why');
    assert.equal(unsPaletteWhy(['#aaa'], 3), 'few');
    assert.equal(unsPaletteWhy(['#aaa', 'x y'], 2), 'invalid');
    assert.equal(unsPaletteWhy(null, 2), null);
});

test('no note when nothing is stored or the colours fit', () => {
    assert.equal(unsPaletteNote(null, 5), null);
    assert.equal(unsPaletteNote([], 5), null);
    assert.equal(unsPaletteNote(RGB, 3), null);
    assert.equal(unsPaletteTag(RGB, 3), null);
    assert.equal(unsPaletteTag(RGB, 4).pop.text, unsPaletteNote(RGB, 4));
});

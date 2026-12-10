/**
 * The one sentence of the level limit (design-091-cgene-levels, Amendment 3d, I3) and the link text by state.
 *
 * Run:  node --test annzarro/tests/js/level-limit-words.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { LEVEL_LIMIT_WORDS as W, chooseLinkText } from '../../../static/js/utils/level-limit-words.js';

test('the sentence says how many levels, the cap, and what to do', () => {
    assert.equal(W.tooMany('sample', 5212, 500), "sample has 5,212 levels. More than 500 can't be drawn; choose a subset.");
    assert.equal(W.tooManyTicked('sample', 12, 8), '12 levels of sample are ticked; at most 8 can be drawn. Untick some.');
    assert.equal(W.tooManyTicked('sample', 1, 0), '1 level of sample is ticked; at most 0 can be drawn. Untick some.');
});

test('the link: plain, fixed list, or the warning with its icon when inactive', () => {
    assert.equal(chooseLinkText({ fixed: false }, { over: false, inactive: false }), 'Choose levels ▾');
    assert.equal(chooseLinkText({ fixed: true }, { over: false, inactive: false }), 'Choose levels (fixed list) ▾');
    assert.equal(chooseLinkText({ fixed: false }, { over: true, inactive: false }), 'Choose levels (fixed list) ▾', 'a subset ticked over the limit is a fixed list');
    assert.equal(chooseLinkText({ fixed: true }, { over: true, inactive: true }), '⚠ Choose levels ▾');
    assert.match(W.linkWarnTitle, /Too many levels/);
});

test('the counter, the reasons and the status line when a source is under the limit again', () => {
    assert.equal(W.counter(3, 500), '3 of at most 500 ticked');
    assert.equal(W.under('sample', false), 'sample is under the limit again: new levels start ticked.');
    assert.equal(W.under('sample', true), 'sample is under the limit again: new levels start unticked.');
});

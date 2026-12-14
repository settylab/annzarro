/**
 * The binning editor's hosts as data (utils/binning-profile.js): the Cell Grouping's profile, the Cell Count Plot's by
 * mode and input, the compact line both panels spell a binning with, and Save as grouping's translation.
 *
 * Run:  node --test annzarro/tests/js/binning-profile.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });
const P = await import('../../../static/js/utils/binning-profile.js');
const B = await import('../../../static/js/utils/binning.js');

test('the grouping\'s profile is the grouping\'s defaults', () => {
    const g = P.GROUPING_PROFILE;
    assert.deepEqual([g.id, g.method, g.max, g.edgesDefault, g.outside, g.outsideChoice, g.kept], ['grouping', 'equal_count', 1000, 'all', 'clamp', false, true]);
    assert.deepEqual(g.bins, { equal_count: 4, equal_width: 10, log: 10 });
});

test('the count plot\'s profile follows the mode and the input', () => {
    const one = P.countProfile('histogram', 'x');
    assert.deepEqual([one.id, one.method, one.edgesDefault, one.outside, one.kept], ['count', 'equal_width', 'shown', 'exclude', false]);
    assert.deepEqual(one.bins, { equal_count: 50, equal_width: 50, log: 50 });
    assert.equal(one.max, 2000);
    const two = P.countProfile('hist2d', 'y');
    assert.deepEqual(two.bins, { equal_count: 100, equal_width: 100, log: 100 });
    assert.equal(two.max, 512);
    // a bar's X takes fewer bins than a 1D axis (UX 4.3)
    assert.ok(P.countProfile('bar', 'x').max < 2000);
});

test('a bin count equal to the profile\'s default is left out of the stored form, and put back in the effective one', () => {
    const count = P.countProfile('histogram', 'x');
    assert.deepEqual(B.normalizeBinning({ method: 'equal_width', bins: 50 }, count).binning, { method: 'equal_width' });
    assert.deepEqual(B.normalizeBinning({ method: 'equal_width', bins: 10 }, count).binning, { method: 'equal_width', bins: 10 });
    assert.deepEqual(B.normalizeBinning({ method: 'equal_width', bins: 10 }).binning, { method: 'equal_width' });
    assert.equal(B.effectiveBinning({ method: 'equal_width' }, count).bins, 50);
    assert.equal(B.effectiveBinning({ method: 'equal_width' }).bins, 10);
    assert.deepEqual(B.normalizeBinning(undefined, count).binning, { method: 'equal_width' });
    assert.deepEqual(B.normalizeBinning(undefined).binning, { method: 'equal_count' });
});

test('the compact line spells the method as the menu does, for both hosts', () => {
    const count = P.countProfile('histogram', 'x');
    assert.equal(P.binningSummary(null, count), 'Bins: equal width · 50 · auto range');
    assert.equal(P.binningSummary({ method: 'log', bins: 20, range: [1, null], zero_bin: true }, count), 'Bins: log-spaced · 20 · zero bin · range 1 to auto');
    assert.equal(P.binningSummary({ method: 'manual', thresholds: [0.5, 1.75] }, count), 'Bins: manual thresholds · 0.5, 1.75');
    assert.equal(P.binningSummary({ method: 'equal_count' }, P.GROUPING_PROFILE), 'Bins: equal count · 4');
    assert.equal(P.binningSummary({ method: 'categories' }, P.GROUPING_PROFILE), 'Bins: categories');
});

test('Save as grouping takes the count plot\'s binning to the grouping\'s form: the bin count written, the population said, no outside', () => {
    const count = P.countProfile('histogram', 'x');
    assert.deepEqual(P.binningForGrouping(null, count), { edges_from: 'shown', method: 'equal_width', bins: 50 });
    assert.deepEqual(P.binningForGrouping({ method: 'equal_width', range: [0, 5], outside: 'exclude', edges_from: 'all' }, count),
        { edges_from: 'all', method: 'equal_width', bins: 50, range: [0, 5] });
    assert.deepEqual(P.binningForGrouping({ method: 'manual', thresholds: [1, 2] }, count), { edges_from: 'shown', method: 'manual', thresholds: [1, 2] });
});

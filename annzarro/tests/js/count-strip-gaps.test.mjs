/**
 * What the Count Plot's strip says of the cells a binned input leaves out (design "one binning editor" A3): outside a range
 * names the input, and cells at or below 0 under log-spaced bins are not "without a value".
 *
 * Run:  node --test annzarro/tests/js/count-strip-gaps.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });
const { coverageOf } = await import('../../../static/js/panels/cell-count/strip-coverage.js');
const MD = await import('../../../static/js/panels/partition-options/binning-model.js');
const { countProfile } = await import('../../../static/js/utils/binning-profile.js');

const details = (cov) => cov.gaps.map((g) => `${g.count} ${g.detail}`);
const axis = (input, info) => ({ input, info });

test('a range that leaves cells out names the input, one gap for each', () => {
    const table = { shown: 1000, total: 900, noValue: { x: 0, y: 0 }, outside: 100,
        axes: [axis('x', { n_outside: [30, 20] }), axis('y', { n_outside: [40, 10] })] };
    assert.deepEqual(details(coverageOf(table, { x: 'depth', y: 'score' })), ['50 outside the range of depth', '50 outside the range of score']);
});

test('cells outside with no axis to name them are still accounted for', () => {
    assert.deepEqual(details(coverageOf({ shown: 10, total: 7, noValue: { x: 0 }, outside: 3 }, { x: 'a' })), ['3 outside the range']);
});

test('cells at or below 0 under log-spaced bins are their own gap and are not cells without a value', () => {
    const table = { shown: 100, total: 70, noValue: { x: 30 }, outside: 0, axes: [axis('x', { n_outside: [0, 0], n_not_positive: 25, n_no_value: 30 })] };
    assert.deepEqual(details(coverageOf(table, { x: 'depth' })), ['5 without a value for depth', '25 at or below 0, with no log-spaced bin of depth']);
    const none = { shown: 100, total: 75, noValue: { x: 25 }, outside: 0, axes: [axis('x', { n_not_positive: 25 })] };
    assert.deepEqual(details(coverageOf(none, { x: 'depth' })), ['25 at or below 0, with no log-spaced bin of depth']);
    const plain = { shown: 100, total: 70, noValue: { x: 30 }, outside: 0, axes: [axis('x', { n_not_positive: 0 })] };
    assert.deepEqual(details(coverageOf(plain, { x: 'depth' })), ['30 without a value for depth']);
});

test('the numbers still close: counted plus every gap is what was shown', () => {
    const table = { shown: 1000, total: 800, noValue: { x: 60 }, outside: 100, axes: [axis('x', { n_outside: [60, 40], n_not_positive: 10 })] };
    const cov = coverageOf(table, { x: 'depth' });
    assert.equal(cov.shown + cov.gaps.reduce((n, g) => n + g.count, 0), 800 + 60 + 100 + 40, 'the remaining 40 are in levels left out');
});

test('the editor says the cells with no value that a plot leaves out, and the cells at or below 0 from the reply\'s own count', () => {
    const count = countProfile('histogram', 'x');
    const info = { n_no_value: 312, n_not_positive: 0, bins_asked: 10, bins_made: 10 };
    assert.deepEqual(MD.binningNotes({ method: 'equal_width' }, info, count, 'depth').map((n) => n.text), ['312 cells have no value for depth and are not counted.']);
    assert.deepEqual(MD.binningNotes({ method: 'equal_width' }, { ...info, n_no_value: 1 }, count, 'depth').map((n) => n.text), ['1 cell has no value for depth and is not counted.']);
    assert.deepEqual(MD.binningNotes({ method: 'equal_width' }, info).map((n) => n.id), [], 'a grouping puts them in a group of their own');
    const log = MD.binningNotes({ method: 'log' }, { n_no_value: 330, n_not_positive: 18, bins_asked: 10, bins_made: 10 }, count, 'depth');
    assert.deepEqual(log.map((n) => n.text), ['18 cells at or below 0 have no bin. Turn on Zero as its own bin to keep them.', '312 cells have no value for depth and are not counted.']);
    assert.deepEqual(MD.binningNotes({ method: 'log' }, { n_no_value: 18, n_not_positive: 18 }, count, 'depth').map((n) => n.id), ['nobin']);
    assert.deepEqual(MD.binningNotes({ method: 'log', zero_bin: true }, { n_no_value: 18, n_not_positive: 0 }, count, 'depth').map((n) => n.id), ['novalue']);
});

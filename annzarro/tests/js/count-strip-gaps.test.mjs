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
const { breakdown } = await import('../../../static/js/utils/coverage.js');
const MD = await import('../../../static/js/panels/partition-options/binning-model.js');
const { countProfile } = await import('../../../static/js/utils/binning-profile.js');

const details = (cov) => cov.gaps.map((g) => `${g.count} ${g.source}: ${g.detail}`);
const axis = (input, info) => ({ input, info });
const GROUP = 'cell-group';

test('a range that leaves cells out names the input, one gap for each, with its kind', () => {
    const table = { shown: 1000, total: 900, noValue: { x: 0, y: 0 }, outside: 100,
        axes: [axis('x', { n_outside: [30, 20] }), axis('y', { n_outside: [40, 20] })] };
    const cov = coverageOf(table, { x: 'depth', y: 'score' });
    assert.deepEqual(details(cov), ['60 Y: outside the range of score', '50 X: outside the range of depth'], 'largest first');
    assert.deepEqual(cov.gaps.map((g) => g.kind), ['range', 'range']);
});

test('cells outside with no axis to name them are still accounted for', () => {
    assert.deepEqual(coverageOf({ shown: 10, total: 7, noValue: { x: 0 }, outside: 3 }, { x: 'a' }).gaps.map((g) => `${g.count} ${g.detail}`), ['3 outside the range']);
});

test('cells at or below 0 under log-spaced bins are their own gap and are not cells without a value', () => {
    const table = { shown: 100, total: 70, noValue: { x: 30 }, outside: 0, axes: [axis('x', { n_outside: [0, 0], n_not_positive: 25, n_no_value: 30 })] };
    assert.deepEqual(details(coverageOf(table, { x: 'depth' })), ['25 X: at or below 0, with no log-spaced bin of depth', '5 X: without a value for depth']);
    const none = { shown: 100, total: 75, noValue: { x: 25 }, outside: 0, axes: [axis('x', { n_not_positive: 25 })] };
    assert.deepEqual(details(coverageOf(none, { x: 'depth' })), ['25 X: at or below 0, with no log-spaced bin of depth']);
    const plain = { shown: 100, total: 70, noValue: { x: 30 }, outside: 0, axes: [axis('x', { n_not_positive: 0 })] };
    assert.deepEqual(details(coverageOf(plain, { x: 'depth' })), ['30 X: without a value for depth']);
});

test('a grouping input\'s cells in no group are named by the grouping, a column\'s cells with no level are cells without a value, and a level left out is its own cause', () => {
    const table = { shown: 1000, total: 600, noValue: { x: 0, split: 0 }, outside: 0,
        axes: [axis('x', { n_no_level: 300, n_left_out: 40 }), axis('split', { n_no_level: 60 })] };
    globalThis.PanelManager = { getPanel: (id) => (id === 'g' ? { getNoGroupReasons: () => ['1,100 are in no ticked level of cell_type'] } : null) };
    const cov = coverageOf(table, { x: 'T cell states', split: 'score' }, { x: { source: { type: GROUP, key: 'g' } }, split: { source: { type: 'obs', key: 'score' } } });
    delete globalThis.PanelManager;
    assert.deepEqual(details(cov), ["300 X: in no group of 'T cell states'", '60 Color by: without a value for score', '40 X: in levels of T cell states left out']);
    assert.deepEqual(cov.gaps.map((g) => g.kind), ['no-group', 'no-value', 'left-out']);
    assert.deepEqual(cov.gaps[0].notes, ['Of the cells shown, in that grouping:', '1,100 are in no ticked level of cell_type']);
    assert.equal(cov.gaps[1].notes, null);
});

test('the gaps add up to the cells not counted, and what is left is no reason given, never "levels left out"', () => {
    const table = { shown: 1000, total: 800, noValue: { x: 60 }, outside: 100, axes: [axis('x', { n_outside: [60, 40], n_not_positive: 10 })] };
    const cov = coverageOf(table, { x: 'depth' });
    assert.equal(cov.gaps.reduce((n, g) => n + g.count, 0), 60 + 100);
    const b = breakdown(cov);
    assert.deepEqual(b.rows.map((r) => [r.chip, r.count]), [['outside the range of depth', 100], ['without a value for depth', 50],
        ['at or below 0, with no log-spaced bin of depth', 10], ['no reason given', 40]]);
    assert.ok(!b.rows.some((r) => /levels/.test(r.chip) && /left out/.test(r.chip)));
    assert.equal(b.rows.at(-1).chip, 'no reason given');
});

test('a row\'s label is its input and its cause, and its chip the cause', () => {
    const cov = coverageOf({ shown: 100, total: 50, noValue: { x: 50 }, outside: 0, axes: [axis('x', {})] }, { x: 'depth' });
    const b = breakdown(cov);
    assert.equal(b.rows[0].label, 'X: without a value for depth');
    assert.equal(b.rows[0].chip, 'without a value for depth');
    assert.deepEqual(cov.lines(), ['X: without a value for depth (50 cells)']);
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

test('on the browser side the same identity closes: shown = counted + cells without a value + every cause the engine names', async () => {
    const M = await import('../../../static/js/utils/count-plot-model.js');
    const obs = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });
    // a reply for 17 counted cells in the grid and 9 the engine left out (4 in no group, 3 in a level left out, 2 outside)
    const reply = { axes: [{ levels: ['bin:0', '@na'], edges: [0, 1], bins_made: 1, degenerate: false, n_outside: [1, 1], n_no_level: 4, n_left_out: 3, n_not_positive: 2 }, { levels: ['c:a'], n_outside: [0, 0], n_no_level: 0, n_left_out: 0 }],
        counts: [10, 7], n_counted: 17, n_shown: 26 };
    const grid = M.readGrid({ reply, counts: reply.counts, measures: null });
    const config = { version: 1, mode: 'bar', x: obs('a', { binning: { method: 'equal_width', bins: 1 } }), split: obs('b') };
    const table = M.countTable(config, grid, [{ input: 'x' }, { input: 'split' }]);
    const cov = coverageOf(table, { x: 'a', split: 'b' }, config);
    const named = cov.gaps.reduce((n, g) => n + g.count, 0);
    assert.equal(table.total + named, table.shown, 'counted + every named cause = shown, with nothing left for "no reason given"');
    assert.equal(breakdown(cov).unattributed, 0);
});

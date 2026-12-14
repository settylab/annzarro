/**
 * Values outside a range in a Cell Count Plot (design "one binning editor" A2): the choice, its stored form, the
 * sentences, and what the request and the labels read.
 *
 * Run:  node --test annzarro/tests/js/binning-outside.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });
const B = await import('../../../static/js/utils/binning.js');
const MD = await import('../../../static/js/panels/partition-options/binning-model.js');
const { countProfile } = await import('../../../static/js/utils/binning-profile.js');
const { EDITOR_WORDS: W } = await import('../../../static/js/utils/vocabulary-binning.js');
const M = await import('../../../static/js/utils/count-plot-model.js');
const { storeInput } = await import('../../../static/js/panels/cell-count/binning-host.js');

const COUNT = countProfile('histogram', 'x');
const obs = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });
const ranged = { method: 'equal_width', range: [0, 5] };

test('the stored form in the count profile: clamp is stored, left out is the absence of the key, an explicit exclude is kept', () => {
    const norm = (b) => B.normalizeBinning(b, COUNT).binning;
    assert.deepEqual(norm({ ...ranged, outside: 'clamp' }), { ...ranged, outside: 'clamp' });
    assert.deepEqual(norm({ ...ranged, outside: 'exclude' }), { ...ranged, outside: 'exclude' }, 'a config that spells it out keeps it as it is');
    assert.deepEqual(norm(ranged), ranged);
    // the grouping clamps: its stored form is as before
    assert.deepEqual(B.normalizeBinning({ ...ranged, outside: 'clamp' }).binning, ranged);
    assert.deepEqual(B.normalizeBinning({ ...ranged, outside: 'exclude' }).binning, { ...ranged, outside: 'exclude' });
    // no range to speak of for a method that has none
    assert.deepEqual(norm({ method: 'manual', thresholds: [1], outside: 'clamp' }), { method: 'manual', thresholds: [1] });
});

test('what a value outside does: the stored choice, else the host\'s own (left out in a plot, in the end bins in a grouping)', () => {
    assert.equal(MD.outsideOf(ranged, COUNT), 'exclude');
    assert.equal(MD.outsideOf({ ...ranged, outside: 'clamp' }, COUNT), 'clamp');
    assert.equal(MD.outsideOf(ranged), 'clamp');
    assert.equal(B.effectiveBinning(ranged, COUNT).outside, 'exclude');
    assert.equal(B.effectiveBinning(ranged).outside, 'clamp');
});

test('a range typed where there was none keeps the cells outside it, and removing the last range removes the choice', () => {
    const first = MD.setRange({ method: 'equal_width' }, [0, null], COUNT);
    assert.deepEqual(first, { method: 'equal_width', range: [0, null], outside: 'clamp' });
    assert.deepEqual(MD.setRange(first, [0, 9], COUNT), { method: 'equal_width', range: [0, 9], outside: 'clamp' }, 'a later edit keeps the choice');
    assert.deepEqual(MD.setRange(first, null, COUNT), { method: 'equal_width' });
    assert.deepEqual(MD.setRange({ ...first, outside: 'exclude' }, null, COUNT), { method: 'equal_width', outside: 'exclude' }, 'an explicit exclude is not touched');
    assert.deepEqual(MD.setRange({ ...ranged }, [1, 6], COUNT), { method: 'equal_width', range: [1, 6] }, 'a stored plot with a range keeps leaving cells out');
    assert.deepEqual(MD.setRange({ method: 'log' }, [0, 9], COUNT), { method: 'log' }, 'a range the method cannot take keeps nothing');
    assert.deepEqual(MD.setRange({ method: 'equal_width' }, [0, null]), { method: 'equal_width', range: [0, null] }, 'a grouping stores no outside');
});

test('the choice: left out removes the key, in the end bins stores clamp', () => {
    const clamp = { ...ranged, outside: 'clamp' };
    assert.deepEqual(MD.setOutside(clamp, 'exclude', COUNT), ranged);
    assert.deepEqual(MD.setOutside(ranged, 'clamp', COUNT), clamp);
    assert.deepEqual(MD.setOutside({ ...ranged, outside: 'exclude' }, 'exclude', COUNT), ranged);
    assert.deepEqual(MD.setMethod(clamp, 'equal_count', null, COUNT), { method: 'equal_count' }, 'the range goes with the method, and the choice with it');
});

test('the sentences say how many cells, in the words of each choice', () => {
    assert.equal(W.outside.sentence(41, 'clamp'), '41 cells are outside the range: they are in the first and last bin, labeled ≤ and ≥.');
    assert.equal(W.outside.sentence(41, 'exclude'), '41 cells are outside the range and are left out of this plot.');
    assert.equal(W.outside.sentence(0, 'clamp'), 'No cell is outside the range.');
    assert.equal(W.outside.sentence(1, 'exclude'), '1 cell is outside the range and is left out of this plot.');
    assert.equal(MD.outsideCells({ n_clamped: [30, 11], n_outside: [0, 0] }, 'clamp'), 41);
    assert.equal(MD.outsideCells({ n_clamped: [30, 11], n_outside: [2, 3] }, 'exclude'), 5);
    assert.equal(MD.outsideCells({ n_outside: [30, 11] }, 'clamp'), 41, 'a reply without n_clamped');
    assert.equal(MD.outsideCells(null, 'exclude'), null);
    assert.equal(MD.outsideCells({}, 'exclude'), null);
});

test('the count plot\'s note under Range is the row\'s sentence, not the grouping\'s help or note', () => {
    assert.deepEqual(MD.binningNotes({ ...ranged, outside: 'clamp' }, { n_outside: [3, 4], bins_asked: 10, bins_made: 10 }, COUNT), []);
    assert.equal(MD.binningNotes(ranged, { n_outside: [3, 4], bins_asked: 10, bins_made: 10 }).length, 1, 'a grouping still says its clamped cells');
});

const planOf = (p, mode = 'histogram') => M.planGrid(M.normalizeCountPlot({ version: 1, mode, x: p, y: obs('depth2') }).config,
    { isNumeric: (s) => s.key.startsWith('depth'), levelCount: () => null }).request.partitionings[0].binning;

test('the request sends the effective choice: left out unless the binning keeps the cells', () => {
    assert.equal(planOf(obs('depth', { binning: ranged })).outside, 'exclude');
    assert.equal(planOf(obs('depth', { binning: { ...ranged, outside: 'clamp' } })).outside, 'clamp');
    assert.equal(planOf(obs('depth')).outside, 'exclude');
    assert.equal(planOf(obs('depth', { binning: { ...ranged, outside: 'clamp' } }), 'density').outside, 'exclude', 'a density\'s own X is on a fixed grid');
});

test('the labels read the choice: closed ends when left out, open ends when kept', () => {
    const table = () => ({ axes: [{ input: 'x', levels: ['bin:0', 'bin:1', 'bin:2'], info: { levels: ['bin:0', 'bin:1', 'bin:2'], edges: [0, 2, 4, 5], bins_made: 3, degenerate: false } }] });
    const labels = (binning) => [...M.levelLabelsOf({ mode: 'histogram', x: obs('depth', { binning }) }, table()).at(0).values()];
    assert.match(labels({ method: 'equal_width', bins: 3, range: [0, 5] })[0], /0.*2|2/);
    const closed = labels({ method: 'equal_width', bins: 3, range: [0, 5] });
    const open = labels({ method: 'equal_width', bins: 3, range: [0, 5], outside: 'clamp' });
    assert.notDeepEqual(closed, open);
    assert.match(open[0], /</);
    assert.match(open[2], /≥/);
});

test('a plot saved with the choice keeps it through the config', () => {
    const p = obs('depth', { binning: { ...ranged, outside: 'clamp' } });
    assert.deepEqual(M.normalizeCountPlot({ version: 1, mode: 'histogram', x: p }).config.x.binning, { ...ranged, outside: 'clamp' });
    assert.deepEqual(storeInput({ ...p, binning: { ...ranged, outside: 'exclude' } }, COUNT).binning, { ...ranged, outside: 'exclude' });
});

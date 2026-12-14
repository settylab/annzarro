/**
 * How many slices a pie shows (design-pie-rings.md 12d): bins of a number are never collected, categories keep a limit that is one
 * named constant and a stored setting, and one function (`collectedLevels`) says which levels go into other.
 *
 * Run:  node --test annzarro/tests/js/count-pie-slices.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });
const S = await import('../../../static/js/utils/pie-slices.js');
const M = await import('../../../static/js/utils/count-plot-model.js');
const P = await import('../../../static/js/utils/binning-profile.js');
const B = await import('../../../static/js/utils/binning.js');

const obs = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });
const ids = (n, prefix) => Array.from({ length: n }, (_, i) => `${prefix}${i}`);

/** A one-axis grid of `levels` with `counts`, as the reply gives it. */
function gridOf(levels, counts) {
    const binned = levels.some((id) => id.startsWith('bin:'));
    const edges = binned ? { edges: Array.from({ length: levels.filter((l) => l.startsWith('bin:')).length + 1 }, (_, k) => k), bins_made: levels.filter((l) => l.startsWith('bin:')).length, degenerate: false } : {};
    const n = counts.reduce((a, b) => a + b, 0);
    return M.readGrid({ reply: { axes: [{ levels, n_outside: [0, 0], ...edges }], n_counted: n, n_shown: n }, counts, measures: null });
}
const table = (config, grid) => M.countTable(M.normalizeCountPlot({ version: 1, ...config }).config, grid, [{ input: 'x' }]);

test('the default is one named constant, and a stored setting within its limits replaces it', () => {
    assert.equal(S.DEFAULT_SLICES_MAX, 12);
    assert.equal(S.slicesMaxOf({}), S.DEFAULT_SLICES_MAX);
    assert.equal(S.slicesMaxOf({ slicesMax: 20 }), 20);
    for (const bad of [1, 201, 'x', 12.5, null, NaN]) assert.equal(S.slicesMaxOf({ slicesMax: bad }), S.DEFAULT_SLICES_MAX, String(bad));
});

test('collectedLevels keeps the largest and leaves the rest, ties by place', () => {
    assert.deepEqual([...S.collectedLevels([5, 1, 9, 1, 3], 3)].sort(), [1, 3]);
    assert.deepEqual([...S.collectedLevels([2, 2, 2, 2], 2)].sort(), [2, 3], 'equal sizes: the later ones go');
    assert.equal(S.collectedLevels([1, 2, 3], 3).size, 0);
    assert.equal(S.collectedLevels([], 12).size, 0);
});

test('a pie of 50 bins draws 50 slices and no other, the zero bin among them; a pie of categories keeps 12 and other', () => {
    const levels = ['@zero', ...ids(50, 'bin:').map((_, i) => `bin:${i}`)];
    const t = table({ mode: 'pie', x: obs('depth', { binning: { method: 'equal_width', bins: 50, zero_bin: true } }) }, gridOf(levels, levels.map((_, i) => i + 1)));
    assert.equal(t.axes[0].levels.length, 51);
    assert.ok(!t.axes[0].levels.includes('@other'));
    const cats = ids(14, 'c:');
    const c = table({ mode: 'pie', x: obs('cell_type') }, gridOf(cats, cats.map((_, i) => 100 - i)));
    assert.equal(c.axes[0].levels.length, 13);
    assert.equal(c.axes[0].levels.at(-1), '@other');
    const wide = table({ mode: 'pie', x: obs('cell_type'), slicesMax: 20 }, gridOf(cats, cats.map((_, i) => 100 - i)));
    assert.equal(wide.axes[0].levels.length, 14, 'Most slices 20 keeps all 14');
    const few = table({ mode: 'pie', x: obs('cell_type'), slicesMax: 5 }, gridOf(cats, cats.map((_, i) => 100 - i)));
    assert.deepEqual([few.axes[0].levels.length, few.axes[0].levels.at(-1)], [6, '@other']);
});

test('a number read by its values follows the categorical rule: its values are levels', () => {
    const levels = ids(30, 'bin:').map((_, i) => `bin:${i}`);
    const t = table({ mode: 'pie', x: obs('batch', { binning: { method: 'categories' } }) }, gridOf(levels, levels.map((_, i) => 100 - i)));
    assert.equal(t.axes[0].levels.length, 13);
    assert.equal(t.axes[0].levels.at(-1), '@other');
});

test('the pie\'s own default is 10 bins, equal width: it is not written, and a stored 50 is', () => {
    const pie = P.countProfile('pie', 'x');
    assert.deepEqual(pie.bins, { equal_count: 10, equal_width: 10, log: 10 });
    assert.deepEqual(B.normalizeBinning({ method: 'equal_width', bins: 10 }, pie).binning, { method: 'equal_width' });
    assert.deepEqual(B.normalizeBinning({ method: 'equal_width', bins: 50 }, pie).binning, { method: 'equal_width', bins: 50 });
    assert.equal(P.binningSummary(null, pie), 'Bins: equal width · 10 · auto range');
    const plan = (mode, binning) => M.planGrid(M.normalizeCountPlot({ version: 1, mode, x: obs('depth', binning ? { binning } : {}) }).config, { isNumeric: () => true, levelCount: () => null });
    assert.equal(plan('pie').request.partitionings[0].binning.bins, 10);
    assert.equal(plan('pie', { method: 'equal_width', bins: 40 }).request.partitionings[0].binning.bins, 40);
    assert.equal(plan('histogram').request.partitionings[0].binning.bins, 50, 'other modes keep theirs');
});

test('the binning editor knows a pie\'s limit through its profile, and says what goes into other where the values are read', () => {
    assert.deepEqual(P.countProfile('pie', 'x', { slicesMax: 20 }).collect, { max: 20 });
    assert.deepEqual(P.countProfile('pie', 'x').collect, { max: S.DEFAULT_SLICES_MAX });
    for (const mode of ['bar', 'histogram', 'hist2d', 'heatmap']) assert.equal(P.countProfile(mode, 'x').collect, null, mode);
    assert.equal(B.GROUPING_PROFILE.collect, null);
});

test('the strip says how many levels a pie collects, or that rings collect per slice, and nothing for bins', async () => {
    const { slicesTag } = await import('../../../static/js/panels/cell-count/rings-tags.js');
    const cats = ids(14, 'c:');
    const config = { version: 1, mode: 'pie', x: obs('cell_type') };
    const t = table(config, gridOf(cats, cats.map((_, i) => 100 - i)));
    assert.deepEqual(slicesTag(t.config || config, t, null), { text: 'Other: 2 levels', title: 'The 12 largest levels are slices. Most slices in Plot Options changes this.' });
    assert.equal(slicesTag({ ...config, slicesMax: 20 }, table({ ...config, slicesMax: 20 }, gridOf(cats, cats.map((_, i) => 100 - i))), null), null);
    assert.equal(slicesTag(config, t, { collectedPerSlice: true }).text, 'Other: collected per slice');
    assert.equal(slicesTag({ ...config, mode: 'bar' }, t, null), null);
    const bins = ids(50, 'bin:').map((_, i) => `bin:${i}`);
    const tb = table({ ...config, x: obs('depth', { binning: { method: 'equal_width', bins: 50 } }) }, gridOf(bins, bins.map(() => 1)));
    assert.equal(slicesTag({ ...config, x: obs('depth', { binning: { method: 'equal_width', bins: 50 } }) }, tb, null), null);
});

test('the note under the preview says how many values go into other, only for a pie of values over the limit', async () => {
    const MD = await import('../../../static/js/panels/partition-options/binning-model.js');
    const pie = P.countProfile('pie', 'x');
    const info = (n) => ({ levels: ids(n, 'bin:').map((_, i) => `bin:${i}`), bins_asked: n, bins_made: n });
    const by = { method: 'categories' };
    assert.deepEqual(MD.binningNotes(by, info(30), pie, 'batch').map((n) => n.text), ['The pie shows the 12 largest values; 18 more go into other. Most slices in Plot Options changes this.']);
    assert.deepEqual(MD.binningNotes(by, info(12), pie, 'batch').map((n) => n.id), []);
    assert.deepEqual(MD.binningNotes({ method: 'equal_width' }, info(30), pie, 'batch').map((n) => n.id), [], 'bins are all drawn');
    assert.deepEqual(MD.binningNotes(by, info(30), P.countProfile('bar', 'x'), 'batch').map((n) => n.id), []);
    assert.equal(MD.binningNotes(by, info(30), P.countProfile('pie', 'x', { slicesMax: 40 }), 'batch').length, 0);
});

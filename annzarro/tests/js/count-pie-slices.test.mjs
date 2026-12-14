/**
 * How many slices a pie shows (design-pie-rings.md 12d-A): slices thinner than a share of the pie are drawn together (categories into
 * other, bins with their thin neighbors where they are), Most slices is an optional cap that does not act on bins, and the functions
 * that decide it (`collectedLevels`, `thinRuns`, `pieMarks`) are the ones the figure and the lists read.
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
const D = await import('../../../static/js/panels/cell-count/draw.js');
const K = await import('../../../static/js/panels/cell-count/controls-model.js');
const { VOCABULARY } = await import('../../../static/js/utils/vocabulary.js');
const { PLOT_PALETTES } = await import('../../../static/js/utils/plot-theme.js');

const obs = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });
const ids = (n, prefix) => Array.from({ length: n }, (_, i) => `${prefix}${i}`);
const WORDS = { count: 'Cells', fill: '%', hoverCount: 'Cells', hoverShare: 'Share', share: () => '', slices: VOCABULARY.countPlot.slices };

/** A one-axis grid of `levels` with `counts`, as the reply gives it. */
function gridOf(levels, counts) {
    const nbins = levels.filter((l) => l.startsWith('bin:')).length;
    const edges = nbins ? { edges: Array.from({ length: nbins + 1 }, (_, k) => k * 10), bins_made: nbins, degenerate: false } : {};
    const n = counts.reduce((a, b) => a + b, 0);
    return M.readGrid({ reply: { axes: [{ levels, n_outside: [0, 0], ...edges }], n_counted: n, n_shown: n }, counts, measures: null });
}
const norm = (config) => M.normalizeCountPlot({ version: 1, ...config }).config;
const tableOf = (config, grid) => M.countTable(config, grid, [{ input: 'x' }]);
const draw = (config, table) => D.countFigure(config, table, { options: K.drawOptions(config), words: WORDS, inputNames: { x: 'depth' }, palette: ['#111111'], theme: PLOT_PALETTES.light });
const binLevels = (n) => Array.from({ length: n }, (_, i) => `bin:${i}`);

test('the defaults are named constants: a smallest share, no cap; stored settings replace them within their limits', () => {
    assert.equal(S.PIE_MIN_SHARE, 0.005);
    assert.equal(S.sliceMinOf({}), 0.005);
    assert.equal(S.sliceMinOf({ sliceMin: 2 }), 0.02);
    assert.equal(S.sliceMinOf({ sliceMin: 0 }), 0, '0 collects nothing');
    for (const bad of [-1, 5.1, 'x', null, NaN]) assert.equal(S.sliceMinOf({ sliceMin: bad }), 0.005, String(bad));
    assert.equal(S.slicesMaxOf({}), null);
    assert.equal(S.slicesMaxOf({ slicesMax: 20 }), 20);
    for (const bad of [1, 201, 'x', 12.5, null, NaN]) assert.equal(S.slicesMaxOf({ slicesMax: bad }), null, String(bad));
    assert.deepEqual(S.pieCollect({ sliceMin: 1, slicesMax: 8 }), { minShare: 0.01, max: 8 });
});

test('collectedLevels: the thin ones, then the smallest past the cap, and never exactly one', () => {
    const sizes = [900, 60, 30, 6, 4];                          // of 1000: the last two are under 0.5%... 0.6% and 0.4%
    assert.equal(S.collectedLevels(sizes, { minShare: 0.005 }).size, 0, 'one thin level (0.4%) is kept: "other" for one says less than the level');
    assert.deepEqual([...S.collectedLevels(sizes, { minShare: 0.007 })].sort(), [3, 4]);
    assert.equal(S.collectedLevels(sizes, { minShare: 0 }).size, 0, 'Smallest slice 0 collects nothing');
    assert.deepEqual([...S.collectedLevels(sizes, { minShare: 0, max: 3 })].sort(), [3, 4], 'the cap takes the smallest past it');
    assert.equal(S.collectedLevels(sizes, { minShare: 0, max: 4 }).size, 0, 'one past the cap is kept');
    assert.deepEqual([...S.collectedLevels([2, 2, 2, 2], { minShare: 0, max: 2 })].sort(), [2, 3], 'ties: the later ones go');
    assert.equal(S.collectedLevels([], {}).size, 0);
    // a parent in a ring: the share is of the whole pie
    assert.deepEqual([...S.collectedLevels([5, 3], { minShare: 0.005, total: 10000 })].sort(), [0, 1]);
    assert.equal(S.collectedLevels(ids(14, 'c:').map((_, i) => 100 - i), { minShare: 0.005 }).size, 0, '14 even levels: none is thin');
});

test('thinRuns: two or more adjacent thin bins make a run; a lone thin bin and a level that is no bin end one', () => {
    const sizes = [300, 2, 2, 2, 300, 2, 300, 2, 2, null, 2, 2, 90];
    assert.deepEqual(S.thinRuns(sizes, 1000, 0.005), [[1, 3], [7, 8], [10, 11]]);
    assert.deepEqual(S.thinRuns(sizes, 1000, 0), []);
    assert.deepEqual(S.thinRuns([1, 1, 1], 3000, 0.005), [[0, 2]], 'a run to the end');
});

test('a pie of 14 even categories draws all 14; slivers go into other, one sliver stays; Smallest slice 0 and Most slices act as set', () => {
    const levels = ids(14, 'c:');
    const even = levels.map((_, i) => 100 - i);
    assert.equal(tableOf(norm({ mode: 'pie', x: obs('k') }), gridOf(levels, even)).axes[0].levels.length, 14);
    const slivers = [...even.slice(0, 12), 1, 1];                    // 0.1% each of ~1000
    const t = tableOf(norm({ mode: 'pie', x: obs('k') }), gridOf(levels, slivers));
    assert.deepEqual([t.axes[0].levels.length, t.axes[0].levels.at(-1), t.count[12]], [13, '@other', 2]);
    assert.equal(tableOf(norm({ mode: 'pie', x: obs('k'), sliceMin: 0 }), gridOf(levels, slivers)).axes[0].levels.length, 14);
    assert.equal(tableOf(norm({ mode: 'pie', x: obs('k') }), gridOf(levels, [...even.slice(0, 13), 1])).axes[0].levels.length, 14, 'a lone sliver is kept');
    const capped = tableOf(norm({ mode: 'pie', x: obs('k'), slicesMax: 12 }), gridOf(levels, even));
    assert.deepEqual([capped.axes[0].levels.length, capped.axes[0].levels.at(-1)], [13, '@other'], 'Most slices 12 restores the old figure');
});

test('bins are never collected: the table keeps every one, the zero bin among them, whatever Smallest slice and Most slices say', () => {
    const levels = ['@zero', ...binLevels(50)];
    const counts = levels.map((_, i) => (i % 7 === 0 ? 2 : 100));
    const config = norm({ mode: 'pie', x: obs('depth', { binning: { method: 'equal_width', bins: 50, zero_bin: true } }), slicesMax: 5, sliceMin: 5 });
    const t = tableOf(config, gridOf(levels, counts));
    assert.equal(t.axes[0].levels.length, 51);
    assert.ok(!t.axes[0].levels.includes('@other'));
});

test('50 bins with thin tails: the figure draws each tail as one slice in place, named by its range, not grey; the table keeps 50 rows', () => {
    const levels = binLevels(50);
    const counts = levels.map((_, i) => (i < 3 || i >= 47 ? 1 : i === 20 ? 2 : 100));      // ~4,800 cells: thin tails of 3 bins, one lone thin bin inside
    const config = norm({ mode: 'pie', x: obs('depth', { binning: { method: 'equal_width', bins: 50 } }) });
    const t = tableOf(config, gridOf(levels, counts));
    assert.equal(t.axes[0].levels.length, 50);
    const f = draw(config, t);
    const trace = f.data[0];
    assert.equal(trace.values.length, 50 - 2 - 2 - 2 + 2 - 0 + 0 - 0, '3 + 3 bins become 2 slices; the lone thin one stays');
    assert.deepEqual([trace.values[0], trace.values.at(-1)], [3, 3]);
    assert.ok(trace.labels[0].includes('0') && trace.labels[0].includes('30'), `the range of the first run: ${trace.labels[0]}`);
    assert.ok(trace.hovertext[0].includes('3 bins'));
    assert.ok(!trace.labels.some((l) => /other/.test(l)) && trace.marker.colors.every((c) => c !== PLOT_PALETTES.light.notInTableColor));
    assert.equal(f.levelColours.x.get('bin:0'), f.levelColours.x.get('bin:2'), 'a run is one colour');
    assert.equal(f.levelColours.x.get('bin:0'), trace.marker.colors[0]);
    assert.equal(f.levelNames.x.get('bin:1'), trace.labels[0].replace(/&amp;/g, '&'), 'the lists name the run as the plot does');
    // Sort by height and Reverse act on the slices after the merge
    const sorted = D.countFigure(config, t, { options: { ...K.drawOptions(config), sort: true }, words: WORDS, inputNames: { x: 'depth' }, palette: ['#111111'], theme: PLOT_PALETTES.light });
    assert.deepEqual([sorted.data[0].values[0], sorted.data[0].values.at(-1)], [100, 1].map((v) => (v === 1 ? 2 : v)));
    assert.equal(S.thinRuns(counts, counts.reduce((a, b) => a + b, 0), 0.005).length, 2);
});

test('levelColours equals the drawn slice colour for each level of a pie of categories, and the figure serialises as it did', () => {
    const levels = ids(5, 'c:');
    const config = norm({ mode: 'pie', x: obs('k') });
    const f = draw(config, tableOf(config, gridOf(levels, [500, 300, 100, 60, 40])));
    levels.forEach((id, i) => assert.equal(f.levelColours.x.get(id), f.data[0].marker.colors[i], id));
    assert.deepEqual(Object.keys(f).sort(), ['data', 'layout'], 'the facts are on the figure, not in it');
});

test('the pie\'s own default is 10 bins, equal width: it is not written, and a stored 50 is', () => {
    const pie = P.countProfile('pie', 'x');
    assert.deepEqual(pie.bins, { equal_count: 10, equal_width: 10, log: 10 });
    assert.deepEqual(B.normalizeBinning({ method: 'equal_width', bins: 10 }, pie).binning, { method: 'equal_width' });
    assert.deepEqual(B.normalizeBinning({ method: 'equal_width', bins: 50 }, pie).binning, { method: 'equal_width', bins: 50 });
    assert.equal(P.binningSummary(null, pie), 'Bins: equal width · 10 · auto range');
    const plan = (mode, binning) => M.planGrid(norm({ mode, x: obs('depth', binning ? { binning } : {}) }), { isNumeric: () => true, levelCount: () => null });
    assert.equal(plan('pie').request.partitionings[0].binning.bins, 10);
    assert.equal(plan('pie', { method: 'equal_width', bins: 40 }).request.partitionings[0].binning.bins, 40);
    assert.equal(plan('histogram').request.partitionings[0].binning.bins, 50, 'other modes keep theirs');
});

test('the binning editor knows a pie\'s rule through its profile', () => {
    assert.deepEqual(P.countProfile('pie', 'x', { sliceMin: 1, slicesMax: 20 }).collect, { minShare: 0.01, max: 20 });
    assert.deepEqual(P.countProfile('pie', 'x').collect, { minShare: 0.005, max: null });
    for (const mode of ['bar', 'histogram', 'hist2d', 'heatmap']) assert.equal(P.countProfile(mode, 'x').collect, null, mode);
    assert.equal(B.GROUPING_PROFILE.collect, null);
});

test('pieMarks says what the lists and notes say: the runs of thin bins, or the levels in other', () => {
    const levels = ['@zero', ...binLevels(6), '@na'];
    const marks = S.pieMarks(levels, [100, 400, 1, 1, 1, 400, 90, 7], { minShare: 0.005, max: null }, true);
    assert.deepEqual(marks.runs, [[2, 4]], 'the three thin bins after the first big one');
    assert.equal(marks.total, 993, '@na is no slice');
    const cats = S.pieMarks(ids(5, 'c:'), [900, 80, 15, 3, 2], { minShare: 0.005, max: null }, false);
    assert.deepEqual([...cats.other].sort(), [3, 4]);
});

test('the notes say what is drawn together, with the share: bins with their thin neighbors, values in other; nothing for other modes', async () => {
    const MD = await import('../../../static/js/panels/partition-options/binning-model.js');
    const pie = P.countProfile('pie', 'x');
    const levels = binLevels(8);
    const info = { levels, counts: [500, 1, 1, 1, 400, 1, 1, 96], bins_asked: 8, bins_made: 8 };
    assert.deepEqual(MD.binningNotes({ method: 'equal_width' }, info, pie, 'depth').map((n) => n.text),
        ['Bins under 0.5% of the pie are drawn together with their thin neighbors: 5 bins as 2 slices. Smallest slice in Plot Options changes this.']);
    const values = { levels: ids(6, 'bin:'), counts: [900, 80, 15, 3, 2, 0], bins_asked: 6, bins_made: 6 };
    assert.deepEqual(MD.binningNotes({ method: 'categories' }, values, pie, 'batch').map((n) => n.text), ['Values under 0.5% of the pie go into other: 2 values. Smallest slice in Plot Options changes this.']);
    assert.deepEqual(MD.binningNotes({ method: 'equal_width' }, info, P.countProfile('bar', 'x'), 'depth').map((n) => n.id), []);
    assert.deepEqual(MD.binningNotes({ method: 'equal_width' }, { ...info, counts: [100, 100, 100, 100, 100, 100, 100, 100] }, pie, 'depth').map((n) => n.id), []);
});

test('the strip says how many levels a pie draws together, or that rings do it per slice, and nothing for bins', async () => {
    const { slicesTag } = await import('../../../static/js/panels/cell-count/rings-tags.js');
    const levels = ids(14, 'c:');
    const counts = [...levels.slice(0, 12).map((_, i) => 100 - i), 1, 1];
    const config = norm({ mode: 'pie', x: obs('cell_type') });
    const t = tableOf(config, gridOf(levels, counts));
    assert.deepEqual(slicesTag(config, t, null), { text: 'Other: 2 levels', title: 'Levels under 0.5% of the pie are drawn together. Smallest slice in Plot Options changes this.' });
    assert.equal(slicesTag({ ...config, sliceMin: 0 }, tableOf({ ...config, sliceMin: 0 }, gridOf(levels, counts)), null), null);
    assert.equal(slicesTag(config, t, { collectedPerSlice: true }).text, 'Other: collected per slice');
    assert.equal(slicesTag({ ...config, mode: 'bar' }, t, null), null);
    const bins = binLevels(50);
    const bc = norm({ mode: 'pie', x: obs('depth', { binning: { method: 'equal_width', bins: 50 } }) });
    assert.equal(slicesTag(bc, tableOf(bc, gridOf(bins, bins.map((_, i) => (i < 3 ? 1 : 100)))), null), null);
});

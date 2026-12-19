/**
 * C2b: Save as grouping and the CSV of a Cell Count Plot, without a page (CNT-7, CNT-23, UX 4.7, UX 7).
 *
 *   - the recipe is made by G6's model (utils/cell-grouping.js normalizeGrouping) from the plot's own inputs (X, Y,
 *     Color by), with each bin count the plot used written out, and `outside` turned to the grouping's clamp (SHR-45);
 *   - the dialog's lines: the factors with their bins, the groups the plot shows, and the clamp sentence only when cells
 *     are affected;
 *   - over the grouping limits (SHR-13), Save is refused with the reason and by how much; nothing is built;
 *   - the CSV's rows are the plotted table's, from one column specification.
 *
 * Run:  node --test annzarro/tests/js/cell-count-save-grouping.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });

const G = await import('../../../static/js/panels/cell-count/save-grouping.js');
const M = await import('../../../static/js/utils/count-plot-model.js');
const D = await import('../../../static/js/panels/cell-count/draw.js');
const { normalizeGrouping, GROUPING_LIMITS } = await import('../../../static/js/utils/cell-grouping.js');
const { VOCABULARY } = await import('../../../static/js/utils/vocabulary.js');

const obs = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });
const norm = (config) => M.normalizeCountPlot({ version: 1, ...config }).config;
const NUMERIC = new Set(['depth', 'score', 'total_counts']);
const page = { isNumeric: (source) => source.type === 'obs' && NUMERIC.has(source.key), levelCount: () => 3 };

/** A grid reply as the group store holds it: axes `{levels, n_outside}` (binned ones with their edges), counts. */
function gridOf(axes, counts, outside = 0) {
    return M.readGrid({
        reply: { n_shown: counts.reduce((a, b) => a + b, 0) + outside, n_counted: counts.reduce((a, b) => a + b, 0),
            axes: axes.map((levels, i) => {
                const bins = levels.filter((id) => id.startsWith('bin:')).length;
                const binned = bins ? { edges: Array.from({ length: bins + 1 }, (_, k) => k), bins_made: bins, degenerate: false } : {};
                return { levels, ...binned, n_outside: i === 0 ? [outside, 0] : [0, 0] };
            }) },
        counts, measures: null
    });
}
const inputsOf = (config) => M.planGrid(config, page).inputs;
const nameOf = (config) => (field) => (field === 'factor' ? config.value.factor : config[field]).source.key;
const plan = (config, grid) => G.savePlan(config, grid, inputsOf(config), { nameOf: nameOf(config) });
const bins = (n) => Array.from({ length: n }, (_, i) => `bin:${i}`);

test('a bar by cell type and condition saves both as factors, through the grouping model', () => {
    const config = norm({ mode: 'bar', x: obs('cell_type'), split: obs('condition') });
    const grid = gridOf([['c:B', 'c:T', 'c:NK'], ['c:ctrl', 'c:stim']], [10, 5, 7, 0, 3, 3]);
    const out = plan(config, grid);
    assert.equal(out.available, true);
    // the second factor is a factor added to a grouping: it gets its default colours (no structure here: the default block of 10, design 12c)
    assert.deepEqual(out.recipe, normalizeGrouping({ partitionings: [obs('cell_type'), obs('condition', { colors: { start: 10 } })] }).recipe);
    assert.equal(out.groups, 5, 'the groups are the combinations that hold a cell');
    assert.deepEqual(out.lines, ['Factors: cell_type, condition. 5 groups.']);
    assert.equal(out.problem, null);
});

test('a binned input keeps the bins the plot drew; outside cells go into the end bins, and the dialog says so', () => {
    const config = norm({ mode: 'histogram', x: obs('total_counts'), split: obs('age') });
    const counts = [];
    for (let b = 0; b < 50; b++) counts.push(b % 2, 1, 0);
    const grid = gridOf([bins(50), ['c:young', 'c:mid', 'c:old']], counts, 41);
    const out = plan(config, grid);
    const p = out.recipe.partitionings[0];
    assert.deepEqual(p.binning, { method: 'equal_width', bins: 50, edges_from: 'shown' }, 'the count plot\'s default 50 is written, and its edges stay those of the cells shown; outside is the grouping\'s clamp');
    assert.equal(p.binning.outside, undefined);
    assert.deepEqual(normalizeGrouping(out.recipe).problems, [], 'the recipe is a valid grouping as it is');
    assert.equal(out.groups, 75);
    assert.deepEqual(out.lines, [
        'Factors: total_counts (50 bins), age. 75 groups.',
        '41 cells outside the range will go into the end bins (a grouping keeps every cell).'
    ]);
    assert.equal(out.clamped, 41);
    const one = plan(config, gridOf([bins(50), ['c:young', 'c:mid', 'c:old']], counts, 1));
    assert.equal(one.lines[1], '1 cell outside the range will go into the end bins (a grouping keeps every cell).');
});

test('a stored range and a manual binning are kept as the plot has them', () => {
    const config = norm({ mode: 'histogram', x: obs('depth', { binning: { method: 'equal_width', bins: 20, range: [1, null] } }) });
    const out = plan(config, gridOf([bins(20)], Array(20).fill(1)));
    assert.deepEqual(out.recipe.partitionings[0].binning, { method: 'equal_width', bins: 20, range: [1, null], edges_from: 'shown' });
    const manual = norm({ mode: 'histogram', x: obs('depth', { binning: { method: 'manual', thresholds: [1, 2] } }) });
    const m = plan(manual, gridOf([bins(3)], [1, 1, 1]));
    assert.deepEqual(m.recipe.partitionings[0].binning, { method: 'manual', thresholds: [1, 2] });
    assert.deepEqual(m.lines, ['Factors: depth (3 bins). 3 groups.']);
});

test('a heatmap saves X and Y; a 2D histogram\'s most frequent level colors the plot and is not a factor', () => {
    const heat = norm({ mode: 'heatmap', x: obs('cell_type'), y: obs('condition') });
    assert.equal(plan(heat, gridOf([['c:B', 'c:T'], ['c:ctrl', 'c:stim']], [1, 1, 1, 0])).recipe.partitionings.length, 2);
    const h2 = norm({ mode: 'hist2d', x: obs('depth'), y: obs('score'), value: { kind: 'top_level', factor: obs('cell_type') } });
    const counts = Array(100 * 100 * 3).fill(0);
    counts[0] = 4; counts[1] = 2; counts[3 * 101 + 2] = 1;          // two rectangles hold cells, one with two cell types
    const out = plan(h2, gridOf([bins(100), bins(100), ['c:B', 'c:T', 'c:NK']], counts));
    assert.deepEqual(out.recipe.partitionings.map((q) => q.source.key), ['depth', 'score']);
    assert.equal(out.groups, 2);
    assert.equal(out.lines[0], 'Factors: depth (100 bins), score (100 bins). 2 groups.');
});

test('over the grouping\'s 2,000 groups Save is refused with the reason and by how much', () => {
    const config = norm({ mode: 'hist2d', x: obs('depth'), y: obs('score') });
    const counts = Array(100 * 100).fill(0);
    for (let i = 0; i < 6840; i++) counts[i] = 1;
    const out = plan(config, gridOf([bins(100), bins(100)], counts));
    assert.equal(out.groups, 6840);
    assert.equal(out.problem, `Would make 6,840 groups; a grouping holds up to ${GROUPING_LIMITS.groups.toLocaleString('en-US')}. Use fewer bins first.`);
});

test('a factor with more bins than a grouping takes is refused by name, never saved with its bins dropped', () => {
    const config = norm({ mode: 'histogram', x: obs('depth', { binning: { method: 'equal_width', bins: 1500 } }) });
    const counts = Array(1500).fill(0);
    counts[0] = 3;
    const out = plan(config, gridOf([bins(1500)], counts));
    assert.equal(out.problem, 'depth has 1,500 bins; a factor of a grouping holds up to 1,000. Use fewer bins first.');
});

test('densities and sets are not offered: their bins are the smoothing grid, and a set is not a factor', () => {
    for (const config of [norm({ mode: 'density', x: obs('depth') }), norm({ mode: 'density2d', x: obs('depth'), y: obs('score') })]) {
        assert.equal(G.saveOffered(config), false, config.mode);
    }
    assert.equal(G.saveOffered(norm({ mode: 'upset', sets: [{ source: { type: 'table', key: 'cell-table-1' } }] })), false);
    for (const mode of ['bar', 'histogram', 'pie', 'hist2d', 'heatmap']) assert.equal(G.saveOffered(norm({ mode, x: obs('depth') })), true, mode);
});

test('the dialog\'s buttons and title are the vocabulary\'s', () => {
    const words = VOCABULARY.countPlot.saveGrouping;
    assert.equal(words.title, 'Save as grouping');
    assert.equal(words.save, 'Save');
    assert.equal(words.cancel, 'Cancel');
});

// --- the CSV (Show as table was dropped, 2026-11-23) -----------------------------------------------------------------

test('the CSV holds the plotted rows, headers first, from one column specification', () => {
    const config = norm({ mode: 'bar', x: obs('cell_type'), split: obs('condition') });
    const grid = gridOf([['c:B', 'c:T'], ['c:ctrl', 'c:stim']], [10, 5, 7, 3]);
    const table = M.countTable(config, grid, inputsOf(config));
    const opts = { inputNames: { x: 'cell_type', split: 'condition' }, headers: VOCABULARY.countPlot.csv };
    const rows = D.countRows(config, table, opts);
    assert.equal(M.tableCsv(rows), D.countCsv(config, table, opts), 'one column specification for the CSV and its rows');
    assert.deepEqual(rows[0], ['cell_type', 'condition', 'Cells', 'Fraction']);
    assert.equal(rows.length, 5);
    assert.deepEqual(rows[1].slice(0, 3), ['B', 'ctrl', 10]);
});

// --- Edit names and order…: a grouping of one input (category-order 5, 5.1; UX 4.1) --------------------------------------

const categorical = (source) => source.type === 'obs' && !NUMERIC.has(source.key);
const from = (config, field, extra = {}) => G.groupingFromInput(norm(config), field, { title: 'cell_type', isCategorical: categorical, groupType: 'cell-group', ...extra });

test('a column input becomes a one-factor grouping with its kept levels and renames, absent ids included', () => {
    const config = { mode: 'bar', x: obs('cell_type', { levels: ['c:T cell', 'c:Gone', 'c:B cell'], labels: { 'c:T cell': 'T' } }), split: obs('condition') };
    const made = from(config, 'x');
    assert.deepEqual(made.recipe.partitionings[0].levels, ['c:T cell', 'c:Gone', 'c:B cell']);
    assert.equal(made.recipe.partitionings[0].rest, undefined, 'the unticked levels are counted as other, as in the plot');
    assert.deepEqual(made.recipe.partitionings[0].labels, { 'c:T cell': 'T' });
    assert.equal(made.recipe.title, 'cell_type');
    assert.equal(made.recipe.colors, undefined);
    assert.deepEqual(normalizeGrouping(made.recipe).problems, []);
    const next = made.next('cell-grouping-9');
    assert.deepEqual(next.x, { source: { type: 'cell-group', key: 'cell-grouping-9' } });
    assert.deepEqual(next.split, config.split ? norm(config).split : undefined, 'the other inputs are untouched');
});

test('unticked, ticked and fixed move into the factor (the operator report of 0.9.7: unticked levels stay unticked in the new grouping)', () => {
    const made = from({ mode: 'bar', x: obs('cell_type', { unticked: ['c:B cell'], ticked: ['c:T cell'], fixed: true }) }, 'x');
    const p = made.recipe.partitionings[0];
    assert.deepEqual(p.unticked, ['c:B cell']);
    assert.deepEqual(p.ticked, ['c:T cell']);
    assert.equal(p.fixed, true);
    assert.deepEqual(normalizeGrouping(made.recipe).problems, []);
    assert.deepEqual(made.next('g').x, { source: { type: 'cell-group', key: 'g' } }, 'the input keeps no choice of its own');
});

test('colours: the plot palette moves to the factor and out of the plot when its input is the one coloured by level (5.1)', () => {
    const base = { mode: 'bar', x: obs('cell_type', { colors: { overrides: { 'c:T cell': '#ff0000' } } }), color: { palette: 'tab10' } };
    // X alone on a bar: the factor takes the palette, and the plot KEEPS it. With no split a bar, a histogram and a density draw
    // one colour, the first of the plot's palette (cell-count/draw.js); taking the palette out of the plot redrew them in the
    // default's first colour (#0072b2 for tab10's #1f77b4), so the plot did not look the same after the switch. The input's
    // overrides stay out (hidden under a palette today).
    const alone = from(base, 'x');
    assert.deepEqual(alone.recipe.partitionings[0].colors, { palette: 'tab10' });
    assert.deepEqual(alone.next('g').color, { palette: 'tab10' });
    // a pie colours the levels of X by the palette: it moves to the factor and out of the plot
    const pie = from({ ...base, mode: 'pie' }, 'x');
    assert.deepEqual(pie.recipe.partitionings[0].colors, { palette: 'tab10' });
    assert.equal(pie.next('g').color, undefined);
    // X with a Color by: the palette still colours the Color by input, so the plot keeps it; the factor has it too
    const withSplit = from({ ...base, split: obs('condition') }, 'x');
    assert.deepEqual(withSplit.recipe.partitionings[0].colors, { palette: 'tab10' });
    assert.deepEqual(withSplit.next('g').color, { palette: 'tab10' });
    // Color by converted: the palette goes
    assert.equal(from({ ...base, split: obs('condition') }, 'split').next('g').color, undefined);
    // no plot palette: the input's own colours are copied
    const own = from({ mode: 'bar', x: obs('cell_type', { colors: { overrides: { 'c:T cell': '#ff0000' } } }) }, 'x');
    assert.deepEqual(own.recipe.partitionings[0].colors, { overrides: { 'c:T cell': '#ff0000' } });
});

test('an input with no such stand-in gives none: a number, a binned column, a table, a grouping, a missing input', () => {
    assert.equal(from({ mode: 'bar', x: obs('depth') }, 'x'), null);
    assert.equal(from({ mode: 'histogram', x: obs('cell_type', { binning: { method: 'equal_width', bins: 4 } }) }, 'x'), null);
    assert.equal(from({ mode: 'bar', x: { source: { type: 'table', key: 't' } } }, 'x'), null);
    assert.equal(from({ mode: 'bar', x: { source: { type: 'cell-group', key: 'g' } } }, 'x'), null);
    assert.equal(from({ mode: 'bar', x: obs('cell_type') }, 'split'), null);
});

test('an input that leaves its unticked levels out has its stand-in: kept levels and rest exclude are copied (the grouping axis leaves those cells out as the column does)', () => {
    const p = obs('cell_type', { levels: ['c:T cell', 'c:B cell'], rest: 'exclude' });
    const got = from({ mode: 'bar', x: p }, 'x');
    assert.ok(got);
    assert.deepEqual([got.recipe.partitionings[0].levels, got.recipe.partitionings[0].rest], [['c:T cell', 'c:B cell'], 'exclude']);
});

test('Save as grouping gives each factor after the first its default colours, from the dataset\'s category counts', () => {
    const structure = { obs: { columns_info: { cell_type: { n_categories: 6 }, condition: { n_categories: 4 }, age: { n_categories: 3 } } } };
    const config = norm({ mode: 'heatmap', x: obs('cell_type'), y: obs('condition') });
    const grid = gridOf([['c:B', 'c:T'], ['c:ctrl', 'c:stim']], [1, 1, 1, 1]);
    const out = G.savePlan(config, grid, inputsOf(config), { nameOf: nameOf(config), structure });
    const parts = out.recipe.partitionings;
    assert.equal(parts[0].colors, undefined, 'the first factor stores nothing');
    assert.deepEqual(parts.slice(1).map((p) => p.colors), [{ start: 6 }], 'the second starts after the first\'s 6 categories');
    const one = plan(norm({ mode: 'bar', x: obs('cell_type') }), gridOf([['c:B', 'c:T']], [1, 1]));
    assert.equal(one.recipe.partitionings[0].colors, undefined, 'one factor: nothing');
});

// --- a grouping of one binned input (design "one binning editor" C1) -------------------------------------------------------

test('a binned input makes the same factor Save as grouping makes of it, as a grouping of its own, and the plot stays as it is', () => {
    const config = norm({ mode: 'histogram', x: obs('total_counts', { binning: { method: 'equal_width', range: [0, 5], zero_bin: true, outside: 'exclude' } }), split: obs('age') });
    const isNumber = (s) => s.key === 'total_counts' || s.key === 'age';
    const made = G.groupingFromInput(config, 'x', { title: 'total_counts bins', isCategorical: categorical, isBinned: isNumber, groupType: 'cell-group' });
    const saved = plan(config, gridOf([bins(50), ['c:young', 'c:mid', 'c:old']], Array(150).fill(1))).recipe.partitionings[0];
    assert.deepEqual(made.recipe.partitionings[0], saved, 'one factor, the one Save as grouping makes of this input');
    assert.deepEqual(made.recipe.partitionings[0].binning, { method: 'equal_width', bins: 50, range: [0, 5], zero_bin: true, edges_from: 'shown' }, 'the bin count written, no outside');
    assert.equal(made.recipe.title, 'total_counts bins');
    assert.deepEqual(normalizeGrouping(made.recipe).problems, []);
    assert.deepEqual(made.next('g').x, { source: { type: 'cell-group', key: 'g' } }, 'Use it for X switches only on that step');
    assert.deepEqual(config.x.binning.outside, 'exclude', 'the plot\'s own config is not touched');
});

test('a number read by its values, a density-less input with no source and a column of categories keep their own rules', () => {
    const isNumber = (s) => s.key === 'depth';
    const ctx = { title: 't', isCategorical: categorical, isBinned: isNumber, groupType: 'cell-group' };
    assert.equal(G.groupingFromInput(norm({ mode: 'bar', x: obs('depth', { binning: { method: 'categories' } }) }), 'x', ctx), null);
    assert.ok(G.groupingFromInput(norm({ mode: 'bar', x: obs('depth') }), 'x', ctx), 'a number at the plot\'s default binning is binned too');
    assert.ok(G.groupingFromInput(norm({ mode: 'bar', x: obs('cell_type') }), 'x', ctx));
});

test('over a grouping factor\'s 1,000 bins the action says why not, and only then', () => {
    assert.equal(G.binGroupingProblem(obs('depth', { binning: { method: 'equal_width', bins: 1500 } }), 'depth'),
        'depth has 1,500 bins; a factor of a grouping holds up to 1,000. Use fewer bins first.');
    assert.equal(G.binGroupingProblem(obs('depth', { binning: { method: 'equal_width', bins: 40 } }), 'depth'), null);
    assert.equal(G.binGroupingProblem(obs('depth'), 'depth'), null);
});

/**
 * A Count Plot input remembers every manual level choice (design-091-cgene-levels, Amendments 2 to 3c): `unticked`, `ticked` and `fixed`, read
 * by the one model of utils/plot-levels.js. The server hears only the list that applies (`unticked` by default, `levels` in a fixed list), an
 * older link's `levels` reads as a fixed list and is not rewritten, and a level new to the data follows the mode.
 *
 * Run:  node --test annzarro/tests/js/count-level-state.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const M = await import('../../../static/js/utils/count-plot-model.js');
const K = await import('../../../static/js/panels/cell-count/controls-model.js');
const L = await import('../../../static/js/panels/cell-count/levels.js');
const P = await import('../../../static/js/utils/plot-levels.js');
const CG = await import('../../../static/js/utils/cell-grouping.js');

const obs = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });
const ctx = { isNumeric: () => false, levelCount: () => 6, subset: null };
const planOf = (x) => M.planGrid(M.normalizeCountPlot({ version: 1, mode: 'bar', x }).config, ctx);
const wire = (x) => planOf(x).request.partitionings[0];
const input = (raw) => M.normalizeCountPlot({ version: 1, mode: 'bar', x: raw }).config.x;
const total = (counts) => counts.reduce((a, b) => a + b, 0);
const reply = (axes, counts) => ({ reply: { axes: axes.map((a) => ({ ...a, n_outside: [0, 0] })), n_shown: total(counts), n_counted: total(counts) }, counts, measures: null });

test('the normaliser reads the three keys: lists of ids without duplicates, an empty set and a false fixed not written, an id in both stays unticked', () => {
    const x = input(obs('k', { unticked: ['c:A', 'c:A', 'c:B'], ticked: ['c:B', 'c:C'], fixed: true }));
    assert.deepEqual([x.unticked, x.ticked, x.fixed], [['c:A', 'c:B'], ['c:C'], true]);
    const none = input(obs('k', { unticked: [], ticked: [], fixed: false }));
    assert.deepEqual(none, obs('k'));
    assert.equal(input(obs('k', { fixed: 'yes' })).fixed, undefined);
    const bad = M.normalizeCountPlot({ version: 1, mode: 'bar', x: obs('k', { unticked: 'c:A' }) });
    assert.ok(bad.problems.some((p) => p.reason === 'bad_levels'));
});

test('an older link\'s levels is a fixed list: read as it is, not rewritten, and left out only when the new keys say the same', () => {
    assert.deepEqual(input(obs('k', { levels: ['c:A', 'c:B'] })), obs('k', { levels: ['c:A', 'c:B'] }));
    assert.deepEqual(P.levelState(obs('k', { levels: ['c:A', 'c:B'] })), { unticked: [], ticked: ['c:A', 'c:B'], fixed: true });
    assert.equal(input(obs('k', { levels: ['c:A'], ticked: ['c:B'] })).levels, undefined, 'the three keys win');
});

test('the wire carries only the list that applies, and never ticked or fixed', () => {
    assert.deepEqual(wire(obs('k')), { source: { type: 'obs', key: 'k' } });
    assert.deepEqual(wire(obs('k', { unticked: ['c:B'] })).unticked, ['c:B']);
    assert.equal('levels' in wire(obs('k', { unticked: ['c:B'] })), false);
    const fixed = wire(obs('k', { fixed: true, ticked: ['c:A', 'c:C'], unticked: ['c:B'] }));
    assert.deepEqual([fixed.levels, 'unticked' in fixed, 'ticked' in fixed, 'fixed' in fixed], [['c:A', 'c:C'], false, false, false]);
    assert.deepEqual(wire(obs('k', { fixed: true })).levels, [], 'a fixed list with nothing ticked asks for no level');
    assert.deepEqual(wire(obs('k', { levels: ['c:A'] })).levels, ['c:A'], 'an older link asks as it did');
    assert.equal(wire(obs('k', { ticked: ['c:A'] })).levels, undefined, 'a remembered tick in the default mode is inert');
});

test('the request\'s identity follows the list that applies, so an inert set asks for nothing', () => {
    const key = (x) => planOf(x).key;
    assert.notEqual(key(obs('k')), key(obs('k', { unticked: ['c:B'] })));
    assert.equal(key(obs('k', { unticked: ['c:B'] })), key(obs('k', { unticked: ['c:B'], ticked: ['c:A'] })), 'a remembered tick is inert by default');
    assert.equal(key(obs('k', { fixed: true, ticked: ['c:A'] })), key(obs('k', { fixed: true, ticked: ['c:A'], unticked: ['c:B'] })), 'and a remembered untick in a fixed list');
    assert.notEqual(key(obs('k', { fixed: true, ticked: ['c:A'] })), key(obs('k', { fixed: true, ticked: ['c:A', 'c:C'] })));
});

test('the page counts the levels before asking only what it knows: a kept list, a boolean, a table; a category column\'s count is the server\'s', () => {
    const structure = { obs: { columns: ['_index', 'k', 'flag'], columns_info: { k: { type: 'category', n_categories: 6 }, flag: { type: 'bool' } } }, obsm: { dataframes: {}, keys: [] } };
    const n = (p) => K.levelCountOf(p, structure);
    assert.equal(n(obs('k')), null, 'declared categories are an upper bound, not what holds a cell');
    assert.equal(n(obs('k', { unticked: ['c:A', 'c:B'] })), null);
    assert.equal(n(obs('flag')), 2);
    assert.equal(n(obs('k', { fixed: true, ticked: ['c:A', 'c:B', 'c:C'] })), 3);
    assert.equal(n(obs('k', { levels: ['c:A', 'c:B', 'c:C'], rest: 'exclude' })), 3, 'the other level is not one for the limit');
});

test('a factor keeps its list in the same way: the hash and the request take the effective list', () => {
    const { recipe } = CG.normalizeGrouping({ partitionings: [obs('k', { unticked: ['c:B'] })] });
    assert.deepEqual(CG.serverRequest(recipe, {}, {}).partitionings[0].unticked, ['c:B']);
    const old = CG.normalizeGrouping({ partitionings: [obs('k', { levels: ['c:A'] })] }).recipe;
    assert.deepEqual(CG.serverRequest(old, {}, {}).partitionings[0].levels, ['c:A']);
});

const column = { levels: ['c:A', 'c:B', 'c:C', 'c:D'], categories: ['c:A', 'c:B', 'c:C', 'c:D', 'c:E'], counts: [4, 3, 2, 1] };

test('the tickable ids of an axis: a grouping\'s groups in its order without the reserved ones and the off ones, a column\'s categories', () => {
    assert.deepEqual(L.tickableOf(column), ['c:A', 'c:B', 'c:C', 'c:D', 'c:E']);
    const grouping = { levels: ['g:A', '@other'], counts: [1, 1], order: ['g:A', 'g:B', '@other', '@na', 'g:C'], off: ['g:C'] };
    assert.deepEqual(L.tickableOf(grouping), ['g:A', 'g:B']);
    assert.deepEqual(L.offOf(grouping), ['g:C']);
    assert.deepEqual(L.offOf(column), []);
});

test('a level new to the data is drawn by default and left out in a fixed list; a remembered level the source lacks makes no bar', () => {
    const gridOf = (axis) => M.readGrid(reply([axis], axis.levels.map((_, i) => 4 - i)));
    const config = (x) => ({ version: 1, mode: 'bar', x });
    const bars = (x, axis) => M.countTable(config(x), gridOf(axis), [{ input: 'x' }]).axes[0].levels;
    // A and B were unticked; the data now has D as well, which was never seen: it is drawn
    assert.deepEqual(bars(obs('k', { unticked: ['c:A'] }), { levels: ['c:B', 'c:C', 'c:D'] }), ['c:B', 'c:C', 'c:D']);
    // the server lists the ticked ids it was asked for, one it lacks with no cells and named as absent: it is not a bar
    assert.deepEqual(bars(obs('k', { fixed: true, ticked: ['c:B', 'c:Gone'] }), { levels: ['c:B', 'c:Gone'], absent: ['c:Gone'] }), ['c:B']);
    // a grouping's group with no cell: drawn as an empty bar when ticked or new, not when unticked
    const group = (x) => M.countTable(config(x), M.readGrid(reply([{ levels: ['g:A'], order: ['g:A', 'g:E', 'g:F'] }], [4])), [{ input: 'x' }]).axes[0].levels;
    const g = (extra) => ({ source: { type: 'cell-group', key: 'G' }, ...extra });
    assert.deepEqual(group(g({ unticked: ['g:F'] })), ['g:A', 'g:E']);
    assert.deepEqual(group(g({ fixed: true, ticked: ['g:A', 'g:E'] })), ['g:A', 'g:E'], 'F is new: unticked in a fixed list');
    assert.deepEqual(group(g({})), ['g:A', 'g:E', 'g:F']);
});

test('ticking and swapping an input write the three keys and never levels', () => {
    const tickable = ['c:A', 'c:B', 'c:C', 'c:D'];
    const base = P.levelState(obs('k'));
    // untick A and B, as Choose levels does through the rule's kept list
    const kept = L.countTick({ ...obs('k'), levels: tickable }, column, 'c:A', false).levels;
    const one = P.change(base, tickable, P.diffOf(base, tickable, kept));
    const out = P.withLevelState(obs('k'), one);
    assert.deepEqual([out.unticked, out.ticked, out.fixed, out.levels], [['c:A'], undefined, undefined, undefined]);
    // swap to a fixed list: the present levels in neither set are recorded as ticked, so the picture does not change
    const swapped = P.withLevelState(out, P.swapTo(P.levelState(out), tickable, true));
    assert.deepEqual([swapped.unticked, swapped.ticked, swapped.fixed], [['c:A'], ['c:B', 'c:C', 'c:D'], true]);
    assert.deepEqual(wire(swapped).levels, ['c:B', 'c:C', 'c:D']);
    // and back: the picture again, a level new to the data is ticked again
    const back = P.withLevelState(swapped, P.swapTo(P.levelState(swapped), tickable, false));
    assert.deepEqual(wire(back).unticked, ['c:A']);
    assert.deepEqual(P.keptOf([...tickable, 'c:E'], P.levelState(back)), ['c:B', 'c:C', 'c:D', 'c:E']);
});

// --- over the limit (Amendment 3d), each input's own cap ------------------------------------------------------------------

const over = { isNumeric: (s) => s.key === 'depth', levelCount: (p) => K.levelCountOf(p, { obs: { columns: ['_index', 'sample'], columns_info: { sample: { type: 'category', n_categories: 30 } } }, obsm: { dataframes: {}, keys: [] } }),
    sourceLevels: (p) => (p.source.key === 'sample' ? 30 : null), subset: null };
const planFor = (config) => M.planGrid(M.normalizeCountPlot({ version: 1, ...config }).config, over);
const ticks = (n) => Array.from({ length: n }, (_, i) => `c:S${i}`);

test('over the cap of its input, a required input asks for the ticked levels alone, and is refused when more than the cap are ticked', () => {
    const none = planFor({ mode: 'bar', x: obs('sample') });                      // Bar takes 200: 30 is under it
    assert.equal(none.state, 'ready');
    const heat = planFor({ mode: 'hist2d', x: obs('depth'), y: obs('depth'), value: { kind: 'top_level', factor: obs('sample') } });   // the factor takes 8
    assert.equal(heat.state, 'ready', 'asked as it is: the server refuses it again with the notice that says so');
    assert.equal('levels' in heat.request.partitionings.at(-1), false);
    const some = planFor({ mode: 'hist2d', x: obs('depth'), y: obs('depth'), value: { kind: 'top_level', factor: obs('sample', { fixed: true, ticked: ticks(8) }) } });
    assert.equal(some.state, 'ready');
    assert.deepEqual(some.request.partitionings.at(-1).levels, ticks(8), 'only the ticked levels are asked for, the other level is one beyond the cap');
    assert.equal('unticked' in some.request.partitionings.at(-1), false);
    const many = planFor({ mode: 'hist2d', x: obs('depth'), y: obs('depth'), value: { kind: 'top_level', factor: obs('sample', { ticked: ticks(9) }) } });
    assert.deepEqual([many.state, many.tooMany, many.counts.at(-1)], ['refused', ['factor'], 9], 'too many ticked: refused with its own sentence');
});

test('an optional input over its cap waits like a required one: asked as it is, then refused with its figures when more than the cap are ticked, and drawn with the ticked levels alone', () => {
    const cfg = (split) => ({ mode: 'hist2d', x: obs('depth'), y: obs('depth'), split });
    const waits = planFor(cfg(obs('sample')));
    assert.deepEqual([waits.state, waits.inputs.map((i) => i.input), waits.skipped], ['ready', ['x', 'y', 'split'], undefined], 'nothing is left out: the server refuses it and the notice says so');
    const tooMany = planFor(cfg(obs('sample', { ticked: ticks(9) })));
    assert.deepEqual([tooMany.state, tooMany.tooMany, tooMany.counts.at(-1), tooMany.limits.at(-1)], ['refused', ['split'], 9, 8]);
    const used = planFor(cfg(obs('sample', { ticked: ticks(3) })));
    assert.deepEqual([used.state, used.inputs.map((i) => i.input)], ['ready', ['x', 'y', 'split']]);
    assert.deepEqual(used.request.partitionings[2].levels, ticks(3));
    assert.notEqual(waits.key, used.key);
    // the stored sets are not touched by the data: unticked and fixed stay in the config for when the column is under the limit again
    assert.deepEqual(P.levelState(obs('sample', { ticked: ticks(3), unticked: ['c:S9'], fixed: true })).unticked, ['c:S9']);
});

test('an input is over its limit only once the server said so: the refusal is learned, the plans are made again, and a new dataset forgets it', async () => {
    const O = await import('../../../static/js/panels/cell-count/over.js');
    const over = O.createCountOver({ loadObs: async () => ({}) }, () => {});
    const config = M.normalizeCountPlot({ version: 1, mode: 'hist2d', x: obs('depth'), y: obs('depth'), split: obs('sample') }).config;
    const page = { isNumeric: (s) => s.key === 'depth', levelCount: () => null, sourceLevels: (p) => over.levelsOf(p), subset: null };
    const before = M.planGrid(config, page);
    assert.deepEqual([before.state, before.inputs.map((i) => i.input), before.skipped], ['ready', ['x', 'y', 'split'], undefined], 'nothing is over until the server says');
    const structure = { s: 1 };
    const token = over.token(structure);
    assert.equal(over.token(structure), token, 'the token is stable');
    const refusal = { state: 'refused', key: 'k', refused: { reason: 'too_many_levels', axis: 2, count: 30, limit: 8 } };
    const store = { snapshot: () => ({ header: null }) };
    assert.equal(O.learnFromRefusal(over, refusal, () => before, config, store), true);
    assert.equal(O.learnFromRefusal(over, refusal, () => before, config, store), false, 'the same figures are no news');
    assert.notEqual(over.token(structure), token, 'a plan is made again');
    const after = M.planGrid(config, page);
    assert.deepEqual([after.state, after.inputs.map((i) => i.input)], ['ready', ['x', 'y', 'split']], 'the plan does not drop the input');
    assert.equal(O.overOf(config, 'split', over).lim.over, true);
    assert.equal(O.overOf(config, 'x', over).lim.over, false, 'a number is never over for its levels');
    assert.equal(O.learnFromRefusal(over, { ...refusal, refused: { ...refusal.refused, reason: 'too_many_bins', axis: 0 } }, () => before, config, store), false, 'bins are not levels');
    over.clear();
    assert.equal(M.planGrid(config, page).state, 'ready');
});

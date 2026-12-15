/**
 * The order of the sets of a Venn and an UpSet (utils/set-order.js, utils/set-plot-model.js, utils/set-colours.js; design-sets-order-ux.md
 * 3.1 to 3.4): one display order for the list, the letters, the UpSet matrix rows and the Venn places; the rules (By cells,
 * By name, Reverse); a hand move; colours that travel with a set; the UpSet's bar order By sets and its Reverse; and a 0.9.4 config
 * that draws exactly as before.
 *
 * Run:  node --test annzarro/tests/js/set-order.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });

const S = await import('../../../static/js/utils/set-plot-model.js');
const O = await import('../../../static/js/utils/set-order.js');
const C = await import('../../../static/js/utils/set-colours.js');
const M = await import('../../../static/js/utils/count-plot-model.js');
const D = await import('../../../static/js/panels/cell-count/draw-sets.js');
const { PLOT_PALETTES } = await import('../../../static/js/utils/plot-theme.js');

function rng(seed) {
    let s = seed >>> 0;
    return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; };
}

/** A sets grid of `n` random cells over k sets (axes in `axisSets` order, default the sets'), each axis naming its set. */
function gridOf(k, n, seed, p = 0.4, axisSets = null) {
    const r = rng(seed);
    const inside = Array.from({ length: n }, () => Uint8Array.from({ length: k }, () => (r() < p ? 1 : 0)));
    return gridOfCells(inside, k, axisSets);
}

function gridOfCells(cells, k, axisSets = null) {
    const axisSet = axisSets || Array.from({ length: k }, (_, s) => s);
    const counts = new Float64Array(2 ** k);
    for (const inside of cells) {
        let at = 0;
        for (const s of axisSet) at = at * 2 + (inside[s] ? 0 : 1);
        counts[at] += 1;
    }
    const axes = axisSet.map(() => ({ kind: 'member', levels: ['@in', '@out'], n_outside: [0, 0] }));
    const grid = M.readGrid({ reply: { n_shown: cells.length, n_counted: cells.length, axes }, counts, measures: null });
    return { grid, inputs: axisSet.map((s) => ({ input: 'sets', set: s })) };
}

const setsOf = (k, extra = []) => Array.from({ length: k }, (_, s) => ({ source: { type: 'obs', key: `c${s}` }, member: { op: '>', value: s }, ...(extra[s] || {}) }));
const plotOf = (config, g, ctx) => S.setPlotModel(config, M.countTable(config, g.grid, g.inputs), ctx);
const NAMES = (k) => Array.from({ length: k }, (_, i) => `set ${i}`);

// ------------------------------------------------------------------ the rule and the display order

test('the stored rule: absent or not understood is Manual, never an error', () => {
    assert.deepEqual(O.setOrderOf({}), { by: null, reverse: false });
    assert.deepEqual(O.setOrderOf({ setOrder: { by: 'size' } }), { by: 'size', reverse: false });
    assert.deepEqual(O.setOrderOf({ setOrder: { by: 'name', reverse: true } }), { by: 'name', reverse: true });
    for (const bad of [null, 5, 'size', [], { by: 'height' }, { by: 7 }, { reverse: true }, { by: null, reverse: true }]) {
        assert.deepEqual(O.setOrderOf({ setOrder: bad }), { by: null, reverse: false }, JSON.stringify(bad));
    }
    assert.deepEqual(O.setOrderOf({ setOrder: { by: 'size', reverse: 'yes' } }), { by: 'size', reverse: false });
});

test('display order: Manual is the array; By cells most first; By name natural; Reverse; ties keep the array; off sets last', () => {
    const config = { sets: setsOf(5) };
    const ctx = { names: ['T10', 'b', 'T2', 'B', ''], states: [], sizes: [5, 9, 5, 1, 9] };
    assert.deepEqual(O.displayOrder(config, ctx), [0, 1, 2, 3, 4]);
    assert.deepEqual(O.displayOrder({ ...config, setOrder: { by: 'size' } }, ctx), [1, 4, 0, 2, 3], 'ties by the array');
    assert.deepEqual(O.displayOrder({ ...config, setOrder: { by: 'size', reverse: true } }, ctx), [3, 0, 2, 1, 4], 'fewest first, ties still by the array');
    assert.deepEqual(O.displayOrder({ ...config, setOrder: { by: 'name' } }, ctx), [4, 1, 3, 2, 0], 'an unnamed set first; b and B tie, array order; T2 before T10');
    assert.deepEqual(O.displayOrder({ ...config, setOrder: { by: 'name', reverse: true } }, ctx), [0, 2, 1, 3, 4]);
    const off = { ...ctx, states: ['ok', 'off', 'ok', 'ok', 'off'] };
    assert.deepEqual(O.displayOrder({ ...config, setOrder: { by: 'size' } }, off), [0, 2, 3, 1, 4], 'a set that is off sorts last, in array order');
    assert.deepEqual(O.displayOrder({ ...config, setOrder: { by: 'name', reverse: true } }, off), [0, 2, 3, 1, 4]);
});

test('By cells without sizes: the array order; a set whose size is not known yet waits after the others', () => {
    const config = { sets: setsOf(3), setOrder: { by: 'size' } };
    assert.deepEqual(O.displayOrder(config, { sizes: null }), [0, 1, 2]);
    assert.deepEqual(O.displayOrder(config, { sizes: [1, NaN, 3] }), [2, 0, 1]);
    assert.deepEqual(O.displayOrder({ ...config, setOrder: { by: 'size', reverse: true } }, { sizes: [1, NaN, 3] }), [0, 2, 1]);
    assert.deepEqual(O.displayOrder(config, { sizes: [1, 2, 3] }), [2, 1, 0]);
    assert.deepEqual(O.displayOrder({ sets: [] }, {}), []);
});

test('letters: A is the first set shown; a set that is off has none', () => {
    assert.deepEqual(O.lettersOf([2, 0, 1], []), ['B', 'C', 'A']);
    assert.deepEqual(O.lettersOf([0, 2, 1], ['ok', 'off', 'ok']), ['A', '', 'B'], 'by index of the sets: 0 is A, 2 is B, 1 (off) has none');
    assert.deepEqual(O.lettersOf([0, 1, 2], ['off', 'ok', 'ok']), ['', 'A', 'B']);
});

// ------------------------------------------------------------------ the plot follows the display order

/** The regions of a plot as {sets named: count}, so two plots of the same data in another order can be compared. */
const regionsByName = (plot) => new Map(plot.regions.map((r) => [plot.sets.filter((_, s) => r.key[s]).map((s) => s.name).sort().join('+'), r.count]));

test('By cells: the sets, the letters and the regions follow the sizes; the counts are the same regions', () => {
    const k = 4;
    const g = gridOf(k, 3000, 21, 0.4);
    const plain = { version: 1, mode: 'upset', sets: setsOf(k) };
    const base = plotOf(plain, g, { names: NAMES(k) });
    const sorted = plotOf({ ...plain, setOrder: { by: 'size' } }, g, { names: NAMES(k) });
    const sizes = [...base.sets].sort((a, b) => a.index - b.index).map((s) => s.size);
    const expect = [...sizes.keys()].sort((a, b) => sizes[b] - sizes[a] || a - b);
    assert.deepEqual(sorted.sets.map((s) => s.index), expect);
    assert.deepEqual(sorted.sets.map((s) => s.letter), ['A', 'B', 'C', 'D']);
    assert.deepEqual(sorted.order, expect);
    assert.deepEqual(regionsByName(sorted), regionsByName(base), 'the same regions of the same sets');
    assert.deepEqual(sorted.sets.map((s) => s.colour), expect.map((i) => C.setColours(plain.sets)[i]), 'colours stay with their sets');
    // the matrix reads in display order: the key bit of a region is the set shown at that place
    for (const r of sorted.regions) assert.equal(r.degree, r.key.reduce((a, v) => a + v, 0));
});

test('a plot of axes in another order than the sets (a canonical request) is the same plot', () => {
    const k = 4;
    const cells = Array.from({ length: 900 }, (_, c) => Uint8Array.from({ length: k }, (_, s) => ((c * (s + 3)) % 7 < 3 ? 1 : 0)));
    const config = { version: 1, mode: 'upset', sets: setsOf(k), setOrder: { by: 'size' } };
    const a = gridOfCells(cells, k);
    const b = gridOfCells(cells, k, [2, 0, 3, 1]);
    assert.deepEqual(JSON.parse(JSON.stringify(plotOf(config, b, { names: NAMES(k) }))), JSON.parse(JSON.stringify(plotOf(config, a, { names: NAMES(k) }))));
});

test('a set that is off has no letter and sorts last; the others are lettered in display order', () => {
    const k = 3;
    const g = gridOf(k, 500, 5);
    const config = { version: 1, mode: 'venn', sets: setsOf(k), setOrder: { by: 'name', reverse: true } };
    const plot = plotOf(config, g, { names: ['a', 'b', 'c'], states: ['ok', 'off', 'ok'] });
    assert.deepEqual(plot.sets.map((s) => s.name), ['c', 'a']);
    assert.deepEqual(plot.sets.map((s) => s.letter), ['A', 'B']);
    assert.deepEqual(plot.order, [2, 0, 1]);
});

test('the list and the plot give one answer: displayOrder with the plot\'s sizes is the plot\'s order', () => {
    const k = 5;
    const g = gridOf(k, 2000, 8, 0.3);
    const config = { version: 1, mode: 'upset', sets: setsOf(k), setOrder: { by: 'size', reverse: true } };
    const plot = plotOf(config, g, { names: NAMES(k) });
    const sizes = []; for (const s of plot.sets) sizes[s.index] = s.size;
    assert.deepEqual(O.displayOrder(config, { names: NAMES(k), sizes }), plot.order);
});

test('the matrix rows and the Venn places follow the display order', () => {
    const k = 3;
    const g = gridOf(k, 600, 3);
    const config = { version: 1, mode: 'upset', sets: setsOf(k), setOrder: { by: 'name', reverse: true } };
    const names = ['alpha', 'beta', 'gamma'];
    const plot = plotOf(config, g, { names });
    const fig = D.buildFigure(plot, PLOT_PALETTES.light, {});
    const rows = fig.layout.yaxis2.ticktext;
    assert.ok(rows[0].includes('gamma') && rows[1].includes('beta') && rows[2].includes('alpha'), 'rows top to bottom');
    const venn = D.buildFigure(plotOf({ ...config, mode: 'venn' }, g, { names }), PLOT_PALETTES.light, {});
    const text = JSON.stringify(venn);
    assert.ok(text.indexOf('gamma') < text.indexOf('alpha'), 'the first place (A) is the set shown first');
});

// ------------------------------------------------------------------ the bars: By cells, By degree, By sets, Reverse

/** Every region of k sets present, once, so the order of the bars is the order of the keys. */
function everyRegion(k, times = 1) {
    const cells = [];
    for (let code = 1; code < 1 << k; code++) for (let t = 0; t < times + (code % 3); t++) cells.push(Uint8Array.from({ length: k }, (_, s) => (code >> s) & 1));
    return cells;
}
const barKeys = (plot) => plot.shown.map((i) => plot.regions[i].key.join(''));

test('By sets: the bars that hold the first set, then the second without it, and so on (3 and 4 sets, hand-written)', () => {
    for (const [k, expected] of [
        [3, ['111', '110', '101', '100', '011', '010', '001']],
        [4, ['1111', '1110', '1101', '1100', '1011', '1010', '1001', '1000', '0111', '0110', '0101', '0100', '0011', '0010', '0001']]
    ]) {
        const g = gridOfCells(everyRegion(k), k);
        const config = { version: 1, mode: 'upset', sets: setsOf(k), sort: 'sets' };
        const plot = plotOf(config, g, { names: NAMES(k) });
        assert.deepEqual(barKeys(plot), expected);
        assert.deepEqual(plot.options, { sort: 'sets', top: 40, minSize: 0 });
        assert.deepEqual(barKeys(plotOf({ ...config, sortReverse: true }, g, { names: NAMES(k) })), [...expected].reverse(), 'last set first');
    }
});

test('By sets follows the set order: with the sets moved, the first set shown leads', () => {
    const k = 3;
    const g = gridOfCells(everyRegion(k), k);
    const config = { version: 1, mode: 'upset', sets: setsOf(k), sort: 'sets', setOrder: { by: 'name', reverse: true } };
    const plot = plotOf(config, g, { names: ['a', 'b', 'c'] });
    assert.deepEqual(plot.sets.map((s) => s.index), [2, 1, 0]);
    assert.deepEqual(barKeys(plot), ['111', '110', '101', '100', '011', '010', '001'], 'by place, so the order shown');
    const first = plot.regions[plot.shown[3]];                      // '100': only the set shown first, which is index 2
    assert.equal(first.key[0], 1);
});

test('Reverse of By cells: fewest first, ties as before; of By degree: highest degree first', () => {
    const k = 4;
    const g = gridOf(k, 4000, 17, 0.5);
    const base = { version: 1, mode: 'upset', sets: setsOf(k), minSize: 1 };
    const down = plotOf(base, g, { names: NAMES(k) });
    const up = plotOf({ ...base, sortReverse: true }, g, { names: NAMES(k) });
    const counts = (p) => p.shown.map((i) => p.regions[i].count);
    for (let i = 1; i < counts(up).length; i++) assert.ok(counts(up)[i - 1] <= counts(up)[i]);
    assert.deepEqual(up.options, { sort: 'size', top: 40, minSize: 1, reverse: true });
    assert.deepEqual(counts(down).slice().sort((a, b) => b - a), counts(down));
    const hi = plotOf({ ...base, sort: 'degree', sortReverse: true }, g, { names: NAMES(k) });
    const degrees = hi.shown.map((i) => hi.regions[i].degree);
    for (let i = 1; i < degrees.length; i++) assert.ok(degrees[i - 1] >= degrees[i]);
    assert.deepEqual(S.upsetOptions({ sort: 'sets', sortReverse: true }), { sort: 'sets', top: 40, minSize: 0, reverse: true });
    assert.deepEqual(S.upsetOptions({ sort: 'bogus', sortReverse: 'yes' }), { sort: 'size', top: 40, minSize: 0, reverse: false });
    assert.deepEqual(S.withUpsetOption({ mode: 'upset' }, 'reverse', true), { mode: 'upset', sortReverse: true });
    assert.deepEqual(S.withUpsetOption({ mode: 'upset', sortReverse: true }, 'reverse', false), { mode: 'upset' }, 'the default is not written');
});

// ------------------------------------------------------------------ edits: a move, a rule, Reverse

test('a hand move writes the order shown into the sets, removes the rule and keeps every colour with its set', () => {
    const sets = setsOf(4);
    const config = { version: 1, mode: 'upset', sets, setOrder: { by: 'size' } };
    const order = [2, 0, 3, 1];                                          // what the rule shows
    const moved = O.moveSet(config, order, 3, 0);                          // the set shown last goes first
    assert.equal(moved.setOrder, undefined);
    assert.deepEqual(moved.sets.map((s) => s.source.key), ['c1', 'c2', 'c0', 'c3']);
    const was = C.setColours(sets);
    assert.deepEqual(C.setColours(moved.sets), [was[1], was[2], was[0], was[3]], 'colours travel');
    assert.ok(moved.sets.every((s) => typeof s.color === 'string'), 'every shown colour is stored by the first move');
    assert.equal(O.moveSet(config, order, 1, 1), null);
    assert.equal(O.moveSet(config, order, 1, 9), null);
    assert.deepEqual(O.moveSet({ sets }, [0, 1, 2, 3], 0, 2).sets.map((s) => s.source.key), ['c1', 'c2', 'c0', 'c3']);
});

test('choosing a rule: the sets stay, colours are stored; Manual writes the order shown', () => {
    const sets = setsOf(3, [{ color: '#123456' }]);
    const byCells = O.chooseSetRule({ mode: 'upset', sets }, 'size', [0, 1, 2]);
    assert.deepEqual(byCells.setOrder, { by: 'size' });
    assert.deepEqual(byCells.sets.map((s) => s.source.key), ['c0', 'c1', 'c2']);
    assert.deepEqual(C.setColours(byCells.sets), C.setColours(sets));
    const manual = O.chooseSetRule(byCells, null, [2, 0, 1]);
    assert.equal(manual.setOrder, undefined);
    assert.deepEqual(manual.sets.map((s) => s.source.key), ['c2', 'c0', 'c1']);
});

test('Reverse: under a rule it toggles the flag; under Manual it reverses the array', () => {
    const sets = setsOf(3);
    const rule = O.reverseSets({ sets, setOrder: { by: 'name' } }, [0, 1, 2]);
    assert.deepEqual(rule.setOrder, { by: 'name', reverse: true });
    assert.deepEqual(rule.sets.map((s) => s.source.key), ['c0', 'c1', 'c2'], 'the array is not touched');
    assert.deepEqual(O.reverseSets(rule, [2, 1, 0]).setOrder, { by: 'name' });
    const manual = O.reverseSets({ sets }, [0, 1, 2]);
    assert.deepEqual(manual.sets.map((s) => s.source.key), ['c2', 'c1', 'c0']);
    assert.equal(manual.setOrder, undefined);
});

// ------------------------------------------------------------------ colours

test('a set gets its colour when it is added: the first default colour no set shows', () => {
    assert.equal(C.nextSetColour([]), C.defaultSetColour(0));
    const three = setsOf(3);
    assert.equal(C.nextSetColour(three), C.defaultSetColour(3), 'sets with no colour show the default of their place');
    // the first set goes: the next one takes the freed colour, never one a set shows
    const two = C.pinSetColours(three).slice(1);
    assert.equal(C.nextSetColour(two), C.defaultSetColour(0));
    // a picked colour that is also a default is taken
    assert.equal(C.nextSetColour([{ color: C.defaultSetColour(0).toLowerCase() }]), C.defaultSetColour(1));
    const sixteen = C.pinSetColours(setsOf(16));
    assert.equal(sixteen.length, 16);
    assert.equal(new Set(C.setColours(sixteen)).size, 16);
});

test('pinning stores every shown colour once and changes none of them; a picked colour is kept', () => {
    const sets = setsOf(4, [{}, { color: '#abcdef' }]);
    const shown = C.setColours(sets);
    const pinned = C.pinSetColours(sets);
    assert.deepEqual(C.setColours(pinned), shown);
    assert.ok(pinned.every((s) => typeof s.color === 'string'));
    assert.equal(pinned[1], sets[1], 'a set with a colour is the same object');
    assert.deepEqual(C.setColours([...pinned].reverse()), [...shown].reverse(), 'then no permutation recolours a set');
});

// ------------------------------------------------------------------ old links

test('a 0.9.4 config draws exactly as before: the SetPlot and the figure of stored plots are unchanged', () => {
    const golden = JSON.parse(fs.readFileSync(new URL('../data/golden/set_plot_0_9_4.json', import.meta.url), 'utf8'));
    for (const [name, g] of Object.entries(golden)) {
        const { config, k, seed, names } = g;
        const r = rng(seed);
        const counts = new Float64Array(2 ** k);
        for (let c = 0; c < 800; c++) { let at = 0; for (let s = 0; s < k; s++) at = at * 2 + (r() < 0.4 ? 0 : 1); counts[at] += 1; }
        const axes = Array.from({ length: k }, () => ({ kind: 'member', levels: ['@in', '@out'], n_outside: [0, 0] }));
        const grid = M.readGrid({ reply: { n_shown: 800, n_counted: 800, axes }, counts, measures: null });
        const table = M.countTable(config, grid, config.sets.map((_, i) => ({ input: 'sets', set: i })));
        const plot = S.setPlotModel(config, table, { names });
        const plain = JSON.parse(JSON.stringify(plot));
        delete plain.order;
        assert.deepEqual(plain, g.plot, `${name}: the SetPlot`);
        // the set-size bars of an UpSet gained their numbers, a hover with the share and room on their axis (0.9.4 polish): everything else is as it was
        const figure = JSON.parse(JSON.stringify(D.buildFigure(plot, PLOT_PALETTES.light, {})));
        const bars = figure.data.find((t) => t.name === 'set sizes');
        if (bars) { for (const key of ['text', 'textposition', 'cliponaxis', 'textfont', 'hovertext']) delete bars[key]; for (const key of ['range', 'autorange']) delete figure.layout.xaxis2[key]; }
        const was = JSON.parse(JSON.stringify(g.figure));
        const wasBars = was.data.find((t) => t.name === 'set sizes');
        if (wasBars) { delete wasBars.hovertext; for (const key of ['range', 'autorange']) delete was.layout.xaxis2[key]; }
        assert.deepEqual(figure, was, `${name}: the figure`);
    }
});

test('a link with a sort 0.9.4 does not know reads as By cells there: sort sets falls back, the stored keys pass through the normaliser', () => {
    const config = M.normalizeCountPlot({ version: 1, mode: 'upset', sets: setsOf(2), sort: 'sets', sortReverse: true, setOrder: { by: 'size', reverse: true } }).config;
    assert.equal(config.sort, 'sets');
    assert.equal(config.sortReverse, true);
    assert.deepEqual(config.setOrder, { by: 'size', reverse: true });
});

// ------------------------------------------------------------------ the request

test('a move asks the server nothing: the grid request and its key are the same for every order of the sets', () => {
    const ctx = { isNumeric: () => false, levelCount: () => 2, memberFor: S.memberOnWire };
    const sets = [
        { source: { type: 'obs', key: 'cell_type' }, member: { levels: ['c:T cell'] } },
        { source: { type: 'obs', key: 'pseudotime' }, member: { op: '>', value: 0.5 } },
        { source: { type: 'table', key: 't' } },
        { source: { type: 'obs', key: 'is_doublet' }, member: { levels: ['c:true'] } }
    ];
    const plan = (list, extra = {}) => M.planGrid({ version: 1, mode: 'upset', sets: list, ...extra }, ctx);
    const base = plan(sets);
    assert.equal(base.state, 'ready');
    for (const perm of [[3, 2, 1, 0], [1, 0, 3, 2], [2, 3, 0, 1]]) {
        const moved = plan(perm.map((i) => sets[i]));
        assert.equal(moved.key, base.key, `key ${perm}`);
        assert.deepEqual(moved.request, base.request, `request ${perm}`);
        // each axis still names its own set, so the table is read back in the order of the list
        assert.deepEqual(moved.inputs.map((x) => moved.request.partitionings[moved.inputs.indexOf(x)].source.key), moved.inputs.map((x) => perm.map((i) => sets[i])[x.set].source.key));
    }
    assert.equal(plan(sets, { setOrder: { by: 'name' }, sortReverse: true, sort: 'sets' }).key, base.key, 'a rule, Reverse and the bar order are display fields');
});

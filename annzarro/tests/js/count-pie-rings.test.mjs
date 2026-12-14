/**
 * The pie of several rings (panels/cell-count/draw-rings.js): one pie trace per ring, nested by their domains and holes; one node a
 * slice, its label unique; the colours of the factors; the numbers and names at the middle of each band, thinned by arc length; the
 * hover; the legend by ring; the groups ring and the gap before it; the plotted table's rows.
 *
 * Run:  node --test annzarro/tests/js/count-pie-rings.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });
const M = await import('../../../static/js/utils/count-plot-model.js');
const D = await import('../../../static/js/panels/cell-count/draw.js');
const K = await import('../../../static/js/panels/cell-count/controls-model.js');
const F = await import('../../../static/js/utils/grouping-factors.js');
const H = await import('../../../static/js/utils/factor-hierarchy.js');
const { normalizeGrouping } = await import('../../../static/js/utils/cell-grouping.js');
const { groupLevelId } = await import('../../../static/js/utils/level-id.js');
const { VOCABULARY } = await import('../../../static/js/utils/vocabulary.js');
const { PLOT_PALETTES } = await import('../../../static/js/utils/plot-theme.js');
const S = await import('../../../static/js/panels/plot-utilities/options-schema.js');
const P = await import('../../../static/js/panels/plot-utilities/plot-style.js');
await import('../../../static/js/panels/cell-count/options.js');

const THEME = PLOT_PALETTES.light;
const WORDS = { count: 'Cells', fill: '%', hoverCount: 'Cells', hoverShare: 'Fraction', share: () => '', measure: (stat) => `Mean of ${stat}`, slices: VOCABULARY.countPlot.slices };
const part = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });
const RECIPE = normalizeGrouping({ partitionings: [part('cell_type'), part('condition')] }).recipe;
const READING = {
    partitionings: [
        { levels: ['c:A', 'c:B', 'c:C'], colors: { 'c:A': '#e41a1c', 'c:B': '#377eb8', 'c:C': '#4daf4a' } },
        { levels: ['c:ctl', 'c:trt'], colors: { 'c:ctl': '#ff7f00', 'c:trt': '#984ea3' } }
    ]
};
const TITLES = (s) => (s.key === 'cell_type' ? 'Cell type' : 'Condition');
const KEYS = [['c:A', 'c:ctl'], ['c:A', 'c:trt'], ['c:B', 'c:ctl'], ['c:B', 'c:trt'], ['c:C', 'c:ctl']];
const COUNTS = [10, 20, 30, 5, 7];
const GROUP_COLOURS = ['#111111', '#222222', '#333333', '#444444', '#555555'];

/** A count plot of a grouping on Slices: the reply's axis carries the grouping's names, colours, order and factors, as the seam gives it. */
function make({ rings = { by: 'factors' }, extra = {}, keys = KEYS, counts = COUNTS, special = [], factors, order, measured = false } = {}) {
    const views = factors || F.factorViews(RECIPE, READING, { titleOf: TITLES });
    const all = [...keys.map((k) => groupLevelId(k)), ...special.map((s) => s.id)];
    const names = Object.fromEntries(keys.map((k) => [groupLevelId(k), k.map((x) => x.slice(2)).join(', ')]));
    const colors = Object.fromEntries(keys.map((k, i) => [groupLevelId(k), GROUP_COLOURS[i % 5]]));
    const config = M.normalizeCountPlot({ version: 1, mode: 'pie', x: { source: { type: 'cell-group', key: 'g1' } }, rings, ...extra }).config;
    const axis = { levels: all, n_outside: [0, 0], names, colors, order: order || all, factors: views };
    const reply = { reply: { n_counted: 1000, n_shown: 1000, axes: [axis] }, counts: [...counts, ...special.map((s) => s.n)],
        measures: measured ? [...counts, ...special.map((s) => s.n)].map((n) => [n, 2 * n, 4 * n, n, 2 * n]) : null };
    const table = M.countTable(config, M.readGrid(reply), [{ input: 'x' }]);
    const opts = { options: K.drawOptions(config), words: WORDS, inputNames: { x: 'Cell types by condition' }, palette: ['#111111'], theme: THEME, titleOf: () => undefined };
    return { config, table, opts, figure: () => D.countFigure(config, table, { ...opts, options: K.drawOptions(config) }) };
}
const pies = (f) => f.data.filter((t) => t.type === 'pie');
const notes = (f) => (f.layout.annotations || []).filter((a) => a.name === 'pie-label');
const legendNames = (f) => f.data.filter((t) => t.type === 'scatter' && t.showlegend === true).map((t) => t.name);

test('rings are not drawn unless the config asks for them: the single pie is the same figure', () => {
    const plain = make({ rings: null });
    const f = plain.figure();
    assert.equal(pies(f).length, 1);
    assert.equal(pies(f)[0].labels.length, 5);
    assert.equal(make({ rings: { by: 'nonsense' } }).figure().data.filter((t) => t.type === 'pie').length, 1);
});

test('one pie per ring, nested by their domains and holes as ringRadii has them, every ring the same total', () => {
    const f = make().figure();
    const rings = pies(f);
    assert.equal(rings.length, 2);
    const radii = H.ringRadii(2, {});
    rings.forEach((t, k) => {
        const [inner, outer] = radii[k];
        assert.deepEqual(t.domain, { x: [0.5 - outer / 2, 0.5 + outer / 2], y: [0.5 - outer / 2, 0.5 + outer / 2] });
        assert.ok(Math.abs(t.hole - inner / outer) < 1e-12);
        assert.equal(t.sort, false);
        assert.equal(t.direction, 'clockwise');
        assert.equal(t.rotation, 0);
        assert.equal(t.showlegend, false);
        assert.equal(t.textinfo, 'none');
        assert.equal(t.hoverinfo, 'text');
        assert.deepEqual(t.marker.line, { color: THEME.bgColor, width: 1 }, 'the thin gap between slices and rings');
    });
    assert.deepEqual(rings.map((t) => t.values.reduce((a, b) => a + b, 0)), [72, 72]);
    assert.deepEqual(rings[0].values, [30, 35, 7]);
    assert.deepEqual(rings[1].values, [10, 20, 30, 5, 7]);
});

test('the labels are unique although a level repeats under several parents (Plotly sums slices that share a label)', () => {
    const rings = pies(make().figure());
    for (const t of rings) assert.equal(new Set(t.labels).size, t.labels.length);
    assert.ok(rings[1].labels.every((l) => typeof l === 'string'));
});

test('every ring takes its factor\'s colours; reserved levels, collected nodes and whole-depth sectors are grey', () => {
    const grey = THEME.notInTableColor;
    const f = make({ special: [{ id: groupLevelId(['@small']), n: 3 }, { id: '@other', n: 4 }] }).figure();
    const [core, outer] = pies(f);
    assert.deepEqual(core.marker.colors.slice(0, 3), ['#e41a1c', '#377eb8', '#4daf4a']);
    assert.deepEqual(outer.marker.colors.slice(0, 5), ['#ff7f00', '#984ea3', '#ff7f00', '#984ea3', '#ff7f00'], 'ctl and trt keep one colour under every parent');
    assert.deepEqual(core.marker.colors.slice(3), [grey, grey]);
    assert.deepEqual(outer.marker.colors.slice(5), [grey, grey]);
});

test('Names and Numbers sit at the middle of each ring\'s band, thinned by arc length; a ring\'s whole-depth sector prints once, outside', () => {
    const m = make({ extra: { labels: 'count', names: true }, special: [{ id: groupLevelId(['@small']), n: 1 }], counts: [100, 200, 300, 50, 70] });
    const f = m.figure();
    const radius = (a) => Math.hypot(a.x, a.y);
    const near = (a, b) => Math.abs(a - b) < 1e-9;
    const got = notes(f).map((a) => [Math.round(radius(a) * 1e6) / 1e6, a.text]);
    // the core has no hole: it prints at 0.75 of its own radius (0.5); the outer band's middle is 0.75
    assert.ok(got.some(([r, t]) => near(r, 0.375) && t === 'A<br>300'), JSON.stringify(got));
    assert.ok(got.some(([r, t]) => near(r, 0.75) && t === 'ctl<br>100'), JSON.stringify(got));
    // 1 cell of 721: under the arc rule nowhere: no note for it
    assert.equal(got.some(([, t]) => /Small/i.test(t) || t.endsWith('<br>1')), false);
    // a sector prints on the last ring only
    const big = make({ extra: { labels: 'count' }, special: [{ id: '@other', n: 400 }], counts: [100, 200, 300, 50, 70] });
    const bigNotes = notes(big.figure()).map((a) => [radius(a), a.text]);
    assert.equal(bigNotes.filter(([, t]) => t === '400').length, 1, 'once');
    assert.ok(near(bigNotes.find(([, t]) => t === '400')[0], 0.75), 'on the outer ring');
});

test('a node that is an arc too short for its ring is left to its hover, an inner ring needing a larger share than the outer', () => {
    const m = make({ extra: { labels: 'count' }, counts: [1000, 1000, 1000, 1000, 40] });
    const text = notes(m.figure()).map((a) => a.text);
    // the 40 of 4040 is 1%: 0.01 * 0.75 < 0.0225 on the outer ring; C, the whole 40, is 1% on the core ring too
    assert.equal(text.includes('40'), false);
    assert.ok(text.includes('2,000') || text.includes('2000'));
});

test('a thin band prints one line: the name when names are on, else the number; a wide band, both', () => {
    const rings = { by: 'factors', groups: true, ratio: 0.25 };
    const radii = H.ringRadii(3, { ratio: 0.25, gap: 0.03 });
    assert.ok(radii[2][1] - radii[2][0] < 0.16 && radii[1][1] - radii[1][0] >= 0.16);
    const radiusOf = (a) => Math.hypot(a.x, a.y);
    const inBand = (f, k) => notes(f).filter((a) => radiusOf(a) > radii[k][0] && radiusOf(a) < radii[k][1]);
    const both = make({ rings, extra: { labels: 'count', names: true } }).figure();
    assert.ok(inBand(both, 2).every((a) => !a.text.includes('<br>')), 'a thin band: no label, or one line');
    assert.ok(inBand(both, 1).some((a) => a.text.includes('<br>')), 'a wide band: name and number');
    const numbers = make({ rings, extra: { labels: 'count' } }).figure();
    assert.ok(inBand(numbers, 1).length > 0);
});

test('the hover: each ring\'s level in the strips\' "Title: level" form, the cells, the fraction, and the share of the parent from ring 2 on', () => {
    const [core, outer] = pies(make().figure()).map((t) => t.hovertext);
    assert.equal(core[0], 'Cell type: A<br>Cells: 30<br>Fraction: 0.417');
    assert.equal(outer[1], 'Cell type: A<br>Condition: trt<br>Cells: 20<br>Fraction: 0.278<br>Fraction of A: 0.667');
});

test('the hover has the statistic when one is stored, summed from the nodes\' moments', () => {
    const m = make({ measured: true, extra: { measure: { source: { type: 'obs', key: 'depth' }, stat: 'mean' }, labels: 'measure' } });
    const [core, outer] = pies(m.figure());
    assert.ok(core.hovertext.every((t) => t.endsWith('<br>Mean of mean: 2')), core.hovertext[0]);
    assert.ok(outer.hovertext[1].endsWith('Fraction of A: 0.667<br>Mean of mean: 2'));
    // and the label of a node is the statistic of its own moments
    assert.ok(notes(m.figure()).every((a) => a.text === '2'));
    const plain = make({ extra: { measure: { source: { type: 'obs', key: 'depth' }, stat: 'mean' } } });
    assert.ok(!pies(plain.figure())[0].hovertext[0].includes('Mean of'), 'no block of moments, no line');
});

test('the legend: one section per ring, a bold heading then the levels some node has, in the factor\'s order; pies list none', () => {
    const f = make().figure();
    assert.deepEqual(legendNames(f), ['<b>Cell type</b>', 'A', 'B', 'C', '<b>Condition</b>', 'ctl', 'trt']);
    assert.ok(pies(f).every((t) => t.showlegend === false));
    assert.equal(f.layout.showlegend, true);
    assert.equal(f.layout.legend.itemclick, false);
    assert.equal(f.layout.legend.itemdoubleclick, false);
    const entries = f.data.filter((t) => t.type === 'scatter' && t.showlegend === true);
    assert.equal(new Set(entries.map((t) => t.legendgroup)).size, entries.length, 'each entry has a group of its own');
    assert.ok(entries.every((t) => /^az-ring:\d+:/.test(t.legendgroup)));
    assert.equal(entries[1].marker.color, '#e41a1c');
    assert.equal(entries[0].marker.color, 'rgba(0,0,0,0)', 'a heading has no mark');
    // only the levels a drawn node has
    const some = make({ keys: KEYS.slice(0, 2), counts: [10, 20] }).figure();
    assert.deepEqual(legendNames(some), ['<b>Cell type</b>', 'A', '<b>Condition</b>', 'ctl', 'trt']);
});

test('Ring legends off leaves the outermost ring\'s entries, without a heading', () => {
    const f = make({ rings: { by: 'factors', legend: false } }).figure();
    assert.deepEqual(legendNames(f), ['ctl', 'trt']);
});

test('the table is not collapsed to its 12 largest levels in rings, and is in groups mode', () => {
    const keys = Array.from({ length: 15 }, (_, i) => ['c:A', `c:s${i}`]);
    const counts = keys.map((_, i) => 100 - i);
    const views = [F.factorViews(RECIPE, READING, { titleOf: TITLES })[0], { ...F.factorViews(RECIPE, READING, { titleOf: TITLES })[1], levels: keys.map((k) => k[1]), ordered: keys.map((k) => k[1]) }];
    const rings = make({ keys, counts, factors: views });
    assert.equal(rings.table.axes[0].levels.length, 15);
    const single = make({ keys, counts, factors: views, rings: null });
    assert.equal(single.table.axes[0].levels.length, 13, '12 and the collected one');
    // the figure collects the ring's children per parent: 12 and one other
    const outer = pies(rings.figure())[1];
    assert.equal(outer.values.length, 13);
    assert.equal(outer.hovertext.at(-1).startsWith('Cell type: A<br>Condition: other (3 levels)'), true, outer.hovertext.at(-1));
});

test('a grouping of one factor, and a column on Slices, draw the pie they always drew', () => {
    const one = F.factorViews(normalizeGrouping({ partitionings: [part('cell_type')] }).recipe, READING, { titleOf: TITLES });
    const m = make({ factors: one });
    assert.equal(pies(m.figure()).length, 1);
    const column = make({ factors: undefined });
    column.table.axes[0].info.factors = undefined;
    assert.equal(pies(D.countFigure(column.config, column.table, column.opts)).length, 1);
});

test('the groups ring: outside the factor rings, in the groups\' colours and names, its hole after the gap', () => {
    const m = make({ rings: { by: 'factors', groups: true }, extra: { labels: 'count', names: true } });
    const f = m.figure();
    const rings = pies(f);
    assert.equal(rings.length, 3);
    const radii = H.ringRadii(3, { gap: 0.03 });
    rings.forEach((t, k) => {
        const [inner, outer] = radii[k];
        assert.ok(Math.abs(t.hole - inner / outer) < 1e-12, `ring ${k}`);
        assert.ok(Math.abs(t.domain.x[1] - t.domain.x[0] - outer) < 1e-12);
    });
    assert.deepEqual(rings[2].marker.colors, GROUP_COLOURS);
    assert.deepEqual(rings[2].values, COUNTS);
    assert.equal(rings[2].hovertext[1].split('<br>')[0], 'Cell types by condition: A, trt');
    assert.ok(rings[2].hovertext[1].includes('Condition: trt'));
    // names only where the arcs repeat the ring inside: the number is printed once, on the factor ring
    const outerNotes = notes(f).filter((a) => Math.hypot(a.x, a.y) > 0.8);
    assert.ok(outerNotes.length > 0);
    assert.ok(outerNotes.every((a) => !/\d/.test(a.text.replace(/[A-Za-z, ]/g, '')) || !a.text.includes('<br>')), JSON.stringify(outerNotes.map((a) => a.text)));
    // the legend's last section is the groups, headed by the grouping's title
    assert.deepEqual(legendNames(f).slice(-6), ['<b>Cell types by condition</b>', 'A, ctl', 'A, trt', 'B, ctl', 'B, trt', 'C, ctl']);
    // no gap: the ring starts where the one inside ends
    const closed = make({ rings: { by: 'factors', groups: true, gap: 0 } }).figure();
    const [i2, o2] = H.ringRadii(3, {}).at(-1);
    assert.ok(Math.abs(pies(closed)[2].hole - i2 / o2) < 1e-12);
});

test('Hole and Hole size and Ring widths act on every ring', () => {
    const f = make({ extra: { ring: true, hole: 30 }, rings: { by: 'factors', ratio: 2 } }).figure();
    const radii = H.ringRadii(2, { hole: true, holeSize: 0.3, ratio: 2 });
    pies(f).forEach((t, k) => {
        assert.ok(Math.abs(t.hole - radii[k][0] / radii[k][1]) < 1e-12);
        assert.ok(Math.abs(t.domain.x[1] - t.domain.x[0] - radii[k][1]) < 1e-12);
    });
});

test('the rows of the plotted table in rings: one per node of the outer ring, a column per ring, then the cells and the fraction', () => {
    const m = make();
    const rows = D.countRows(m.config, m.table, { ...m.opts, headers: { count: 'Cells', share: 'Fraction' } });
    assert.deepEqual(rows[0], ['Cell type', 'Condition', 'Cells', 'Fraction']);
    assert.deepEqual(rows[1], ['A', 'ctl', 10, 10 / 72]);
    assert.equal(rows.length, 6);
    const withGroups = make({ rings: { by: 'factors', groups: true } });
    const g = D.countRows(withGroups.config, withGroups.table, { ...withGroups.opts, headers: { count: 'Cells', share: 'Fraction' } });
    assert.deepEqual(g[0], ['Cell type', 'Condition', 'Cell types by condition', 'Cells', 'Fraction']);
    assert.deepEqual(g[2], ['A', 'trt', 'A, trt', 20, 20 / 72]);
    // a sector has its name in the first column it exists in
    const sector = make({ special: [{ id: '@other', n: 4 }] });
    const s = D.countRows(sector.config, sector.table, { ...sector.opts, headers: { count: 'Cells', share: 'Fraction' } });
    assert.deepEqual(s.at(-1).slice(1), ['', 4, 4 / 76]);
    assert.ok(s.at(-1)[0].length > 0, 'its name in the first column');
});

// --- the legend through the count plot's own legend (plot-style.js countLegend) -------------------------------------------------------

const styled = (figure, look) => P.applyPlotStyle(figure, S.resolveStyle({ look }, 'cell-count'), 'cell-count');
const listed = (f) => f.data.filter((t) => t.type === 'scatter' && t.showlegend !== false && typeof t.name === 'string' && t.name !== '');

test('the count plot\'s legend keeps the headings: plain, capped and in columns', () => {
    const plain = styled(make().figure(), {});
    assert.deepEqual(listed(plain).map((t) => t.name), ['<b>Cell type</b>', 'A', 'B', 'C', '<b>Condition</b>', 'ctl', 'trt']);
    assert.equal(plain.legendShown.proxies, false, 'the figure\'s own entries, no proxies');
    const capped = styled(make().figure(), { legendMax: 4 });
    assert.deepEqual(listed(capped).map((t) => t.name), ['<b>Cell type</b>', 'A', 'B', 'C', '+ 3 more']);
    assert.ok(listed(capped).every((t) => t.meta === 'az-legend'), 'proxies');
    const columns = styled(make().figure(), { legendColumns: 2 });
    assert.deepEqual(listed(columns).map((t) => t.name).slice(0, 5), ['<b>Cell type</b>', 'A', 'B', 'C', '<b>Condition</b>']);
    assert.equal(columns.legendShown.shown, 7);
    assert.equal(styled(make().figure(), { showLegend: false }).layout.showlegend, false);
});

test('a pie with no legend of its own is not the legend\'s pie: the single pie still is', () => {
    const single = styled(make({ rings: null }).figure(), { legendMax: 3 });
    assert.deepEqual(listed(single).map((t) => t.name), ['A, ctl', 'A, trt', 'B, ctl', '+ 2 more']);
});

test('Hole size acts on the single pie too: its hole, and its numbers at the middle of the ring', () => {
    const m = make({ rings: null, extra: { ring: true, hole: 30, labels: 'count' } });
    const f = m.figure();
    assert.equal(pies(f)[0].hole, 0.3);
    assert.ok(notes(f).every((a) => Math.abs(Math.hypot(a.x, a.y) - 0.65) < 1e-9), 'the middle of 0.3 to 1');
    const plain = make({ rings: null, extra: { ring: true, labels: 'count' } }).figure();
    assert.equal(pies(plain)[0].hole, 0.5);
    assert.ok(notes(plain).every((a) => Math.abs(Math.hypot(a.x, a.y) - 0.75) < 1e-9), 'today\'s 0.75 at the default');
});

// --- a name fits its slice, and never leaves the plot ------------------------------------------------------------------------------

const CHAR = 6.6 / 180;       // a character's width in radii at the reference radius draw-rings.js reads without a plot size
const textWidth = (text) => text.split('<br>').map((t) => t.length).reduce((a, b) => Math.max(a, b), 0) * CHAR;

test('a long name on a narrow slice is cut with an ellipsis or dropped, and no label crosses the plot area', () => {
    const keys = [['c:A', 'c:ctl'], ['c:A', 'c:trt'], ['c:B', 'c:ctl'], ['c:B', 'c:trt'], ['c:C', 'c:ctl']];
    const m = make({ keys, counts: [400, 60, 300, 70, 55], rings: { by: 'factors', groups: true }, extra: { labels: 'count', names: true } });
    const long = 'Monocyte | treated with a very long description';
    for (const id of Object.keys(m.table.axes[0].info.names)) m.table.axes[0].info.names[id] = long;
    const f = D.countFigure(m.config, m.table, m.opts);
    const all = notes(f);
    assert.ok(all.length > 0);
    for (const a of all) {
        assert.ok(Math.abs(a.x) + textWidth(a.text) / 2 <= 1 + 1e-9, `inside the plot: ${a.text} at ${a.x}`);
    }
    const names = all.map((a) => a.text.split('<br>')[0]).filter((t) => /Monocyte/.test(t));
    assert.ok(names.every((t) => t.length < long.length), 'cut');
    assert.ok(names.some((t) => t.endsWith('…')), 'with an ellipsis');
    // the narrow slices (55 and 60 cells of 885) cannot hold a name: it is left to the hover
    const narrow = pies(f)[2].hovertext.filter((h) => /Cells: (55|60)</.test(h));
    assert.equal(narrow.length, 2);
    assert.ok(narrow.every((h) => h.includes(long)), 'the hover keeps the whole name');
    const wide = all.filter((a) => /400|300/.test(a.text) || a.text.includes('Monocyte'));
    assert.ok(wide.length > 0);
});

test('a short name that fits is printed whole', () => {
    const f = make({ extra: { labels: 'count', names: true } }).figure();
    assert.ok(notes(f).some((a) => a.text === 'A<br>30'));
});

test('the plot\'s size sets how much a name may take: the same figure in a small plot cuts more', () => {
    const m = make({ extra: { labels: 'count', names: true }, rings: { by: 'factors', groups: true } });
    const widest = (size) => notes(D.countFigure(m.config, m.table, { ...m.opts, size })).map((a) => (a.text.split('<br>')[0] || '').length).reduce((a, b) => Math.max(a, b), 0);
    assert.ok(widest([1000, 900]) >= widest([380, 380]));
    const long = Object.fromEntries(Object.keys(m.table.axes[0].info.names).map((id) => [id, 'a very long group name indeed']));
    m.table.axes[0].info.names = long;
    const text = (size) => notes(D.countFigure(m.config, m.table, { ...m.opts, size })).map((a) => a.text.split('<br>')[0]).join('|').length;
    assert.ok(text([1000, 900]) > text([300, 300]));
});

// --- no label crosses its slice or another label, at any size ---------------------------------------------------------------------

const FIT = await import('../../../static/js/panels/cell-count/label-fit.js');

/** Each note's box in radii, the node it labels (by its angle and ring) and that node's sector, found from the figure alone. */
function placed(f, size, ringsOpt, fontPx = 12) {
    const rpx = FIT.radiusPx(size, f.data.filter((t) => t.type === 'scatter' && t.showlegend === true).map((t) => t.name), fontPx);
    const radii = H.ringRadii(pies(f).length, { gap: ringsOpt.groups ? 0.03 : 0 });
    return notes(f).map((a) => {
        const r = Math.hypot(a.x, a.y);
        const k = radii.findIndex(([i, o]) => r > i && r < o);
        const turn = (Math.atan2(a.x, a.y) + 2 * Math.PI) % (2 * Math.PI);
        const values = pies(f)[k].values;
        const total = values.reduce((s, v) => s + v, 0);
        let run = 0;
        let sector = null;
        for (const v of values) {
            const a0 = (run / total) * 2 * Math.PI;
            const a1 = ((run + v) / total) * 2 * Math.PI;
            if (turn >= a0 && turn <= a1) sector = [a0, a1];
            run += v;
        }
        const lines = a.text.split('<br>');
        const w = lines.map((t) => FIT.textPx(t, fontPx)).reduce((x, y) => Math.max(x, y), 0) / rpx;
        const h = (lines.length * FIT.lineHeight(fontPx)) / rpx;
        return { x: a.x, y: a.y, w, h, sector, inner: radii[k][0], outer: radii[k][1], text: a.text };
    });
}
const corners = (b) => [[-1, -1], [1, -1], [-1, 1], [1, 1], [0, -1], [0, 1], [-1, 0], [1, 0]].map(([sx, sy]) => [b.x + (sx * b.w) / 2, b.y + (sy * b.h) / 2]);

test('at a small size and a large one, every label box lies inside its slice and no two label boxes meet', () => {
    const base = { keys: [['c:A', 'c:ctl'], ['c:A', 'c:trt'], ['c:B', 'c:ctl'], ['c:B', 'c:trt'], ['c:C', 'c:ctl']], counts: [500, 239, 300, 138, 63] };
    for (const size of [[498, 365], [750, 730], [440, 420]]) {
        const m = make({ ...base, rings: { by: 'factors', groups: true }, extra: { labels: 'count', names: true } });
        for (const id of Object.keys(m.table.axes[0].info.names)) m.table.axes[0].info.names[id] += ' | treated';
        const f = D.countFigure(m.config, m.table, { ...m.opts, size });
        const boxes = placed(f, size, { groups: true });
        assert.ok(boxes.length > 0, `some labels at ${size}`);
        for (const b of boxes) {
            for (const [x, y] of corners(b)) {
                const r = Math.hypot(x, y);
                assert.ok(r >= b.inner && r <= b.outer, `${b.text} at ${size}: radius ${r.toFixed(3)} outside ${b.inner.toFixed(3)} to ${b.outer.toFixed(3)}`);
                const ang = (Math.atan2(x, y) + 2 * Math.PI) % (2 * Math.PI);
                assert.ok(ang >= b.sector[0] - 1e-9 && ang <= b.sector[1] + 1e-9, `${b.text} at ${size}: crosses its slice's boundary`);
            }
        }
        for (let i = 0; i < boxes.length; i++) {
            for (let j = i + 1; j < boxes.length; j++) {
                const [p, q] = [boxes[i], boxes[j]];
                const apart = Math.abs(p.x - q.x) >= (p.w + q.w) / 2 || Math.abs(p.y - q.y) >= (p.h + q.h) / 2;
                assert.ok(apart, `"${p.text}" and "${q.text}" overlap at ${size}`);
            }
        }
    }
});

test('a label that cannot fit is dropped, the number before the name only when the name fits alone', () => {
    const m = make({ counts: [500, 239, 300, 138, 6], extra: { labels: 'count', names: true } });
    const f = D.countFigure(m.config, m.table, { ...m.opts, size: [320, 320] });
    assert.ok(notes(f).every((a) => a.text.length > 0));
    assert.ok(!notes(f).some((a) => /(^|<br>)6$/.test(a.text)), 'the slice of 6 cells of 1,183 has no room for anything');
});

// --- one label radius for each ring, searched across its band; the plot's font size --------------------------------------------------

test('a large core wedge keeps its name and number at 750 by 730 (the ring takes the label radius that fits the most)', () => {
    const views = F.factorViews(RECIPE, READING, { titleOf: TITLES }).map((v) => ({ ...v, labelOf: (id) => ({ 'c:A': 'B cell', 'c:B': 'T cell', 'c:C': 'NK cell', 'c:ctl': 'ctrl', 'c:trt': 'treated' })[id] || id }));
    const m = make({ factors: views, counts: [261, 239, 162, 138, 100], rings: { by: 'factors', groups: true }, extra: { labels: 'count', names: true } });
    const f = D.countFigure(m.config, m.table, { ...m.opts, size: [750, 730], fontPx: 12 });
    assert.ok(notes(f).some((a) => a.text === 'B cell<br>500'), notes(f).map((a) => a.text).join(' | '));
    assert.ok(notes(f).some((a) => a.text === 'T cell<br>300'));
    // one radius for each ring: every label of a ring is at the same distance from the centre
    const radii = H.ringRadii(3, { gap: 0.03 });
    radii.forEach(([i, o]) => {
        const at = notes(f).map((a) => Math.hypot(a.x, a.y)).filter((r) => r > i && r < o);
        assert.ok(at.every((r) => Math.abs(r - at[0]) < 1e-9), 'one radius');
    });
    // the core without a hole is searched from 0.35 to 0.8 of its radius
    const core = notes(f).map((a) => Math.hypot(a.x, a.y)).filter((r) => r < radii[0][1]);
    assert.ok(core[0] >= 0.35 * radii[0][1] - 1e-9 && core[0] <= 0.8 * radii[0][1] + 1e-9);
});

test('Font size 16 fits fewer labels than 12, and none of either crosses its slice or another label', () => {
    const m = make({ counts: [400, 239, 200, 138, 100], rings: { by: 'factors', groups: true }, extra: { labels: 'count', names: true } });
    for (const id of Object.keys(m.table.axes[0].info.names)) m.table.axes[0].info.names[id] += ' | treated';
    const size = [560, 500];
    const at = (fontPx) => D.countFigure(m.config, m.table, { ...m.opts, size, fontPx });
    const [small, large] = [at(12), at(16)];
    const count = (f) => notes(f).reduce((n, a) => n + a.text.split('<br>').length, 0);
    assert.ok(count(large) < count(small), `${count(large)} vs ${count(small)}`);
    for (const [f, fontPx] of [[small, 12], [large, 16]]) {
        const boxes = placed(f, size, { groups: true }, fontPx);
        for (const b of boxes) for (const [x, y] of corners(b)) {
            const r = Math.hypot(x, y);
            assert.ok(r >= b.inner && r <= b.outer, `${b.text} at ${fontPx}px leaves its ring`);
            const ang = (Math.atan2(x, y) + 2 * Math.PI) % (2 * Math.PI);
            assert.ok(ang >= b.sector[0] - 1e-9 && ang <= b.sector[1] + 1e-9, `${b.text} at ${fontPx}px crosses its slice`);
        }
        for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
            const [p, q] = [boxes[i], boxes[j]];
            assert.ok(Math.abs(p.x - q.x) >= (p.w + q.w) / 2 || Math.abs(p.y - q.y) >= (p.h + q.h) / 2, `labels overlap at ${fontPx}px`);
        }
    }
});

// --- the default colours continue from ring to ring ---------------------------------------------------------------------------------------

const DEFAULT = (await import('../../../static/js/panels/plot-utilities/colors.js')).groupColours(64);
const READING_DEFAULT = {
    partitionings: [{ levels: ['c:A', 'c:B', 'c:C'] }, { levels: ['c:ctl', 'c:trt'] }]
};
const defaultViews = (extra = {}) => F.factorViews(RECIPE, { ...READING_DEFAULT, ...extra }, { titleOf: TITLES });
const ringColourOf = (f, k) => pies(f)[k].marker.colors;

test('two rings on the default palette share no colour: the second starts where the first stopped', () => {
    const f = make({ factors: defaultViews() }).figure();
    const [core, outer] = [ringColourOf(f, 0), ringColourOf(f, 1)];
    assert.deepEqual(core, [DEFAULT[0], DEFAULT[1], DEFAULT[2]]);
    assert.deepEqual(outer.slice(0, 2), [DEFAULT[3], DEFAULT[4]], 'after the 3 steps of the ring inside');
    for (const c of outer) assert.equal(core.includes(c), false);
    // the legend's entries read the same colours
    const entries = f.data.filter((t) => t.type === 'scatter' && t.showlegend === true && !/^<b>/.test(t.name));
    assert.deepEqual(entries.map((t) => t.marker.color), [DEFAULT[0], DEFAULT[1], DEFAULT[2], DEFAULT[3], DEFAULT[4]]);
});

test('a ring with a palette, dataset colours or bins keeps its colours and consumes none; an override wins on a shifted ring', () => {
    const own = make({ factors: defaultViews({ partitionings: [{ levels: ['c:A', 'c:B', 'c:C'], colors: { 'c:A': '#e41a1c', 'c:B': '#377eb8', 'c:C': '#4daf4a' } }, { levels: ['c:ctl', 'c:trt'] }] }) }).figure();
    assert.deepEqual(ringColourOf(own, 0), ['#e41a1c', '#377eb8', '#4daf4a'], 'the dataset\'s, as set');
    assert.deepEqual(ringColourOf(own, 1).slice(0, 2), [DEFAULT[0], DEFAULT[1]], 'the ring after it starts at 0: the first consumed nothing');
    const recipe = normalizeGrouping({ partitionings: [part('cell_type'), part('condition', { colors: { overrides: { 'c:trt': '#abcdef' } } })] }).recipe;
    const views = F.factorViews(recipe, READING_DEFAULT, { titleOf: TITLES });
    const over = make({ factors: views }).figure();
    assert.deepEqual(ringColourOf(over, 1).slice(0, 2), [DEFAULT[3], '#abcdef']);
});

test('unticking levels moves no colour: a ring consumes the column\'s steps, not the levels shown', () => {
    const all = defaultViews({ partitionings: [{ levels: ['c:A', 'c:B', 'c:C'], categories: ['c:A', 'c:B', 'c:C', 'c:D'] }, { levels: ['c:ctl', 'c:trt'] }] });
    const few = defaultViews({ partitionings: [{ levels: ['c:A', 'c:C'], categories: ['c:A', 'c:B', 'c:C', 'c:D'] }, { levels: ['c:ctl', 'c:trt'] }] });
    const a = make({ factors: all }).figure();
    const b = make({ factors: few, keys: [['c:A', 'c:ctl'], ['c:A', 'c:trt'], ['c:C', 'c:ctl']], counts: [10, 20, 7] }).figure();
    assert.equal(ringColourOf(a, 1)[0], DEFAULT[4], 'the first ring has 4 steps');
    assert.equal(ringColourOf(b, 1)[0], DEFAULT[4]);
});

test('Groups only and one ring are today\'s colours exactly', () => {
    const one = make({ rings: { by: 'factors', factors: [{ type: 'obs', key: 'condition' }] }, factors: defaultViews() }).figure();
    assert.deepEqual(ringColourOf(one, 0), [DEFAULT[0], DEFAULT[1]], 'a single ring: nothing inside it');
    const single = make({ rings: null, factors: defaultViews() }).figure();
    assert.equal(pies(single).length, 1);
});

test('the groups ring: as set, following a factor, or continuing the default after the last factor ring', () => {
    const m = (extra) => make({ rings: { by: 'factors', groups: true }, factors: defaultViews(), ...extra });
    // rule 4: no rule says otherwise, so the groups ring continues after the 5 steps of the two rings
    const plain = m();
    plain.table.axes[0].info.groupRules = Object.fromEntries(plain.table.axes[0].levels.map((id, i) => [id, { place: i }]));
    plain.table.axes[0].info.colors = {};
    const f = D.countFigure(plain.config, plain.table, plain.opts);
    assert.deepEqual(ringColourOf(f, 2), [DEFAULT[5], DEFAULT[6], DEFAULT[7], DEFAULT[8], DEFAULT[9]]);
    // rule 2: the colour its factor's level has in this figure (the second ring's, shifted)
    const by = m();
    by.table.axes[0].info.groupRules = Object.fromEntries(by.table.axes[0].levels.map((id) => [id, { by: 1 }]));
    const g = D.countFigure(by.config, by.table, by.opts);
    assert.deepEqual(ringColourOf(g, 2), ringColourOf(g, 1), 'the groups ring matches the ring it copies');
    // rule 1 and 3: as set (the table's own colours)
    const set = m();
    const h = D.countFigure(set.config, set.table, set.opts);
    assert.deepEqual(ringColourOf(h, 2), GROUP_COLOURS);
    // the groups ring's legend section reads its slices' colours
    const entries = g.data.filter((t) => t.type === 'scatter' && t.showlegend === true);
    const last = entries.slice(-5).map((t) => t.marker.color);
    assert.deepEqual(last, ringColourOf(g, 2));
});

/**
 * Plot options, clicks and CSV of Box and Violin (slice A4): the Boxes section and its fields, the controls that cannot act greyed
 * with their reason, Gene labels and Group labels on the box axis only, the value axis range from Min and Max, the CSV, and the clicks
 * by arrangement. (The no-dead-control, option-parity and figure-defaults tests cover the four cases of helpers/plot-figures.mjs.)
 *
 * Run:  node --test annzarro/tests/js/cell-gene-box-options.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { fieldsOf, fieldOf, disabledOf, writeField, readField } = await import('./helpers/plot-figures.mjs');
const { boxFigure, boxCsv, boxHover, boxPositions, lowestOf } = await import('../../../static/js/panels/cell-gene/draw-box.js');
const { CLICKS_PART } = await import('../../../static/js/panels/cell-gene/clicks.js');
const { summarize, boxesOf } = await import('../../../static/js/utils/box-summary.js');
const { VOCABULARY } = await import('../../../static/js/utils/vocabulary.js');
const { sectionsOf } = await import('../../../static/js/panels/plot-utilities/options-schema.js');

const CG = 'cell-gene';
const WB = VOCABULARY.cellGene.box.options;
const why = (id, config) => disabledOf(fieldOf(CG, id), config, {}, CG);

test('the Boxes section holds Whiskers, Points, width, opacity, color and, in Violin, the inner box; it sits after Dots', () => {
    const ids = sectionsOf(CG).map((s) => s.id);
    assert.ok(ids.indexOf('panel:box') === ids.indexOf('panel:dots') + 1);
    const fields = fieldsOf(CG).filter((f) => f.section === 'panel:box');
    assert.deepEqual(fields.map((f) => f.id), ['swarmLayout', 'swarmPointSize', 'swarmPointOpacity', 'swarmMedian', 'boxWhiskers', 'boxPoints', 'violinPoints', 'boxWidth', 'boxOpacity', 'boxColor', 'boxMean', 'boxInner']);
    assert.deepEqual(fields.map((f) => f.path), ['box.swarm', 'box.pointSize', 'box.pointOpacity', 'box.median', 'box.whiskers', 'box.points', 'box.violinPoints', 'box.width', 'box.opacity', 'box.color', 'box.mean', 'box.inner']);
    assert.deepEqual(fields.map((f) => f.label), ['Layout', 'Point size', 'Point opacity', 'Median line', 'Whiskers', 'Points', 'Points', 'Box width (fraction of the cell)', 'Fill opacity', 'Box color', 'Mean marker', 'Inner box']);
    assert.deepEqual(fieldOf(CG, 'boxWhiskers').choices, [['tukey', '1.5 × IQR'], ['range', 'Min to max']]);
    assert.deepEqual(fieldOf(CG, 'boxPoints').choices.map((c) => c[1]), ['Outliers', 'All values', 'None']);
    assert.equal(fieldOf(CG, 'valueTitle').label, 'Value axis title');
    assert.equal(fieldOf(CG, 'valueTitle').path, 'titles.value');
    assert.equal(fieldOf(CG, 'groupLegend').label, 'Group legend');
    assert.equal(fieldOf(CG, 'groupLegend').path, 'legend.groups');
});

test('the Boxes fields are shown in Box and Violin only, the inner box in Violin only, Points a field for each, and write the stored keys', () => {
    for (const id of ['boxWhiskers', 'boxWidth', 'boxOpacity', 'boxColor', 'valueTitle', 'groupLegend']) {
        const f = fieldOf(CG, id);
        assert.equal(f.when({ mode: 'box' }), true, id);
        assert.equal(f.when({ mode: 'violin' }), true, id);
        assert.equal(f.when({ mode: 'dots' }), false, id);
        assert.equal(f.when({ mode: 'heatmap' }), false, id);
    }
    assert.deepEqual([fieldOf(CG, 'boxInner').when({ mode: 'box' }), fieldOf(CG, 'boxInner').when({ mode: 'violin' })], [false, true]);
    for (const [id, on] of [['boxPoints', 'box'], ['violinPoints', 'violin']]) {
        assert.deepEqual(['box', 'violin', 'swarm', 'dots', 'heatmap'].filter((mode) => fieldOf(CG, id).when({ mode })), [on], id);
    }
    // a Swarm has its own fields and shows none of the fields that draw a box
    for (const id of ['swarmLayout', 'swarmPointSize', 'swarmPointOpacity', 'swarmMedian']) assert.deepEqual([fieldOf(CG, id).when({ mode: 'swarm' }), fieldOf(CG, id).when({ mode: 'box' })], [true, false], id);
    for (const id of ['boxWhiskers', 'boxPoints', 'boxOpacity']) assert.equal(fieldOf(CG, id).when({ mode: 'swarm' }), false, id);
    for (const id of ['boxWidth', 'boxColor', 'boxMean', 'valueTitle', 'groupLegend']) assert.equal(fieldOf(CG, id).when({ mode: 'swarm' }), true, id);
    const next = writeField({ mode: 'box' }, fieldOf(CG, 'boxWidth'), 0.5, CG);
    assert.equal(next.box.width, 0.5);
    assert.equal(readField(next, fieldOf(CG, 'boxWidth'), CG), 0.5);
});

test('the controls a box cannot act on say why: not drawn, one color, each box has its color, the legend is off', () => {
    for (const id of ['colorBar', 'colorTitle', 'strips', 'colorStrips', 'totals']) {
        assert.equal(why(id, { mode: 'box' }), WB.why.notDrawn, id);
        assert.equal(why(id, { mode: 'violin', boxes: 'group_genes' }), WB.why.notDrawn, id);
        assert.notEqual(why(id, { mode: 'heatmap' }), WB.why.notDrawn, id);
    }
    assert.equal(why('boxColor', { mode: 'box' }), '');
    assert.equal(why('boxColor', { mode: 'box', boxes: 'group_genes' }), "Each box has its group's color.");
    assert.equal(why('groupLegend', { mode: 'box' }), 'The boxes have one color.');
    assert.equal(why('groupLegend', { mode: 'box', boxes: 'gene_cells' }), 'The boxes have one color.');
    assert.equal(why('groupLegend', { mode: 'box', boxes: 'group_genes' }), '');
    // a Swarm of an aggregated entry: each point has its color; the one legend slot is the Group legend or, with gene colors, the Gene legend
    assert.equal(why('boxColor', { mode: 'swarm' }), 'Each point has its own color.');
    assert.equal(why('boxColor', { mode: 'swarm', box: { groupColors: false } }), '');
    assert.equal(why('boxColor', { mode: 'swarm', boxes: 'group_genes' }), 'Each point has its own color.');
    assert.equal(why('boxColor', { mode: 'swarm', boxes: 'gene_cells', cells: 'groups' }), "Each box has its group's color.", 'over cells: as before');
    assert.equal(why('groupLegend', { mode: 'swarm' }), '');
    assert.equal(why('groupLegend', { mode: 'swarm', box: { groupColors: false } }), 'The boxes have one color.');
    assert.equal(why('groupLegend', { mode: 'violin' }), 'The boxes have one color.');
    assert.equal(why('groupLegend', { mode: 'swarm', boxes: 'group_genes' }), 'The Gene legend is shown.');
    assert.equal(why('groupLegend', { mode: 'swarm', boxes: 'group_genes', box: { geneColors: false } }), '');
    assert.equal(why('groupLegend', { mode: 'violin', boxes: 'group_genes' }), '');
    assert.equal(why('violinPoints', { mode: 'violin' }), '');
    assert.equal(why('boxPoints', { mode: 'box' }), '');
    // the legend column's layout acts only when the Group legend is drawn
    for (const id of ['legendSpace', 'legendColumns', 'legendMax']) {
        assert.equal(why(id, { mode: 'box' }), 'The Group legend is off.', id);
        // Group, over genes draws the legend unless the link stored it off
        assert.equal(why(id, { mode: 'box', boxes: 'group_genes' }), '', id);
        assert.equal(why(id, { mode: 'box', boxes: 'group_genes', legend: { groups: true } }), '', id);
        assert.equal(why(id, { mode: 'box', boxes: 'group_genes', legend: { groups: false } }), 'The Group legend is off.', id);
    }
});

test('Gene labels and Group labels act on the axis of the boxes only, with the reason on the other', () => {
    assert.equal(why('geneLabels', { mode: 'box' }), '');
    assert.equal(why('groupLabels', { mode: 'box' }), 'This axis is not drawn: each box holds the groups.');
    assert.equal(why('geneLabels', { mode: 'box', boxes: 'group_genes' }), 'This axis is not drawn: each box holds the genes.');
    assert.equal(why('groupLabels', { mode: 'box', boxes: 'group_genes' }), '');
    assert.equal(why('groupLabels', { mode: 'violin', boxes: 'gene_cells' }), 'This axis is not drawn: each box holds the cells.');
    assert.equal(why('groupLabels', { mode: 'dots' }), '', 'Dots keep both');
    assert.equal(why('geneLabels', { mode: 'heatmap' }), '');
});

test('the box axis labels, the sections\' titles and the value axis range follow their options', () => {
    const rec = summarize([1, 2, 3, 4, 20]);
    const item = (label, section) => ({ label, section, record: rec, count: 5 });
    const items = [item('A', { index: 0, title: 'S' }), item('B', { index: 1, title: 'T' })];
    const fig = (extra) => boxFigure({ mode: 'box', boxes: 'gene_groups', items, ...extra });
    assert.equal(fig({ labels: false }).layout.xaxis.showticklabels, false);
    assert.equal(fig({}).layout.xaxis.showticklabels, true);
    assert.equal(fig({ sectionTitles: false }).layout.annotations.length, 0);
    assert.equal(fig({}).layout.annotations.length, 2);
    const both = fig({ valueRange: { min: -1, max: 9 } }).layout.yaxis;
    assert.deepEqual([both.range, both.autorange], [[-1, 9], false]);
    const one = fig({ valueRange: { min: 0 } }).layout.yaxis;
    assert.deepEqual(one.range, [0, 20], 'an end left out is the data\'s');
    assert.equal(fig({}).layout.yaxis.range, undefined);
    assert.deepEqual(fig({ valueRange: { min: 0, max: 5 }, swap: true }).layout.xaxis.range, [0, 5]);
    assert.equal(fig({ valueTitle: 'My value' }).layout.yaxis.title.text, 'My value');
    // a violin's box width and inner box follow the box options
    const violin = boxFigure({ mode: 'violin', boxes: 'gene_groups', items, box: { inner: false } });
    assert.equal(violin.data.find((t) => t.name === 'inner box').x.length, 0);
});

test('the CSV has one line per box, in the order drawn, with the numbers of the hover', () => {
    const matrix = { rows: 2, groups: 4, values: Float64Array.from([1, 2, 3, NaN, 10, 20, 30, 400]) };
    const rows = [{ label: 'CD3E', section: { index: 0, title: 'Markers' } }, { label: 'a,b', section: { index: 1, title: '' } }];
    const groups = [{ label: 'T' }, { label: 'B' }, { label: 'NK' }, { label: 'DC' }];
    const items = boxesOf(matrix, rows, groups, 'gene_groups');
    const lines = boxCsv(items).trimEnd().split('\n');
    assert.equal(lines[0], 'section,box,values,no value,min,lower whisker,q1,median,q3,upper whisker,max,mean,sd,outliers');
    assert.equal(lines.length, 3);
    const first = lines[1].split(',');
    assert.deepEqual(first.slice(0, 4), ['Markers', 'CD3E', '3', '1']);
    const r = items[0].record;
    assert.deepEqual(first.slice(4).map(Number), [r.min, r.lower, r.q1, r.median, r.q3, r.upper, r.max, r.mean, r.sd, r.nBelow + r.nAbove]);
    assert.ok(lines[2].startsWith(',"a,b",4,0,'), 'a label with a comma is quoted; a section with no title is empty');
    assert.ok(boxHover({ ...items[0], unit: 'groups' }, 0).includes(`Median ${r.median}`), 'the hover and the CSV hold the same median');
    const empty = boxCsv([{ label: 'X', section: null, record: summarize([NaN]) }]).trimEnd().split('\n')[1];
    assert.equal(empty, ',X,0,1,,,,,,,,,,0');
});

// --- clicks ----------------------------------------------------------------------------------------------------------

const { targetOfPoint, targetOfTick, focusedPositions } = CLICKS_PART;

function boxModel(boxes, swap = false) {
    const rows = [{ kind: 'gene', label: 'CD3E' }, { kind: 'gene', label: 'CD4' }, { kind: 'set', label: 'Signature' }];
    const groups = [{ label: 'T' }, { label: 'B' }];
    const matrix = { rows: 3, groups: 2, values: Float64Array.from([1, 2, 3, 4, 5, 6]) };
    const items = boxesOf(matrix, rows.map((r) => ({ label: r.label, section: { index: r.kind === 'set' ? 1 : 0, title: '' } })), groups, boxes);
    return { swap, rows, groups, boxView: { arrangement: boxes, positions: boxPositions(items, 1).pos, items } };
}

test('Gene, over groups: a click on a box or its label is that gene, a one-row section is none', () => {
    const m = boxModel('gene_groups');
    assert.deepEqual(m.boxView.positions, [0, 1, 3], 'a gap before the second section');
    assert.deepEqual(targetOfPoint({ x: 0, y: 5 }, m), { gene: 'CD3E' });
    assert.deepEqual(targetOfPoint({ x: 1.2, y: 5 }, m), { gene: 'CD4' }, 'near enough is on the box');
    assert.equal(targetOfPoint({ x: 3, y: 5 }, m), null, 'a one-row section is no gene');
    assert.equal(targetOfPoint({ x: 2, y: 5 }, m), null, 'the gap');
    assert.deepEqual(targetOfTick('x', 1, m, null), { gene: 'CD4' });
    assert.equal(targetOfTick('y', 1, m, null), null, 'the value axis has no labels');
    assert.deepEqual(Array.from(focusedPositions(m, 'CD4')), [1]);
});

test('Swap reads the other axis', () => {
    const m = boxModel('gene_groups', true);
    assert.deepEqual(targetOfPoint({ x: 5, y: 1 }, m), { gene: 'CD4' });
    assert.deepEqual(targetOfTick('y', 0, m, null), { gene: 'CD3E' });
    assert.equal(targetOfTick('x', 0, m, null), null);
});

test('Group, over genes: a click on a box is that group, offered Open grouping when the groups are a grouping\'s', () => {
    const m = boxModel('group_genes');
    assert.deepEqual(m.boxView.positions, [0, 1, 3, 4]);
    assert.deepEqual(targetOfPoint({ x: 1, y: 2 }, m), { group: 1, label: 'B' });
    assert.deepEqual(targetOfTick('x', 3, m, 'cell-grouping-A'), { group: 0, label: 'T', grouping: 'cell-grouping-A' }, 'the second section\'s first group');
    assert.equal(targetOfTick('x', 0, m, null), null, 'an obs column has nothing to open');
    assert.equal(focusedPositions(m, 'CD3E').size, 0, 'no gene labels to mark');
});

test('a click on the strip legend or any other axis is no box', () => {
    const m = boxModel('gene_groups');
    assert.equal(targetOfPoint({ x: 0, y: 5, data: { xaxis: 'x2', yaxis: 'y2' } }, m), null);
    assert.equal(targetOfPoint(null, m), null);
});

test('the capped-outliers note says how many and why', () => {
    const note = VOCABULARY.cellGene.box.cappedNote(1234);
    assert.match(note, /^1,234 outliers/);
    assert.match(note, /20,000/);
    assert.equal(VOCABULARY.cellGene.box.cappedTag, 'Outliers capped');
});

test('All values is greyed with its reason in a Violin and in a Box of single cells: too many points, a sample, nothing loaded', () => {
    const held = (points, over = {}) => ({ allValues: { points, loaded: true, whole: true, ok: points <= 5000, ...over } });
    const many = { all: 'All values draws up to 5,000 points in a plot; this one has 5,001. A swarm draws more.' };
    for (const [id, config] of [['violinPoints', { mode: 'violin' }], ['violinPoints', { mode: 'violin', boxes: 'group_cells' }],
        ['boxPoints', { mode: 'box', boxes: 'gene_cells' }], ['boxPoints', { mode: 'box', boxes: 'group_cells' }]]) {
        const off = (env) => fieldOf(CG, id).choiceOff(config, env);
        assert.deepEqual(off(held(5000)), {}, id);
        assert.deepEqual(off(held(5001)), many, id);
        assert.deepEqual(off(held(4000, { whole: false, ok: false })), { all: 'Not all cells are loaded.' });
        assert.deepEqual(off(held(4000, { loaded: false, whole: false, ok: false })), { all: 'The values are not loaded.' });
        assert.deepEqual(off({}), {}, 'nothing drawn yet: nothing is known against it');
    }
    // the group values of a Box are drawn whatever their number, as before
    for (const boxes of ['gene_groups', 'group_genes']) assert.deepEqual(fieldOf(CG, 'boxPoints').choiceOff({ mode: 'box', boxes }, held(9000)), {});
});

test('the number of All values is one constant: the schema and the guide say it', async () => {
    const { readFileSync } = await import('node:fs');
    const root = new URL('../../../', import.meta.url);
    const { ALL_VALUES_MAX } = await import('../../../static/js/utils/box-summary.js');
    assert.equal(JSON.parse(readFileSync(new URL('static/js/panels/panel-schema.json', root))).document.limits.allValuesPoints, ALL_VALUES_MAX);
    assert.ok(readFileSync(new URL('docs/user-guide/cell-gene-plot.md', root), 'utf8').includes(`at most ${ALL_VALUES_MAX.toLocaleString('en-US')} points in the whole plot`));
});

test('Values ▾ log scale (a box only): a log axis, its range in log10 units, linear when a value is not above 0, and a violin never', () => {
    const rec = (min) => summarize(Float64Array.from([min, min * 2, min * 4, min * 8, min * 16]));
    const items = (min) => [{ label: 'A', section: null, record: rec(min), count: 5 }, { label: 'B', section: null, record: rec(min * 2), count: 5 }];
    const fig = (extra, mode = 'box', min = 1) => boxFigure({ mode, boxes: 'gene_groups', items: items(min), ...extra });
    assert.equal(fig({}).layout.yaxis.type, undefined, 'linear by default');
    assert.equal(fig({ valueScale: 'log' }).layout.yaxis.type, 'log');
    assert.equal(fig({ valueScale: 'log', swap: true }).layout.xaxis.type, 'log', 'the value axis, whichever it is');
    assert.equal(fig({ valueScale: 'log', swap: true }).layout.yaxis.type, undefined);
    const ranged = fig({ valueScale: 'log', valueRange: { min: 1, max: 100 } }).layout.yaxis;
    assert.deepEqual([ranged.range, ranged.autorange], [[0, 2], false], 'Plotly takes a log axis range in log10 units');
    // a Min at or below 0 is the data's on a log axis
    const lowMin = fig({ valueScale: 'log', valueRange: { min: -1, max: 100 } }).layout.yaxis;
    assert.equal(lowMin.range[0], Math.log10(1));
    // not above 0: drawn linear, whatever is asked (the panel says why)
    assert.equal(fig({ valueScale: 'log' }, 'box', 0).layout.yaxis.type, undefined);
    assert.equal(fig({ valueScale: 'log' }, 'box', -2).layout.yaxis.type, undefined);
    assert.equal(lowestOf(items(-2)), -64, "the lowest value of any box, outliers included");
    assert.equal(lowestOf([]), null);
    // a violin is a density in linear values: no log axis
    assert.equal(fig({ valueScale: 'log' }, 'violin').layout.yaxis.type, undefined);
});

test("Values ▾ in Box and Violin is the value axis: its words, and the key a log scale is stored under", () => {
    const V = WB.values;
    assert.deepEqual([V.heading, V.what, V.min, V.max, V.log], ['Value axis', 'Value', 'Value minimum', 'Value maximum', 'Log scale']);
    assert.equal(V.logNeedsPositive(-2.3), 'Log scale needs values above 0; these go down to -2.3.');
    assert.match(V.logNotViolin, /use Box for a log axis/);
    assert.equal(V.undoLog(true), 'log scale');
    assert.equal(V.undoLog(false), 'linear scale');
});

test('Box extras: a reference line, a mean marker and the medians as text; none of them in a figure that does not ask', () => {
    const rec = (min) => summarize(Float64Array.from([min, min * 2, min * 4, min * 8, min * 16]));
    const items = [{ label: 'A', section: null, record: rec(1), count: 5 }, { label: 'B', section: null, record: rec(2), count: 5 }];
    const fig = (extra, mode = 'box') => boxFigure({ mode, boxes: 'gene_groups', items, ...extra });
    const names = (f) => f.data.map((t) => t.name);
    // nothing asked: the figure of before (no shapes, no extra trace)
    const plain = fig({});
    assert.equal(plain.layout.shapes, undefined);
    assert.ok(!names(plain).includes('means') && !names(plain).includes('median labels'));
    // a reference line: dashed, across the plot at the value (horizontal; vertical with Swap)
    const line = fig({ refLine: 4 }).layout.shapes;
    assert.equal(line.length, 1);
    assert.deepEqual([line[0].type, line[0].yref, line[0].y0, line[0].y1, line[0].xref, line[0].line.dash], ['line', 'y', 4, 4, 'paper', 'dash']);
    const swapped = fig({ refLine: 4, swap: true }).layout.shapes[0];
    assert.deepEqual([swapped.xref, swapped.x0, swapped.x1, swapped.yref], ['x', 4, 4, 'paper']);
    assert.equal(fig({ refLine: 0 }).layout.shapes[0].y0, 0, '0 is a value');
    assert.equal(fig({ refLine: NaN }).layout.shapes, undefined);
    assert.equal(fig({ refLine: null }).layout.shapes, undefined);
    // on a log axis a value at or below 0 has no line
    assert.equal(fig({ refLine: 0, valueScale: 'log' }).layout.shapes, undefined);
    assert.equal(fig({ refLine: 4, valueScale: 'log' }).layout.shapes.length, 1);
    // the mean marker: one diamond at each box's mean, in Box and in Violin
    for (const mode of ['box', 'violin']) {
        const means = fig({ box: { mean: true } }, mode).data.find((t) => t.name === 'means');
        assert.ok(means, mode);
        assert.deepEqual(Array.from(means.y), items.map((i) => i.record.mean));
        assert.equal(means.marker.symbol, 'diamond');
    }
    assert.ok(!names(fig({ box: { mean: false } })).includes('means'));
    // the medians printed: the text of each median beside its box
    const med = fig({ printMedians: true }).data.find((t) => t.name === 'median labels');
    assert.deepEqual(Array.from(med.y), items.map((i) => i.record.median));
    assert.equal(med.text.length, 2);
    assert.equal(med.textposition, 'middle right');
    assert.equal(fig({ printMedians: true, swap: true }).data.find((t) => t.name === 'median labels').textposition, 'top center');
    assert.ok(!names(fig({ printMedians: false })).includes('median labels'));
    // an empty box has no mean marker and no median label
    const withEmpty = boxFigure({ mode: 'box', boxes: 'gene_groups', items: [...items, { label: 'C', section: null, record: summarize([]), count: 0 }], box: { mean: true }, printMedians: true });
    assert.equal(withEmpty.data.find((t) => t.name === 'means').y.length, 2);
    assert.equal(withEmpty.data.find((t) => t.name === 'median labels').y.length, 2);
});

test('Box extras: the words and the stored keys', () => {
    const V = WB.values;
    assert.deepEqual([V.refLine, V.printMedians, WB.mean], ['Reference line', 'Print medians', 'Mean marker']);
    assert.equal(V.undoMedians(true), 'print medians');
    assert.equal(fieldOf(CG, 'boxMean').path, 'box.mean');
    assert.equal(why('boxMean', { mode: 'dots' }), '', 'a field of Boxes: not asked in Dots, and not shown there');
    assert.equal(fieldOf(CG, 'boxMean').when({ mode: 'dots' }), false);
    assert.equal(fieldOf(CG, 'boxMean').when({ mode: 'violin' }), true);
});

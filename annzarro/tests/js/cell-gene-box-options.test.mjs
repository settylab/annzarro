/**
 * Plot Options, clicks and CSV of Box and Violin (slice A4): the Boxes section and its fields, the controls that cannot act greyed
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
    assert.deepEqual(fields.map((f) => f.id), ['boxWhiskers', 'boxPoints', 'boxWidth', 'boxOpacity', 'boxColor', 'boxInner']);
    assert.deepEqual(fields.map((f) => f.path), ['box.whiskers', 'box.points', 'box.width', 'box.opacity', 'box.color', 'box.inner']);
    assert.deepEqual(fields.map((f) => f.label), ['Whiskers', 'Points', 'Box width (fraction of the cell)', 'Fill opacity', 'Box color', 'Inner box']);
    assert.deepEqual(fieldOf(CG, 'boxWhiskers').choices, [['tukey', '1.5 × IQR'], ['range', 'Min to max']]);
    assert.deepEqual(fieldOf(CG, 'boxPoints').choices.map((c) => c[1]), ['Outliers', 'All values', 'None']);
    assert.equal(fieldOf(CG, 'valueTitle').label, 'Value axis title');
    assert.equal(fieldOf(CG, 'valueTitle').path, 'titles.value');
    assert.equal(fieldOf(CG, 'groupLegend').label, 'Group legend');
    assert.equal(fieldOf(CG, 'groupLegend').path, 'legend.groups');
});

test('the Boxes fields are shown in Box and Violin only, the inner box in Violin only, and write the stored keys', () => {
    for (const id of ['boxWhiskers', 'boxPoints', 'boxWidth', 'boxOpacity', 'boxColor', 'valueTitle', 'groupLegend']) {
        const f = fieldOf(CG, id);
        assert.equal(f.when({ mode: 'box' }), true, id);
        assert.equal(f.when({ mode: 'violin' }), true, id);
        assert.equal(f.when({ mode: 'dots' }), false, id);
        assert.equal(f.when({ mode: 'heatmap' }), false, id);
    }
    assert.deepEqual([fieldOf(CG, 'boxInner').when({ mode: 'box' }), fieldOf(CG, 'boxInner').when({ mode: 'violin' })], [false, true]);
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
    assert.equal(why('boxPoints', { mode: 'violin' }), 'A violin draws no points.');
    assert.equal(why('boxPoints', { mode: 'box' }), '');
    // the legend column's layout acts only when the Group legend is drawn
    for (const id of ['legendSpace', 'legendColumns', 'legendMax']) {
        assert.equal(why(id, { mode: 'box' }), 'The Group legend is off.', id);
        assert.equal(why(id, { mode: 'box', boxes: 'group_genes' }), 'The Group legend is off.', id);
        assert.equal(why(id, { mode: 'box', boxes: 'group_genes', legend: { groups: true } }), '', id);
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

test('under Gene, over cells All values is greyed in the Points select with its reason, and nothing else is', () => {
    const f = fieldOf(CG, 'boxPoints');
    assert.deepEqual(f.choiceOff({ mode: 'box', boxes: 'gene_cells' }), { all: 'Single cells are not loaded; outliers are drawn.' });
    assert.deepEqual(f.choiceOff({ mode: 'box' }), {});
    assert.deepEqual(f.choiceOff({ mode: 'box', boxes: 'group_genes' }), {});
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

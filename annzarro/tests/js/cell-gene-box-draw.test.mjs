/**
 * The Cell-Gene Box and Violin figure (panels/cell-gene/draw-box.js, slice A2): the number of traces does not grow with the
 * boxes, Swap exchanges the axes and nothing else, the arrangement changes the categories and Swap does not, one fill color
 * or each group's, a violin stays within min and max and its greatest width is the box width, the hover holds every number of
 * design A.4, a box with capped outliers says how many are not drawn, and `buildFigure` dispatches here.
 *
 * Run:  node --test annzarro/tests/js/cell-gene-box-draw.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { boxFigure, boxHover } = await import('../../../static/js/panels/cell-gene/draw-box.js');
const { buildFigure } = await import('../../../static/js/panels/cell-gene/draw.js');
const { summarize, boxesOf } = await import('../../../static/js/utils/box-summary.js');
const { paletteColours } = await import('../../../static/js/utils/palettes.js');

function record(values, options) {
    return summarize(values, options);
}
function line(n, shift = 0) {
    return Array.from({ length: n }, (_, i) => shift + ((i * 37) % 101) / 10);
}
const items = (count, over = {}) => Array.from({ length: count }, (_, i) => ({
    label: `G${i}`, section: { index: i < count / 2 ? 0 : 1, title: i < count / 2 ? 'Markers' : 'Signature' },
    record: record(line(30, i)), count: 30, unit: 'groups', ...over
}));
const lo = (xs) => xs.reduce((a, b) => Math.min(a, b), Infinity);
const hi = (xs) => xs.reduce((a, b) => Math.max(a, b), -Infinity);
const traceOf = (fig, name) => fig.data.find((t) => t.name === name);

test('the number of traces does not grow with the number of boxes', () => {
    for (const mode of ['box', 'violin']) {
        const few = boxFigure({ mode, boxes: 'gene_groups', items: items(4) });
        const many = boxFigure({ mode, boxes: 'gene_groups', items: items(400) });
        assert.equal(many.data.length, few.data.length, mode);
    }
    assert.equal(boxFigure({ mode: 'box', boxes: 'gene_groups', items: items(4) }).data.length, 3, 'bar, whiskers, points');
    assert.equal(boxFigure({ mode: 'box', boxes: 'gene_groups', items: [] }).data.length, 3, 'with no box too');
});

test('Swap exchanges x and y and nothing else', () => {
    for (const mode of ['box', 'violin']) {
        const a = boxFigure({ mode, boxes: 'gene_groups', items: items(6) });
        const b = boxFigure({ mode, boxes: 'gene_groups', items: items(6), swap: true });
        assert.equal(a.data.length, b.data.length);
        a.data.forEach((t, i) => {
            const u = b.data[i];
            assert.deepEqual(u.x, t.y, `${mode} ${t.name}: x of the swapped is y`);
            assert.deepEqual(u.y, t.x, `${mode} ${t.name}: y of the swapped is x`);
            assert.equal(t.hovertext === undefined, u.hovertext === undefined);
            assert.deepEqual(u.hovertext, t.hovertext, 'the hover is the same');
            if (t.type === 'bar') assert.deepEqual([t.orientation, u.orientation], ['v', 'h']);
        });
        assert.deepEqual(b.layout.xaxis.title, a.layout.yaxis.title, 'the value axis keeps its title');
        assert.deepEqual(b.layout.yaxis.tickvals, a.layout.xaxis.tickvals);
        assert.deepEqual(b.layout.yaxis.ticktext, a.layout.xaxis.ticktext);
        assert.deepEqual(b.layout.yaxis.range, [a.layout.xaxis.range[1], a.layout.xaxis.range[0]], 'the first box is at the top');
    }
});

test('the arrangement changes the categories, and Swap does not', () => {
    const matrix = { rows: 2, groups: 3, values: Float64Array.from([1, 2, 3, 4, 5, 6]) };
    const rows = [{ label: 'CD3E', section: { index: 0, title: 'Markers' } }, { label: 'CD4', section: { index: 0, title: 'Markers' } }];
    const groups = [{ label: 'T' }, { label: 'B' }, { label: 'NK' }];
    const labels = (fig) => (fig.layout.xaxis.ticktext);
    const geneBoxes = boxFigure({ mode: 'box', boxes: 'gene_groups', items: boxesOf(matrix, rows, groups, 'gene_groups') });
    const groupBoxes = boxFigure({ mode: 'box', boxes: 'group_genes', items: boxesOf(matrix, rows, groups, 'group_genes') });
    assert.deepEqual(labels(geneBoxes), ['CD3E', 'CD4']);
    assert.deepEqual(labels(groupBoxes), ['T', 'B', 'NK']);
    const swapped = boxFigure({ mode: 'box', boxes: 'gene_groups', swap: true, items: boxesOf(matrix, rows, groups, 'gene_groups') });
    assert.deepEqual(swapped.layout.yaxis.ticktext, labels(geneBoxes));
});

test('one fill color under the gene arrangements, each group its own under Group, over genes', () => {
    const fill = paletteColours('default', 1)[0];
    const genes = boxFigure({ mode: 'box', boxes: 'gene_groups', items: items(5) });
    assert.deepEqual([...new Set(traceOf(genes, 'boxes').marker.color)], [fill]);
    const own = boxFigure({ mode: 'box', boxes: 'gene_groups', items: items(5), box: { color: '#123456' } });
    assert.deepEqual([...new Set(traceOf(own, 'boxes').marker.color)], ['#123456']);
    const coloured = items(5).map((item, i) => ({ ...item, colour: ['#aa0000', '#00aa00', '#0000aa', '#aaaa00', '#00aaaa'][i] }));
    const groups = boxFigure({ mode: 'box', boxes: 'group_genes', items: coloured });
    assert.deepEqual(traceOf(groups, 'boxes').marker.color, coloured.map((c) => c.colour));
    // a violin's polygons share a trace per fill color
    const violins = boxFigure({ mode: 'violin', boxes: 'gene_groups', items: items(5) });
    assert.equal(violins.data.filter((t) => t.name === 'violins').length, 1);
    const violinsOwn = boxFigure({ mode: 'violin', boxes: 'group_genes', items: coloured });
    assert.equal(violinsOwn.data.filter((t) => t.name === 'violins').length, 5);
});

test("a box's bar runs from Q1 to Q3, the lines hold the whiskers and the median, the opacity and width are the options'", () => {
    const rec = record([1, 2, 3, 4, 5, 6, 7, 8, 9]);
    const fig = boxFigure({ mode: 'box', boxes: 'gene_groups', items: [{ label: 'A', record: rec, count: 9 }], box: { width: 0.5, opacity: 0.25 } });
    const bar = traceOf(fig, 'boxes');
    assert.deepEqual([bar.base[0], bar.y[0], bar.width, bar.marker.opacity], [rec.q1, rec.q3 - rec.q1, 0.5, 0.25]);
    const ys = traceOf(fig, 'whiskers').y.filter((v) => v !== null);
    for (const v of [rec.lower, rec.upper, rec.median, rec.q1, rec.q3]) assert.ok(ys.includes(v), `a line at ${v}`);
});

test('a violin stays within min and max, its greatest width is the box width, and a single value is a line', () => {
    const rec = record(line(200));
    const width = 0.6;
    const fig = boxFigure({ mode: 'violin', boxes: 'gene_groups', items: [{ label: 'A', record: rec, count: 200 }], box: { width } });
    const poly = traceOf(fig, 'violins');
    const ys = poly.y.filter((v) => v !== null);
    assert.ok(lo(ys) >= rec.min && hi(ys) <= rec.max);
    const xs = poly.x.filter((v) => v !== null);
    assert.ok(Math.abs((hi(xs) - lo(xs)) - width) < 1e-9, 'the greatest width is box.width');
    const one = boxFigure({ mode: 'violin', boxes: 'gene_groups', items: [{ label: 'A', record: record([3, 3, 3]), count: 3 }], box: { width } });
    const flat = traceOf(one, 'violins');
    assert.deepEqual([...new Set(flat.y.filter((v) => v !== null))], [3], 'a line at the value');
    const fx = flat.x.filter((v) => v !== null);
    assert.ok(Math.abs(hi(fx) - lo(fx) - width) < 1e-9);
    // the inner box and the medians
    assert.equal(traceOf(fig, 'inner box').base.length, 1);
    const none = boxFigure({ mode: 'violin', boxes: 'gene_groups', items: [{ label: 'A', record: rec, count: 200 }], box: { inner: false } });
    assert.equal(traceOf(none, 'inner box').x.length, 0);
});

test('the hover holds every number of the design, for a box and for a box with outliers', () => {
    const rec = record([...Array(40).fill(0), 1, 2, 3, 100], { extremes: 5 });
    const text = boxHover({ label: 'CD3E', section: { index: 0, title: 'Markers' }, record: rec, count: 50, unit: 'groups' }, 4);
    for (const part of ['CD3E · Markers', '44 of 50 groups', 'Max 100', 'Upper whisker', 'Q3', 'Median', 'Q1', 'Lower whisker', 'Min 0', 'Mean']) {
        assert.ok(text.includes(part), `${part} in ${text}`);
    }
    assert.ok(text.includes('4 outliers'), text);
    const whole = boxHover({ label: 'A', record: record([1, 2, 3]), count: 3, unit: 'groups' }, 0);
    assert.ok(whole.includes('3 groups') && !whole.includes('outlier'), whole);
    assert.ok(boxHover({ label: 'A', record: record([]), count: 3 }, 0).includes('No value'));
    const cells = boxHover({ label: 'G', record: record([0, 0, 0, 1, 2, 0, 0, 0]), count: 8, unit: 'cells' }, 0);
    assert.ok(cells.includes('0 in 75% of cells'), cells);
    const range = boxHover({ label: 'A', record: record([1, 2, 3, 40]), count: 4 }, 0, { whiskers: 'range' });
    assert.ok(!range.includes('whisker'));
});

test('a box with more outliers than are drawn says how many, and the figure reports the total not drawn', () => {
    const rec = record([...Array(200).fill(0), ...Array.from({ length: 50 }, (_, i) => 10 + i)], { extremes: 20 });
    const item = { label: 'A', record: rec, count: rec.n, unit: 'cells' };
    const fig = boxFigure({ mode: 'box', boxes: 'gene_cells', items: [item] });
    const drawn = traceOf(fig, 'points').y.length;
    assert.equal(drawn, 20, 'the records keep 20 a side');
    assert.equal(fig.outliersNotDrawn, rec.nAbove - 20);
    assert.ok(traceOf(fig, 'boxes').hovertext[0].includes(`${rec.nAbove} outliers, 20 drawn`), traceOf(fig, 'boxes').hovertext[0]);
    // no points at all
    assert.equal(traceOf(boxFigure({ mode: 'box', boxes: 'gene_cells', items: [item], box: { points: 'none' } }), 'points').y.length, 0);
});

test('All values draw each value once, jittered by a fixed function: the same figure twice', () => {
    const values = Float64Array.from(line(25));
    const item = { label: 'A', record: record(values), count: 25, values, names: Array.from(values, (_, i) => `grp${i}`) };
    const a = boxFigure({ mode: 'box', boxes: 'gene_groups', items: [item], box: { points: 'all' } });
    const b = boxFigure({ mode: 'box', boxes: 'gene_groups', items: [item], box: { points: 'all' } });
    assert.deepEqual(traceOf(a, 'points'), traceOf(b, 'points'));
    assert.equal(traceOf(a, 'points').y.length, 25);
    assert.ok(traceOf(a, 'points').hovertext[3].startsWith('grp3 · '));
    assert.ok(new Set(traceOf(a, 'points').x).size > 1, 'jittered');
});

test('sections: a gap between runs and a title over each; one untitled section has none', () => {
    const fig = boxFigure({ mode: 'box', boxes: 'gene_groups', items: items(6) });
    const pos = fig.layout.xaxis.tickvals;
    assert.deepEqual(pos, [0, 1, 2, 4, 5, 6], 'one empty position between the sections');
    assert.deepEqual(fig.layout.annotations.map((a) => a.text), ['<b>Markers</b>', '<b>Signature</b>']);
    const flat = boxFigure({ mode: 'box', boxes: 'gene_groups', items: items(3, { section: { index: 0, title: '' } }) });
    assert.equal(flat.layout.annotations.length, 0);
    assert.deepEqual(flat.layout.xaxis.tickvals, [0, 1, 2]);
});

test('the value axis carries the title, and the Group legend uses the strip legend drawer', () => {
    const fig = boxFigure({ mode: 'box', boxes: 'group_genes', items: items(3).map((it, i) => ({ ...it, colour: ['#aa0000', '#00aa00', '#0000aa'][i] })),
        valueTitle: 'Mean · X', groupLegend: { title: 'Cell type', entries: [{ label: 'T', colour: '#aa0000' }, { label: 'B', colour: '#00aa00' }] } });
    assert.equal(fig.layout.yaxis.title.text, 'Mean · X');
    const legend = traceOf(fig, 'strip legend');
    assert.ok(legend && legend.marker.color.includes('#aa0000'));
    assert.ok(fig.layout.xaxis.domain[1] < 1, 'the plot leaves room for the legend');
    assert.equal(boxFigure({ mode: 'box', boxes: 'gene_groups', items: items(2) }).layout.xaxis.domain[1], 1);
});

test('buildFigure dispatches box and violin here, and still refuses a mode it does not know', () => {
    const fig = buildFigure({ mode: 'box', boxes: 'gene_groups', items: items(3) });
    assert.equal(fig.data[0].type, 'bar');
    assert.equal(buildFigure({ mode: 'violin', boxes: 'gene_groups', items: items(3) }).data.some((t) => t.fill === 'toself'), true);
    assert.throws(() => buildFigure({ mode: 'ridge' }), /unknown mode/);
});

test('the figure is deterministic and its text is escaped', () => {
    const it = [{ label: '<b>&', record: record([1, 2, 3]), count: 3 }];
    const a = JSON.stringify(boxFigure({ mode: 'box', boxes: 'gene_groups', items: it }));
    assert.equal(a, JSON.stringify(boxFigure({ mode: 'box', boxes: 'gene_groups', items: it })));
    assert.ok(!boxFigure({ mode: 'box', boxes: 'gene_groups', items: it }).layout.xaxis.ticktext[0].includes('<b>'));
});

test('All values on boxes that hold only their record (single cells) draws the outliers they kept, as Outliers does', () => {
    const one = [{ label: 'g', section: null, record: summarize([1, 2, 3, 4, 5, 6, 7, 8, 9, 100]), count: 10, unit: 'cells' }];
    const all = boxFigure({ mode: 'box', boxes: 'gene_cells', items: one, box: { points: 'all' } });
    const outliers = boxFigure({ mode: 'box', boxes: 'gene_cells', items: one, box: { points: 'outliers' } });
    assert.deepEqual(traceOf(all, 'points').y, traceOf(outliers, 'points').y);
    assert.deepEqual(traceOf(all, 'points').y, [100]);
});

// ---- All values on a violin
const cells = (n, over = {}) => { const values = Float64Array.from(line(n)); return { label: 'g', section: null, record: summarize(values), count: n, unit: 'cells', values, ...over }; };

test("a Box's All values does not reach a violin, nor a violin's a box: the figure is the one without it", () => {
    const fig = (mode, box) => boxFigure({ mode, boxes: 'gene_cells', items: [cells(40), cells(30)], ...(box ? { box } : {}) });
    assert.deepEqual(fig('violin', { points: 'all' }), fig('violin'));
    assert.equal(traceOf(fig('violin'), 'points'), undefined);
    assert.deepEqual(fig('box', { violinPoints: 'all' }), fig('box'));
});

test('All values on a violin: every value once, inside the outline, the same figure twice', () => {
    for (const swap of [false, true]) {
        const make = () => boxFigure({ mode: 'violin', boxes: 'gene_cells', swap, items: [cells(300), cells(200, { label: 'h', pointName: (k) => `cell ${k}` })], box: { violinPoints: 'all', width: 0.9 } });
        const fig = make();
        assert.deepEqual(fig, make());
        const [along, across] = swap ? ['y', 'x'] : ['x', 'y'];
        const dots = traceOf(fig, 'points');
        assert.deepEqual([...dots[across]].sort((a, b) => a - b), [...line(300), ...line(200)].sort((a, b) => a - b));
        assert.ok(dots.hovertext[300].startsWith('cell 0 · h · '), dots.hovertext[300]);
        // the outline: up its left side, down its right one; the half width at a value lies on the line between two of its points
        const shape = traceOf(fig, 'violins');
        const starts = [0, shape[along].indexOf(null) + 1];
        const widest = [0, 0];
        dots[across].forEach((v, k) => {
            const at = k < 300 ? 0 : 1;
            const xs = shape[across].slice(starts[at], starts[at] + 64);
            const half = shape[along].slice(starts[at], starts[at] + 64).map((x) => at - x);
            const j = Math.min(62, Math.max(0, xs.findIndex((x) => x > v) - 1));
            const room = half[j] + ((v - xs[j]) / (xs[j + 1] - xs[j])) * (half[j + 1] - half[j]);
            assert.ok(Math.abs(dots[along][k] - at) <= room + 1e-9, `${v} is ${Math.abs(dots[along][k] - at)} from the middle, the violin ${room} wide there`);
            widest[at] = Math.max(widest[at], Math.abs(dots[along][k] - at) / room);
        });
        for (const share of widest) assert.ok(share > 0.9, 'and they fill it');
    }
});

test('All values on a violin of equal values, of gaps and of group values', () => {
    const same = boxFigure({ mode: 'violin', boxes: 'gene_cells', items: [cells(3, { values: Float64Array.from([2, 2, 2]), record: summarize([2, 2, 2]) })], box: { violinPoints: 'all' } });
    assert.deepEqual(traceOf(same, 'points').y, [2, 2, 2]);
    assert.equal(new Set(traceOf(same, 'points').x).size, 3, 'side by side on their line');
    const gap = [1, NaN, 3, 4];
    const gaps = boxFigure({ mode: 'violin', boxes: 'gene_cells', items: [cells(4, { values: Float64Array.from(gap), record: summarize(gap) })], box: { violinPoints: 'all' } });
    assert.deepEqual(traceOf(gaps, 'points').y, [1, 3, 4]);
    const held = boxesOf({ values: Float64Array.from(line(24)), rows: 2, groups: 12 }, [{ label: 'g1' }, { label: 'g2' }], Array.from({ length: 12 }, (_, i) => ({ label: `T${i}` })), 'gene_groups');
    const groups = traceOf(boxFigure({ mode: 'violin', boxes: 'gene_groups', items: held, box: { violinPoints: 'all' } }), 'points');
    assert.equal(groups.y.length, 24);
    assert.ok(groups.hovertext[13].startsWith('T1 · g2 · '), groups.hovertext[13]);
});

test('All values on a violin at 5,000 points and not at 5,001, nor of a sample or without values: the figure says so', () => {
    const fig = (...held) => boxFigure({ mode: 'violin', boxes: 'gene_cells', items: held, box: { violinPoints: 'all' } });
    const full = fig(cells(2500), cells(2500));
    assert.equal(traceOf(full, 'points').y.length, 5000);
    assert.equal('valuesNotDrawn' in full, false);
    for (const [held, want] of [[[cells(2500), cells(2501)], { points: 5001, loaded: true, whole: true, ok: false }],
        [[cells(30, { count: 40 })], { points: 30, loaded: true, whole: false, ok: false }],
        [[cells(30, { values: undefined })], { points: 30, loaded: false, whole: false, ok: false }]]) {
        const left = fig(...held);
        assert.equal(traceOf(left, 'points'), undefined);
        assert.deepEqual(left.valuesNotDrawn, want);
    }
});

test('a Box of more than 5,000 single cells that was stored with All values is drawn as it was', () => {
    const fig = boxFigure({ mode: 'box', boxes: 'gene_cells', items: [cells(6000)], box: { points: 'all' } });
    assert.equal(traceOf(fig, 'points').y.length, 6000);
});

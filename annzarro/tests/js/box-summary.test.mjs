/**
 * The record of a Cell-Gene box (utils/box-summary.js, slice A1): quartiles, whiskers, counts, the 256-bin histogram and the
 * extremes against numpy and matplotlib (annzarro/tests/data/oracle/box_summary.json, from export_box_summary_json.py), the
 * outlier cap, the straight-line map of a record, a violin's density, and the boxes of the matrix in both arrangements.
 * The server's statistics (slices A5 and A7a) are held to the same oracle.
 *
 * Run:  node --test annzarro/tests/js/box-summary.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const B = await import('../../../static/js/utils/box-summary.js');
const ORACLE = JSON.parse(readFileSync(new URL('../data/oracle/box_summary.json', import.meta.url), 'utf8'));
const orNaN = (v) => (v === null ? NaN : v);

function close(got, want, what, tolerance = 1e-12) {
    if (Number.isNaN(want)) return assert.ok(Number.isNaN(got), `${what}: NaN expected, got ${got}`);
    const scale = Math.max(1, Math.abs(want));
    assert.ok(Math.abs(got - want) <= tolerance * scale, `${what}: ${got} vs ${want}`);
}

const NUMBERS = ['min', 'lower', 'q1', 'median', 'q3', 'upper', 'max', 'mean', 'sd'];
const COUNTS = { n: 'n', nNoValue: 'n_no_value', nZero: 'n_zero', nBelow: 'n_below', nAbove: 'n_above' };

for (const c of ORACLE.cases) {
    for (const [rule, options] of [['tukey', { whisker: 1.5 }], ['range', { whisker: 'range' }]]) {
        test(`${c.name} (${rule} whiskers) equals numpy and matplotlib`, () => {
            const want = c[rule];
            const got = B.summarize(c.values.map(orNaN), options);
            for (const [mine, theirs] of Object.entries(COUNTS)) assert.equal(got[mine], want[theirs], mine);
            for (const k of NUMBERS) close(got[k], orNaN(want[k]), k);
            assert.deepEqual(Array.from(got.hist), c.hist, 'the 256-bin histogram is numpy.histogram');
            c.low.forEach((v, i) => close(got.low[i], orNaN(v), `low ${i}`));
            c.high.forEach((v, i) => close(got.high[i], orNaN(v), `high ${i}`));
            assert.equal(got.hist.length, ORACLE.bins);
        });
    }
}

test('the whiskers are never inside the box, and under range there are no values beyond them', () => {
    for (const c of ORACLE.cases) {
        const r = B.summarize(c.values.map(orNaN));
        if (r.n === 0) continue;
        assert.ok(r.lower <= r.q1 && r.upper >= r.q3, c.name);
        assert.ok(r.lower >= r.min && r.upper <= r.max, c.name);
        const range = B.summarize(c.values.map(orNaN), { whisker: 'range' });
        assert.deepEqual([range.lower, range.upper, range.nBelow, range.nAbove], [range.min, range.max, 0, 0], c.name);
    }
});

test('values with no value (NaN, null, infinite) are left out and counted, never zero', () => {
    const r = B.summarize([1, NaN, null, Infinity, -Infinity, undefined, 3]);
    assert.deepEqual([r.n, r.nNoValue, r.nZero], [2, 5, 0]);
    const none = B.summarize([NaN, null]);
    assert.equal(none.n, 0);
    assert.ok(Number.isNaN(none.median) && Number.isNaN(none.sd) && none.nNoValue === 2);
    assert.equal(B.summarize([4]).sd, 0, 'one value: SD 0');
    assert.equal(none.hist.reduce((a, b) => a + b, 0), 0);
});

test('quantile is numpy.quantile (linear), in both forms of its interpolation', () => {
    const v = [1, 2, 4, 8, 16];
    assert.equal(B.quantile(v, 0), 1);
    assert.equal(B.quantile(v, 1), 16);
    assert.equal(B.quantile(v, 0.5), 4);
    close(B.quantile(v, 0.1), 1.4, 'p 0.1');                    // gamma 0.4: from the lower value
    close(B.quantile(v, 0.9), 12.8, 'p 0.9');                    // gamma 0.6: from the upper value
    assert.ok(Number.isNaN(B.quantile([], 0.5)));
});

test('a far outlier is beyond the whisker, counted, and the record keeps the most extreme values', () => {
    const values = [1, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 40];
    const r = B.summarize(values, { extremes: 3 });
    assert.equal(r.nAbove, 1);
    assert.deepEqual(Array.from(r.high), [40, 1.6, 1.5]);
    assert.deepEqual(B.outliersOf(r), { values: [40], notDrawn: 0 });
    // fewer extremes kept than outliers: the rest is reported, not lost
    const many = B.summarize([...Array(30).fill(0), 10, 20, 30, 40, 50], { extremes: 2 });
    assert.equal(many.nAbove, 5);
    const o = B.outliersOf(many);
    assert.deepEqual(o.values, [50, 40]);
    assert.equal(o.notDrawn, 3);
});

test('the plot-wide outlier cap keeps the most extreme of each box first and reports the rest', () => {
    const near = B.summarize([...Array(30).fill(0), 5, 6, 7], { extremes: 5 });
    const far = B.summarize([...Array(30).fill(0), 100, 200], { extremes: 5 });
    const total = near.nAbove + far.nAbove;
    const capped = B.capOutliers([near, far], 3);
    assert.equal(capped.drawn, 3);
    assert.deepEqual(capped.points[0], [7, 6], 'round robin: the first box gets its most extreme, then the second its own');
    assert.deepEqual(capped.points[1], [200]);
    assert.equal(capped.notDrawn, total - 3);
    const all = B.capOutliers([near, far], 1000);
    assert.equal(all.notDrawn, 0);
    assert.equal(B.OUTLIER_CAP, 20000);
});

test('scaleRecord equals summarizing the scaled values', () => {
    const c = ORACLE.cases.find((x) => x.name === 'zero inflated, 400 cells');
    const values = c.values.map(orNaN);
    const a = 2.5;
    const b = -1.25;
    const mapped = B.scaleRecord(B.summarize(values), a, b);
    const direct = B.summarize(values.map((v) => a * v + b));
    for (const k of NUMBERS) close(mapped[k], direct[k], k, 1e-12);
    assert.deepEqual(Array.from(mapped.hist), Array.from(direct.hist));
    Array.from(direct.low).forEach((v, i) => close(mapped.low[i], v, 'low'));
    assert.equal(mapped.n, direct.n);
    assert.throws(() => B.scaleRecord(B.summarize([1, 2]), 0), RangeError);
    assert.throws(() => B.scaleRecord(B.summarize([1, 2]), -1), RangeError);
});

test("a violin's density integrates to 1, is on min to max only, and has no width for one value", () => {
    for (const name of ['normal, 400 values', 'zero inflated, 400 cells', 'ties', 'five values']) {
        const c = ORACLE.cases.find((x) => x.name === name);
        const r = B.summarize(c.values.map(orNaN));
        const d = B.densityOf(r.hist, r.min, r.max, r.n, r.sd, 256);
        assert.equal(d.x[0], r.min);
        assert.equal(d.x[d.x.length - 1], r.max, 'no tail past the data');
        let area = 0;
        for (let k = 1; k < d.x.length; k++) area += 0.5 * (d.y[k] + d.y[k - 1]) * (d.x[k] - d.x[k - 1]);
        assert.ok(Math.abs(area - 1) < 0.01, `${name}: area ${area}`);
        assert.ok(Array.from(d.y).every((y) => y >= 0 && Number.isFinite(y)));
    }
    const same = B.summarize([2, 2, 2]);
    assert.equal(B.densityOf(same.hist, same.min, same.max, same.n, same.sd), null);
});

test("the bandwidth is Scott's, SD x n^(-1/5), and never below one bin", () => {
    const c = ORACLE.cases.find((x) => x.name === 'normal, 400 values');
    const r = B.summarize(c.values.map(orNaN));
    const d = B.densityOf(r.hist, r.min, r.max, r.n, r.sd, 64);
    close(d.bandwidth, r.sd * Math.pow(r.n, -0.2), 'Scott');
    const two = B.summarize([0, 1]);
    const t = B.densityOf(two.hist, two.min, two.max, two.n, two.sd, 64);
    assert.equal(t.bandwidth, (two.max - two.min) / 256 > two.sd * Math.pow(2, -0.2) ? (two.max - two.min) / 256 : two.sd * Math.pow(2, -0.2));
    const tight = B.densityOf(new Float64Array(256).fill(0).map((_, i) => (i === 10 ? 50 : 0)), 0, 256, 50, 0, 32);
    assert.equal(tight.bandwidth, 1, 'a zero SD gives one bin');
});

// --- boxesOf -------------------------------------------------------------------------------------------------------------

const ROWS = [
    { label: 'A', kind: 'gene', section: { index: 0, title: 'Markers' } },
    { label: 'B', kind: 'gene', section: { index: 0, title: 'Markers' } },
    { label: 'Sig', kind: 'set', section: { index: 1, title: 'Signature' } }
];
const GROUPS = [{ label: 'g1' }, { label: 'g2' }, { label: 'g3' }, { label: 'g4' }];
const MATRIX = { rows: 3, groups: 4, values: Float64Array.from([1, 2, 3, NaN, 10, 20, 30, 40, 5, 6, 7, 8]) };

test('gene_groups: one box per row, its values the row in every group, a no-value group left out and counted', () => {
    const boxes = B.boxesOf(MATRIX, ROWS, GROUPS, 'gene_groups');
    assert.deepEqual(boxes.map((b) => b.label), ['A', 'B', 'Sig']);
    assert.deepEqual(boxes.map((b) => b.record.n), [3, 4, 4]);
    assert.equal(boxes[0].record.nNoValue, 1);
    assert.equal(boxes[0].count, 4);
    assert.equal(boxes[1].record.median, 25);
    assert.deepEqual(boxes.map((b) => b.section.title), ['Markers', 'Markers', 'Signature']);
});

test('group_genes: one box per group and section, a one-row section holds one value per box', () => {
    const boxes = B.boxesOf(MATRIX, ROWS, GROUPS, 'group_genes');
    assert.equal(boxes.length, 2 * 4, 'two sections times four groups');
    assert.deepEqual(boxes.slice(0, 4).map((b) => b.label), ['g1', 'g2', 'g3', 'g4']);
    assert.deepEqual(boxes.slice(0, 4).map((b) => b.section.index), [0, 0, 0, 0]);
    assert.deepEqual(boxes.slice(4).map((b) => b.section.index), [1, 1, 1, 1]);
    const g1 = boxes[0];
    assert.deepEqual([g1.record.n, g1.count, g1.record.median], [2, 2, 5.5], 'the section\'s two rows');
    assert.equal(boxes[3].record.n, 1, 'the no-value cell leaves one value');
    for (const b of boxes.slice(4)) assert.equal(b.record.n, 1, 'a one-row section');
    assert.deepEqual(boxes.slice(4).map((b) => b.record.median), [5, 6, 7, 8]);
    assert.ok(boxes.every((b) => b.group !== null && b.row === null));
});

test('boxesOf and summarize agree: the same values give the same record whichever way they are reached', () => {
    const boxes = B.boxesOf(MATRIX, ROWS, GROUPS, 'gene_groups');
    const direct = B.summarize([10, 20, 30, 40]);
    assert.deepEqual(Array.from(boxes[1].record.hist), Array.from(direct.hist));
    assert.equal(boxes[1].record.q3, direct.q3);
});

test('the SD is the population SD (divides by n), as the rest of the app has it', () => {
    const r = B.summarize([1, 2, 3, 4]);
    close(r.sd, Math.sqrt(1.25), 'sd');
    assert.equal(B.summarize([7, 7, 7]).sd, 0);
});

test('boxesOf keeps each box\'s values and what each value is, for the points of All values', () => {
    const genes = B.boxesOf(MATRIX, ROWS, GROUPS, 'gene_groups');
    assert.deepEqual(Array.from(genes[1].values), [10, 20, 30, 40]);
    assert.deepEqual(genes[1].names, ['g1', 'g2', 'g3', 'g4']);
    const groups = B.boxesOf(MATRIX, ROWS, GROUPS, 'group_genes');
    assert.deepEqual(Array.from(groups[0].values), [1, 10], 'the section\'s rows in group 1');
    assert.deepEqual(groups[0].names, ['A', 'B']);
    assert.deepEqual(groups[4].names, ['Sig'], 'a one-row section');
});

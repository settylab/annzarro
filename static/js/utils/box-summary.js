/**
 * The record of a box: what the Cell-Gene Plot's Box and Violin draw (design-next cellgene-box-legend-083 A.2, A.4, A.8), and
 * the pure functions that make it. A box is a small record, whether the browser makes it from the matrix Dots holds or the
 * server makes it from single cells (A5); the drawing never knows which. This file is the client's oracle: the server's
 * statistics are held to the same numbers (annzarro/tests/data/oracle/box_summary.json, from numpy and matplotlib).
 *
 * A record holds, for the finite values of a box:
 *   n, nNoValue, nZero          the values with a value, those without (NaN, null, infinite: left out and counted), the zeros
 *   min, lower, q1, median, q3, upper, max, mean, sd
 *                               quartiles are numpy's default (linear) quantiles; `lower` and `upper` are the whisker ends;
 *                               `sd` is the population SD (divides by n, as everywhere in the app), 0 for one value
 *   nBelow, nAbove              the values beyond the whiskers
 *   hist                        numpy.histogram of the values, `bins` equal bins from min to max (a box of one distinct
 *                               value over min - 0.5 to max + 0.5, as numpy does)
 *   low, high                   the `extremes` lowest (ascending) and highest (descending) values, NaN where a box has fewer
 * A box with no value has n 0 and NaN everywhere else.
 *
 * Whiskers: Tukey's rule (the lowest value at or above Q1 - 1.5 x IQR and the highest at or below Q3 + 1.5 x IQR, never inside
 * the box: matplotlib's, the default of seaborn, ggplot2 and scanpy) or `range` (min to max, no outliers).
 *
 * Pure, so Node tests cover it.
 */

/** Default number of lowest and highest values a record keeps. */
// export-unused-ok: the figure (slice A2) and the Node test (box-summary.test.mjs) consume it
export const EXTREMES = 20;
/** Default number of histogram bins. */
// export-unused-ok: the figure (slice A2) and the Node test (box-summary.test.mjs) consume it
export const BINS = 256;
/** The most outlier points one plot draws from the browser's records (design A.4). */
// export-unused-ok: the figure (slice A2) and the Node test (box-summary.test.mjs) consume it
export const OUTLIER_CAP = 20000;

/**
 * The most points All values draws in the whole plot (Violin, and offered for a Box of single cells). Measured 2026-12-26: in a 900 x 500 plot 83 % of
 * 5,000 dots of 4 px can be told apart, 68 % of 10,000 and 40 % of 20,000; as SVG a zoom step takes 0.1 to 0.2 s at 5,000. The check and the guide name it too.
 */
export const ALL_VALUES_MAX = 5000;

/**
 * Whether every value of the boxes can be drawn as a point: `points` how many there are, `loaded` whether the boxes hold values, `whole` whether they
 * hold all of them (single cells come as a sample when there are many), `ok` all of it and at most `ALL_VALUES_MAX`.
 * @param {{record: {n: number}, count?: number, values?: ArrayLike<number>}[]} items
 */
export function allValuesOf(items) {
    const points = items.reduce((sum, item) => sum + (item.record ? item.record.n : 0), 0);
    const loaded = items.every((item) => !!item.values);
    const whole = loaded && items.every((item) => !(item.values.length < item.count));
    return { points, loaded, whole, ok: whole && points <= ALL_VALUES_MAX };
}

/** numpy's linear interpolation between a and b at t, in its two forms (`t >= 0.5` counts from b). */
function lerp(a, b, t) {
    return t >= 0.5 ? b - (b - a) * (1 - t) : a + (b - a) * t;
}

/**
 * numpy.quantile(values, p), method 'linear', of values already sorted ascending.
 * @param {ArrayLike<number>} sorted
 * @param {number} p - 0 to 1
 * @returns {number} NaN for no values
 */
// export-unused-ok: the figure (slice A2) and the Node test (box-summary.test.mjs) consume it
export function quantile(sorted, p) {
    const n = sorted.length;
    if (n === 0) return NaN;
    const position = (n - 1) * p;
    const below = Math.floor(position);
    const above = Math.min(below + 1, n - 1);
    return lerp(sorted[below], sorted[above], position - below);
}

/** numpy.histogram(values, bins, range) counts: numpy's edges and its correction of the index at the edges. */
function histogram(sorted, bins, first, last) {
    const counts = new Float64Array(bins);
    const edges = new Float64Array(bins + 1);
    const step = (last - first) / bins;
    for (let i = 0; i <= bins; i++) edges[i] = first + i * step;
    edges[bins] = last;
    const norm = bins / (last - first);
    for (let k = 0; k < sorted.length; k++) {
        const v = sorted[k];
        let i = v === last ? bins - 1 : Math.floor((v - first) * norm);
        if (i < 0) i = 0;
        if (i > bins - 1) i = bins - 1;
        if (v < edges[i]) i -= 1;
        else if (v >= edges[i + 1] && i !== bins - 1) i += 1;
        counts[i] += 1;
    }
    return counts;
}

const NO_BOX = (nNoValue, bins, extremes) => ({
    n: 0, nNoValue, nZero: 0, min: NaN, lower: NaN, q1: NaN, median: NaN, q3: NaN, upper: NaN, max: NaN, mean: NaN, sd: NaN,
    nBelow: 0, nAbove: 0, hist: new Float64Array(bins), low: new Float64Array(extremes).fill(NaN), high: new Float64Array(extremes).fill(NaN),
    bins, extremes
});

/**
 * The record of a box's values.
 * @param {ArrayLike<number>} values - NaN, null and infinite entries are left out and counted
 * @param {{whisker?: number|'range', extremes?: number, bins?: number}} [options] - `whisker`: the multiple of the IQR (1.5) or
 *   `'range'`; `extremes`: how many lowest and highest values to keep; `bins`: the histogram's
 * @returns {Object} the record (see the file's header)
 */
// export-unused-ok: the figure (slice A2) and the Node test (box-summary.test.mjs) consume it
export function summarize(values, { whisker = 1.5, extremes = EXTREMES, bins = BINS } = {}) {
    let n = 0;
    const finite = new Float64Array(values.length);
    for (let i = 0; i < values.length; i++) {
        const v = values[i];
        if (typeof v === 'number' && Number.isFinite(v)) finite[n++] = v;
    }
    const nNoValue = values.length - n;
    if (n === 0) return NO_BOX(nNoValue, bins, extremes);
    const sorted = finite.subarray(0, n).sort();
    const q1 = quantile(sorted, 0.25);
    const median = quantile(sorted, 0.5);
    const q3 = quantile(sorted, 0.75);
    const min = sorted[0];
    const max = sorted[n - 1];
    let lower = min;
    let upper = max;
    if (whisker !== 'range') {
        // matplotlib: the lowest value at or above the fence, but never above Q1; the highest at or below it, never below Q3
        const iqr = q3 - q1;
        const lowFence = q1 - whisker * iqr;
        const highFence = q3 + whisker * iqr;
        let a = 0;
        while (a < n && sorted[a] < lowFence) a++;
        let b = n - 1;
        while (b >= 0 && sorted[b] > highFence) b--;
        lower = a < n && sorted[a] <= q1 ? sorted[a] : q1;
        upper = b >= 0 && sorted[b] >= q3 ? sorted[b] : q3;
    }
    let nZero = 0;
    let sum = 0;
    let nBelow = 0;
    let nAbove = 0;
    for (let i = 0; i < n; i++) {
        const v = sorted[i];
        if (v === 0) nZero++;
        sum += v;
        if (v < lower) nBelow++;
        else if (v > upper) nAbove++;
    }
    const mean = sum / n;
    let ss = 0;
    for (let i = 0; i < n; i++) ss += (sorted[i] - mean) * (sorted[i] - mean);
    const sd = Math.sqrt(ss / n);
    const low = new Float64Array(extremes).fill(NaN);
    const high = new Float64Array(extremes).fill(NaN);
    for (let k = 0; k < Math.min(extremes, n); k++) {
        low[k] = sorted[k];
        high[k] = sorted[n - 1 - k];
    }
    const first = min === max ? min - 0.5 : min;
    const last = min === max ? max + 0.5 : max;
    return { n, nNoValue, nZero, min, lower, q1, median, q3, upper, max, mean, sd, nBelow, nAbove, hist: histogram(sorted, bins, first, last),
        low, high, bins, extremes };
}

/**
 * The record of the values `a * x + b` (a straight-line map, `a > 0`: a scaling of the plot's value axis), without the values:
 * every number but the counts follows the map, the histogram does not change. Equals `summarize` of the mapped values, to
 * rounding, as long as the whiskers still pick the same values (an increasing map keeps the order).
 * @param {Object} record
 * @param {number} a - above 0
 * @param {number} b
 */
// export-unused-ok: the figure (slice A2) and the Node test (box-summary.test.mjs) consume it
export function scaleRecord(record, a, b = 0) {
    if (!(a > 0)) throw new RangeError('scaleRecord needs a slope above 0');
    const map = (x) => a * x + b;
    const mapAll = (xs) => Float64Array.from(xs, map);
    return { ...record, min: map(record.min), lower: map(record.lower), q1: map(record.q1), median: map(record.median), q3: map(record.q3),
        upper: map(record.upper), max: map(record.max), mean: map(record.mean), sd: a * record.sd,
        low: mapAll(record.low), high: mapAll(record.high) };
}

/**
 * The outlier points of a record that are drawn: the kept extremes beyond the whiskers, lowest first then highest.
 * @param {Object} record
 * @returns {{values: number[], notDrawn: number}} `notDrawn`: the values beyond the whiskers the record does not hold
 */
// export-unused-ok: the figure (slice A2) and the Node test (box-summary.test.mjs) consume it
export function outliersOf(record) {
    const values = [];
    for (const v of record.low) if (v < record.lower) values.push(v);
    for (const v of record.high) if (v > record.upper) values.push(v);
    return { values, notDrawn: record.nBelow + record.nAbove - values.length };
}

/**
 * Cap the outliers a plot draws: the most extreme of each box first, round robin across the boxes, until `limit` points.
 * @param {Object[]} records
 * @param {number} [limit] - OUTLIER_CAP
 * @returns {{points: number[][], drawn: number, notDrawn: number}} `points[i]` the outlier values kept for box i; `notDrawn`
 *   counts everything beyond a whisker that is not in them (the records' own cap and this one)
 */
// export-unused-ok: the figure (slice A2) and the Node test (box-summary.test.mjs) consume it
export function capOutliers(records, limit = OUTLIER_CAP) {
    const ranked = records.map((r) => {
        const { values } = outliersOf(r);
        // the farthest beyond its whisker first
        return values.slice().sort((x, y) => distance(r, y) - distance(r, x));
    });
    const points = records.map(() => []);
    let drawn = 0;
    for (let round = 0; drawn < limit; round++) {
        let any = false;
        for (let i = 0; i < ranked.length && drawn < limit; i++) {
            if (round < ranked[i].length) { points[i].push(ranked[i][round]); drawn++; any = true; }
        }
        if (!any) break;
    }
    const beyond = records.reduce((s, r) => s + r.nBelow + r.nAbove, 0);
    return { points, drawn, notDrawn: beyond - drawn };
}

const distance = (r, v) => (v < r.lower ? r.lower - v : v - r.upper);

/**
 * A violin's density: the box's 256-bin histogram smoothed by a Gaussian of Scott's bandwidth (SD x n^(-1/5), the default of
 * scipy, seaborn and scanpy; not below one bin), at `points` equally spaced places from the box's minimum to its maximum, and
 * nowhere else (no tail past the data). It is rescaled to integrate to 1 over that range (the kernel's mass past an end is
 * not lost to the plot). A box of one distinct value has no density.
 * @param {ArrayLike<number>} hist - counts of equal bins from lo to hi
 * @param {number} lo
 * @param {number} hi
 * @param {number} n - the values in the histogram
 * @param {number} sd
 * @param {number} [points]
 * @returns {{x: Float64Array, y: Float64Array, bandwidth: number}|null}
 */
// export-unused-ok: the figure (slice A2) and the Node test (box-summary.test.mjs) consume it
export function densityOf(hist, lo, hi, n, sd, points = 128) {
    if (!(hi > lo) || !(n > 0)) return null;
    const bins = hist.length;
    const width = (hi - lo) / bins;
    const bandwidth = Math.max(Number.isFinite(sd) && sd > 0 ? sd * Math.pow(n, -0.2) : 0, width);
    const x = new Float64Array(points);
    const y = new Float64Array(points);
    const reach = 5 * bandwidth;
    const norm = 1 / (Math.sqrt(2 * Math.PI) * bandwidth * n);
    for (let k = 0; k < points; k++) {
        x[k] = k === points - 1 ? hi : lo + ((hi - lo) * k) / (points - 1);
        let sum = 0;
        // only the bins within the kernel's reach
        const from = Math.max(0, Math.floor((x[k] - reach - lo) / width));
        const to = Math.min(bins - 1, Math.ceil((x[k] + reach - lo) / width));
        for (let j = from; j <= to; j++) {
            if (!hist[j]) continue;
            const d = (x[k] - (lo + (j + 0.5) * width)) / bandwidth;
            sum += hist[j] * Math.exp(-0.5 * d * d);
        }
        y[k] = sum * norm;
    }
    let area = 0;
    for (let k = 1; k < points; k++) area += 0.5 * (y[k] + y[k - 1]) * (x[k] - x[k - 1]);
    if (area > 0) for (let k = 0; k < points; k++) y[k] /= area;
    return { x, y, bandwidth };
}

/**
 * The boxes of the matrix Dots holds (design A.2).
 *  - `gene_groups`: one box per row, holding the row's value in every group (a one-row section is a row like any other).
 *  - `group_genes`: for each section, one box per group, holding the group's value for every row of the section; a one-row
 *    section has one value per group, so each of its boxes holds one value.
 * @param {{values: Float64Array, rows: number, groups: number}} matrix - row-major, `values[r * groups + g]`
 * @param {{label: string, kind?: string, section?: {index: number, title?: string}}[]} rows - the row of each matrix row
 * @param {{label: string}[]} groupInfo - the label of each group
 * @param {'gene_groups'|'group_genes'} boxes
 * @param {{whisker?: number|'range', extremes?: number, bins?: number}} [options] - `summarize`'s
 * @returns {{label: string, section: {index: number, title: string}|null, row: number|null, group: number|null, count: number,
 *   record: Object, values: Float64Array, names: string[]}[]} `count`: how many values the box could hold (groups, or rows of the section);
 *   `values` and `names` the values it was made from and what each is (the group, or the row), for the points of All values
 */
// export-unused-ok: the figure (slice A2) and the Node test (box-summary.test.mjs) consume it
export function boxesOf(matrix, rows, groupInfo, boxes, options = {}) {
    const { values, groups: G } = matrix;
    const R = matrix.rows;
    const out = [];
    if (boxes === 'group_genes') {
        const order = [];
        const bySection = new Map();
        rows.forEach((row, r) => {
            const key = row.section ? row.section.index : 0;
            if (!bySection.has(key)) { bySection.set(key, { section: row.section || null, rows: [] }); order.push(key); }
            bySection.get(key).rows.push(r);
        });
        for (const key of order) {
            const { section, rows: members } = bySection.get(key);
            for (let g = 0; g < G; g++) {
                const held = Float64Array.from(members, (r) => values[r * G + g]);
                out.push({ label: groupInfo[g] ? groupInfo[g].label : String(g), section: section && { index: section.index, title: section.title || '' },
                    row: null, group: g, count: members.length, record: summarize(held, options), values: held, names: members.map((r) => (rows[r] ? rows[r].label : String(r))) });
            }
        }
        return out;
    }
    const names = Array.from({ length: G }, (_, g) => (groupInfo[g] ? groupInfo[g].label : String(g)));
    for (let r = 0; r < R; r++) {
        const section = rows[r] && rows[r].section;
        const held = values.subarray(r * G, (r + 1) * G);
        out.push({ label: rows[r] ? rows[r].label : String(r), section: section ? { index: section.index, title: section.title || '' } : null, oneRow: !!rows[r] && rows[r].kind === 'set',
            row: r, group: null, count: G, record: summarize(held, options), values: held, names });
    }
    return out;
}

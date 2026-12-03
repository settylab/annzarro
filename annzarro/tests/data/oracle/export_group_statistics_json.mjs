// Writes group_statistics.json: the Cell-Gene statistics and scalings as the browser computes them (static/js/utils/cell-gene-model.js:
// statisticColumn, meanVsRest, pooledReference, scale, combineRows; panels/cell-gene/sections.js: acrossGroups), on seeded moments
// that include an empty group, a group of one cell, a constant gene, a group with no expressing cell and negative values. The
// server's port (annzarro/core/group_statistics.py, slice A7a) is held to it within 1e-12 relative, NaN where the JS gives NaN
// (null in the file); a Node test (annzarro/tests/js/group-statistics-oracle.test.mjs) re-runs the JS on the same inputs, so
// neither side can drift alone.
//
//     node annzarro/tests/data/oracle/export_group_statistics_json.mjs            (--check: compare, exit 1 if stale)
import { writeFileSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { statisticColumn, pooledReference, scale, combineRows, SCALINGS, ROW_STEPS } from '../../../../static/js/utils/cell-gene-model.js';
import { acrossGroups } from '../../../../static/js/panels/cell-gene/sections.js';
import { STATISTIC_IDS } from '../../../../static/js/utils/cell-grouping.js';
import { narrowMoments } from '../../../../static/js/utils/drawn-groups.js';

const OUT = join(dirname(fileURLToPath(import.meta.url)), 'group_statistics.json');

/** mulberry32: a small seeded generator, so the file is the same on every machine. */
function rng(seed) {
    let a = seed >>> 0;
    return () => {
        a = (a + 0x6D2B79F5) >>> 0;
        let t = a;
        t = Math.imul(t ^ (t >>> 15), t | 1);
        t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
}

/** The five moments of each group of cells, at a threshold, summed as the server sums them (plain float64 adds). */
function momentsOf(groupsOfValues, threshold) {
    const out = [];
    for (const values of groupsOfValues) {
        let n = 0, sum = 0, sumsq = 0, nAbove = 0, sumAbove = 0;
        for (const v of values) {
            n += 1; sum += v; sumsq += v * v;
            if (v > threshold) { nAbove += 1; sumAbove += v; }
        }
        out.push(n, sum, sumsq, nAbove, sumAbove);
    }
    return Float64Array.from(out);
}

const round = (v) => Math.round(v * 1e6) / 1e6;
/** One gene's cells in each group: `sizes[g]` values drawn by `draw`. */
function cells(random, sizes, draw) {
    return sizes.map((k) => Array.from({ length: k }, () => round(draw(random))));
}

const random = rng(20261202);
const SIZES = [40, 0, 1, 7, 120, 3];                          // an empty group, a group of one cell
const genes = {
    expressed: cells(random, SIZES, (r) => (r() < 0.3 ? 0 : r() * 5)),
    signed: cells(random, SIZES, (r) => (r() - 0.6) * 4),
    constant: SIZES.map((k) => Array(k).fill(2.5)),
    none_expressing: cells(random, SIZES, (r) => (r() < 0.9 ? 0 : -r())),        // only zeros and negatives
    large_offset: cells(random, SIZES, (r) => 1e6 + r())
};
const THRESHOLDS = { expressed: 0, signed: 0.5, constant: 0, none_expressing: 0, large_offset: 1e6 + 0.5 };
const G = SIZES.length;
const sizes = Float64Array.from(SIZES);
const moments = Object.fromEntries(Object.entries(genes).map(([k, v]) => [k, momentsOf(v, THRESHOLDS[k])]));

const nums = (a) => Array.from(a, (v) => (Number.isNaN(v) ? null : v));
const columns = [];
for (const [gene, m] of Object.entries(moments)) {
    for (const stat of STATISTIC_IDS) {
        if (stat === 'count' && columns.some((c) => c.stat === 'count')) continue;      // the sizes: once
        columns.push({ gene, stat, values: nums(statisticColumn(stat, stat === 'count' ? null : m, G, sizes)) });
    }
}
const references = [];
for (const [gene, m] of Object.entries(moments)) {
    for (const counted of [null, [1, 1, 0, 1, 0, 1]]) {
        const ref = pooledReference(m, G, counted ? Uint8Array.from(counted) : undefined);
        const [mean, sd] = [ref.mean, ref.sd].map((v) => (Number.isNaN(v) ? null : v));
        references.push({ gene, counted, mean, sd });
    }
}
// matrices: rows of statistic columns with missing values, a constant row and a constant column; each held once, with
// its pooled references, every scaling of it and acrossGroups of each row
const pair = (x) => [Number.isNaN(x.mean) ? null : x.mean, Number.isNaN(x.sd) ? null : x.sd];
const matrices = [];
const rowGenes = Object.keys(moments);
for (const stat of ['mean', 'sd', 'mean_vs_rest']) {          // the oracle folder's size budget: three are enough
    const rows = rowGenes.map((gene) => statisticColumn(stat, moments[gene], G, sizes));
    const values = new Float64Array(rows.length * G);
    rows.forEach((col, r) => values.set(col, r * G));
    const refs = rowGenes.map((gene) => pooledReference(moments[gene], G));
    const scaled = {};
    for (const scaling of SCALINGS) {
        scaled[scaling] = nums(scale({ values, rows: rows.length, groups: G }, scaling, scaling === 'z_pooled' ? refs : undefined));
    }
    matrices.push({ stat, rows: rows.length, groups: G, values: nums(values), references: refs.map(pair), scaled,
        across: rowGenes.map((_, r) => pair(acrossGroups(values, r, G))) });
}
// groups turned off (utils/drawn-groups.js): the plot narrows the moments to the groups that are on before the model, so
// the rest of mean_vs_rest, the pooled reference and the scalings are over those; groups 1 and 4 off
const ON = [0, 2, 3, 5];
const map = { count: ON.length, index: Int32Array.from(ON) };
const narrowed = narrowMoments(moments.signed, map);
const offRef = pooledReference(narrowed, ON.length);
const offColumn = statisticColumn('mean_vs_rest', narrowed, ON.length);
const off = { gene: 'signed', on: ON, mean_vs_rest: nums(offColumn), reference: pair(offRef),
    z_pooled: nums(scale({ values: offColumn, rows: 1, groups: ON.length }, 'z_pooled', [offRef])) };
const combined = [];
for (const step of ROW_STEPS) {
    for (const stat of STATISTIC_IDS.filter((s) => s !== 'count')) {
        for (const set of [['expressed', 'constant', 'signed', 'none_expressing'], ['signed', 'large_offset']]) {
            combined.push({ step, stat, genes: set, values: nums(combineRows(step, stat, set.map((g) => moments[g]), G)) });
        }
    }
}
const body = { _comment: 'Written by export_group_statistics_json.mjs from the browser\'s own functions; do not edit.', sizes: SIZES,
    moments: Object.fromEntries(Object.entries(moments).map(([k, m]) => [k, Array.from(m)])),
    columns, references, matrices, off, combined };
const text = JSON.stringify(body) + '\n';
if (process.argv.includes('--check')) {
    const old = readFileSync(OUT, 'utf8');
    if (old !== text) { console.error('group_statistics.json is stale: run the script'); process.exit(1); }
    console.log('group_statistics.json is current');
} else {
    writeFileSync(OUT, text);
    console.log(`wrote ${OUT} (${text.length} bytes)`);
}

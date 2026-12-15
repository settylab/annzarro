/**
 * The items of the boxes of single cells, one per gene in each group (0.9.1 swarm design 2): "Gene, over cells" split by the groups and
 * "Group, over cells". Pure (no DOM, no page state): from a `boxes` reply over `group_cells` it makes the items draw-box.js draws, with
 * the boxes of a tick side by side (`cluster`, `dodge`), their colours, the legend and the readability counts.
 *
 * One reply serves both orientations (features x groups): the entry only chooses what a tick is.
 *  - `gene_cells`: a tick is a group; the boxes of the tick are the section's genes; the colour follows the gene's name.
 *  - `group_cells`: a tick is a gene; the boxes of the tick are the groups, in the app's group colours.
 */
import { paletteColours } from '../../utils/palettes.js';
import { scaleRecord } from '../../utils/box-summary.js';
import { GAP_COLOUR } from '../../utils/plot-theme.js';

/** More boxes than this in one tick cannot be told apart (design 2.4); above `NARROW_PER_SLOT` they are narrower than about 3 px. */
export const CROWDED_PER_SLOT = 12;
export const NARROW_PER_SLOT = 24;

/**
 * The colour of each gene, by name: a categorical palette in the order of first appearance in the plan's rows, so it follows the gene's name
 * and never its rank (design 2.3).
 * @param {Array<{kind: string, label: string}>} rows - the plan's rows
 * @param {string} [palette] - the stored `box.palette`
 * @returns {Map<string, string>}
 */
// export-unused-ok: the Node test (cell-boxes.test.mjs) holds it
export function geneColours(rows, palette) {
    const names = [...new Set(rows.filter((r) => r.kind !== 'empty').map((r) => r.label))];
    const colours = paletteColours(palette || 'default', names.length);
    return new Map(names.map((n, i) => [n, colours[i]]));
}

/**
 * A gene's mean, SD, minimum and maximum over all its cells, pooled exactly from its records in each group.
 * @param {Object[]} records
 * @returns {{n: number, mean: number, sd: number, min: number, max: number}|null}
 */
// export-unused-ok: the Node test (cell-boxes.test.mjs) holds it
export function pooled(records) {
    let n = 0;
    let total = 0;
    let squares = 0;
    let lo = Infinity;
    let hi = -Infinity;
    for (const r of records) {
        if (!(r.n > 0)) continue;
        n += r.n;
        total += r.n * r.mean;
        squares += r.n * (r.sd * r.sd + r.mean * r.mean);
        lo = Math.min(lo, r.min);
        hi = Math.max(hi, r.max);
    }
    if (!n) return null;
    const mean = total / n;
    return { n, mean, sd: Math.sqrt(Math.max(0, squares / n - mean * mean)), min: lo, max: hi };
}

/**
 * The map of Scale per gene across all its cells: `a * x + b`, or null for `none` and `group` (single cells have no group scaling).
 * A gene with no spread is 0 (as the matrix's scalings make it): `a` 0 flags it.
 */
// export-unused-ok: the Node test (cell-boxes.test.mjs) holds it
export function scaleOf(scaling, pool) {
    if (!pool || scaling === 'none' || scaling === 'group' || !scaling) return null;
    const span = scaling === 'var' ? pool.max - pool.min : pool.sd;
    if (!(span > 0)) return { a: 0, b: 0 };
    return { a: 1 / span, b: -(scaling === 'var' ? pool.min : pool.mean) / span };
}

function scaled(record, map) {
    if (!map || !(record.n > 0)) return record;
    if (map.a === 0) {
        const zero = (xs) => xs.map((v) => (Number.isNaN(v) ? v : 0));
        return { ...record, min: 0, lower: 0, q1: 0, median: 0, q3: 0, upper: 0, max: 0, mean: 0, sd: 0, low: zero(record.low), high: zero(record.high) };
    }
    return scaleRecord(record, map.a, map.b);
}

/**
 * @param {Object} input
 * @param {Object} input.reply - the result frame (`over: 'group_cells'`: `groups`, `groups_off`, `boxes`, `features`)
 * @param {Object[]} input.records - `readBoxes` of it, one per `reply.boxes`
 * @param {{offsets: Uint32Array, rows: Uint32Array, values: Float32Array, total: number}|null} input.points - `readPoints` of it
 * @param {{rows: Array<{kind: string, section: number, title: string, label: string, key: string|null}>, features: Array<{key: string}>}} input.plan
 * @param {'gene_cells'|'group_cells'} input.arrangement
 * @param {string} input.scaling - cell-gene-model.js SCALINGS
 * @param {{names: string[], colours: Array<string|null>, rank: Map<number, number>}} input.groups - by reply index: the grouping's names and colours, and the order drawn
 * @param {string} [input.palette] - `box.palette`
 * @param {(row: number) => string} [input.cellName] - a cell's name by its dataset row
 * @returns {{items: Object[], rows: Object[], legend: {kind: 'genes'|'groups', entries: Array<{label: string, colour: string}>}, perSlot: number}}
 */
export function cellBoxItems({ reply, records, points, plan, arrangement, scaling, groups, palette, cellName }) {
    const featureOf = new Map(plan.features.map((f, i) => [f.key, i]));
    const byBox = new Map();                           // `${feature}:${group}` -> index in reply.boxes
    reply.boxes.forEach((b, i) => byBox.set(`${b.row}:${b.group}`, i));
    // the groups drawn: one the plot leaves out (off in the grouping, unticked here) has no rank, so no boxes and no legend entry
    const on = [...new Set(reply.boxes.map((b) => b.group))].filter((g) => groups.rank.has(g)).sort((a, b) => groups.rank.get(a) - groups.rank.get(b));
    const colourOf = geneColours(plan.rows, palette);
    // each feature's Scale, pooled over every cell of its groups
    const maps = plan.features.map((_, f) => scaleOf(scaling, pooled(on.map((g) => records[byBox.get(`${f}:${g}`)]).filter(Boolean))));
    const rowList = plan.rows.filter((r) => r.kind !== 'empty' && featureOf.has(r.key));
    const items = [];
    const rows = [];
    const unit = 'cells';
    const section = (row) => ({ index: row.section, title: row.title });
    const make = (row, g, extra) => {
        const f = featureOf.get(row.key);
        const i = byBox.get(`${f}:${g}`);
        if (i === undefined) return null;
        const record = scaled(records[i], maps[f]);
        let values;
        let names;
        if (points) {
            const lo = points.offsets[g];
            const hi = points.offsets[g + 1];
            values = Float64Array.from({ length: hi - lo }, (_, k) => {
                const v = points.values[f * points.total + lo + k];
                return maps[f] && Number.isFinite(v) ? maps[f].a * v + maps[f].b : v;
            });
            const cells = points.rows.subarray(lo, hi);
            names = { length: cells.length, at: (k) => (cellName ? cellName(cells[k]) : `cell ${cells[k]}`) };
        }
        return { feature: f, section: section(row), row: null, group: g, groupName: groups.names[g] || '', count: reply.groups[g].n, record, unit, values, drawn: values ? values.length : 0,
            pointName: names && names.at, ...(row.kind === 'set' ? { scoredBy: { method: row.method, layer: row.layer } } : {}), ...extra };
    };
    const perSlot = arrangement === 'gene_cells' ? [...new Set(rowList.map((r) => r.section))].reduce((most, s) => Math.max(most, rowList.filter((r) => r.section === s).length), 0)
        : on.length;
    if (arrangement === 'gene_cells') {
        // a run of group ticks per section; inside a group the section's rows side by side, each in its gene's colour
        const sections = [...new Set(rowList.map((r) => r.section))];
        for (const s of sections) {
            const inside = rowList.filter((r) => r.section === s);
            for (const g of on) {
                inside.forEach((row, k) => {
                    const item = make(row, g, { label: `${row.label} · ${groups.names[g] || ''}`, cluster: `${s}:${g}`, clusterLabel: groups.names[g] || '',
                        dodge: { k, m: inside.length }, colour: colourOf.get(row.label) });
                    if (item) { item.row = rows.length; rows.push({ kind: row.kind, label: row.label, section: item.section }); items.push(item); }
                });
            }
        }
        const labels = [...new Set(rowList.map((r) => r.label))];
        return { items, rows, legend: { kind: 'genes', entries: labels.map((label) => ({ label, colour: colourOf.get(label) })) }, perSlot };
    }
    // Group, over cells: a tick per gene (in the plan's row order, sections in runs); inside it the groups side by side in their colours
    rowList.forEach((row, r) => {
        on.forEach((g, k) => {
            const item = make(row, g, { label: `${groups.names[g] || ''} · ${row.label}`, cluster: `r${r}`, clusterLabel: row.label,
                dodge: { k, m: on.length }, colour: groups.colours[g] || GAP_COLOUR });
            if (item) { item.row = rows.length; rows.push({ kind: row.kind, label: row.label, section: item.section }); items.push(item); }
        });
    });
    return { items, rows, legend: { kind: 'groups', entries: on.map((g) => ({ label: groups.names[g] || '', colour: groups.colours[g] || GAP_COLOUR })) }, perSlot };
}

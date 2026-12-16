/**
 * Categorical columns with many categories, up to one per cell
 * (static/js/utils/categories.js, annzarro/core/categories.py).
 *
 *  - Past 64 categories a plot is coloured by colour group: categories ranked
 *    by their points, rank r in colour r mod 64, one trace and one legend
 *    entry per colour naming its largest categories ("k0, k64, k128 +N
 *    more"). v0.4.0 drew a trace and a legend entry per category and hung at
 *    a few thousand; at a one-per-cell column it asked for every category
 *    (a GB-sized reply at 95.6M cells) and then failed on it.
 *  - The colour request for such a column asks for the labels of the points
 *    only (categories=used), not the column's list.
 *  - The hover names each point's exact category.
 *
 * Run:  node --test annzarro/tests/js/many-categories.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = {
    addEventListener() {}, location: { href: 'http://localhost/' }, Config: {},
    getComputedStyle: () => ({ position: 'relative' })
};
function mkEl(tag) {
    return {
        tagName: tag, style: {}, dataset: {}, children: [], _attrs: {}, innerHTML: '', className: '',
        classList: { add() {}, remove() {} },
        appendChild(c) { this.children.push(c); return c; }, insertBefore(c) { this.children.push(c); return c; },
        querySelectorAll: () => [], querySelector: () => null, remove() {}, setAttribute(k, v) { this._attrs[k] = v; }
    };
}
globalThis.document = {
    createElement: mkEl, getElementById: () => null, body: mkEl('body'),
    addEventListener() {}, removeEventListener() {}, dispatchEvent() {}
};
globalThis.Plotly = new Proxy({}, { get: () => () => Promise.resolve() });
const chain = new Proxy(function () {}, {
    get: (_t, p) => (p === 'length' ? 0 : p === Symbol.iterator ? [][Symbol.iterator] : () => chain),
    apply: () => chain
});
globalThis.jQuery = () => chain;
globalThis.$ = globalThis.jQuery;
globalThis.fetch = async () => ({ ok: false, statusText: 'test' });

const { CacheManager } = await import('../../../static/js/cache-manager.js');
const { DataManager } = await import('../../../static/js/data-manager.js');
const { loadAxisData, hoverTemplateFor } = await import('../../../static/js/panels/plot-utilities/plot-make.js');
const { processCategories, isLegendProxy } = await import('../../../static/js/panels/plot-utilities/plot-make-helper.js');
const { groupColours } = await import('../../../static/js/panels/plot-utilities/colors.js');
const { classifyError } = await import('../../../static/js/utils/coverage.js');
const cats = await import('../../../static/js/utils/categories.js');

const DS = '/data/many.zarr';
const N = 6;
const NAMES = Array.from({ length: N }, (_, i) => `cell${i}`);
const BARCODES = NAMES.map((_, i) => `BC${i}-1`);

function json(body, status = 200) {
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

/** A fake server whose obs column `barcode` has 2,000,000 categories (metadata). */
function installServer() {
    const calls = [];
    globalThis.fetch = async (url) => {
        const u = new URL(url, 'http://localhost');
        const q = Object.fromEntries(u.searchParams);
        const path = u.pathname.replace('/api/v1/data/', '');
        calls.push({ path, q });
        if (path === 'dataset_structure') {
            return json({ n_obs: N, n_vars: 1, obs: { columns: ['barcode', 'few'], columns_info: {
                barcode: { type: 'categorical', n_categories: 2000000 },
                few: { type: 'categorical', n_categories: 2 } } } });
        }
        if (path === 'subset') return json({ subset: null, key: null, n: N, n_total: N, n_eligible: N,
                                              defaults: { threshold: 100, size: 50, seed: 0 } });
        if (path === 'cells') return json({ cells: NAMES });
        if (path === 'genes') return json({ genes: ['g0'] });
        if (path === 'obs' && q.columns === 'barcode' && q.categories === 'ranked') {
            // the column's ranking over all its cells: cell i's category has rank N-1-i
            const buf = new ArrayBuffer(4 + 4 * N);
            new Uint8Array(buf, 0, 4).set([0x5b, 0x5d, 0x20, 0x20]);   // "[]  "
            const codes = new Int32Array(buf, 4, N);
            for (let i = 0; i < N; i++) codes[i] = N - 1 - i;
            return new Response(buf, { status: 200, headers: {
                'Content-Type': 'application/octet-stream', 'X-Annzarro-Encoding': 'categorical',
                'X-Annzarro-Shape': String(N), 'X-Annzarro-Dtype': 'int32', 'X-Annzarro-Categories-Bytes': '4',
                'X-Annzarro-Categories-Used': '2000000', 'X-Annzarro-Categories-Order': 'ranked',
                'X-Annzarro-Categories-Total': '2000000' } });
        }
        if (path === 'obs' && q.columns === 'barcode') {
            // what the server sends for hover/table: these rows' labels only
            return json({ data: { barcode: BARCODES }, categories: { barcode: BARCODES },
                          n_categories: { barcode: 2000000 } });
        }
        if (path === 'obs' && q.columns === 'few') {
            return json({ data: { few: NAMES.map((_, i) => (i % 2 ? 'b' : 'a')) }, categories: { few: ['a', 'b'] } });
        }
        return json({ data: [] });
    };
    return calls;
}

async function open() {
    CacheManager.clear();
    const calls = installServer();
    await DataManager.setCurrentDataset(DS, true);
    calls.length = 0;
    return calls;
}

test('colouring a column with more than 64 categories: labels of the points, ranks of the whole column', async () => {
    const calls = await open();
    const loaded = await loadAxisData({ type: 'obs', key: 'barcode', column: '' }, 'cells', null, { role: 'colour' });
    assert.deepEqual(loaded.values, BARCODES);
    const obs = calls.filter(c => c.path === 'obs' && c.q.category_ranks === undefined);
    assert.deepEqual(obs.map(c => c.q.categories).sort(), ['ranked', 'used']);
    // the colour entries' stored codes and cells: the 63 largest ranks of 2,000,000, never every category
    const asked = calls.filter(c => c.q.category_ranks !== undefined).map(c => c.q.category_ranks.split(',').length);
    assert.deepEqual(asked, [63]);
    assert.ok(loaded.rankOf instanceof Map);
    BARCODES.forEach((b, i) => assert.equal(loaded.rankOf.get(b), N - 1 - i));
});

test('up to 64 categories a colouring asks for every category', async () => {
    const calls = await open();
    const loaded = await loadAxisData({ type: 'obs', key: 'few', column: '' }, 'cells', null, { role: 'colour' });
    assert.equal(loaded.type, 'categorical');
    assert.equal(calls.find(c => c.path === 'obs').q.categories, 'all');
});

test('hover and table load a one-per-cell column as before', async () => {
    const calls = await open();
    const loaded = await loadAxisData({ type: 'obs', key: 'barcode', column: '' }, 'cells');
    assert.deepEqual(loaded.values, BARCODES);
    assert.equal(calls.find(c => c.path === 'obs').q.categories, undefined);
});

test('frequency ranks: most cells first, ties by category, in linear time', () => {
    const r = cats.frequencyRanks(Uint32Array.from([3, 0, 5, 3, 1, 5]));
    assert.deepEqual(Array.from(r.order), [2, 5, 0, 3, 4]);
    assert.deepEqual(Array.from(r.rankOf), [2, -1, 0, 3, 4, 1]);
    assert.equal(r.used, 5);
    const ones = cats.frequencyRanks(new Uint32Array(1e6).fill(1));
    assert.equal(ones.used, 1e6);
    assert.equal(ones.order[999999], 999999);
});

test('a colour group names its largest categories on the plot, then how many more', () => {
    assert.equal(cats.groupLegendName(['S1', 'S7', 'S12', 'S20', 'S33']), 'S1, S7, S12 +2 more');
    assert.equal(cats.groupLegendName(['S5', 'S69']), 'S5, S69');
    assert.equal(cats.groupLegendName(['S1', 'S7', 'S12', ...Array(1000).fill(null)]), 'S1, S7, S12 +1,000 more');
    assert.equal(cats.groupOf(130), 2);
});

/**
 * `nCategories` categories, category k holding `base - k` points (distinct
 * sizes, so the frequency order is k0, k1, k2, ...), plus a few points with
 * no value, shuffled.
 */
function panel(nCategories, base = nCategories + 20) {
    const categories = Array.from({ length: nCategories }, (_, i) => `k${i}`);
    const color = [];
    categories.forEach((c, k) => { for (let j = 0; j < base - k; j++) color.push(c); });
    for (let j = 0; j < 30; j++) color.push(null);
    const shuffled = color.map((_, i) => color[(i * 7919) % color.length]);
    const cells = shuffled.map((_, i) => `c${i}`);
    return {
        settings: { hideNaN: false, hideOutliers: false, tableFilter: 'none', z: null, pointSize: 4, pointOpacity: 1,
                    categoryPalette: 'hue' },
        data: { entities: 'cells', cells, x: { values: cells.map((_, i) => i) }, y: { values: cells.map((_, i) => -i) },
                color: shuffled, colorType: 'categorical', colorCategories: categories },
        categories
    };
}

/** The column's ranking, as the server sends it: category k has rank k. */
const columnRanks = (categories) => new Map(categories.map((c, k) => [c, k]));

function colourOfEach(traces) {
    const out = new Map();
    for (const t of traces.filter(t => !isLegendProxy(t) && t._azLabels)) {
        t._azLabels.forEach(l => out.set(l, t.marker.color));
    }
    return out;
}

test('hundreds of categories: 64 colour groups by rank, one legend entry each, every point drawn', () => {
    const { settings, data } = panel(500);
    data.colorRankOf = columnRanks(data.colorCategories);
    // categories listed in an order unrelated to their ranks
    const traces = processCategories(settings, data, data.colorCategories.slice().reverse());
    const legend = traces.filter(isLegendProxy);
    const points = traces.filter(t => !isLegendProxy(t));
    const groups = points.filter(t => t._azLabels);
    assert.equal(groups.length, cats.GROUP_COLOURS);
    assert.equal(legend.length, cats.GROUP_COLOURS + 1);               // and NA
    assert.equal(points.reduce((n, t) => n + t.x.length, 0), data.color.length);
    // colour group g is led by rank g: k0 leads group 0, with k64, k128, ...
    const first = groups.find(t => t.name.startsWith('k0,'));
    assert.ok(first, groups.map(t => t.name).slice(0, 5).join(' | '));
    assert.equal(first.name, 'k0, k64, k128 +5 more');
    for (const t of groups) {
        const members = new Set();
        t.customdata.forEach((cell, j) => {
            assert.equal(t._azLabels[j], data.color[Number(cell.slice(1))]);
            assert.equal(t.hovertext[j], `<br>${t._azLabels[j]}`);
            members.add(Number(t._azLabels[j].slice(1)) % cats.GROUP_COLOURS);
        });
        assert.equal(members.size, 1, `${t.name}: one colour group`);
        assert.match(hoverTemplateFor(t, settings, data), /%\{hovertext\}<extra><\/extra>$/);
    }
});

test('colour groups: the ten largest get ten clearly different colours, and no two neighbours are alike', () => {
    // CIELAB distance (D65): 25 or more reads as clearly different colours
    const rgbOf = (c) => {
        if (!c.startsWith('hsl')) { const n = parseInt(c.slice(1), 16); return [n >> 16, (n >> 8) & 255, n & 255].map(v => v / 255); }
        const [h, sat, l] = c.slice(4, -1).split(',').map(v => parseFloat(v));
        const S = sat / 100, L = l / 100, a = S * Math.min(L, 1 - L);
        const f = (k0) => { const k = (k0 + h / 30) % 12; return L - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)); };
        return [f(0), f(8), f(4)];
    };
    const labOf = (c) => {
        const [r, g, b] = rgbOf(c).map(v => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
        const xyz = [(0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047, 0.2126 * r + 0.7152 * g + 0.0722 * b,
                     (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883].map(t => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116));
        return [116 * xyz[1] - 16, 500 * (xyz[0] - xyz[1]), 200 * (xyz[1] - xyz[2])];
    };
    const far = (a, b) => {
        const p1 = labOf(a), p2 = labOf(b);
        return Math.hypot(p1[0] - p2[0], p1[1] - p2[1], p1[2] - p2[2]) >= 25;
    };
    const p = groupColours(cats.GROUP_COLOURS);
    assert.equal(new Set(p).size, cats.GROUP_COLOURS);
    // hex only: utils/gl-colors.js draws per-point colours itself for hex and rgb() scales
    assert.ok(p.every(c => /^#[0-9a-f]{6}$/.test(c)), p.find(c => !/^#[0-9a-f]{6}$/.test(c)));
    for (let i = 1; i < p.length; i++) assert.ok(far(p[i - 1], p[i]), `${i}: ${p[i - 1]} ${p[i]}`);
    for (let i = 0; i < 10; i++) for (let j = i + 1; j < 10; j++) assert.ok(far(p[i], p[j]), `${p[i]} ${p[j]}`);
    // a continuous palette is stepped through, not walked
    const v = groupColours(cats.GROUP_COLOURS, 'viridis');
    assert.equal(new Set(v).size, cats.GROUP_COLOURS);
    assert.notEqual(v[1], groupColours(cats.GROUP_COLOURS, 'viridis').sort()[1]);
});


test('a category keeps its colour across parts and a table filter', () => {
    const { settings, data } = panel(500);
    const rankOf = columnRanks(data.colorCategories);
    const view = (keep) => {
        const idx = data.color.map((_, i) => i).filter(keep);
        return { ...data, colorRankOf: rankOf, color: idx.map(i => data.color[i]), cells: idx.map(i => data.cells[i]),
                 x: { values: idx.map(i => data.x.values[i]) }, y: { values: idx.map(i => data.y.values[i]) } };
    };
    // two parts that hold different sizes of the same categories: ranked by
    // the cells shown, their colours would differ
    const part0 = view(i => i % 3 === 0), part1 = view(i => i % 3 !== 0 && data.color[i] !== 'k0');
    const whole = colourOfEach(processCategories(settings, view(() => true), data.colorCategories));
    const c0 = colourOfEach(processCategories(settings, part0, data.colorCategories));
    const c1 = colourOfEach(processCategories(settings, part1, data.colorCategories));
    let compared = 0;
    for (const [label, colour] of c0) {
        assert.equal(colour, whole.get(label), label);
        if (c1.has(label)) { assert.equal(c1.get(label), colour, label); compared++; }
    }
    assert.ok(compared > 400);
    // a table filter that removes the largest categories' points
    const filtered = { ...view(() => true), tableEntities: new Set(data.cells.filter((_, i) => !['k0', 'k1', 'k2'].includes(data.color[i]))) };
    const cf = colourOfEach(processCategories({ ...settings, tableFilter: 'cell-table', removeNonTableEntries: true },
        filtered, data.colorCategories));
    for (const [label, colour] of cf) assert.equal(colour, whole.get(label), label);
    assert.ok(!cf.has('k0') && cf.has('k3'));
});

test('a colour group is one legend group, whatever categories a table filter leaves in it', () => {
    // its name lists the categories drawn; the group (what a legend click hides) does not change
    const { settings, data } = panel(500);
    const all = { ...data, colorRankOf: columnRanks(data.colorCategories) };
    const filtered = { ...all, tableEntities: new Set(data.cells.filter((_, i) => !['k0', 'k64'].includes(data.color[i]))) };
    const groupOfLabel = (traces) => {
        const out = new Map();
        for (const t of traces.filter(t => !isLegendProxy(t) && t._azLabels)) t._azLabels.forEach(l => out.set(l, [t.legendgroup, t.name]));
        return out;
    };
    const whole = groupOfLabel(processCategories(settings, all, data.colorCategories));
    const cut = groupOfLabel(processCategories({ ...settings, tableFilter: 'cell-table', removeNonTableEntries: true },
        filtered, data.colorCategories));
    assert.equal(whole.get('k128')[0], cats.colourGroupKey(0));
    assert.notEqual(cut.get('k128')[1], whole.get('k128')[1], 'the name follows the categories drawn');
    for (const [label, [group]] of cut) assert.equal(group, whole.get(label)[0], label);
    // and its legend proxy is in the same group
    const traces = processCategories(settings, all, data.colorCategories);
    for (const p of traces.filter(isLegendProxy)) {
        assert.ok(traces.some(t => !isLegendProxy(t) && t.legendgroup === p.legendgroup && t.name === p.name), p.name);
    }
});

test('up to 64 categories the legend lists each one, as before', () => {
    const { settings, data, categories } = panel(cats.GROUP_COLOURS);
    const legend = processCategories(settings, data, categories).filter(isLegendProxy);
    assert.equal(legend.length, cats.GROUP_COLOURS + 1);    // and NA
    assert.ok(!legend.some(t => /more$/.test(t.name)));
});

test('past 500,000 colour labels a plot starts with its hover off; a choice made stays', () => {
    assert.equal(cats.hoverOffFor(undefined, 1000000, 100000), undefined);    // 100,000 labels
    assert.equal(cats.hoverOffFor(undefined, 64, 1000000), undefined);        // not grouped
    assert.equal(cats.hoverOffFor(undefined, 65000, 1000000), undefined);     // 65,000 labels
    assert.equal(cats.hoverOffFor(undefined, 1000000, 1000000), 'auto');
    assert.equal(cats.hoverOffFor('auto', 50, 1000000), undefined);           // a smaller colour column: on again
    assert.equal(cats.hoverOffFor(false, 1000000, 1000000), false);           // hover columns picked: stays on
    assert.equal(cats.hoverOffFor(true, 50, 100), true);                      // "No hover" picked: stays off
    assert.equal(cats.hoverIsOff('auto'), true);
    assert.equal(cats.hoverIsOff(false), false);
    assert.equal(cats.hoverIsOff(undefined), false);
});

test('ranked codes without labels: a trace per colour, legend names given, no hover', () => {
    const { settings, data } = panel(500);
    const ranks = data.color.map(c => (c === null ? null : Number(c.slice(1))));
    const names = Array.from({ length: cats.GROUP_COLOURS }, (_, g) => `name ${g}`);
    const ranked = { ...data, color: ranks, colorCategories: null, colorRanked: true, colorGroupNames: names };
    const traces = processCategories(settings, ranked, null);
    const groups = traces.filter(t => !isLegendProxy(t) && t.name && t.name.startsWith('name '));
    assert.equal(groups.length, cats.GROUP_COLOURS);
    const palette = groupColours(cats.GROUP_COLOURS);
    for (const t of groups) {
        const g = Number(t.name.slice(5));
        assert.equal(t.marker.color, palette[g]);
        assert.equal(t.hoverinfo, 'none');
        assert.equal(t.hovertemplate, '');
        assert.equal(t._azLabels, undefined);
        t.customdata.forEach(cell => assert.equal(ranks[Number(cell.slice(1))] % cats.GROUP_COLOURS, g));
    }
    // a column with fewer categories present than colours is still grouped by rank
    const few = processCategories(settings, { ...ranked, color: ranks.map(r => (r === null ? null : r % 10)) }, null);
    assert.ok(few.filter(t => !isLegendProxy(t) && t.name && t.name.startsWith('name ')).length === 10);
    assert.equal(cats.groupLegendLabel(['a', 'b', 'c'], 21), 'a, b, c +18 more');
    assert.equal(cats.groupLegendLabel(['a'], 1), 'a');
});


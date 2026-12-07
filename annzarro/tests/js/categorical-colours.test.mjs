/**
 * The colours of a Cell or Gene Plot's categories (utils/categorical-colours.js, palette unification S3): the dataset's
 * stored colours when the palette is 'uns' and they fit, else the palette named, else the default palette (Okabe and Ito
 * first). A column with no stored colours is drawn in the default palette in category order, as the Count Plot draws it;
 * a category keeps its colour whichever are drawn. The figure's colours are pinned in fixtures/cell-plot-categorical.json
 * (`UPDATE_FIGURE_DEFAULTS=1` rewrites it; only a brief may authorize that).
 *
 * Run:  node --test annzarro/tests/js/categorical-colours.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';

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

const { processCategories, isLegendProxy } = await import('../../../static/js/panels/plot-utilities/plot-make-helper.js');
const { categoricalColours, sortedDistinct } = await import('../../../static/js/utils/categorical-colours.js');
const { paletteColours } = await import('../../../static/js/utils/palettes.js');
const { groupColours, generateDiscreteColors } = await import('../../../static/js/panels/plot-utilities/colors.js');

const FIXTURE = new URL('./fixtures/cell-plot-categorical.json', import.meta.url);
const CATS = ['b', 'a', 'd', 'c', 'e'];                    // the column's own order, not sorted
const settings = (categoryPalette) => ({ hideNaN: false, hideOutliers: false, tableFilter: 'none', z: null, pointSize: 4, pointOpacity: 1, categoryPalette });
const dataOf = (values, extra = {}) => {
    const cells = values.map((_, i) => `c${i}`);
    return { entities: 'cells', cells, x: { values: cells.map((_, i) => i) }, y: { values: cells.map((_, i) => -i) },
        color: values, colorType: 'categorical', colorCategories: CATS, ...extra };
};
const colourOfName = (traces) => Object.fromEntries(traces.filter((t) => !isLegendProxy(t) && t.name && t.name !== 'NA').map((t) => [t.name, t.marker.color]));

test('no stored colours: the default palette in category order, the same as a Count Plot of the column draws', () => {
    const traces = processCategories(settings('uns'), dataOf(['a', 'b', 'c', 'd', 'e', 'a']), CATS);
    assert.deepEqual(colourOfName(traces), Object.fromEntries(CATS.map((c, i) => [c, paletteColours('default', 5)[i]])));
    assert.deepEqual(colourOfName(traces), Object.fromEntries(CATS.map((c, i) => [c, groupColours(5)[i]])));
});

test('a category keeps its colour whichever categories are drawn', () => {
    const all = colourOfName(processCategories(settings('uns'), dataOf(['a', 'b', 'c', 'd', 'e']), CATS));
    const some = colourOfName(processCategories(settings('uns'), dataOf(['e', 'c', 'e']), CATS));
    assert.equal(some.e, all.e);
    assert.equal(some.c, all.c);
});

test('usable stored colours win; too few or an invalid one fall back to the default palette', () => {
    const stored = ['#111111', '#222222', '#333333', '#444444', '#555555'];
    const values = ['a', 'b', 'c', 'd', 'e'];
    const used = colourOfName(processCategories(settings('uns'), dataOf(values), CATS, stored));
    assert.deepEqual(Object.values(used).sort(), stored.slice().sort());
    for (const bad of [stored.slice(0, 2), ['#111111', 'not a colour!', '#333333', '#444444', '#555555']]) {
        const got = colourOfName(processCategories(settings('uns'), dataOf(values), CATS, bad));
        assert.deepEqual(got, Object.fromEntries(CATS.map((c, i) => [c, paletteColours('default', 5)[i]])));
    }
});

test("'default' is a palette of its own, and a named palette is used", () => {
    const values = ['a', 'b', 'c', 'd', 'e'];
    assert.deepEqual(colourOfName(processCategories(settings('default'), dataOf(values), CATS)),
        Object.fromEntries(CATS.map((c, i) => [c, paletteColours('default', 5)[i]])));
    assert.deepEqual(colourOfName(processCategories(settings('Set1'), dataOf(values), CATS)),
        Object.fromEntries(CATS.map((c, i) => [c, generateDiscreteColors(5, 'Set1')[i]])));
});

test('categoricalColours says why stored colours were not used', () => {
    const stored = ['#111111', '#222222'];
    assert.deepEqual(categoricalColours({ palette: 'uns', n: 2, stored }), { colours: stored, source: 'stored', why: null, available: stored });
    assert.equal(categoricalColours({ palette: 'uns', n: 5, stored }).why, 'few');
    assert.equal(categoricalColours({ palette: 'uns', n: 2, stored: ['#111111', 'no no'] }).why, 'invalid');
    assert.equal(categoricalColours({ palette: 'uns', n: 5, stored: null }).why, null);
    assert.equal(categoricalColours({ palette: 'uns', n: 5, stored: null }).source, 'default');
    assert.equal(categoricalColours({ palette: 'no-such-palette', n: 3 }).why, 'unknown');
    assert.equal(categoricalColours({ palette: 'uns', n: 100, stored: Array(100).fill('#111111'), many: true }).why, 'many');
    assert.equal(categoricalColours({ palette: 'uns', n: 100, many: true }).colours.length, 64);
    assert.deepEqual(categoricalColours({ palette: 'uns', n: 100, many: true }).colours, groupColours(64));
});

test('a column with no stored category list: the sorted distinct values, so no colour depends on which comes first', () => {
    assert.deepEqual(sortedDistinct(['b', 'a', null, 'b', undefined, 'c']), ['a', 'b', 'c']);
    assert.deepEqual(sortedDistinct([10, 2, 2, NaN, 1]), [1, 2, 10]);
    assert.deepEqual(sortedDistinct([]), []);
});

test('the Cell Plot figure at the default palette is the frozen one', () => {
    const shown = {};
    for (const [label, palette, stored] of [['no stored colours', 'uns', null], ['default', 'default', null], ['too few stored', 'uns', ['#111111', '#222222']],
        ['stored', 'uns', ['#111111', '#222222', '#333333', '#444444', '#555555']], ['Set1', 'Set1', null]]) {
        shown[label] = colourOfName(processCategories(settings(palette), dataOf(['a', 'b', 'c', 'd', 'e', 'b']), CATS, stored));
    }
    if (process.env.UPDATE_FIGURE_DEFAULTS === '1') { writeFileSync(FIXTURE, `${JSON.stringify(shown, null, 1)}\n`); return; }
    assert.deepEqual(shown, JSON.parse(readFileSync(FIXTURE, 'utf8')));
});

test('the stored colors that fit are reported whichever palette is chosen, so the menu keeps offering Dataset colors', () => {
    const stored = ['#111111', '#222222', '#333333'];
    for (const palette of ['uns', 'default', 'tol-bright', undefined]) {
        assert.deepEqual(categoricalColours({ palette, n: 3, stored }).available, stored, String(palette));
    }
    const chosen = categoricalColours({ palette: 'default', n: 3, stored });
    assert.equal(chosen.source, 'default', 'the colors drawn are still the palette\'s');
    assert.equal(categoricalColours({ palette: 'default', n: 5, stored }).available, null, 'too few colors for the column');
    assert.equal(categoricalColours({ palette: 'default', n: 3, stored: null }).available, null);
    assert.equal(categoricalColours({ palette: 'default', n: 100, stored: Array(100).fill('#111111'), many: true }).available, null, 'colour groups');
});

test('one or two categories on a sampled colour map: the map is used, not reported unknown', async () => {
    const { listAvailableColormaps } = await import('../../../static/js/panels/plot-utilities/colors.js');
    const maps = listAvailableColormaps()['Continuous Palettes'];
    assert.ok(maps.length > 10, 'the sampled maps are listed');
    for (const name of ['viridis', 'Blues', 'RdBu', 'magma', ...maps.slice(0, 5)].filter((m) => maps.includes(m))) {
        for (const n of [1, 2]) {
            const colours = generateDiscreteColors(n, name);
            assert.equal(colours.length, n, `${name} n=${n}`);
            assert.ok(colours.every((c) => /^#[0-9a-f]{6}$/.test(c)), `${name} n=${n}: ${colours}`);
            const got = categoricalColours({ palette: name, n, stored: null, many: false });
            assert.equal(got.source, 'palette', `${name} n=${n}`);
            assert.notEqual(got.why, 'unknown', `${name} n=${n}`);
            assert.deepEqual(got.colours, colours);
        }
        const [one] = generateDiscreteColors(1, name);
        const [first, last] = generateDiscreteColors(2, name);
        assert.notEqual(one, first, `${name}: one colour is the middle of the map, not its first colour`);
        assert.notEqual(one, last, `${name}: nor its last`);
    }
    assert.deepEqual(generateDiscreteColors(1, 'viridis', true), generateDiscreteColors(1, 'viridis'), 'the middle is the same reversed');
    assert.throws(() => generateDiscreteColors(1, 'no-such-map'), /Unknown|colormap/);
    assert.equal(categoricalColours({ palette: 'no-such-map', n: 1, stored: null, many: false }).why, 'unknown', 'a real error still falls back');
});

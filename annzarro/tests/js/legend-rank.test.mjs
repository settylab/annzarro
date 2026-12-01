/**
 * A grouping's display order is the legend's order (0.8.2, T4): `data.colorLegendRank` (a category's place in the grouping's
 * order) becomes each category's `legendrank` on the point trace and on its proxy. The traces themselves keep the order of the
 * categories, so a reorder never moves the drawing order of the points.
 *
 * Run:  node --test annzarro/tests/js/legend-rank.test.mjs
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

const { processCategories } = await import('../../../static/js/panels/plot-utilities/plot-make-helper.js');
const { plotSeries } = await import('../../../static/js/utils/source-registry.js');

const NAMES = ['B cell', 'T cell', 'NK cell'];
const data = (extra = {}) => ({ cells: ['a', 'b', 'c', 'd'], x: { values: [0, 1, 2, 3] }, y: { values: [0, 1, 2, 3] },
    color: ['B cell', 'T cell', 'NK cell', 'T cell'], tableEntities: new Set(), ...extra });
const settings = { pointSize: 5, pointOpacity: 1, categoryPalette: 'uns' };
const legendOrder = (traces) => traces.filter((t) => t.showlegend !== false).sort((a, b) => (a.legendrank ?? 1000) - (b.legendrank ?? 1000)).map((t) => t.name);

test('without a rank the legend is in the order of the categories', () => {
    const traces = processCategories(settings, data(), NAMES);
    assert.deepEqual(legendOrder(traces), NAMES);
});

test('a rank per category orders the legend, on the point traces and on the proxies; the top group is drawn last', () => {
    // operator (0.8.2), asked "the cell plot traces also follow this plotting order (as the legend)": "yes". The group at the top of
    // the grouping's list is drawn on top, so its trace comes last; this replaces the first rule, which kept the codes' order
    const traces = processCategories(settings, data({ colorLegendRank: [2, 0, 1] }), NAMES);
    assert.deepEqual(legendOrder(traces), ['T cell', 'NK cell', 'B cell']);
    const points = traces.filter((t) => t.showlegend === false);
    assert.deepEqual(points.map((t) => t.name), ['B cell', 'NK cell', 'T cell'], 'the top group is the last trace drawn');
    assert.deepEqual(points.map((t) => t.legendrank), [3, 2, 1]);
    assert.deepEqual(traces.filter((t) => t.showlegend !== false).map((t) => t.name), ['B cell', 'NK cell', 'T cell'], 'the proxies follow the traces');
});

test('a rank that does not fit the categories is ignored', () => {
    const traces = processCategories(settings, data({ colorLegendRank: [1, 0] }), NAMES);
    assert.deepEqual(legendOrder(traces), NAMES);
});

test('the plot form of a series carries the rank', () => {
    const series = { type: 'categorical', codes: new Uint8Array([0, 1]), MISSING: 255, categories: ['a', 'b'], legendRank: [1, 0] };
    assert.deepEqual(plotSeries(series).legendRank, [1, 0]);
    assert.equal(plotSeries({ type: 'numerical', values: [1] }).legendRank, null);
});

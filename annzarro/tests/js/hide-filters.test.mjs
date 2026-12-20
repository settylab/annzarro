/**
 * Hide NaN works on categorical colours, and hiding points keeps the axes.
 *
 * - Hide NaN acted on numerical colours only: a categorical colour with
 *   missing labels kept every point.
 * - Hide NaN / Hide Outliers REMOVE points, and autorange then refitted the
 *   axes to the remaining ones, so toggling them zoomed the plot.
 *
 * Run:  node --test annzarro/tests/js/hide-filters.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.document = {
    createElement: () => ({ style: {}, classList: { add() {}, remove() {} }, appendChild() {}, setAttribute() {} }),
    getElementById: () => null, addEventListener() {}, dispatchEvent() {}, querySelectorAll: () => []
};
globalThis.Plotly = new Proxy({}, { get: () => () => Promise.resolve() });
globalThis.fetch = async () => ({ ok: false, statusText: 'test' });

const { createFilterMask, stableAxisRanges } = await import('../../../static/js/panels/plot-utilities/plot-make.js');

const base = () => ({
    entities: 'cells', cells: ['a', 'b', 'c', 'd'],
    x: { values: [0, 1, 2, 10] }, y: { values: [0, 1, 2, 3] },
    colorType: 'categorical', color: ['HSC', null, 'nan', 'GMP'],
    tableEntities: null, tableFilterMask: null
});

test('Hide NaN hides points without a category', () => {
    const { indexMask, filterStats } = createFilterMask(base(), { hideNaN: true, tableFilter: 'none', z: null });
    assert.deepEqual(indexMask, [true, false, false, true]);
    assert.equal(filterStats.colorNaN, 2);
    assert.equal(filterStats.filtered, 2);
});

test('without Hide NaN every categorical point stays', () => {
    const { indexMask } = createFilterMask(base(), { hideNaN: false, tableFilter: 'none', z: null });
    assert.deepEqual(indexMask, [true, true, true, true]);
});

test('the axes are fitted between the bounds of ALL points, hiding or not', () => {
    // the contract changed with the fixed axis padding: no explicit range, autorange between bounds (extent plus 5%) that do
    // not depend on what Hide NaN / Hide Outliers remove
    const d = base();
    const close = (a, b) => Math.abs(a - b) < 1e-9;
    for (const settings of [{ hideOutliers: true, z: null }, { z: null }]) {
        const fit = stableAxisRanges(d, settings);
        assert.equal(fit['xaxis.autorange'], true);
        assert.equal(fit['yaxis.autorange'], true);
        assert.equal(fit['xaxis.range'], undefined, 'no explicit range');
        assert.ok(close(fit['xaxis.autorangeoptions.minallowed'], -0.5) && close(fit['xaxis.autorangeoptions.maxallowed'], 10.5), JSON.stringify(fit));
        assert.ok(close(fit['yaxis.autorangeoptions.minallowed'], -0.15) && close(fit['yaxis.autorangeoptions.maxallowed'], 3.15), JSON.stringify(fit));
    }
    assert.equal(stableAxisRanges(d, { hideNaN: true, z: { type: 'obsm' } }), null, '3D plots keep their camera');
});

test('an infinite value is no value: Hide NaN hides it, Hide Outliers does not', () => {
    const d = { ...base(), colorType: 'numerical', color: [1, Infinity, -Infinity, 2], cells: ['a', 'b', 'c', 'd'] };
    const hidden = createFilterMask(d, { hideNaN: true, tableFilter: 'none', z: null });
    assert.deepEqual(hidden.indexMask, [true, false, false, true]);
    assert.equal(hidden.filterStats.colorNaN, 2);
    for (const limits of [{}, { colorMin: 1, colorMax: 2 }]) {
        const { indexMask } = createFilterMask(d, { hideOutliers: true, tableFilter: 'none', z: null, ...limits });
        assert.deepEqual(indexMask, [true, true, true, true]);
    }
});

test('an infinite value has no logarithm', async () => {
    const { logColorValues } = await import('../../../static/js/utils/array-stats.js');
    assert.deepEqual(logColorValues([1, Infinity, -Infinity, 100]).values, [0, NaN, NaN, 2]);
});

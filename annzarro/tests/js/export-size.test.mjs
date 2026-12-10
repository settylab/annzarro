// "Use the size on screen" and the Copy actions (static/js/panels/plot-utilities/export-size.js): the settled size of the figure, the style at that size.
// Run: `node --test annzarro/tests/js/export-size.test.mjs`.
import test from 'node:test';
import assert from 'node:assert/strict';
import { settledNow, settledSize, atSize } from '../../../static/js/panels/plot-utilities/export-size.js';
import { stretch, unstretch } from '../../../static/js/panels/plot-utilities/resize-stretch.js';

const graph = (w, h, client = [w, h]) => ({ _fullLayout: { width: w, height: h }, clientWidth: client[0], clientHeight: client[1], style: {},
    querySelector: () => ({ style: {} }) });

test('the settled size is the whole figure the panel drew, rounded to whole CSS pixels', () => {
    assert.deepEqual(settledNow(graph(812.4, 600.6)), { width: 812, height: 601 });
});

test('nothing drawn, or no graph, has no size', () => {
    assert.equal(settledNow(null), null);
    assert.equal(settledNow({ _fullLayout: null }), null);
    assert.equal(settledNow({ _fullLayout: { width: 0, height: 0 } }), null);
});

test('a plot in a stretched resize has no settled size yet; once the fit clears the stretch it has the new one', async () => {
    const gd = graph(800, 600, [1000, 700]);
    assert.equal(stretch(gd), true);
    assert.equal(settledNow(gd), null, 'the figure is still drawn at the old size');
    setTimeout(() => { unstretch(gd); gd._fullLayout = { width: 1000, height: 700 }; }, 120);
    assert.deepEqual(await settledSize(gd), { width: 1000, height: 700 });
    assert.deepEqual(settledNow(gd), { width: 1000, height: 700 });
});

test('the style at a size changes Width and Height only: Scale and Transparent background stay', () => {
    const style = { exportWidth: 1200, exportHeight: 800, scaleExport: true, exportTransparent: false };
    assert.deepEqual(atSize(style, { width: 640, height: 480 }), { exportWidth: 640, exportHeight: 480, scaleExport: true, exportTransparent: false });
    assert.equal(atSize(style, null), style);
});

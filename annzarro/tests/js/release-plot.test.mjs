import assert from 'node:assert/strict';
import test from 'node:test';

import { releasePlot } from '../../../static/js/utils/release-plot.js';

test('a draw that ends after its plot was released finds nobody to tell, and is no error', async (t) => {
    const before = globalThis.Plotly;
    t.after(() => { globalThis.Plotly = before; });
    const gd = { _fullLayout: {}, data: [], emit: () => assert.fail('the released plot is told nothing') };
    globalThis.Plotly = { purge: (g) => { delete g.emit; } };       // as the library does
    const drawing = Promise.resolve().then(() => gd.emit('plotly_redraw'));
    releasePlot(gd);
    await drawing;
});

test('a plot that could not be released whole keeps its own listeners', (t) => {
    const before = globalThis.Plotly;
    t.after(() => { globalThis.Plotly = before; });
    const told = [], gd = { _fullLayout: {}, data: [], emit: (name) => told.push(name) };
    globalThis.Plotly = { purge: () => { throw new Error('half way'); } };
    releasePlot(gd);
    gd.emit('plotly_redraw');
    assert.deepEqual(told, ['plotly_redraw']);
});

// The registry of each plot panel's Copy (utils/plot-copy.js): found by tile, one copy at a time, gone with the panel.
import test from 'node:test';
import assert from 'node:assert/strict';
import { registerPlotCopy, unregisterPlotCopy, plotCopyOf } from '../../../static/js/utils/plot-copy.js';

const tile = (id) => ({ dataset: { tileId: id } });

test('a registered Copy is found by its tile, and only by its tile', () => {
    const copy = registerPlotCopy('p1', () => Promise.resolve(true));
    assert.equal(plotCopyOf(tile('p1')), copy);
    assert.equal(plotCopyOf(tile('other')), null);
    assert.equal(plotCopyOf(null), null);
    assert.equal(plotCopyOf({}), null);
    unregisterPlotCopy('p1');
    assert.equal(plotCopyOf(tile('p1')), null);
});

test('a panel with nothing drawn answers false at once, and a numeric id is the same panel as its string', () => {
    const copy = registerPlotCopy(7, () => false);
    assert.equal(plotCopyOf(tile('7')), copy);
    assert.equal(copy(), false);
    unregisterPlotCopy('7');
});

test('a second call while a copy runs gets the running copy and starts none', async () => {
    let starts = 0;
    let finish;
    const copy = registerPlotCopy('p2', () => { starts++; return new Promise((r) => { finish = r; }); });
    const first = copy();
    assert.equal(copy(), first);
    assert.equal(starts, 1);
    finish(true);
    assert.equal(await first, true);
    copy();
    assert.equal(starts, 2, 'after it ended, the next call copies again');
    unregisterPlotCopy('p2');
});

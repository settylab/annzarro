// The registry of each plot panel's Copy (utils/plot-copy.js): found by tile, one copy at a time, gone with the panel.
import test from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { registerPlotCopy, unregisterPlotCopy, plotCopyOf } from '../../../static/js/utils/plot-copy.js';

const tile = (id) => ({ dataset: { tileId: id } });

test('a registered Copy is found by its tile, and only by its tile', () => {
    const copy = registerPlotCopy('p1', () => Promise.resolve(true), () => null, () => '');
    assert.equal(plotCopyOf(tile('p1')), copy);
    assert.equal(plotCopyOf(tile('other')), null);
    assert.equal(plotCopyOf(null), null);
    assert.equal(plotCopyOf({}), null);
    unregisterPlotCopy('p1');
    assert.equal(plotCopyOf(tile('p1')), null);
});

test('a panel with nothing drawn answers false at once, and a numeric id is the same panel as its string', () => {
    const copy = registerPlotCopy(7, () => false, () => null, () => '');
    assert.equal(plotCopyOf(tile('7')), copy);
    assert.equal(copy(), false);
    unregisterPlotCopy('7');
});

/** A plot as plotly leaves it: `_ev` tells of its changes. */
const plot = () => ({ _ev: new EventEmitter() });

/** What the page was told, for as long as `run` takes. */
async function told(run) {
    const said = [];
    globalThis.document = { dispatchEvent: (event) => said.push(event.detail.title) };
    try { await run(); } finally { delete globalThis.document; }
    return said;
}

for (const [what, change] of [
    ['another size of its settings', (gd) => gd._ev.emit('plotly_relayout', { 'font.size': 24 })],
    ['room above it by the user', (gd) => gd._ev.emit('plotly_relayout', { 'margin.t': 90 })],
    ['other colors', (gd) => gd._ev.emit('plotly_restyle', [{}])],
    ['a drag that is still on', (gd) => gd._ev.emit('plotly_relayouting', {})],
    ['a drawing nothing accounts for', (gd) => gd._ev.emit('plotly_afterplot')],
    ['a drawing nothing accounts for, before the image lays the plot out for its notice', (gd) => {
        for (const name of ['plotly_afterplot', 'plotly_afterplot']) gd._ev.emit(name);
        gd._ev.emit('plotly_relayout', { 'annotations[0].visible': true });
    }],
    ['a plot drawn anew from nothing', (gd) => { gd._ev = new EventEmitter(); }],
]) {
    test(`a second call after ${what} copies nothing, and says so`, async () => {
        const gd = plot();
        let starts = 0, finish;
        const copy = registerPlotCopy('p3', () => { starts++; return new Promise((r) => { finish = r; }); }, () => gd, () => '');
        const first = copy();
        change(gd);
        assert.deepEqual(await told(async () => assert.equal(await copy(), false)), ['Not copied']);
        assert.equal(starts, 1);
        finish(true);
        assert.equal(await first, true, 'the copy on its way is not touched');
        copy();
        assert.equal(starts, 2);
        finish(true);
        unregisterPlotCopy('p3');
    });
}

test('the other Copy while one runs copies nothing, and says so', async () => {
    const gd = plot();
    let finish;
    const copy = registerPlotCopy('p4', () => new Promise((r) => { finish = r; }), () => gd, () => '');
    const other = copy.other(() => Promise.resolve(true), () => '');
    copy();
    assert.deepEqual(await told(async () => assert.equal(await other(), false)), ['Not copied']);
    finish(true);
    unregisterPlotCopy('p4');
});

test('a setting of the image that draws nothing on the plot counts for the Copy it belongs to', async () => {
    const gd = plot();
    const shared = { scale: 2 }, size = { width: 1200 };
    let finish;
    const start = () => new Promise((r) => { finish = r; });
    const copy = registerPlotCopy('p6', start, () => gd, () => JSON.stringify(shared));
    const other = copy.other(() => start(), () => JSON.stringify({ ...shared, ...size }));
    const first = copy();
    size.width = 600;
    assert.deepEqual(await told(async () => assert.equal(copy(), first)), [], 'the Copy at the size on screen has no Width of its own');
    shared.scale = 1;
    assert.deepEqual(await told(async () => assert.equal(await copy(), false)), ['Not copied']);
    finish(true);
    await first;
    const second = other();
    size.width = 900;
    assert.deepEqual(await told(async () => assert.equal(await other(), false)), ['Not copied']);
    finish(true);
    await second;
    unregisterPlotCopy('p6');
});

test('a copy that throws at its start leaves nobody listening', () => {
    const gd = plot();
    const copy = registerPlotCopy('p7', () => { throw new Error('no'); }, () => gd, () => '');
    assert.throws(() => copy(), /no/);
    assert.deepEqual(gd._ev.eventNames(), []);
    unregisterPlotCopy('p7');
});

test('the layouts an image makes for its notice are no change, and nobody listens once the copy ended', async () => {
    const gd = plot();
    let finish;
    const copy = registerPlotCopy('p5', () => new Promise((r) => { finish = r; }), () => gd, () => '');
    const first = copy();
    for (const keys of [{ 'annotations[2].visible': true, 'annotations[2].text': 'a', 'margin.t': 60 }, { 'annotations[2].visible': false, 'margin.t': null }]) {
        gd._ev.emit('plotly_afterplot');
        gd._ev.emit('plotly_relayout', keys);
    }
    assert.deepEqual(await told(async () => assert.equal(copy(), first)), []);
    finish(true);
    await first;
    assert.deepEqual(gd._ev.eventNames(), []);
    unregisterPlotCopy('p5');
});

test('a second call while a copy runs gets the running copy and starts none', async () => {
    let starts = 0;
    let finish;
    const gd = plot();
    const copy = registerPlotCopy('p2', () => { starts++; return new Promise((r) => { finish = r; }); }, () => gd, () => '');
    const first = copy();
    assert.equal(copy(), first);
    assert.equal(starts, 1);
    finish(true);
    assert.equal(await first, true);
    copy();
    assert.equal(starts, 2, 'after it ended, the next call copies again');
    unregisterPlotCopy('p2');
});

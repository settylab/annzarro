import { test } from 'node:test';
import assert from 'node:assert/strict';
import { claimable, claimKind, closedEntry } from '../../../static/js/agents/draw-pick.js';
import { createIdleGate, QUIET_MS } from '../../../static/js/agents/draw-gate.js';
import { uploadBody, browserName } from '../../../static/js/agents/draw-record.js';
import { tileSizes, composeLayout, CHECK_WINDOW } from '../../../static/js/agents/check-layout.js';
import { subsetRecord, subsetNotApplied } from '../../../static/js/utils/subset-record.js';

test('a request that waits for consent is never claimed, the oldest other one is', () => {
    const state = { renders: [{ id: 'a', status: 'waiting_for_user', consent_needed: true }, { id: 'b', status: 'waiting_for_browser' },
        { id: 'c', status: 'queued' }, { id: 'd', status: 'drawing' }] };
    assert.equal(claimable(state).id, 'b');
    assert.equal(claimable({ renders: [{ id: 'a', status: 'queued', consent_needed: true }] }), null);
    assert.equal(claimable(null), null);
});

test('a visible tab on the same dataset ranks first, any visible tab next, a hidden tab last', () => {
    const r = { dataset: 'bm/aging.zarr' };
    assert.equal(claimKind(r, { visible: true, dataset: '/data/bm/aging.zarr' }), 'same');
    assert.equal(claimKind(r, { visible: true, dataset: 'other.zarr' }), 'visible');
    assert.equal(claimKind(r, { visible: true, dataset: '' }), 'visible');
    assert.equal(claimKind(r, { visible: false, dataset: 'bm/aging.zarr' }), 'hidden');
});

test('the idle gate waits for two quiet seconds and for no load, and hears input in the capture phase', async () => {
    let t = 10000;
    let loads = 0;
    const heard = {};
    const target = { addEventListener: (n, fn) => { heard[n] = fn; }, removeEventListener: () => {} };
    const gate = createIdleGate({ target, loads: () => loads, now: () => t, setTimer: (fn) => { t += 500; fn(); } });
    assert.equal(gate.idle(), true, 'a page nobody has touched is idle');
    heard.keydown();
    assert.equal(gate.idle(), false);
    t += QUIET_MS - 1;
    assert.equal(gate.idle(), false, 'one millisecond short');
    t += 1;
    assert.equal(gate.idle(), true);
    loads = 1;
    assert.equal(gate.idle(), false, 'a load in flight');
    heard.pointermove();
    loads = 0;
    assert.equal(await gate.whenIdle(), true, 'waits through the quiet period, then goes');
    assert.ok(t >= 10000 + QUIET_MS);
    assert.equal(await createIdleGate({ target, loads: () => 1, now: () => t, setTimer: (fn) => fn() }).whenIdle(() => true), false, 'a stop ends the wait');
});

test('the upload carries the plot facts, and images only for a plot that was drawn', () => {
    const drawn = uploadBody({ panel: 'a', ok: true, state: 'ready', images: { png: 'data:image/png;base64,AA' }, coverage: { shown: 3 }, seconds: 1.5 }, { browser: 'Chrome/1', version: '0.10.0' });
    assert.deepEqual(drawn.images, { png: 'data:image/png;base64,AA' });
    assert.equal(drawn.ok, true);
    assert.equal(drawn.browser, 'Chrome/1');
    const failed = uploadBody({ panel: 'a', ok: false, reason: 'Load all 5M cells?', images: { png: 'x' } }, { browser: '', version: '' });
    assert.equal('images' in failed, false, 'a failed plot sends no image');
    assert.equal(failed.reason, 'Load all 5M cells?');
    assert.equal(browserName('Mozilla/5.0 (X11) Chrome/131.0.6778.86 Safari/537.36'), 'Chrome/131.0.6778.86');
    assert.equal(browserName('Mozilla/5.0 Chrome/130.0 Edg/130.0.1'), 'Chrome/130.0');
    assert.equal(browserName(''), '');
});

test('the check layout: each tile gets its rectangle, a plot without a tile is left out, and the canvas has the check window size', async () => {
    const sizes = tileSizes({ a: { rect: [0, 0, 700, 450] }, b: { rect: [700, 0, 740, 450] }, c: {} }, ['a', 'b', 'c']);
    assert.deepEqual(Object.keys(sizes), ['a', 'b']);
    assert.deepEqual(sizes.b, { x: 700, y: 0, width: 740, height: 450 });
    const calls = [];
    const canvas = { width: 0, height: 0, getContext: () => ({ fillRect: (...a) => calls.push(['fill', ...a]), drawImage: (img, ...a) => calls.push(['draw', img.src, ...a]), set fillStyle(v) { calls.push(['style', v]); } }), toDataURL: (t) => `data:${t};x` };
    const out = await composeLayout({ a: 'A', b: 'B' }, sizes, { makeCanvas: (w, h) => Object.assign(canvas, { width: w, height: h }), loadImage: async (src) => ({ src }) });
    assert.deepEqual([canvas.width, canvas.height], CHECK_WINDOW);
    assert.deepEqual(calls.filter((c) => c[0] === 'draw'), [['draw', 'A', 0, 0, 700, 450], ['draw', 'B', 700, 0, 740, 450]]);
    assert.equal(out, 'data:image/png;x');
});

test('Add to view makes a closed entry of the same type with a fresh id and its own copy of the configuration', () => {
    const doc = { view: { layout: { panelConfigs: { 'cell-plot-a': { id: 'cell-plot-a', title: 'UMAP', x: { key: 'X_umap' } } } } } };
    const entry = closedEntry(doc, { id: 'cell-plot-a', type: 'cell-plot' }, { fresh: () => 'q1' });
    assert.equal(entry.id, 'cell-plot-agq1');
    assert.equal(entry.type, 'cell-plot');
    assert.equal(entry.config.id, 'cell-plot-agq1');
    assert.notEqual(entry.config.x, doc.view.layout.panelConfigs['cell-plot-a'].x, 'a copy');
    assert.equal(closedEntry(doc, { id: 'nope', type: 'cell-plot' }), null);
});

// ---- what a drawing says of the subset ----

test("a drawing records what the set asked of the cells and what the page applied", () => {
  const asked = { n: null, seed: 0, where: [{ col: "cell_type", op: "in", values: ["T"] }] };
  const same = subsetRecord(asked, { subset: { ...asked }, n: 40, n_total: 300 });
  assert.deepEqual([same.requested, same.n, same.n_total], [asked, 40, 300]);
  assert.equal(subsetNotApplied(same), false);
  const dropped = subsetRecord(asked, { subset: { n: 300, seed: 0 }, n: 300, n_total: 300 });
  assert.equal(subsetNotApplied(dropped), true, "the default was shown: the filter did not apply");
  assert.equal(subsetNotApplied(subsetRecord(asked, null)), true, "no reply at all");
  assert.equal(subsetNotApplied(subsetRecord({ n: 5, seed: 0, balance: "cell_type" }, { subset: { n: 5, seed: 0 } })), true, "a balance that did not apply");
});

test("a set with no opinion, or every cell, asked for nothing it can miss", () => {
  for (const asked of [undefined, null, { n: 100, seed: 0 }]) assert.equal(subsetNotApplied(subsetRecord(asked, { subset: { n: 7, seed: 1 } })), false);
});

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { claimable, claimKind, plotEntries } from '../../../static/js/agents/draw-pick.js';
import { createIdleGate, LONGEST_HELD_MS, QUIET_MS } from '../../../static/js/agents/draw-gate.js';
import { uploadBody, browserName } from '../../../static/js/agents/draw-record.js';
import { composeLayout } from '../../../static/js/agents/check-layout.js';
import { layoutRects, planCheck, rowRects, CHECK_ROOM, MAX_SIDE, PLOT_TILE_MIN, plotTileMin } from '../../../static/js/agents/draw-plan.js';
import { isHeavyDraw, panelCost, readLimits } from '../../../static/js/utils/memory-guard.js';
import { createPageGuard } from '../../../static/js/agents/draw-guard.js';
import { statusRows } from '../../../static/js/agents/draw-rows.js';
import { theAgent } from '../../../static/js/agents/dom.js';
import { kindLabel } from '../../../static/js/agents/panel-kinds.js';
import { createDrawer, HEARTBEAT_MS } from '../../../static/js/agents/draw-run.js';
import { subsetRecord } from '../../../static/js/utils/subset-record.js';
import { startDrawLane } from '../../../static/js/agents/draw-lane.js';

test('a request that waits for consent is never claimed, the oldest other one is', () => {
    const state = { renders: [{ id: 'a', status: 'waiting_for_user', consent_needed: true }, { id: 'b', status: 'waiting_for_browser' },
        { id: 'c', status: 'queued' }, { id: 'd', status: 'drawing' }] };
    assert.equal(claimable(state).id, 'b');
    assert.equal(claimable({ renders: [{ id: 'a', status: 'queued', consent_needed: true }] }), null);
    assert.equal(claimable(null), null);
});

test('a visible tab on the same dataset ranks first, any visible tab next, a hidden tab last', () => {
    const r = { dataset: 'bm/aging.zarr', is_open: true, held_against: '/data/bm/aging.zarr' };
    assert.equal(claimKind(r, { visible: true, dataset: '/data/bm/aging.zarr' }), 'same');
    assert.equal(claimKind({ ...r, is_open: false }, { visible: true, dataset: '/data/bm/aging.zarr' }), 'visible', 'another dataset of its name');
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

test('the check layout: each tile gets its rectangle and the canvas is the rows as placed, scaled down as a whole above 8192', async () => {
    const sizes = { a: { x: 0, y: 0, width: 700, height: 450 }, b: { x: 700, y: 0, width: 740, height: 450 } };
    const calls = [];
    const canvas = { width: 0, height: 0, getContext: () => ({ fillRect: (...a) => calls.push(['fill', ...a]), drawImage: (img, ...a) => calls.push(['draw', img.src, ...a]), set fillStyle(v) { calls.push(['style', v]); } }), toDataURL: (t) => `data:${t};x` };
    const env = { makeCanvas: (w, h) => Object.assign(canvas, { width: w, height: h }), loadImage: async (src) => ({ src }) };
    const out = await composeLayout({ a: 'A', b: 'B' }, sizes, { width: 1440, height: 1580 }, env);
    assert.deepEqual([canvas.width, canvas.height], [1440, 1580], 'taller than the window when the set has several rows');
    assert.deepEqual(calls.filter((c) => c[0] === 'draw'), [['draw', 'A', 0, 0, 700, 450], ['draw', 'B', 700, 0, 740, 450]]);
    assert.deepEqual(out, { png: 'data:image/png;x', scaled: false, cut: 0 });
    calls.length = 0;
    const tall = await composeLayout({ a: 'A' }, { a: { x: 0, y: 8192, width: 1440, height: 8192 } }, { width: 1440, height: 16384 }, env);
    assert.deepEqual([canvas.width, canvas.height, tall.scaled], [720, 8192, true], 'above 8192 the whole picture is scaled down');
    assert.deepEqual(calls.filter((c) => c[0] === 'draw'), [['draw', 'A', 0, 4096, 720, 4096]]);
});

/** A canvas that notes what is drawn, and images of the sizes given. */
function noted(sizes) {
    const calls = [];
    const context = { fillRect() {}, measureText: () => ({ width: 100 }), fillText: (words) => calls.push(['words', words]), strokeRect: (...a) => calls.push(['frame', ...a]),
        drawImage: (img, ...a) => calls.push(['draw', img.src, ...a]) };
    return { calls, env: { makeCanvas: (width, height) => ({ width, height, getContext: () => context, toDataURL: () => 'png' }),
        loadImage: async (src) => ({ src, naturalWidth: sizes[src][0], naturalHeight: sizes[src][1] }) } };
}

test('a picture taller than its tile, as one with a long legend is, stands at full size, is cut at the tile\'s edge and marked there', async () => {
    const { calls, env } = noted({ A: [480, 1235], B: [480, 337] });
    const places = { a: { x: 0, y: 0, width: 480, height: 337 }, b: { x: 480, y: 0, width: 480, height: 337 } };
    const out = await composeLayout({ a: 'A', b: 'B' }, places, { width: 1440, height: 790 }, env);
    assert.deepEqual(calls.filter((c) => c[0] === 'draw'), [['draw', 'A', 0, 0, 480, 337, 0, 0, 480, 337], ['draw', 'B', 480, 0, 480, 337]]);
    assert.deepEqual(calls.filter((c) => c[0] === 'words').map((c) => c[1]), ['legend goes on:', "see this plot's own picture"], 'said once, on the one that is cut');
    assert.equal(out.cut, 1);
});

test('a picture with its legend above is cut at the upper edge, so that the plot stays', async () => {
    const { calls, env } = noted({ A: [480, 1235], B: [480, 1235] });
    const places = { a: { x: 0, y: 0, width: 480, height: 337 }, b: { x: 480, y: 0, width: 480, height: 337 } };
    const out = await composeLayout({ a: 'A', b: 'B' }, places, { width: 1440, height: 790, above: ['a'] }, env);
    assert.deepEqual(calls.filter((c) => c[0] === 'draw'), [['draw', 'A', 0, 898, 480, 337, 0, 0, 480, 337], ['draw', 'B', 0, 0, 480, 337, 480, 0, 480, 337]]);
    assert.equal(out.cut, 2);
});

test('a panel of the layout that is not drawn has a frame with its kind there, never its id', async () => {
    const { calls, env } = noted({ A: [720, 790] });
    const plan = planCheck([split('horizontal', [50, 50], [tile('cell-plot-a'), split('vertical', [50, 50], [tile('cell-table-SECRET'), tile('nothing-SECRET')])])], ['cell-plot-a']);
    await composeLayout({ 'cell-plot-a': 'A' }, plan.places, plan, env);
    assert.deepEqual(calls.filter((c) => c[0] === 'words').map((c) => c[1]).sort(), [`${kindLabel('cell-table')}: not drawn`, 'Panel: not drawn']);
    assert.equal(calls.filter((c) => c[0] === 'frame').length, 2);
    calls.length = 0;
    await composeLayout({}, plan.places, plan, env);
    assert.equal(calls.filter((c) => c[0] === 'frame').length, 3, 'a plot that failed too');
});

test('a check is drawn on white, a figure as its export is set; the upload says how many plots were cut', async () => {
    const clear = [];
    const cut = [];
    const above = [];
    for (const purpose of ['check', 'figure']) {
        const claimed = { claim: 't', dataset: 'a.zarr', purpose, formats: ['png'], limits: { plot_s: 5 }, panels: [{ id: 'p1' }], document: { view: {} } };
        const api = { claim: async () => claimed, heartbeat: async () => ({ stop: false }), upload: async (id, c, panel, body) => { if (panel === 'layout') cut.push(body.cut); }, done: async () => {} };
        const frame = { headless: () => ({ open: async () => ({ status: 'success' }) }),
            run: async (doc, opts, hooks) => { clear.push(opts.transparent); await hooks.progress({ panel: 'p1', ok: true, images: { png: 'x' }, legendAbove: true }); return {}; } };
        const draw = createDrawer({ api, host: { open: async () => frame, close() {} }, gate: { whenIdle: async () => true, release() {}, forget() {}, close() {} },
            guard: { admit: async () => ({ ok: true, release() {} }) }, visible: () => true, openDataset: () => 'a.zarr', openCells: () => 1, version: '', isStopped: () => false,
            isRefusal: () => false, compose: async (images, places, size) => { above.push(size.above); return { png: 'x', scaled: false, cut: 1 }; } });
        await draw({ id: 'q', status: 'queued' });
    }
    assert.deepEqual(clear, [false, undefined]);
    assert.deepEqual(cut, [1]);
    assert.deepEqual(above, [['p1']], 'the plot says where its legend stands, whatever its settings name');
});

test('Add to view makes a closed entry of the same type with a fresh id and its own copy of the configuration', () => {
    const doc = { view: { layout: { panelConfigs: { 'cell-plot-a': { id: 'cell-plot-a', title: 'UMAP', x: { key: 'X_umap' } } } } } };
    const [entry, ...more] = plotEntries(doc, { id: 'cell-plot-a', type: 'cell-plot' }, { fresh: () => 'q1' });
    assert.equal(entry.id, 'cell-plot-agq1');
    assert.equal(entry.type, 'cell-plot');
    assert.equal(entry.config.id, 'cell-plot-agq1');
    assert.notEqual(entry.config.x, doc.view.layout.panelConfigs['cell-plot-a'].x, 'a copy');
    assert.deepEqual([more, plotEntries(doc, { id: 'nope', type: 'cell-plot' })], [[], []]);
});

test('Add to view brings the panels the plot reads, renamed with their references, and no other panel of the set', () => {
    const configs = { 'cell-table-1': { id: 'cell-table-1', tableFilter: 'cell-table-2' }, 'cell-table-2': { id: 'cell-table-2' },
        'cell-plot-a': { id: 'cell-plot-a', tableFilter: 'cell-table-1' }, 'cell-plot-b': { id: 'cell-plot-b', tableFilter: 'cell-table-1' } };
    const doc = { view: { layout: { panelConfigs: configs } } };
    let n = 0;
    const got = plotEntries(doc, { id: 'cell-plot-a', type: 'cell-plot' }, { fresh: () => String(++n) });
    assert.deepEqual(got.map((p) => p.id), ['cell-plot-ag1', 'cell-table-ag2', 'cell-table-ag3'], 'the plot first, then what it reads, also through another table');
    assert.deepEqual(got.map((p) => p.config.tableFilter), ['cell-table-ag2', 'cell-table-ag3', undefined]);
    assert.equal(configs['cell-plot-a'].tableFilter, 'cell-table-1', 'the drawn set is not changed');
    delete configs['cell-table-1'];
    assert.deepEqual(plotEntries(doc, { id: 'cell-plot-a', type: 'cell-plot' }), [], 'never without the table that filters it');
});

// ---- what a drawing says of the subset ----

test("a drawing records what the set asked of the cells and what the page applied", () => {
  const asked = { n: null, seed: 0, where: [{ col: "cell_type", op: "in", values: ["T"] }] };
  const rec = subsetRecord(asked, { subset: { ...asked }, n: 40, n_total: 300 });
  assert.deepEqual([rec.requested, rec.applied, rec.n, rec.n_total], [asked, asked, 40, 300]);
  assert.deepEqual(subsetRecord(undefined, null), { requested: null, applied: null, n: null, n_total: null });
});

test('tile sizes come from the layout tree, nothing is drawn to read them', () => {
    const tree = [{ type: 'split', direction: 'horizontal', panes: [{ percentage: 25 }, { percentage: 75 }],
        children: [{ type: 'tile', id: 'a' }, { type: 'split', direction: 'vertical', panes: [{ percentage: 50 }, { percentage: 50 }], children: [{ type: 'tile', id: 'b' }, { type: 'tile', id: 'c' }] }] }];
    const rects = layoutRects(tree, 1440, 900).rects;
    assert.deepEqual(rects.a, { x: 0, y: 0, width: 360, height: 900 });
    assert.deepEqual(rects.b, { x: 360, y: 0, width: 1080, height: 450 });
    assert.deepEqual(rects.c, { x: 360, y: 450, width: 1080, height: 450 });
    assert.deepEqual(layoutRects([{ type: 'tile', id: 'only' }], 1440, 900).rects.only, { x: 0, y: 0, width: 1440, height: 900 });
    assert.deepEqual(layoutRects(undefined, 1440, 900).rects, {});
});

test('the page guard costs a plot as its own kind, and is large above the page\'s own line (1,000,000)', async () => {
    const seen = [];
    const guard = createPageGuard({ takeTurn: async (p) => { seen.push(p); return 'T'; }, releaseTurn() {}, drawCheck: () => ({ verdict: 'ok' }) });
    await guard.admit('gene-plot-a', 500000);
    await guard.admit('cell-plot-b', 1000001);
    assert.deepEqual(seen.map((p) => [p.kind, p.large]), [['gene-plot', false], ['cell-plot', true]], 'the kind is the tile\'s type; 500,000 cells is not large mode');
    const own = createPageGuard({ takeTurn: async (p) => { seen.push(p); return 'T'; }, releaseTurn() {}, drawCheck: () => ({ verdict: 'ok' }), largeAbove: () => 10 });
    await own.admit('cell-plot-c', 11);
    assert.equal(seen.at(-1).large, true, 'a threshold passed in is used');
});

test('only a Cell Plot is large, as on the page; Cell-Gene and Cell Count are costed by their own kind and never as large', async () => {
    const seen = [];
    const guard = createPageGuard({ takeTurn: async (p) => { seen.push(p); return null; }, releaseTurn() {}, drawCheck: () => ({ verdict: 'ok' }) });
    for (const id of ['gene-plot-a', 'cell-gene-a', 'cell-count-a', 'cell-plot-a']) await guard.admit(id, 2000000);
    assert.deepEqual(seen.map((p) => [p.kind, p.large]), [['gene-plot', false], ['cell-gene', false], ['cell-count', false], ['cell-plot', true]]);
    for (const kind of ['cell-gene', 'cell-count']) assert.equal(isHeavyDraw(panelCost({ kind, n: 5e7 }).peak, readLimits({}), false), false, `${kind} takes no turn, whatever the cells: the page's memory model has none for it`);
});

test('the page guard refuses a plot the page cannot hold, takes a turn first and gives it back', async () => {
    const log = [];
    const make = (verdict) => createPageGuard({ takeTurn: async (p) => { log.push(['take', p.id]); return 'T'; }, releaseTurn: (t) => log.push(['release', t]),
        drawCheck: (p) => { log.push(['check', p.n]); return { verdict, why: 'This page is near its ceiling.' }; } });
    const refused = await make('block').admit('a', 5000000);
    assert.deepEqual([refused.ok, refused.why], [false, 'This page is near its ceiling.']);
    assert.deepEqual(log, [['take', 'agent-a'], ['check', 5000000], ['release', 'T']], 'the turn went back at once');
    log.length = 0;
    const fine = await make('ok').admit('b', 10);
    assert.equal(fine.ok, true);
    assert.deepEqual(log, [['take', 'agent-b'], ['check', 10]], 'the turn is held through the draw');
    fine.release();
    assert.deepEqual(log.at(-1), ['release', 'T']);
    const broken = createPageGuard({ takeTurn: async () => null, releaseTurn() {}, drawCheck: () => { throw new Error('guard broke'); } });
    assert.equal((await broken.admit('c', 1)).ok, true, 'the guard is never why a plot is not drawn');
});

/** A lane over fakes: one claimed request of three plots. */
async function laneRun({ guardRefuses = [], purpose = 'figure' } = {}) {
    const events = [];
    const claimed = { claim: 'tok', dataset: 'a.zarr', purpose, formats: ['png'], limits: { plot_s: 5 }, panels: [{ id: 'p1' }, { id: 'p2' }, { id: 'p3' }],
        document: { view: { layout: { hierarchy: [{ type: 'split', direction: 'horizontal', panes: [{ percentage: 34 }, { percentage: 33 }, { percentage: 33 }], children: ['p1', 'p2', 'p3'].map((id) => ({ type: 'tile', id })) }] } } } };
    const api = { claim: async () => claimed, heartbeat: async () => ({ stop: false }), upload: async (id, claim, panel, body) => { events.push(['upload', panel, body.ok, body.reason || '']); },
        done: async () => events.push(['done']) };
    const frame = { headless: () => ({ open: async (doc, opts) => { events.push(['open-set', opts.only, opts.staged]); return { status: 'success', subset: { requested: null, applied: null, n: 100, n_total: 100 } }; } }),
        run: async (doc, opts, hooks) => { events.push(['run', opts.ids[0], opts.width || null]); await hooks.progress({ panel: opts.ids[0], ok: true, images: { png: 'data:image/png;base64,QQ==' } }); return {}; } };
    const host = { open: async () => { events.push(['boot']); return frame; }, close: () => events.push(['close']) };
    const gate = { whenIdle: async () => { events.push(['wait-idle']); return true; }, release() {}, forget() {}, close() {} };
    const guard = { admit: async (panel) => { events.push(['admit', panel]); return guardRefuses.includes(panel) ? { ok: false, why: 'Near the ceiling.', release() {} } : { ok: true, why: '', release: () => events.push(['release', panel]) }; } };
    const draw = createDrawer({ api, host, gate, guard, visible: () => true, openDataset: () => 'a.zarr', openCells: () => 100, version: '', isStopped: () => false, isRefusal: () => false, compose: async () => 'data:image/png;base64,TA==' });
    await draw({ id: 'r1', status: 'queued' });
    return events;
}

test('a request waits for the page to be idle before the frame boots, and every plot waits again', async () => {
    const events = await laneRun();
    const names = events.map((e) => e[0]);
    assert.ok(names.indexOf('wait-idle') < names.indexOf('boot'), 'idle before the first boot');
    assert.equal(names.filter((n) => n === 'wait-idle').length, 4, 'once for the start, once per plot');
});

test('the lane asks the page guard before each plot; a refused plot is uploaded as not drawn with the guard\'s sentence and the rest go on', async () => {
    const events = await laneRun({ guardRefuses: ['p2'] });
    assert.deepEqual(events.filter((e) => e[0] === 'upload'), [['upload', 'p1', true, ''], ['upload', 'p2', false, 'Near the ceiling.'], ['upload', 'p3', true, '']]);
    assert.deepEqual(events.filter((e) => e[0] === 'run').map((e) => e[1]), ['p1', 'p3'], 'the refused plot was never drawn');
    assert.deepEqual(events.filter((e) => e[0] === 'release').map((e) => e[1]), ['p1', 'p3'], 'every turn taken was given back');
    assert.equal(events.at(-2)[0], 'done');
});

test('a check request sizes each plot from the layout tree and draws one at a time', async () => {
    const events = await laneRun({ purpose: 'check' });
    const runs = events.filter((e) => e[0] === 'run');
    assert.deepEqual(runs.map((e) => e[1]), ['p1', 'p2', 'p3']);
    assert.deepEqual(runs.map((e) => e[2]), [490, 475, 475], 'widths from 34, 33, 33 percent of 1440');
    assert.deepEqual(events.filter((e) => e[0] === 'upload').map((e) => e[1]), ['p1', 'p2', 'p3', 'layout']);
    assert.equal(events.filter((e) => e[0] === 'open-set').length, 1, 'the set was opened once, not drawn whole to read tile sizes');
});

test('a request of a paused agent is not claimed, nothing is claimed under Pause all, and a held request waits', () => {
    const renders = [{ id: 'a', grant: 'g1', status: 'queued' }, { id: 'b', grant: 'g2', status: 'queued' }];
    assert.equal(claimable({ renders, grants: [{ id: 'g1', paused: true }, { id: 'g2', paused: false }], paused: false }).id, 'b');
    assert.equal(claimable({ renders, grants: [], paused: true }), null, 'Pause all');
    assert.equal(claimable({ renders, grants: [] }, { hold: (id) => id === 'a' }).id, 'b');
    assert.equal(claimable({ renders: [renders[0]], grants: [] }, { hold: () => true }), null);
});

test('a claim the server refused is reported with its request, so the lane waits before it looks again', async () => {
    const seen = [];
    class Refused extends Error { constructor() { super('too_early'); this.retryAfter = 7; } }
    const api = { claim: async () => { throw new Refused(); } };
    const draw = createDrawer({ api, host: {}, gate: {}, guard: {}, visible: () => true, openDataset: () => '', openCells: () => 0, version: '', isStopped: () => false,
        isRefusal: (e) => e instanceof Refused, onRefused: (render, error) => seen.push([render.id, error.retryAfter]) });
    await draw({ id: 'r9', status: 'queued' });
    assert.deepEqual(seen, [['r9', 7]]);
});

const quiet = (extra = {}) => { let t = 10000; const target = new EventTarget(); const gate = createIdleGate({ target, loads: () => extra.loads || 0, now: () => t, setTimer: (fn) => { t += 500; fn(); } }); return { gate, target, tick: (ms) => { t += ms; }, at: () => t }; };

test('a pressed Draw waives the quiet seconds for that request only: input goes on, a load in flight still holds, the next request waits again', async () => {
    const { gate, target } = quiet();
    target.dispatchEvent(new Event('pointermove'));      // the user is working
    assert.equal(gate.idle('r1'), false);
    gate.release('r1');
    assert.equal(gate.idle('r1'), true, 'released: no quiet needed');
    target.dispatchEvent(new Event('pointermove'));
    assert.equal(await gate.whenIdle(() => false, 'r1'), true, 'input after the release does not hold it again');
    assert.equal(gate.idle('r2'), false, 'another request still waits');
    gate.forget('r1');
    assert.equal(gate.idle('r1'), false, 'after the request the waiver is gone');
    let loads = 1;
    const busy = createIdleGate({ target: new EventTarget(), loads: () => loads, now: () => 1e6, setTimer: (fn) => { loads = 0; fn(); } });
    busy.release('r1');
    assert.equal(busy.idle('r1'), false, 'a load in flight is not waived');
    assert.equal(await busy.whenIdle(() => false, 'r1'), true);
});

test('steady input holds a request for 30 seconds in all, a load for as long as it takes, and the next request anew', async () => {
    let t = 0;
    let loads = 0;
    const target = new EventTarget();
    const move = () => target.dispatchEvent(new Event('pointermove'));
    const make = (extra) => createIdleGate({ target, loads: () => loads, now: () => t, setTimer: (fn) => { t += 500; move(); if (t === 100000) loads = 0; fn(); }, ...extra });
    const gate = make({ longestMs: LONGEST_HELD_MS });
    const waited = async (id) => { move(); const from = t; assert.equal(await gate.whenIdle(() => false, id), true); return t - from; };
    assert.equal(await waited('r1'), 30000);
    assert.equal(await waited('r1'), 0, 'its next plot does not wait again');
    assert.equal(await waited('r2'), 30000, 'another request has its own');
    gate.forget('r1');
    assert.equal(await waited('r1'), 30000);
    loads = 1;
    assert.equal(await waited('r3'), 100000 - 90000 + 30000, 'the time of the load is not counted, and it is waited out');
    let asked = 0;
    const other = make();
    move();
    assert.equal(await other.whenIdle(() => (asked += 1) > 200, 'r1'), false, 'a gate with no longest wait, as the one for proposals, is held to the end');
});

test('the status is one line in every tab, waiting or drawing, for a check too, and asks nothing of the user', () => {
    const current = { title: 'UMAP\nby type', index: 2 };
    const renders = [{ id: 'a', status: 'waiting_idle', agent: 'Claude Code', purpose: 'check' }, { id: 'b', status: 'waiting_idle', agent: 'Claude Code', total: 3 },
        { id: 'c', status: 'drawing', agent: 'Claude  Code', total: 3, current }, { id: 'e', status: 'waiting_for_user' }];
    assert.deepEqual(statusRows(renders).map((r) => [r.id, r.text]), [['a', 'Drawing 1 plot for the agent \u201cClaude Code\u201d\u2026'], ['b', 'Drawing 3 plots for the agent \u201cClaude Code\u201d\u2026'],
        ['c', 'Drawing 3 plots for the agent \u201cClaude Code\u201d\u2026 Panel \u201cUMAP by type\u201d (2 of 3)']], 'a current with no type and no panel list reads Panel');
    const typed = statusRows([{ id: 'e', status: 'drawing', agent: 'A', total: 2, current: { panel: 'p2', title: 'Cells', index: 2 }, panels: [{ id: 'p2', type: 'cell-count' }] },
        { id: 'f', status: 'drawing', agent: 'A', total: 1, current: { panel: 'p', type: 'cell-plot', title: 'UMAP', index: 1 } }]);
    assert.equal(typed[0].text, 'Drawing 2 plots for the agent \u201cA\u201d\u2026 Cell Count Plot \u201cCells\u201d (2 of 2)', 'the kind from the panel list when current has no type');
    assert.equal(typed[1].text, 'Drawing 1 plot for the agent \u201cA\u201d\u2026 Cell Plot \u201cUMAP\u201d (1 of 1)', 'current.type first (amendment 3)');
});

test('a drawing the user has let be drawn has a row before a page has it, in words that are true however long that takes', () => {
    const words = (r) => statusRows([{ id: 'q', agent: 'A', total: 2, ...r }]).map((row) => row.text);
    assert.deepEqual(words({ status: 'queued' }), ['Waiting to draw 2 plots for the agent \u201cA\u201d\u2026']);
    assert.deepEqual(words({ status: 'waiting_for_browser' }), ['The drawing of 2 plots for the agent \u201cA\u201d waits for an AnnZarro page that can draw it.']);
    assert.deepEqual(words({ status: 'queued', consent_needed: true }), [], 'its card asks');
    assert.deepEqual(words({ status: 'waiting_for_user', consent_needed: true }), []);
});

test('a drawing that waits behind another has a row that says so, with the agent framed as in the others', () => {
    const [row, ...more] = statusRows([{ id: 'q', status: 'queued', behind: true, agent: 'Claude  Code', total: 3 }, { id: 'n', status: 'waiting_for_user', behind: false, agent: 'A' }]);
    assert.deepEqual([row.id, row.text, more.length], ['q', 'The drawing of 3 plots for the agent \u201cClaude Code\u201d waits for the drawing before it.', 0]);
    assert.equal(row.lead + theAgent(row.agent) + row.tail, row.text);
    assert.match(statusRows([{ id: 'q', status: 'queued', behind: true, agent: 'A', total: 1 }])[0].text, /^The drawing of 1 plot for /);
});

test('the press the server tells with the claim opens the gate before anything waits, whichever page draws; without a press it stays shut', async () => {
    for (const pressed of [true, false]) {
        const seen = [];
        const gate = { whenIdle: async (stopped, id) => { seen.push(['wait', id]); return true; }, release: (id) => seen.push(['release', id]), forget: (id) => seen.push(['forget', id]), close() {} };
        const api = { claim: async () => ({ claim: 't', dataset: 'a.zarr', purpose: 'figure', formats: ['png'], limits: { plot_s: 5 }, panels: [], document: { view: {} }, pressed }),
            heartbeat: async () => ({ stop: false }), upload: async () => {}, done: async () => {} };
        const host = { open: async () => ({ headless: () => ({ open: async () => ({ status: 'success' }) }), run: async () => ({}) }), close() {} };
        const draw = createDrawer({ api, host, gate, guard: { admit: async () => ({ ok: true, release() {} }) }, visible: () => true, openDataset: () => 'a.zarr', openCells: () => 1, version: '', isStopped: () => false, isRefusal: () => false });
        await draw({ id: 'q1', status: 'queued' });
        assert.deepEqual(seen, [...(pressed ? [['release', 'q1']] : []), ['wait', 'q1'], ['forget', 'q1']]);
    }
});

test('a panel kind is read from its type label, never the raw id, and an unknown type is "Panel"', () => {
    assert.equal(kindLabel('cell-plot'), 'Cell Plot');
    assert.equal(kindLabel('gene-set'), 'Gene Set Analysis');
    assert.equal(kindLabel('<img src=x>'), 'Panel');
    assert.equal(kindLabel(undefined), 'Panel');
});

const split = (direction, panes, children) => ({ type: 'split', direction, panes: panes.map((percentage) => ({ percentage })), children });
const tile = (id) => ({ type: 'tile', id });
const overlap = (a, b) => a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;

test('layoutRects: inside a row, shares that do not sum to 100, a missing pane entry and nested splits still tile the row without overlap', () => {
    const cases = [
        [split('horizontal', [30, 30], [tile('a'), tile('b')])],                       // 60 in all: scaled to the window
        [{ type: 'split', direction: 'vertical', panes: [{ percentage: 70 }], children: [tile('a'), tile('b')] }],      // no entry for b
        [split('horizontal', [50, 50], [split('vertical', [25, 75], [tile('a'), tile('b')]), split('vertical', [50, 50], [tile('c'), split('horizontal', [40, 60], [tile('d'), tile('e')])])])],
    ];
    for (const hierarchy of cases) {
        const rects = layoutRects(hierarchy, 1440, 900).rects;
        const list = Object.values(rects);
        assert.ok(list.length >= 2);
        for (const r of list) assert.ok(r.x >= 0 && r.y >= 0 && r.x + r.width <= 1441 && r.y + r.height <= 901, JSON.stringify(r));
        for (let i = 0; i < list.length; i++) for (let j = i + 1; j < list.length; j++) assert.equal(overlap(list[i], list[j]), false, `${i} and ${j} overlap`);
        const area = list.reduce((a, r) => a + r.width * r.height, 0);
        assert.ok(Math.abs(area - 1440 * 900) < 1440 * 900 * 0.01, `the tiles cover the window (${area})`);
    }
    const missing = layoutRects(cases[1], 1440, 900).rects;
    assert.equal(missing.a.height + missing.b.height, 900, 'the tile without a pane entry takes what is left');
});

test('a set with no tree to read is drawn at 720 by 450 each, two to a row, and says so; a set with a tree is not', () => {
    const none = planCheck(undefined, ['a', 'b', 'c']);
    assert.equal(none.fallback, true);
    assert.deepEqual(none.places, { a: { x: 0, y: 0, width: 720, height: 450 }, b: { x: 720, y: 0, width: 720, height: 450 }, c: { x: 0, y: 450, width: 720, height: 450 } });
    assert.deepEqual([none.width, none.height], [1440, 900]);
    assert.equal(planCheck([split('horizontal', [50, 50], [tile('a'), tile('b')])], ['a', 'c']).fallback, true, 'a plot the layout does not hold: no arrangement is invented');
    const read = planCheck([split('horizontal', [50, 50], [tile('a'), tile('b')])], ['a', 'b']);
    assert.equal(read.fallback, false);
    assert.equal(read.places.a.width, 720);
});

const R = CHECK_ROOM[1];

test('rows stand under each other from y = 0 and do not overlap; a row without a height is as tall as the room, a saved one as saved, none under 360', () => {
    const rows = [tile('a'), { ...tile('b'), height: 500 }, { ...tile('c'), height: 200 }, { ...tile('d'), height: 99999 }];
    const { rects, total } = rowRects(rows);
    assert.deepEqual([rects.a.y, rects.a.height], [0, R], 'no saved height: the room the container shows');
    assert.deepEqual([rects.b.y, rects.b.height], [R, 500]);
    assert.deepEqual([rects.c.y, rects.c.height], [R + 500, 360], 'a height under 360 is 360');
    assert.deepEqual([rects.d.y, rects.d.height], [R + 860, MAX_SIDE], 'a row taller than 8192 is drawn at 8192');
    assert.equal(total, R + 860 + MAX_SIDE);
    const list = Object.values(rects);
    for (let i = 0; i < list.length; i++) for (let j = i + 1; j < list.length; j++) assert.equal(overlap(list[i], list[j]), false);
    assert.equal(rects.a.width, 1440);
});

test('a stack at the top is released into rows with its height shared, nested splits divide only their own row, and a chooser takes no rectangle', () => {
    const stack = { ...split('vertical', [25, 75], [tile('a'), split('horizontal', [50, 50], [tile('b'), split('vertical', [40, 60], [tile('c'), tile('d')])])]), height: 800 };
    const { rects } = rowRects([stack, { type: 'selector' }]);
    assert.deepEqual([rects.a.y, rects.a.height], [0, 360], 'its first row comes out at 200 and is therefore 360');
    assert.deepEqual([rects.b.y, rects.b.x, rects.b.width, rects.b.height], [360, 0, 720, 600]);
    assert.deepEqual([rects.c.y, rects.c.x, rects.c.height], [360, 720, 240], 'inside a row the splits divide the rectangle');
    assert.deepEqual([rects.d.y, rects.d.height], [600, 360]);
    assert.deepEqual(Object.keys(rowRects([tile('a'), { type: 'selector' }, tile('b')]).rects), ['a', 'b'], 'a chooser in the middle is not a row');
    const inSplit = rowRects([split('horizontal', [50, 50], [{ type: 'selector' }, tile('a')])]).rects;
    assert.deepEqual(Object.keys(inSplit), ['a']);
    assert.deepEqual([inSplit.a.x, inSplit.a.width], [720, 720], 'a chooser inside a split keeps its share');
});

test('the planned sizes follow the page\'s own arithmetic for a row without a height', async () => {
    const { defaultRowHeight } = await import('../../../static/js/utils/layout-tree.js');
    assert.equal(rowRects([tile('a')], [1440, 790]).rects.a.height, defaultRowHeight(790));
    assert.equal(rowRects([tile('a')], [1440, 2000]).rects.a.height, 1000, 'a room taller than the default');
    assert.equal(rowRects([tile('a')], [1440, 100]).rects.a.height, 360, 'a room shorter than the minimum');
    assert.equal(defaultRowHeight(0), 1000, 'no height yet: the default');
});

test('the lane draws each plot of a set with no layout at 720 by 450 and uploads how many stand in the fallback', async () => {
    const events = [];
    const claimed = { claim: 't', dataset: 'a.zarr', purpose: 'check', formats: ['png'], limits: { plot_s: 5 }, panels: [{ id: 'p1' }, { id: 'p2' }, { id: 'p3' }], document: { view: {} } };
    const api = { claim: async () => claimed, heartbeat: async () => ({ stop: false }), upload: async (id, c, panel, body) => events.push(['upload', panel, body.unplaced || 0]), done: async () => {} };
    const frame = { headless: () => ({ open: async () => ({ status: 'success' }) }),
        run: async (doc, opts, hooks) => { events.push(['run', opts.ids[0], opts.width, opts.height]); await hooks.progress({ panel: opts.ids[0], ok: true, images: { png: 'data:image/png;base64,QQ==' } }); return {}; } };
    const draw = createDrawer({ api, host: { open: async () => frame, close() {} }, gate: { whenIdle: async () => true, release() {}, forget() {}, close() {} },
        guard: { admit: async () => ({ ok: true, release() {} }) }, visible: () => true, openDataset: () => 'a.zarr', openCells: () => 1, version: '', isStopped: () => false,
        isRefusal: () => false, compose: async (images, places) => { events.push(['compose', Object.keys(places).length]); return 'data:image/png;base64,TA=='; } });
    await draw({ id: 'q', status: 'queued' });
    assert.deepEqual(events.filter((e) => e[0] === 'run').map((e) => [e[2], e[3]]), [[720, 450], [720, 450], [720, 450]]);
    assert.deepEqual(events.filter((e) => e[0] === 'upload' && e[1] === 'layout'), [['upload', 'layout', 3]]);
});

test('a plot tile has a floor: a vertical split pane under it takes the floor and the others share the rest; the row grows to the sum of floors', () => {
    const plots = new Set(['a', 'b', 'c', 'd', 'e']);
    const nest = split('horizontal', [30, 70], [tile('a'), split('vertical', [35, 65], [tile('c'), split('horizontal', [40, 60], [tile('d'), tile('e')])])]);
    const { rects } = rowRects([nest], CHECK_ROOM, plots);
    assert.deepEqual(PLOT_TILE_MIN, { 'cell-plot': 337, 'cell-count': 300, 'cell-gene': 306 });
    assert.equal(plotTileMin('cell-count-x'), 300);
    assert.equal(plotTileMin('cell-gene-x'), 306, 'a Cell-Gene tile (type cell-gene) has its measured floor');
    assert.equal(plotTileMin('mystery-x'), 337, 'a kind not measured has the Cell Plot\'s');
    assert.deepEqual([rects.c.height, rects.d.height, rects.e.height], [337, 453, 453], 'c is 35 percent of 790 = 277: under the floor, so it takes 337 and d/e the rest');
    assert.equal(rects.a.height, 790, 'the row stays at the room when the floors fit');
    const none = rowRects([nest], CHECK_ROOM, new Set()).rects;
    assert.deepEqual([none.c.height, none.d.height], [277, 514], 'without a floor: 3f\'s answer, unchanged');
    const stack = (shares, ids) => split('horizontal', [50, 50], [tile('side'), split('vertical', shares, ids.map(tile))]);
    const all = rowRects([stack([50, 50], ['a', 'b'])], [1440, 400], new Set(['a', 'b'])).rects;
    assert.deepEqual([all.a.height, all.b.height], [337, 337], 'every share under the floor: the row grows to the sum and each takes its floor');
    assert.equal(rowRects([stack([50, 50], ['a', 'b'])], [1440, 400], new Set(['a', 'b'])).total, 674);
    const mixed = rowRects([stack([50, 50], ['a', 't'])], [1440, 700], new Set(['a'])).rects;
    assert.deepEqual([mixed.a.height, mixed.t.height], [350, 350], 'a tile that is not a plot has no floor: the shares stand when the plot is above its own');
    const squeezed = rowRects([stack([30, 70], ['a', 't'])], [1440, 700], new Set(['a'])).rects;
    assert.deepEqual([squeezed.a.height, squeezed.t.height], [337, 363], 'the plot under its floor takes it; the table gets what is left');
    const wide = rowRects([split('horizontal', [50, 50], [tile('a'), split('vertical', [50, 50], [tile('b'), tile('c')])])], [1440, 400], new Set(['a', 'b', 'c']));
    assert.equal(wide.total, 674, 'a horizontal split takes the largest floor of its children: here the vertical split\'s sum');
});

test('the frame is told to open only the requested plots, staged', async () => {
    const events = await laneRun();
    assert.deepEqual(events.find((e) => e[0] === 'open-set'), ['open-set', ['p1', 'p2', 'p3'], true]);
});

test('a stop from the server ends a plot that never answers; one answered after the drawing leaves the next frame alone', async (t) => {
    t.mock.timers.enable({ apis: ['setInterval'] });
    const warned = t.mock.method(console, 'warn', () => {});
    const turns = () => new Promise((r) => setImmediate(r));
    const answers = [];      // the heartbeats not answered yet, after the first of each drawing
    let first = true;
    let closed = 0;
    let cut = null;
    let hangs = true;
    const api = { claim: async () => ({ claim: 't', dataset: 'a.zarr', purpose: 'figure', formats: ['png'], limits: { plot_s: 5 }, panels: [{ id: 'p1' }], document: { view: {} } }),
        heartbeat: () => { if (first) { first = false; return Promise.resolve({ stop: false }); } return new Promise((r) => answers.push(r)); }, upload: async () => {}, done: async () => {} };
    // as stage-host.js: a close ends the call under way with an error
    const run = () => (hangs ? new Promise((_, reject) => { cut = reject; }) : new Promise((r) => { cut = r; }));
    const host = { open: async () => ({ headless: () => ({ open: async () => ({ status: 'success' }) }), run }), close: () => { closed += 1; if (cut) cut(new Error('The drawing frame was closed.')); } };
    const gate = { whenIdle: async () => true, release() {}, forget() {}, close() {} };
    const draw = createDrawer({ api, host, gate, guard: { admit: async () => ({ ok: true, release() {} }) }, visible: () => true, openDataset: () => 'a.zarr', openCells: () => 1, version: '', isStopped: () => false, isRefusal: () => false });

    let over = false;
    draw({ id: 'q1', status: 'queued' }).then(() => { over = true; });
    await turns();
    t.mock.timers.tick(HEARTBEAT_MS);
    answers.shift()({ stop: true });
    await turns();
    assert.equal(over, true, 'the lane goes on');
    assert.equal(warned.mock.callCount(), 0, 'a stop is no fault');

    [first, hangs] = [true, false];
    const second = draw({ id: 'q2', status: 'queued' });
    await turns();
    t.mock.timers.tick(HEARTBEAT_MS);
    cut();      // the plot is drawn, and the heartbeat is still on its way
    await second;
    closed = 0;
    answers.shift()({ stop: true });
    await turns();
    assert.equal(closed, 0, 'the frame is the next request\'s by now');
});

/** A lane over `state`, whose claims are let go by hand; `asked` holds what it claimed. */
function laneOver(state) {
    const asked = [], told = [], waits = [];
    const api = { claim: (id) => { asked.push(id); return new Promise((resolve) => waits.push(() => resolve({ claim: 'c', limits: { plot_s: 1 }, panels: [], dataset: 'a.zarr' }))); },
        heartbeat: async () => { told.push('phase'); return { stop: true }; } };
    const gate = { immediate: false, whenIdle: async () => false, release() {}, forget() {}, close() {} };
    const stop = startDrawLane({ state: () => state, owner: null, turned: () => told.push('turned') },
        { api, gate, host: { open: async () => ({}), close() {} }, guard: {}, visible: () => true, dataset: () => 'a.zarr', cells: () => 0 });
    return { stop, asked, told, answer: () => waits.shift()() };
}
const settled = () => new Promise((resolve) => { setImmediate(resolve); });

test('the lane looks as soon as the page has another state, and takes a drawing once however often it is told', async () => {
    const state = { renders: [] };
    const lane = laneOver(state);
    lane.stop.wake();
    assert.deepEqual(lane.asked, []);
    state.renders = [{ id: 'r1', status: 'queued' }];
    lane.stop.wake();
    lane.stop.wake();
    assert.deepEqual(lane.asked, ['r1'], 'at once, and only once while it is under way');
    lane.answer();
    await settled();
    assert.deepEqual(lane.told, ['phase', 'turned', 'turned'], 'the page is told when the server has the first phase, and as the drawing ends');
    lane.stop();
    state.renders = [{ id: 'r2', status: 'queued' }];
    lane.stop.wake();
    assert.deepEqual(lane.asked, ['r1'], 'a lane that has ended takes nothing');
});

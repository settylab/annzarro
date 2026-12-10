// One entry for a plot's partial updates (static/js/panels/plot-utilities/request-update.js).
//
// Several settings in flight draw once, when the last of them has landed; a load that was superseded, failed, or
// cancelled never writes; what cannot be changed in place goes to the full load.
//
// Run: `node --test annzarro/tests/js/request-update.test.mjs` (node >= 18).
import test from 'node:test';
import assert from 'node:assert/strict';
import { registerPlot, requestUpdate, unregisterPlot } from '../../../static/js/panels/plot-utilities/request-update.js';
import { beginLoad, cancelLoads, hasLoads, endLoad } from '../../../static/js/utils/load-scope.js';

const deferred = () => { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; };
const turn = () => new Promise((resolve) => setTimeout(resolve, 5));

/** A fake plot whose loads the test resolves by hand. */
function fake(options = {}) {
    const host = {};
    const log = { draws: [], writes: [], fulls: 0, failed: [], cancelled: 0, busy: [], idle: [], loads: [] };
    const pending = {};
    let needsFull = false;
    const plot = {
        needsFull: () => needsFull,
        fullLoad: () => { log.fulls++; },
        load: (role, signal) => {
            log.loads.push(role);
            pending[role] = deferred();
            signal.addEventListener('abort', () => pending[role].reject(signal.reason), { once: true });
            return pending[role].promise;
        },
        write: (role, result) => {
            log.writes.push([role, result]);
            if (options.nullFor === role) return null;
            return role === 'color' ? { colors: true, layout: true } : { [`${role}Axis`]: true, layout: true };
        },
        draw: async (flags) => { log.draws.push(flags); },
        busy: (role) => log.busy.push(role),
        idle: (role) => log.idle.push(role),
        failed: (error, role) => { log.failed.push([role, error.message]); },
        cancelled: () => { log.cancelled++; },
    };
    registerPlot(host, plot);
    return { host, log, pending, setNeedsFull: (v) => { needsFull = v; } };
}

test('one role: load, write, one draw with its flags', async () => {
    const { host, log, pending } = fake();
    const done = requestUpdate(host, ['x']);
    pending.x.resolve('xs');
    await done;
    assert.deepEqual(log.writes, [['x', 'xs']]);
    assert.deepEqual(log.draws, [{ xAxis: true, layout: true }]);
    assert.deepEqual(log.busy, ['x']);
    assert.deepEqual(log.idle, ['x']);
    assert.equal(hasLoads(host), false);
});

test('x then y requested, x lands first: no draw until y lands, then one draw with both flags', async () => {
    const { host, log, pending } = fake();
    const a = requestUpdate(host, ['x']);
    const b = requestUpdate(host, ['y']);
    pending.x.resolve('xs');
    await a;
    await turn();
    assert.equal(log.draws.length, 0, 'a sibling is still reading');
    pending.y.resolve('ys');
    await b;
    assert.deepEqual(log.draws, [{ xAxis: true, layout: true, yAxis: true }]);
});

test('x requested twice: the first load is aborted, its result is never written, one draw', async () => {
    const { host, log, pending } = fake();
    const first = requestUpdate(host, ['x']);
    const firstLoad = pending.x;
    const second = requestUpdate(host, ['x']);
    pending.x.resolve('new');
    await Promise.all([first, second]);
    firstLoad.resolve('old');                      // too late
    await turn();
    assert.deepEqual(log.writes, [['x', 'new']]);
    assert.equal(log.draws.length, 1);
    assert.deepEqual(log.failed, []);
});

test('a full load begun while x and colour are in flight: neither writes, nothing is drawn, nothing is owed', async () => {
    const { host, log, pending } = fake();
    const a = requestUpdate(host, ['x']);
    const b = requestUpdate(host, ['color']);
    const full = beginLoad(host, 'plot');
    pending.x.resolve('xs');
    pending.color.resolve('cs');
    await Promise.all([a, b]);
    assert.deepEqual(log.writes, []);
    assert.deepEqual(log.draws, []);
    // the next request starts clean: only its own flags are drawn
    endLoad(host, full);
    const c = requestUpdate(host, ['y']);
    pending.y.resolve('ys');
    await c;
    assert.deepEqual(log.draws, [{ yAxis: true, layout: true }]);
});

test('x lands, y fails: failed is called for y and the partial path draws nothing', async () => {
    const { host, log, pending } = fake();
    const a = requestUpdate(host, ['x']);
    const b = requestUpdate(host, ['y']);
    pending.x.resolve('xs');
    await a;
    pending.y.reject(new Error('boom'));
    await b;
    assert.deepEqual(log.failed, [['y', 'boom']]);
    assert.deepEqual(log.draws, []);
});

test('x lands, y is cancelled: x is drawn and cancelled is called once', async () => {
    const { host, log, pending } = fake();
    const a = requestUpdate(host, ['x']);
    const b = requestUpdate(host, ['y']);
    pending.x.resolve('xs');
    await a;
    cancelLoads(host, true);
    await b;
    assert.equal(log.cancelled, 1);
    assert.deepEqual(log.draws, [{ xAxis: true, layout: true }]);
});

test('needsFull: the full load once per request, no read', async () => {
    const { host, log, setNeedsFull } = fake();
    setNeedsFull(true);
    await requestUpdate(host, ['x']);
    await requestUpdate(host, ['y', 'color']);
    assert.equal(log.fulls, 2);
    assert.deepEqual(log.loads, []);
    assert.deepEqual(log.draws, []);
});

test('write returns null: the full load, no draw', async () => {
    const { host, log, pending } = fake({ nullFor: 'x' });
    const done = requestUpdate(host, ['x']);
    pending.x.resolve('empty');
    await done;
    assert.equal(log.fulls, 1);
    assert.deepEqual(log.draws, []);
});

test('a request arriving during the flush turn: no draw from the first flush, one draw after the second lands, with the union', async () => {
    const { host, log, pending } = fake();
    const a = requestUpdate(host, ['x']);
    pending.x.resolve('xs');
    await Promise.resolve();
    await Promise.resolve();                       // x has landed; its flush is waiting for the turn
    const b = requestUpdate(host, ['y']);
    await turn();
    assert.equal(log.draws.length, 0, 'the first flush left the draw to the second');
    pending.y.resolve('ys');
    await Promise.all([a, b]);
    assert.deepEqual(log.draws, [{ xAxis: true, layout: true, yAxis: true }]);
});

test('two flushes waiting for their turn together draw once: the second finds nothing left and draws nothing', async () => {
    const { host, log, pending } = fake();
    const a = requestUpdate(host, ['x']);
    pending.x.resolve('xs');
    await Promise.resolve();
    await Promise.resolve();                       // x has landed; its flush waits for the turn
    const b = requestUpdate(host, ['y']);
    pending.y.resolve('ys');                       // y lands in the same turn: its flush waits beside x's
    await Promise.all([a, b]);
    assert.deepEqual(log.draws, [{ xAxis: true, layout: true, yAxis: true }], 'one draw, not one more with no flags');
});

test('before any load has run (needsFull, as before the first draw): the full load, so the change is not lost', async () => {
    const { host, log, setNeedsFull } = fake();
    setNeedsFull(true);
    await requestUpdate(host, ['color']);
    assert.equal(log.fulls, 1);
    assert.deepEqual(log.busy, [], 'no indicator for a read that is not made');
});

test('declined: nothing starts; an unregistered host is ignored', async () => {
    const host = {};
    const started = [];
    registerPlot(host, {
        needsFull: () => false, fullLoad() {}, declined: () => true,
        load: () => { started.push('load'); return new Promise(() => {}); }, write: () => ({}), draw: async () => {},
    });
    await requestUpdate(host, ['color']);
    assert.deepEqual(started, []);
    assert.equal(hasLoads(host), false);
    unregisterPlot(host);
    await requestUpdate(host, ['x']);
});

test('a colour that lands under a running full load is drawn when that load ends (suspect 4 of the colour audit)', async () => {
    const { host, log, pending } = fake();
    const full = beginLoad(host, 'plot');                 // the full load has stamped data.generation but is still registered
    const done = requestUpdate(host, ['color']);          // needsFull() is false: a partial starts
    pending.color.resolve('new colours');
    await done;
    await turn();
    assert.deepEqual(log.writes, [['color', 'new colours']], 'the colour is in data');
    assert.equal(log.draws.length, 0, 'the full load is still running: it owns the draw');
    endLoad(host, full);                                  // the hook the plot registers draws it
    await turn();
    assert.deepEqual(log.draws, [{ colors: true, layout: true }], 'the landed colour is drawn once the full load has ended');
    await turn();
    assert.equal(log.draws.length, 1, 'nothing is drawn twice');
});

// One abort signal per load of a panel (static/js/utils/load-scope.js).
//
// A newer full load of a panel aborts every older load of it; a partial one
// (recolour, one axis) only an older load of its own kind; Cancel aborts all,
// and says it was the user's. Other panels are never touched.
//
// Run: `node --test annzarro/tests/js/load-scope.test.mjs` (node >= 18).
import test from 'node:test';
import assert from 'node:assert/strict';
import {
    beginLoad, endLoad, cancelLoads, wasCancelled, hasLoads, abortAllLoads,
    abortError, isAbort, abortOf, check, commit, commitOrStop, sleep, nextTask, newController,
    pendingPartial, partialsSettled, loadsInFlight, readJson, readText, cancelForUser,
} from '../../../static/js/utils/load-scope.js';
import { onSettleChange } from '../../../static/js/utils/settle-bus.js';

test('a newer full load aborts the older one, with an AbortError', () => {
    const host = {};
    const first = beginLoad(host, 'plot');
    const second = beginLoad(host, 'plot');
    assert.equal(first.aborted, true);
    assert.equal(first.reason.name, 'AbortError');
    assert.equal(second.aborted, false);
});

test('a full load aborts the partial ones; a partial one only its own kind', () => {
    const host = {};
    const colour = beginLoad(host, 'colour');
    const axisX = beginLoad(host, 'axis:x');
    const colour2 = beginLoad(host, 'colour');
    assert.equal(colour.aborted, true);
    assert.equal(axisX.aborted, false, 'a recolour must not drop an axis change still arriving');
    assert.equal(colour2.aborted, false);
    const plot = beginLoad(host, 'plot');
    assert.equal(axisX.aborted, true);
    assert.equal(colour2.aborted, true);
    assert.equal(plot.aborted, false);
});

test('another panel is never aborted', () => {
    const a = {}, b = {};
    const loadA = beginLoad(a, 'plot');
    const loadB = beginLoad(b, 'plot');
    beginLoad(a, 'plot');
    cancelLoads(a, true);
    assert.equal(loadA.aborted, true);
    assert.equal(loadB.aborted, false);
    assert.equal(hasLoads(b), true);
});

test('cancelLoads from the Cancel button is told from a superseded load', () => {
    const host = {};
    const old = beginLoad(host, 'plot');
    const current = beginLoad(host, 'plot');
    assert.equal(wasCancelled(old), false);
    assert.equal(cancelLoads(host, true), true);
    assert.equal(wasCancelled(current), true);
    assert.equal(wasCancelled(old), false);
    assert.equal(hasLoads(host), false);
    assert.equal(cancelLoads(host, true), false, 'nothing is running any more');
});

test('closing a panel aborts without saying the user cancelled', () => {
    const host = {};
    const load = beginLoad(host, 'table');
    cancelLoads(host);
    assert.equal(load.aborted, true);
    assert.equal(wasCancelled(load), false);
});

test('the update batch that asked for a load also ends it', () => {
    const host = {};
    const batch = new AbortController();
    const load = beginLoad(host, 'plot', batch.signal);
    assert.equal(load.aborted, false);
    batch.abort();
    assert.equal(load.aborted, true);
    assert.equal(beginLoad(host, 'plot', batch.signal).aborted, true, 'a batch already aborted starts no load');
});

test('endLoad forgets a finished load but not a newer one', () => {
    const host = {};
    const first = beginLoad(host, 'plot');
    const second = beginLoad(host, 'plot');
    endLoad(host, first);
    assert.equal(hasLoads(host), true);
    endLoad(host, second);
    assert.equal(hasLoads(host), false);
});

test('abortAllLoads ends the running loads of every panel, and none started afterwards', () => {
    const a = {};
    const b = {};
    const plot = beginLoad(a, 'plot');
    const axis = beginLoad(a, 'axis:x');
    const table = beginLoad(b, 'table');
    const ended = beginLoad({}, 'plot');
    endLoad({}, ended);          // not the host it was begun on: nothing to forget
    assert.equal(abortAllLoads('Dataset changed') >= 3, true);
    for (const signal of [plot, axis, table]) {
        assert.equal(signal.aborted, true);
        assert.equal(signal.reason.name, 'AbortError');
        assert.equal(wasCancelled(signal), false, 'a switch of dataset is not the user cancelling');
    }
    const next = beginLoad(a, 'plot');
    assert.equal(next.aborted, false, 'a load of what comes next is not touched');
    assert.equal(abortAllLoads(), 1);
    assert.equal(next.aborted, true);
    assert.equal(abortAllLoads(), 0);
});

test('a load that ended is not aborted by abortAllLoads', () => {
    const host = {};
    const done = beginLoad(host, 'plot');
    endLoad(host, done);
    abortAllLoads();
    assert.equal(done.aborted, false);
});

// ---------------------------------------------------------------------------------------------------------------
// the abort vocabulary
// ---------------------------------------------------------------------------------------------------------------

test('abortError and isAbort', () => {
    const error = abortError('why');
    assert.equal(error.name, 'AbortError');
    assert.equal(error.message, 'why');
    assert.equal(isAbort(error), true);
    assert.equal(isAbort(new TypeError('x')), false);
    assert.equal(isAbort(null), false);
    assert.equal(isAbort({ name: 'AbortError' }), true, 'fetch and streams make their own');
    assert.equal(abortError().message, 'Aborted');
});

test('abortOf returns the signal\'s own reason; check throws it', () => {
    const controller = new AbortController();
    const reason = abortError('Superseded');
    controller.abort(reason);
    assert.equal(abortOf(controller.signal), reason);
    assert.throws(() => check(controller.signal), (error) => error === reason);
    const plain = new AbortController();
    plain.abort();            // DOMException AbortError of the platform
    assert.equal(isAbort(abortOf(plain.signal)), true);
    const odd = new AbortController();
    odd.abort('just a string');
    assert.equal(abortOf(odd.signal).name, 'AbortError');
    check(null);
    check(new AbortController().signal);
});

test('commit runs fn for a live signal and skips it for an aborted one', () => {
    const host = {};
    let writes = 0;
    const live = beginLoad(host, 'axis:x');
    assert.equal(commit(live, () => { writes++; return 7; }), 7);
    assert.equal(commit(null, () => { writes++; return 8; }), 8);
    beginLoad(host, 'axis:x');       // supersedes `live`
    assert.equal(commit(live, () => { writes++; return 9; }), undefined);
    assert.equal(writes, 2);
    cancelLoads(host);
});

test('commit and commitOrStop refuse an fn that returns a thenable', () => {
    assert.throws(() => commit(null, () => Promise.resolve()), TypeError);
    assert.throws(() => commitOrStop(null, () => Promise.resolve()), TypeError);
});

test('commitOrStop throws the abort instead of returning undefined', () => {
    const controller = new AbortController();
    assert.equal(commitOrStop(controller.signal, () => 3), 3);
    controller.abort(abortError('stop'));
    let ran = false;
    assert.throws(() => commitOrStop(controller.signal, () => { ran = true; }), (e) => e.message === 'stop');
    assert.equal(ran, false);
});

test('sleep resolves, rejects with the signal\'s reason, and leaves no timer', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const done = sleep(100);
    t.mock.timers.tick(100);
    await done;
    const controller = new AbortController();
    const waiting = sleep(10000, controller.signal);
    const reason = abortError('gone');
    controller.abort(reason);
    await assert.rejects(waiting, (error) => error === reason);
    // the cleared timer never fires: ticking resolves nothing and throws nothing
    t.mock.timers.tick(20000);
    const aborted = new AbortController();
    aborted.abort(abortError('already'));
    await assert.rejects(sleep(5, aborted.signal), (e) => e.message === 'already');
    // a sleep that ran out leaves no listener: aborting afterwards is silent
    const late = new AbortController();
    const ran = sleep(5, late.signal);
    t.mock.timers.tick(5);
    await ran;
    late.abort();
});

test('nextTask resolves and checks the signal after the turn', async () => {
    await nextTask();
    const controller = new AbortController();
    const turn = nextTask(controller.signal);
    controller.abort(abortError('during'));
    await assert.rejects(turn, (e) => e.message === 'during');
    let later = false;
    const first = nextTask().then(() => { later = true; });
    assert.equal(later, false, 'a macrotask turn, not a microtask');
    await first;
});

test('newController is reached by abortAllLoads and forgotten after release', () => {
    const base = loadsInFlight();
    const a = newController();
    const b = newController();
    assert.equal(loadsInFlight(), base + 2);
    b.release();
    assert.equal(loadsInFlight(), base + 1);
    assert.equal(abortAllLoads('x') >= 1, true);
    assert.equal(a.signal.aborted, true);
    assert.equal(a.signal.reason.message, 'x');
    assert.equal(b.signal.aborted, false, 'a released controller is no longer ours to abort');
});

test('a controller released or aborted tells a waiting headless export, which would otherwise hold its last "load in flight"', () => {
    let heard = 0;
    const stop = onSettleChange(() => { heard++; });
    const released = newController();
    released.release();
    assert.equal(heard, 1, 'release tells it');
    released.release();
    assert.equal(heard, 1, 'a second release changes nothing, so says nothing');
    newController().abort(abortError('x'));
    assert.equal(heard, 2, 'an abort tells it');
    stop();
});

test('abortAllLoads aborts loads of several hosts and counts them; loadsInFlight counts across hosts', () => {
    abortAllLoads();
    const hosts = [{}, {}, {}];
    const signals = hosts.map((h) => beginLoad(h, 'plot'));
    assert.equal(loadsInFlight(), 3);
    assert.equal(abortAllLoads(), 3);
    assert.equal(loadsInFlight(), 0);
    assert.equal(signals.every((s) => s.aborted), true);
    for (const h of hosts) assert.equal(hasLoads(h), false);
});

// ---------------------------------------------------------------------------------------------------------------
// partial loads
// ---------------------------------------------------------------------------------------------------------------

test('pendingPartial counts the partial kinds, not the full ones, and drops on every way a load ends', () => {
    const host = {};
    const plot = beginLoad(host, 'plot');
    assert.equal(pendingPartial(host), 0);
    const x = beginLoad(host, 'axis:x');
    const colour = beginLoad(host, 'colour');
    assert.equal(pendingPartial(host), 2);
    endLoad(host, x);
    assert.equal(pendingPartial(host), 1);
    beginLoad(host, 'colour');                       // supersedes its own kind: still one
    assert.equal(colour.aborted, true);
    assert.equal(pendingPartial(host), 1);
    beginLoad(host, 'plot');                         // a full load aborts the partial ones
    assert.equal(pendingPartial(host), 0);
    assert.equal(plot.aborted, true);

    beginLoad(host, 'axis:y');
    cancelLoads(host, true);
    assert.equal(pendingPartial(host), 0);

    beginLoad(host, 'axis:y');
    abortAllLoads();
    assert.equal(pendingPartial(host), 0);

    const batch = new AbortController();
    beginLoad(host, 'axis:z', batch.signal);
    assert.equal(pendingPartial(host), 1);
    batch.abort();
    assert.equal(pendingPartial(host), 0, 'an external abort is forgotten at once, not at endLoad');
    assert.equal(hasLoads(host), false);
    cancelLoads(host);
});

test('partialsSettled resolves at once with none pending, after the last of two ends, and when a full load aborts both', async () => {
    const host = {};
    await partialsSettled(host);
    const x = beginLoad(host, 'axis:x');
    const y = beginLoad(host, 'axis:y');
    let settled = false;
    const waiting = partialsSettled(host).then(() => { settled = true; });
    endLoad(host, x);
    await Promise.resolve();
    assert.equal(settled, false);
    endLoad(host, y);
    await waiting;
    assert.equal(settled, true);

    beginLoad(host, 'axis:x');
    beginLoad(host, 'colour');
    let again = false;
    const second = partialsSettled(host).then(() => { again = true; });
    const full = beginLoad(host, 'plot');
    await second;
    assert.equal(again, true);
    assert.equal(full.aborted, false);
    cancelLoads(host);
});

// ---------------------------------------------------------------------------------------------------------------
// reading a body
// ---------------------------------------------------------------------------------------------------------------

const answer = (json) => ({ json, text: json });

test('readJson parses a good body and gives the fallback for one that fails to parse', async () => {
    assert.deepEqual(await readJson(answer(async () => ({ a: 1 }))), { a: 1 });
    const bad = answer(async () => { throw new SyntaxError('Unexpected end of JSON input'); });
    assert.equal(await readJson(bad), null);
    assert.deepEqual(await readJson(bad, { fallback: {} }), {});
});

test('readJson rethrows an AbortError as the same object, whatever the fallback', async () => {
    const aborted = abortError('read given up');
    const response = answer(async () => { throw aborted; });
    await assert.rejects(readJson(response, { fallback: {} }), (error) => error === aborted);
    await assert.rejects(readJson(response, { fallback: {}, signal: new AbortController().signal }), (error) => error === aborted);
});

test('readJson: a TypeError is the fallback without a signal and the abort with an aborted one', async () => {
    const response = answer(async () => { throw new TypeError('network error'); });
    assert.equal(await readJson(response), null);
    assert.equal(await readJson(response, { signal: new AbortController().signal }), null, 'a live signal: a plain failure');
    const controller = new AbortController();
    const reason = abortError('request given up');
    controller.abort(reason);
    await assert.rejects(readJson(response, { fallback: {}, signal: controller.signal }), (error) => error === reason);
});

test('readText likewise', async () => {
    assert.equal(await readText(answer(async () => 'hello')), 'hello');
    const broken = answer(async () => { throw new TypeError('x'); });
    assert.equal(await readText(broken), '');
    assert.equal(await readText(broken, { fallback: 'none' }), 'none');
    const aborted = abortError('x');
    await assert.rejects(readText(answer(async () => { throw aborted; })), (error) => error === aborted);
    const controller = new AbortController();
    controller.abort();
    await assert.rejects(readText(broken, { signal: controller.signal }), (error) => isAbort(error));
});

test('abortAllLoads does not reach a uiController, and loadsInFlight does not count it', async () => {
    const { uiController } = await import('../../../static/js/utils/load-scope.js');
    const before = loadsInFlight();
    const dialog = uiController();
    const panel = newController();
    assert.equal(loadsInFlight(), before + 1, 'only the controller of the dataset is a load');
    abortAllLoads('Dataset changed');
    assert.equal(panel.signal.aborted, true);
    assert.equal(dialog.signal.aborted, false, 'the dataset changing is not the dialog closing');
    dialog.abort();
});

test("the user's Cancel of what many panels load at once is said by the loads it ends, begun before it or after", () => {
    const batch = new AbortController(), replaced = {}, running = {}, late = {}, other = {};
    const older = beginLoad(replaced, 'plot', batch.signal), newer = beginLoad(replaced, 'plot');
    const stopped = beginLoad(running, 'plot', batch.signal), untouched = beginLoad(other, 'plot');
    cancelForUser(batch);
    assert.equal(stopped.aborted && wasCancelled(stopped), true);
    assert.equal(wasCancelled(beginLoad(late, 'plot', batch.signal)), true, 'a panel that begins after the press');
    assert.equal(older.aborted, true);
    assert.equal(wasCancelled(older), false, 'a load that a newer one had replaced was not ended by it');
    assert.deepEqual([newer.aborted, untouched.aborted], [false, false]);
    const superseded = new AbortController(), silent = beginLoad({}, 'plot', superseded.signal);
    superseded.abort();
    assert.deepEqual([silent.aborted, wasCancelled(silent)], [true, false], 'a newer change of cells is no Cancel');
});

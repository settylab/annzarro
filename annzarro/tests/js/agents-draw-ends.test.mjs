// A drawing for an agent ends in any case: a frame that does not come up, whose app does not finish its start or which does not take the set
// (static/js/agents/stage-host.js) is reported as not drawn, with words, and the next drawing begins (static/js/agents/draw-run.js).
// Run: `node --test annzarro/tests/js/agents-draw-ends.test.mjs`.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createStageHost } from '../../../static/js/agents/stage-host.js';
import { createDrawer } from '../../../static/js/agents/draw-run.js';

const never = () => new Promise(() => {});

/** A page whose frames hold `app()` as their window; `frames` are the ones in the page. */
function pageOf(app) {
    const frames = [];
    const document = { createElement: () => ({ dataset: {}, style: {}, setAttribute() {}, contentWindow: app(), remove() { frames.splice(frames.indexOf(this), 1); } }),
        body: { appendChild: (f) => frames.push(f) } };
    return { frames, win: { document, location: { href: 'http://x.test/' }, setTimeout, clearTimeout, requestAnimationFrame: (fn) => setTimeout(fn, 1) } };
}

const started = (over = {}) => ({ annzarro: { ready: Promise.resolve() }, annzarroHeadless: { open: async () => ({ status: 'success' }), run: async () => ({}) }, ...over });

function hostOf(app, { headers, fetchFn } = {}) {
    const { frames, win } = pageOf(app);
    return { frames, host: createStageHost({ appUrl: (p) => p, win, headers, fetchFn, startMs: 40 }) };
}

const CLAIM = { id: 'r1', dataset: 'a.zarr' };

for (const [what, app, extra] of [
    ['the document of the frame is not answered', () => started(), { headers: () => ({ 'X-Owner': 'k' }), fetchFn: never }],
    ['the app in the frame does not come up', () => ({}), {}],
    ['the start of the app in the frame does not end', () => started({ annzarro: { ready: never() } }), {}],
]) {
    test(`${what}: the frame is given up after its limit and removed`, { timeout: 5000 }, async () => {
        const { frames, host } = hostOf(app, extra);
        await assert.rejects(host.open(CLAIM), (error) => /did not start/.test(error.message) && error.forReader === true);
        assert.equal(frames.length, 0);
    });
}

test('a set the frame does not take ends with words; one it takes is handed on', { timeout: 5000 }, async () => {
    const stuck = await hostOf(() => started({ annzarroHeadless: { open: never } })).host.open(CLAIM);
    await assert.rejects(stuck.headless().open({}, { timeoutMs: 10 }), (error) => /panel set/.test(error.message) && error.forReader === true);
    const fine = await hostOf(() => started()).host.open(CLAIM);
    assert.deepEqual(await fine.headless().open({}, { timeoutMs: 10 }), { status: 'success' });
});

test('an answer that comes after the frame was given up goes into no later frame', { timeout: 5000 }, async () => {
    let answer;
    const answers = [new Promise((ok) => { answer = ok; }), Promise.resolve({ ok: true, text: async () => '<head>second' })];
    const { frames, host } = hostOf(() => started(), { headers: () => ({ 'X-Owner': 'k' }), fetchFn: () => answers.shift() });
    await assert.rejects(host.open(CLAIM));
    await host.open({ ...CLAIM, id: 'r2' });
    answer({ ok: true, text: async () => '<head>first' });
    await new Promise((ok) => setTimeout(ok, 5));
    assert.equal(frames.length, 1);
    assert.match(frames[0].srcdoc, /second/);
});

/** A drawer whose host is `host`; the request has two plots. */
function drawerOf(host, over = {}) {
    const events = [];
    const api = { claim: async () => ({ claim: 'tok', dataset: 'a.zarr', purpose: 'figure', formats: ['png'], limits: { plot_s: 5 }, panels: [{ id: 'p1' }, { id: 'p2' }], document: { view: {} } }),
        heartbeat: async () => ({ stop: false }), upload: async (id, claim, panel, body) => { events.push([panel, body.ok, body.reason]); }, done: async () => { events.push('done'); }, ...over.api };
    const gate = { whenIdle: async () => true, release() {}, forget() {}, close() {} };
    const guard = { admit: async () => ({ ok: true, why: '', release() {} }) };
    const draw = createDrawer({ api, host: { close() {}, ...host }, gate, guard, visible: () => true, openDataset: () => 'a.zarr', openCells: () => 1, version: '',
        isStopped: over.isStopped || (() => false), isRefusal: () => false });
    return { events, draw };
}

const WORDS = 'The drawing did not start.';
const gaveUp = async () => { throw Object.assign(new Error(WORDS), { forReader: true }); };

test('a drawing whose frame does not start is reported, every plot with the words, and it is over', async () => {
    const { events, draw } = drawerOf({ open: gaveUp });
    await draw(CLAIM);
    assert.deepEqual(events, [['p1', false, WORDS], ['p2', false, WORDS], 'done']);
});

test('a drawing that breaks off keeps the plots it has; the words of the error stay in the console', async () => {
    const frame = { headless: () => ({ open: async () => ({ status: 'success', subset: { n: 1 } }) }),
        run: async (doc, { ids }, hooks) => { if (ids[0] === 'p2') throw new Error('x is undefined'); await hooks.progress({ panel: ids[0], ok: true, images: {} }); } };
    const { events, draw } = drawerOf({ open: async () => frame });
    await draw(CLAIM);
    assert.deepEqual(events.map((e) => (Array.isArray(e) ? e.slice(0, 2) : e)), [['p1', true], ['p2', false], 'done']);
    assert.doesNotMatch(events[1][2], /undefined/);
});

test('a page that is left, and one that was told to stop, report nothing: the request is another page\'s, or over', async () => {
    const left = drawerOf({ open: gaveUp }, { isStopped: () => true });
    await left.draw(CLAIM);
    assert.deepEqual(left.events, []);
    const told = drawerOf({ open: gaveUp }, { api: { heartbeat: async () => ({ stop: true }) } });
    await told.draw(CLAIM);
    assert.deepEqual(told.events, []);
});

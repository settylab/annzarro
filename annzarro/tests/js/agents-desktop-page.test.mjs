// The page's side of the desktop app (M3-CONTRACT 10.2 to 10.4): who claims a drawing, what the app is told, the lane host's gate and the
// Connect text of the app. Run: `node --test annzarro/tests/js/agents-desktop-page.test.mjs`.
import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

import { claimable } from '../../../static/js/agents/draw-pick.js';
import { createDrawer } from '../../../static/js/agents/draw-run.js';
import { createNoWaitGate, createLaneReporter } from '../../../static/js/agents/desktop-page.js';
import { shellWord } from '../../../static/js/agents/connect-prompt.js';
import { install } from './agents-minidom.mjs';

const INSTANCE = '3f9c21ab6d0e4c57a1b2c3d4e5f60718';
const app = { policy: { reach: { desktop: true } }, renders: [{ id: 'a', status: 'queued', grant: 'g' }], grants: [] };

test('in the app the main window never claims; the lane host does', () => {
    assert.equal(claimable(app), null);
    assert.equal(claimable(app, { lane: true }).id, 'a');
    assert.equal(claimable({ ...app, policy: { reach: { desktop: false } } }).id, 'a', 'a browser page claims as before');
});

test('the app is wanted to draw while there is an allowed agent that is not paused', () => {
    const grants = (...list) => ({ grants: list.map(([status, paused]) => ({ status, paused })) });
    assert.equal(laneWanted(grants(['allowed', false])), true);
    assert.equal(laneWanted(grants(['allowed', true], ['allowed', false])), true);
    for (const state of [null, grants(), grants(['allowed', true]), grants(['pending', false]), { ...grants(['allowed', false]), paused: true }]) {
        assert.equal(laneWanted(state), false, JSON.stringify(state));
    }
});

test('the app hears of a change only', () => {
    const told = [];
    const report = createLaneReporter({ agentLane: (wanted) => told.push(wanted) });
    const on = { grants: [{ status: 'allowed' }] };
    for (const state of [{ grants: [] }, { grants: [] }, on, on, { grants: [] }]) report(state);
    assert.deepEqual(told, [false, true, false]);
    createLaneReporter(undefined)(on);      // a browser page has no app to tell
});

test('the lane host waits for no quiet moment and never reads "Waiting until you pause"', async () => {
    const gate = createNoWaitGate();
    assert.equal(gate.idle(), true);
    assert.equal(await gate.whenIdle(() => false), true);
    assert.equal(await gate.whenIdle(() => true), false, 'a stopped request does not go on');
    const phases = [];
    const api = {
        claim: async () => ({ claim: 't', dataset: 'a.zarr', purpose: 'figure', formats: ['png'], limits: { plot_s: 5 }, panels: [{ id: 'p' }], document: { view: {} } }),
        heartbeat: async (id, claim, body) => { phases.push(body.phase); return { stop: false }; }, upload: async () => {}, done: async () => {},
    };
    const frame = { headless: () => ({ open: async () => ({ status: 'success' }) }), run: async (document, options, hooks) => { await hooks.before(); return {}; } };
    const draw = createDrawer({ api, host: { open: async () => frame, close() {} }, gate, guard: { admit: async () => ({ ok: true, release() {} }) }, visible: () => true,
        openDataset: () => '', openCells: () => 1, version: '', isStopped: () => false, isRefusal: () => false });
    await draw({ id: 'r', status: 'queued' });
    assert.ok(phases.length && !phases.includes('waiting_idle'), String(phases));
});

/** What the app is told about a state, asked of a fresh reporter. */
const laneWanted = (state) => { let told = null; createLaneReporter({ agentLane: (wanted) => { told = wanted; } })(state); return told; };

const PATHS = ['/Applications/My Apps/AnnZarro.app/Contents/Resources/server/annzarro-server', "/home/a'b/annzarro-server", '/opt/$(x)/annzarro-server', '/opt/a;b/annzarro-server'];

test("the program the app ships is named, quoted for the shell", () => {
    for (const path of PATHS) {
        const line = shellWord(path, 'linux');
        assert.equal(execFileSync('sh', ['-c', `printf %s ${line}`], { encoding: 'utf8' }), path, line);
    }
    assert.equal(shellWord('/usr/bin/annzarro', 'linux'), '/usr/bin/annzarro');
    assert.equal(shellWord('C:\\Program Files\\AnnZarro\\resources\\server\\annzarro-server.exe', 'win32'), '"C:\\Program Files\\AnnZarro\\resources\\server\\annzarro-server.exe"');
    const plain = shellWord('C:\\AnnZarro\\annzarro-server.exe', 'win32');
    assert.equal(plain, '"C:\\AnnZarro\\annzarro-server.exe"');
    assert.equal(execFileSync('sh', ['-c', `printf %s ${plain}`], { encoding: 'utf8' }), 'C:\\AnnZarro\\annzarro-server.exe', 'Git Bash takes a bare backslash away');
    for (const bad of [null, '', 'a\nb', '/x/`id`/annzarro', 'x'.repeat(2000)]) assert.equal(shellWord(bad, 'linux'), 'annzarro', String(bad));
    for (const bad of ['C:\\%TEMP%\\a.exe', 'C:\\a"b\\a.exe', 'C:\\$x\\a.exe']) assert.equal(shellWord(bad, 'win32'), 'annzarro', bad);
});

/** A controller over a scripted server: `answers` are what `state` says, one per poll. */
async function desktopController({ answers, desktop = true }) {
    globalThis.location = { origin: "http://127.0.0.1:39487", hostname: "127.0.0.1", pathname: "/", protocol: "http:" };
    install();
    const { createController } = await import('../../../static/js/agents/controller.js');
    const seen = [];
    const timers = [];
    const button = { lock: () => seen.push('lock'), hide: () => seen.push('hide'), show: () => seen.push('show'), isLocked: () => false, onOpen: (fn) => { button.open = fn; }, setExpanded() {} };
    const asked = [];
    const state = async () => { asked.push(1); return answers.length > 1 ? answers.shift() : answers[0]; };
    const told = [];
    const controller = createController({
        api: { state, me: async () => null, putView: async () => {}, makePrompt: async () => { throw new Error('no prompt here'); }, activity: async () => ({ records: [] }) }, button, ownerStore: { get: () => null, clear() {}, watch() {} },
        instance: INSTANCE, location: { hostname: '127.0.0.1', protocol: 'http:', origin: 'http://127.0.0.1:39487', port: '39487' }, openDatasets: () => [],
        desktop, reportLane: (s) => told.push(s.grants.length), later: (fn) => timers.push(fn),
    });
    return { controller, seen, timers, told, asked };
}
const settle = () => new Promise((resolve) => setTimeout(resolve, 20));
const ok = { status: 'changed', etag: null, state: { login: false, grants: [], renders: [], drawn: [], policy: { reach: { desktop: true } } } };

test('in the app a locked answer shows no lock and asks again; the app renews the token', async (t) => {
    const c = await desktopController({ answers: [{ status: 'locked' }, ok] });
    t.after(() => { c.controller.poller.stop(); delete globalThis.document; delete globalThis.bootstrap; });
    await c.controller.start();
    await settle();
    assert.deepEqual(c.seen, ['hide']);
    assert.equal(c.timers.length, 1);
    c.timers.pop()();
    await settle();
    assert.equal(c.controller.mode(), 'ready');
    assert.ok(c.seen.includes('show') && !c.seen.includes('lock'), String(c.seen));
    assert.deepEqual(c.told, [0], 'the app is told of the state');
});

test('a browser page still shows the lock', async (t) => {
    const c = await desktopController({ answers: [{ status: 'locked' }], desktop: false });
    t.after(() => { c.controller.poller.stop(); delete globalThis.document; delete globalThis.bootstrap; });
    await c.controller.start();
    await settle();
    assert.deepEqual(c.seen, ['lock']);
    assert.equal(c.timers.length, 0);
});

test('File ▸ Agents… opens the panel, and only once the interface is ready', async (t) => {
    const c = await desktopController({ answers: [ok] });
    t.after(() => { c.controller.poller.stop(); delete globalThis.document; delete globalThis.bootstrap; });
    assert.equal(c.controller.openPanel(), false, 'not before the first answer');
    await c.controller.start();
    await settle();
    assert.equal(c.controller.openPanel(), true);
    assert.equal(c.controller.panel.isOpen(), true);
});

test('the drawing status in the app says where it draws', async (t) => {
    install();
    t.after(() => { delete globalThis.document; delete globalThis.bootstrap; });
    const { drawingSection } = await import('../../../static/js/agents/panel-waiting.js');
    const { setAgentHook } = await import('../../../static/js/agents/hooks.js');
    setAgentHook('drawing', (await import('../../../static/js/agents/drawing-status.js')).fillDrawing);
    const renders = [{ id: 'r', status: 'drawing', agent: 'Claude', total: 2, current: { index: 1, type: 'cell-plot' } }];
    const words = (state) => drawingSection(state, { api: {}, cancel() {} }).map((n) => n.textContent).join(' ');
    assert.match(words({ renders, policy: { reach: { desktop: true } } }), /AnnZarro draws in the background/);
    assert.doesNotMatch(words({ renders, policy: { reach: {} } }), /in the background/);
});

test('a drawing keeps its Cancel while the words of its line change, and another drawing comes above it', async (t) => {
    install();
    t.after(() => { delete globalThis.document; });
    const { fillDrawing } = await import('../../../static/js/agents/drawing-status.js');
    const mount = globalThis.document.createElement('div'), canceled = [], env = { api: {}, cancel: (r) => canceled.push(r.id) };
    const first = { id: 'r', status: 'queued', agent: 'Claude', total: 2 }, second = { id: 's', status: 'queued', agent: 'Claude', total: 1 };
    const buttons = () => mount.all().filter((n) => n.tagName === 'BUTTON');
    fillDrawing(mount, { ...env, renders: [first] });
    const [stays] = buttons(), words = mount.firstChild.firstChild.firstChild;
    fillDrawing(mount, { ...env, renders: [first] });
    assert.equal(mount.firstChild.firstChild.firstChild, words, 'the same words are not put in again: a screen reader would say them again');
    assert.match(mount.textContent, /^Waiting to draw 2 plots/);
    fillDrawing(mount, { ...env, renders: [{ ...first, status: 'drawing', current: { index: 1, type: 'cell-plot' } }, second] });
    assert.match(mount.textContent, /^Waiting to draw 1 plot.*Drawing 2 plots.*1 of 2/);
    assert.equal(buttons().length, 2);
    assert.equal(buttons()[1], stays);
    const [above] = buttons();
    fillDrawing(mount, { ...env, renders: [second] });
    assert.deepEqual(buttons(), [above], 'what ended goes, the other stays');
    above.click();
    assert.deepEqual(canceled, ['s']);
});

test('a drawing that has ended leaves its place empty for a moment, whatever comes meanwhile, and takes it again if it is back', async (t) => {
    install();
    t.after(() => { delete globalThis.document; });
    let now = 0;
    t.mock.method(performance, 'now', () => now);
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const { fillDrawing, holds } = await import('../../../static/js/agents/drawing-status.js');
    const mount = globalThis.document.createElement('div'), row = (id) => ({ id, status: 'queued', agent: `Agent ${id}`, total: 1 });
    const fill = (...ids) => fillDrawing(mount, { api: {}, cancel: () => {}, renders: ids.map(row) });
    const places = () => mount.childNodes.map((n) => n.dataset.line || '-');
    fill('a', 'b', 'c');
    const [c, , a] = mount.childNodes;
    fill('a', 'c', 'd');
    assert.deepEqual(places(), ['d', 'c', '-', 'a'], 'one ends and one comes at once');
    assert.equal(mount.childNodes[2].textContent, '');
    assert.equal(mount.childNodes[2].attrs['aria-hidden'], 'true');
    fill('a', 'b', 'c', 'd');
    assert.deepEqual(places(), ['d', 'c', 'b', 'a'], 'it is back');
    assert.deepEqual([mount.childNodes[3], mount.childNodes[1]], [a, c], 'the others were not drawn anew');
    fill('b', 'c', 'd');
    fill('b', 'c');
    assert.deepEqual(places(), ['-', 'c', 'b', '-']);
    for (let i = 0; i < 8; i += 1) { now += 250; t.mock.timers.tick(250); }
    assert.deepEqual(places(), ['c', 'b']);
    const part = globalThis.document.createElement('div');
    part.append(mount);
    holds(part, mount.childNodes.length);
    fill('b');
    assert.ok('several' in part.dataset, 'the empty place counts');
    for (let i = 0; i < 8; i += 1) { now += 250; t.mock.timers.tick(250); }
    assert.deepEqual([places(), 'several' in part.dataset], [['b'], false], 'the limit goes with it');
});

test('a drawing that is allowed later than one asked for after it comes on top, and the lines that stand are not drawn anew', async (t) => {
    install();
    t.after(() => { delete globalThis.document; });
    const { fillDrawing } = await import('../../../static/js/agents/drawing-status.js');
    const row = (id, more) => ({ id, status: 'queued', agent: `Agent ${id}`, total: 1, ...more }), asks = { consent_needed: true };
    const opened = (...renders) => { const mount = globalThis.document.createElement('div'); fillDrawing(mount, { api: {}, cancel: () => {}, renders }); return mount; };
    const places = (mount) => mount.childNodes.map((n) => n.dataset.line || '-');
    const mount = opened(row('a', asks), row('b'), row('c')), [c, b] = mount.childNodes, fill = (...renders) => fillDrawing(mount, { api: {}, cancel: () => {}, renders });
    fill(row('a'), row('b', { behind: true }), row('c'));
    assert.deepEqual(places(mount), ['a', 'c', 'b']);
    assert.deepEqual(mount.childNodes.slice(1), [c, b], 'the same lines');
    assert.match(b.textContent, /waits for the drawing before it/, 'each has its own words');
    assert.match(c.textContent, /^Waiting to draw 1 plot for .*Agent c/);
    fill(row('a'), row('b'), row('c'));
    assert.deepEqual(places(mount), ['a', 'c', 'b'], 'from then on it stands');
    assert.deepEqual(places(opened(row('a'), row('b'), row('c'))), ['c', 'b', 'a'], 'a page that opens has the order of the asking');
    const ended = opened(row('a', asks), row('b'), row('c'));
    fillDrawing(ended, { api: {}, cancel: () => {}, renders: [row('a'), row('c')] });
    assert.deepEqual(places(ended), ['a', 'c', '-'], 'beside a place that is still empty');
    fillDrawing(ended, { api: {}, cancel: () => {}, renders: [row('a'), row('b'), row('c')] });
    assert.deepEqual(places(ended), ['a', 'c', 'b'], 'what is back has its own place');
});

test('no text of an agent module says "server" for itself: the app has the words of its host', () => {
    const dir = path.resolve(import.meta.dirname, '../../../static/js/agents');
    const bad = [];
    for (const name of fs.readdirSync(dir).filter((n) => n.endsWith('.js'))) {
        const code = fs.readFileSync(path.join(dir, name), 'utf8').replace(/\/\*[\s\S]*?\*\/|(^|\s)\/\/[^\n]*/g, '$1');
        for (const m of code.matchAll(/'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`/g)) {
            const said = (m[1] ?? m[2] ?? m[3]).replace(/\$\{[^}]*\}/g, '').replace(/MCP server/g, '')   // the protocol's own noun, not AnnZarro
                .replace("Your MCP client must verify the server's certificate; never turn that off.", '');   // 3k's sentence, TLS's noun; a network address only
            if (/\s/.test(said) && /\bservers?\b/i.test(said)) bad.push(`${name}: ${said}`);
        }
    }
    assert.deepEqual(bad, []);
});

test('opening the panel asks the server at once, not at the next poll', async (t) => {
    const c = await desktopController({ answers: [ok], desktop: false });
    t.after(() => { c.controller.poller.stop(); delete globalThis.document; delete globalThis.bootstrap; });
    await c.controller.start();
    await settle();
    assert.equal(c.asked.length, 1);
    assert.equal(c.controller.openPanel(), true);
    await settle();                                   // far less than the shortest poll (2 s): only the opening can have asked
    assert.equal(c.asked.length, 2);
});

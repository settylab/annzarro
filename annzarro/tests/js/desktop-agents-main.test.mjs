// The desktop app's agent wiring (annzarro/desktop/electron/agents-main.js, M3-CONTRACT 10.2 and 10.3) with stand-ins for Electron and a
// stub server that does the server's half of the handshake. Run: `node --test annzarro/tests/js/desktop-agents-main.test.mjs`.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const ELECTRON = '../../desktop/electron';
const { createAgents } = require(`${ELECTRON}/agents-main.js`);
const { HEADER, mac } = require(`${ELECTRON}/agents-logic.js`);
const shellLogic = require(`${ELECTRON}/shell-logic.js`);
const TOKEN_HEADER = 'X-AnnZarro-Token';
const SERVER_TOKEN = 'ab'.repeat(32);
const INSTANCE = '3f9c21ab6d0e4c57a1b2c3d4e5f60718';
const SECRET = '11'.repeat(32);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
async function until(check, what) {
    for (let i = 0; i < 200; i += 1) { if (check()) return; await sleep(10); }
    assert.fail(`never: ${what}`);
}

/** The server's half: `on` is agents on; `tokens` are the valid owner tokens; `serverToken`, as the desktop server, refuses a request without it. */
async function stub({ on = true, expiresIn = 3600, blocked = false, serverToken = null } = {}) {
    const server = { handshakes: 0, tokens: new Set(), log: [], held: null };      // held: the first local/hello waits for it
    const listener = http.createServer((req, res) => {
        let data = '';
        req.on('data', (d) => { data += d; });
        req.on('end', async () => {
            const body = data ? JSON.parse(data) : {};
            const send = (status, json) => { res.writeHead(status, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(json)); };
            server.log.push(`${req.method} ${req.url}`);
            if (serverToken && req.headers[TOKEN_HEADER.toLowerCase()] !== serverToken) {
                server.refused = (server.refused || 0) + 1;
                res.writeHead(403, { 'Content-Type': 'text/plain' });
                return res.end('forbidden\n');
            }
            if (req.url === '/api/v1/agent/local/hello' && server.held) { const wait = server.held; server.held = null; await wait; }
            if (blocked && req.url === '/api/v1/agent/cannot-start') return send(200, { cannot_start: true, reason: 'r', fix: 'f', advice: null });
            if (!on || blocked) return send(404, {});
            if (req.url === '/api/v1/agent/hello') return send(200, { annzarro: true, instance: INSTANCE });
            if (req.url === '/api/v1/agent/local/hello') return send(200, { instance: INSTANCE, nonce: 'ab'.repeat(16), proof: mac(SECRET, ['server', INSTANCE, body.nonce]) });
            if (req.url === '/api/v1/agent/local/unlock') return send(200, { key: 'k' });
            if (req.url === '/api/v1/agent/owner') {
                server.handshakes += 1;
                const token = `azown_${server.handshakes}`;
                server.tokens.add(token);
                return send(200, { token, expires: new Date(Date.now() + expiresIn * 1000).toISOString(), idle_s: 600 });
            }
            if (req.url === '/api/v1/agent/state') return server.tokens.has(req.headers[HEADER.toLowerCase()]) ? send(200, {}) : send(403, { error: 'locked' });
            return send(404, {});
        });
    });
    await new Promise((resolve) => listener.listen(0, '127.0.0.1', resolve));
    server.url = `http://127.0.0.1:${listener.address().port}`;
    server.close = () => { listener.closeAllConnections(); listener.close(); };
    return server;
}

function runFile(dir, url, mode = 0o600) {
    fs.mkdirSync(path.join(dir, 'run'), { recursive: true, mode: 0o700 });
    const file = path.join(dir, 'run', `agent-${INSTANCE}.json`);
    fs.writeFileSync(file, JSON.stringify({ instance: INSTANCE, url, secret: SECRET, pid: process.pid }));
    fs.chmodSync(file, mode);
}

/** Electron's parts as far as the module uses them. */
function electron() {
    const made = [];
    const session = { webRequest: { onBeforeSendHeaders(fn) { session.before = fn; }, onCompleted(fn) { session.completed = fn; } } };
    class BrowserWindow {
        constructor(options) {
            this.options = options; this.destroyed = false; this.events = {}; this.id = made.length + 1;
            const events = this.events;
            this.webContents = { id: 100 + this.id, events: {}, on(name, fn) { this.events[name] = fn; }, setWindowOpenHandler: (fn) => { events.open = fn; } };
            made.push(this);
        }
        loadURL(url) { this.url = url; return Promise.resolve(); }
        on(name, fn) { this.events[name] = fn; }
        isDestroyed() { return this.destroyed; }
        destroy() { this.destroyed = true; }
    }
    return { BrowserWindow, session, made, alive: () => made.filter((w) => !w.destroyed) };
}

async function app(t, options = {}) {
    const server = await stub(options);
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'az-agents-'));
    runFile(dir, options.recordUrl || server.url, options.mode);
    const parts = electron();
    let mains = 1;
    const serverHeaders = options.serverToken ? (url, h) => shellLogic.headersWithToken(url, server.url, options.serverToken, h) : undefined;
    const agents = createAgents({ BrowserWindow: parts.BrowserWindow, session: parts.session, log: { info() {}, warn() {} }, stateDir: () => dir, mainWindows: () => mains, serverHeaders, ...options.deps });
    t.after(() => { agents.stop(); server.close(); fs.rmSync(dir, { recursive: true, force: true }); });
    // main.js's one listener: the server token (with serverToken), then the owner header from the agent wiring
    const headers = (details) => {
        const d = { requestHeaders: {}, resourceType: 'xhr', frame: { origin: server.url }, ...details };
        const base = options.serverToken ? shellLogic.headersWithToken(d.url, server.url, options.serverToken, d.requestHeaders) : d.requestHeaders;
        return agents.requestHeaders(d, base);
    };
    return { server, agents, parts, headers, closeMain: () => { mains = 0; agents.reconcile(); } };
}

test('with agents off nothing is there: no handshake, no listener, no window', async (t) => {
    const a = await app(t, { on: false });
    assert.equal(await a.agents.start(a.server.url), false);
    a.agents.setWanted(true);
    assert.equal(a.parts.session.before, undefined);
    assert.deepEqual(a.headers({ url: `${a.server.url}/api/v1/agent/state`, requestHeaders: { a: '1' } }), { a: '1' }, 'headers pass unchanged');
    assert.equal(a.parts.made.length, 0);
    assert.equal(a.server.handshakes, 0);
});

test('agents switched on that could not start: the menu item is there, and nothing else is set up', async (t) => {
    const a = await app(t, { blocked: true });
    assert.equal(await a.agents.start(a.server.url), true);
    a.agents.setWanted(true);
    assert.equal(a.server.handshakes, 0);
    assert.equal(a.parts.session.before, undefined, 'no header is added to any request');
    assert.equal(a.parts.made.length, 0, 'no hidden window');
});

test("the app's own requests carry the owner token; nothing else does", async (t) => {
    const a = await app(t);
    assert.equal(await a.agents.start(a.server.url), true);
    const state = `${a.server.url}/api/v1/agent/state`;
    assert.equal(a.headers({ url: state })[HEADER], 'azown_1');
    assert.equal(a.headers({ url: state, frame: { origin: 'null' }, requestHeaders: { 'x-annzarro-owner': 'x' } })['x-annzarro-owner'], undefined);
    assert.equal(a.headers({ url: state, frame: { origin: 'null' } })[HEADER], undefined);
    assert.equal(a.headers({ url: `${a.server.url}/api/v1/datasets` })[HEADER], undefined);
});

test('the lane window: hidden, never throttled, its own navigation carries the token, and it goes when not wanted', async (t) => {
    const a = await app(t);
    await a.agents.start(a.server.url);
    a.agents.setWanted(true);
    const [lane] = a.parts.alive();
    assert.equal(lane.url, `${a.server.url}/agent/lane`);
    assert.equal(lane.options.show, false);
    assert.deepEqual(lane.options.webPreferences, { nodeIntegration: false, contextIsolation: true, sandbox: true, backgroundThrottling: false });
    assert.deepEqual(lane.events.open(), { action: 'deny' });
    let prevented = false;
    lane.webContents.events['will-navigate']({ preventDefault: () => { prevented = true; } });
    assert.equal(prevented, true);
    assert.equal(a.headers({ url: lane.url, resourceType: 'mainFrame', webContentsId: lane.webContents.id })[HEADER], 'azown_1');
    assert.equal(a.headers({ url: lane.url, resourceType: 'mainFrame', webContentsId: 7 })[HEADER], undefined, 'another window opening it gets none');
    a.agents.setWanted(true);
    assert.equal(a.parts.alive().length, 1);
    a.agents.setWanted(false);
    assert.equal(a.parts.alive().length, 0);
});

test('never unseen: it goes with the last main window and with the server', async (t) => {
    const a = await app(t);
    await a.agents.start(a.server.url);
    a.agents.setWanted(true);
    a.closeMain();
    assert.equal(a.parts.alive().length, 0);
    const b = await app(t);
    await b.agents.start(b.server.url);
    b.agents.setWanted(true);
    b.agents.stop();
    assert.equal(b.parts.alive().length, 0);
    assert.equal(b.headers({ url: `${b.server.url}/api/v1/agent/state` })[HEADER], undefined, 'the token is forgotten');
});

test('a renderer that stopped is made again, not at once', async (t) => {
    let at = 0;
    const timers = [];
    const a = await app(t, { deps: { now: () => at, setTimer: (fn, ms) => { timers.push([fn, ms]); return timers.length; }, clearTimer() {} } });
    await a.agents.start(a.server.url);
    a.agents.setWanted(true);
    timers.length = 0;
    at = 1000;
    a.parts.made[0].webContents.events['render-process-gone']({}, { reason: 'crashed' });
    assert.equal(a.parts.alive().length, 0);
    assert.equal(timers.at(-1)[1], 9000);
    at = 10000;
    timers.at(-1)[0]();
    assert.equal(a.parts.alive().length, 1);
});

test('a token that ended is replaced when an agent route answers locked, and not for another refusal', async (t) => {
    let at = Date.now();
    const a = await app(t, { deps: { now: () => at } });
    await a.agents.start(a.server.url);
    const state = `${a.server.url}/api/v1/agent/state`;
    a.parts.session.completed({ url: state, statusCode: 403 });      // the token is good: some other refusal
    await until(() => a.server.log.filter((l) => l === 'GET /api/v1/agent/state').length === 1, 'the probe');
    await sleep(30);
    assert.equal(a.server.handshakes, 1);
    a.server.tokens.clear();
    at += 60000;
    a.parts.session.completed({ url: state, statusCode: 403 });
    await until(() => a.headers({ url: state })[HEADER] === 'azown_2', 'a new token');
});

test('the token is replaced when a quarter of its time is left', async (t) => {
    const timers = [];
    const a = await app(t, { expiresIn: 4000, deps: { setTimer: (fn, ms) => { timers.push([fn, ms]); return timers.length; }, clearTimer() {} } });
    await a.agents.start(a.server.url);
    const [fn, ms] = timers.at(-1);
    assert.ok(ms > 2990e3 && ms <= 3000e3, String(ms));
    fn();
    await until(() => a.server.handshakes === 2, 'the renewal');
});

test('a run file another user can read, or one naming another address, gives nothing', { skip: process.platform === 'win32' }, async (t) => {
    for (const options of [{ mode: 0o644 }, { recordUrl: 'http://192.0.2.7:8000' }]) {
        const a = await app(t, options);
        assert.equal(await a.agents.start(a.server.url), true, 'agents are on all the same');
        assert.equal(a.server.handshakes, 0);
        assert.ok(!a.server.log.some((l) => l.includes('local/')), 'nothing was sent');
    }
});

test('every module main.js needs is shipped', () => {
    const dir = path.resolve(import.meta.dirname, ELECTRON);
    const shipped = JSON.parse(fs.readFileSync(path.join(dir, 'package.json'), 'utf8')).build.files;
    const seen = new Set();
    const walk = (name) => {
        if (seen.has(name)) return;
        seen.add(name);
        for (const m of fs.readFileSync(path.join(dir, name), 'utf8').matchAll(/require\('\.\/([\w-]+)(?:\.js)?'\)/g)) walk(`${m[1]}.js`);
    };
    walk('main.js');
    assert.deepEqual([...seen].filter((name) => !shipped.includes(name)), []);
    assert.ok(seen.has('agents-main.js'), 'main.js uses the wiring');
});

test('a request whose frame is gone still goes out, without the header', async (t) => {
    const a = await app(t);
    await a.agents.start(a.server.url);
    const frame = { get origin() { throw new Error('Render frame was disposed'); } };
    const out = a.headers({ url: `${a.server.url}/api/v1/agent/state`, frame, requestHeaders: { 'X-AnnZarro-Owner': 'page' } });
    assert.deepEqual(out, {});
});

test('a restart during a handshake gets its own token at once', async (t) => {
    const a = await app(t);
    let release;
    a.server.held = new Promise((resolve) => { release = resolve; });
    const first = a.agents.start(a.server.url);
    await until(() => a.server.log.includes('POST /api/v1/agent/local/hello'), 'the first handshake is in flight');
    a.agents.stop();
    await a.agents.start(a.server.url);
    const state = { url: `${a.server.url}/api/v1/agent/state` };
    assert.equal(a.headers(state)[HEADER], 'azown_1', 'the second start did its own handshake');
    release();
    await first;
    assert.equal(a.headers(state)[HEADER], 'azown_1', 'the one of the stopped server changes nothing');
});

test('on the desktop server, which wants its token on every route, the handshake and the agent requests carry it', async (t) => {
    let at = Date.now();
    const a = await app(t, { serverToken: SERVER_TOKEN, deps: { now: () => at } });
    assert.equal(await a.agents.start(a.server.url), true);
    assert.equal(a.server.handshakes, 1, 'the handshake went through');
    assert.equal(a.server.refused || 0, 0, 'no request went without the token');
    a.server.tokens.clear();
    at += 60000;
    a.parts.session.completed({ url: `${a.server.url}/api/v1/agent/state`, statusCode: 403 });
    await until(() => a.server.handshakes === 2, 'the probe and a new handshake');
    assert.equal(a.server.refused || 0, 0);
});

test('the windows keep the server token after agents start: one header listener, composed in main.js', async (t) => {
    const a = await app(t, { serverToken: SERVER_TOKEN });
    await a.agents.start(a.server.url);
    assert.equal(a.parts.session.before, undefined, 'the agent wiring registers no header listener of its own');
    const state = a.headers({ url: `${a.server.url}/api/v1/agent/state` });
    assert.deepEqual([state[TOKEN_HEADER], state[HEADER]], [SERVER_TOKEN, 'azown_1']);
    const data = a.headers({ url: `${a.server.url}/api/v1/datasets` });
    assert.deepEqual([data[TOKEN_HEADER], data[HEADER]], [SERVER_TOKEN, undefined]);
    assert.equal(a.headers({ url: 'https://example.org/x' })[TOKEN_HEADER], undefined, 'another origin gets neither');
    const main = fs.readFileSync(path.resolve(import.meta.dirname, ELECTRON, 'main.js'), 'utf8');
    assert.equal(main.match(/onBeforeSendHeaders\(/g).length, 1, 'main.js has the one listener');
    assert.match(main, /agents\.requestHeaders\(details, headers\)/);
    const wiring = fs.readFileSync(path.resolve(import.meta.dirname, ELECTRON, 'agents-main.js'), 'utf8');
    assert.doesNotMatch(wiring, /onBeforeSendHeaders\(/);
});

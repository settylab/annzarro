/**
 * The desktop app's part of the agent interface with Electron around it (M3-CONTRACT 10.2, 10.3); the rules are agents-logic.js.
 *
 *   - after the server answers: whether agents are on (`hello`), then the run file of the app's own state directory and amendment 4's
 *     handshake; the owner token stays in this process;
 *   - the token goes on the requests of the app's own windows: main.js's one `onBeforeSendHeaders` listener asks `requestHeaders`
 *     (Electron keeps one listener per session, and main's adds the server token; a page never holds either);
 *   - every request of this process to the server carries the server token (`serverHeaders`, from main.js);
 *   - the hidden window that draws, while the page wants one.
 *
 * With agents off nothing here does anything: no listener, no window, no timer.
 */
'use strict';

const fs = require('fs');
const path = require('path');
const logic = require('./agents-logic');
const contract = require('./contract');

/** One handshake at most per this long, ms (chosen: a page asks again every 2 s while it is locked). */
const HANDSHAKE_EVERY_MS = 5000;
const ASK_MS = 5000;

/**
 * @param {object} deps - BrowserWindow, session (the main window's), log, stateDir() and mainWindows() (how many are open);
 *   serverHeaders(url, headers): the headers with the server's token added (main.js, shell-logic.headersWithToken);
 *   now/setTimer/clearTimer for tests
 */
function createAgents({ BrowserWindow, session, log, stateDir, mainWindows, serverHeaders = (url, headers) => ({ ...headers }), now = Date.now, setTimer = setTimeout, clearTimer = clearTimeout }) {
    let origin = null;          // the server's, while agents are on
    let instance = null;
    let token = null;
    let shakenAt = null;
    let renewing = null;        // the start whose handshake is in flight: a stopped server's does not hold up the next one
    let started = 0;            // counts the starts and stops
    let listening = false;
    let wanted = false;
    let lane = null;
    let crashed = false;
    let madeAt = 0;
    let renewTimer = null;
    let laneTimer = null;

    /** The run file's record, when it is this server's and only this user can read it; else null. */
    function readRun() {
        const file = path.join(stateDir(), 'run', `agent-${instance}.json`);
        try {
            const stat = fs.lstatSync(file);
            const open = process.getuid && (stat.uid !== process.getuid() || (stat.mode & 0o077));
            if (!stat.isFile() || open) return null;
            return logic.parseRunFile(fs.readFileSync(file, 'utf8'), { instance, origin });
        } catch {
            return null;
        }
    }

    async function handshake() {
        if (!origin || renewing === started) return;
        if (shakenAt !== null && now() - shakenAt < HANDSHAKE_EVERY_MS) return;
        const at = started;
        renewing = at;
        shakenAt = now();
        try {
            const run = readRun();
            if (!run) throw new Error('there is no run file of this server that only you can read');
            const owner = await logic.ownerToken(run, serverHeaders(run.url, {}));
            if (started !== at) return;                 // the server was stopped meanwhile
            token = owner.token;
            clearTimer(renewTimer);
            const delay = logic.renewDelay(owner.expires, now());
            if (delay !== null) renewTimer = setTimer(() => { shakenAt = null; handshake(); }, delay);
        } catch (err) {
            log.warn(`Agents stay locked in the app: ${err.message}`);
        } finally {
            if (renewing === at) renewing = null;
        }
    }

    /** An agent route refused one of our requests: when the reason is the token, replace it. */
    async function probe() {
        if (!origin || renewing === started) return;
        try {
            const state = `${origin}${logic.API}${contract.routes.state.path}`;
            const reply = await fetch(state, { headers: logic.withOwner(serverHeaders(state, {}), true, token), signal: AbortSignal.timeout(ASK_MS) });
            const body = await reply.json().catch(() => ({}));
            if (body.error === 'locked') await handshake();
        } catch (err) {
            log.warn(`Could not ask AnnZarro about the agents: ${err.message}`);
        }
    }

    const isOwners = (details) => {
        const isAppNav = details.resourceType === 'mainFrame' && Boolean(lane) && details.webContentsId === lane.webContents.id
            && details.url === `${origin}${contract.documents.lane}`;
        return logic.wantsOwner({ url: details.url, frameOrigin: logic.requesterOrigin(details), isAppNav }, origin);
    };

    /**
     * A window's request headers (`headers`: what main.js made of details.requestHeaders, the server token included) with the owner
     * header as the rule says; unchanged while agents were never on. Never throws: a request whose listener callback is never
     * called hangs, and Electron throws on a property of a frame that is gone.
     */
    function requestHeaders(details, headers = details.requestHeaders) {
        if (!listening) return headers;
        let give = false;
        try {
            give = isOwners(details);
        } catch (err) {
            log.warn(`A request goes without the owner header: ${err.message}`);
        }
        return logic.withOwner(headers, give, token);
    }

    function listen() {
        if (listening) return;
        listening = true;
        session.webRequest.onCompleted((details) => {
            if (origin && details.statusCode === 403 && details.url.startsWith(`${origin}${logic.API}`)) probe();
        });
    }

    function destroyLane() {
        const window = lane;
        lane = null;
        if (window && !window.isDestroyed()) window.destroy();
    }

    function createLane() {
        const window = new BrowserWindow({
            show: false, skipTaskbar: true, width: 1280, height: 800,
            webPreferences: { nodeIntegration: false, contextIsolation: true, sandbox: true, backgroundThrottling: false },
        });
        lane = window;
        madeAt = now();
        const lost = (why) => {
            if (lane !== window) return;
            log.warn(`The drawing window stopped (${why}).`);
            crashed = true;
            destroyLane();
            reconcile();
        };
        window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
        window.webContents.on('will-navigate', (event) => event.preventDefault());
        window.webContents.on('render-process-gone', (event, details) => lost(details.reason));
        window.on('closed', () => { if (lane === window) lane = null; });
        window.loadURL(`${origin}${contract.documents.lane}`).catch((err) => lost(err.message));
    }

    /** Make, keep or destroy the hidden window, as laneAction says. */
    function reconcile() {
        clearTimer(laneTimer);
        const next = logic.laneAction({ wanted, mainWindows: mainWindows(), serverUp: Boolean(origin), exists: Boolean(lane), crashed, madeAt, now: now() });
        if (next.action === 'create') createLane();
        else if (next.action === 'destroy') destroyLane();
        else if (next.action === 'wait') laneTimer = setTimer(reconcile, next.ms);
    }

    /** Agents switched on that the server could not start: the menu item stays, and the page says why. */
    async function couldNotStart(url) {
        const ask = `${url}${logic.API}cannot-start`;
        const reply = await fetch(ask, { headers: serverHeaders(ask, {}), signal: AbortSignal.timeout(ASK_MS) });
        return reply.ok && (await reply.json()).cannot_start === true;
    }

    return {
        /** The server at `url` answers: resolves to whether it has agents on (started or not); then the token is there before the page is. */
        async start(url) {
            try {
                const hello = `${url}${logic.API}hello`;
                const reply = await fetch(hello, { headers: serverHeaders(hello, {}), signal: AbortSignal.timeout(ASK_MS) });
                const answer = reply.ok ? await reply.json() : null;
                if (!answer || !logic.HEX32.test(answer.instance)) return await couldNotStart(url);
                origin = url;
                instance = answer.instance;
            } catch (err) {
                log.warn(`Could not ask AnnZarro whether agents are on: ${err.message}`);
                return false;
            }
            started += 1;
            shakenAt = null;
            listen();
            await handshake();
            return true;
        },
        /** The server stops: forget the token and close the drawing window. */
        stop() {
            started += 1;
            origin = null;
            token = null;
            wanted = false;
            crashed = false;
            clearTimer(renewTimer);
            reconcile();
        },
        /** The page: an allowed agent that is not paused exists, or none does. */
        setWanted(value) {
            wanted = value === true;
            reconcile();
        },
        reconcile,
        requestHeaders,
    };
}

module.exports = { createAgents };

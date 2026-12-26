/**
 * The desktop app's part of the agent interface (M3-CONTRACT 10), without Electron, so that annzarro/tests/js/desktop-agents.test.mjs
 * can test it. agents-main.js does the I/O with Electron around it.
 *
 *   - mac, parseRunFile, ownerToken   amendment 4's handshake as `annzarro agent unlock` does it (held to the Python client by
 *                                     shared vectors: annzarro/tests/agent/bridge/handshake_vectors.json), then `POST owner`
 *   - wantsOwner, requesterOrigin, withOwner   which request gets the owner header
 *   - laneAction                      when the hidden drawing window exists
 *   - renewDelay                      when the owner token is replaced
 */
'use strict';

const crypto = require('crypto');
const http = require('http');

const contract = require('./contract');

const { handshake } = contract;
const HEADER = contract.headers.owner;
const API = `${contract.api}/`;
const DOCUMENTS = Object.values(contract.documents);
const HEX32 = new RegExp(contract.patterns.instance);
const HEX64 = new RegExp(contract.patterns.sha256);
/** The handshake's paths and MAC labels, as the server's contract names them. */
const HELLO_PATH = handshake.localHello;
const UNLOCK_PATH = handshake.localUnlock;
const OWNER_PATH = handshake.owner;
const FIELD_SEP = handshake.fieldSep;
const LABEL_SERVER = handshake.labelServer;
const LABEL_CLIENT = handshake.labelClient;
const PURPOSE_UNLOCK = handshake.purposeUnlock;
const NOT_THE_SERVER = 'This is not the AnnZarro that wrote the run file.';
/** One request of the handshake, ms (chosen: the server is on this computer). */
const REQUEST_MS = 5000;
/** The hidden window is made again after its renderer stopped at most this often, ms (M3-CONTRACT 10.3, chosen there). */
const REMAKE_MS = 10000; // contract-value-ok: how often the hidden window is remade (M3-CONTRACT 10.3), not the heartbeat
/** The longest wait a Node timer takes. */
const MAX_DELAY = 2 ** 31 - 1;

/** HMAC-SHA256 (lower-case hex) over the fields joined by one 0x00 byte (M2-CONTRACT 4a). */
function mac(secretHex, fields) {
    return crypto.createHmac('sha256', Buffer.from(secretHex, 'hex')).update(Buffer.from(fields.join(FIELD_SEP), 'utf8')).digest('hex');
}

/**
 * The run file's record when it is this server's: its instance, and exactly the address the app started it on (a loopback
 * literal, which is all the app ever dials); else null.
 */
function parseRunFile(text, { instance, origin }) {
    let record;
    try { record = JSON.parse(text); } catch { return null; }
    if (!record || record.instance !== instance || !HEX32.test(record.instance) || !HEX64.test(String(record.secret))) return null;
    return record.url === origin && /^http:\/\/127\.0\.0\.1:\d+$/.test(origin) ? record : null;
}

/**
 * One connection and no other: the server's proof holds for the connection it was given on, so the client's proof may go over that
 * one only. A second connection is refused rather than opened.
 */
function connection(url, extraHeaders = {}) {
    const agent = new http.Agent({ keepAlive: true, maxSockets: 1 });
    const open = agent.createConnection.bind(agent);
    let made = 0;
    agent.createConnection = (...args) => {
        if (made++) throw new Error('the connection ended');
        return open(...args);
    };
    let ended = false;
    return {
        get ended() { return ended; },
        post(path, body) {
            return new Promise((resolve, reject) => {
                const data = Buffer.from(JSON.stringify(body), 'utf8');
                const req = http.request(new URL(path, url), {
                    method: 'POST', agent, timeout: REQUEST_MS,
                    headers: { ...extraHeaders, 'Content-Type': 'application/json', 'Content-Length': data.length },
                }, (res) => {
                    let text = '';
                    res.setEncoding('utf8');
                    res.on('data', (d) => { text += d; });
                    res.on('end', () => {
                        if (String(res.headers.connection || '').toLowerCase() === 'close') ended = true;
                        let json = null;
                        try { json = JSON.parse(text); } catch { /* no JSON */ }
                        resolve({ status: res.statusCode, json: json && typeof json === 'object' ? json : {} });
                    });
                    res.on('error', reject);
                });
                req.on('socket', (socket) => socket.once('end', () => { ended = true; }));
                req.on('timeout', () => req.destroy(new Error('AnnZarro did not answer')));
                req.on('error', reject);
                req.end(data);
            });
        },
        close() { agent.destroy(); },
    };
}

/** Steps 1 and 2 on a new connection: resolves to {conn, nonce}, or rejects with nothing but the client's nonce sent. */
async function verified(run, extraHeaders) {
    const conn = connection(run.url, extraHeaders);
    try {
        const nonce = crypto.randomBytes(16).toString('hex');
        const { status, json } = await conn.post(HELLO_PATH, { nonce });
        const want = Buffer.from(mac(run.secret, [LABEL_SERVER, run.instance, nonce]));
        const got = Buffer.from(typeof json.proof === 'string' ? json.proof : '');
        if (status !== 200 || json.instance !== run.instance || !HEX32.test(String(json.nonce))
            || got.length !== want.length || !crypto.timingSafeEqual(got, want)) throw new Error(NOT_THE_SERVER);
        return { conn, nonce: json.nonce };
    } catch (err) {
        conn.close();
        throw err;
    }
}

/**
 * The owner token of the server `run` names: the two-way proof (`local/hello`, `local/unlock`), then the unlock key exchanged at
 * `POST owner`. Resolves to {token, expires?, idleS?}. A connection that ended after the proof is proved again, once.
 * `extraHeaders` go on every request (the app's server token, which its server wants on every route).
 */
async function ownerToken(run, extraHeaders = {}) {
    let session = await verified(run, extraHeaders);
    try {
        // the server may close the connection after its proof: a new one proves itself again
        await new Promise((resolve) => setImmediate(resolve));
        if (session.conn.ended) {
            session.conn.close();
            session = await verified(run, extraHeaders);
            if (session.conn.ended) throw new Error('AnnZarro ended the connection before the proof was answered.');
        }
        const { conn, nonce } = session;
        const unlock = await conn.post(UNLOCK_PATH, { nonce, proof: mac(run.secret, [LABEL_CLIENT, run.instance, nonce, PURPOSE_UNLOCK]) });
        if (unlock.status !== 200 || typeof unlock.json.key !== 'string') throw new Error(`AnnZarro gave no unlock key (${unlock.status}).`);
        const exchange = connection(run.url, extraHeaders);
        try {
            const { status, json } = await exchange.post(OWNER_PATH, { key: unlock.json.key });
            if (status !== 200 || typeof json.token !== 'string') throw new Error(`AnnZarro gave no owner token (${status}).`);
            return { token: json.token, expires: json.expires, idleS: json.idle_s };
        } finally {
            exchange.close();
        }
    } finally {
        session.conn.close();
    }
}

/**
 * Whether a request gets the app's owner header: the server's own origin, a path of the agent interface, and made by a frame of
 * that origin (or the app's own navigation of the hidden window).
 */
function wantsOwner({ url, frameOrigin, isAppNav = false }, origin) {
    if (!origin) return false;
    let target;
    try { target = new URL(url); } catch { return false; }
    if (target.origin !== origin) return false;
    const path = target.pathname;                                  // dot segments are resolved by the parser
    if (!(path.startsWith(API) || DOCUMENTS.includes(path)) || /%2e|%2f/i.test(path)) return false;
    return isAppNav || frameOrigin === origin;
}

/**
 * The origin of the frame that makes a request (Electron's webRequest details). A frame's navigation is made by its parent; a
 * main-frame navigation has no requesting frame; an outer frame of another origin decides.
 */
function requesterOrigin({ resourceType, frame }) {
    if (resourceType === 'mainFrame' || !frame) return null;
    const maker = resourceType === 'subFrame' ? frame.parent || frame : frame;
    const top = maker.top || maker;
    return top.origin === maker.origin || !top.origin ? maker.origin : top.origin;
}

/** The request headers with any owner header removed, and the app's added when `give` and there is a token. */
function withOwner(headers, give, token) {
    const out = Object.fromEntries(Object.entries(headers).filter(([name]) => name.toLowerCase() !== HEADER.toLowerCase()));
    if (give && token) out[HEADER] = token;
    return out;
}

/**
 * What to do about the hidden window: {action: 'create' | 'destroy' | 'keep'} or {action: 'wait', ms}. It exists while the page has
 * an allowed agent that is not paused (`wanted`), a main window is open (never unseen) and the server runs.
 */
function laneAction({ wanted, mainWindows, serverUp, exists, crashed = false, madeAt = 0, now }) {
    if (!(wanted && mainWindows > 0 && serverUp)) return { action: exists ? 'destroy' : 'keep' };
    if (exists) return { action: 'keep' };
    const wait = crashed ? REMAKE_MS - (now - madeAt) : 0;
    return wait > 0 ? { action: 'wait', ms: wait } : { action: 'create' };
}

/** Milliseconds until a token that ends at `expires` (ISO) is replaced: when a quarter of its time is left; null without an end. */
function renewDelay(expires, now) {
    const end = Date.parse(expires);
    if (!Number.isFinite(end)) return null;
    return Math.min(MAX_DELAY, Math.max(0, Math.round((end - now) * 0.75)));
}

module.exports = {
    HEADER, mac,
    // export-unused-ok: held to the contract by annzarro/tests/js/desktop-contract.test.mjs
    API, DOCUMENTS, HEX32, HEX64, HELLO_PATH, UNLOCK_PATH, OWNER_PATH, FIELD_SEP, LABEL_SERVER, LABEL_CLIENT, PURPOSE_UNLOCK,
    parseRunFile, ownerToken, wantsOwner, requesterOrigin, withOwner, laneAction, renewDelay,
};

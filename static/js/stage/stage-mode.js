/**
 * Stage mode: the first script of the stage document (`GET <root>/agent/stage`, server/agent/stage.py), run before anything else of the app.
 *
 * The stage frame is a hidden copy of the app inside the user's page, in which an agent's drawing is made (design 0.10.0, amendment 3).
 * This script does two things, and fails closed in both:
 *
 *  1. It refuses to run unless this window is a frame of the app on the same origin AND that page has an agent drawing claimed and made
 *     this very frame (`window.parent.annzarroAgentStage.accepts(window)`, agents/stage-host.js). Opened by itself, framed by another
 *     page, or framed by the app without a claim, the document replaces itself with a notice and stops loading.
 *  2. It switches persistence off, at the root: every way the app has to keep something is replaced before the app's first line runs.
 *       - `localStorage` and `sessionStorage` are in-memory stores of their own (so nothing is written to the user's stored sessions,
 *         recents, ticks or autosave, and the frame also does not read them: it starts clean);
 *       - `history.pushState` / `replaceState` do nothing (the address and the history are the page's);
 *       - the cookie cannot be set, `sendBeacon` sends nothing, `window.open` opens nothing;
 *       - a request that saves or deletes something on the server (sessions, panel sets, the write flag, refresh, cache reset,
 *         sign-out, admin, account, agent routes) is refused here and never leaves the frame;
 *       - a request to any other origin is refused too, a read included: the frame calls nobody (the integrations layer refuses first,
 *         and the document's Content-Security-Policy tells the browser the same).
 *     The ways to write were found by reading the code (no single module holds them), so the switch is at the platform, not at each
 *     module. The `__azStage` object of the window (defined, not assigned) lists what was refused.
 *
 * A classic script, not a module: it must be complete before the first module is fetched.
 */
(function stageMode() {
    'use strict';
    var state = { refused: '', blocked: [] };
    // defined, not assigned: nothing of the app can overwrite it, and it is a property of this one document only
    Object.defineProperty(window, '__azStage', { value: state, enumerable: false });

    function refuse(why) {
        state.refused = why;
        try { window.stop(); } catch { /* nothing to stop */ }
        document.documentElement.innerHTML = '<head><meta charset="utf-8"><title>AnnZarro</title></head>'
            + '<body><p>This document draws for the page that opened it. It cannot be used on its own.</p></body>';
        throw new Error('AnnZarro stage refused: ' + why);
    }

    // 1. who may run this document
    try {
        if (window.parent === window) refuse('not framed');
        var host = window.parent.annzarroAgentStage;                       // a cross-origin parent throws here
        if (window.origin !== window.parent.origin) refuse('other origin');
        if (!host || typeof host.accepts !== 'function' || host.accepts(window) !== true) refuse('no drawing claimed');
    } catch (error) {
        if (!state.refused) refuse('not the app');
        throw error;
    }

    // 2. nothing persists
    function memoryStorage() {
        var data = Object.create(null);
        var api = {
            getItem: function (key) { key = String(key); return key in data ? data[key] : null; },
            setItem: function (key, value) { data[String(key)] = String(value); },
            removeItem: function (key) { delete data[String(key)]; },
            clear: function () { Object.keys(data).forEach(function (key) { delete data[key]; }); },
            key: function (index) { var keys = Object.keys(data); return index >= 0 && index < keys.length ? keys[index] : null; }
        };
        return new Proxy(api, {
            get: function (target, prop) {
                if (prop === 'length') return Object.keys(data).length;
                if (typeof prop === 'string' && Object.prototype.hasOwnProperty.call(target, prop)) return target[prop];
                return typeof prop === 'string' && prop in data ? data[prop] : undefined;
            },
            set: function (target, prop, value) { if (typeof prop === 'string') data[prop] = String(value); return true; },
            has: function (target, prop) { return prop in target || (typeof prop === 'string' && prop in data); },
            deleteProperty: function (target, prop) { if (typeof prop === 'string') delete data[prop]; return true; },
            ownKeys: function () { return Object.keys(data); },
            getOwnPropertyDescriptor: function (target, prop) {
                return typeof prop === 'string' && prop in data ? { value: data[prop], writable: true, enumerable: true, configurable: true } : undefined;
            }
        });
    }
    var fixed = function (name, value) {
        Object.defineProperty(window, name, { configurable: false, enumerable: true, get: function () { return value; } });
        if (window[name] !== value) refuse('cannot replace ' + name);     // fail closed: a browser that will not let us is not drawn in
    };
    fixed('localStorage', memoryStorage());
    fixed('sessionStorage', memoryStorage());

    var none = function () { };
    Object.defineProperty(History.prototype, 'pushState', { configurable: false, writable: false, value: none });
    Object.defineProperty(History.prototype, 'replaceState', { configurable: false, writable: false, value: none });
    try {
        var cookie = Object.getOwnPropertyDescriptor(Document.prototype, 'cookie');
        Object.defineProperty(document, 'cookie', { configurable: false, get: function () { return cookie.get.call(document); }, set: none });
    } catch { refuse('cannot hold the cookie'); }
    Object.defineProperty(Navigator.prototype, 'sendBeacon', { configurable: false, writable: false, value: function () { return false; } });
    Object.defineProperty(window, 'open', { configurable: true, writable: true, value: function () { return null; } });

    // a request that is not a read never leaves the frame (defence in depth: the user's own click is the only caller). Everything but GET, HEAD and
    // OPTIONS is refused except the POSTs that only read; a route added later is refused until it is listed here and in the test that walks the URL map
    var READS = /\/api\/v1\/(data\/cell_groups|data\/gene_score|datasets\/lookup)\/?$/;
    function refusedUrl(input, init) {
        var method = String((init && init.method) || (input && input.method) || 'GET').toUpperCase();
        var url = typeof input === 'string' ? input : (input && input.url) || String(input);
        var target = new URL(url, document.baseURI);
        if (target.protocol !== 'data:' && target.protocol !== 'blob:' && target.origin !== window.origin) return method + ' ' + target.origin;
        if (method === 'GET' || method === 'HEAD' || method === 'OPTIONS') return '';
        var path = target.pathname;
        return READS.test(path) ? '' : method + ' ' + path;
    }
    var realFetch = window.fetch;
    Object.defineProperty(window, 'fetch', { configurable: true, writable: true, value: function (input, init) {
        var denied = refusedUrl(input, init);
        if (denied) {
            state.blocked.push(denied);
            return Promise.resolve(new Response('{"error":"stage_mode"}', { status: 403, headers: { 'Content-Type': 'application/json' } }));
        }
        return realFetch.apply(window, arguments);
    } });
    var realOpen = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function (method, url) {
        var denied = refusedUrl(url, { method: method });
        if (denied) { state.blocked.push(denied); throw Object.assign(new Error('Refused in stage mode'), { name: 'SecurityError' }); }
        return realOpen.apply(this, arguments);
    };
    Object.defineProperty(state, 'persistence', { value: 'off', enumerable: true });
})();

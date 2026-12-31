// Guard for static/js/utils/build-watch.js: a reply from another build of the server shows the update notice once;
// an equal or missing header, a failing callback or a failed load that finds the same build changes nothing.
//
// Run: `node --test annzarro/tests/js/build-watch.test.mjs`.
import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const MOD = pathToFileURL(path.resolve(__dirname, "../../../static/js/utils/build-watch.js")).href;
const { createBuildWatch, installBuildWatch, isOwnStaticUrl, checkBuild } = await import(MOD);

const OWN = "0.9.6-aaaaaaaaaa";
const reply = (build) => new Response("{}", { headers: build ? { "X-AnnZarro-Build": build } : {} });

function watch(fetchImpl = async () => reply(OWN)) {
    const seen = [];
    const w = createBuildWatch({ ownBuild: OWN, fetchImpl, checkUrl: "/api/v1/config", onMismatch: (b) => seen.push(b) });
    return { w, seen };
}

test("a different build fires the callback with the server's build", () => {
    const { w, seen } = watch();
    w.observe(reply("0.9.7-bbbbbbbbbb"));
    assert.deepEqual(seen, ["0.9.7-bbbbbbbbbb"]);
});

test("an equal build, and a reply with no header, do not fire", () => {
    const { w, seen } = watch();
    w.observe(reply(OWN));
    w.observe(reply(null));
    assert.deepEqual(seen, []);
    assert.equal(w.fired(), false);
});

test("a page that does not know its own build never fires", () => {
    const seen = [];
    const w = createBuildWatch({ ownBuild: "", fetchImpl: async () => reply("x"), checkUrl: "/c", onMismatch: (b) => seen.push(b) });
    w.observe(reply("0.9.7-bbbbbbbbbb"));
    assert.deepEqual(seen, []);
});

test("ten different replies fire it once", () => {
    const { w, seen } = watch();
    for (let i = 0; i < 10; i++) w.observe(reply("0.9.7-bbbbbbbbbb"));
    assert.equal(seen.length, 1);
});

test("a callback that throws never fails the request", () => {
    const w = createBuildWatch({
        ownBuild: OWN, fetchImpl: async () => reply(OWN), checkUrl: "/c",
        onMismatch: () => { throw new Error("boom"); },
    });
    const warn = console.warn;
    console.warn = () => {};
    try {
        assert.doesNotThrow(() => w.observe(reply("0.9.7-bbbbbbbbbb")));
    } finally {
        console.warn = warn;
    }
});

test("check performs one fetch, and fires when that reply names another build", async () => {
    const calls = [];
    const { w, seen } = watch(async (url) => { calls.push(url); return reply("0.9.7-bbbbbbbbbb"); });
    await w.check();
    assert.deepEqual(calls, ["/api/v1/config"]);
    assert.deepEqual(seen, ["0.9.7-bbbbbbbbbb"]);
    await w.check();
    assert.equal(calls.length, 1, "once fired, nothing more is read");
});

test("check with the same build, or a failing fetch, shows nothing", async () => {
    const same = watch(async () => reply(OWN));
    await same.w.check();
    assert.deepEqual(same.seen, []);
    const down = watch(async () => { throw new TypeError("Failed to fetch"); });
    await assert.doesNotReject(down.w.check());
    assert.deepEqual(down.seen, []);
});

test("an own static URL is one under this server's /static/, at its mount point", () => {
    const o = "https://lab.example.org";
    assert.equal(isOwnStaticUrl(`${o}/static/v-1/js/a.js`, o, ""), true);
    assert.equal(isOwnStaticUrl(`${o}/explore/static/v-1/js/a.js`, o, "/explore"), true);
    assert.equal(isOwnStaticUrl(`${o}/explore/static/v-1/js/a.js`, o, ""), false);
    assert.equal(isOwnStaticUrl("https://cdn.example.com/static/a.js", o, ""), false);
    assert.equal(isOwnStaticUrl("", o, ""), false);
});

// ---- the installed watcher, on a fake window ------------------------------------------------------------------

function fakeWindow(responder) {
    const listeners = {};
    const notices = [];
    const bar = { setAttribute() {}, append() {}, addEventListener() {} };
    const doc = {
        querySelector: (sel) => (sel === 'meta[name="annzarro-build"]' ? { getAttribute: () => OWN } : null),
        getElementById: () => null,
        createElement: () => ({ ...bar, set textContent(v) { this._t = v; } }),
        body: { prepend: (el) => notices.push(el) },
    };
    const win = {
        document: doc,
        location: { origin: "https://lab.example.org", reload() {} },
        history: { state: null, replaceState() {} },
        fetch: async (input) => responder(String(input)),
        addEventListener: (type, fn) => { listeners[type] = fn; },
        removeEventListener: () => {},
    };
    return { win, listeners, notices };
}

test("the wrapped fetch shows the notice on the first reply of another build, once", async () => {
    let build = OWN;
    const { win, notices } = fakeWindow(() => reply(build));
    const uninstall = installBuildWatch({ win });
    try {
        await win.fetch("/api/v1/data");
        assert.equal(notices.length, 0);
        build = "0.9.7-bbbbbbbbbb";
        await win.fetch("/api/v1/data");
        await win.fetch("/api/v1/data");
        assert.equal(notices.length, 1);
    } finally {
        uninstall();
    }
});

test("a reply with no header leaves the page alone", async () => {
    const { win, notices } = fakeWindow(() => reply(null));
    const uninstall = installBuildWatch({ win });
    try {
        await win.fetch("/api/v1/data");
        assert.equal(notices.length, 0);
    } finally {
        uninstall();
    }
});

test("a failed script load asks once, and shows the notice only if the build differs", async () => {
    let build = OWN;
    const urls = [];
    const { win, listeners, notices } = fakeWindow((url) => { urls.push(url); return reply(build); });
    const uninstall = installBuildWatch({ win });
    try {
        const failed = { target: { tagName: "SCRIPT", src: "https://lab.example.org/static/v-0.9.5-cccccccccc/js/late.js" } };
        listeners.error(failed);
        await new Promise((r) => setTimeout(r, 0));
        assert.deepEqual(urls, ["/api/v1/config"]);
        assert.equal(notices.length, 0, "the same build: a blocked file, not an update");
        build = "0.9.7-bbbbbbbbbb";
        listeners.error(failed);
        await new Promise((r) => setTimeout(r, 0));
        assert.equal(notices.length, 1);
        // an element that is not ours does not ask
        listeners.error({ target: { tagName: "SCRIPT", src: "https://cdn.example.com/static/x.js" } });
        listeners.error({ target: { tagName: "IMG", src: "https://lab.example.org/static/x.png" } });
        await new Promise((r) => setTimeout(r, 0));
        assert.equal(urls.length, 2);
    } finally {
        uninstall();
    }
});

test("a rejected dynamic import asks, any other rejection does not, and checkBuild asks for the worker", async () => {
    const urls = [];
    const { win, listeners } = fakeWindow((url) => { urls.push(url); return reply(OWN); });
    const uninstall = installBuildWatch({ win });
    try {
        listeners.unhandledrejection({ reason: new TypeError("Failed to fetch dynamically imported module: https://x/static/v-1/js/a.js") });
        listeners.unhandledrejection({ reason: new Error("something else") });
        await new Promise((r) => setTimeout(r, 0));
        assert.equal(urls.length, 1);
        checkBuild();
        await new Promise((r) => setTimeout(r, 0));
        assert.equal(urls.length, 2);
    } finally {
        uninstall();
    }
});

test("the agents' hidden stage frame installs no watch: the page that framed it has its own", async () => {
    const { win, notices } = fakeWindow(() => reply("0.9.7-bbbbbbbbbb"));
    const own = win.document.querySelector;
    win.document.querySelector = (sel) => (sel === 'meta[name="annzarro-stage"]' ? { getAttribute: () => "1" } : own(sel));
    const fetchBefore = win.fetch;
    const uninstall = installBuildWatch({ win });
    try {
        await win.fetch("/api/v1/data");
        assert.equal(notices.length, 0);
        assert.equal(win.fetch, fetchBefore, "the frame's fetch is not wrapped");
    } finally {
        uninstall();
    }
});

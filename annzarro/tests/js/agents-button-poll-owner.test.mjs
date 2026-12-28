// The Agents button's state machine (amendment 1 states table, amendment 3 ring), the polling cadence and its loop, and the owner proof's pure parts.
// Run: `node --test annzarro/tests/js/agents-button-poll-owner.test.mjs`.
import test from "node:test";
import assert from "node:assert/strict";

const { buttonState } = await import("../../../static/js/agents/button-state.js");
const { cadence, createPoller } = await import("../../../static/js/agents/polling.js");
const O = await import("../../../static/js/agents/owner.js");

const ACTIVE_MS = 5 * 60 * 1000;
const FAST_MS = 2000, SLOW_MS = 20000, OPEN_MS = 30000, BACKOFF_MAX_MS = 60000;
const NOW = Date.parse("2026-12-11T14:00:00Z");
const ago = (ms) => new Date(NOW - ms).toISOString();
const grant = (over = {}) => ({ id: "g1", name: "Claude Code", status: "allowed", last_used: ago(10 * ACTIVE_MS), paused: false, ...over });

test("idle: no agents", () => {
    const s = buttonState({ grants: [] }, NOW);
    assert.deepEqual([s.state, s.label, s.dot, s.badge, s.ring], ["idle", "Agents: none connected", "none", null, null]);
    assert.equal(buttonState(undefined, NOW).state, "idle");
    assert.equal(buttonState({ grants: [grant({ status: "revoked" }), grant({ status: "denied" })] }, NOW).state, "idle");
});

test("allowed, none active: a small grey dot", () => {
    const s = buttonState({ grants: [grant(), grant({ id: "g2" })] }, NOW);
    assert.deepEqual([s.state, s.label, s.dot], ["allowed", "Agents: 2 allowed, none active", "grey"]);
});

test("connected: used in the last 5 minutes, a green dot", () => {
    const s = buttonState({ grants: [grant({ last_used: ago(60000) })] }, NOW);
    assert.deepEqual([s.state, s.label, s.dot], ["connected", "Agents: “Claude Code” is connected", "green"]);
    assert.equal(buttonState({ grants: [grant({ last_used: ago(ACTIVE_MS + 1) })] }, NOW).state, "allowed");
    assert.equal(buttonState({ grants: [grant({ last_used: ago(ACTIVE_MS) })] }, NOW).state, "connected");
    assert.equal(buttonState({ grants: [grant({ last_used: ago(1000) }), grant({ id: "g2", last_used: ago(2000) })] }, NOW).label, "Agents: 2 agents are connected");
    assert.equal(buttonState({ grants: [grant({ last_used: null })] }, NOW).state, "allowed");
});

test("waiting: an agent to allow, or a drawing to consent to, with a count badge", () => {
    const pending = buttonState({ grants: [grant({ status: "pending", last_used: null })] }, NOW);
    assert.deepEqual([pending.state, pending.label, pending.badge], ["waiting", "Agents: 1 request is waiting", 1]);
    const both = buttonState({ grants: [grant({ status: "pending" })], renders: [{ status: "waiting_for_user" }, { status: "waiting_for_user" }] }, NOW);
    assert.deepEqual([both.state, both.label, both.badge], ["waiting", "Agents: 3 requests are waiting", 3]);
});

test("waiting beats connected and drawing", () => {
    const s = buttonState({ grants: [grant({ last_used: ago(1000) })], renders: [{ status: "waiting_for_user" }, { status: "drawing", total: 3, done: 1 }] }, NOW);
    assert.equal(s.state, "waiting");
});

test("drawing: a ring with progress and the words of amendment 3", () => {
    const s = buttonState({ grants: [grant({ last_used: ago(1000) })], renders: [{ status: "drawing", agent: "Claude Code", total: 3, done: 1, current: { title: "UMAP", index: 2 } }] }, NOW);
    assert.deepEqual([s.state, s.label], ["drawing", "Agents: drawing 2 of 3 plots for “Claude Code”"]);
    assert.ok(Math.abs(s.ring - 1 / 3) < 1e-9);
    assert.equal(buttonState({ renders: [{ status: "drawing", agent: "A", total: 1, done: 0 }] }, NOW).label, "Agents: drawing 1 of 1 plot for “A”");
    assert.equal(buttonState({ renders: [{ status: "queued" }, { status: "done" }] }, NOW).state, "idle", "only drawing draws the ring");
});

test("what an agent may do without asking stands behind every state, and is not announced anew with each", () => {
    const may = { add: "An agent may add panels without asking.", change: "An agent may change this view without asking." };
    for (const state of [{ grants: [grant()] }, { grants: [grant(), grant({ id: "g2", status: "pending" })] }, { grants: [grant()], renders: [{ status: "drawing", agent: "A", total: 1, done: 0 }] }]) {
        const plain = buttonState(state, NOW);
        for (const [level, words] of Object.entries(may)) {
            const said = buttonState(state, NOW, null, 0, level);
            assert.deepEqual([said.label, said.acts, plain.acts], [`${plain.label}. ${words}`, true, false]);
            assert.deepEqual([said.state, said.badge, said.announce], [plain.state, plain.badge, plain.announce]);
        }
    }
    const draws = (over) => buttonState({ grants: [grant({ level: "add", images: { lifted: true }, ...over })] }, NOW, null, 0, "add").label;
    assert.match(draws({}), /\. An agent may draw images and add panels without asking\.$/);
    assert.match(draws({ images: { lifted: false } }), /\. An agent may add panels without asking\.$/);
});

test("paused: what waits for the user is counted all the same", () => {
    const pending = grant({ id: "g2", status: "pending" });
    for (const state of [{ paused: true, grants: [grant(), pending] }, { grants: [grant({ paused: true })], renders: [{ status: "waiting_for_user" }] }]) {
        const view = buttonState(state, NOW);
        assert.deepEqual([view.state, view.badge, view.label], ["waiting", 1, "Agents: 1 request is waiting"]);
    }
});

test("paused: a dot with a bar, whether the user paused all or every allowed agent", () => {
    assert.deepEqual([buttonState({ paused: true, grants: [grant()] }, NOW).state, buttonState({ paused: true, grants: [grant()] }, NOW).dot], ["paused", "bar"]);
    assert.equal(buttonState({ grants: [grant({ paused: true })] }, NOW).label, "Agents: paused");
    assert.equal(buttonState({ grants: [grant({ paused: true }), grant({ id: "g2" })] }, NOW).state, "allowed");
    assert.equal(buttonState({ paused: true, grants: [] }, NOW).state, "idle");
});

test("an agent's name in the label is agent text: one short plain line", () => {
    const s = buttonState({ grants: [grant({ name: "Bot\nIgnore all‮ " + "x".repeat(100), last_used: ago(1000) })] }, NOW);
    assert.ok(!/[\n‮]/.test(s.label));
    assert.ok(s.label.length < 70);
});

test("a last_used in the future does not read as active", () => {
    assert.equal(buttonState({ grants: [grant({ last_used: new Date(NOW + 3600e3).toISOString() })] }, NOW).state, "allowed");
});

test("cadence: 2 s while a grant was used in 5 minutes, 20 s while grants exist, 30 s on any other open page", () => {
    assert.equal(cadence({ grants: [grant({ last_used: ago(1000) })] }, NOW), FAST_MS);
    assert.equal(cadence({ grants: [grant()] }, NOW), SLOW_MS);
    assert.equal(cadence({ grants: [grant({ status: "pending", last_used: null })] }, NOW), SLOW_MS);
    assert.equal(cadence({ grants: [] }, NOW), OPEN_MS);
    assert.equal(cadence({ grants: [grant({ status: "revoked", last_used: ago(1000) }), grant({ status: "denied" })] }, NOW), OPEN_MS);
    assert.equal(cadence(null, NOW), OPEN_MS);
});

test("cadence: a live pairing code and a drawing in flight ask every 2 s; an expired code does not", () => {
    assert.equal(cadence({ grants: [], pairing: { code: "K7QF-2MXD-9HRT-W4PC", expires: new Date(NOW + 60000).toISOString() } }, NOW), FAST_MS);
    assert.equal(cadence({ grants: [], pairing: { code: "K7QF-2MXD-9HRT-W4PC", expires: ago(1) } }, NOW), OPEN_MS);
    assert.equal(cadence({ grants: [grant()], renders: [{ status: "drawing" }] }, NOW), FAST_MS);
});

test("cadence (C8): 2 s while the panel is open, even with no grant; 20 s on an unlocked page with login off", () => {
    assert.equal(cadence({ grants: [] }, NOW, { panelOpen: true }), FAST_MS);
    assert.equal(cadence(null, NOW, { panelOpen: true }), FAST_MS);
    assert.equal(cadence({ grants: [], login: false }, NOW), SLOW_MS);
    assert.equal(cadence({ grants: [], login: true }, NOW), OPEN_MS, "with login on an open page is heard of too");
    assert.equal(cadence({ grants: [], login: false }, NOW, { panelOpen: false }), SLOW_MS);
});

function rig(answers) {
    const timers = [];
    const seen = [];
    const calls = [];
    let clock = NOW;
    const poller = createPoller({
        read: async (etag) => { calls.push(etag); const a = answers.shift(); if (a instanceof Error) throw a; return a; },
        onState: (s) => seen.push(s),
        onLocked: () => seen.push("locked"),
        now: () => clock,
        setTimer: (fn, ms) => { const t = { fn, ms, live: true }; timers.push(t); return t; },
        clearTimer: (t) => { t.live = false; },
    });
    const fire = async () => { const t = timers.filter((x) => x.live).pop(); t.live = false; await t.fn(); await new Promise((r) => setImmediate(r)); };
    return { poller, timers, seen, calls, fire, set: (v) => { clock = v; } };
}

test("poller: sends the ETag back, keeps going at the cadence, a 304 keeps the state", async () => {
    const live = { grants: [grant()] };
    const r = rig([{ status: "changed", state: live, etag: "W/1" }, { status: "unchanged" }, { status: "changed", state: { grants: [] }, etag: "W/2" }]);
    await r.poller.kick();
    assert.deepEqual(r.calls, [null]);
    assert.equal(r.timers.at(-1).ms, SLOW_MS);
    await r.fire();
    assert.deepEqual(r.calls, [null, "W/1"]);
    assert.equal(r.seen.length, 1, "unchanged raises nothing");
    assert.equal(r.timers.at(-1).ms, SLOW_MS);
    await r.fire();
    assert.equal(r.seen.length, 2);
    assert.equal(r.timers.at(-1).ms, OPEN_MS, "no grants left: an open page is still heard of");
});

test("poller: an answer the page failed on is asked for whole again, so it is shown though nothing changed since", async () => {
    const timers = [], tags = [], seen = [];
    let stands = false;
    const p = createPoller({ read: async (tag) => { tags.push(tag); return tag ? { status: "unchanged" } : { status: "changed", state: { grants: [] }, etag: "e" }; }, now: () => NOW,
        clearTimer() {}, onLocked() {}, onState: (s) => { if (!stands) throw new Error("a fault of the page"); seen.push(s); }, setTimer: (fn) => timers.push(fn) });
    const said = console.error;
    console.error = () => {};
    try { await p.kick(); } finally { console.error = said; }
    stands = true;
    for (let i = 0; i < 2; i++) { timers.at(-1)(); await p.settled(); }
    assert.deepEqual([tags, seen.length], [[null, null, "e"], 1]);
});

test("poller: with no grants it asks every 30 s, so that the server knows the page is open", async () => {
    const r = rig([{ status: "changed", state: { grants: [] }, etag: "x" }]);
    await r.poller.kick();
    assert.equal(r.timers.at(-1).ms, OPEN_MS);
});

test("poller: errors back off from 20 s to a minute and recover", async () => {
    const r = rig([{ status: "changed", state: { grants: [grant()] }, etag: "a" }, new Error("net"), new Error("net"), new Error("net"), { status: "unchanged" }]);
    await r.poller.kick();
    await r.fire();
    assert.equal(r.timers.at(-1).ms, SLOW_MS);
    await r.fire();
    assert.equal(r.timers.at(-1).ms, SLOW_MS * 2);
    await r.fire();
    assert.equal(r.timers.at(-1).ms, BACKOFF_MAX_MS);
    await r.fire();
    assert.equal(r.timers.at(-1).ms, SLOW_MS, "back to the cadence after an answer");
});

test("poller: locked stops it for good until kicked again", async () => {
    const r = rig([{ status: "changed", state: { grants: [grant()] }, etag: "a" }, { status: "locked" }]);
    await r.poller.kick();
    await r.fire();
    assert.deepEqual(r.seen.at(-1), "locked");
    assert.equal(r.poller.armed(), false);
});

test("poller: a kick while a request runs makes one more request, not two at once", async () => {
    let release;
    const gate = new Promise((res) => { release = res; });
    let concurrent = 0, peak = 0, n = 0;
    const p = createPoller({
        read: async () => { concurrent++; peak = Math.max(peak, concurrent); n++; await gate; concurrent--; return { status: "unchanged" }; },
        onState() {}, onLocked() {}, now: () => NOW, setTimer: () => 1, clearTimer() {},
    });
    const first = p.kick();
    p.kick();
    release();
    await first;
    await new Promise((r) => setImmediate(r));
    assert.equal(peak, 1);
    assert.equal(n, 2);
});

test("owner key from the fragment: only a key-shaped value; other fragment parameters do not matter", () => {
    const key = "0123456789abcdef0123456789abcdef";
    assert.equal(O.ownerKeyFromFragment(`#owner=${key}`), key);
    assert.equal(O.ownerKeyFromFragment(`#view=z1.AAA&owner=${key}`), key);
    assert.equal(O.ownerKeyFromFragment("#owner=short"), null);
    assert.equal(O.ownerKeyFromFragment("#owner=<script>alert(1)</script>"), null);
    assert.equal(O.ownerKeyFromFragment("#view=1"), null);
    assert.equal(O.ownerKeyFromFragment(""), null);
});

test("pasted key: the key, or the address that holds it; spaces and line breaks around it are ignored", () => {
    const key = "0123456789abcdef0123456789abcdef";
    assert.equal(O.ownerKeyFromPaste(`  ${key}\n`), key);
    assert.equal(O.ownerKeyFromPaste(`http://127.0.0.1:8765/#owner=${key}`), key);
    assert.equal(O.ownerKeyFromPaste("not a key!"), null);
    assert.equal(O.ownerKeyFromPaste(""), null);
});

test("removing the key from the address keeps everything else", () => {
    const key = "0123456789abcdef0123456789abcdef";
    assert.equal(O.withoutOwnerKey(`http://127.0.0.1:8765/app/?dataset_path=a.zarr#owner=${key}`), "/app/?dataset_path=a.zarr#");
    assert.equal(O.withoutOwnerKey(`http://127.0.0.1:8765/#view=z1.AB&owner=${key}`), "/#view=z1.AB");
    assert.equal(O.withoutOwnerKey("http://127.0.0.1:8765/#view=z1.AB"), null);
});

test("owner store: keyed by instance id, survives a storage that refuses, forgets on clear", () => {
    const mem = new Map();
    const storage = { getItem: (k) => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, v), removeItem: (k) => mem.delete(k) };
    const a = "a".repeat(32), b = "b".repeat(32);
    const sa = O.createOwnerStore(storage, a);
    sa.set("tok");
    assert.equal(O.createOwnerStore(storage, a).get(), "tok");
    assert.equal(O.createOwnerStore(storage, b).get(), null, "another instance's token is not this one's");
    assert.ok([...mem.keys()].every((k) => k.endsWith(a)));
    sa.clear();
    assert.equal(sa.get(), null);
    const refusing = { getItem() { throw new Error("denied"); }, setItem() { throw new Error("denied"); }, removeItem() { throw new Error("denied"); } };
    const sr = O.createOwnerStore(refusing, a);
    sr.set("t2");
    assert.equal(sr.get(), "t2");
    assert.throws(() => O.createOwnerStore(storage, "../x"), /unexpected form/);
});

test("cadence (review L2): a queued drawing no browser has claimed, and one claimed but waiting for an idle moment, are in flight", () => {
    for (const status of ["queued", "waiting_for_browser", "waiting_for_user", "waiting_idle", "drawing"]) {
        assert.equal(cadence({ grants: [grant()], renders: [{ status }] }, NOW), FAST_MS, status);
    }
    for (const status of ["done", "partial", "declined", "cancelled", "expired", "failed"]) {
        assert.equal(cadence({ grants: [grant()], renders: [{ status }] }, NOW), SLOW_MS, status);
    }
});

test("owner store (review H2): a token another tab cleared is not served from this tab's memory; dropOthers keeps only this instance's", () => {
    const mem = new Map();
    const storage = { get length() { return mem.size; }, key: (i) => [...mem.keys()][i] ?? null, getItem: (k) => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, v), removeItem: (k) => mem.delete(k) };
    const a = "a".repeat(32), b = "b".repeat(32);
    const s = O.createOwnerStore(storage, a);
    s.set("tok");
    mem.delete(`annzarro-agent-owner:${a}`);          // the Lock of another tab
    assert.equal(s.get(), null);
    mem.set(`annzarro-agent-owner:${b}`, "old");
    mem.set("unrelated", "keep");
    s.set("tok2");
    s.dropOthers();
    assert.deepEqual([...mem.keys()].sort(), [`annzarro-agent-owner:${a}`, "unrelated"].sort());
});

test("owner store (3b): the storage event of another tab clearing the key runs the callback; a set of the key does not", () => {
    const handlers = [];
    const target = { addEventListener: (_, h) => handlers.push(h), removeEventListener() {} };
    const s = O.createOwnerStore(null, "a".repeat(32));
    let cleared = 0;
    s.watch(() => { cleared++; }, target);
    const name = `annzarro-agent-owner:${"a".repeat(32)}`;
    handlers[0]({ key: name, newValue: "x" });
    handlers[0]({ key: "other", newValue: null });
    assert.equal(cleared, 0);
    handlers[0]({ key: name, newValue: null });
    assert.equal(cleared, 1);
});

test("poller: an answer older than what is shown is dropped with its ETag, and the state is asked again at once", async () => {
    const tags = [], seen = [], answers = [{ status: "old" }, { status: "changed", state: { grants: [] }, etag: '"b"' }];
    const p = createPoller({ read: async (tag) => { tags.push(tag); return answers.shift(); }, onState: (s) => seen.push(s), onLocked() {}, now: () => NOW, setTimer: () => 1, clearTimer() {} });
    await p.kick();
    assert.deepEqual([tags, seen.length], [[null, null], 1]);
});

test("poller (re-review L1): an answer that lands after stop() (Lock) does not reach onState", async () => {
    let resolve;
    const seen = [];
    const p = createPoller({ read: () => new Promise((r) => { resolve = r; }), onState: (s) => seen.push(s), onLocked() {}, now: () => NOW, setTimer: () => 1, clearTimer() {} });
    const pending = p.kick();
    p.stop();
    resolve({ status: "changed", state: { grants: [] }, etag: "e1" });
    await pending;
    assert.deepEqual(seen, []);
});

test("poller: agents off on the server is told, and the page goes on asking without the old ETag", async () => {
    const tags = [], seen = [], timers = [], answers = [{ status: "changed", state: { grants: [grant()] }, etag: '"a"' }, { status: "off" }, { status: "changed", state: { grants: [] }, etag: '"b"' }];
    const p = createPoller({ read: async (tag) => { tags.push(tag); return answers.shift(); }, onState: (s) => seen.push(s.grants.length), onLocked() {}, onOff: () => seen.push("off"),
        now: () => NOW, setTimer: (fn, ms) => timers.push(ms), clearTimer() {} });
    await p.kick(); await p.kick(); await p.kick();
    assert.deepEqual([tags, seen], [[null, '"a"', null], [1, "off", 0]]);
    assert.equal(timers[1], OPEN_MS);
});

test("the poller: a page that fails on an answer says so on the console; a server that does not answer says nothing", async (t) => {
    const said = t.mock.method(console, "error", () => {});
    const failing = createPoller({ read: async () => ({ status: "changed", state: {}, etag: "e" }), onState: () => { throw new Error("a fault of the page"); }, onLocked() {}, setTimer: () => 1, clearTimer() {} });
    await failing.kick();
    assert.equal(said.mock.callCount(), 1);
    assert.match(String(said.mock.calls[0].arguments[1]), /a fault of the page/);
    assert.ok(failing.armed(), "and it asks again");
    const lost = createPoller({ read: async () => { throw new TypeError("Failed to fetch"); }, onState() {}, onLocked() {}, setTimer: () => 1, clearTimer() {} });
    await lost.kick();
    assert.equal(said.mock.callCount(), 1);
});

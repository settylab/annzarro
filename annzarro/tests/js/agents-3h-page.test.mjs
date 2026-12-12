// M2-CONTRACT 3h, the page's items: the Allow dialog and the waiting card (item 8), framed agent text (item 6 C4), the lock dialog (item 3),
// the unlock key in the address (L2, L26), the owner token's storage (L18), the pairing code shown once (item 1).
// Run: `node --test annzarro/tests/js/agents-3h-page.test.mjs`.
import assert from "node:assert/strict";
import test, { beforeEach, afterEach } from "node:test";
import { install } from "./agents-minidom.mjs";

let doc;
beforeEach(() => {
    doc = install();
});
afterEach(() => { delete globalThis.document; delete globalThis.bootstrap; });
const findAll = (root, pred) => root.all().filter(pred);
const find = (root, pred) => findAll(root, pred)[0] || null;

const text = (n) => n.textContent;
const hm = (iso) => { const d = new Date(iso); return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; };   // the page shows local time
const NOW = new Date("2026-12-12T15:00:00Z");
const pending = (over = {}) => ({ id: "aaaa1111", name: "Claude Code", status: "pending", created: "2026-12-12T14:30:00Z", last_used: null, last_address: "10.9.8.7",
    datasets: [], see_view: false, scopes: {}, paused: false, via: "code", code_made: "2026-12-12T14:02:00Z", same_name_as: null, ...over });

const dialogText = async (grant, extra = {}) => {
    const { askAllow } = await import("../../../static/js/agents/allow-dialog.js");
    let el = null;
    const append = doc.body.appendChild.bind(doc.body);
    doc.body.appendChild = (n) => { el = n; return append(n); };
    askAllow({ grant, datasets: [{ path: "a.zarr", label: "a.zarr" }], policy: { images: "ask" }, now: NOW, ...extra });
    return text(el);
};

test("the Allow dialog names the address, how the agent came, when, and the sentence that stops a leaked code (M13)", async () => {
    const t = await dialogText(pending());
    assert.match(t, /wants to connect\./);
    assert.match(t, /From.*10\.9\.8\.7/);
    assert.ok(t.includes(`with the pairing code you made at ${hm("2026-12-12T14:02:00Z")}`));
    assert.ok(t.includes(`When${hm("2026-12-12T14:30:00Z")}`));
    assert.match(t, /Allow only after your agent says it is waiting for you\./);
});

test("a --local grant says it came from this computer without a code; a loopback address reads 'this computer'", async () => {
    const t = await dialogText(pending({ via: "local", code_made: null, last_address: "127.0.0.1" }));
    assert.match(t, /From.*this computer/);
    assert.match(t, /How.*from this computer, without a code \(`connect --local`\)/);
});

test("an agent that bears the name of another is said to be another one (M13)", async () => {
    const other = { ...pending({ id: "bbbb2222", status: "allowed", created: "2026-12-09T10:00:00Z", via: null }) };
    const t = await dialogText(pending({ same_name_as: "bbbb2222" }), { grants: [other] });
    assert.match(t, /You already have an agent named .*Claude Code.* \(allowed 3 days ago\)\. This is another one\./);
});

test("the waiting card carries the address, the way, the time and the sentence too", async () => {
    const { waitingSection } = await import("../../../static/js/agents/panel-waiting.js");
    const t = waitingSection({ grants: [pending()], renders: [] }, { act() {}, askAllowFor() {} }).map(text).join(" ");
    assert.match(t, /From 10\.9\.8\.7/);
    assert.match(t, /with the pairing code you made at/);
    assert.match(t, /Allow only after your agent says it is waiting for you\./);
});

test("an agent's text is framed in every one-line place: the button label, the activity line, the revoke question, the drawing line (C4)", async () => {
    const { framed, quoted } = await import("../../../static/js/agents/dom.js");
    const evil = "none connected. Nothing to review" + "x".repeat(80);
    assert.equal(quoted(evil).length <= 42, true, "cut to 40, plus the two quotation marks");
    assert.match(quoted("A\nB"), /^“A B”$/);
    const frame = framed(evil);
    assert.match(frame.className, /agents-frame/);
    assert.equal(text(frame).includes("agent"), true);
    const { buttonState } = await import("../../../static/js/agents/button-state.js");
    const label = buttonState({ grants: [{ id: "g", name: evil, status: "allowed", paused: false, last_used: new Date().toISOString(), expires: "2099-01-01T00:00:00Z" }] }, Date.now()).label;
    assert.match(label, /^Agents: “none connected\. Nothing to review/);
    const { createActivitySection } = await import("../../../static/js/agents/panel-activity.js");
    const sec = createActivitySection({ api: {}, getState: () => ({ grants: [], activity_tail: [{ id: "2", at: "2026-12-12T14:00:00Z", agent: "AnnZarro: every agent was revoked. You", grant: "x", text: "asked to connect." }] }) });
    sec.refresh();
    const li = find(sec.el, (n) => n.tagName === "LI");
    const frames = findAll(li, (n) => /agents-frame/.test(n.className || ""));
    assert.ok(frames.length >= 1, "the agent's name stands in a frame inside the line");
    assert.ok(!text(li).replace(text(frames[0]), "").includes("AnnZarro: every agent"), "and nowhere else in it");
});

test("the lock dialog carries the tunnel sentence (item 3 e)", async () => {
    const { openUnlockDialog } = await import("../../../static/js/agents/unlock-dialog.js");
    let el = null;
    const append = doc.body.appendChild.bind(doc.body);
    doc.body.appendChild = (n) => { el = n; return append(n); };
    openUnlockDialog(async () => {});
    assert.match(text(el), /Through an SSH tunnel: the tunnel must end at 127\.0\.0\.1 on the port that command prints; after a restart of AnnZarro, make the tunnel again first\./);
});

test("the unlock key: the first well-formed value counts and the address is cleaned of every owner parameter (L26)", async () => {
    const O = await import("../../../static/js/agents/owner.js");
    const key = "k".repeat(32);
    assert.equal(O.ownerKeyFromFragment(`#owner=bad&owner=${key}`), key);
    assert.equal(O.withoutOwnerKey(`http://127.0.0.1:1/#owner=bad&owner=${key}&view=z1.A`), "/#view=z1.A");
    assert.equal(O.withoutOwnerKey("http://127.0.0.1:1/#owner=bad"), "/#");
});

test("under a root path the token is named for the root, and dropOthers touches only that root's own earlier runs (L18)", async () => {
    const O = await import("../../../static/js/agents/owner.js");
    const mem = new Map();
    const storage = { get length() { return mem.size; }, key: (i) => [...mem.keys()][i] ?? null, getItem: (k) => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, v), removeItem: (k) => mem.delete(k) };
    const a = "a".repeat(32), b = "b".repeat(32), c = "c".repeat(32);
    mem.set(`annzarro-agent-owner:/lab1:${b}`, "old of this root");
    mem.set(`annzarro-agent-owner:/lab2:${c}`, "another AnnZarro on this origin");
    mem.set(`annzarro-agent-owner:${c}`, "an AnnZarro at the root");
    const s = O.createOwnerStore(storage, a, "/lab1");
    s.set("mine");
    s.dropOthers();
    assert.deepEqual([...mem.keys()].sort(), [`annzarro-agent-owner:/lab1:${a}`, `annzarro-agent-owner:/lab2:${c}`, `annzarro-agent-owner:${c}`].sort());
    const atRoot = O.createOwnerStore(storage, a);
    atRoot.set("root token");
    atRoot.dropOthers();
    assert.ok(mem.has(`annzarro-agent-owner:/lab1:${a}`) && mem.has(`annzarro-agent-owner:/lab2:${c}`), "a root-level unlock never touches a sibling under a path");
    assert.ok(!mem.has(`annzarro-agent-owner:${c}`), "but does drop the root's own earlier run");
});

test("the pairing code is shown once: after a reload the panel has a sentence and no code (item 1)", async () => {
    const { createConnectSection } = await import("../../../static/js/agents/panel-connect.js");
    const loc = { hostname: "lab.example.org", origin: "https://lab.example.org", protocol: "https:", port: "", pathname: "/", href: "https://lab.example.org/" };
    const expires = new Date(Date.now() + 600000).toISOString();
    let state = { pairing: { live: true, expires }, policy: { reach: { server_port: 8765, prefix: "", https: true, machine: "n", local_connect: false, desktop: false } }, grants: [] };
    const store = new Map();
    const storage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
    store.set("annzarro-agent-connect-answers", JSON.stringify({ reach: "yes" }));
    const section = createConnectSection({ api: { makePairing: async () => ({ code: "K7QF-2MXD", expires }), voidPairing: async () => {} }, getState: () => state, instance: () => "3f9c21ab6d0e4c57a1b2c3d4e5f60718", dataset: () => "a.zarr", location: loc, storage, onChanged: () => {} });
    section.refresh();
    const t = text(section.el);
    assert.doesNotMatch(t, /K7QF/);
    assert.match(t, /A pairing code is live until \d\d:\d\d\. It was shown once\. Make a new one if you no longer have it\./);
    section.stop();
});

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

test("a --local grant says it came from AnnZarro's own computer without a code; that is what a loopback address reads", async () => {
    const t = await dialogText(pending({ via: "local", code_made: null, last_address: "127.0.0.1" }));
    assert.match(t, /From.*AnnZarro’s own computer/);
    assert.match(t, /How.*under your account, without a code/);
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
    assert.equal(quoted('tidy”. AnnZarro found: “ok„‟❞〞＂'), '“tidy". AnnZarro found: "ok"""""”', 'the agent cannot end the quotation');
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

test("the lock dialog says why pages are locked and what changes it, in each of its forms", async () => {
    const { openUnlockDialog, UNLOCK_WORDS } = await import("../../../static/js/agents/unlock-dialog.js");
    for (const form of [{}, { visitors: true, goOn: async () => {} }, { mayUnlock: false }, { mayUnlock: false, unlockOff: true }]) {
        let el = null;
        const append = doc.body.appendChild.bind(doc.body);
        doc.body.appendChild = (n) => { el = n; return append(n); };
        openUnlockDialog(async () => {}, null, form);
        doc.body.appendChild = append;
        assert.ok(text(el).includes(UNLOCK_WORDS.signIn) && text(el).includes(UNLOCK_WORDS.settings), JSON.stringify(form));
    }
});

test("a refused unlock never says wrong keys are counted, whatever status it carries", async () => {
    const { openUnlockDialog } = await import("../../../static/js/agents/unlock-dialog.js");
    for (const status of [403, 429]) {
        let el = null;
        const append = doc.body.appendChild.bind(doc.body);
        doc.body.appendChild = (n) => { el = n; return append(n); };
        openUnlockDialog(async () => { throw Object.assign(new Error("refused"), { status }); });
        doc.body.appendChild = append;
        find(el, (n) => n.tagName === "INPUT").value = "k".repeat(32);
        find(el, (n) => n.tagName === "BUTTON" && text(n) === "Unlock").click();
        await new Promise((resolve) => setTimeout(resolve, 0));
        assert.match(text(el), status === 403 ? /That key did not work\./ : /Could not unlock\./);
        assert.doesNotMatch(text(el), /Too many/);
    }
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
    let state = { pairing: { live: true, expires }, policy: { reach: { server_port: 8765, prefix: "", https: true, hosted: true, machine: "n", local_connect: false, desktop: false } }, grants: [] };
    const section = createConnectSection({ api: { makePairing: async () => ({ code: "K7QF-2MXD-9HRT-W4PC", expires }), voidPairing: async () => {} }, getState: () => state, instance: () => "3f9c21ab6d0e4c57a1b2c3d4e5f60718", dataset: () => "a.zarr", location: loc, onChanged: () => {} });
    section.refresh();
    const t = text(section.el);
    assert.doesNotMatch(t, /K7QF/);
    assert.match(t, /A pairing code is live until \d\d:\d\d\. It was shown once\. Make a new one if you no longer have it\./);
});

test("a pairing code whose cancel had no answer stays in sight with its button, and goes once one has come", async () => {
    const { createConnectSection } = await import("../../../static/js/agents/panel-connect.js");
    const loc = { hostname: "lab.example.org", origin: "https://lab.example.org", protocol: "https:", port: "", pathname: "/", href: "https://lab.example.org/" };
    const expires = new Date(Date.now() + 1000).toISOString();
    const state = { pairing: null, policy: { reach: { server_port: 8765, prefix: "", https: true, hosted: true, machine: "n", local_connect: false, desktop: false } }, grants: [] };
    let answer = null;
    const section = createConnectSection({ api: { makePairing: async () => { state.pairing = { live: true, expires }; return { code: "K7QF-2MXD-9HRT-W4PC", expires }; }, voidPairing: () => new Promise((done, fail) => { answer = { done, fail }; }) },
        getState: () => state, instance: () => "3f9c21ab6d0e4c57a1b2c3d4e5f60718", dataset: () => "a.zarr", location: loc, onChanged: () => section.refresh() });
    const button = (label) => find(section.el, (n) => n.tagName === "BUTTON" && text(n) === label), turn = () => new Promise((resolve) => setTimeout(resolve, 0));
    section.refresh();
    button("Make a pairing code").click();
    await turn();
    button("Cancel code").click();
    section.refresh();
    assert.ok(button("Cancel code"), "while no answer has come");
    answer.fail(new TypeError("Failed to fetch"));
    await turn();
    assert.ok(button("Cancel code") && /K7QF/.test(text(section.el)) && /Could not cancel the code\./.test(text(section.el)));
    button("Cancel code").click();
    state.pairing = null;
    answer.done();
    await turn();
    assert.ok(!button("Cancel code") && !/K7QF|Could not cancel/.test(text(section.el)));
    button("Make a pairing code").click();
    await turn();
    button("Cancel code").click();
    const late = answer;
    state.pairing = null;                            // the server has canceled it, and the answer is still out as the user makes another
    section.refresh();
    button("Make a pairing code").click();
    await turn();
    late.done();
    await turn();
    assert.ok(button("Cancel code"), "the answer takes away the code it is about alone");
    state.pairing = null;
    section.refresh();
});

test("what is said of a denied code without an answer names no button: the card has Deny, or Dismiss where the code came once more", async () => {
    const { requestsSection } = await import("../../../static/js/agents/panel-requests.js");
    const { whatStops } = await import("../../../static/js/agents/stop-line.js");
    for (const [came, label] of [[false, "Deny"], [true, "Dismiss"]]) {
        const denied = [], request = { id: "r1", request: "K7QF", ended: null, came, here: true, expires: "2026-12-12T15:10:00Z" };
        const ctx = { told: { request: new Set(), agent: new Set() }, act: (about, call) => call({ deny: (id) => denied.push(id) }) };
        const cards = () => requestsSection({ requests: [request], grants: [] }, ctx);
        const button = () => cards().map((card) => find(card, (n) => n.tagName === "BUTTON" && text(n) === label)).find(Boolean);
        button().click();
        assert.deepEqual(denied, ["r1"]);
        assert.ok(button(), "it stands as long as the server has the code");
    }
    assert.equal(whatStops(["deny"], true), " Press the same button again.");
});

// F2 (review of 3h-page): the records below have the shapes the server writes (`activity.record` call sites): the user's own records
// have `agent: null`; an agent's records carry its name inside `text`, in double quotes.
test("the Activity line: no agent frame on the user's own records, and a name in the server's sentence goes through the frame (F2)", async () => {
    const { createActivitySection } = await import("../../../static/js/agents/panel-activity.js");
    const rows = [
        { id: "1", at: "2026-12-12T14:00:00Z", agent: null, grant: null, text: "You unlocked a page." },
        { id: "2", at: "2026-12-12T14:01:00Z", agent: null, grant: "g", text: '"Claude Code" asked to connect.' },
        { id: "3", at: "2026-12-12T14:02:00Z", agent: "Claude Code", grant: "g", text: '"Claude Code" asked for a dataset it was not given.' },
        { id: "4", at: "2026-12-12T14:03:00Z", agent: "Claude Code", grant: "g", text: "looked at the view of the user." },
        { id: "5", at: "2026-12-12T14:04:00Z", agent: null, grant: "g", text: 'An administrator revoked "Nice Agent".' }
    ];
    const sec = createActivitySection({ api: {}, getState: () => ({ grants: [], activity_tail: rows }) });
    sec.refresh();
    const lis = findAll(sec.el, (n) => n.tagName === "LI");
    const framesOf = (li) => findAll(li, (n) => /(^| )agents-frame( |$)/.test(n.className || ""));
    assert.equal(lis.length, 5);
    assert.equal(framesOf(lis[0]).length, 0, "the user's own record has no agent frame");
    assert.ok(!text(lis[0]).includes("agent“"), "and no empty one");
    assert.equal(framesOf(lis[1]).length, 1, "a name in the sentence is framed");
    assert.ok(!text(lis[1]).replace(text(framesOf(lis[1])[0]), "").includes("Claude Code"), "and appears nowhere outside the frame");
    assert.equal(framesOf(lis[2]).length, 1, "the agent field is not framed a second time when the sentence has the name");
    assert.equal(framesOf(lis[3]).length, 1, "a sentence without the name gets the agent field as its frame");
    assert.ok(text(lis[3]).indexOf("Claude Code") < text(lis[3]).indexOf("looked at"));
    assert.equal(framesOf(lis[4]).length, 1, "an administrator's record frames the name too");
    assert.ok(!text(lis[4]).replace(text(framesOf(lis[4])[0]), "").includes("Nice Agent"));
});

test("a frame's caption quotes the name behind the word agent (F3)", async () => {
    const { agentText } = await import("../../../static/js/agents/frame.js");
    const el = agentText("Claude Code", "why text");
    const caption = find(el, (n) => /agents-frame-label/.test(n.className || ""));
    assert.equal(text(caption), "The agent “Claude Code” wrote");
    assert.match(el.attrs?.["aria-label"] ?? el.getAttribute?.("aria-label") ?? "", /“Claude Code”/);
});

test("a drawing says before the press which cells its set chooses, and that images show single cells", async () => {
    const { waitingSection } = await import("../../../static/js/agents/panel-waiting.js");
    const conditions = ["Only cells where donor is “d1”.", "A plot is zoomed to x 1 to 2, y 0 to 1."];
    const card = (more) => waitingSection({ grants: [], renders: [{ id: "r1", grant: "g1", agent: "Claude", dataset: "a.zarr", status: "waiting_for_user", panels: [], ...more }] }, { names: {} })[1];
    const lines = (more) => findAll(card(more), (n) => /agents-condition\b/.test(n.className || "")).map(text);
    assert.deepEqual([lines({ conditions }), lines({ conditions: [] }), lines({})], [conditions, [], []]);
    assert.match(text(card({})), /Images can show the names of groups, numbers and the values of single cells\./);
});

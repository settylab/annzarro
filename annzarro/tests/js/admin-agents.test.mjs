// The administrator's list of agents on the Users page (M2-CONTRACT 3b): no column where agents are off, the count of live agents,
// a panel with Revoke only, asked once; an agent's name is text.
// Run: `node --test annzarro/tests/js/admin-agents.test.mjs`.
import assert from "node:assert/strict";
import test, { beforeEach, afterEach } from "node:test";
import { find, findAll, installFakeDocument, uninstallFakeDocument } from "./fake-dom.mjs";
import { AdminError } from "../../../static/js/admin/admin-api.js";
import users from "../../../static/js/admin/users.js";
import { noPress } from "../../../static/js/admin/agents.js";

let doc;
beforeEach(() => { doc = installFakeDocument(); });
// the admin page says whether the server has agents with a <meta> (templates/admin.html)
const agentsOn = () => { const plain = doc.querySelector; doc.querySelector = (s) => (String(s).includes("annzarro-agents") ? {} : plain(s)); };
afterEach(() => { uninstallFakeDocument(); });

const row = (id, user, extra = {}) => ({ id, user, name: "Claude Code", status: "allowed", created: "2026-12-11T14:00:00Z", last_used: null, last_address: null, datasets: ["a.zarr"], paused: false, ...extra });

function api(agents, calls = []) {
  return {
    users: { list: async () => [{ username: "alice", is_admin: true, panel_sets: 0, locked: [] }, { username: "bob", is_admin: false, panel_sets: 0, locked: [] }] },
    access: { overview: async () => { throw new AdminError("no", { status: 500 }); } },
    agents: {
      list: async () => { if (agents instanceof Error) throw agents; return { agents }; },
      revoke: async (id) => { calls.push(["revoke", id]); },
    },
  };
}

const rowsOf = (el) => findAll(el, (n) => n.tagName === "TR");
const byId = (el, id) => find(el, (n) => n.getAttribute && n.getAttribute("id") === id);

test("where the page does not say the server has agents nothing is asked, so there is no column, no empty state and no 404 in the console", async () => {
  const el = doc.createElement("main");
  let asked = 0;
  const off = api([]);
  off.agents.list = async () => { asked++; return { agents: [] }; };
  await users.mount(el, off, { me: { username: "alice" } });
  assert.equal(asked, 0);
  assert.doesNotMatch(el.textContent, /Agents/);
  assert.match(el.textContent, /bob/);
});

test("a server that says it has agents but answers 404 still shows nothing", async () => {
  agentsOn();
  const el = doc.createElement("main");
  await users.mount(el, api(new AdminError("nf", { status: 404 })), { me: { username: "alice" } });
  assert.doesNotMatch(el.textContent, /Agents/);
});

test("the column counts a user's pending and allowed agents, and says none for zero", async () => {
  agentsOn();
  const el = doc.createElement("main");
  await users.mount(el, api([row("g1", "bob"), row("g2", "bob", { status: "pending" }), row("g3", "bob", { status: "revoked" })]), { me: { username: "alice" } });
  assert.match(el.textContent, /Agents/);
  const bob = rowsOf(el).find((r) => r.textContent.startsWith("bob"));
  const alice = rowsOf(el).find((r) => r.textContent.startsWith("alice"));
  assert.equal(find(bob, (n) => n.getAttribute && n.getAttribute("data-action") === "agents").textContent, "2");
  assert.match(alice.textContent, /none/);
});

test("the panel lists the grants with Revoke on live ones only, a name of markup as text, and no other control", async () => {
  agentsOn();
  const el = doc.createElement("main");
  const calls = [];
  const evil = "<img src=x onerror=alert(1)>";
  await users.mount(el, api([row("g1", "bob", { name: evil, paused: true }), row("g2", "bob", { status: "pending" }), row("g3", "bob", { status: "revoked" })], calls), { me: { username: "alice" } });
  const bob = rowsOf(el).find((r) => r.textContent.startsWith("bob"));
  await find(bob, (n) => n.getAttribute && n.getAttribute("data-action") === "agents").dispatch("click");
  const panel = byId(el, "user-agents");
  assert.match(panel.textContent, /Agents of bob/);
  assert.ok(panel.textContent.includes(evil), "shown as text");
  assert.equal(findAll(panel, (n) => n.tagName === "IMG").length, 0);
  assert.match(panel.textContent, /paused/);
  const buttons = findAll(panel, (n) => n.tagName === "BUTTON").map((b) => b.textContent);
  assert.deepEqual(buttons.sort(), ["Close", "Revoke", "Revoke"].sort(), "Revoke on the two live rows, nothing for the revoked one, no Allow, Deny, Pause or scope");
});

test("Revoke asks once, then revokes once and reads the list again", async () => {
  agentsOn();
  const el = doc.createElement("main");
  const calls = [];
  await users.mount(el, api([row("g1", "bob", { name: "Claude Code" })], calls), { me: { username: "alice" } });
  const bob = rowsOf(el).find((r) => r.textContent.startsWith("bob"));
  await find(bob, (n) => n.getAttribute && n.getAttribute("data-action") === "agents").dispatch("click");
  await find(byId(el, "user-agents"), (n) => n.getAttribute && n.getAttribute("data-action") === "revoke-agent").dispatch("click");
  assert.deepEqual(calls, [], "asking sends nothing");
  assert.match(byId(el, "agents-revoke-ask").textContent, /Revoke access for “Claude Code” of bob\? Its token stops working now\./);
  await find(byId(el, "agents-revoke-ask"), (n) => n.getAttribute && n.getAttribute("data-action") === "confirm-revoke-agent").dispatch("click");
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(calls, [["revoke", "g1"]]);
});

test("the owner of a server without sign-in is listed apart", async () => {
  agentsOn();
  const el = doc.createElement("main");
  await users.mount(el, api([row("g9", null)]), { me: { username: "alice" } });
  assert.match(el.textContent, /The owner \(no sign-in\)/);
});

test("a pending row reads asked, not allowed; the confirming Revoke posts once however often it is pressed", async () => {
  agentsOn();
  const el = doc.createElement("main");
  const calls = [];
  const a = api([row("g1", "bob", { status: "pending" })], calls);
  await users.mount(el, a, { me: { username: "alice" } });
  const bob = rowsOf(el).find((r) => r.textContent.startsWith("bob"));
  await find(bob, (n) => n.getAttribute && n.getAttribute("data-action") === "agents").dispatch("click");
  assert.match(byId(el, "user-agents").textContent, /asked 20/);
  assert.doesNotMatch(byId(el, "user-agents").textContent, /allowed 20/);
  await find(byId(el, "user-agents"), (n) => n.getAttribute && n.getAttribute("data-action") === "revoke-agent").dispatch("click");
  const confirm = find(byId(el, "agents-revoke-ask"), (n) => n.getAttribute && n.getAttribute("data-action") === "confirm-revoke-agent");
  await Promise.all([confirm.dispatch("click"), confirm.dispatch("click")]);
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(calls, [["revoke", "g1"]]);
});

// Two agents of one user, revoked one after the other while the first answer is out (and may never come).
function twoRevokes(answers) {
  const calls = [], said = [], rows = [row("gA", "bob", { name: "Agent A" }), row("gB", "bob", { name: "Agent B" })];
  const held = {};
  const a = api(rows);
  a.agents.revoke = (id) => {
    calls.push(id);
    const done = () => { rows.find((r) => r.id === id).status = "revoked"; };
    if (answers[id] === "quick") { done(); return Promise.resolve(); }
    return new Promise((resolve, reject) => { held[id] = { ok: () => { done(); resolve(); }, fail: (m) => reject(new Error(m)) }; });
  };
  return { a, calls, said, held };
}

const tick = () => new Promise((r) => setImmediate(r));          // not a timer: the tests that leave a Revoke out mock those
const acts = (el, name) => findAll(el, (n) => n.getAttribute && n.getAttribute("data-action") === name);
const lineOf = (el, id) => find(el, (n) => n.getAttribute && n.getAttribute("data-grant") === id);

async function openBob(a, said) {
  agentsOn();
  const el = doc.createElement("main");
  await users.mount(el, a, { me: { username: "alice" }, toast: (m) => said.push(m) });
  const press = async (n) => { n.dispatch("click"); await tick(); };          // not awaited: a yes may never be answered
  await press(acts(el, "agents")[0]);
  return { el, press, ask: (id) => press(acts(lineOf(el, id), "revoke-agent")[0]), yes: () => press(acts(el, "confirm-revoke-agent")[0]) };
}

test("while one Revoke waits for its answer, another agent's goes too, and each says its own result", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });          // a Revoke left out must not ring after the test
  const { a, calls, said, held } = twoRevokes({ gB: "quick" });
  const { el, ask, yes } = await openBob(a, said);
  await ask("gA");
  await yes();
  assert.match(lineOf(el, "gA").textContent, /Revoking…/);
  assert.equal(acts(lineOf(el, "gA"), "revoke-agent").length, 0, "nothing to press twice");
  await ask("gB");
  await yes();
  assert.deepEqual(calls, ["gA", "gB"]);
  assert.deepEqual(said, ["Revoked Agent B of bob."]);
  held.gA.ok();
  await tick();
  assert.deepEqual(said, ["Revoked Agent B of bob.", "Revoked Agent A of bob."]);
  assert.doesNotMatch(byId(el, "user-agents").textContent, /Revoking|it is not known/);
});

test("an answer that never comes shuts no other Revoke out; a double click on one yes is one request", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });          // a Revoke left out must not ring after the test
  const { a, calls, said } = twoRevokes({});
  const { el, ask, yes } = await openBob(a, said);
  await ask("gA");
  const button = acts(el, "confirm-revoke-agent")[0];
  button.dispatch("click");
  button.dispatch("click");
  await tick();
  assert.deepEqual(calls, ["gA"]);
  await ask("gB");
  await yes();
  assert.deepEqual(calls, ["gA", "gB"]);
});

test("the question open for one agent stays open when another's answer comes, and can be answered", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });          // a Revoke left out must not ring after the test
  const { a, calls, said, held } = twoRevokes({});
  const { el, ask, yes } = await openBob(a, said);
  await ask("gA");
  await yes();
  await ask("gB");
  held.gA.ok();
  await tick();
  assert.match(byId(el, "agents-revoke-ask").textContent, /Agent B/);
  await yes();
  assert.deepEqual(calls, ["gA", "gB"]);
});

test("a Revoke that fails gives its row the button again", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });          // a Revoke left out must not ring after the test
  const { a, said, held } = twoRevokes({});
  const { el, ask, yes } = await openBob(a, said);
  await ask("gA");
  await yes();
  held.gA.fail("no");
  await tick();
  assert.deepEqual(said, ["Revoke: no"]);
  assert.equal(acts(lineOf(el, "gA"), "revoke-agent").length, 1);
});

test("after two seconds without an answer the row says that it is not known whether the agent is revoked, and no more once the answer comes", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const { a, held } = twoRevokes({});
  const { el, ask, yes } = await openBob(a, []);
  await ask("gA");
  await yes();
  assert.match(lineOf(el, "gA").textContent, /Revoking…/);
  await ask("gB");
  const bButton = acts(lineOf(el, "gB"), "revoke-agent")[0], bYes = acts(el, "confirm-revoke-agent")[0], late = byId(el, "agents-late");
  t.mock.timers.tick(1999);
  assert.equal(late.textContent, "");
  t.mock.timers.tick(1);
  assert.equal(late.textContent, "Agent A: AnnZarro has not answered, so it is not known whether the agent is revoked. Stopping AnnZarro stops the agent; after starting it again, look here whether it is revoked.");
  // nothing was built anew: what a pointer may stand on is the same element
  assert.equal(acts(lineOf(el, "gB"), "revoke-agent")[0], bButton);
  assert.equal(acts(el, "confirm-revoke-agent")[0], bYes);
  assert.equal(byId(el, "agents-late"), late);
  held.gA.ok();
  await tick();
  assert.equal(byId(el, "agents-late").textContent, "");
});

test("a Revoke is sent even where the panel cannot be drawn", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const { a, calls } = twoRevokes({});
  const { el, press, ask } = await openBob(a, []);
  await ask("gA");
  const button = acts(el, "confirm-revoke-agent")[0];
  const create = doc.createElement;
  t.mock.method(console, "warn", () => {});
  doc.createElement = () => { throw new Error("no drawing"); };
  await press(button);
  doc.createElement = create;
  assert.deepEqual(calls, ["gA"]);
});

test("a Revoke whose connection fails says that it is not known, and one that is refused keeps its own words", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const { a, said } = twoRevokes({});
  a.agents.revoke = async (id) => { throw new AdminError(id === "gA" ? "Could not reach the server." : "That agent is already revoked.",
    id === "gA" ? { status: 0, reason: "network" } : { status: 409, reason: "conflict" }); };
  const { el, ask, yes } = await openBob(a, said);
  await ask("gA");
  await yes();
  await ask("gB");
  await yes();
  assert.deepEqual(said, ["Agent A: AnnZarro has not answered, so it is not known whether the agent is revoked. Stopping AnnZarro stops the agent; after starting it again, look here whether it is revoked.", "Revoke: That agent is already revoked."]);
  assert.equal(acts(lineOf(el, "gA"), "revoke-agent").length, 1, "it can be asked again");
});

test("a press that the window never hears the end of does not hold the drawing for good", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const blurred = [];
  const had = globalThis.window;
  globalThis.window = { ...(had || {}), addEventListener: (type, fn) => { if (type === "blur") blurred.push(fn); } };
  t.after(() => { globalThis.window = had; });
  const { a } = twoRevokes({});
  const { el } = await openBob(a, []);
  await byId(el, "user-agents").dispatch("pointerdown");
  let drawn = false;
  noPress().then(() => { drawn = true; });
  await tick();
  assert.equal(drawn, false, "a press is under way");
  for (const fn of blurred) fn();
  t.mock.timers.tick(0);
  await tick();
  assert.equal(drawn, true);
});

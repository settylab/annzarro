// The administrator's list of agents on the Users page (M2-CONTRACT 3b): no column where agents are off, the count of live agents,
// a panel with Revoke only, asked once; an agent's name is text.
// Run: `node --test annzarro/tests/js/admin-agents.test.mjs`.
import assert from "node:assert/strict";
import test, { beforeEach, afterEach } from "node:test";
import { find, findAll, installFakeDocument, uninstallFakeDocument } from "./fake-dom.mjs";
import { AdminError } from "../../../static/js/admin/admin-api.js";
import users from "../../../static/js/admin/users.js";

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

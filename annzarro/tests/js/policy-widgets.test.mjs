// The per-layer parts of the Settings widgets: "inherited" and "reset" read from
// the server's per-layer breakdown, the per-user block, ignored stored values,
// and the component the user dialog mounts.
// Run: `node --test annzarro/tests/js/policy-widgets.test.mjs`.
import assert from "node:assert/strict";
import test, { beforeEach, afterEach } from "node:test";
import { find, findAll, installFakeDocument, uninstallFakeDocument } from "./fake-dom.mjs";
import {
  ISSUE_TEXT, layerState, renderPolicy, renderPolicyRow, renderUserPolicy, sameValue, subgroupsOf, adminSet
} from "../../../static/js/admin/policy-widgets.js";
import { mountUserPolicy } from "../../../static/js/admin/settings.js";

let doc;
beforeEach(() => { doc = installFakeDocument(); });
afterEach(() => { uninstallFakeDocument(); });

const intKey = (extra = {}) => ({
  name: "t.limit", type: { kind: "int", min: 1, max: 10 }, scope: "server", area: "features", description: "d",
  default: 5, value: 5, source: "default", locked: false, layers: { default: 5 }, inherited: {}, ...extra,
});
const userKey = (extra = {}) => ({
  name: "t.user_num", type: { kind: "int", min: 1, max: 10 }, scope: "user", area: "panels", description: "d",
  default: 5, value: 5, source: "default", locked: false, layers: { default: 5 }, inherited: {}, override: null, ...extra,
});
const text = (row, cls) => { const n = find(row, (x) => x.classes().includes(cls)); return n ? n.textContent : null; };
const button = (root, label) => find(root, (n) => n.tagName === "BUTTON" && n.textContent === label);

test("sameValue compares lists and scalars by content", () => {
  assert.ok(sameValue(["a", "b"], ["a", "b"]));
  assert.ok(!sameValue(["a"], ["b"]));
  assert.ok(sameValue(3, 3));
});

test("layerState: a stored layer that counts has an inherited value to return to", () => {
  const key = intKey({ value: 3, source: "admin", layers: { admin: 3, config: 8, default: 5 }, inherited: { admin: 8 } });
  assert.deepEqual(layerState(key, "admin"), { set: true, inherited: 8, capped: false });
  assert.equal(layerState(intKey(), "admin").set, false);
  const capped = userKey({ value: 2, source: "admin", override: 9, inherited: { user: 2 }, layers: { user: 9, admin: 2, default: 5 } });
  assert.deepEqual(layerState(capped, "user"), { set: true, inherited: 2, capped: true });
});

test("a key with no stored value has no reset; one with a value says what it inherits and resets with null", async () => {
  const none = renderPolicyRow(intKey(), { onChange: async () => {} });
  assert.equal(button(none, "reset"), null);
  assert.equal(text(none, "policy-inherited"), null);
  const seen = [];
  const set = renderPolicyRow(intKey({ value: 3, source: "admin", layers: { admin: 3, default: 5 }, inherited: { admin: 5 } }),
    { onChange: async (n, v) => { seen.push([n, v]); } });
  assert.equal(text(set, "policy-inherited"), "inherited: 5");
  await button(set, "reset").dispatch("click");
  assert.deepEqual(seen, [["t.limit", null]]);
});

test("a locked key shows its value and lock, with no reset even when a stale value is stored", () => {
  const row = renderPolicyRow(intKey({ locked: true, inherited: { admin: 5 } }), { onChange: async () => {} });
  assert.ok(find(row, (n) => n.getAttribute("aria-label") === "locked"));
  assert.equal(button(row, "reset"), null);
  assert.equal(find(row, (n) => n.tagName === "INPUT"), null);
  assert.equal(text(row, "policy-readonly-value"), "5");
  assert.match(row.textContent, /locked by the config file/);
});

test("the user block shows the inherited value beside the override and resets to it", async () => {
  const el = doc.createElement("div");
  const seen = [];
  renderUserPolicy(el, {
    is_admin: false, issues: [], unknown: [],
    keys: [userKey({ value: 2, source: "user", override: 2, layers: { user: 2, default: 5 }, inherited: { user: 5 } })],
  }, { onChange: async (n, v) => { seen.push([n, v]); } });
  const row = find(el, (n) => n.getAttribute("data-key") === "t.user_num");
  assert.equal(text(row, "policy-inherited"), "inherited: 5");
  await button(row, "reset").dispatch("click");
  const input = find(row, (n) => n.tagName === "INPUT");
  input.value = "4";
  await input.dispatch("change");
  assert.deepEqual(seen, [["t.user_num", null], ["t.user_num", 4]]);
});

test("an override a wider setting caps says what applies instead", () => {
  const row = renderPolicyRow(userKey({ value: 2, source: "admin", override: 9, inherited: { user: 2 }, layers: { user: 9, admin: 2, default: 5 } }),
    { onChange: async () => {}, layer: "user" });
  assert.match(text(row, "policy-capped"), /2 applies/);
});

test("for an administrator the block is frozen, and stale overrides are flagged and removable", async () => {
  const el = doc.createElement("div");
  const removed = [];
  renderUserPolicy(el, {
    is_admin: true, keys: [userKey()], unknown: [],
    issues: [{ layer: "user", name: "t.user_num", value: 2, reason: "admin_user" }],
  }, { onChange: async () => { throw new Error("no"); }, onRemoveUnknown: (n) => removed.push(n) });
  assert.match(el.textContent, /Administrators get no per-user overrides/);
  const row = find(el, (n) => n.classes().includes("policy-row") && !n.classes().includes("policy-unknown"));
  assert.equal(find(row, (n) => n.tagName === "INPUT"), null, "nothing to type into");
  assert.equal(button(row, "reset"), null);
  const flagged = find(el, (n) => n.classes().includes("policy-unknown"));
  assert.match(flagged.textContent, new RegExp(ISSUE_TEXT.admin_user.slice(0, 20)));
  await button(flagged, "remove").dispatch("click");
  assert.deepEqual(removed, ["t.user_num"]);
});

test("every ignored stored value is listed with its reason, known keys included", () => {
  const el = doc.createElement("div");
  renderPolicy(el, {
    keys: [intKey()], unknown: [{ name: "t.gone", value: true }],
    issues: [{ layer: "overlay", name: "t.gone", value: true, reason: "unknown_key" },
             { layer: "overlay", name: "t.limit", value: "many", reason: "bad_type" }],
  }, { onChange: async () => {}, onRemoveUnknown: () => {} });
  const box = find(el, (n) => n.classes().includes("policy-unknown"));
  assert.match(box.textContent, /Stored values that are ignored/);
  assert.equal(findAll(box, (n) => n.tagName === "BUTTON").length, 2);
  assert.match(box.textContent, /has the wrong type/);
});

test("mountUserPolicy reads the user's policy, sends changes for that user and shows the reply", async () => {
  const el = doc.createElement("div");
  const calls = [];
  let override = null;
  const api = { policy: {
    getUser: async (u) => { calls.push(["get", u]); return {
      is_admin: false, issues: [], unknown: [],
      keys: [userKey(override === null ? {} : { value: override, source: "user", override, inherited: { user: 5 } })] }; },
    setUser: async (u, changes) => { calls.push(["set", u, changes]); override = changes["t.user_num"]; },
  } };
  await mountUserPolicy(el, api, "alice");
  const input = find(el, (n) => n.tagName === "INPUT");
  input.value = "3";
  await input.dispatch("change");
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(calls, [["get", "alice"], ["set", "alice", { "t.user_num": 3 }], ["get", "alice"]]);
  assert.match(el.textContent, /inherited: 5/);
});

test("a refusal reason is shown as a sentence on the row", async () => {
  const refuse = async () => { const e = new Error("x"); e.fieldErrors = { "t.limit": "config_ceiling" }; throw e; };
  const row = renderPolicyRow(intKey(), { onChange: refuse });
  const input = find(row, (n) => n.tagName === "INPUT");
  input.value = "4";
  await input.dispatch("change");
  assert.match(find(row, (n) => n.getAttribute("role") === "alert").textContent, /does not allow a wider value/);
});

test("env and forced sources have their own tone and tooltip, and unreadable files show a red banner", () => {
  for (const [source, tone] of [["env", "warning"], ["forced", "danger"]]) {
    const row = renderPolicyRow(intKey({ source }), { onChange: async () => {} });
    const badge = find(row, (n) => n.classes().includes("badge"));
    assert.ok(badge.classes().some((c) => c.includes(tone)), source);
    assert.ok(badge.getAttribute("title"), source);
  }
  const el = doc.createElement("div");
  renderPolicy(el, { keys: [intKey()], store_problems: [{ store: "access.json", error: "ValueError: bad" }] }, {});
  assert.match(find(el, (n) => n.classes().includes("policy-store-problems")).textContent, /access\.json/);
});

test("the Limits are listed under their headings, cost limits first and the server's resources last", () => {
    const key = (name, subgroup) => ({ name, subgroup, area: "limits", scope: "server", source: "default" });
    const keys = [key("limits.a", "Server resources"), key("limits.b", "When to ask and refuse"), key("limits.c", ""),
        key("limits.d", "Drawn and exported in the browser"), key("limits.e", "Groupings, matrices and grids"),
        key("limits.f", "When to ask and refuse"), key("limits.g", "Something new")];
    assert.deepEqual(subgroupsOf(keys).map((g) => [g.title, g.keys.map((k) => k.name)]), [
        ["", ["limits.c"]], ["When to ask and refuse", ["limits.b", "limits.f"]], ["Groupings, matrices and grids", ["limits.e"]],
        ["Drawn and exported in the browser", ["limits.d"]], ["Server resources", ["limits.a"]], ["Something new", ["limits.g"]]]);
});

test("Reset all clears only what the admin set and may change", () => {
    const keys = [
        { name: "limits.a", scope: "server", source: "admin" },
        { name: "limits.b", scope: "server", source: "config" },
        { name: "limits.c", scope: "server", source: "admin", locked: true },
        { name: "limits.d", scope: "config", source: "admin", restart: true },
        { name: "limits.e", scope: "server", source: "admin" },
    ];
    assert.deepEqual(adminSet(keys), ["limits.a", "limits.e"]);
});

test("a limit says its default beside a value that is not it, and nothing at its default", () => {
    const base = { name: "limits.groups", area: "limits", scope: "server", type: { kind: "int", min: 2, max: 20000 }, default: 2000,
        layers: { default: 2000 }, inherited: {} };
    const at = renderPolicyRow({ ...base, value: 2000, source: "default" }, { onChange: async () => {} });
    assert.equal(text(at, "policy-default"), null);
    const off = renderPolicyRow({ ...base, value: 300, source: "admin" }, { onChange: async () => {} });
    assert.equal(text(off, "policy-default"), "default: 2,000");
});

test("a limit out of order shows the server's sentence, naming the other limit", async () => {
    const key = { name: "limits.refuse_s", label: "Refuse above (s)", area: "limits", scope: "server", source: "default",
        type: { kind: "float", min: 0, max: 6000 }, default: 600, value: 600, layers: { default: 600 }, inherited: {} };
    const refusal = Object.assign(new Error("limits.refuse_s is 30, below ask_first_s (60)"), {
        fieldErrors: { "limits.refuse_s": "out_of_order" },
        body: { messages: { "limits.refuse_s": "is 30, below ask_first_s (60); lower ask_first_s first" } } });
    const row = renderPolicyRow(key, { onChange: async () => { throw refusal; } });
    const input = find(row, (n) => n.tagName === "INPUT");
    input.value = "30";
    await input.dispatch("change");
    await new Promise((r) => setTimeout(r, 0));
    const alert = find(row, (n) => n.getAttribute("role") === "alert");
    assert.equal(alert.textContent, "Refuse above (s) is 30, below ask_first_s (60); lower ask_first_s first.");
    assert.equal(alert.hidden, false);
    assert.equal(input.value, "600", "the box snaps back");
});

const onOffKey = (extra = {}) => ({
  name: "dataset.refresh", type: { kind: "enum", choices: [{ id: "all", label: "On" }, { id: "off", label: "Off" }] },
  scope: "server", area: "features", description: "d", default: "all", value: "all", source: "default", locked: false,
  layers: { default: "all" }, inherited: {}, ...extra,
});

test("an enum offering exactly On and Off is the same switch as a boolean and writes the matching id", async () => {
  const seen = [];
  const row = renderPolicyRow(onOffKey(), { onChange: async (n, v) => { seen.push([n, v]); } });
  assert.equal(find(row, (n) => n.tagName === "SELECT"), null);
  const input = find(row, (n) => n.tagName === "INPUT");
  assert.equal(input.getAttribute("role"), "switch");
  assert.equal(input.checked, true);
  input.checked = false;
  await input.dispatch("change");
  assert.deepEqual(seen, [["dataset.refresh", "off"]]);
  const off = renderPolicyRow(onOffKey({ value: "off" }), { onChange: async (n, v) => { seen.push([n, v]); } });
  const offInput = find(off, (n) => n.tagName === "INPUT");
  assert.equal(offInput.checked, false);
  offInput.checked = true;
  await offInput.dispatch("change");
  assert.deepEqual(seen[1], ["dataset.refresh", "all"]);
});

test("an On/Off enum keeps the source badge and reset, and shows a refusal like a boolean", async () => {
  const seen = [];
  const row = renderPolicyRow(onOffKey({ value: "off", source: "admin", layers: { admin: "off", default: "all" }, inherited: { admin: "all" } }),
    { onChange: async (n, v) => { seen.push([n, v]); } });
  assert.equal(text(row, "badge"), "admin");
  await button(row, "reset").dispatch("click");
  assert.deepEqual(seen, [["dataset.refresh", null]]);
  const refuse = async () => { const e = new Error("x"); e.fieldErrors = { "dataset.refresh": "config_ceiling" }; throw e; };
  const refused = renderPolicyRow(onOffKey(), { onChange: refuse });
  const input = find(refused, (n) => n.tagName === "INPUT");
  input.checked = false;
  await input.dispatch("change");
  assert.match(find(refused, (n) => n.getAttribute("role") === "alert").textContent, /does not allow a wider value/);
  assert.equal(input.checked, true);
});

test("plain on/off ids count, three choices or other labels stay a select", () => {
  const sel = (choices) => find(renderPolicyRow(onOffKey({ type: { kind: "enum", choices }, value: "a" }), { onChange: async () => {} }),
    (n) => n.tagName === "SELECT");
  assert.equal(sel(["on", "off"]), null);
  assert.ok(sel(["all", "admins", "off"]));
  assert.ok(sel([{ id: "a", label: "Auto" }, { id: "b", label: "About only" }]));
  assert.ok(sel([{ id: "a", label: "On" }, { id: "b", label: "Ask" }]));
});

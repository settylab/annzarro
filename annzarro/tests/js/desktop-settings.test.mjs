// The desktop Settings page (static/js/admin/desktop-settings-main.js): renderPolicy with an area list and
// source labels, the admin page's call unchanged, the General pane on the bridge, the owner-mode API client.
// Run: `node --test annzarro/tests/js/desktop-settings.test.mjs`.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test, { beforeEach, afterEach } from "node:test";
import { find, findAll, installFakeDocument, uninstallFakeDocument, reply } from "./fake-dom.mjs";
import { renderPolicy } from "../../../static/js/admin/policy-widgets.js";
import { createAdminApi, CSRF_HEADER } from "../../../static/js/admin/admin-api.js";
import {
  ABSENT_LINE, MAC_LINE, PATCH_NAMES, generalModel, mountGeneral, settingsPatch,
} from "../../../static/js/admin/desktop-general.js";
import {
  DESKTOP_SECTIONS, REGISTRY_PANES, SOURCE_LABELS, diagnostics,
} from "../../../static/js/admin/desktop-settings-main.js";
import { sectionFromHash } from "../../../static/js/admin/admin-main.js";
import health from "../../../static/js/admin/health.js";

let doc;
beforeEach(() => { doc = installFakeDocument(); });
afterEach(() => { uninstallFakeDocument(); delete globalThis.appSettings; });

const key = (name, area, extra = {}) => ({
  name, type: { kind: "int", min: 1, max: 10 }, scope: "server", area, description: "d", label: `Label ${name}`,
  default: 5, value: 5, source: "default", locked: false, layers: { default: 5 }, inherited: {}, ...extra,
});
const policy = () => ({ keys: [
  key("ui.a", "display"), key("limits.b", "limits", { value: 7, source: "admin", layers: { admin: 7, default: 5 }, inherited: { admin: 5 } }),
  key("feat.c", "features"), key("data.d", "data", { scope: "config" }),
] });
const areasOf = (el) => findAll(el, (n) => n.tagName === "SECTION" && n.classes().includes("policy-group"))
  .map((n) => n.getAttribute("data-area"));
const byId = (root, id) => find(root, (n) => n.getAttribute && n.getAttribute("id") === id);

test("renderPolicy with an area list draws those areas in that order, with titles, badge words and an intro", () => {
  const el = doc.createElement("div");
  renderPolicy(el, policy(), { onChange: async () => {} }, {
    areas: ["data", "features"], titles: { data: "Datasets" }, sourceLabels: { default: "default", admin: "changed" },
    intro: "Intro sentence.", showKeyNames: false, notes: { "read-only, from the config file": "fixed for this version" },
  });
  assert.deepEqual(areasOf(el), ["data", "features"]);
  assert.match(el.textContent, /Intro sentence\./);
  assert.match(el.textContent, /Datasets/);
  assert.match(el.textContent, /fixed for this version/);
  assert.doesNotMatch(el.textContent, /read-only, from the config file/);
  assert.equal(find(el, (n) => n.classes().includes("policy-key")), null);
  assert.ok(!/limits\.b|ui\.a/.test(el.textContent));
});

test("source labels replace the badge words", () => {
  const el = doc.createElement("div");
  renderPolicy(el, policy(), { onChange: async () => {}, onResetAll: () => {} }, { areas: ["limits"], sourceLabels: SOURCE_LABELS });
  const badges = findAll(el, (n) => n.classes().includes("badge")).map((n) => n.textContent);
  assert.deepEqual(badges, ["changed"]);
  assert.match(el.textContent, /Reset 1 limit/);
});

test("the admin page's call renders as before: every area, the admin words, key names", () => {
  const el = doc.createElement("div");
  renderPolicy(el, policy(), { onChange: async () => {} });
  assert.deepEqual(areasOf(el), ["data", "features", "limits", "display"]);
  assert.match(el.textContent, /read-only, from the config file/);
  assert.ok(find(el, (n) => n.classes().includes("policy-key")));
  assert.deepEqual(findAll(el, (n) => n.classes().includes("badge")).map((n) => n.textContent).sort(), ["admin", "default", "default", "default"]);
});

test("the master switch follows the outbound area and takes the desktop words", () => {
  const el = doc.createElement("div");
  const p = { keys: [key("outbound.allow_external", "outbound", { type: { kind: "bool" }, value: true }), key("ui.a", "display")] };
  renderPolicy(el, p, { onChange: async () => {} }, { areas: ["display"] });
  assert.equal(find(el, (n) => n.classes().includes("policy-master")), null);
  renderPolicy(el, p, { onChange: async () => {} }, { areas: ["outbound"], masterTitle: "Keep it here", masterText: "Own words." });
  assert.match(find(el, (n) => n.classes().includes("policy-master")).textContent, /Keep it here.*Own words\./);
});

test("six panes, in order, by URL fragment", () => {
  assert.deepEqual(DESKTOP_SECTIONS.map((s) => s.id), ["general", "plots", "privacy", "features", "advanced", "diagnostics"]);
  assert.deepEqual(DESKTOP_SECTIONS.map((s) => s.title), ["General", "Plots", "Privacy", "Features", "Advanced", "Diagnostics"]);
  assert.equal(sectionFromHash("#privacy", DESKTOP_SECTIONS), "privacy");
  assert.equal(sectionFromHash("#users", DESKTOP_SECTIONS), "general");
  assert.deepEqual(REGISTRY_PANES.flatMap((p) => p.view.areas), ["display", "outbound", "features", "data", "limits"]);
});

test("owner mode sends no CSRF header and never retries a re-authentication", async () => {
  const calls = [];
  const api = createAdminApi({
    ownerMode: true, root: "",
    requestReauth: async () => { throw new Error("must not be asked"); },
    fetchImpl: async (url, init) => { calls.push({ url, init }); return calls.length === 1 ? reply(200, {}) : reply(403, { reason: "reauth_required" }); },
  });
  await api.policy.set({ "ui.a": 3 });
  assert.equal(calls[0].init.headers[CSRF_HEADER], undefined);
  assert.equal(calls[0].init.headers["Content-Type"], "application/json");
  assert.deepEqual(JSON.parse(calls[0].init.body), { "ui.a": 3 });
  await assert.rejects(api.health.clearCache(), (e) => e.reason === "reauth_required");
  assert.equal(calls.length, 2);
});

test("a refusal not_on_desktop has a sentence", async () => {
  const api = createAdminApi({ ownerMode: true, root: "", fetchImpl: async () => reply(400, { reason: "not_on_desktop" }) });
  await assert.rejects(api.policy.set({ "site.contact": "x" }), /not available in the desktop app/);
});

const state = (extra = {}) => ({
  keepRunning: true, autoCheck: true, panelSetsOffer: false, dataDir: "/Users/x/AnnZarro", logFile: "/Users/x/log.txt",
  appVersion: "0.9.7", platform: "win32", readOnly: { dataDir: false, updates: false }, ...extra,
});

test("the General model: without the bridge it is the one line", () => {
  assert.deepEqual(generalModel(undefined), { available: false, line: ABSENT_LINE });
  assert.deepEqual(generalModel(null), { available: false, line: ABSENT_LINE });
});

test("the General model: platform and read-only reasons", () => {
  const win = generalModel(state());
  assert.equal(win.keepRunning.shown, true);
  assert.equal(win.dataDir.manager, "Explorer");
  assert.equal(win.updates.shown, true);
  const mac = generalModel(state({ platform: "darwin", readOnly: { dataDir: "Set by the environment.", updates: true } }));
  assert.deepEqual(mac.keepRunning, { shown: false, line: MAC_LINE });
  assert.equal(mac.dataDir.manager, "Finder");
  assert.equal(mac.dataDir.locked, true);
  assert.equal(mac.dataDir.reason, "Set by the environment.");
  assert.equal(mac.updates.shown, false);
  assert.match(mac.updates.reason, /turned off/);
  assert.equal(generalModel(state({ platform: "linux" })).dataDir.manager, "Files");
});

test("set patches hold one of the three names and a boolean", () => {
  assert.deepEqual(PATCH_NAMES, ["keepRunning", "autoCheck", "panelSetsOffer"]);
  assert.deepEqual(settingsPatch("autoCheck", false), { autoCheck: false });
  assert.throws(() => settingsPatch("dataDir", true), /may change/);
  assert.throws(() => settingsPatch("keepRunning", "yes"), /true or false/);
});

test("the General pane: absent bridge shows the line; a present one is wired", async () => {
  const el = doc.createElement("div");
  await mountGeneral(el, undefined);
  assert.equal(byId(el, "desktop-general-absent").textContent, ABSENT_LINE);

  const sent = [];
  const calls = [];
  let listener = null;
  const bridge = {
    get: async () => state(),
    set: async (patch) => { sent.push(patch); },
    onChange: (cb) => { listener = cb; return () => {}; },
  };
  for (const name of ["chooseDataFolder", "showDataFolder", "showLogFile", "checkForUpdates", "resetMessages"]) {
    bridge[name] = async (...args) => { calls.push([name, args.length]); };
  }
  const pane = doc.createElement("div");
  await mountGeneral(pane, bridge, { toast: () => {} });
  const box = byId(pane, "general-keep-running");
  box.checked = false;
  await box.dispatch("change");
  await byId(pane, "general-auto-check").dispatch("change");   // the box still holds what the bridge reported (true)
  await byId(pane, "general-panel-sets-offer").dispatch("change");
  assert.deepEqual(sent, [{ keepRunning: false }, { autoCheck: true }, { panelSetsOffer: false }]);
  for (const id of ["general-choose-folder", "general-show-folder", "general-show-log", "general-check-now", "general-reset-messages"]) {
    await byId(pane, id).dispatch("click");
  }
  assert.deepEqual(calls, [["chooseDataFolder", 0], ["showDataFolder", 0], ["showLogFile", 0], ["checkForUpdates", 0], ["resetMessages", 0]]);
  assert.equal(byId(pane, "general-show-folder").textContent, "Show in Explorer");
  // a change made elsewhere redraws
  listener({ keepRunning: false });
  assert.equal(byId(pane, "general-keep-running").checked, false);
});

test("the General pane puts a refused change back and says why", async () => {
  const toasts = [];
  const bridge = { get: async () => state(), set: async () => { throw new Error("refused"); },
    chooseDataFolder() {}, showDataFolder() {}, showLogFile() {}, checkForUpdates() {}, resetMessages() {} };
  const pane = doc.createElement("div");
  await mountGeneral(pane, bridge, { toast: (m, l) => toasts.push([m, l]) });
  const box = byId(pane, "general-keep-running");
  box.checked = false;
  await box.dispatch("change");
  assert.equal(box.checked, true);
  assert.deepEqual(toasts, [["refused", "danger"]]);
});

test("a read-only data folder and disabled updates are explained, with no button to change them", async () => {
  const bridge = { get: async () => state({ readOnly: { dataDir: true, updates: "Updates are off here." } }),
    set: async () => {}, chooseDataFolder() {}, showDataFolder() {}, showLogFile() {}, checkForUpdates() {}, resetMessages() {} };
  const pane = doc.createElement("div");
  await mountGeneral(pane, bridge);
  assert.equal(byId(pane, "general-choose-folder").disabled, true);
  assert.match(byId(pane, "general-data-locked").textContent, /ANNZARRO_DESKTOP_DATA_DIR/);
  assert.equal(byId(pane, "general-updates-off").textContent, "Updates are off here.");
  assert.equal(byId(pane, "general-check-now"), null);
});

test("Diagnostics leaves out the active users and the worker tile, and adds the versions and the log button", async () => {
  const api = { health: {
    get: async () => ({ workers: [{ pid: 1, requests: 2, rss_mb: 50, refusals: {} }], totals: { cache_mb: 1, rss_mb: 50 }, active: [{ username: "x", last_seen: "2026-01-01T00:00:00Z" }] }),
    versionCheck: async () => null, clearCache: async () => ({}), rebuildTextIndex: async () => ({}),
  } };
  let shown = 0;
  globalThis.appSettings = { get: async () => state({ serverVersion: "0.9.7" }), showLogFile: async () => { shown += 1; } };
  const el = doc.createElement("div");
  await diagnostics.mount(el, api, {});
  assert.doesNotMatch(el.textContent, /Active users/);
  assert.equal(byId(el, "admin-health-workers"), null);
  // one process: no worker table (A4); the memory and cache tiles stay
  assert.doesNotMatch(el.textContent, /Read budget|Requests/);
  assert.match(el.textContent, /Memory/);
  assert.match(byId(el, "diagnostics-versions").textContent, /AnnZarro 0\.9\.7, server 0\.9\.7/);
  await byId(el, "diagnostics-show-log").dispatch("click");
  assert.equal(shown, 1);
  // the admin page's own mount still shows both
  const admin = doc.createElement("div");
  await health.mount(admin, api, {});
  assert.match(admin.textContent, /Active users/);
  assert.ok(byId(admin, "admin-health-workers"));
  assert.match(admin.textContent, /Read budget/);
});

test("the Plots pane says what a change reaches", () => {
  const plots = REGISTRY_PANES.find((p) => p.id === "plots");
  assert.equal(plots.view.intro, "Plots you create from now on use these, in open windows too. Plots already open keep their style.");
});

// What the Settings entry imports, followed through static imports.
function importClosure(entry) {
  const seen = new Set();
  const walk = (file) => {
    if (seen.has(file)) return;
    seen.add(file);
    const text = readFileSync(file, "utf8");
    for (const m of text.matchAll(/^(?:import|export)\s[^'"]*?from\s+'(\.[^']+)'/gm)) walk(resolve(dirname(file), m[1]));
  };
  walk(entry);
  return [...seen].map((f) => f.split("/").pop());
}

test("the Settings entry does not import the admin page's entry or its sections", () => {
  const entry = fileURLToPath(new URL("../../../static/js/admin/desktop-settings-main.js", import.meta.url));
  const files = importClosure(entry);
  for (const bad of ["admin-main.js", "users.js", "data-roots.js", "panel-sets.js", "site-settings.js", "audit.js", "reauth-modal.js"]) {
    assert.ok(!files.includes(bad), `${bad} is in the Settings entry's imports`);
  }
});

test("importing the shared router boots nothing and asks the server for nothing", async () => {
  const main = doc.createElement("main");
  main.setAttribute("id", "admin-main");
  doc.body.appendChild(main);
  let asked = 0;
  const realFetch = globalThis.fetch;
  globalThis.fetch = async () => { asked += 1; return reply(200, {}); };
  try {
    await import("../../../static/js/admin/admin-router.js?again");
  } finally {
    globalThis.fetch = realFetch;
  }
  assert.equal(asked, 0);
  assert.equal(main.childNodes.length, 0);
});

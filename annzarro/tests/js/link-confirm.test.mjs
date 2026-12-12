// The confirmation before a link opens from the address bar (static/js/utils/link-confirm.js, growth-guard.js heavyLink,
// deeplink.js parseDeepLinkLocation; design-next/portable-links.md, Amendment 1): the heavy rule, when a link asks, the stored tick, and
// that nothing in an address can switch the question off.
//
// Run: `node --test annzarro/tests/js/link-confirm.test.mjs`.
import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const load = (rel) => import(pathToFileURL(path.resolve(__dirname, "../../../static/js", rel)).href);

const { heavyLink, ASK_ABOVE_CELLS } = await load("utils/growth-guard.js");
const {
  LINK_CONFIRM_KEY, linkConfirmTicked, setLinkConfirm, siteConfirmsLinks, shouldConfirmLink, noteAnswer, wasDeclined, linkSize, sizeText, withSubsetSize
} = await load("utils/link-confirm.js");
const { parseDeepLinkLocation } = await load("utils/deeplink.js");

const LARGE = 1000000;
const ok = { verdict: "ok" };
const DEFAULTS = { threshold: 200000, size: 100000, seed: 0 };

test("a heavy link is the growth guard's rule: above the ask line and (large-plot mode or a memory warning or block)", () => {
  assert.equal(ASK_ABOVE_CELLS, 200000);
  const heavy = (o) => heavyLink({ defaults: DEFAULTS, largeThreshold: LARGE, memory: ok, ...o });
  assert.deepEqual(heavy({ cells: 8090 }), { heavy: false, reasons: [] }, "small");
  assert.deepEqual(heavy({ cells: 200000 }), { heavy: false, reasons: [] }, "at the line is not above it");
  assert.deepEqual(heavy({ cells: 500000 }), { heavy: false, reasons: [] }, "above the line, regular plot, memory ok: ordinary");
  assert.deepEqual(heavy({ cells: 1200000 }), { heavy: true, reasons: ["mode"] }, "a move into large-plot mode");
  assert.deepEqual(heavy({ cells: 500000, memory: { verdict: "warn" } }), { heavy: true, reasons: ["memory"] });
  assert.deepEqual(heavy({ cells: 500000, memory: { verdict: "block" } }), { heavy: true, reasons: ["memory"] });
  assert.deepEqual(heavy({ cells: 1200000, memory: { verdict: "warn" } }), { heavy: true, reasons: ["mode", "memory"] });
  assert.equal(heavy({ cells: 150000, memory: { verdict: "block" } }).heavy, false, "below the line a memory block alone does not make a link heavy");
  assert.equal(heavy({ cells: 400000, defaults: { threshold: 300000 }, memory: { verdict: "warn" } }).heavy, true, "the server's threshold is the line");
  assert.equal(heavy({ cells: 250000, defaults: null, memory: { verdict: "warn" } }).heavy, true, "the constant when the server's is not known");
  assert.equal(heavy({ cells: NaN }).heavy, false);
});

test("when a link asks: only a link with a view, not on a reload or Back, and a heavy one whatever was ticked", () => {
  const base = { navigation: "navigate", hasView: true, ticked: false, siteAsks: true, heavy: false };
  const asks = (o) => shouldConfirmLink({ ...base, ...o });
  assert.equal(asks({}), true, "a fresh visit with a view asks");
  assert.equal(asks({ hasView: false }), false, "a link without a view");
  assert.equal(asks({ navigation: "reload" }), false);
  assert.equal(asks({ navigation: "back_forward" }), false);
  assert.equal(asks({ ticked: true }), false, "the user's tick");
  assert.equal(asks({ siteAsks: false }), false, "the site's setting");
  assert.equal(asks({ ticked: true, heavy: true }), true, "heavy asks with the tick set");
  assert.equal(asks({ siteAsks: false, heavy: true }), true, "heavy asks with the site setting off");
  assert.equal(asks({ navigation: "reload", heavy: true }), false, "a reload never asks, heavy or not");
  assert.equal(asks({ hasView: false, heavy: true }), false);
});

test("the tick is kept in the browser's storage as 'off', undone by asking again, and unreadable storage asks", () => {
  const store = new Map();
  const storage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
  assert.equal(LINK_CONFIRM_KEY, "annzarro.linkConfirm");
  assert.equal(linkConfirmTicked(storage), false);
  setLinkConfirm(storage, false);
  assert.equal(store.get("annzarro.linkConfirm"), "off");
  assert.equal(linkConfirmTicked(storage), true);
  setLinkConfirm(storage, true);
  assert.equal(linkConfirmTicked(storage), false);
  const blocked = { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); }, removeItem() { throw new Error("blocked"); } };
  assert.equal(linkConfirmTicked(blocked), false);
  assert.doesNotThrow(() => setLinkConfirm(blocked, false));
  assert.deepEqual(["ask", undefined, null, "", "ASK", "bogus", true].map(siteConfirmsLinks), [true, true, true, true, true, true, true]);
  assert.deepEqual(["off", "OFF", false, "false"].map(siteConfirmsLinks), [false, false, false, false], "an unquoted off in YAML is the boolean false: off too");
});

test("nothing in an address can switch the question off: no query or fragment parameter is read for it", () => {
  const loc = { search: "?dataset_path=a.zarr&linkConfirm=off&confirm_links=off&confirm=off", hash: "#view=z1.AAAA&linkConfirm=off&confirm=off" };
  assert.deepEqual(parseDeepLinkLocation(loc), { datasetPath: "a.zarr", payload: "z1.AAAA" });
});

test("the cells a link shows and of how many, from the link: the fingerprint's counts and the view's subset", () => {
  const fp = { v: 1, n_obs: 8090, n_var: 17226 };
  const view = (extra) => ({ v: 1, store: { path: "a.zarr", fp }, ...extra });
  assert.deepEqual(linkSize(view({ subset: null }), null, DEFAULTS), { shown: 8090, total: 8090, genes: 17226 }, "null is every cell");
  assert.deepEqual(linkSize(view({ subset: { n: 3000, seed: 0 } }), null, DEFAULTS), { shown: 3000, total: 8090, genes: 17226 });
  assert.deepEqual(linkSize(view({ subset: { n: 9000 } }), null, DEFAULTS).shown, 8090, "never more than the store has");
  assert.deepEqual(linkSize(view({ subset: { n: null, seed: 0 } }), null, DEFAULTS).shown, 8090, "every passing cell");
  assert.equal(linkSize(view({}), null, DEFAULTS).shown, 8090, "absent: the server's default subset applies above its threshold only");
  const big = { v: 1, store: { path: "b.zarr", fp: { v: 1, n_obs: 95624334, n_var: 30000 } } };
  assert.equal(linkSize(big, null, DEFAULTS).shown, 100000, "absent on a store above the threshold: the server's default size");
  assert.equal(linkSize({ v: 1 }, { n_obs: 500, n_var: 20 }, DEFAULTS).total, 500, "an old link: the probe's counts when the store is here");
  assert.equal(linkSize({ v: 1 }, null, DEFAULTS), null, "an old link, store not here: not recorded");
  assert.equal(sizeText({ shown: 8090, total: 8090, genes: 17226 }), "8,090 of 8,090 cells × 17,226 genes");
  assert.equal(sizeText({ shown: 3000, total: 8090, genes: null }), "3,000 of 8,090 cells");
  assert.equal(sizeText(null), "size not recorded");
});

test("the link that opens N cells keeps the seed, filter and balance of its subset", () => {
  const view = { v: 1, subset: { n: 1000000, seed: 7, where: [{ col: "a", op: "in", values: ["x"] }], balance: "b" } };
  const out = withSubsetSize(view, 10000);
  assert.deepEqual(out.subset, { n: 10000, seed: 7, where: [{ col: "a", op: "in", values: ["x"] }], balance: "b" });
  assert.equal(view.subset.n, 1000000, "the input is not changed");
  assert.deepEqual(withSubsetSize({ v: 1 }, 5000, 3).subset, { n: 5000, seed: 3 });
});

test("a link the user cancelled asks again on a reload or Back, whatever else is ticked (3h item 2, F1)", () => {
  const base = { navigation: "reload", hasView: true, ticked: false, siteAsks: true, heavy: false };
  assert.equal(shouldConfirmLink({ ...base, declined: true }), true);
  assert.equal(shouldConfirmLink({ ...base, navigation: "back_forward", declined: true }), true);
  assert.equal(shouldConfirmLink({ ...base, navigation: "reload", declined: false }), false, "no cancel, no question: as before");
  assert.equal(shouldConfirmLink({ ...base, hasView: false, declined: true }), false, "a link with no view is nothing to decline");
});

test("a cancelled link is remembered by a fingerprint of its view, never the view, and forgotten when opened (F1)", () => {
  const mem = new Map();
  const storage = { getItem: (k) => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, v) };
  const win = { localStorage: storage, sessionStorage: storage };
  const view = { v: 1, description: "A".repeat(500) };
  assert.equal(wasDeclined(storage, view), false);
  noteAnswer(win, { pick: "cancel", tick: false }, view);
  assert.equal(wasDeclined(storage, view), true);
  assert.equal(wasDeclined(storage, { ...view, v: 2 }), false, "another link is not it");
  assert.ok(![...mem.values()].some((v) => v.includes("AAAA")), "the view is not stored");
  noteAnswer(win, { pick: "open", tick: false }, view);
  assert.equal(wasDeclined(storage, view), false, "opened after all");
  for (let i = 0; i < 20; i++) noteAnswer(win, { pick: "cancel" }, { v: 1, n: i });
  assert.ok(JSON.parse(mem.get("annzarro.declinedLinks")).length <= 8, "kept short");
  const blocked = { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); } };
  assert.equal(wasDeclined(blocked, view), false);
  noteAnswer({ localStorage: blocked, sessionStorage: blocked }, { pick: "cancel", tick: true }, view);
});

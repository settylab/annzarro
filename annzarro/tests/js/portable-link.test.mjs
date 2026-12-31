// Links across servers and apps (static/js/utils/portable-link.js, deeplink.js, view-store.js; design-next/portable-links.md): what a pasted
// text is, the link Share link copies, the cap on an inflated view, the view format rule, and the newer-version notice.
//
// Run: `node --test annzarro/tests/js/portable-link.test.mjs`.
import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const load = (rel) => import(pathToFileURL(path.resolve(__dirname, "../../../static/js", rel)).href);

const {
  parseLinkText, portableLink, recentsNamed, LINK_MESSAGES, MAX_LINK_CHARS
} = await load("utils/portable-link.js");
const {
  encodeViewPayload, decodeViewPayload, newerViewMessage, ViewPayloadError, VIEW_SCHEMA_VERSION, buildDeepLinkUrl, MAX_VIEW_BYTES
} = await load("utils/deeplink.js");
const { versionNotice, versionIsNewer } = await load("utils/view-store.js");

const VIEW = { v: 1, constants: { focusedGene: "Cd34" }, layout: { v: 1, hierarchy: [], controlState: {}, panelConfigs: {} }, annzarro: "0.8.2" };
const PAYLOAD = await encodeViewPayload(VIEW);
assert.ok(PAYLOAD.startsWith("z1."));

test("a full share URL gives the same dataset and payload whatever its scheme, host, port or path prefix", () => {
  const tail = `?dataset_path=bm_aging_annzarro.zarr#view=${PAYLOAD}`;
  const want = { kind: "link", datasetPath: "bm_aging_annzarro.zarr", payload: PAYLOAD };
  for (const [prefix, host] of [
    ["https://lab.example.org/annzarro/", "lab.example.org"],
    ["http://127.0.0.1:8765/", "127.0.0.1:8765"],
    ["http://gizmok87.fhcrc.org:8801/proxy/node/annzarro/", "gizmok87.fhcrc.org:8801"],
    ["https://user:secret@host.test/", "host.test"]
  ]) {
    const got = parseLinkText(prefix + tail);
    assert.deepEqual({ kind: got.kind, datasetPath: got.datasetPath, payload: got.payload }, want, prefix);
    assert.equal(got.host, host, prefix);
  }
});

test("bare tails, a bare payload, the legacy ?view= and a mail-wrapped copy", () => {
  const dp = "x.zarr";
  assert.deepEqual(parseLinkText(`?dataset_path=${dp}#view=${PAYLOAD}`), { kind: "link", datasetPath: dp, payload: PAYLOAD, host: null });
  const shared = "https://lab.example.org/annzarro/share#abc-DEF_1.1";
  assert.deepEqual(parseLinkText(`<${shared}>`), { kind: "invalid", reason: "browser", message: LINK_MESSAGES.browser, address: shared });
  assert.deepEqual(parseLinkText(`dataset_path=${dp}`), { kind: "link", datasetPath: dp, payload: null, host: null });
  assert.deepEqual(parseLinkText(`#view=${PAYLOAD}`), { kind: "link", datasetPath: null, payload: PAYLOAD, host: null });
  assert.deepEqual(parseLinkText(PAYLOAD), { kind: "link", datasetPath: null, payload: PAYLOAD, host: null });
  assert.equal(parseLinkText(`https://h.test/?dataset_path=${dp}&view=eyJ2IjoxfQ`).payload, "eyJ2IjoxfQ", "the legacy query form");
  const wrapped = `<https://h.test/annzarro/?dataset_path=${dp}#view=${PAYLOAD.slice(0, 20)}\r\n ${PAYLOAD.slice(20, 40)}\n${PAYLOAD.slice(40)}>`;
  assert.equal(parseLinkText(wrapped).payload, PAYLOAD, "angle brackets and the line breaks of a mail program are removed");
  assert.equal(parseLinkText(`"https://h.test/?dataset_path=${dp}"`).datasetPath, dp, "quotes");
});

test("other query and fragment parameters of the pasted link are not in the result", () => {
  const got = parseLinkText(`https://h.test/?dataset_path=a.zarr&theme=dark&token=abc#foo=1&view=${PAYLOAD}&x=2`);
  assert.deepEqual(Object.keys(got).sort(), ["datasetPath", "host", "kind", "payload"]);
  assert.equal(got.payload, PAYLOAD);
  assert.equal(JSON.stringify(got).includes("abc"), false);
});

test("a panel set's JSON is a panel set; free text, nothing and too much are invalid with a reason", () => {
  assert.deepEqual(parseLinkText(' {"name":"s","panelConfigs":{}} '), { kind: "panel-set", text: '{"name":"s","panelConfigs":{}}' });
  const free = parseLinkText("hello there");
  assert.deepEqual([free.kind, free.reason, free.message], ["invalid", "unreadable", LINK_MESSAGES.unreadable]);
  assert.equal(parseLinkText("   ").reason, "empty");
  assert.equal(parseLinkText(undefined).reason, "empty");
  const text = "https://h.test/?dataset_path=" + "a".repeat(MAX_LINK_CHARS);
  const long = parseLinkText(text);
  assert.deepEqual([long.reason, long.message], ["too_long", LINK_MESSAGES.tooLong(text.length)]);
  assert.equal(parseLinkText("https://h.test/nothing-here").reason, "unreadable", "a URL with no dataset and no view");
  assert.equal(parseLinkText("ftp://h.test/?dataset_path=a").reason, "unreadable", "only http and https");
  assert.equal(parseLinkText("javascript:alert(1)").reason, "unreadable");
});

test("the copied link carries no local path: no abs, a store outside the data directory by its file name, a remote URL kept", async () => {
  const inside = { ...VIEW, store: { path: "proj/x.zarr", abs: "/Users/alice/annzarro-data/proj/x.zarr", name: "x.zarr", fp: { v: 1, n_obs: 3 } } };
  const a = portableLink(inside, "proj/x.zarr");
  assert.deepEqual(a.view.store, { path: "proj/x.zarr", name: "x.zarr", fp: { v: 1, n_obs: 3 }, outside: false });
  assert.equal(a.datasetPath, "proj/x.zarr");
  assert.equal(inside.store.abs, "/Users/alice/annzarro-data/proj/x.zarr", "the captured view is not changed");
  const outside = { ...VIEW, store: { path: "/home/bob/scratch/y.zarr", name: "y.zarr" } };
  const b = portableLink(outside, "/home/bob/scratch/y.zarr");
  assert.deepEqual([b.datasetPath, b.view.store], ["y.zarr", { path: "y.zarr", name: "y.zarr", outside: true }], "the copy says that the store lay outside, not where");
  const win = portableLink({ ...VIEW, store: { path: "C:\\Users\\bob\\y.zarr", name: "y.zarr" } }, "C:\\Users\\bob\\y.zarr");
  assert.deepEqual([win.datasetPath, win.view.store.path], ["y.zarr", "y.zarr"]);
  const remote = portableLink({ ...VIEW, store: { path: "s3://bucket/z.zarr", name: "z.zarr" } }, "s3://bucket/z.zarr");
  assert.deepEqual([remote.datasetPath, remote.view.store.path], ["s3://bucket/z.zarr", "s3://bucket/z.zarr"]);
  assert.equal(remote.view.store.outside, false);
  const start = portableLink({ ...VIEW, store: { path: "mine.zarr", name: "mine.zarr" } }, "mine.zarr");
  assert.equal("outside" in start.view.store, false, "a relative path that is not known to be in the data directory: nothing is said");
  assert.equal(portableLink(b.view, "y.zarr").view.store.outside, true, "copied again before the store was chosen");
  assert.equal(portableLink(VIEW, "x.zarr").view, VIEW, "a view without a store passes through");
  const url = buildDeepLinkUrl("https://h.test/annzarro/", b.datasetPath, await encodeViewPayload(b.view));
  assert.equal(url.includes("home"), false, "the link text holds no local directory");
  assert.equal(JSON.stringify(await decodeViewPayload(url.split("view=")[1])).includes("/home/bob"), false);
});

test("recentsNamed lists the opener's recent stores with that file name, newest first", () => {
  const recents = [{ path: "/a/y.zarr" }, { path: "/b/z.zarr" }, { path: "/c/d/y.zarr/" }];
  assert.deepEqual(recentsNamed(recents, "y.zarr"), ["/a/y.zarr", "/c/d/y.zarr/"]);
  assert.deepEqual(recentsNamed(recents, ""), []);
});

test("a payload that inflates past the cap is refused while it streams", async () => {
  const bomb = await encodeViewPayload({ v: 1, junk: "x".repeat(2_000_000) });
  assert.ok(bomb.length < 20_000, "it deflates to a few kilobytes");
  await assert.rejects(decodeViewPayload(bomb, { maxBytes: 100_000 }), (e) => e instanceof ViewPayloadError && e.code === "too_large");
  assert.equal((await decodeViewPayload(bomb, { maxBytes: 4_000_000 })).junk.length, 2_000_000, "under the cap it reads");
  assert.equal(MAX_VIEW_BYTES, 8 * 1024 * 1024);
});

test("a codec or view format this version does not know is refused as needing a newer AnnZarro", async () => {
  await assert.rejects(decodeViewPayload("z2.AAAA"), (e) => e.code === "newer" && /needs a newer AnnZarro/.test(e.message));
  assert.match(newerViewMessage({ v: VIEW_SCHEMA_VERSION + 1 }), new RegExp(`needs a newer AnnZarro \\(it uses view format ${VIEW_SCHEMA_VERSION + 1}; this version reads view format ${VIEW_SCHEMA_VERSION}\\)`));
  assert.equal(newerViewMessage({ v: VIEW_SCHEMA_VERSION }), null);
  assert.equal(newerViewMessage(null), null);
  await assert.rejects(decodeViewPayload("z1.%%%not-base64"), (e) => e.code === "cut", "a cut link is not 'newer'");
});

test("versionNotice words a newer saved version differently from an older one", () => {
  assert.equal(versionNotice("0.8.3", "0.8.3"), null);
  assert.match(versionNotice("0.8.2", "0.8.3"), /^Saved with AnnZarro 0\.8\.2; this is 0\.8\.3\. The view may look different\./);
  const newer = versionNotice("0.9.1", "0.8.3");
  assert.match(newer, /^Made with AnnZarro 0\.9\.1, newer than this 0\.8\.3\./);
  assert.match(newer, /update to see it as sent/);
  assert.deepEqual([versionIsNewer("0.10.0", "0.9.9"), versionIsNewer("0.8.3", "0.8.3"), versionIsNewer("0.8.3rc1", "0.8.3")], [true, false, false]);
});

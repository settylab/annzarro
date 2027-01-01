// static/js/utils/cells-mark.js: the mark goes into every address that asks by place, and an answer for other cells is none.
//
// Run: `node --test annzarro/tests/js/cells-mark.test.mjs`.
import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const { changedError, createMarks, installCellsMark, saidChanged } = await import(pathToFileURL(path.resolve(__dirname, "../../../static/js/utils/cells-mark.js")).href);
const { allOf, askedAs } = await import(pathToFileURL(path.resolve(__dirname, "../../../static/js/utils/held-dataset.js")).href);

const PART = '{"n":3}', D = "dataset_path=%2Fd.zarr";
const places = (part) => (dataset, subset) => (dataset === "/d.zarr"
    ? { mark: (subset || null) === part ? "names.rows" : "names.", cells: 3, genes: 5, shown: (subset || null) === part } : null);

function page({ part = PART, answer = () => new Response("{}"), placesOf = places(part), compareMs } = {}) {
    const sent = [], said = [], win = { fetch: async (url) => { sent.push(url); return answer(url); } };
    installCellsMark({ win, placesOf, tell: (why) => said.push(why || 1), compareMs });
    return { sent, said, get: (url, init) => win.fetch(url, init) };
}
const vector = (shape) => () => new Response(new ArrayBuffer(0), { headers: { "X-Annzarro-Shape": shape } });
const changed = () => new Response(JSON.stringify({ reason: "cells_changed" }), { status: 409 });

test("each route that goes by place carries the mark of the cells asked for", async () => {
    const { sent, get } = page();
    const subset = `subset=${encodeURIComponent(PART)}`;
    for (const route of ["obs", "obsm/X_umap", "X", "layer/a%2Fb", "obsp/k", "cells", "names", "subset/locate"]) {
        await get(`/api/v1/data/${route}?${D}&${subset}`);
        assert.match(sent.at(-1), /&mark=names\.rows$/, route);
    }
    await get(`/api/v1/data/var?${D}`);
    assert.match(sent.at(-1), /&mark=names\.$/, "no part named: the names alone are held");
    await get(`/api/v1/data/gene_score?${D}`, { method: "POST", body: JSON.stringify({ subset: PART }) });
    assert.match(sent.at(-1), /&mark=names\.rows$/, "the part stands in the body");
    await get(`/api/v1/data/subset?${D}&${subset}`);
    assert.match(sent.at(-1), /&mark=names\.$/, "which cells the part holds is what is asked");
});

test("what is not by place, of another dataset, or has a mark already goes as it is", async () => {
    const { sent, get } = page();
    for (const url of [`/api/v1/data/refresh?${D}`, `/api/v1/data/info?${D}`, `/api/v1/data/dataset_structure?${D}`, "/api/v1/config",
                       "/api/v1/data/obs?dataset_path=%2Fother.zarr", `/api/v1/data/cells?${D}&mark=given.a`]) {
        await get(url);
        assert.equal(sent.at(-1), url);
    }
});

test("no mark is known: nothing is added", async () => {
    const { sent, get } = page({ placesOf: () => ({ mark: undefined, cells: 3, genes: 5, shown: true }) });
    await get(`/api/v1/data/obs?${D}`);
    assert.equal(sent[0], `/api/v1/data/obs?${D}`);
});

test("the refusal is said for the cells shown, for a step and where no part is named, not for a read ahead", async () => {
    const other = `subset=${encodeURIComponent('{"n":4}')}`;
    for (const [url, says] of [[`/api/v1/data/obs?${D}&subset=${encodeURIComponent(PART)}`, 1], [`/api/v1/data/subset?${D}&${other}`, 1],
                               [`/api/v1/data/subset?${D}&${other}&priority=low`, 0], [`/api/v1/data/obsm/X?${D}&${other}`, 0],
                               [`/api/v1/data/cell_groups?${D}`, 1], [`/api/v1/data/var?${D}`, 1]]) {      // no part is named: the cost of a grouping, a gene's annotation
        const { said, get } = page({ answer: changed });
        assert.equal((await get(url)).status, 409);
        assert.equal(said.length, says, url);
    }
    const { said, get } = page({ answer: () => new Response(JSON.stringify({ reason: "confirmation_required" }), { status: 409 }) });
    await get(`/api/v1/data/obs?${D}&subset=${encodeURIComponent(PART)}`);
    assert.equal(said.length, 0, "another 409 is not ours");
});

test("values of another number than the cells or genes asked for are no answer, with a mark or without", async () => {
    const plain = () => ({ mark: undefined, cells: 3, genes: 5, shown: true });
    for (const [route, shape, right] of [["obs?columns=a&", "3", true], ["obs?columns=a&", "4", false], ["obsm/u?", "3,2", true], ["obsm/u?", "2,2", false],
                                         ["X?cols=1&", "3", true], ["X?cols=1&", "5", false], ["X?rows=1&", "5", true], ["X?rows=1&", "1,5", true], ["X?rows=1&", "3", false],
                                         ["var?columns=a&", "5", true], ["var?columns=a&", "3", false], ["layer/l?rows=1&cols=2&", "1,1", true], ["obs?rows=1&", "1", true]]) {
        const { said, get } = page({ answer: vector(shape), placesOf: plain });
        const response = await get(`/api/v1/data/${route}${D}`);
        assert.equal(response.status, right ? 200 : 409, `${route} ${shape}`);
        assert.equal(said.length, right ? 0 : 1);
        if (!right) assert.equal((await response.json()).reason, "cells_changed");
    }
});

test("the cells are the same by their mark: a column of another length is refused by its own numbers", async () => {
    const same = () => ({ mark: "names.", cells: 3, genes: 5, shown: true });
    for (const [route, shape, says] of [["obs?columns=score&", "4", "score holds 4 values for 3 cells"], ["var?columns=long%20one&", "7", "long one holds 7 values for 5 genes"],
                                        ["obsm/X_umap?", "2,2", "X_umap holds 2 values for 3 cells"], ["layer/counts?rows=1&", "3", "counts holds 3 values for 5 genes"]]) {
        const { said, get } = page({ answer: vector(shape), placesOf: same });
        const response = await get(`/api/v1/data/${route}${D}`);
        assert.equal(response.status, 422, route);
        assert.deepEqual(await response.json(), { error: `${says}, so it cannot be shown.` });
        assert.deepEqual(said, [`${says}, so it cannot be shown.`], "said once, beside the Refresh button");
    }
});

test("the mark goes with the names: those of before put back have their own, and a part met before is held to its cells", () => {
    const marks = createMarks(), before = ["a", "b"], after = ["b", "a"], shows = (cells) => ({ cells, genes: ["g"], subset: null });
    marks.opened({ mark: "one.a" });
    marks.keep(before, "/d", { mark: "one.a" });
    assert.ok(marks.sameCells({ key: PART, mark: "one.p" }));
    const parts = marks.parts;
    marks.opened({ mark: "two.a" });
    marks.keep(after, "/d", { mark: "two.a" });
    assert.ok(marks.sameCells({ key: PART, mark: "two.q" }), "a Refresh begins anew");
    assert.equal(marks.places(shows(after), "/d", null).mark, "two.a");
    marks.parts = parts;      // a Refresh that failed: data-manager.js puts back what stood
    assert.deepEqual(marks.places(shows(before), "/d", PART), { as: "one.a", mark: "one.", cells: 2, genes: 1, shown: false });
    assert.ok(marks.sameCells({ key: PART, mark: "one.p" }));
    assert.ok(!marks.sameCells({ key: PART, mark: "one.q" }), "other cells under the same filter");
    assert.equal(marks.places(shows(before), "/other", null), null);
    marks.keep(after, "/d", null);
    assert.equal(marks.places(shows(after), "/d", null).mark, undefined, "an older server says none");
});

const compared = () => new Response(JSON.stringify({ reason: "cells_compared" }), { status: 503, headers: { "Retry-After": "0.01" } });

test("while the server compares the cells a request asks again, under the same mark, and gets its answer", async () => {
    let n = 0;
    const { sent, said, get } = page({ answer: () => (++n < 4 ? compared() : new Response("{}")) });
    assert.equal((await get(`/api/v1/data/var?${D}`)).status, 200);
    assert.equal(sent.length, 4);
    assert.equal(new Set(sent).size, 1);
    assert.equal(said.length, 0);
});

test("a comparison without an end counts as changed, a Cancel ends it, and another 503 is the caller's", async () => {
    const endless = page({ answer: compared, compareMs: 60 });
    const reply = await endless.get(`/api/v1/data/obs?${D}&subset=${encodeURIComponent(PART)}`);
    assert.equal(reply.status, 409);
    assert.equal((await reply.json()).reason, "cells_changed");
    assert.equal(endless.said.length, 1);
    const load = new AbortController(), canceled = page({ answer: compared });
    const waits = canceled.get(`/api/v1/data/var?${D}`, { signal: load.signal });
    setTimeout(() => load.abort(), 30);
    await assert.rejects(waits, { name: "AbortError" });
    const busy = page({ answer: () => new Response(JSON.stringify({ reason: "read_busy" }), { status: 503 }) });
    assert.equal((await busy.get(`/api/v1/data/var?${D}`)).status, 503);
    assert.equal(busy.sent.length, 1);
});

test("the refusal is known by its reason, however the caller carries it; any other error is the caller's to say", () => {
    const doc = globalThis.document, win = globalThis.window;
    globalThis.document = { getElementById: () => null, dispatchEvent: () => true, addEventListener: () => {} };
    globalThis.window = {};
    try {
        assert.ok(saidChanged(changedError()));
        assert.ok(saidChanged(Object.assign(new Error("x"), { reason: "cells_changed" })));
    } finally {
        Object.assign(globalThis, { document: doc, window: win });
    }
    for (const other of [null, new Error("x"), Object.assign(new Error("x"), { status: 409, data: { reason: "too_large" } })]) assert.ok(!saidChanged(other));
});

test("what is computed goes, however late, by the mark its places were counted in, and nobody is told of a page that is over", async () => {
    const cells = ["a", "b"], turned = ["b", "a"], marks = createMarks(), sent = [];
    marks.opened({ mark: "old.part" });
    marks.keep(cells, "d", { mark: "old.part" });
    let shown = cells, told = 0;
    const win = { fetch: async (address) => { sent.push(address); return sent.length === 1 ? new Response(JSON.stringify({ reason: "cells_changed" }), { status: 409 }) : new Response("{}"); } };
    installCellsMark({ win, placesOf: (dataset, subset) => marks.places({ cells: shown, genes: [], subset: "k" }, dataset, subset), tell: () => { told++; } });
    const ask = (held, subset) => win.fetch(`/api/v1/data/cell_groups?${new URLSearchParams(askedAs(held, subset))}`, { method: "POST", body: JSON.stringify({ subset }) });
    const before = marks.held("d", cells);
    marks.opened({ mark: "new.part" });
    marks.keep(turned, "d", { mark: "new.part" });
    shown = turned;
    assert.notEqual(marks.held("d", turned), before, "other cells, another key");
    assert.equal((await ask(before, "k")).status, 409);
    assert.ok(sent[0].endsWith("mark=old.part"), "the places of before by the mark of before");
    assert.equal(told, 0);
    await ask(before, null);
    assert.ok(sent[1].endsWith("mark=old."), "all cells: the names alone");
    await ask(marks.held("d", turned), "k");
    assert.ok(sent[2].endsWith("mark=new.part"));
});

test("without a mark each opening is another key, a part stepped to and back is the same, and nothing of it is sent", () => {
    const marks = createMarks(), [first, part, again] = [["a"], ["b"], ["a"]];
    marks.opened(null);
    marks.keep(first, "d", null);
    marks.keep(part, "d", null);
    assert.equal(marks.held("d", first), marks.held("d", part));
    marks.opened(null);
    marks.keep(again, "d", null);
    assert.notEqual(marks.held("d", again), marks.held("d", first));
    assert.deepEqual(askedAs(marks.held("d", again), "k"), { dataset_path: "d" });
    assert.equal(allOf("/a.zarr\u0002names.rows"), "/a.zarr\u0002names.", "a part's cells aside");
    assert.equal(marks.byPlace(first, again), null, "names by the places of before are asked of nobody");
    assert.deepEqual(marks.byPlace(again, again), {});
});

test("a place in the file of before is no answer to a search that ends after the Refresh", async () => {
    const marks = createMarks(), cells = ["a"], turned = ["b"];
    marks.opened({ mark: "old." });
    marks.keep(cells, "d", { mark: "old." });
    let shown = cells, answer;
    const win = { fetch: () => new Promise((resolve) => { answer = resolve; }) };
    installCellsMark({ win, placesOf: (dataset, subset) => marks.places({ cells: shown, genes: [], subset: null }, dataset, subset), tell: () => assert.fail("told") });
    const found = win.fetch("/api/v1/data/names?dataset_path=d&q=a");
    marks.opened({ mark: "new." });
    marks.keep(turned, "d", { mark: "new." });
    shown = turned;
    answer(new Response('{"matches": [{"name": "a", "row": 0}]}'));
    assert.equal((await found).status, 409);
});

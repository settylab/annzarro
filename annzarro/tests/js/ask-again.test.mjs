// static/js/utils/ask-again.js: a dataset whose storage did not answer in time is asked for again by itself, for a minute, by what reads.
//
// Run: `node --test annzarro/tests/js/ask-again.test.mjs`.
import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const { askedAgain, installAskAgain, leaveOthers } = await import(pathToFileURL(path.resolve(__dirname, "../../../static/js/utils/ask-again.js")).href);

const WORDS = "The storage of this dataset does not answer. Try again in a moment.";
const silent = (after = "0.05") => new Response(JSON.stringify({ reason: "storage_silent", error: WORDS }), { status: 503, headers: { "Retry-After": after } });

function page(answers, longest = () => 60) {
    const sent = [], said = [];
    const win = { fetch: async (url, init) => { sent.push([url, init]); return answers.length > 1 ? answers.shift()() : answers[0](); } };
    installAskAgain({ win, longest, tell: (...words) => { said.push(words[1]); return () => said.push("closed"); } });
    return { sent, said, get: (url, init) => win.fetch(url, init) };
}

test("a disk that had to wake: the same request once more, and its answer is the answer", async () => {
    const { sent, said, get } = page([silent, () => new Response("{}")]);
    const init = { method: "POST", body: "{}" }, address = "/api/v1/data/cell_groups?dataset_path=a";
    assert.equal((await get(address, init)).status, 200);
    assert.deepEqual(sent, [[address, init], [address, init]]);
    assert.deepEqual(said, ["Waiting for the storage of this dataset.", "closed"]);
});

test("it is asked for until it answers", async () => {
    const { sent, said, get } = page([silent, silent, silent, silent, () => new Response("{}")]);
    assert.equal((await get("/a")).status, 200);
    assert.equal(sent.length, 5);
    assert.deepEqual(said, ["Waiting for the storage of this dataset.", "closed"]);
});

test("what writes is sent once: it would count after what the user has done since", async () => {
    for (const what of ["save", "default", "delete", "clear", "restore"]) {
        const { sent, said, get } = page([silent, () => new Response("{}")]);
        const reply = await get(`/api/v1/dataset/panel-sets/${what}?dataset_path=/data/refresh`, { method: "POST", body: "{}" });
        assert.equal((await reply.json()).error, WORDS);
        assert.deepEqual([sent.length, said.length], [1, 0]);
    }
});

test("after its time the refusal is given as it is, in the storage's words, and nobody asks once more", async () => {
    const { sent, get } = page([silent], () => 0.12);
    const reply = await get("/a");
    assert.ok(sent.length >= 2 && sent.length <= 4, `${sent.length} times`);
    assert.equal((await reply.clone().json()).error, WORDS);
    assert.ok(askedAgain(reply));
});

test("a request that is given up while it waits ends at once and asks nothing more", async () => {
    const { sent, said, get } = page([() => silent("7")]), control = new AbortController(), began = Date.now();
    const asked = get("/a", { signal: control.signal });
    setTimeout(() => control.abort(), 30);
    await assert.rejects(asked);
    assert.ok(Date.now() - began < 2000);
    assert.equal(sent.length, 1);
    assert.equal(said.at(-1), "closed");
});

test("another dataset ends what waits for the one before, and the list of the datasets waits on", async () => {
    const { sent, said, get } = page([() => silent("7")]), began = Date.now();
    const asked = get("/a?dataset_path=before");
    await new Promise((done) => setTimeout(done, 30));
    leaveOthers("next");
    await assert.rejects(asked, { name: "AbortError" });
    assert.ok(Date.now() - began < 2000);
    assert.deepEqual([sent.length, said.at(-1)], [1, "closed"]);
    const after = page([silent, silent, silent, silent, () => new Response("{}")]);
    const list = after.get("/datasets"), next = after.get("/a?columns=x&dataset_path=%2Fdata%2Fnext");      // under way as the page takes it over
    await new Promise((done) => setTimeout(done, 30));
    leaveOthers("/data/next");
    assert.deepEqual([(await list).status, (await next).status], [200, 200]);
});

test("twenty requests that wait say it once", async () => {
    const { said, get } = page([silent], () => 0.1);
    await Promise.all(Array.from({ length: 20 }, () => get("/a")));
    assert.deepEqual(said, ["Waiting for the storage of this dataset.", "closed"]);
});

test("every other answer goes through as it came", async () => {
    for (const other of [() => new Response("{}"), () => new Response("no JSON", { status: 503 }), () => new Response('{"reason":"read_busy"}', { status: 503 }),
                         () => new Response('{"reason":"storage_silent"}', { status: 404 })]) {
        const { sent, said, get } = page([other]);
        assert.ok(!askedAgain(await get("/a")));
        assert.equal(sent.length, 1);
        assert.deepEqual(said, []);
    }
});

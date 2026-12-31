// "Let this agent see my current view": nothing is sent unless an allowed, unpaused grant has the tick; the body is the contract's.
// Run: `node --test annzarro/tests/js/agents-view-upload.test.mjs`.
import test from "node:test";
import assert from "node:assert/strict";

const { viewSharing, viewBody, panelIdsOf, createViewUploader, newPageId } = await import("../../../static/js/agents/view-upload.js");

const PAGE = "0123456789abcdef";
const DATASET = "data/a.zarr";
const g = (over = {}) => ({ id: "g", status: "allowed", see_view: true, paused: false, ...over });
const view = { v: 1, layout: { v: 1, hierarchy: [{ type: "split", children: [{ type: "tile", id: "cell-plot-1" }, { type: "tile", id: "cell-count-2" }] }] } };

test("sharing needs an allowed, unpaused grant with the tick, and agents not paused", () => {
    assert.equal(viewSharing({ grants: [g()] }), true);
    for (const state of [null, {}, { grants: [] }, { grants: [g({ see_view: false })] }, { grants: [g({ status: "pending" })] }, { grants: [g({ status: "revoked" })] },
        { grants: [g({ paused: true })] }, { paused: true, grants: [g()] }, { grants: [g({ see_view: "yes" })] }]) {
        assert.equal(viewSharing(state), false, JSON.stringify(state));
    }
});

test("a page sends its view only for an agent whose page it is, or one from before pages", () => {
    for (const [page, sends] of [["here", true], [undefined, true], ["open", false], ["closed", false], ["none", false]]) assert.equal(viewSharing({ grants: [g({ page })] }), sends, page);
    assert.equal(viewSharing({ grants: [g({ page: "open" }), g({ page: "here" })] }), true);
});

test("the body is the view and one record per panel, null where a panel has none yet", () => {
    const ids = panelIdsOf(view);
    assert.deepEqual(ids, ["cell-plot-1", "cell-count-2"]);
    const body = viewBody(view, ids, [{ panel: "cell-plot-1", state: "ready", message: "", coverage: { shown: 3 }, notices: [], rect: [0, 0, 1, 1], inputs: [{ label: "secret" }] }], 2, PAGE, DATASET);
    assert.deepEqual(Object.keys(body), ["page", "dataset", "view", "panels", "dormant"]);
    assert.equal(body.dormant, 2);
    assert.deepEqual(body.panels["cell-plot-1"], { state: "ready", message: "", coverage: { shown: 3 }, notices: [] });
    assert.equal(body.panels["cell-count-2"], null);
    assert.equal(viewBody(view, [], null, 0, PAGE, DATASET).panels, null);
    const keyed = viewBody(view, ids, { "cell-count-2": { panel: "cell-count-2", state: "pending", message: "waiting" } }, 0, PAGE, DATASET);
    assert.deepEqual(keyed.panels, { "cell-plot-1": null, "cell-count-2": { state: "pending", message: "waiting", coverage: null, notices: [] } });
});

function uploader(sent, view = { v: 1 }) {
    return createViewUploader({ readDataset: () => DATASET, send: async (b) => { sent.push(b); }, readView: async () => view, readRecords: async () => [], readDormant: async () => 0 });
}

test("with no tick nothing is read and nothing is sent", async () => {
    const sent = [];
    let read = 0;
    const u = createViewUploader({ readDataset: () => DATASET, send: async (b) => sent.push(b), readView: async () => { read++; return { v: 1 }; }, readRecords: async () => [], readDormant: async () => 0 });
    assert.equal(await u.onState({ grants: [g({ see_view: false })] }), false);
    assert.equal(await u.onState({ grants: [] }), false);
    assert.deepEqual([sent.length, read], [0, 0]);
});

test("with the tick it sends once per change, and again after sharing was off", async () => {
    const sent = [];
    const u = uploader(sent);
    const on = { grants: [g()] };
    assert.equal(await u.onState(on), true);
    assert.equal(await u.onState(on), false);
    assert.equal(sent.length, 1);
    await u.onState({ grants: [g({ paused: true })] });
    assert.equal(await u.onState(on), true, "it forgot what it sent while sharing was off");
    assert.equal(sent.length, 2);
});

test("a failed send is not remembered as sent", async () => {
    let n = 0;
    const u = createViewUploader({ readDataset: () => DATASET, send: async () => { if (++n === 1) throw new Error("net"); }, readView: async () => ({ v: 1 }), readRecords: async () => [], readDormant: async () => 0 });
    assert.equal(await u.onState({ grants: [g()] }), false);
    assert.equal(await u.onState({ grants: [g()] }), true);
});

test("the dormant count is a whole number; the parts of the filter are never in the body", () => {
    for (const bad of [undefined, null, -1, 1.5, "2", [{ col: "gone" }]]) assert.throws(() => viewBody(view, [], null, bad, PAGE, DATASET));
    const body = JSON.stringify(viewBody({ v: 1 }, [], null, 3, PAGE, DATASET));
    assert.ok(body.endsWith(',"dormant":3}'));
});

test("a count that cannot be made sends nothing", async () => {
    const sent = [];
    const u = createViewUploader({ readDataset: () => DATASET, send: async (b) => sent.push(b), readView: async () => ({ v: 1 }), readRecords: async () => [], readDormant: async () => { throw new Error("no structure"); } });
    assert.equal(await u.onState({ grants: [g()] }), false);
    assert.equal(sent.length, 0);
});

test("the count travels in the body", async () => {
    const sent = [];
    const u = createViewUploader({ readDataset: () => DATASET, send: async (b) => sent.push(b), readView: async () => ({ v: 1 }), readRecords: async () => [], readDormant: async () => 2 });
    await u.onState({ grants: [g()] });
    assert.equal(sent[0].dormant, 2);
});

test("an unchanged view is sent again before the server forgets it (30 minutes, C5)", async () => {
    let t = 0;
    const sent = [];
    const u = createViewUploader({ readDataset: () => DATASET, send: async (b) => sent.push(b), readView: async () => ({ v: 1 }), readRecords: async () => [], readDormant: async () => 0, now: () => t });
    const on = { grants: [g()] };
    await u.onState(on);
    t = 9 * 60 * 1000;
    await u.onState(on);
    assert.equal(sent.length, 1, "not yet: nothing changed");
    t = 11 * 60 * 1000;
    await u.onState(on);
    assert.equal(sent.length, 2, "the view is renewed before the 30 minutes run out");
    t = 22 * 60 * 1000;
    await u.onState({ grants: [g({ paused: true })] });
    await u.onState(on);
    assert.equal(sent.length, 3, "and at once after sharing was off");
});

// 3e item 3: the server says it holds no view (`state.view_held` false); the clock is injected.
function held(sent, over = {}) {
    let t = 0;
    const clock = { set: (v) => { t = v; } };
    const u = createViewUploader({ readDataset: () => DATASET, send: async (b) => { sent.push(b); }, readView: async () => ({ v: 1 }), readRecords: async () => [], readDormant: async () => 0, now: () => t, ...over });
    return { u, clock };
}
const answer = (over = {}) => ({ grants: [g()], view_held: false, ...over });

test("view_held false with the tick: one send per answer, though the view is unchanged and young", async () => {
    const sent = [];
    const { u } = held(sent);
    const first = answer();
    assert.equal(await u.onState(first), true);
    assert.equal(await u.onState(first), false, "the same answer offered again (an unchanged poll) sends nothing more");
    assert.equal(sent.length, 1);
    assert.equal(await u.onState(answer()), true, "a new answer that still says none is held: the send did not land, send again");
    assert.equal(await u.onState(answer({ view_held: true })), false);
    assert.equal(sent.length, 2);
    assert.equal(await u.onState(answer()), true, "held, then gone again (Lock elsewhere, a restart)");
    assert.equal(sent.length, 3);
});

test("view_held true and an unchanged view under 10 minutes sends nothing; absent view_held never triggers", async () => {
    const sent = [];
    const { u, clock } = held(sent);
    assert.equal(await u.onState(answer({ view_held: true })), true, "the first send");
    clock.set(9 * 60 * 1000);
    assert.equal(await u.onState(answer({ view_held: true })), false);
    assert.equal(await u.onState({ grants: [g()] }), false, "an older server that does not say");
    assert.equal(sent.length, 1);
    clock.set(11 * 60 * 1000);
    assert.equal(await u.onState(answer({ view_held: true })), true, "the 10-minute renewal stays");
    assert.equal(sent.length, 2);
});

test("view_held false without the tick sends nothing, and nothing is read", async () => {
    const sent = [];
    let read = 0;
    const { u } = held(sent, { readView: async () => { read++; return { v: 1 }; } });
    for (const grants of [[g({ see_view: false })], [g({ paused: true })], [g({ status: "pending" })], []]) {
        assert.equal(await u.onState({ grants, view_held: false }), false);
    }
    assert.equal(await u.onState({ paused: true, grants: [g()], view_held: false }), false);
    assert.deepEqual([sent.length, read], [0, 0]);
});

test("a send still in flight blocks another, whatever the answers say", async () => {
    const sent = [];
    let release;
    // only the first send hangs: a second one (the fault) resolves, so the fault shows as a count, not as a hang
    const { u } = held(sent, { send: (b) => new Promise((resolve) => { sent.push(b); if (sent.length === 1) release = resolve; else resolve(); }) });
    const first = u.onState(answer());
    await new Promise((r) => setImmediate(r));
    assert.equal(sent.length, 1);
    assert.equal(await u.onState(answer()), false, "in flight");
    assert.equal(await u.onState(answer()), false, "still in flight");
    assert.equal(sent.length, 1);
    release();
    assert.equal(await first, true);
    assert.equal(await u.onState(answer()), true, "after it ended, a new answer that says none held sends again");
    assert.equal(sent.length, 2);
});

test("a locked page sends nothing, even when view_held is false; one that locks during the read does not send either", async () => {
    const sent = [];
    let locked = true;
    const { u } = held(sent, { isLocked: () => locked });
    assert.equal(await u.onState(answer()), false);
    assert.equal(sent.length, 0);
    locked = false;
    let lockDuringRead = false;
    const { u: v } = held(sent, { isLocked: () => locked, readDormant: async () => { if (lockDuringRead) locked = true; return 0; } });
    lockDuringRead = true;
    assert.equal(await v.onState(answer()), false, "locked between the check and the send");
    assert.equal(sent.length, 0);
    locked = false;
    lockDuringRead = false;
    assert.equal(await v.onState(answer()), true);
});

test("a failed send does not hide the answer: the same answer may try again", async () => {
    let n = 0;
    const sent = [];
    const { u } = held(sent, { send: async (b) => { if (++n === 1) throw new Error("net"); sent.push(b); } });
    const a = answer();
    assert.equal(await u.onState(a), false);
    assert.equal(await u.onState(a), true);
});

test("a view the server refused (409: no grant holds its dataset) is not sent again until it changes, whatever the answers say", async () => {
    let tries = 0;
    let current = { v: 1, focus: "b" };
    const sent = [];
    const refuse = async (b) => { tries += 1; if (b.view.focus === "b") throw Object.assign(new Error("no_view_grant"), { status: 409 }); sent.push(b); };
    const { u, clock } = held(sent, { send: refuse, readView: async () => current });
    assert.equal(await u.onState(answer()), false, "refused");
    assert.equal(tries, 1);
    assert.equal(await u.onState(answer()), false, "a new answer still saying none is held does not send the refused view again");
    clock.set(11 * 60 * 1000);
    assert.equal(await u.onState(answer({ view_held: true })), false, "nor does the 10-minute resend");
    assert.equal(tries, 1, "one request for the refused view, not one per poll");
    current = { v: 1, focus: "a" };
    assert.equal(await u.onState(answer()), true, "a changed view is sent");
    assert.equal(sent.length, 1);
});

test("a refused view is offered again when what its agents may see has changed, and only then", async () => {
    let tries = 0;
    let given = false;
    const sent = [];
    const { u } = held(sent, { send: async (b) => { tries += 1; if (!given) throw Object.assign(new Error("no_view_grant"), { status: 409 }); sent.push(b); } });
    const on = (version) => answer({ grants: [g({ version, page: "here" }), g({ id: "h", see_view: false, version: `h${version}` })] });
    await u.onState(on("1"));
    await u.onState({ ...on("1"), grants: [on("1").grants[0]] });
    assert.equal(tries, 1, "another agent's rights do not matter");
    given = true;
    await u.onState(on("2"));
    assert.equal(sent.length, 1, "the user gave the agent the open dataset: its view goes with the next answer");
});

test("a view that could not go yet asks to be offered again soon; a locked page and one that shares nothing do not", async () => {
    let asked = 0;
    const cases = { none: null, one: DATASET };
    let dataset = cases.none, locked = false, showing = false;
    const sent = [];
    const { u } = held(sent, { readDataset: () => dataset, isLocked: () => locked, cardShowing: () => showing, soon: () => { asked += 1; } });
    await u.onState(answer());
    assert.equal(asked, 1, "no dataset is open yet");
    [dataset, showing] = [cases.one, true];
    await u.onState(answer());
    assert.equal(asked, 2, "a card is being decided");
    [showing, locked] = [false, true];
    await u.onState(answer());
    assert.equal(asked, 2, "locked");
    locked = false;
    await u.onState(answer({ grants: [g({ see_view: false })] }));
    assert.equal(asked, 2, "no tick");
    await u.onState(answer());
    assert.deepEqual([sent.length, asked], [1, 2], "sent: nothing more to ask for");
});

// M2-CONTRACT 3h item 2: the page sends what is applied, with its page id and dataset, never while a card waits for an Open.
test("the reader and the dataset are required: there is no default that reads the address", () => {
    assert.throws(() => createViewUploader({ send: async () => {}, readDormant: async () => 0, readDataset: () => DATASET }), /required/);
    assert.throws(() => createViewUploader({ send: async () => {}, readDormant: async () => 0, readView: async () => ({ v: 1 }) }), /required/);
});

test("the body carries the page id (16 hex, the same for the whole load) and the dataset beside the view", async () => {
    const sent = [];
    const u = createViewUploader({ send: async (b) => sent.push(b), readView: async () => ({ v: 1, a: 1 }), readDataset: () => DATASET, readRecords: async () => [], readDormant: async () => 0 });
    await u.onState({ grants: [g()] });
    await u.onState({ grants: [g(), g({ id: "h" })] });
    assert.match(sent[0].page, /^[0-9a-f]{16}$/);
    assert.equal(sent[0].dataset, DATASET);
    assert.equal("dataset" in sent[0].view || "page" in sent[0].view, false);
    assert.match(newPageId(), /^[0-9a-f]{16}$/);
    assert.notEqual(newPageId(), newPageId());
});

test("nothing is read or sent while a link card or a set card is showing, or where no dataset is open and restored", async () => {
    const sent = [];
    let card = true;
    let dataset = DATASET;
    let read = 0;
    const u = createViewUploader({ send: async (b) => sent.push(b), readView: async () => { read++; return { v: 1 }; }, readDataset: () => dataset, cardShowing: () => card, readRecords: async () => [], readDormant: async () => 0 });
    assert.equal(await u.onState({ grants: [g()] }), false);
    card = false;
    dataset = null;
    assert.equal(await u.onState({ grants: [g()] }), false);
    assert.deepEqual([sent.length, read], [0, 0]);
    dataset = DATASET;
    assert.equal(await u.onState({ grants: [g()] }), true);
    card = true;
    assert.equal(await u.onState({ grants: [g(), g({ id: "h" })] }), false, "a card that opens after the first send holds the next one back");
    assert.equal(sent.length, 1);
});

test("a card that opens while the view is being read stops the send", async () => {
    const sent = [];
    let card = false;
    const u = createViewUploader({ send: async (b) => sent.push(b), readView: async () => ({ v: 1 }), readDataset: () => DATASET, cardShowing: () => card, readRecords: async () => [], readDormant: async () => { card = true; return 0; } });
    assert.equal(await u.onState({ grants: [g()] }), false);
    assert.equal(sent.length, 0);
});

test("a view is sent only while the dataset it was read on is the open one", async () => {
    for (const step of ["readView", "readRecords", "readDormant"]) {
        const sent = [];
        let open = DATASET;
        const parts = { readView: { v: 1 }, readRecords: [], readDormant: 0 };
        const reads = Object.fromEntries(Object.entries(parts).map(([name, value]) => [name, async () => { if (name === step) open = "other.zarr"; return value; }]));
        const u = createViewUploader({ readDataset: () => open, send: async (b) => { sent.push(b); }, ...reads });
        assert.equal(await u.onState({ grants: [g()] }), false, step);
        assert.deepEqual(sent, [], step);
        assert.equal(await u.onState({ grants: [g()] }), true, "the next answer sends what is open then");
        assert.equal(sent[0].dataset, "other.zarr");
    }
});

test('the body names the open plots that came from a drawing, and has no such key without one', () => {
    const view = { v: 1 };
    const drawn = { 'cell-plot-new': '0123456789abcdef', 'cell-plot-closed': 'fedcba9876543210' };
    assert.deepEqual(viewBody(view, ['cell-plot-a', 'cell-plot-new'], null, 0, PAGE, DATASET, drawn).drawn, { 'cell-plot-new': '0123456789abcdef' });
    assert.equal('drawn' in viewBody(view, ['cell-plot-a'], null, 0, PAGE, DATASET, drawn), false);
});

test("after another dataset was open the view goes again, also where it is the same as before", async () => {
    const sent = [];
    const { u } = held(sent);
    const on = answer({ view_held: true });      // another tab's view is held: the server's word alone would not ask for this one
    assert.equal(await u.onState(on), true);
    assert.equal(await u.onState(on), false);
    u.forget();
    assert.equal(await u.onState(on), true);
    assert.equal(sent.length, 2);
});

// The page of a guest of a share link (static/js/utils/guest.js): a dataset that is being read again is waited for, and the page says so.
// Run: `node --test annzarro/tests/js/guest-page.test.mjs`.
import assert from "node:assert/strict";
import test, { afterEach, beforeEach } from "node:test";
import { installGuestPage } from "../../../static/js/utils/guest.js";

const answer = (status, body = {}, headers = {}) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
const busy = () => answer(503, { reason: "busy", error: "The dataset is being read. Try again in a moment." }, { "Retry-After": "2" });

function page(answers) {
  const shown = new Map(), waits = [], asked = [];
  const doc = {
    getElementById: (id) => shown.get(id) || null,
    createElement: () => ({ setAttribute() {}, remove() { shown.delete(this.id); } }),
    querySelector: () => ({ insertAdjacentElement: (_, el) => shown.set(el.id, el) }),
  };
  const win = { document: doc, fetch: async (url) => { asked.push(url); return (answers.shift() || (() => answer(200)))(); } };
  globalThis.setTimeout = (done, ms) => { waits.push([ms, shown.has("share-busy")]); return real(done, 0); };
  installGuestPage(win);
  return { win, shown, waits, asked };
}
const real = globalThis.setTimeout;
beforeEach(() => { globalThis.setTimeout = real; });
afterEach(() => { globalThis.setTimeout = real; });

test("a dataset that is being read again is asked for until it is there, and the page says so from the second time on", async () => {
  const { win, shown, waits, asked } = page([busy, busy, busy]);
  assert.equal((await win.fetch("/api/v1/data/obs")).status, 200);
  assert.equal(asked.length, 4);
  assert.deepEqual(waits.map(([, said]) => said), [false, true, true]);
  assert.ok(waits.every(([ms], i) => ms >= 2000 && (i === 0 || ms >= waits[i - 1][0])), JSON.stringify(waits));
  assert.equal(shown.size, 0);
});

test("it is given up after more than a minute, and the answer is the server's", async () => {
  const { win, shown, waits } = page(Array(100).fill(busy));
  const reply = await win.fetch("/api/v1/data/obs");
  assert.equal(reply.status, 503);
  assert.equal((await reply.json()).reason, "busy");
  const whole = waits.reduce((sum, [ms]) => sum + ms, 0);
  assert.ok(whole > 65000 && whole < 100000, String(whole));
  assert.equal(shown.size, 0);
});

test("another 503 is not waited for, and a load nobody wants any more is not asked again", async () => {
  const other = page([() => answer(503, { reason: "read_busy" }, { "Retry-After": "2" })]);
  assert.equal((await other.win.fetch("/x")).status, 503);
  assert.deepEqual([other.asked.length, other.waits.length], [1, 0]);
  const gone = page([busy, busy]), stop = new AbortController();
  stop.abort();
  await assert.rejects(gone.win.fetch("/x", { signal: stop.signal }));
  assert.equal(gone.asked.length, 1);
  assert.equal(gone.shown.size, 0);
});

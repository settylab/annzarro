// What a row of the list of share links says about its use. Run: `node --test annzarro/tests/js/share-list.test.mjs`.
import assert from "node:assert/strict";
import test from "node:test";
import { usedText } from "../../../static/js/share-list.js";
import { whose } from "../../../static/js/admin/share-links.js";

const link = (more) => ({ state: "open", last: "2026-12-24", opened: 1, usage: { pages: 0, bytes: 0, days: [] }, ...more });

test("a row says how often a link was used and how much was sent, rounded", () => {
  assert.equal(usedText(link({ last: null, opened: 0 })), "Not opened yet");
  assert.equal(usedText(link({ last: null, opened: 0, state: "ended" })), "Never opened");
  assert.equal(usedText(link()), "Last used 2026-12-24 in 1 browser", "used, and not written yet");
  assert.equal(usedText(link({ usage: { pages: 1, bytes: 900, days: [] } })), "Last used 2026-12-24 in 1 browser \u00b7 Opened 1 time, less than 1 MB sent");
  assert.equal(usedText(link({ opened: 3, usage: { pages: 14, bytes: 38 * 1024 * 1024, days: [] } })), "Last used 2026-12-24 in 3 browsers \u00b7 Opened 14 times, 38 MB sent");
  assert.equal(usedText(link({ usage: null })), "Last used 2026-12-24 in 1 browser \u00b7 Usage is not known");
});

test("ending all links says whose they are", () => {
  assert.equal(whose([{ owner: "bob" }, { owner: "alice" }, { owner: "bob" }]), "alice (1), bob (2)");
});

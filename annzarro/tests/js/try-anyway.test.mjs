// The question before a plot nobody tested is drawn (static/js/utils/try-anyway.js; design-next/large-3d-083-amendment-1.md 2):
// every line of the prompt by exact equality, in order, the buttons by place of opening, and the rule that Try anyway is never the
// primary button nor the one that has focus.
//
// Run: `node --test annzarro/tests/js/try-anyway.test.mjs`
import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const js = p => pathToFileURL(path.resolve(__dirname, "../../../static/js", p)).href;
const { tryPrompt, tryLines } = await import(js("utils/try-anyway.js"));
const { emptyPageWhy, TESTED_MACHINE } = await import(js("utils/memory-guard.js"));

const NOT_FIT = { fits: false, hopeless: false, why: "needs ~12 GB; 4 GB free with 2 plots open" };
const HOPELESS = { fits: false, hopeless: true, doomed: true, binding: "buffers", why: "needs ~31 GB of browser buffers; this browser gives a page at most 16.6 GB", ceilings: null };
const CLOSE = "The tab may stop responding, or the browser may close it with every panel.";
const SAVED = "If it does, your next visit restores the panels and does not draw this plot until you choose.";
const day = new Date(Date.UTC(2026, 10, 3, 12)).getTime();
const dayText = new Date(day).toLocaleDateString("en-US", { month: "short", day: "numeric" });

test("the title, in 3D and in 2D", () => {
  assert.equal(tryPrompt({ n: 120000000, threeD: true }).title, "Try drawing 120,000,000 cells in 3D?");
  assert.equal(tryPrompt({ n: 250000000 }).title, "Try drawing 250,000,000 cells?");
});

test("the lines of a 3D plot above the largest tested, with a record, a refusal and no time estimate, in order", () => {
  const record = { "3d": { ok: { n: 90000000, at: day }, ended: { n: 110000000, at: day } }, "2d": { ok: null, ended: null } };
  const p = tryPrompt({ n: 120000000, threeD: true, result: NOT_FIT, estimate: null, record, cap: 20000000, autosave: true, from: "refusal" });
  assert.deepEqual(p.lines, [
    `Tested on this kind of machine up to 95.6M real cells and 350M synthetic points in 3D (${TESTED_MACHINE}); this plot has 120M.`,
    `This browser drew 90M cells in 3D on ${dayText}.`,
    `This browser's tab ended on ${dayText} while it tried 110M cells in 3D.`,
    "Memory estimate: it needs ~12 GB; 4 GB free with 2 plots open. The 3D figures are derived from the code, not measured.",
    "No time estimate is available.",
    "It is drawn opaque: opacity is not applied above 20M cells.",
    CLOSE, SAVED
  ]);
});

test("a hopeless check says what an empty page cannot hold; a plot that fits says the estimate is not measured", () => {
  const p = tryPrompt({ n: 250000000, result: HOPELESS, estimate: { seconds: 125, extrapolated: true }, autosave: false });
  assert.deepEqual(p.lines, [
    `Tested on this kind of machine up to 95.6M real cells and 700M synthetic points (${TESTED_MACHINE}); this plot has 250M.`,
    `Memory estimate: ${emptyPageWhy(HOPELESS, "250M points")}`,
    "Estimated time to draw: ~2 min. (extrapolated)",
    CLOSE,
    "Autosave is off: if it does, the panels open now are lost."
  ]);
  const fits = tryPrompt({ n: 1500000, threeD: true, result: { fits: true }, estimate: { seconds: 30 }, cap: 20000000 });
  assert.deepEqual(fits.lines, [
    "Memory estimate: it fits, but the estimate is not measured at this size.",
    "Estimated time to draw: ~30 s. (from 2D plots; 3D is not timed at this size)",
    CLOSE, SAVED
  ]);
});

test("no estimate at all, and a record that does not concern this size", () => {
  const record = { "2d": { ok: { n: 1000, at: day }, ended: { n: 400000000, at: day } }, "3d": { ok: null, ended: null } };
  const p = tryPrompt({ n: 300000000, result: null, estimate: null, record });
  assert.deepEqual(p.lines, [
    `Tested on this kind of machine up to 95.6M real cells and 700M synthetic points (${TESTED_MACHINE}); this plot has 300M.`,
    `This browser drew 1k cells on ${dayText}.`,
    "No memory estimate is available.",
    "No time estimate is available.",
    CLOSE, SAVED
  ]);        // the end at 400M is above this size: not said
});

test("the buttons by place of opening: a refusal of a 3D plot, of a 2D plot, the 3D toggle", () => {
  const keys = (p) => p.actions.map(a => `${a.key}${a.primary ? "*" : ""}`);
  assert.deepEqual(keys(tryPrompt({ n: 2e8, threeD: true, fit: 150, from: "refusal" })), ["show*", "subset", "3d-off", "try"]);
  assert.deepEqual(keys(tryPrompt({ n: 2e8, threeD: true, fit: 0, from: "refusal" })), ["subset*", "3d-off", "try"]);
  assert.deepEqual(keys(tryPrompt({ n: 3e8, fit: 90000000 })), ["show*", "subset", "try"]);
  assert.deepEqual(keys(tryPrompt({ n: 2e8, threeD: true, from: "toggle" })), ["stay*", "subset", "try"]);
  assert.deepEqual(tryPrompt({ n: 2e8, threeD: true, fit: 150000000 }).actions.map(a => a.label), ["Show 150,000,000 cells", "Subset…", "Turn 3D off", "Try anyway"]);
  assert.deepEqual(tryPrompt({ n: 2e8, threeD: true, from: "toggle" }).actions.map(a => a.label), ["Stay in 2D", "Subset…", "Try anyway"]);
});

test("Try anyway is never primary and never the button that has focus, whatever opens the question", () => {
  for (const o of [{ n: 2e8, threeD: true, fit: 150, from: "refusal" }, { n: 2e8, threeD: true, from: "toggle" }, { n: 3e8 }, { n: 3e8, fit: 5 },
    { n: 2e6, normal: true }, { n: 2e8, threeD: true, fit: 0 }]) {
    const p = tryPrompt(o);
    assert.notEqual(p.focus, "try", JSON.stringify(o));
    assert.equal(p.actions.find(a => a.key === "try").primary, false);
    assert.equal(p.actions.filter(a => a.primary).length, 1);
    assert.equal(p.focus, p.actions.find(a => a.primary).key);
  }
  assert.equal(tryPrompt({ n: 2e8, threeD: true, from: "toggle" }).focus, "stay");
});

test("a normal plot above the large-plot threshold: its own title and buttons, no tested or record lines", () => {
  const p = tryPrompt({ n: 3e6, normal: true, result: NOT_FIT, estimate: { seconds: 4 }, record: { "2d": { ok: { n: 5, at: day }, ended: null }, "3d": { ok: null, ended: null } } });
  assert.equal(p.title, "Try drawing 3,000,000 cells as a normal plot?");
  assert.deepEqual(p.lines, ["Memory estimate: it needs ~12 GB; 4 GB free with 2 plots open.", "Estimated time to draw: ~4 s. (from normal plots of 1M to 5M cells)", CLOSE, SAVED]);
  assert.deepEqual(p.actions.map(a => [a.key, a.label, a.primary]), [["keep-large", "Keep large-plot mode", true], ["subset", "Subset…", false], ["try", "Try anyway", false]]);
  assert.equal(p.focus, "keep-large");
});

test("a 3D plot above the line for 3D says so in the one question, so that one answer covers every gate", () => {
  const above = tryPrompt({ n: 120000000, threeD: true, ceiling: 100000000 }).lines;
  assert.ok(above.includes("3D plots above 100M cells are drawn only on request."), above);
  assert.ok(!tryPrompt({ n: 90000000, threeD: true, ceiling: 100000000 }).lines.some(l => /drawn only on request/.test(l)));
  assert.ok(!tryPrompt({ n: 120000000, ceiling: 100000000 }).lines.some(l => /drawn only on request/.test(l)), "2D: no such line");
  assert.ok(!tryPrompt({ n: 120000000, threeD: true }).lines.some(l => /drawn only on request/.test(l)), "no ceiling given");
});

test("tryLines is the prompt's body, and the panel's refusal leaves the memory line out where its own sentence says it", () => {
  const o = { n: 120000000, threeD: true, ceiling: 100000000, result: NOT_FIT, estimate: { seconds: 60, extrapolated: true } };
  assert.deepEqual(tryPrompt(o).lines, tryLines(o));
  const without = tryLines({ ...o, memory: false });
  assert.ok(!without.some(l => /^Memory estimate/.test(l)), without);
  assert.deepEqual(without, tryLines(o).filter(l => !/^Memory estimate/.test(l)));
});

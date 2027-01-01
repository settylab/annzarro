// The growth guard of a dataset switch and of the subset dialog (static/js/utils/growth-guard.js; design-next/subset-keep-growth-guard.md
// section 3): when it asks, what the one-click subsample is, which button leads, and the words. Pure: the memory verdict is a value the
// caller passes (nothing in memory-guard-ui.js is stubbed here).
//
// The thresholds are named constants, pending the operator: the ratio 2, the 200,000 cells the server shows unasked, a move into
// large-plot mode, and a memory warning or block.
//
// Run: `node --test annzarro/tests/js/growth-guard.test.mjs`.
import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const load = (rel) => import(pathToFileURL(path.resolve(__dirname, "../../../static/js", rel)).href);

const {
  GROWTH_RATIO, ASK_ABOVE_CELLS, MEMORY_ASKS, growthVerdict, subsampleSize, nearSize, SUBSAMPLE_FLOOR, primaryChoice, loadAllDisabled, loadAllTries,
  growthLines, growthWords, heavyLink, cellsAsk
} = await load("utils/growth-guard.js");

const DEFAULTS = { size: 100000, seed: 0, threshold: 200000 };
const LARGE = 1000000;
const ok = { verdict: "ok" };
const ask = (o) => growthVerdict({ before: 20000, after: 5000000, defaults: DEFAULTS, largeThreshold: LARGE, memory: ok, ...o });

test("the thresholds are named constants, as the design writes them", () => {
  assert.equal(GROWTH_RATIO, 2);
  assert.equal(ASK_ABOVE_CELLS, 200000, "what the server shows unasked when `defaults.threshold` is not known");
  assert.deepEqual([...MEMORY_ASKS], ["warn", "block"]);
});

test("the operator's case: 20,000 filtered cells to 5,000,000 asks, by growth and by the move into large-plot mode", () => {
  const v = ask({});
  assert.equal(v.ask, true);
  assert.deepEqual(v.triggers, ["ratio", "mode"]);
});

test("ratio alone: 2x and above the server's threshold asks; just under 2x, or at the threshold, does not", () => {
  const base = { largeThreshold: 1e9 };                       // no large-plot mode in play
  assert.deepEqual(ask({ ...base, before: 150000, after: 300000 }).triggers, ["ratio"], "exactly 2x, above 200,000");
  assert.equal(ask({ ...base, before: 150000, after: 299999 }).ask, false, "just under 2x");
  assert.equal(ask({ ...base, before: 100000, after: 200000 }).ask, false, "at the threshold: the server shows these unasked");
  assert.equal(ask({ ...base, before: 100000, after: 200001 }).ask, true, "one over it, and 2x");
  assert.equal(ask({ ...base, before: 1000, after: 150000 }).ask, false, "far over 2x but below the threshold: the server shows everything itself");
});

test("mode alone: a move into large-plot mode asks even under 2x; a move inside either mode does not", () => {
  const base = { defaults: { ...DEFAULTS, threshold: 200000 } };
  const into = ask({ ...base, before: 900000, after: 1100000 });
  assert.deepEqual(into.triggers, ["mode"]);
  assert.equal(ask({ ...base, before: LARGE, after: 1100000 }).ask, true, "before at the threshold is still regular: the plot goes large above it");
  assert.equal(ask({ ...base, before: 1100000, after: 1400000 }).ask, false, "large to large, under 2x");
  assert.equal(ask({ ...base, before: 400000, after: 900000 }).triggers.includes("mode"), false, "regular to regular");
});

test("memory alone: a warn or a block asks; ok does not; it still needs more than the server's threshold", () => {
  const base = { before: 400000, after: 500000, largeThreshold: LARGE };      // under 2x, regular mode
  assert.equal(ask({ ...base, memory: ok }).ask, false);
  assert.deepEqual(ask({ ...base, memory: { verdict: "warn", why: "x" } }).triggers, ["memory"]);
  assert.deepEqual(ask({ ...base, memory: { verdict: "block", why: "x" } }).triggers, ["memory"]);
  assert.equal(ask({ before: 50000, after: 150000, memory: { verdict: "block" } }).ask, false, "below 200,000: never asks");
});

test("it never asks for a first load, an explicit size, or a part step's null before", () => {
  assert.equal(ask({ before: null }).ask, false);
  assert.equal(ask({ before: undefined }).ask, false);
  assert.equal(ask({ explicit: true }).ask, false, "a size the user just chose as a number");
  assert.equal(ask({ before: null, memory: { verdict: "block" } }).ask, false);
});

test("`skip` (Don't ask again) suppresses the ratio trigger only", () => {
  const ratioOnly = ask({ largeThreshold: 1e9, before: 150000, after: 400000, skip: true });
  assert.equal(ratioOnly.ask, false);
  assert.equal(ask({ skip: true }).ask, true, "the move into large-plot mode still asks");
  assert.deepEqual(ask({ skip: true }).triggers, ["mode"]);
  assert.deepEqual(ask({ largeThreshold: 1e9, before: 400000, after: 500000, memory: { verdict: "warn" }, skip: true }).triggers, ["memory"]);
});

test("the server's threshold is the line when known; the constant when not", () => {
  assert.equal(growthVerdict({ before: 100000, after: 250000, largeThreshold: 1e9, defaults: { threshold: 300000 }, memory: ok }).ask, false);
  assert.equal(growthVerdict({ before: 100000, after: 250000, largeThreshold: 1e9, defaults: null, memory: ok }).ask, true, "250,000 is above the 200,000 constant");
  assert.equal(growthVerdict({ before: 100000, after: 190000, largeThreshold: 1e9, defaults: {}, memory: ok }).ask, false);
});

test("nearSize: the smallest 1-2-5 number at or above the cells seen now, never below the floor", () => {
  assert.equal(SUBSAMPLE_FLOOR, 1000);
  assert.deepEqual([8090, 3000, 20000, 1200, 1000, 50, 0, 999999].map(nearSize), [10000, 5000, 20000, 2000, 1000, 1000, 1000, 1000000]);
});

test("the subsample: the kept number, else the round size near the cells seen now, else the default size; capped; the first below `after` wins", () => {
  const common = { defaults: DEFAULTS, largeThreshold: LARGE, maxCells: Infinity, eligible: 5000000, after: 5000000 };
  assert.equal(subsampleSize({ ...common, before: 20000, kept: undefined }), 20000, "20,000 seen: as many (was the server's default size, 100,000)");
  assert.equal(subsampleSize({ ...common, before: 300000, kept: undefined }), 500000, "300,000 seen: the round size above it (was 300,000)");
  assert.equal(subsampleSize({ ...common, before: 20000, kept: 50000 }), 50000, "a number kept by hand");
  assert.equal(subsampleSize({ ...common, before: 20000, kept: "all" }), 20000, "all is not a number to subsample to (was the default size)");
  assert.equal(subsampleSize({ ...common, before: 3000000, kept: undefined }), LARGE, "never past the large-plot threshold");
  assert.equal(subsampleSize({ ...common, before: 20000, kept: 400000, maxCells: 250000 }), 250000, "never past what memory lets through");
  assert.equal(subsampleSize({ ...common, before: 20000, kept: 400000, eligible: 150000 }), 150000, "never more than the cells that pass the filter");
});

test("the subsample, the reported cases (amendment 1)", () => {
  const BIG = 95624334;
  const row = (o) => subsampleSize({ largeThreshold: 1000000, maxCells: Infinity, ...o });
  assert.equal(row({ before: 8090, after: 1000000, eligible: BIG, kept: undefined, defaults: { size: 1000000 } }), 10000, "the report: the server's size is the question, a smaller one is offered");
  assert.equal(row({ before: 8090, after: 1000000, eligible: BIG, kept: 1000000, defaults: { size: 100000 } }), 10000, "a kept size that is not below `after` drops out");
  assert.equal(row({ before: 50, after: 1000000, eligible: BIG, kept: undefined, defaults: { size: 1000000 } }), 1000, "a tiny count offers the floor");
  assert.equal(row({ before: 100000, after: BIG, eligible: BIG, kept: 50000, defaults: { size: 100000 } }), 50000, "kept first");
  assert.equal(row({ before: 100000, after: BIG, eligible: BIG, kept: undefined, defaults: { size: 100000 } }), 100000);
  assert.equal(row({ before: 900000, after: 1200000, eligible: 1200000, kept: "all", defaults: { size: 100000 } }), 1000000, "just under `after`: a regular plot");
  assert.equal(row({ before: 300000, after: 450000, eligible: 450000, kept: "all", defaults: { size: 100000 } }), 100000, "near (500,000) is not below `after`: the default size");
  assert.equal(row({ before: 8090, after: 1000000, eligible: BIG, kept: undefined, defaults: { size: 1000000 }, maxCells: 4000 }), 4000, "the memory cap");
  assert.equal(row({ before: 8090, after: 300000, eligible: 9000, kept: "all", defaults: { size: 100000 } }), 9000, "the cap by eligible");
  assert.equal(row({ before: 8090, after: 9000, eligible: 9000, kept: "all", defaults: { size: 100000 } }), null, "nothing smaller than loading all");
  assert.equal(row({ before: 8090, after: 1000000, eligible: BIG, kept: undefined, defaults: { size: 1000000 }, maxCells: 0 }), null, "nothing fits");
});

test("no subsample is offered when it would not be smaller, or nothing fits", () => {
  const common = { defaults: DEFAULTS, largeThreshold: LARGE, maxCells: Infinity, before: 20000 };
  assert.equal(subsampleSize({ ...common, eligible: 20000, after: 20000, kept: undefined }), null, "every candidate is capped to what loads all (was: 90,000 cells seen at 20,000, now a smaller round size is offered)");
  assert.equal(subsampleSize({ ...common, eligible: 5e6, after: 5e6, kept: undefined, maxCells: 0 }), null, "maxSubsetCells is 0");
});

test("the primary button: Load all for a regular plot with memory ok; else the subsample; a memory block disables Load all", () => {
  assert.equal(primaryChoice({ after: 600000, largeThreshold: LARGE, memory: ok, subsample: 100000 }), "all");
  assert.equal(primaryChoice({ after: 5000000, largeThreshold: LARGE, memory: ok, subsample: 100000 }), "subsample", "a large plot");
  assert.equal(primaryChoice({ after: 600000, largeThreshold: LARGE, memory: { verdict: "warn" }, subsample: 100000 }), "subsample");
  assert.equal(primaryChoice({ after: 5000000, largeThreshold: LARGE, memory: ok, subsample: null }), "all", "no subsample to lead with");
  assert.equal(loadAllDisabled({ verdict: "block" }), true);
  assert.equal(loadAllDisabled({ verdict: "warn" }), false);
  assert.equal(loadAllDisabled(ok), false);
  assert.equal(loadAllDisabled(undefined), false);
});

test("the message lines, in order, each only when true", () => {
  const full = growthLines({
    name: "Bone marrow", before: 20000, after: 5000000, largeThreshold: LARGE,
    losses: ["No column 'batch' here."], estimate: { seconds: 14, extrapolated: true },
    memory: { verdict: "warn", why: "about 2.1 GB of browser buffers are over the budget" }
  });
  assert.deepEqual(full, [
    "Bone marrow would show 5,000,000 cells; you see 20,000 now.",
    "No column 'batch' here.",
    "Estimated time to draw: ~15 s. (extrapolated)",
    "Above 1M points Cell Plots use large-plot mode: no table filters or extra hover columns.",
    "5,000,000 cells may not fit: about 2.1 GB of browser buffers are over the budget."
  ]);
  // 3D: the line appears exactly when a 3D plot is open and the cells are above what 3D draws
  const withThreeD = (threeD) => growthLines({ name: "B", before: 1000, after: 120e6, largeThreshold: LARGE, estimate: null, memory: ok, threeD });
  const line3d = "3D Cell Plots above 100M cells are drawn only on request: each asks first.";
  assert.ok(withThreeD({ open: true, max: 100e6 }).includes(line3d));
  assert.ok(!withThreeD({ open: false, max: 100e6 }).includes(line3d));
  assert.ok(!withThreeD(null).includes(line3d));
  assert.ok(!growthLines({ name: "B", before: 1000, after: 100e6, largeThreshold: LARGE, estimate: null, memory: ok, threeD: { open: true, max: 100e6 } }).includes(line3d));
  const plain = growthLines({ name: "B", before: 400000, after: 900000, largeThreshold: LARGE, losses: [], estimate: { seconds: 0.4, extrapolated: false }, memory: ok });
  assert.deepEqual(plain, ["B would show 900,000 cells; you see 400,000 now.", "Estimated time to draw: <1 s."]);
  const blocked = growthLines({ name: "B", before: 1000, after: 9e6, largeThreshold: LARGE, losses: [], estimate: null,
    memory: { verdict: "block", why: "x", refusal: "X. Load the subsample instead." } });
  assert.equal(blocked.at(-1), "X. Load the subsample instead.", "a block says the guard's own sentence");
  assert.ok(!blocked.some((l) => l.startsWith("Estimated")), "no estimate, no line");
});

test("the words of the question: switch buttons, dialog buttons, the tick box", () => {
  const w = growthWords({ after: 5000000, subsample: 100000, oldName: "Marrow" });
  assert.equal(w.title, "Load 5,000,000 cells?");
  assert.equal(w.loadAll, "Load all 5,000,000 cells");
  assert.equal(w.loadSubsample, "Load 100,000 cells");
  assert.equal(w.stay, "Stay on Marrow");
  assert.equal(w.dialogSubsample, "Load 100,000 instead");
  assert.equal(w.tick, "Don't ask again in this session");
  assert.match(w.subsampleTitle, /reproducible random subset; change it any time from the subset badge/);
  assert.equal(growthWords({ after: 9, subsample: null, oldName: "x" }).loadSubsample, null, "no subsample, no button");
});

test("a server's own sample size is not 'all': the buttons and the first line say so (amendment 1)", () => {
  const w = growthWords({ after: 1000000, total: 95624334, subsample: 10000, oldName: "Marrow" });
  assert.equal(w.loadAll, "Load 1,000,000 cells");
  assert.equal(w.loadSubsample, "Load 10,000 cells");
  assert.equal(growthWords({ after: 2000, total: 2000, subsample: null, oldName: "x" }).loadAll, "Load all 2,000 cells");
  const lines = growthLines({ name: "B", before: 8090, after: 1000000, total: 95624334, largeThreshold: LARGE, losses: [], estimate: null, memory: ok });
  assert.equal(lines[0], "B would show 1,000,000 of 95,624,334 cells; you see 8,090 now.");
  assert.equal(growthLines({ name: "B", before: 8090, after: 2000, total: 2000, largeThreshold: LARGE, losses: [], estimate: null, memory: ok })[0], "B would show 2,000 cells; you see 8,090 now.");
});

test("a memory block is a try: loadAllTries is the predicate loadAllDisabled was, and the question says what trying risks", () => {
  const block = { verdict: "block", why: "x", refusal: "X. Load the subsample instead." };
  assert.equal(loadAllTries(block), true);
  assert.equal(loadAllTries({ verdict: "warn" }), false);
  assert.equal(loadAllTries(undefined), false);
  assert.equal(loadAllTries(block), loadAllDisabled(block));
  const base = { name: "B", before: 1000, after: 9e6, largeThreshold: LARGE, estimate: null, memory: block };
  const plain = growthLines(base);
  const risk = growthLines({ ...base, tryAutosave: true });
  assert.deepEqual(risk.slice(0, plain.length), plain);
  assert.deepEqual(risk.slice(plain.length), ["The tab may stop responding, or the browser may close it with every panel.",
    "If it does, your next visit restores the panels and does not draw this plot until you choose."]);
  assert.equal(growthLines({ ...base, tryAutosave: false }).at(-1), "Autosave is off: if it does, the panels open now are lost.");
  // no block: no risk lines, whatever is said about autosave
  assert.deepEqual(growthLines({ ...base, memory: { verdict: "warn", why: "w" }, tryAutosave: true }).slice(-1), ["9,000,000 cells may not fit: w."]);
});

test("every cell of a view: asked as a switch over an open dataset, as a heavy link with none, and more readily for a dataset only now chosen", () => {
  const of = (o) => cellsAsk({ before: null, after: 300000, defaults: DEFAULTS, largeThreshold: LARGE, memory: ok, ...o });
  assert.equal(of({}), false, "the view's own dataset, below a large plot: opened as it was saved");
  assert.equal(of({ picked: true }), true, "chosen just now: three times what the server would open");
  assert.equal(of({ picked: true, after: 200000 }), false, "what the server opens whole is not asked about");
  assert.equal(of({ picked: true, skip: true }), false, "\"Don't ask again in this session\"");
  assert.equal(of({ picked: true, skip: true, after: 1200000 }), true, "but for a large plot");
  assert.equal(of({ picked: true, defaults: { threshold: 200000 } }), true, "how large the server's part is, is not known");
  assert.equal(of({ before: 250000, picked: true }), ask({ before: 250000, after: 300000 }).ask);
  assert.equal(of({ before: 50000 }), true);
  // a part that is larger than a plot can be before it is a large one: the growth from it is none, the large plot is one all the same
  const odd = { largeThreshold: 50000, defaults: { size: 100000, threshold: 110000 }, after: 120000 };
  assert.equal(growthVerdict({ before: 100000, memory: ok, ...odd }).ask, false);
  assert.equal(of({ picked: true, ...odd }), true);
  // whatever asks for a view's own dataset asks for one that was chosen
  for (const after of [1000, 120000, 250000, 2e6]) for (const size of [undefined, 1000, 100000, 3e6]) for (const threshold of [500, 200000]) {
    for (const largeThreshold of [500, 50000, LARGE]) for (const verdict of ["ok", "warn", "block"]) {
      const o = { after, defaults: { size, threshold }, largeThreshold, memory: { verdict } };
      if (heavyLink({ cells: after, ...o }).heavy) assert.equal(of({ ...o, picked: true }), true, JSON.stringify(o));
    }
  }
});

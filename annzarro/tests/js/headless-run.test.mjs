// The driver of a headless run (static/js/app/headless-run.js), with the page's functions stood in for: a computation that waits for the
// user's go-ahead ends its plot as `question` when the caller says so (and the run goes on), and the record keeps the export's draw
// count apart from the inspect facts of the plot.
//
// Run: `node --test annzarro/tests/js/headless-run.test.mjs`.
import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const { createRun } = await import(pathToFileURL(path.resolve(__dirname, "../../../static/js/app/headless-run.js")).href);

const FACTS = { coverage: { shown: 3, total: 9 }, notices: [{ kind: "ask" }], rect: [0, 0, 10, 10], drawn: { points: 3, traces: 1 }, inputs: [], problems: [] };

/** A page where the plot "b" waits for the user's go-ahead: `settled` answers that only when it is told `asksEnd`, else it never ends. */
function pageOf(calls) {
  return {
    open: async () => ({ status: "success", plots: [{ id: "a" }, { id: "b" }, { id: "c" }] }),
    settled: async ([id], opts) => {
      calls.push({ id, ...opts });
      if (id === "b") return opts.asksEnd ? { ok: true, panels: { b: { state: "question", message: "This will take about 1 second." } } } : { ok: false, waiting: [{ panel: "b", why: "awaiting" }] };
      return { ok: true, panels: { [id]: { state: "ready", message: "" } } };
    },
    sizeOf: () => ({}),
    stage: () => ({ status: "success" }),
    unstage: async () => ({ status: "success" }),
    clearCache: () => {},
    exportPanel: async () => ({ png: "data:image/png;base64,AAAA", drawn: "twice", why: "a late resize" }),
    inspect: ([id]) => ({ [id]: FACTS }),
  };
}

test("with asksEnd a computation that waits for a go-ahead ends its plot as a question and the run goes on", async () => {
  const calls = [];
  const run = createRun(pageOf(calls));
  const result = await run({ doc: 1 }, { formats: ["png"], timeoutMs: 5000, asksEnd: true });
  assert.equal(result.status, "success");
  assert.deepEqual(result.panels.map((p) => [p.panel, p.state, p.ok]), [["a", "ready", true], ["b", "question", false], ["c", "ready", true]]);
  assert.equal(result.panels[1].reason, "This will take about 1 second.", "the app's words");
  assert.ok(calls.every((c) => c.asksEnd === true), "every wait was told");
});

test("without asksEnd the run waits as before and ends as a timeout (export is unchanged)", async () => {
  const calls = [];
  const result = await createRun(pageOf(calls))({ doc: 1 }, { formats: ["png"], timeoutMs: 5000 });
  assert.equal(result.status, "timeout");
  assert.equal(result.timeout.panel, "b");
  assert.ok(calls.every((c) => c.asksEnd === false));
});

test("the record keeps the export's draw count under its own name and the plot's facts under theirs", async () => {
  const result = await createRun(pageOf([]))({ doc: 1 }, { formats: ["png"], timeoutMs: 5000, asksEnd: true });
  const [a, b] = result.panels;
  assert.equal(a.exportDraws, "twice");
  assert.deepEqual(a.drawn, FACTS.drawn, "`drawn` is the inspect facts object, not the count");
  assert.deepEqual([a.notices, a.rect, a.inputs, a.problems], [FACTS.notices, FACTS.rect, FACTS.inputs, FACTS.problems]);
  assert.equal(b.exportDraws, null);
  assert.deepEqual(b.drawn, FACTS.drawn, "a plot that ended as a question still carries what it stated");
});

/** Undo, Redo, Back and Forward: a step that lands while the entry before it is still being drawn does not wait for that one's cells (app/history-apply.js). */
import test from "node:test";
import assert from "node:assert/strict";

globalThis.window = globalThis;
globalThis.location = new URL("http://127.0.0.1:1/?dataset_path=d");
globalThis.addEventListener = () => {};
globalThis.history = { state: null };
const load = (path) => import(`../../../static/js/${path}`);
const { createHistoryApplier } = await load("app/history-apply.js");
const { PanelManager } = await load("panel-manager.js");
const { SessionManager } = await load("session-manager.js");
const { DataManager } = await load("data-manager.js");
const { DatasetState } = await load("utils/dataset-state.js");
const { drawnNow, undrawn, toldFor, undrawnWhereLoading, isDrawnForNow } = await load("app/drawn-for.js");
const { beginLoad, newController, abortAllLoads } = await load("utils/load-scope.js");

const held = () => { let open, fail; const promise = new Promise((yes, no) => { open = yes; fail = no; }); return { promise, open, fail }; };
const turn = () => new Promise((resolve) => { setTimeout(resolve, 5); });
const A = "cell-plot-a", B = "cell-plot-b";
const view = (a, b, more = {}) => ({ subset: null, constants: {}, layout: { hierarchy: [{ type: "split", children: [{ type: "tile", id: A }, { type: "tile", id: B }] }], panelConfigs: { [A]: { pointSize: a }, [B]: { pointSize: b } } }, ...more });

/** A page of two plots; `address` is the entry it stands on, and what it asks for is noted in `log`. */
function page(t, start) {
  const own = { screen: structuredClone(start), address: null, again: false, log: [], holds: 0, draws: {}, links: null, ended: 0, warned: 0, cells: 1, panels: {} };
  const put = (id, config) => { own.screen.layout.panelConfigs[id] = { ...config }; delete own.screen.layout.panelConfigs[id].id; };
  const fake = (object, name, act) => t.mock.method(object, name, act);
  const build = (id) => { own.panels[id] = drawnNow({ getId: () => id }); };
  /** The panels built, in order, with their size. */
  own.drawn = () => own.log.filter((what) => what.startsWith("cell"));
  fake(DataManager, "getDatasetGeneration", () => own.cells);
  fake(PanelManager, "getPanel", (id) => own.panels[id]);
  [A, B].forEach(build);
  fake(console, "warn", () => { own.warned += 1; });
  fake(DatasetState, "get", () => ({ status: "open" }));
  fake(DataManager, "getSubset", () => ({ subset: null, datasetPath: "d" }));
  fake(DataManager, "setFocusedCell", (cell) => { own.screen.constants.focusedCell = cell; });
  fake(SessionManager, "captureView", () => structuredClone(own.screen));
  fake(SessionManager, "beginRestore", () => { own.holds += 1; });
  fake(SessionManager, "endRestore", () => { own.holds -= 1; });
  fake(SessionManager, "makeRoom", () => {});
  fake(PanelManager, "getActivePanels", () => []);
  fake(PanelManager, "ensureWelcomeFallback", () => {});
  fake(PanelManager, "updateSourcePanelSelection", () => {});
  fake(PanelManager, "replacePanel", (id, config) => { put(id, config); build(id); own.log.push(`${id} ${config.pointSize}`); return own.draws[config.pointSize]?.promise ?? Promise.resolve(true); });
  fake(PanelManager, "restoreLayout", (layout, { keep = [] } = {}) => { own.screen.layout = structuredClone(layout); [A, B].filter((id) => !keep.includes(id)).forEach(build); own.log.push(`layout, kept ${keep.length}`); return own.draws.layout?.promise ?? Promise.resolve(); });
  const applier = createHistoryApplier({
    parseLink: async () => ({ datasetPath: "d", view: structuredClone(own.address) }), openPath: () => "d", labelOf: (path) => path,
    applyLink: (link) => { own.log.push("link"); return own.links.promise.then(() => { if (!own.ended) own.screen = structuredClone(link.view); return { status: "success" }; }); },
    applyConstants: async ({ focusedCell }, _path, _own, still) => { own.log.push(`look up ${focusedCell}`); await own.draws.cell.promise; if (still()) DataManager.setFocusedCell(focusedCell); },
    adoptStyle: () => {}, reconcileClosed: () => own.log.push("closed panels"), noDataView: () => false, isLoadingDataset: () => false, endDatasetLoad: () => {},
    supersedeLoads: () => { own.ended += 1; }, again: () => own.again,
  });
  /** The loop of app/view-history.js. */
  own.step = async (address) => {
    own.address = address;
    let left;
    do { own.again = false; left = await applier.apply(); } while (own.again);
    return left;
  };
  own.land = (address) => { own.address = address; own.again = true; applier.overtake(); };
  own.applier = applier;
  return own;
}
const sizes = (own) => [A, B].map((id) => own.screen.layout.panelConfigs[id].pointSize);

test("the later view stands at once, the cells of the one before still out; the step ends once they are in", async (t) => {
  const own = page(t, view(1, 1));
  own.draws[5] = held();
  let ended = false;
  const step = own.step(view(5, 1)).then((left) => { ended = true; return left; });
  await turn();
  own.land(view(1, 1));
  await turn();
  assert.deepEqual(sizes(own), [1, 1], "the later view");
  assert.deepEqual(own.drawn(), [`${A} 5`, `${A} 1`]);
  assert.equal(ended, false, "a plot kept from the view left may still draw: what it fills in is no change of the user's");
  own.draws[5].open(true);
  assert.equal(await step, null);
  assert.equal(own.holds, 0, "each hold is given back once");
  assert.equal(own.ended, 0, "no load of the page was ended");
});

test("a plot alike in both views is not drawn again: it reads on", async (t) => {
  const own = page(t, view(1, 1));
  own.draws[5] = own.draws[6] = held();
  const step = own.step(view(5, 6));
  await turn();
  own.land(view(1, 6));
  await turn();
  assert.deepEqual(own.drawn(), [`${A} 5`, `${B} 6`, `${A} 1`]);
  own.draws[5].open(true);
  await step;
  assert.deepEqual(sizes(own), [1, 6]);
});

test("the view left behind does nothing more: no closed panels, no second building, and its failure counts for nothing", async (t) => {
  const own = page(t, view(1, 1));
  own.draws[5] = held();
  const step = own.step(view(5, 1));
  await turn();
  own.land(view(1, 1));
  await turn();
  const after = own.log.length;
  own.draws[5].fail(new Error("ended"));
  assert.equal(await step, null);
  assert.equal(own.log.length, after);
});

test("a failure as another step lands is that step's to forget; one with no other step is told", async (t) => {
  const own = page(t, view(1, 1));
  t.mock.method(PanelManager, "replacePanel", async (id, config) => {
    if (config.pointSize !== 5) { own.screen.layout.panelConfigs[id] = { pointSize: config.pointSize }; return true; }
    if (own.next) own.land(own.next);
    throw new Error("not drawn");
  });
  own.next = view(2, 1);
  assert.equal(await own.step(view(5, 1)), null);
  assert.deepEqual(sizes(own), [2, 1]);
  own.next = null;
  await assert.rejects(own.step(view(5, 1)), /not drawn/);
  assert.equal(own.holds, 0);
});

test("a view that opens as a link does is ended with its loads", async (t) => {
  const own = page(t, view(1, 1));
  own.links = held();
  const step = own.step(view(1, 1, { subset: { spec: { kind: "sample", n: 10 } } }));
  await turn();
  assert.deepEqual(own.log, ["link"]);
  own.land(view(1, 2));
  await turn();
  assert.equal(own.ended, 1);
  assert.deepEqual(own.drawn(), [`${B} 2`], "the plot that is right already is kept");
  assert.deepEqual(sizes(own), [1, 2]);
  own.links.open();
  assert.equal(await step, null);
});

test("a panel whose load was ended is built anew by the next step, the others are kept; then it is kept too", async (t) => {
  const own = page(t, view(1, 1));
  undrawn([own.panels[B]]);
  await own.step(view(2, 1));
  assert.deepEqual(own.drawn(), [`${A} 2`, `${B} 1`]);
  await own.step(view(3, 1));
  assert.deepEqual(own.drawn(), [`${A} 2`, `${B} 1`, `${A} 3`]);
});

test("a panel whose load was ended is built anew by a step that only closes the other one, too", async (t) => {
  const own = page(t, view(1, 1)), alone = view(1, 1);
  alone.layout = { hierarchy: [{ type: "tile", id: A }], panelConfigs: { [A]: { pointSize: 1 } } };
  t.mock.method(PanelManager, "applyLayoutStep", (step, layout) => { own.screen.layout = structuredClone(layout); own.log.push(`${step.op} ${step.id}`); return Promise.resolve(true); });
  undrawn([own.panels[A]]);
  await own.step(alone);
  assert.deepEqual(own.log.filter((what) => what !== "closed panels"), [`close ${B}`, `${A} 1`]);
});

test("a load ended before a step that is itself overtaken in its cell's look-up: the next one still builds that panel anew", async (t) => {
  const mine = view(1, 1, { constants: { focusedCell: "mine" } }), own = page(t, mine);
  own.draws.cell = held();
  undrawn([own.panels[A]]);
  const step = own.step(view(1, 1, { constants: { focusedCell: "theirs" } }));
  await turn();
  own.land(mine);
  await step;
  assert.deepEqual(own.drawn(), [`${A} 1`]);
});

test("a view with other cells left once its cells are in and before its panels: the next one, on those cells, keeps no panel drawn on the old ones", async (t) => {
  const own = page(t, view(1, 1)), ten = { n: 10, seed: 1, part: 0 };
  let shown = null;
  t.mock.method(DataManager, "getSubset", () => ({ subset: shown, datasetPath: "d" }));
  own.links = held();
  const step = own.step(view(2, 1, { subset: ten }));
  await turn();
  shown = ten;            // the new cells are in; the panels are the old ones still
  own.cells += 1;
  own.land(view(1, 1, { subset: ten }));
  await step;
  assert.deepEqual(own.drawn(), [`${A} 1`, `${B} 1`]);
});

test("a round of notices: told to its end, the panels show the cells it began with; one that failed, one cut off and one of older cells do not", (t) => {
  let cells = 1;
  t.mock.method(DataManager, "getDatasetGeneration", () => cells);
  const [a, b] = [A, B].map((id) => drawnNow({ getId: () => id }));
  cells = 2;
  assert.deepEqual([a, b].map(isDrawnForNow), [false, false], "other cells");
  toldFor([a, b])([{ id: A, ok: true }, { id: B, ok: false }]);
  assert.deepEqual([a, b].map(isDrawnForNow), [true, false]);
  toldFor([a, b])([]);
  assert.deepEqual([a, b].map(isDrawnForNow), [true, false], "not told: as before");
  const told = toldFor([a, b]);
  cells = 3;
  told([{ id: A, ok: true }]);
  assert.deepEqual([a, b].map(isDrawnForNow), [false, false], "the cells changed while they were told");
});

test("every load ended: the panels that had one are marked, all of them where a load names no panel", (t) => {
  t.mock.method(DataManager, "getDatasetGeneration", () => 1);
  const [a, b] = [A, B].map((id) => ({ getId: () => id })), hosts = { [A]: {}, [B]: {} };
  const dom = globalThis.document ??= {};
  dom.querySelector = (selector) => { const id = [A, B].find((one) => selector.includes(one)); return { contains: (host) => host === hosts[id] }; };
  [a, b].forEach((panel) => drawnNow(panel));
  beginLoad(hosts[A]);
  undrawnWhereLoading([a, b]);
  abortAllLoads("a step");
  assert.deepEqual([a, b].map(isDrawnForNow), [false, true]);
  drawnNow(a);
  undrawnWhereLoading([a, b]);
  assert.deepEqual([a, b].map(isDrawnForNow), [true, true], "none runs");
  newController();
  undrawnWhereLoading([a, b]);
  abortAllLoads("a step");
  assert.deepEqual([a, b].map(isDrawnForNow), [false, false]);
});

test("a cell still looked up for the view left is not set later, not even once the later step has ended", async (t) => {
  const own = page(t, view(1, 1, { constants: { focusedCell: "mine" } }));
  own.draws.cell = held();
  const step = own.step(view(1, 1, { constants: { focusedCell: "theirs" } }));
  await turn();
  own.land(view(1, 1, { constants: { focusedCell: "mine" } }));
  await step;
  assert.equal(own.screen.constants.focusedCell, "mine", "the later step has ended, the look-up has not");
  own.draws.cell.open();
  await turn();
  assert.equal(own.screen.constants.focusedCell, "mine");
  assert.equal(own.holds, 0);
});

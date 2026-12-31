import { test } from "node:test";
import assert from "node:assert/strict";
import { diffViews, changeText, STATUS_WORDS } from "../../../static/js/utils/view-diff.js";
import "../../../static/js/panels/registrations.js";

const umap = (c) => ({ type: "obsm", key: "X_umap", column: String(c) });
const plot = (extra = {}) => ({ x: umap(0), y: umap(1), z: null, color: { type: "obs", key: "cell_type", column: "" },
  autoPointSize: true, colorScale: "Portland", ...extra });
// a view with these tiles open and these configs; `closed` ids have settings and no tile
const view = ({ open = {}, closed = {}, constants, subset, extra = {} } = {}) => {
  const view = { v: 2, layout: { v: 1, hierarchy: Object.keys(open).map(id => ({ type: "tile", id })), controlState: {},
    panelConfigs: { ...open, ...closed } }, ...extra };
  if (constants) view.constants = constants;
  if (subset !== undefined) view.subset = subset;
  return view;
};
const side = (v, dataset = "a.zarr") => ({ dataset, view: v });
const status = (diff, id) => (diff.panels.find(p => p.id === id) || {}).status;

test("status words are the design's", () => {
  assert.deepEqual(STATUS_WORDS, { new: "New", changed: "Changed", unchanged: "Unchanged", closed: "Closed by this" });
});

test("the same view changes nothing", () => {
  const v = view({ open: { "cell-plot-1": plot() } });
  const d = diffViews(side(v), side(JSON.parse(JSON.stringify(v))));
  assert.equal(d.same, true);
  assert.equal(status(d, "cell-plot-1"), "unchanged");
  assert.deepEqual(d.counts, { new: 0, changed: 0, unchanged: 1, closed: 0, arrivesClosed: 0 });
  assert.equal(d.dataset, null);
  assert.deepEqual(d.view, []);
});

test("New, Changed, Unchanged and Closed by this, with old and new values", () => {
  const before = view({ open: { "cell-plot-1": plot(), "cell-plot-2": plot(), "gene-plot-3": plot() } });
  const after = view({ open: { "cell-plot-1": plot(), "cell-plot-2": plot({ colorScale: "Viridis" }), "cell-table-9": { title: "T" } } });
  const d = diffViews(side(before), side(after));
  assert.equal(status(d, "cell-plot-1"), "unchanged");
  assert.equal(status(d, "cell-plot-2"), "changed");
  assert.equal(status(d, "cell-table-9"), "new");
  assert.equal(status(d, "gene-plot-3"), "closed");
  assert.equal(d.same, false);
  const change = d.panels.find(p => p.id === "cell-plot-2").changes;
  assert.deepEqual(change, [{ label: "Color map", old: "default", new: "Viridis", ours: [true, false], of: ["colorScale"] }]);
  assert.equal(changeText(change[0]), "Color map: default → Viridis");
  assert.deepEqual(d.counts, { new: 1, changed: 1, unchanged: 1, closed: 1, arrivesClosed: 0 });
});

test("a changed input shows both values; a title change is a change", () => {
  const before = view({ open: { "cell-plot-1": plot({ title: "A" }) } });
  const after = view({ open: { "cell-plot-1": plot({ title: "B", color: { type: "obs", key: "age", column: "" } }) } });
  const c = diffViews(side(before), side(after)).panels[0].changes;
  assert.deepEqual(c.find(x => x.label === "Color by"), { label: "Color by", old: "cell_type", new: "age", ours: [false, false], of: ["color"] });
  assert.deepEqual(c.find(x => x.label === "Title"), { label: "Title", old: "A", new: "B", of: ["title"] });
});

test("a key the incoming panel does not write is not claimed: a live panel carries state a saved one lacks (K12 is read from the incoming side only)", () => {
  const before = view({ open: { "cell-plot-1": plot({ runtimeState: 1 }) } });
  const after = view({ open: { "cell-plot-1": plot() } });
  const d = diffViews(side(before), side(after));
  assert.equal(status(d, "cell-plot-1"), "unchanged");
  assert.equal(d.same, true);
  // an undeclared key the incoming panel writes and the open one holds otherwise is named (design 0100-view-diff, K12)
  const named = diffViews(side(view({ open: { "cell-plot-1": plot({ runtimeState: 1 }) } })), side(view({ open: { "cell-plot-1": plot({ runtimeState: 2 }) } })));
  assert.deepEqual(named.panels[0].changes.map(changeText), ["A setting AnnZarro does not know: runtimeState: 1 → runtimeState: 2"]);
});

test("a margin without the padding no control shows opens with it, and a look that does change is told by its name", () => {
  const all = { l: 80, r: 80, t: 30, b: 60, pad: 4 }, sides = { t: 30, r: 80, b: 60, l: 80 };
  const of = (was, will) => diffViews(side(view({ open: { "cell-plot-1": plot(was) } })), side(view({ open: { "cell-plot-1": plot(will) } })));
  assert.equal(of({ margins: all }, { margins: sides }).same, true, "opening fills the padding, so nothing changes");
  assert.equal(of({ margins: { ...all, t: 80 } }, { margins: { ...sides, t: 80 } }).same, true, "a top of 80 without a padding opens at 80");
  const labels = (was, will) => of(was, will).panels[0].changes.map(c => c.label);
  assert.deepEqual(labels({ margins: all }, { margins: { ...sides, l: 100 } }), ["Margins · left"]);
  assert.deepEqual(labels({ margins: { ...all, pad: 0 } }, { margins: sides }), ["Margins · padding"], "a padding of its own is lost, and that is a change");
  assert.deepEqual(labels({ showBackdrop: false }, { showBackdrop: true, runtimeState: 2 }), ["A setting AnnZarro does not know", "Show backdrop"]);
  assert.equal(of({ showBackdrop: null }, {}).same, true, "null and absent are one");
});

test("key order and the closed marker do not make a change", () => {
  const a = { ...plot(), flipX: true };
  const b = { flipX: true, ...plot(), _closed: undefined };
  assert.equal(diffViews(side(view({ open: { "cell-plot-1": a } })), side(view({ open: { "cell-plot-1": b } }))).same, true);
});

test("a panel that arrives closed and is not open now changes nothing; one that is open now is Closed by this", () => {
  const before = view({ open: { "cell-plot-1": plot() }, closed: { "cell-plot-5": plot() } });
  const after = view({ closed: { "cell-plot-1": plot(), "cell-plot-7": plot() } });
  const d = diffViews(side(before), side(after));
  assert.equal(status(d, "cell-plot-1"), "closed");
  assert.equal(d.panels.length, 1);
  assert.equal(d.counts.arrivesClosed, 1, "only the-7 is a panel that arrives closed and was not open");
});

test("a panel closed now and open in the incoming view is New", () => {
  const before = view({ closed: { "cell-plot-1": plot() } });
  const after = view({ open: { "cell-plot-1": plot() } });
  assert.equal(status(diffViews(side(before), side(after)), "cell-plot-1"), "new");
});

const changesOf = (d, id) => (d.panels.find(p => p.id === id) || { changes: [] }).changes.map(c => `${c.label}: ${c.old} → ${c.new}`);
const sized = (pointSize, more = {}) => ({ ...plot(), pointSize, autoPointSize: false, ...more });

test("a closed panel that is replaced by other settings is listed with them, wherever it stands before and after", () => {
  const [open, closed] = [(c) => view({ open: { "cell-plot-1": c } }), (c) => view({ closed: { "cell-plot-1": c } })];
  const row = "Point size: 9 → 3";
  let d = diffViews(side(closed(sized(9))), side(closed(sized(3))));
  assert.deepEqual([status(d, "cell-plot-1"), changesOf(d, "cell-plot-1"), d.panels[0].closed, d.same], ["changed", [row], true, false], "closed before and after");
  assert.equal(d.counts.arrivesClosed, 0, "it is listed, so it is not one of the 'more' that arrive closed");
  d = diffViews(side(open(sized(9))), side(closed(sized(3))));
  assert.deepEqual([status(d, "cell-plot-1"), changesOf(d, "cell-plot-1")], ["closed", [row]], "it closes and changes");
  d = diffViews(side(closed(sized(9))), side(open(sized(3))));
  assert.deepEqual([status(d, "cell-plot-1"), changesOf(d, "cell-plot-1")], ["new", [row]], "it opens and changes");
  for (const [a, b] of [[open, closed], [closed, open], [closed, closed]]) assert.deepEqual(changesOf(diffViews(side(a(sized(9))), side(b(sized(9)))), "cell-plot-1"), [], "the same settings: no row");
  d = diffViews(side(closed(sized(9))), side(view({})));
  assert.deepEqual([d.panels, d.same], [[], true], "a closed panel the view does not name stays in the closed list as it is");
});

test("a setting this version does not know, which an agent's view leaves out, counts as a change; a view of the user's own says nothing of it", () => {
  const [was, will] = [view({ open: { "cell-plot-1": sized(3, { "a later setting": 7 }) } }), view({ open: { "cell-plot-1": sized(3) } })];
  const d = diffViews(side(was), { ...side(will), origin: "proposal" });
  assert.deepEqual(changesOf(d, "cell-plot-1"), ["A setting AnnZarro does not know: a later setting: 7 → none"]);
  assert.equal(diffViews(side(was), side(will)).same, true);
  const marks = view({ open: { "cell-plot-1": sized(3, { _mark: 7 }) } });
  assert.equal(diffViews(side(marks), { ...side(will), origin: "proposal" }).same, true, "a mark of the page's own");
});

test("a look setting an agent's view leaves out goes back to the built-in look: a change where the user had another one, and only there", () => {
  const siteStyle = { fontSize: 12, axisLineWidth: 1, legendTitleGap: null, margins: { t: 30, r: 80, b: 60, l: 80 } };
  const changes = (own, more = {}, of = "proposal") => changesOf(diffViews({ ...side(view({ open: { "cell-plot-1": sized(3, own) } })), ...more }, { ...side(view({ open: { "cell-plot-1": sized(3) } })), origin: of }), "cell-plot-1");
  assert.deepEqual(changes(siteStyle, { siteStyle }), [], "an open plot holds the whole look; a set an agent wrote by itself names none of it");
  assert.deepEqual(changes({ ...siteStyle, fontSize: 20 }, { siteStyle }), ["Font size: 20 → 12"]);
  assert.deepEqual(changes({ ...siteStyle, fontSize: 20 }), [], "the built-in look is not known: nothing is claimed");
  assert.deepEqual(changes({ ...siteStyle, fontSize: 20 }, { siteStyle }, "view"), [], "a link or a set of the user's own, as before");
  // a session with a look of its own: a plot of a set is on it only where the set says so, and brings it
  const sessionStyles = { "cell-plot": { fontSize: 20 } }, builtin = { ...siteStyle, fontFamily: "Arial, Helvetica, sans-serif" };
  const onDefault = side(view({ open: { "cell-plot-1": sized(3, { ...builtin, fontSize: 20, styleDefault: true }) } }));
  const brings = side(view({ open: { "cell-plot-1": sized(3, { styleDefault: true }) }, extra: { sessionStyles } }));
  assert.equal(diffViews({ ...onDefault, siteStyle: builtin, sessionStyles }, { ...brings, origin: "proposal" }).same, true);
  assert.match(changesOf(diffViews({ ...onDefault, siteStyle: builtin, sessionStyles }, { ...side(view({ open: { "cell-plot-1": sized(3) } })), origin: "proposal" }), "cell-plot-1")[0], /^Default look: on → off$/);
  assert.deepEqual(changes({ ...siteStyle, fontSize: 20 }, { siteStyle, sessionStyles }), ["Font size: 20 → 12"], "a look of its own, though it is the session's too");
  assert.deepEqual(changes(siteStyle, { siteStyle, sessionStyles }), []);
});

test("the names the page keeps for other datasets are no difference of the user's own views; ones an agent sends are", () => {
  const kept = { namesOf: { here: "a.zarr#1", kept: { "b.zarr#2": { groups: [] } } } };
  const [bare, held] = [sized(3), sized(3, kept)];
  const open = (config) => side(view({ open: { "cell-plot-1": config } }));
  const alone = (config) => ({ dataset: "a.zarr", panels: [{ id: "cell-plot-1", type: "cell-plot", title: "cell-plot-1", config }] });
  for (const [a, b] of [[bare, held], [held, bare], [held, held]]) for (const of of [open, alone]) assert.equal(diffViews(open(a), of(b)).same, true);
  assert.equal(diffViews(open(held), { ...open(bare), origin: "proposal" }).same, true, "the page puts them back itself");
  assert.deepEqual(changesOf(diffViews(open(bare), { ...open(held), origin: "proposal" }), "cell-plot-1"), ["A setting AnnZarro does not know: none → namesOf: here a.zarr#1, kept b.zarr#2 groups none"]);
});

test("an unrelated view: every panel New, every open one Closed by this", () => {
  const d = diffViews(side(view({ open: { "cell-plot-1": plot() } })), side(view({ open: { "cell-plot-2": plot() } })));
  assert.equal(status(d, "cell-plot-2"), "new");
  assert.equal(status(d, "cell-plot-1"), "closed");
});

test("a panel that goes and one that comes, alike in type, title and every setting, know each other; any difference keeps them two", () => {
  const alike = (was, will, more = {}, dataset = "a.zarr") => {
    const d = diffViews(side(view({ open: was })), side(view({ open: will, ...more }), dataset));
    assert.deepEqual([d.counts.new, d.counts.closed, d.same], [Object.keys(will).length, Object.keys(was).length, false], "both are counted all the same");
    return Object.fromEntries(d.panels.filter(p => p.replaces || p.replacedBy).map(p => [p.id, p.replaces || p.replacedBy]));
  };
  const one = plot({ title: "T" });
  assert.deepEqual(alike({ "cell-plot-1": one }, { "cell-plot-2": one }), { "cell-plot-1": "cell-plot-2", "cell-plot-2": "cell-plot-1" });
  assert.deepEqual(alike({ "cell-plot-1": one }, { "cell-plot-2": { ...one, colorScale: "Viridis" } }), {}, "another setting");
  assert.deepEqual(alike({ "cell-plot-1": one }, { "cell-plot-2": { ...one, title: "U" } }), {}, "another title");
  assert.deepEqual(alike({ "cell-table-1": { title: "T" } }, { "cell-plot-2": one }), {}, "another type");
  assert.deepEqual(alike({ "cell-plot-1": one }, { "cell-plot-2": one }, {}, "b.zarr"), {}, "the same settings on another dataset are another plot");
  assert.deepEqual(alike({ "cell-plot-1": one }, { "cell-plot-2": one, "cell-plot-3": one }), { "cell-plot-1": "cell-plot-2", "cell-plot-2": "cell-plot-1" }, "one for one");
});

test("focus and subset changes come first, in their own list, as old and new", () => {
  const before = view({ constants: { focusedGene: "CD3E", focusedCell: null }, subset: { n: 1000, seed: 0 } });
  const after = view({ constants: { focusedGene: "MPO", focusedCell: { name: "AAAC" }, taxonomyId: 9606 }, subset: null });
  const d = diffViews(side(before), side(after));
  assert.deepEqual(d.view.map(c => c.key), ["focusedGene", "focusedCell", "taxonomyId", "subset"]);
  assert.deepEqual(d.view[0], { key: "focusedGene", label: "Focused gene", old: "CD3E", new: "MPO", ours: [false, false] });
  assert.equal(d.view[1].new, "AAAC");
  assert.equal(d.view[1].old, "none");
  assert.deepEqual(d.view[3], { key: "subset", label: "Cells shown", old: "1,000 cells", new: "every cell" });
});

test("a view silent about focus or subset claims nothing", () => {
  const before = view({ constants: { focusedGene: "CD3E" }, subset: { n: 5, seed: 0 } });
  const after = view({});
  assert.deepEqual(diffViews(side(before), side(after)).view, []);
});

test("a dataset change is stated on its own, by name, and is not same", () => {
  const d = diffViews(side(view(), "/data/proj-x/a.zarr"), side(view(), "/data/proj-x/b.zarr/"));
  assert.deepEqual(d.dataset, { old: "a.zarr", new: "b.zarr" });
  assert.equal(d.same, false);
  assert.equal(diffViews(side(view(), "a.zarr"), side(view(), "a.zarr")).dataset, null);
  assert.equal(diffViews(side(view(), "a.zarr"), { view: view() }).dataset, null, "an incoming view that names no dataset keeps the open one");
});

test("panels given directly (a set with only panelConfigs) compare like a view's", () => {
  const was = [{ id: "cell-plot-1", type: "cell-plot", title: "P", config: plot() }];
  const will = [{ id: "cell-plot-1", type: "cell-plot", title: "P", config: plot({ colorScale: "Viridis" }) }, { id: "x", type: "cell-plot", isSelectionTile: true, config: { isSelectionTile: true } }];
  const d = diffViews(side(view({ open: { "cell-plot-1": plot() } })), { dataset: "a.zarr", panels: will });
  assert.equal(status(d, "cell-plot-1"), "changed");
  assert.equal(d.panels.length, 1, "selection tiles are not panels");
  assert.equal(diffViews({ dataset: "a.zarr", panels: was }, { dataset: "a.zarr", panels: was }).same, true);
});

test("nothing on either side is no change and does not throw", () => {
  assert.equal(diffViews(null, null).same, true);
  assert.equal(diffViews({}, { view: {} }).same, true);
});

test("the module is pure: no DOM, no fetch, no data manager", () => {
  const text = readSource();
  assert.ok(!/\bdocument\b|\bfetch\(|data-manager|\bwindow\b/.test(text.replace(/\/\*[\s\S]*?\*\//g, "")));
});

import { readFileSync } from "node:fs";
function readSource() { return readFileSync(new URL("../../../static/js/utils/view-diff.js", import.meta.url), "utf8"); }

test("a sparse incoming panel against a full live one: the summaries decide, so equal defaults are unchanged", () => {
  // Deliberate change (design D1): this live panel had `equalAspect: true`, which the plot summary reads as its default. The schema and the panel
  // (`!settings.equalAspect`) say an absent key is off, so true against absent is a real difference (asserted below); the summary's default
  // (summaries/plot.js) is reported to the integrator.
  const live = view({ open: { "cell-plot-1": plot({ flipX: false, showGrid: true }) } });
  const sparse = view({ open: { "cell-plot-1": { x: umap(0), y: umap(1), z: null, color: { type: "obs", key: "cell_type", column: "" } } } });
  assert.equal(diffViews(side(live), side(sparse)).same, true);
  // a declared setting that is NOT at its default and is absent from the incoming panel is a change the card must say (it was unchanged before D1)
  const away = view({ open: { "cell-plot-1": plot({ equalAspect: true }) } });
  assert.equal(diffViews(side(away), side(sparse)).same, false);
});

test("the same store by a relative and an absolute path is not a dataset change; two stores of one name show their paths", () => {
  assert.equal(diffViews(side(view(), "/data/proj-x/a.zarr"), side(view(), "a.zarr")).dataset, null);
  assert.deepEqual(diffViews(side(view(), "/data/proj-x/a.zarr"), side(view(), "/data/proj-y/a.zarr")).dataset,
    { old: "/data/proj-x/a.zarr", new: "/data/proj-y/a.zarr" });
});

// ---- the filter intent (design-0100-filter-intent, M1): the conditions named, and the parts kept for other datasets
const where = (n) => Array.from({ length: n }, (_, i) => ({ col: `c${i}`, op: ">", value: i }));
const subsetRow = (before, after) => diffViews(before, after).view.find(r => r.key === "subset");
const keptRow = (before, after) => diffViews(before, after).view.find(r => r.key === "filter-kept");
const dormant = [{ col: "ghost", op: ">", value: 1 }, { col: "batch", op: "in", values: ["x"] }];

test("the Cells shown row names the conditions: the first three, then 'and n more'", () => {
  const row = subsetRow(side(view({ subset: { n: 100000 } })), side(view({ subset: { n: 100000, where: [{ col: "cluster", op: "in", values: ["3", "5"] }] } })));
  assert.equal(row.old, "100,000 cells");
  assert.equal(row.new, '100,000 cells, filtered by cluster in {3, 5}');
  const many = subsetRow(side(view({ subset: null })), side(view({ subset: { n: 10, where: where(5) } })));
  assert.equal(many.new, "10 cells, filtered by c0 > 0; c1 > 1; c2 > 2 and 2 more");
  // the condition and the value that changed are among those named
  const of = (...conditions) => side(view({ subset: { n: 10, seed: 0, where: conditions } })), list = (last) => ({ col: "a", op: "in", values: ["1", "2", "3", "4", "5", last] });
  const fourth = subsetRow(of(...where(3), { col: "d", op: ">", value: 1 }), of(...where(3), { col: "d", op: ">", value: 9 }));
  assert.ok(fourth.old.includes("d > 1") && fourth.new.includes("d > 9"), JSON.stringify(fourth));
  const values = subsetRow(of(list("x")), of(list("y")));
  assert.ok(values.old.includes("{x, ") && values.new.includes("{y, "), JSON.stringify(values));
  const seeds = subsetRow(side(view({ subset: { n: 10, seed: 1 } })), side(view({ subset: { n: 10, seed: 2 } })));
  assert.deepEqual([seeds.old, seeds.new], ["10 cells, seed 1", "10 cells, seed 2"]);
  assert.equal(subsetRow(side(view({ subset: null })), side(view({ subset: { n: 10, where: where(3) } }))).new, "10 cells, filtered by c0 > 0; c1 > 1; c2 > 2");
});

test("kept parts: a view's filter replaces them, a proposal's leaves them, and the card says which", () => {
  const incoming = view({ subset: { n: 10, where: where(1) } });
  const viewRow = keptRow({ ...side(view()), dormant }, { ...side(incoming), origin: "view" });
  assert.deepEqual(viewRow, { key: "filter-kept", label: "Kept for other datasets", old: "2 conditions", new: "replaced by this view's filter" });
  assert.equal(keptRow({ ...side(view()), dormant }, side(incoming)).new, "replaced by this view's filter", "no origin is a view's");
  assert.equal(keptRow({ ...side(view()), dormant }, { ...side(incoming), origin: "proposal" }).new, "kept");
  assert.equal(keptRow({ ...side(view()), dormant: [dormant[0]] }, { ...side(incoming), origin: "proposal" }).old, "1 condition");
  // a balance column alone is a filter too
  assert.ok(keptRow({ ...side(view()), dormant }, side(view({ subset: { n: 5, balance: "batch" } }))));
});

test("no kept row without dormant parts, or when the incoming view is silent, null or sets no filter", () => {
  const was = { ...side(view()), dormant };
  assert.equal(keptRow(side(view()), side(view({ subset: { n: 10, where: where(1) } }))), undefined, "no dormant parts");
  assert.equal(keptRow({ ...side(view()), dormant: [] }, side(view({ subset: { n: 10, where: where(1) } }))), undefined);
  assert.equal(keptRow(was, side(view())), undefined, "silent");
  assert.equal(keptRow(was, side(view({ subset: null }))), undefined, "null shows every cell and leaves the intent");
  assert.equal(keptRow(was, side(view({ subset: { n: 10 } }))), undefined, "a size alone sets no filter");
});

// ---- design D1 (review r2 M3, L7): a setting no summary shows is still a change, by its schema name; runtime state and defaults are not
const only = (config, extra = {}) => side(view({ open: { "cell-plot-1": plot(config) }, ...extra }));
const rowsOf = (before, after) => diffViews(before, after).panels.find(p => p.id === "cell-plot-1");

test("a declared setting the summaries reduce to a count is Changed, and its line says the values", () => {
  const a = only({ subsettedCells: [1, 2, 3] });
  const b = only({ subsettedCells: [7, 8, 9] });
  const d = diffViews(a, b);
  assert.equal(d.same, false);
  assert.equal(rowsOf(a, b).status, "changed");
  assert.deepEqual(rowsOf(a, b).changes.map(c => c.label), ["Cell subset"]);
  assert.equal(changeText(rowsOf(a, b).changes[0]), "Cell subset: 1, 2, 3 → 7, 8, 9");
  assert.equal(rowsOf(a, b).changes[0].hides, true);
});

test("hidden levels, which the summary shows as a count, are Changed when the levels differ", () => {
  const colour = (hidden) => ({ color: { type: "obs", key: "cell_type", column: "", hiddenLevels: hidden } });
  const a = only(colour(["A"]));
  const b = only(colour(["B"]));
  assert.equal(rowsOf(a, b).status, "changed");
});

test("levels hidden in a legend leave points out, so the row that says them comes first", () => {
  const cells = (color) => side(view({ open: { "cell-plot-1": plot({ colorScale: color.scale, color: { type: "obs", key: "cell_type", column: "", ...color.more } }) } }));
  const rows = (a, b) => diffViews(cells(a), cells(b)).panels[0].changes;
  const [first] = rows({ scale: "Portland", more: {} }, { scale: "Viridis", more: { hiddenLevels: ["c:B"] } });
  assert.equal(first.hides, true);
  assert.match(changeText(first), /^Color by, now hidden: B$/);
  assert.ok(rows({ scale: "Portland", more: {} }, { scale: "Viridis", more: {} }).every((row) => !row.hides), "none hidden: no such row");
});

test("how a section shown as one row is scored is said by its name, set, changed and gone", () => {
  const box = (more) => side(view({ open: { "cell-gene-1": { mode: "box", boxes: "group_cells", sections: [{ source: "gene-signature-S", rows: "set" }], ...more } } }));
  const said = (a, b) => diffViews(box(a), box(b)).panels[0].changes.map(changeText);
  assert.deepEqual(said({}, { cellScore: "zscore_mean" }), ["Score of a section: default → zscore_mean"]);
  assert.deepEqual(said({ cellScore: "zscore_mean" }, { cellScore: "sum" }), ["Score of a section: zscore_mean → sum"]);
  assert.deepEqual(said({ cellScore: "zscore_mean" }, {}), ["Score of a section: zscore_mean → default"]);
  assert.equal(diffViews(box({}), box({ cellScore: "mean" })).same, true);
});

test("transient state and values at their default are not a change", () => {
  const a = only({ viewport2D: { xrange: [0, 1], yrange: [0, 1] }, pointOpacity: undefined });
  const b = only({ viewport2D: { xrange: [5, 6], yrange: [5, 6] } });
  // the zoom is part of what the panel shows (design 0100-view-diff section 2, K9)
  assert.equal(rowsOf(a, b).status, "changed");
  assert.deepEqual(diffViews(a, b).panels[0].changes.map(c => c.label), ["Zoom · xrange", "Zoom · yrange"]);
  assert.equal(diffViews(a, a).same, true);
  assert.equal(diffViews(only({ lockColorRange: false }), only({})).same, true, "false is the default and is not saved");
});

test("what leaves points out comes first by its name; every other setting has a line of its own with both values", () => {
  const keys = ["hideNaN", "hideOutliers", "sortByColor", "enableZoom", "enablePan", "removeNonTableEntries", "showHoverInfo", "showLegend", "styleDefault", "highlightFocusedCell"];
  const at = (value) => side(view({ open: { "cell-plot-1": plot(Object.fromEntries(keys.map(k => [k, value]))) } }));
  const change = diffViews(at(true), at(false)).panels[0].changes;
  assert.deepEqual(change.slice(0, 3).map(c => c.label), ["Hide NaN", "Hide outliers", "Remove filtered cells"]);
  assert.ok(change.length >= keys.length, "none is counted away");
  for (const words of ["Enable zoom", "Enable pan", "Show legend", "Highlight focused cell"]) assert.equal(changeText(change.find(c => c.label === words)), `${words}: on → off`);
});

test("a different arrangement of the same panels is a layout row", () => {
  const two = (kind) => side({ v: 2, layout: { v: 1, controlState: {}, panelConfigs: { "cell-plot-1": plot(), "cell-plot-2": plot() },
    hierarchy: [{ type: "split", direction: kind, children: [{ type: "tile", id: "cell-plot-1" }, { type: "tile", id: "cell-plot-2" }],
      panes: [{ percentage: 50 }, { percentage: 50 }] }] } });
  const d = diffViews(two("horizontal"), two("vertical"));
  assert.deepEqual(d.view.map(r => r.label), ["Layout: arrangement changed"]);
  assert.equal(d.same, false);
  assert.equal(diffViews(two("horizontal"), two("horizontal")).same, true);
});

test("two filters with the same words and the same count say so on the new side", () => {
  const a = side(view({ subset: { n: 1000, where: [{ col: "cluster", op: "in", values: ["3"] }] } }));
  const b = side(view({ subset: { n: 1000, where: [{ col: "cluster", op: "in", values: ["3"] }, { col: "batch", op: "in", values: ["a"] }] } }));
  assert.match(subsetRow(a, b).new, /batch/);
  const c = side(view({ subset: { n: 1000, balance: "x", seed: 1 } }));
  const d = side(view({ subset: { n: 1000, balance: "y", seed: 2 } }));
  assert.equal(subsetRow(c, d).new, "1,000 cells, balanced by y, seed 2");
  assert.equal(subsetRow(side(view({ subset: { n: 1000, balance: "x" } })), c).new, "1,000 cells, balanced by x (different cells)");
});

// ---- a live view against the link to itself (review M1-fim1 H1): what the page fills in or computes is not a difference
test("the view on screen against the link to itself is unchanged: computed sizes, the history inside a source, the page's own tile selector", () => {
  const live = view({ open: { "cell-plot-1": plot({ autoPointSize: true, autoPointOpacity: true, pointSize: 5.1, pointOpacity: 1, colorRangeUnits: "data",
    x: { ...umap(0), history: { obsm: { columns: {}, key: null } } }, y: { ...umap(1), history: { obsm: { columns: {}, key: null } } },
    color: { type: "obs", key: "grp", column: "", history: { obs: { columns: {}, key: null } } } }), "cell-table-2": { title: "T", fixedHeader: true } } });
  live.layout.hierarchy = [{ type: "tile", id: "cell-plot-1", controlsVisible: true, height: 890 }, { type: "tile", id: "cell-table-2", controlsVisible: true, height: 890 }, { type: "selector" }];
  const link = view({ open: { "cell-plot-1": { x: umap(0), y: umap(1), z: null, color: { type: "obs", key: "grp", column: "" } }, "cell-table-2": { title: "T" } } });
  const d = diffViews(side(live), side(link));
  assert.equal(d.same, true, JSON.stringify(d));
  assert.deepEqual(d.view, []);
});

test("a source that really differs is still a change, history or not", () => {
  const live = view({ open: { "cell-plot-1": plot({ color: { type: "obs", key: "grp", column: "", history: { obs: { columns: {}, key: null } } } }) } });
  const link = view({ open: { "cell-plot-1": { x: umap(0), y: umap(1), color: { type: "obs", key: "other", column: "" } } } });
  assert.equal(diffViews(side(live), side(link)).same, false);
});

test("Layout: arrangement changed names only the same panels arranged otherwise, not panels that come or go", () => {
  const tiles = (...ids) => ids.map(id => ({ type: "tile", id }));
  const two = (hierarchy) => ({ ...view({ open: { "cell-plot-1": plot(), "cell-table-2": { title: "T" } } }), layout: { v: 1, hierarchy, controlState: {},
    panelConfigs: { "cell-plot-1": plot(), "cell-table-2": { title: "T" } } } });
  const rows = (a, b) => diffViews(side(two(a)), side(two(b))).view.map(r => r.label);
  assert.deepEqual(rows(tiles("cell-plot-1", "cell-table-2"), tiles("cell-table-2", "cell-plot-1")), ["Layout: arrangement changed"]);
  assert.deepEqual(rows(tiles("cell-plot-1", "cell-table-2"), tiles("cell-plot-1", "cell-table-2")), []);
  assert.deepEqual(rows(tiles("cell-plot-1", "cell-table-2"), tiles("cell-plot-1")), [], "a panel that goes is Closed by this, not a layout change");
});

// ---- a setting the incoming panel omits is reset to its default on open (review M1-fim1-2 H1): the card must say so
const sparse = () => ({ x: umap(0), y: umap(1), z: null, color: { type: "obs", key: "cell_type", column: "" } });
const rowsFor = (livePlot, incoming) => diffViews(side(view({ open: { "cell-plot-1": livePlot } })), side(view({ open: { "cell-plot-1": incoming } })));

test("an omitted setting the open panel has changed reads by its own name, with both values, for every kind of setting", () => {
  for (const key of ["hideNaN", "hideOutliers", "enableZoom", "showHoverInfo", "sortByColor", "centeringActive", "removeNonTableEntries"]) {
    const away = { hideNaN: true, hideOutliers: true, enableZoom: false, showHoverInfo: false, sortByColor: false, centeringActive: true, removeNonTableEntries: true }[key];
    const d = rowsFor(plot({ [key]: away }), sparse());
    assert.equal(d.same, false, key);
    const label = { hideNaN: "Hide NaN", hideOutliers: "Hide outliers", removeNonTableEntries: "Remove filtered cells", enableZoom: "Enable zoom", showHoverInfo: "Show hover", sortByColor: "Sort by color", centeringActive: "Center on zero" }[key];
    assert.deepEqual(d.panels[0].changes.map(changeText), [`${label}: ${away ? "on → off" : "off → on"}`]);
  }
  const hide = rowsFor(plot({ hideNaN: true }), sparse());
  assert.deepEqual(hide.panels[0].changes.map(c => c.label), ["Hide NaN"]);
});

test("the log scale of a data reference that the incoming panel omits is a change", () => {
  const live = plot({ color: { type: "obsp", key: "connectivities", column: "c1", log: true } });
  const wanted = { ...sparse(), color: { type: "obsp", key: "connectivities", column: "c1" } };
  const d = rowsFor(live, wanted);
  assert.equal(d.same, false);
  assert.deepEqual(rowsFor(plot({ color: { type: "obsp", key: "connectivities", column: "c1" } }), wanted).same, true);
});

test("a size the page computes is no setting while auto is on, and is one once auto is off", () => {
  const auto = (extra) => plot({ x: umap(0), y: umap(1), autoPointSize: true, ...extra });
  assert.equal(rowsFor(auto({ pointSize: 3.2 }), auto({ pointSize: 6.1 })).same, true);
  assert.equal(rowsFor(auto({ pointSize: 3.2, autoPointSize: false }), auto({ pointSize: 6.1, autoPointSize: false })).same, false);
});

const tableDiff = (live, incoming) => diffViews(side(view({ open: { "cell-table-1": { title: "T", ...live } } })), side(view({ open: { "cell-table-1": { title: "T", ...incoming } } })));
const crit = (value, logic = "AND") => ({ logic, criteria: [{ condition: "=", data: "leiden", origData: "leiden", type: "string", value: [value] }] });

test("a table's filter that keeps its number of conditions is still a change (review M1-fim1-3 H1)", () => {
  for (const [live, incoming, says] of [[crit("3"), crit("5"), "Filter · criteria · value: 3 → 5"], [crit("3", "OR"), crit("3", "AND"), "Filter · logic: OR → AND"]]) {
    const d = tableDiff({ searchBuilderConfig: live }, { searchBuilderConfig: incoming });
    assert.equal(d.same, false);
    assert.deepEqual(d.panels[0].changes.map(changeText), [says]);
  }
  assert.equal(tableDiff({ searchBuilderConfig: crit("3") }, { searchBuilderConfig: crit("3") }).same, true);
});

test("an empty table filter is the default in every spelling", () => {
  const empty = [undefined, null, {}, { logic: "AND" }, { criteria: [] }, { logic: "OR", criteria: [] }];
  for (const a of empty) for (const b of empty) assert.equal(tableDiff(a === undefined ? {} : { searchBuilderConfig: a }, b === undefined ? {} : { searchBuilderConfig: b }).same, true, `${JSON.stringify(a)} ${JSON.stringify(b)}`);
});

test("the settings of a data reference that the incoming panel omits are changes: log scale and its floor, layer, locked", () => {
  const ref = (extra) => plot({ color: { type: "obsp", key: "connectivities", column: "c1", ...extra } });
  const wanted = { ...sparse(), color: { type: "obsp", key: "connectivities", column: "c1" } };
  for (const extra of [{ log: true }, { log: true, logFloor: 0.01 }, { locked: true }, { layer: "magic" }]) assert.equal(rowsFor(ref(extra), wanted).same, false, JSON.stringify(extra));
  assert.equal(rowsFor(ref({}), wanted).same, true);
});

test("every setting a data reference declares is compared, less its labels and memory (K5)", async () => {
  const { DATA_REF_KEYS } = await import("../../../static/js/panels/schema/vocabulary.js");
  const { referenceForm } = await import("../../../static/js/panels/schema/opened-form.js");
  const base = { type: "obsp", key: "connectivities", column: "c1" };
  for (const key of Object.keys(DATA_REF_KEYS)) {
    if (["type", "key", "column", "label", "labelFull", "groupWas", "history"].includes(key) || DATA_REF_KEYS[key].transient) continue;
    const value = DATA_REF_KEYS[key].kind === "boolean" ? true : DATA_REF_KEYS[key].kind === "number" ? 2 : DATA_REF_KEYS[key].kind === "list" ? ["a"] : "magic";
    assert.notDeepEqual(referenceForm({ ...base, [key]: value }), referenceForm(base), key);
  }
  assert.deepEqual(referenceForm({ ...base, label: "x", history: {}, labelFull: "y", groupWas: "z" }), base);
});

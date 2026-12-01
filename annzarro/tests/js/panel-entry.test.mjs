import { test } from "node:test";
import assert from "node:assert/strict";
import {
  panelTypeInfo, entryActions, metaText, orderPanels, visibleIds, matchesFilter, FILTER_FROM, GROUP_LIMIT,
} from "../../../static/js/ui/panel-entry.js";

test("panelTypeInfo: the type's own label and icon, a cube for a type it does not know", () => {
  assert.deepEqual(panelTypeInfo("cell-plot"), { label: "Cell Plot", icon: "fas fa-microscope" });
  assert.equal(panelTypeInfo("gene-signature").icon, "fas fa-list-check");
  assert.deepEqual(panelTypeInfo("made-up-type"), { label: "Made Up Type", icon: "fas fa-cube" });
});

test("entryActions: Go to and Duplicate for an open panel, Reopen, Duplicate and Delete for a closed one", () => {
  const open = entryActions({ open: true });
  assert.deepEqual(open.map(a => a.id), ["goto", "duplicate", "details"]);
  assert.equal(open[0].primary, true);
  assert.equal(open[0].icon, "fas fa-arrow-right");
  assert.equal(open[1].icon, "fas fa-clone");
  assert.equal(open[1].iconOnly, true);
  const closed = entryActions({ open: false });
  assert.deepEqual(closed.map(a => a.id), ["reopen", "duplicate", "details", "delete"]);
  assert.equal(closed[0].icon, "fas fa-window-restore");
  assert.equal(closed[2].icon, "fas fa-circle-info");
  assert.equal(closed[3].icon, "fas fa-trash-alt");
  assert.equal(closed[3].danger, true);
});

test("entryActions: a refusal disables Duplicate and Reopen with its reason, never Go to", () => {
  const open = entryActions({ open: true, blocked: "Close a plot first." });
  assert.equal(open[0].disabled, undefined);
  assert.equal(open[1].disabled, true);
  assert.equal(open[1].reason, "Close a plot first.");
  const closed = entryActions({ open: false, blocked: "No room." });
  assert.equal(closed[0].disabled, true);
  assert.equal(closed[1].disabled, true);
  assert.equal(closed[2].disabled, undefined);
  assert.equal(closed[3].disabled, undefined);
});

test("metaText: what the panel is, then use and dataset, only when they apply", () => {
  assert.equal(metaText({ short: "X_umap · color cell_type" }), "X_umap · color cell_type");
  assert.equal(metaText({ short: "42 genes", usedBy: 3 }), "42 genes · used by 3 panels");
  assert.equal(metaText({ short: "42 genes", usedBy: 1 }), "42 genes · used by 1 panel");
  assert.equal(metaText({ short: "42 genes", otherDataset: true }), "42 genes · other dataset");
  assert.equal(metaText({ short: "", usedBy: 0 }), "");
});

test("orderPanels: open in page order, closed by when they were closed (latest first), then the set's order", () => {
  const entries = [
    { id: "a", open: false },                      // registered closed, no stamp
    { id: "b", open: true, pageIndex: 1 },
    { id: "c", open: false, closedSeq: 3 },
    { id: "d", open: true, pageIndex: 0 },
    { id: "e", open: false, closedSeq: 7 },
    { id: "f", open: false },
    { id: "g", open: true },                       // no tile found: last of the open
  ];
  const { open, closed } = orderPanels(entries);
  assert.deepEqual(open.map(e => e.id), ["d", "b", "g"]);
  assert.deepEqual(closed.map(e => e.id), ["e", "c", "a", "f"]);
});

test("visibleIds: twelve rows, then all of them when asked", () => {
  const ids = Array.from({ length: 30 }, (_, i) => `p${i}`);
  assert.equal(GROUP_LIMIT, 12);
  assert.equal(visibleIds(ids, false).length, 12);
  assert.equal(visibleIds(ids, true).length, 30);
  assert.equal(visibleIds(ids.slice(0, 5), false).length, 5);
});

test("matchesFilter: title, the type's label and the short line, any case", () => {
  const e = { title: "Interferon response", type: "cell-plot", short: "X_umap · color cell_type" };
  assert.equal(matchesFilter(e, ""), true);
  assert.equal(matchesFilter(e, "INTERFERON"), true);
  assert.equal(matchesFilter(e, "cell plot"), true);
  assert.equal(matchesFilter(e, "x_umap"), true);
  assert.equal(matchesFilter(e, "nothing"), false);
  assert.equal(FILTER_FROM, 12);
});

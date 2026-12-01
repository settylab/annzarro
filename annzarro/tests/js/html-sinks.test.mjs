import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { findSinks, unsafePieces } from "./html-sinks-lib.mjs";

const ROOT = new URL("../../../static/js/", import.meta.url).pathname;

function walk(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) { if (name !== "vendor") out.push(...walk(path)); }
    else if (name.endsWith(".js")) out.push(path);
  }
  return out;
}

// Reviewed: a piece of markup built from something that is not text a person or a file chose, or
// that is escaped further on. Keyed "file :: normalised piece", so a line moving does not matter and a
// new piece in the same file does not slip in. Each entry says why it is safe.
const ALLOW = {
  // numbers and constants this code makes
  "main.js :: timeStr": "a time string from Date",
  "main.js :: dateStr": "a date string from Date",
  "main.js :: titleHTML": "built above from escapeHtml(session.name) and a constant badge",
  "main.js :: storageInfo": "constant markup",
  "main.js :: autosaveTimeInfo": "constant markup and Date strings",
  "main.js :: panelPreview": "built above from escapeHtml(session.name)",
  "main.js :: footerButtons": "constant markup",
  "main.js :: generateShortcutTableRows()": "the app's own shortcut table",
  "main.js :: previewHTML": "built above; every title and icon goes through escapeHtml",
  "panelset-load-ui.js :: icon": "a Font Awesome class from this file's constants",
  "panelset-load-ui.js :: MODE_ICONS.current": "a constant",
  "panelset-load-ui.js :: MODE_ICONS.add": "a constant",
  "panelset-load-ui.js :: MODE_ICONS.choose": "a constant",
  "panelset-load-ui.js :: MODE_ICONS.download": "a constant",
  "selection-tile.js :: this._getTileSelectorHtml()": "the chooser's own markup; its ids are numbers made here",
  "selection-tile.js :: panel.label": "a label from Config.PANEL_TYPES, constants",
  "selection-tile.js :: panel.icon": "a class from Config.PANEL_TYPES, constants",
  "selection-tile.js :: label": "the button's own earlier innerHTML, put back",
  "panels/plot-utilities/plot-make.js :: errorDetails": "built above; the names in it go through escapeHtml",
  "panels/plot-utilities/panel-ui-make.js :: scale": "a name from the colour scale list",
  "panels/plot-utilities/panel-ui-make.js :: scaleOptionLabel(scale)": "a label from the colour scale list",
  "panels/plot-utilities/panel-ui-make.js :: id": "a panel id, which is made of letters, digits, _ and - (layoutWithSafeIds, createPanel)",
  "panels/table-utilities/table-score-ui.js :: reader.render('display', r)": "table-scores.js render: every label goes through escapeText",
  "utils/dataset-info.js :: renderSafeMarkdown(readme.text, { headingBase: compact ? 5 : 4 })": "safe-markdown.js escapes all text and allows a fixed set of tags",
  "utils/panel-surface.js :: html": "stripHtml/placeholderHtml below: every text goes through escapeHtml",
  "panels/plot-utilities/plot-aesthetics-menu.js :: before": "the button's own earlier innerHTML, put back",
  "subset-dialog.js :: html": "built above; the names in it go through escapeHtml",
  "subset-dialog.js :: value": "built above; every value goes through escapeHtml",
  "main.js :: datasetDisplay": "escapeHtml(...) above",
  "panels/cell-count.js :: noDatasetScreenHtml(_id)": "the id is safe and is escaped inside",
  "panels/cell-gene.js :: noDatasetScreenHtml(_id)": "the id is safe and is escaped inside",
  "panels/cell-grouping.js :: noDatasetScreenHtml(_id)": "the id is safe and is escaped inside",
  "panels/gene-set.js :: noDatasetScreenHtml(_id)": "the id is safe and is escaped inside",
  "panels/gene-signature.js :: noDatasetScreenHtml(_id)": "the id is safe and is escaped inside",
  "panels/plot-utilities/panel-ui-make.js :: noDatasetScreenHtml(id)": "the id is safe and is escaped inside",
  "panels/plot-utilities/panel-ui-make.js :: axisRow(axis, axis.toUpperCase(), id, { plotType, consumer, roles: [axis] })": "constant labels and the safe id",
  "panels/plot-utilities/panel-ui-make.js :: axisRow('z', 'Z', id, { plotType, consumer, roles: ['z'] }, `id=\"z-axis-container-${id}\" style=\"display:none;\"`)": "constant labels and the safe id",
  "panels/plot-utilities/panel-ui-make.js :: axisRow('color', 'Color', id, { plotType, consumer, roles: ['color'] }, 'class=\"color-selector-container ctl-row\"')": "constant labels and the safe id",
  "panels/plot-utilities/panel-ui-make.js :: SLIDER_STEPS": "a number constant",
  "panels/plot-utilities/panel-ui-make.js :: VOCABULARY.plotPanel.view3dHelp": "the app's own wording",
  "panels/plot-utilities/panel-ui-make.js :: VOCABULARY.plotPanel.view3d": "the app's own wording",
  "panels/table-utilities/table-ui-make.js :: noDatasetScreenHtml(id)": "the id is safe and is escaped inside",
  "panels/table-utilities/table-ui-make.js :: controlsDisplay": "'flex' or 'none'",
  "panels/table-utilities/table-ui-make.js :: id": "a panel id, which is made of letters, digits, _ and - (layoutWithSafeIds, createPanel)",
  "selection-tile.js :: safeName": "escapeHtml(session.name) above",
  "selection-tile.js :: safeDataset": "escapeHtml(...) above",
  "selection-tile.js :: new Date(session.timestamp).toLocaleDateString()": "a date string",
  "selection-tile.js :: panelPreview": "built above from safeName",
  "subset-dialog.js :: MAX_SEED": "a number constant",
  "subset-dialog.js :: c.nCategories.toLocaleString('en-US')": "a number",
  "subset-dialog.js :: limit.toLocaleString('en-US')": "a number",
  "subset-dialog.js :: memAll.chip": "_memoryWhy builds it from numbers and constants",
  "subset-dialog.js :: OVER_CEILING": "a constant",
  "subset-dialog.js :: _timeHtml(estAll)": "_timeHtml escapes its title and formats a number",
  "subset-dialog.js :: samples.length": "a number",
  "subset-dialog.js :: fmt(upTo)": "a formatted number",
  "subset-dialog.js :: o.op": "an operator from SUBSET_OPS, constants",
  "utils/dataset-browser.js :: labels[kind]": "constant labels",
  "utils/panel-surface.js :: severity": "a severity word from the coverage model",
  "utils/panel-surface.js :: body": "built above; every line goes through escapeHtml",
  "utils/panel-surface.js :: todo": "actionButtons escapes its labels and actions",
};

test("every place the page makes markup from a string escapes what is not constant", () => {
  const unreviewed = [];
  const used = new Set();
  for (const file of walk(ROOT)) {
    const rel = relative(ROOT, file);
    for (const s of findSinks(readFileSync(file, "utf8"))) {
      for (const piece of s.pieces) {
        const key = `${rel} :: ${piece}`;
        if (key in ALLOW) { used.add(key); continue; }
        unreviewed.push(`${rel}:${s.line}  ${s.sink} ...  piece: ${piece}`);
      }
    }
  }
  assert.deepEqual(unreviewed, [], "markup built from a value that is not escaped: wrap it in escapeHtml (utils/escape-html.js), " +
    "build the element with textContent, or review it and add it to ALLOW with the reason");
  const stale = Object.keys(ALLOW).filter(k => !used.has(k));
  assert.deepEqual(stale, [], "ALLOW entries nothing uses any more: remove them");
});

test("the scanner reads templates, conditionals, sums and escaping calls", () => {
  assert.deepEqual(unsafePieces("`<b>${escapeHtml(a)}</b>`"), []);
  assert.deepEqual(unsafePieces("`<b>${a}</b>`"), ["a"]);
  assert.deepEqual(unsafePieces("`<b title=\"${t}\">${escapeHtml(a)}</b>`"), ["t"]);
  assert.deepEqual(unsafePieces("`${ok ? `<i>${x}</i>` : ''}`"), ["x"]);
  assert.deepEqual(unsafePieces("`${ok ? `<i>${escapeHtml(x)}</i>` : ''}`"), []);
  assert.deepEqual(unsafePieces("'<b>' + name + '</b>'"), ["name"]);
  assert.deepEqual(unsafePieces("'<b>' + escapeHtml(name) + '</b>'"), []);
  assert.deepEqual(unsafePieces("''"), []);
  assert.deepEqual(unsafePieces("`<ul>${rows.map(r => `<li>${r}</li>`).join('')}</ul>`"), ["r"]);
  assert.deepEqual(unsafePieces("`<ul>${rows.map(r => `<li>${escapeHtml(r)}</li>`).join('')}</ul>`"), []);
  assert.deepEqual(unsafePieces("a || '<i></i>'"), ["a"]);
  assert.deepEqual(unsafePieces("html"), ["html"]);
});

test("the scanner finds each kind of sink", () => {
  const src = [
    "el.innerHTML = `<b>${a}</b>`;",
    "el.outerHTML = '<p>' + b + '</p>';",
    "el.insertAdjacentHTML('afterbegin', `<i>${c}</i>`);",
    "$el.html(`<u>${d}</u>`);",
    "el.innerHTML = '';",
    "// el.innerHTML = `${skipped}`;",
    "x.innerHTML += `<s>${e}</s>`;",
  ].join("\n");
  const found = findSinks(src).flatMap(s => s.pieces);
  assert.deepEqual(found, ["a", "b", "c", "d", "e"]);
});

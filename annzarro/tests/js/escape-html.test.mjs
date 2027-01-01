import { test } from "node:test";
import assert from "node:assert/strict";

const { escapeHtml, htmlToText, isSafeId, layoutWithSafeIds } = await import("../../../static/js/utils/escape-html.js");

const IMG = "<img src=x onerror=window.__pwned=1>";
const BREAK = '"><svg onload=window.__pwned=1>';

test("escapeHtml leaves no character that opens a tag or ends a quoted attribute", () => {
  for (const payload of [IMG, BREAK, "a'b", "<<script>>", "&lt;"]) {
    const out = escapeHtml(payload);
    assert.ok(!/[<>"']/.test(out), out);
  }
  assert.equal(escapeHtml(IMG), "&lt;img src=x onerror=window.__pwned=1&gt;");
  assert.equal(escapeHtml("&lt;"), "&amp;lt;", "an entity is shown, not decoded");
});

test("escapeHtml of null, undefined, numbers and plain names", () => {
  assert.equal(escapeHtml(null), "");
  assert.equal(escapeHtml(undefined), "");
  assert.equal(escapeHtml(0), "0");
  assert.equal(escapeHtml(1.5), "1.5");
  assert.equal(escapeHtml("CD3E"), "CD3E");
  assert.equal(escapeHtml("T & B cells"), "T &amp; B cells");
});

test("the old import path still has escapeHtml", async () => {
  const old = await import("../../../static/js/utils/session-permissions.js");
  assert.equal(old.escapeHtml, escapeHtml);
});

test("htmlToText undoes escapeHtml after the tags a renderer wrote are dropped", () => {
  for (const name of [IMG, BREAK, "a'b", "T & B", "&lt;already&gt;", "plain"]) {
    assert.equal(htmlToText(escapeHtml(name)), name, name);
    assert.equal(htmlToText(`<span class="x">${escapeHtml(name)}</span>`), name, name);
  }
  assert.equal(htmlToText('<span class="text-muted">N/A</span>'), "N/A");
  assert.equal(htmlToText(null), "");
  assert.equal(htmlToText(undefined), "");
  // one pass: an entity that spells another is not decoded twice
  assert.equal(htmlToText("&amp;lt;"), "&lt;");
});

test("isSafeId accepts the ids the app makes and nothing that is markup or a selector", () => {
  for (const id of ["cell-plot-1700000000000", "gene-table-1_2", "cell-plot-A", "x"]) assert.ok(isSafeId(id), id);
  for (const id of [IMG, BREAK, 'cell-plot-"', "a b", "a.b", "a:b", "a[b]", "", "a".repeat(121), 7, null, undefined, {}]) {
    assert.ok(!isSafeId(id), String(id));
  }
});

test("layoutWithSafeIds returns a layout of safe ids as it is", () => {
  const layout = { hierarchy: [{ type: "tile", id: "cell-plot-1" }], controlState: { "cell-plot-1": true },
    panelConfigs: { "cell-plot-1": { id: "cell-plot-1", title: IMG } } };
  assert.equal(layoutWithSafeIds(layout), layout);
  assert.equal(layoutWithSafeIds(null), null);
  assert.equal(layoutWithSafeIds(undefined), undefined);
});

test("layoutWithSafeIds renames an unsafe id everywhere, including a reference to it", () => {
  const bad = 'cell-plot-"><img src=x onerror=window.__pwned=1>';
  const layout = {
    hierarchy: [{ type: "split", direction: "horizontal", children: [
      { type: "tile", id: bad }, { type: "tile", id: "cell-table-2" }] }],
    controlState: { [bad]: true, "cell-table-2": false },
    panelConfigs: { [bad]: { id: bad, title: IMG }, "cell-table-2": { id: "cell-table-2", tableFilter: bad } },
  };
  const out = layoutWithSafeIds(layout);
  const json = JSON.stringify(out);
  const newId = out.hierarchy[0].children[0].id;
  assert.ok(isSafeId(newId), newId);
  assert.ok(newId.startsWith("cell-plot-"), "the type prefix is kept: the panel type is read from it");
  assert.deepEqual(Object.keys(out.panelConfigs).sort(), [newId, "cell-table-2"].sort());
  assert.equal(out.panelConfigs[newId].id, newId);
  assert.equal(out.panelConfigs["cell-table-2"].tableFilter, newId);
  assert.ok(newId in out.controlState);
  assert.equal(out.panelConfigs[newId].title, IMG, "a title is data, not an id: kept as it was");
  assert.ok(!json.includes(bad));
  assert.equal(layout.hierarchy[0].children[0].id, bad, "the input is not changed");
});

test("two unsafe ids that clean to the same name stay two panels", () => {
  const layout = { hierarchy: [{ type: "tile", id: "cell-plot-a<" }, { type: "tile", id: "cell-plot-a>" }],
    panelConfigs: { "cell-plot-a<": {}, "cell-plot-a>": {} } };
  const out = layoutWithSafeIds(layout);
  const ids = out.hierarchy.map(n => n.id);
  assert.equal(new Set(ids).size, 2);
  assert.ok(ids.every(isSafeId));
  assert.deepEqual(Object.keys(out.panelConfigs).sort(), [...ids].sort());
});

const { plotlyText, plotlyTexts } = await import("../../../static/js/utils/escape-html.js");

test("plotlyText shows Plotly's tags, entities and templates as typed", () => {
  assert.equal(plotlyText("<b>x</b>"), "&lt;b>x&lt;/b>");
  assert.equal(plotlyText('<a href="https://example.com">l</a>'), '&lt;a href="https://example.com">l&lt;/a>');
  assert.equal(plotlyText("a&amp;b"), "a&amp;\u200bamp;b", "Plotly reads the entities of an image a second time");
  assert.equal(plotlyText("a&#39;b"), "a&amp;\u200b#39;b");
  assert.equal(plotlyText("B & T; A&B"), "B &amp; T; A&amp;B", "an & that begins no entity stays as it is");
  assert.equal(plotlyText("%{x}"), "%​{x}");
  assert.equal(plotlyText("100%"), "100%");
  assert.equal(plotlyText("{x}"), "{x}");
  assert.equal(plotlyText(null), "");
  assert.equal(plotlyText(12), "12");
  assert.ok(!/<[a-z/]/i.test(plotlyText("x<b>y</b><br>z")), "no tag survives");
});

test("plotlyTexts returns the same list when nothing needs it, else a copy", () => {
  const plain = ["a", "b", ""];
  assert.equal(plotlyTexts(plain), plain);
  const marked = ["a", "<i>b</i>", "%{y}"];
  const out = plotlyTexts(marked);
  assert.notEqual(out, marked);
  assert.deepEqual(out, ["a", "&lt;i>b&lt;/i>", "%​{y}"]);
  assert.deepEqual(marked, ["a", "<i>b</i>", "%{y}"], "the input is not changed");
});

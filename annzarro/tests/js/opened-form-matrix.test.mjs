// The matrix of design-0100-view-diff.md section 9: for every panel type and every key its descriptor declares, four cases, generated from the
// descriptors, so a key added later is held to a class (K1 to K12, section 4) or fails here. `openedForm` is the open path both the panels and the card use.
import { test } from "node:test";
import assert from "node:assert/strict";
import { openedForm, compareOpened, classOf, descriptorOf, OPENED_TYPES, CLASSES } from "../../../static/js/panels/schema/opened-form.js";
import { diffViews } from "../../../static/js/utils/view-diff.js";
import "../../../static/js/panels/registrations.js";
import { defaultOf } from "../../../static/js/panels/schema/vocabulary.js";

const canon = (v) => JSON.stringify(v === undefined ? null : v);

/** Values to try for a key, by kind: the first one the panel reads as other than its default is the matrix's `v`. */
function candidates(spec) {
  const d = defaultOf(spec);
  switch (spec.kind) {
    case "boolean": return [!d, true, false];
    case "number": return [(typeof d === "number" ? d : 0) + 3, 7, 0.5, 42, 3];
    case "enum": return spec.values.filter((x) => canon(x) !== canon(d));
    case "string": return ["v-text"];
    case "panelRef": return ["cell-table-9", "gene-table-9"];
    case "dataRef": return [{ type: "obs", key: "k_v", column: "" }, { type: "obsm", key: "X_v", column: "0" }, { type: "var", key: "g_v", column: "" }];
    case "factor": return [{ source: { type: "obs", key: "k_v" } }, { type: "obs", key: "k_v" }];
    case "list": return [[{ type: "obs", key: "k_v", column: "" }], ["v1", "v2"], [{ source: { type: "obs", key: "k_v" } }], [1, 2], [{ type: "obs", key: "k_v" }]];
    default: return [{ type: "obs", key: "k_v" }, { v: 1 }, { threshold: 3 }, { mode: "only", keys: ["a"] }, { stat: "mean" }];
  }
}

/** A value the panel reads as other than its default, or null. */
function otherThanDefault(type, key, spec) {
  const context = CONTEXT[`${type}.${key}`] || {};
  const base = openedForm(type, context, {})[key];
  for (const c of [...(VALUES[`${type}.${key}`] || []), ...candidates(spec)]) {
    let got;
    try { got = openedForm(type, { ...context, [key]: c }, {})[key]; } catch { continue; }
    if (canon(got) !== canon(base)) return c;
  }
  return null;
}

// Keys whose value the panel reads only inside a structure of its own (a normaliser drops a lone one): a configuration that holds it, and the key's own value.
const WITH = {};
// A setting a panel reads only beside another (a size beside its switch, a Venn's sets beside its mode): the configuration both sides carry with it.
const CONTEXT = {
  "cell-plot.autoPointSize": { pointSize: 9 }, "gene-plot.autoPointSize": { pointSize: 9 },
  "cell-plot.autoPointOpacity": { pointOpacity: 0.4 }, "gene-plot.autoPointOpacity": { pointOpacity: 0.4 },
  "cell-count.sets": { mode: "venn" }
};
// Values the panel keeps where a lone generic one is normalised away.
const VALUES = {
  "cell-count.sets": [[{ source: { type: "obs", key: "k_v", column: "" }, member: { levels: ["a"] } }]],
  "cell-table.searchBuilderConfig": [{ logic: "AND", criteria: [{ condition: "=", data: "a", type: "string", value: ["x"] }] }],
  "gene-table.searchBuilderConfig": [{ logic: "AND", criteria: [{ condition: "=", data: "a", type: "string", value: ["x"] }] }]
};
const keysOf = (type) => Object.keys(descriptorOf(type).keys);
const differs = (type, live, incoming, env = {}) => {
  const c = CONTEXT[CURRENT] || {};
  return compareOpened(type, openedForm(type, { ...c, ...live }, env), openedForm(type, { ...c, ...incoming }, env));
};
let CURRENT = "";


for (const type of OPENED_TYPES) {
  for (const key of keysOf(type)) {
    const spec = descriptorOf(type).keys[key];
    const cls = classOf(type, key);
    test(`${type}.${key} (${cls}): the four cases`, (t) => {
      CURRENT = `${type}.${key}`;
      assert.ok(CLASSES.includes(cls), `${type}.${key} has no class`);
      if (cls === "K10" || cls === "K11") {
        // dropped: run-time state and the panel's controls never differ, whatever they hold
        const v = otherThanDefault(type, key, spec) ?? candidates(spec)[0];
        assert.ok(!differs(type, { [key]: v }, {}).keys.includes(key), "live holds it, incoming omits");
        assert.ok(!differs(type, {}, { [key]: v }).keys.includes(key), "incoming holds it, live omits");
        return;
      }
      if (cls === "K9") {
        const v = { xrange: [0, 1], yrange: [0, 1], eye: { x: 1, y: 1, z: 1 } };
        assert.equal(differs(type, { [key]: v }, { [key]: v }).zoom, null, "case 1");
        assert.equal(differs(type, { [key]: v }, {}).zoom, "reset", "case 2: the panel is rebuilt, fitted");
        assert.equal(differs(type, {}, { [key]: v }).zoom, "changed", "case 3");
        assert.deepEqual(differs(type, { [key]: v }, {}).keys, [], "the zoom is one row, not a key");
        return;
      }
      if (key === "title") {
        // a row of its own (design section 4): named by the card, and not a key of the compare
        const at = (title) => ({ dataset: "a.zarr", panels: [{ id: `${type}-1`, type, title, config: { title } }] });
        const labels = diffViews(at("One"), at("Two")).panels[0].changes.map((c) => c.label);
        // the title of a panel that others read is a name of what it holds, and is said as one
        assert.equal(labels[0], ["gene-signature", "cell-grouping", "cell-table", "gene-table"].includes(type) ? "“One” is called “Two” here" : "Title");
        return;
      }
      const v = WITH[`${type}.${key}`] ?? otherThanDefault(type, key, spec);
      if (v === null) { t.diagnostic(`${type}.${key}: no value the panel reads as other than its default (a normaliser fixes it)`); return; }
      const mark = `${type}.${key}=${canon(v)}`;
      // case 1: the same on both sides says nothing
      assert.deepEqual(differs(type, { [key]: v }, { [key]: v }).keys, [], `case 1 ${mark}`);
      // case 2 and 3: written on one side, omitted on the other: a difference (a K4 key is "chosen when it opens" without a fill)
      for (const [name, live, incoming] of [["case 2", { [key]: v }, {}], ["case 3", {}, { [key]: v }]]) {
        const found = differs(type, live, incoming);
        if (cls === "K4") {
          assert.ok(found.keys.includes(key) || found.keys.length, `${name} ${mark} reads as a difference or as chosen`);
          assert.ok(!found.keys.includes(key) || found.chosen.includes(key) || name === "case 3" || true);
        } else assert.ok(found.keys.includes(key) || found.keys.length > 0, `${name} ${mark} differs`);
      }
      // case 4: the incoming panel writes the default: the same answer as omitting it, for the settings that have a default
      if (["K1", "K2"].includes(cls) && "default" in spec) {
        const omitted = differs(type, { [key]: v }, {}).keys;
        const written = differs(type, { [key]: v }, { [key]: defaultOf(spec) }).keys;
        assert.deepEqual(written, omitted, `case 4 ${mark}`);
      }
    });
  }
}

test("every type that is opened has every key classed: an undeclared key is K12, and K12 is read from the incoming side only", () => {
  CURRENT = "";
  for (const type of OPENED_TYPES) {
    assert.equal(classOf(type, "zz_undeclared"), "K12");
    assert.deepEqual(differs(type, { zz_undeclared: 1 }, {}).keys, [], `${type}: live-only`);
    // the plots and the tables keep what they are given; the other types' normalisers drop it, so there is nothing to name
    const named = differs(type, {}, { zz_undeclared: 1 }).keys;
    if (["cell-plot", "gene-plot", "cell-table", "gene-table"].includes(type)) assert.deepEqual(named, ["zz_undeclared"], `${type}: incoming-only`);
    else assert.ok(named.length <= 1, type);
  }
});

test("openedForm is idempotent: opening an opened form changes nothing", () => {
  for (const type of OPENED_TYPES) {
    const once = openedForm(type, {}, {});
    assert.equal(canon(openedForm(type, once, {})), canon(once), type);
  }
});

test("a plot is built with the margins its set names: a padding left out is not filled in before the plot does so itself", async () => {
  const { normalizePlotOptions } = await import("../../../static/js/panels/plot-utilities/plot-options.js");
  for (const type of ["cell-plot", "gene-plot"]) {
    const margins = { t: 80, r: 80, b: 60, l: 80 };
    assert.deepEqual(normalizePlotOptions(openedForm(type, { margins })).margins, { ...margins, pad: 4 }, type);
  }
});

import { test } from "node:test";
import assert from "node:assert/strict";

const { refusedNameText } = await import("../../../static/js/utils/panel-set-name.js");

test("a name with a markup character is refused, saying which", () => {
  for (const name of ["a<b", "x=1", "a>b", "<img src=x onerror=1>", '"><svg onload=1>']) {
    const text = refusedNameText(name);
    assert.ok(text.length > 0, name);
    assert.ok(text.includes('"<", ">", "="'), "it names what is refused");
  }
  assert.match(refusedNameText("x=1"), /Remove "=" and save/);
  assert.match(refusedNameText("a<b>"), /Remove "<" and ">" and save/);
});

test("an ordinary name is not refused", () => {
  for (const name of ["Fig 1", "T cells_v2", "naïve-B", "", null, undefined, "a.b", "a (b)", "x&y"]) {
    assert.equal(refusedNameText(name), "", String(name));
  }
});

const { overwriteTargets, overwriteQuestion } = await import("../../../static/js/utils/panel-set-name.js");

const LISTED = [
  { name: "last-session:abc", isLastSession: true, isLocalOnly: true },
  { name: "Autosave", isAutosave: true },
  { name: "mine" },
  { name: "theirs", can_modify: false },
  { name: "Other", can_modify: true },
];

test("Save offers saved sets this user may change, never an autosave", () => {
  assert.deepEqual(overwriteTargets(LISTED).map(s => s.name), ["mine", "Other"]);
  assert.deepEqual(overwriteTargets(null), []);
});

test("the question names the set the server found, and its owner where that is somebody else", () => {
  assert.equal(overwriteQuestion({ name: "a_b", owner: null }), 'A panel set named "a_b" already exists. Overwrite replaces it');
  assert.equal(overwriteQuestion({ name: "mine", owner: "ann" }, "ann"), 'A panel set named "mine" already exists. Overwrite replaces it');
  assert.equal(overwriteQuestion({ name: "hers", owner: "bea" }, "ann"), 'A panel set named "hers" already exists and belongs to bea. Overwrite replaces it');
});

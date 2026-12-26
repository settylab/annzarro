import { test } from "node:test";
import assert from "node:assert/strict";
import { cleanDescription, MAX_DESCRIPTION_CHARS } from "../../../static/js/utils/set-description.js";
import { noticeText, NOTICE_CHARS } from "../../../static/js/ui/change-card.js";
import { normalizeView } from "../../../static/js/utils/deeplink.js";

test("the limit is the server's 2,000", () => assert.equal(MAX_DESCRIPTION_CHARS, 2000));

test("text is kept, trimmed; line breaks and tabs stay; other control characters go", () => {
  assert.equal(cleanDescription("  a\tb\nc\x00\x07d\x1b  "), "a\tb\ncd");
});

test("what is not text, or is empty, gives nothing", () => {
  for (const v of [undefined, null, 4, [], {}, true, "", " \n\t ", "\x00"]) assert.equal(cleanDescription(v), "");
});

test("it is cut at 2,000 characters, counting a character once, not its UTF-16 units", () => {
  assert.equal(cleanDescription("x".repeat(2600)).length, 2000);
  const emoji = cleanDescription("\u{1F9EC}".repeat(2100));
  assert.equal(Array.from(emoji).length, 2000);
  assert.ok(!/[\ud800-\udbff]$/.test(emoji), "no half of a pair at the cut");
});

test("markup stays the characters it is: it is shown as text, so cleaning neither parses nor escapes it", () => {
  const html = '<img src=x onerror="alert(1)"><script>1</script>';
  assert.equal(cleanDescription(html), html);
});

test("a notice shows one line, cut with an ellipsis", () => {
  assert.equal(noticeText("a\n\nb   c"), "a b c");
  assert.equal(noticeText(""), "");
  assert.equal(noticeText(null), "");
  const long = noticeText("w".repeat(500));
  assert.equal(Array.from(long).length, NOTICE_CHARS);
  assert.ok(long.endsWith("…"));
  assert.equal(noticeText("short"), "short");
});

test("a link's view keeps a description as cleaned text, and none when there is none", () => {
  const layout = { v: 1, hierarchy: [{ type: "tile", id: "cell-plot-1" }], controlState: {}, panelConfigs: { "cell-plot-1": {} } };
  assert.equal(normalizeView({ v: 2, layout, description: " Two panels.\x00 " }).description, "Two panels.");
  assert.equal(normalizeView({ v: 2, layout, description: "y".repeat(3000) }).description.length, 2000);
  for (const v of [undefined, 5, ["a"], "", "  "]) assert.ok(!("description" in normalizeView({ v: 2, layout, description: v })));
});

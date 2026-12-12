import { test } from "node:test";
import assert from "node:assert/strict";
import { createCardExtras } from "../../../static/js/app/card-extras.js";

const cards = createCardExtras({ sessionManager: { captureView: () => ({}) }, keptWhere: () => [] });

test("aboutIt ends a notice with the description, and with the lead alone when there is none", () => {
    assert.equal(cards.aboutIt("Two\nlines"), " About it: Two lines");
    assert.equal(cards.aboutIt("Two\nlines", " Lead."), " Lead. About it: Two lines");
    assert.equal(cards.aboutIt("", " Lead."), " Lead.");
    assert.equal(cards.aboutIt(undefined), "");
});

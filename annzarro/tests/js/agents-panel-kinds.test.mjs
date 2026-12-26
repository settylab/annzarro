// The kind names of the Agents panel come from the schema labels (M2-CONTRACT 3c, 4): every panel type the schema describes must have one.
import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync } from "node:fs";

const dir = new URL("../../../static/js/panels/schema/", import.meta.url);
const { kindLabel } = await import("../../../static/js/agents/panel-kinds.js");

test("every panel type of the schema has its label in the kind table; anything else reads Panel", async () => {
    let seen = 0;
    for (const name of readdirSync(dir).filter((n) => n.endsWith(".js"))) {
        const { descriptor } = await import(new URL(name, dir));
        if (!descriptor || typeof descriptor.type !== "string") continue;
        seen += 1;
        assert.equal(kindLabel(descriptor.type), descriptor.label, `${descriptor.type} is missing from panels-kinds.js`);
    }
    assert.ok(seen >= 9, `only ${seen} descriptors found`);
    for (const odd of ["constructor", "__proto__", "", null, undefined, 7]) assert.equal(kindLabel(odd), "Panel");
});

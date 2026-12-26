// The Agents button where agents are switched on and could not start: it says so, and its dialog gives the reason and the command.
// Run: `node --test annzarro/tests/js/agents-cannot-start.test.mjs`.
import assert from "node:assert/strict";
import test, { beforeEach, afterEach } from "node:test";
import { install } from "./agents-minidom.mjs";

beforeEach(() => { install(); });
afterEach(() => { delete globalThis.document; delete globalThis.bootstrap; });

const words = async (answer) => {
    const { cannotStartParts } = await import("../../../static/js/agents/cannot-start.js");
    const parts = cannotStartParts(answer);
    return { parts, text: parts.map((p) => p.textContent).join("\n") };
};

test("the reason and the exact command are shown, the command on its own in a code block", async () => {
    const { parts, text } = await words({ cannot_start: true, reason: "/home/u/.annzarro can be written by other users (mode 0775)", fix: "chmod go-w /home/u/.annzarro", advice: null });
    assert.match(text, /can be written by other users \(mode 0775\)/);
    const code = parts.flatMap((p) => p.all()).filter((n) => n.tagName === "CODE");
    assert.equal(code.length, 1);
    assert.equal(code[0].textContent, "chmod go-w /home/u/.annzarro");
    assert.match(text, /restart AnnZarro/);
});

test("a reason without a command gives its advice and no code block", async () => {
    const { parts, text } = await words({ cannot_start: true, reason: "127.0.0.1:8000 is held by another program", fix: null, advice: "Stop that program, or start AnnZarro on another port." });
    assert.match(text, /held by another program/);
    assert.match(text, /another port/);
    assert.equal(parts.flatMap((p) => p.all()).filter((n) => n.tagName === "CODE").length, 0);
});

test("where AnnZarro goes on by itself, nobody is told to restart it", async () => {
    install();
    const { cannotStartParts } = await import("../../../static/js/agents/cannot-start.js");
    const text = cannotStartParts({ reason: "AnnZarro cannot read /x/agents.json", advice: "Put back a copy" }, { running: true }).map((p) => p.textContent).join("\n");
    assert.match(text, /agents\.json/);
    assert.doesNotMatch(text, /restart/);
});

test("a viewer who is not told the reason is told where it is", async () => {
    const { text } = await words({ cannot_start: true });
    assert.match(text, /Ask whoever runs this AnnZarro/);
    assert.match(text, /log/);
    assert.doesNotMatch(text, /undefined|null/);
});

test("server text is text, never markup", async () => {
    const { text } = await words({ cannot_start: true, reason: "<img src=x onerror=alert(1)>", fix: "<b>x</b>", advice: null });
    assert.ok(text.includes("<img src=x onerror=alert(1)>") && text.includes("<b>x</b>"));
});

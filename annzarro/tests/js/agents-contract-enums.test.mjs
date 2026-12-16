// The page's enumerations held to the server's contract (design 0.10.0, one source; review F2 and the page half of F7).
// A word the server's enumerations name must reach the page through contract.js, not be typed again: the scan below fails on a quoted
// member word in the code of these modules, and the behaviour tests fail when the page's value set differs from the contract's.
// Run: `node --test annzarro/tests/js/agents-contract-enums.test.mjs`.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import { install } from './agents-minidom.mjs';
import { enums, limits } from '../../../static/js/agents/contract.js';

install();
globalThis.window ??= { addEventListener() {}, removeEventListener() {} };
globalThis.fetch = () => new Promise(() => {});

const { claimKind, claimable } = await import('../../../static/js/agents/draw-pick.js');
const { statusRows } = await import('../../../static/js/agents/draw-rows.js');

const AGENTS = new URL('../../../static/js/agents/', import.meta.url);
const read = (rel) => fs.readFileSync(new URL(rel, AGENTS), 'utf8');
const sorted = (xs) => [...xs].sort();

test('claimKind answers only members of enums.claimKinds, and every member', () => {
    const answers = new Set();
    for (const visible of [true, false]) {
        for (const dataset of ['', 'a/b', 'b', 'x/a/b', 'other']) {
            for (const wanted of ['', 'b', 'a/b', 'nope']) answers.add(claimKind({ dataset: wanted }, { visible, dataset }));
        }
    }
    assert.deepEqual(sorted(answers), sorted(enums.claimKinds));
});

test('claimable takes exactly the statuses of enums.renderClaimable', () => {
    const taken = [...enums.renderActive, ...enums.renderFinal].filter((status) => claimable({ renders: [{ id: 'r', status }] }));
    assert.deepEqual(sorted(taken), sorted(enums.renderClaimable));
});

test('the status rows show exactly the phases of enums.drawPhases', () => {
    const shown = [...enums.renderActive, ...enums.renderFinal].filter((status) => statusRows([{ id: 'r', status, agent: 'A' }], () => false).length);
    assert.deepEqual(sorted(shown), sorted(enums.drawPhases));
    for (const phase of enums.drawPhases) assert.ok(enums.renderActive.includes(phase), `${phase} is an active render status`);
});

test('the link rule and the server limit are one number (MAX_PANELS = limits.unaskedPanels)', () => {
    const open = read('../app/open-view.js');
    const typed = open.match(/const MAX_PANELS = (\d+);/);
    assert.ok(typed, 'open-view.js declares MAX_PANELS');
    assert.equal(Number(typed[1]), limits.unaskedPanels);
});

test('the proposal card takes MANY from open-view.js, not from the server limit', () => {
    const card = read('proposal-card.js').split('\n').filter((l) => !/^\s*(\/\/|\*|\/\*)/.test(l)).join('\n');
    assert.match(card, /import\s*\{[^}]*\bMAX_PANELS\b[^}]*\}\s*from\s*'\.\.\/app\/open-view\.js'/);
    assert.doesNotMatch(card, /limits\.unaskedPanels/);
});

// Quoted exact member words allowed in code, with the reason. Words inside longer sentences are not matched at all.
const ALLOWED = {
    'panel-waiting.js': { drawing: 'the name of the drawing hook (agentHook), not a render status' },
    'proposal-apply.js': {
        failed: 'the fallback of an apply outcome when the server gave no error code, not a render status',
        cancelled: 'an apply outcome of the page (the open was cancelled), not a render status',
    },
    'proposal-card.js': { hidden: 'the DOM attribute name of removeAttribute' },
};
const FILES = ['draw-pick.js', 'draw-run.js', 'draw-rows.js', 'panel-waiting.js', 'polling.js', 'proposal-apply.js', 'proposal-card.js'];

function code(text) {
    return text.replace(/\/\*[\s\S]*?\*\//g, (block) => block.replace(/[^\n]/g, '')).split('\n').map((l) => l.replace(/(^|\s)\/\/.*$/, '$1')).join('\n');
}

test('no module types a member word of an enumeration of the contract in its code', () => {
    const members = new Set(Object.values(enums).flat());
    const found = [];
    for (const file of FILES) {
        code(read(file)).split('\n').forEach((line, i) => {
            for (const m of line.matchAll(/(['"`])([A-Za-z_]+)\1/g)) {
                if (members.has(m[2]) && !(ALLOWED[file] && ALLOWED[file][m[2]])) found.push(`${file}:${i + 1} '${m[2]}'`);
            }
        });
    }
    assert.deepEqual(found, []);
});

test('each module that reads an enumeration imports it from the contract', () => {
    for (const file of ['draw-pick.js', 'draw-run.js', 'draw-rows.js', 'panel-waiting.js', 'polling.js', 'proposal-apply.js']) {
        assert.match(read(file), /from '\.\/contract\.js'/, file);
    }
});

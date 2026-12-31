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
            for (const is_open of [true, false]) answers.add(claimKind({ dataset: 'b', is_open, held_against: 'x/a/b' }, { visible, dataset }));
        }
    }
    assert.deepEqual(sorted(answers), sorted(enums.claimKinds));
});

test('claimable takes exactly the statuses of enums.renderClaimable', () => {
    const taken = [...enums.renderActive, ...enums.renderFinal].filter((status) => claimable({ renders: [{ id: 'r', status }] }));
    assert.deepEqual(sorted(taken), sorted(enums.renderClaimable));
});

test('the status rows show what a page may take and the phases of enums.drawPhases', () => {
    const shown = [...enums.renderActive, ...enums.renderFinal].filter((status) => statusRows([{ id: 'r', status, agent: 'A' }], () => false).length);
    assert.deepEqual(sorted(shown), sorted([...enums.renderClaimable, ...enums.drawPhases]));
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

// Quoted exact member words allowed in code, each with its reason. An allowance is either the text of a line (ALLOWED_LINES: a substring of
// the code of the line, in the module named) or a `// enum-scan-ok: reason` marker at the end of the line itself. Words inside longer
// sentences are not matched at all. A test below holds every allowance to a line that still has a member word to excuse.
const ALLOWED_LINES = [
    { file: 'panel-waiting.js', text: "agentHook('drawing')", reason: 'the name of the drawing hook (agentHook), not a render status' },
    { file: 'proposal-apply.js', text: "|| 'failed'", reason: 'the fallback of an apply outcome when the server gave no error code, not a render status' },
    { file: 'proposal-apply.js', text: "{ status: 'cancelled' }", reason: 'an apply outcome of the page (the open was cancelled), not a render status' },
    { file: 'proposal-card.js', text: "removeAttribute('hidden')", reason: 'the DOM attribute name of removeAttribute' },
    { file: '*', text: "addEventListener('change'", reason: 'the DOM event name, not a level or a mode' },
    { file: 'draw-boot.js', text: "setAgentHook('drawing'", reason: 'the name of the drawing hook, not a render status' },
    { file: 'panel.js', text: "section('drawing'", reason: 'the name of a section of the panel, not a render status' },
    { file: '*', text: "document.visibilityState === 'visible'", reason: 'the DOM visibility state, not a claim kind' },
    { file: 'panel-agents.js', text: "images: 'ask'", reason: 'the default of the image policy of a dataset scope, not a level' },
    { file: 'images-select.js', text: "policy.images === 'ask'", reason: 'the image policy of a dataset scope (ask, on, off), not a level' },
    { file: '../app/open-view.js', text: "status: 'cancelled'", reason: 'an outcome of the page (the open was cancelled), not a render status' },
    { file: '../app/open-view.js', text: "status === 'cancelled'", reason: 'an outcome of the page (the open was cancelled), not a render status' },
];
const MARKER = /\/\/\s*enum-scan-ok:\s*\S.{9,}/;

const AGENT_FILES = fs.readdirSync(AGENTS).filter((f) => f.endsWith('.js') && f !== 'contract.js' && f !== 'enum-names.js').sort();

// The modules of static/js/app (and of the other folders) that a scanned module imports with a relative path: they type members too.
function importedOutside() {
    const out = new Set();
    for (const file of AGENT_FILES) {
        for (const m of read(file).matchAll(/from\s+'(\.\.\/[a-z-]+\/[A-Za-z0-9._-]+\.js)'/g)) out.add(m[1]);
    }
    return [...out].sort();
}
const SCANNED = [...AGENT_FILES, ...importedOutside()];

function code(text) {
    return text.replace(/\/\*[\s\S]*?\*\//g, (block) => block.replace(/[^\n]/g, '')).split('\n').map((l) => l.replace(/(^|\s)\/\/.*$/, '$1')).join('\n');
}

// every quoted member word of the contract on a line of the code of a module: [{file, n, word, raw, line}]
function memberWords(files) {
    const members = new Set(Object.values(enums).flat());
    const hits = [];
    for (const file of files) {
        const raw = read(file).split('\n');
        code(read(file)).split('\n').forEach((line, i) => {
            for (const m of line.matchAll(/(['"`])([A-Za-z_]+)\1/g)) {
                if (members.has(m[2])) hits.push({ file, n: i + 1, word: m[2], raw: raw[i], line });
            }
        });
    }
    return hits;
}
const excused = (h) => MARKER.test(h.raw) || ALLOWED_LINES.some((a) => (a.file === '*' || a.file === h.file) && h.line.includes(a.text));

test('the scan walks every .js of static/js/agents (not a list) and the modules they import from outside it', () => {
    assert.ok(AGENT_FILES.length > 30, `found ${AGENT_FILES.length} modules`);
    for (const file of ['button-state.js', 'proposal-auto.js', 'panel-levels.js', 'levels-hold.js', 'polling.js', 'panel-agents.js']) assert.ok(AGENT_FILES.includes(file), file);
    assert.ok(!AGENT_FILES.includes('contract.js') && !AGENT_FILES.includes('enum-names.js'));
    assert.ok(SCANNED.some((f) => f.startsWith('../')), 'a module imported from outside agents/ is scanned');
});

test('no module types a member word of an enumeration of the contract in its code', () => {
    const found = memberWords(SCANNED).filter((h) => !excused(h)).map((h) => `${h.file}:${h.n} '${h.word}'`);
    assert.deepEqual(found, []);
});

test('every allowance still excuses a member word, and every marker has a reason', () => {
    const hits = memberWords(SCANNED);
    for (const a of ALLOWED_LINES) {
        assert.ok(a.reason && a.reason.length > 8, `${a.text} has a reason`);
        assert.ok(hits.some((h) => (a.file === '*' || a.file === h.file) && h.line.includes(a.text)), `the allowance ${a.file} ${a.text} matches no line with a member word`);
    }
    for (const file of SCANNED) {
        read(file).split('\n').forEach((raw, i) => {
            if (!/enum-scan-ok/.test(raw)) return;
            assert.match(raw, MARKER, `${file}:${i + 1} a marker names its reason`);
            assert.ok(hits.some((h) => h.file === file && h.n === i + 1), `${file}:${i + 1} the marker is on a line with no member word`);
        });
    }
});

test('every published enumeration is read by at least one module (enums.<name> in code)', () => {
    const sources = SCANNED.map((f) => code(read(f)));
    for (const name of Object.keys(enums)) {
        assert.ok(sources.some((src) => new RegExp(`\\benums\\.${name}\\b`).test(src)), `no module reads enums.${name}`);
    }
    for (const name of ['claimKinds', 'levels', 'proposalModes', 'proposalPhases', 'proposalEnded', 'drawPhases', 'renderFinal', 'renderActive', 'renderClaimable']) {
        assert.ok(name in enums, `${name} is published`);
    }
});

test('proposal-apply.js compares the status of a not_pending error with the proposalEnded enumeration (N6)', () => {
    const src = code(read('proposal-apply.js'));
    const m = src.match(/error\.data\.status === (\w+)\.accepted/);
    assert.ok(m, 'the not_pending branch compares error.data.status with <X>.accepted');
    assert.match(src, new RegExp(`const ${m[1]} = named\\(enums\\.proposalEnded\\)`), `${m[1]} is named(enums.proposalEnded)`);
});

test('each module that reads an enumeration imports it from the contract', () => {
    for (const file of ['draw-pick.js', 'draw-run.js', 'draw-rows.js', 'panel-waiting.js', 'polling.js', 'proposal-apply.js', 'button-state.js', 'proposal-auto.js', 'panel-levels.js', 'levels-hold.js']) {
        assert.match(read(file), /from '\.\/contract\.js'/, file);
    }
});

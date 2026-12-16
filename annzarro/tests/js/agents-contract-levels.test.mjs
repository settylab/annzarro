// The levels, proposal and name rows of the page held to the server's contract (design 0.10.0, one source; rows S13 S14 S19 J15 J17).
// Server owners: levels = annzarro/server/agent/levels.py LEVELS; levelRenewS = levels.py's renewal; unaskedPanels, undosMax, undoWindowS =
// the proposal limits of annzarro/server/agent/ (contract.py reads them); proposalModes / proposalEnded = proposal_form.py / proposal_routes.py;
// nameChars = the server's NAME_CHARS (instance.py). A value changed there must fail here until the page follows.
// Run: `node --test annzarro/tests/js/agents-contract-levels.test.mjs`.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import { install } from './agents-minidom.mjs';
import { enums, limits, ms } from '../../../static/js/agents/contract.js';

install();
// proposal-card and proposal-apply reach session-manager.js, which wants a window at load
globalThis.window ??= { addEventListener() {}, removeEventListener() {} };
globalThis.fetch = () => new Promise(() => {}); // config.js asks the server at load; nothing answers
globalThis.location ??= { origin: 'http://127.0.0.1:1', hostname: '127.0.0.1', pathname: '/', protocol: 'http:', search: '', hash: '' };
const load = (rel) => import(new URL(`../../../static/js/${rel}`, import.meta.url));
const sorted = (xs) => [...xs].sort();
const UPPER = enums.levels.filter((level) => level !== 'ask');

test('S13: RANK is the order of the server levels, CHOICES names each, ELSEWHERE and QUESTION name each level above ask', async () => {
    const { RANK, CHOICES, ELSEWHERE, QUESTION } = await load('agents/panel-levels.js');
    assert.deepEqual(RANK, Object.fromEntries(enums.levels.map((level, i) => [level, i])), 'RANK (panel-levels.js) must be the index in enums.levels');
    assert.deepEqual(sorted(Object.keys(CHOICES)), sorted(enums.levels), 'CHOICES (panel-levels.js) must name every level of enums.levels');
    assert.deepEqual(sorted(Object.keys(ELSEWHERE)), sorted(UPPER), 'ELSEWHERE (panel-levels.js) must name the levels above ask');
    assert.deepEqual(sorted(Object.keys(QUESTION)), sorted(UPPER), 'QUESTION (panel-levels.js) must name the levels above ask');
    assert.deepEqual(CHOICES, { ask: 'Ask every time', add: 'Add panels without asking', change: 'Change this view without asking' });
    assert.equal(ELSEWHERE.add, 'adds panels without asking, in another tab');
    assert.equal(ELSEWHERE.change, 'changes the view without asking, in another tab');
    assert.equal(QUESTION.add, ' add panels to Current panels without asking? ');
    assert.equal(QUESTION.change, ' change this view without asking? ');
});

test('S19: the lease renewal of the page is levelRenewS of the server', async () => {
    const { RENEW_MS } = await load('agents/levels-hold.js');
    assert.equal(RENEW_MS, ms('levelRenewS'), 'RENEW_MS (levels-hold.js) must be ms(levelRenewS)');
});

test('S14/J17: the unasked panels, the modes, the undo window and count, and the name cut are the contract\'s', async () => {
    const card = await load('agents/proposal-card.js');
    assert.equal(card.MANY, limits.unaskedPanels, 'MANY (proposal-card.js) must be limits.unaskedPanels');
    assert.deepEqual(sorted(Object.keys(card.MODE_WORDS)), sorted(enums.proposalModes), 'MODE_WORDS (proposal-card.js) must name enums.proposalModes');
    assert.deepEqual({ ...card.MODE_WORDS }, { replace: 'Replaces this view', add: 'Adds panels, closed' });
    const auto = await load('agents/proposal-auto.js');
    assert.equal(auto.UNDO_WINDOW_MS, ms('undoWindowS'), 'UNDO_WINDOW_MS (proposal-auto.js) must be ms(undoWindowS)');
    assert.equal(auto.UNDOS, limits.undosMax, 'UNDOS (proposal-auto.js) must be limits.undosMax');
    const dom = await load('agents/dom.js');
    assert.equal(dom.AGENT_LINE_MAX, limits.nameChars, 'AGENT_LINE_MAX (dom.js) must be limits.nameChars');
});

test('J15: ENDED_WORDS names the five endings of the server, the words as before', async () => {
    const { ENDED_WORDS } = await load('agents/proposal-apply.js');
    assert.deepEqual(sorted(Object.keys(ENDED_WORDS)), sorted(enums.proposalEnded), 'ENDED_WORDS (proposal-apply.js) must name enums.proposalEnded');
    assert.deepEqual({ ...ENDED_WORDS }, {
        withdrawn: 'The agent withdrew this proposal, so the preview was closed.',
        expired: 'This proposal expired, so the preview was closed.',
        declined: 'This proposal was declined in another tab, so the preview was closed.',
        superseded: 'The agent replaced this proposal with a newer one, so the preview was closed.',
        accepted: 'This proposal was accepted in another tab, so the preview was closed.',
    });
});

// The page reads the contract; none of these modules types the value again.
const source = (rel) => fs.readFileSync(new URL(`../../../static/js/agents/${rel}`, import.meta.url), 'utf8');
const RETYPED = {
    'panel-levels.js': [/\{\s*ask:\s*0/, /ask:\s*'Ask every time'.*\}\s*;/, /^export const (CHOICES|ELSEWHERE|QUESTION) = \{/m],
    'levels-hold.js': [/RENEW_MS\s*=\s*\d/],
    'proposal-card.js': [/MANY\s*=\s*\d/, /MODE_WORDS\s*=\s*\{/, /oneLine\(proposal\.agent,\s*\d/],
    'proposal-apply.js': [/ENDED_WORDS\s*=\s*\{/],
    'proposal-auto.js': [/UNDO_WINDOW_MS\s*=\s*[\d(]/, /UNDOS\s*=\s*\d/],
    'dom.js': [/AGENT_LINE_MAX\s*=\s*\d/],
};
for (const [file, patterns] of Object.entries(RETYPED)) {
    test(`${file} reads the contract and does not retype its values`, () => {
        const text = source(file);
        assert.match(text, /from '\.\/contract\.js'/, `${file} must import ./contract.js`);
        for (const re of patterns) assert.doesNotMatch(text, re, `${file} retypes a value of the contract (${re}): read it from contract.js`);
    });
}

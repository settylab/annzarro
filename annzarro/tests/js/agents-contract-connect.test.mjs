// The Connect text, the unlock dialog, the owner store and the api hold the server's words, header names and id patterns (design 0.10.0, one
// source, rows J12 and J13). Server owners: the pairing and unlock lifetimes are `annzarro/server/agent/pairing.py` (PAIRING_CODE_S) and
// `annzarro/server/agent/owner.py` (UNLOCK_KEY_S); the commands and the MCP path are `annzarro/server/agent/contract.py`; the header names are
// `annzarro/server/agent/owner.py` (OWNER_HEADER, INSTANCE_HEADER); the patterns are `annzarro/server/agent/shape.py`.
// api.js ID_SHAPE, KEY_SHAPE and CODE_SHAPE are the page's own lenient guards, not the server's patterns, so they are not compared.
// Run: `node --test annzarro/tests/js/agents-contract-connect.test.mjs`.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import { commands, headers, limits, patterns } from '../../../static/js/agents/contract.js';
import * as connect from '../../../static/js/agents/connect-prompt.js';
import * as owner from '../../../static/js/agents/owner.js';
import * as api from '../../../static/js/agents/api.js';
import { UNLOCK_WORDS, unlockProblem } from '../../../static/js/agents/unlock-dialog.js';

const minutes = (seconds) => `${seconds / 60} minute${seconds / 60 === 1 ? '' : 's'}`;
const INSTANCE = '3f9c21ab6d0e4c57a1b2c3d4e5f60718';
const PIN = 'ab'.repeat(32);
const facts = {
    desktop: false, loopbackBrowser: false, plainHttpBeyondLoopback: false,
    browserAddress: 'https://lab.example.org/annzarro', browserHostname: 'lab.example.org', browserPort: '', serverPort: 8765, prefix: '/annzarro',
    instance: INSTANCE, certSha256: null, machine: 'node01', inJob: false, publicUrl: null, reachNote: null, localConnect: true,
};
const text = (extra = {}) => connect.composePrompt({ facts: { ...facts, ...extra }, answers: { reach: 'yes' }, dataset: 'd.zarr', code: 'K7QF-2MXD-9HRT-W4PC', docsUrl: 'https://x.example/agents' }).text;

test('J13: the id patterns of the page are the contract\'s: change the page when the server changes a pattern', () => {
    assert.equal(connect.INSTANCE_SHAPE.source, new RegExp(patterns.instance).source, 'connect-prompt.js INSTANCE_SHAPE differs from patterns.instance');
    assert.equal(owner.INSTANCE_SHAPE.source, new RegExp(patterns.instance).source, 'owner.js INSTANCE_SHAPE differs from patterns.instance');
    assert.equal(connect.PIN_SHAPE.source, new RegExp(patterns.sha256).source, 'connect-prompt.js PIN_SHAPE differs from patterns.sha256');
});

test('J13: the header names of the page are the contract\'s', () => {
    assert.equal(owner.OWNER_HEADER, headers.owner, 'owner.js OWNER_HEADER differs from headers.owner');
    assert.equal(api.INSTANCE_HEADER, headers.instance, 'api.js INSTANCE_HEADER differs from headers.instance');
});

test('J12: the Connect text names the lifetime, the commands, the MCP path and the pair tool as the contract does', () => {
    const t = text();
    assert.ok(t.includes(`(valid ${minutes(limits.pairingCodeS)}, works once)`), 'connect-prompt.js: the pairing code lifetime differs from limits.pairingCodeS');
    assert.ok(t.includes(`${commands.connect} https://lab.example.org/annzarro --instance ${INSTANCE} --code-file`), 'connect-prompt.js: the connect command differs from commands.connect');
    assert.ok(t.includes(`${commands.check} https://lab.example.org/annzarro --instance ${INSTANCE}`), 'connect-prompt.js: the check command differs from commands.check');
    assert.ok(t.includes(`add https://lab.example.org/annzarro${commands.mcp} as an MCP server and call its tool ${commands.pairTool} with the code`),
        'connect-prompt.js: the MCP path or the pair tool differs from commands.mcp, commands.pairTool');
    assert.ok(text({ certSha256: PIN }).includes(`Certificate SHA-256: ${PIN}`));
});

test('J12: the unlock dialog names the command and the key lifetime as the contract does', () => {
    assert.equal(UNLOCK_WORDS.command, commands.unlock, 'unlock-dialog.js command differs from commands.unlock');
    assert.equal(unlockProblem({ status: 403 }),
        `That key did not work. A key works once and for ${minutes(limits.unlockKeyS)}: run “${commands.unlock}” again.`,
        'unlock-dialog.js differs from commands.unlock or limits.unlockKeyS');
});

test('the modules read the contract and do not retype its values', () => {
    const src = (f) => fs.readFileSync(new URL(`../../../static/js/agents/${f}`, import.meta.url), 'utf8');
    const retyped = {
        'connect-prompt.js': [/\{32\}|\{64\}/, /annzarro agent (connect|check)/, /valid 10 minutes/, /\/mcp\b/, /tool pair\b/],
        'unlock-dialog.js': [/annzarro agent unlock/, /\d+ minutes/],
        'owner.js': [/\{32\}/, /X-AnnZarro-Owner/],
        'api.js': [/X-AnnZarro-Instance/],
    };
    for (const [file, patternsOf] of Object.entries(retyped)) {
        // text of comments is not a value of the page: only code lines are read
        const code = src(file).split('\n').filter((l) => !/^\s*(\/\/|\*|\/\*)/.test(l)).join('\n');
        for (const p of patternsOf) assert.doesNotMatch(code, p, `${file} types ${p} again: read it from contract.js`);
    }
});

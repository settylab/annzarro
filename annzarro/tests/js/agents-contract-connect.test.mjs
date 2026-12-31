// The Connect text, the unlock dialog, the owner store and the api hold the server's words, header names and id patterns (design 0.10.0, one
// source, rows J12 and J13). Server owners: the pairing and unlock lifetimes are `annzarro/server/agent/pairing.py` (PAIRING_CODE_S) and
// `annzarro/server/agent/owner.py` (UNLOCK_KEY_S); the commands and the MCP path are `annzarro/server/agent/contract.py`; the header names are
// `annzarro/server/agent/owner.py` (OWNER_HEADER, INSTANCE_HEADER); the patterns are `annzarro/server/agent/shape.py`.
// api.js ID_SHAPE, KEY_SHAPE and CODE_SHAPE are the page's own lenient guards, not the server's patterns, so they are not compared.
// Run: `node --test annzarro/tests/js/agents-contract-connect.test.mjs`.
import assert from 'node:assert/strict';
import test from 'node:test';
import { commands, headers, limits, patterns } from '../../../static/js/agents/contract.js';
import { composePrompt } from '../../../static/js/agents/connect-prompt.js';
import * as owner from '../../../static/js/agents/owner.js';
import * as api from '../../../static/js/agents/api.js';
import { UNLOCK_WORDS, unlockProblem } from '../../../static/js/agents/unlock-dialog.js';

const minutes = (seconds) => `${seconds / 60} minute${seconds / 60 === 1 ? '' : 's'}`;

test('J13: the id patterns of the page are the contract\'s: change the page when the server changes a pattern', () => {
    assert.equal(owner.INSTANCE_SHAPE.source, new RegExp(patterns.instance).source, 'owner.js INSTANCE_SHAPE differs from patterns.instance');
});

test('J13: the header names of the page are the contract\'s', () => {
    assert.equal(owner.OWNER_HEADER, headers.owner, 'owner.js OWNER_HEADER differs from headers.owner');
    assert.equal(api.INSTANCE_HEADER, headers.instance, 'api.js INSTANCE_HEADER differs from headers.instance');
});

test('J12: the Connect text names the lifetime, the MCP path and the pair tool as the contract does', () => {
    const facts = { browserAddress: 'https://lab.example.org/annzarro', browserHostname: 'lab.example.org' };
    const text = composePrompt({ facts, dataset: 'd.zarr', code: 'K7QF-2MXD-9HRT-W4PC', docsUrl: 'https://x.example/agents' });
    assert.ok(text.includes(`(valid ${minutes(limits.pairingCodeS)}, works once)`), 'connect-prompt.js: the pairing code lifetime differs from limits.pairingCodeS');
    assert.ok(text.includes(`Add https://lab.example.org/annzarro${commands.mcp} as an MCP server and call its tool ${commands.pairTool} with the code`),
        'connect-prompt.js: the MCP path or the pair tool differs from commands.mcp, commands.pairTool');
});

test('the unlock dialog says that only an AnnZarro without sign-in locks pages, and which settings change it', () => {
    assert.equal(UNLOCK_WORDS.signIn, 'Pages are locked only because this AnnZarro has no sign-in. With sign-in nobody unlocks anything: you sign in, and your agents are yours.');
    assert.equal(UNLOCK_WORDS.settings, 'Whoever runs this AnnZarro can turn sign-in on, let every visitor connect agents without a key (agent.visitors), or make an unlock last longer (agent.owner_max_age_h, agent.owner_idle_h).');
});

test('J12: the unlock dialog names the command and the key lifetime as the contract does', () => {
    assert.equal(UNLOCK_WORDS.command, commands.unlock, 'unlock-dialog.js command differs from commands.unlock');
    assert.equal(unlockProblem({ status: 403 }),
        `That key did not work. A key works once, for ${minutes(limits.unlockKeyS)}, and not after a Lock: run “${commands.unlock}” again.`,
        'unlock-dialog.js differs from commands.unlock or limits.unlockKeyS');
});

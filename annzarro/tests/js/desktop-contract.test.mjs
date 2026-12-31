/**
 * The desktop app's agent constants are the contract's (static/js/agents/contract.json, generated from annzarro/server/agent).
 * Server owners: annzarro/agent/wire.py (handshake paths, MAC labels, field separator), annzarro/server/agent (the owner header, the
 * instance and sha256 patterns, stage.ROUTE and desktop.ROUTE for the document paths). A failure names the side to change: the
 * server's constant, then `python -m annzarro.server.agent.contract`; the app reads the contract, it never retypes it.
 *
 * Run:  node --test annzarro/tests/js/desktop-contract.test.mjs
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';

const require = createRequire(import.meta.url);
const ELECTRON = path.resolve(import.meta.dirname, '../../desktop/electron');
const logic = require(`${ELECTRON}/agents-logic.js`);
const contract = JSON.parse(fs.readFileSync(path.resolve(import.meta.dirname, '../../../static/js/agents/contract.json'), 'utf8'));
const { handshake } = contract;

test('the owner header is the contract\'s', () => {
    assert.equal(logic.HEADER, contract.headers.owner, 'agents-logic.js HEADER differs from headers.owner');
});

test('the API prefix and the document paths are the contract\'s', () => {
    assert.equal(logic.API, `${contract.api}/`, 'agents-logic.js API differs from api');
    assert.deepEqual(logic.DOCUMENTS, Object.values(contract.documents), 'agents-logic.js DOCUMENTS differ from documents');
});

test('the id patterns are the contract\'s', () => {
    assert.equal(logic.HEX32.source, contract.patterns.instance, 'agents-logic.js HEX32 differs from patterns.instance');
    assert.equal(logic.HEX64.source, contract.patterns.sha256, 'agents-logic.js HEX64 differs from patterns.sha256');
});

test('the handshake paths, labels and separator are the contract\'s', () => {
    assert.equal(logic.HELLO_PATH, handshake.localHello);
    assert.equal(logic.UNLOCK_PATH, handshake.localUnlock);
    assert.equal(logic.OWNER_PATH, handshake.owner);
    assert.equal(logic.FIELD_SEP, handshake.fieldSep);
    assert.equal(logic.LABEL_SERVER, handshake.labelServer);
    assert.equal(logic.LABEL_CLIENT, handshake.labelClient);
    assert.equal(logic.PURPOSE_UNLOCK, handshake.purposeUnlock);
});

test('agents-logic.js reads the contract (its values are held by agents-contract-scan.test.mjs)', () => {
    const source = fs.readFileSync(`${ELECTRON}/agents-logic.js`, 'utf8');
    assert.match(source, /require\('\.\/contract'\)/, 'agents-logic.js does not read ./contract');
});

test('agents-main.js reads the contract and agents-logic.js, and no longer types the API root, the lane document or the instance pattern', () => {
    const source = fs.readFileSync(`${ELECTRON}/agents-main.js`, 'utf8');
    assert.match(source, /require\('\.\/contract'\)/, 'agents-main.js does not read ./contract');
    assert.match(source, /logic\.API\b/, 'agents-main.js does not take the API root from agents-logic.js');
    assert.match(source, /logic\.HEX32\b/, 'agents-main.js does not take the instance pattern from agents-logic.js');
    assert.match(source, /contract\.documents\.lane\b/, 'agents-main.js does not take the lane document from the contract');
});

test('contract.js resolves to the contract', () => {
    assert.deepEqual(require(`${ELECTRON}/contract.js`), contract, 'contract.js reads another file than static/js/agents/contract.json');
});

test('the packaging ships the contract from its one source', () => {
    const files = JSON.parse(fs.readFileSync(`${ELECTRON}/package.json`, 'utf8')).build.files;
    assert.ok(files.includes('contract.js'), 'package.json build.files lacks contract.js');
    const entry = files.find((f) => typeof f === 'object' && (f.filter || []).includes('contract.json'));
    assert.ok(entry, 'package.json build.files has no from/to entry that ships contract.json');
    assert.ok(fs.existsSync(path.resolve(ELECTRON, entry.from, 'contract.json')), `build.files from ${entry.from} holds no contract.json`);
    assert.equal(path.posix.normalize(entry.to), '.', 'build.files to must place contract.json beside contract.js');
    assert.ok(!files.includes('contract.json'), 'the bare contract.json entry names a file the app directory does not hold');
});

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
    assert.deepEqual(logic.DOCUMENTS, contract.documents, 'agents-logic.js DOCUMENTS differ from documents');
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

test('agents-logic.js does not retype what the contract holds', () => {
    // comments may name the routes; only code is held
    const source = fs.readFileSync(`${ELECTRON}/agents-logic.js`, 'utf8').split('\n').filter((l) => !/^\s*(\/?\*|\/\/)/.test(l)).join('\n');
    const retyped = [/X-AnnZarro-Owner/, /\/api\/v1\/agent/, /\/agent\/(stage|lane)/, /\[0-9a-f\]\{(32|64)\}/, /local\/(hello|unlock)/,
        /'(server|client|unlock)'/, /'\\0'/];
    for (const re of retyped) assert.doesNotMatch(source, re, `agents-logic.js retypes ${re}: read it from ./contract`);
    assert.match(source, /require\('\.\/contract'\)/, 'agents-logic.js does not read ./contract');
});

test('contract.js resolves to the contract', () => {
    assert.deepEqual(require(`${ELECTRON}/contract.js`), contract, 'contract.js reads another file than static/js/agents/contract.json');
});

test('the packaging ships and copies the contract', () => {
    const files = JSON.parse(fs.readFileSync(`${ELECTRON}/package.json`, 'utf8')).build.files;
    for (const name of ['contract.js', 'contract.json']) assert.ok(files.includes(name), `package.json build.files lacks ${name}`);
    const build = fs.readFileSync(path.resolve(ELECTRON, '../scripts/electron_build.js'), 'utf8');
    assert.match(build, /copyFileSync\(contractSource/, 'electron_build.js does not copy the contract');
    assert.match(build, /"contract\.json"/, 'electron_build.js does not name contract.json');
    const ignore = fs.readFileSync(path.resolve(ELECTRON, '../../../.gitignore'), 'utf8');
    assert.ok(ignore.split('\n').includes('annzarro/desktop/electron/contract.json'), '.gitignore lacks the copy');
});

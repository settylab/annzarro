// The page's reading of the server's contract (design 0.10.0, one source, section 6): static/js/agents/contract.js over contract.json.
// Run: `node --test annzarro/tests/js/agents-contract.test.mjs`.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import { contract, wordsFor, refusal, fits, bodyOf, pattern, ms, enums, limits } from '../../../static/js/agents/contract.js';

const read = (rel) => JSON.parse(fs.readFileSync(new URL(rel, import.meta.url), 'utf8'));

test('the page holds the same validator as the server: every vector of agent_shape_vectors.json gets the same verdict', () => {
    const vectors = read('../data/agent_shape_vectors.json');
    let seen = 0;
    for (const [endpoint, rows] of Object.entries(vectors)) {
        for (const row of rows) {
            const [name, form] = endpoint.split('/');
            assert.equal(refusal(bodyOf(name, form), row.body), row.refusal, `${endpoint}: ${JSON.stringify(row.body).slice(0, 120)}`);
            seen += 1;
        }
    }
    assert.ok(seen > 100);
});

test('the vectors name exactly the routes of the contract that take a body', () => {
    const taking = Object.entries(contract.routes).flatMap(([name, route]) => (route.body ? [name] : Object.keys(route.forms || {}).map((form) => `${name}/${form}`))).sort();
    assert.deepEqual(Object.keys(read('../data/agent_shape_vectors.json')).sort(), taking);
});

test('wordsFor throws for a member the words lack and for a word with no member', () => {
    assert.deepEqual({ ...wordsFor(['a', 'b'], { a: 'x', b: 'y' }) }, { a: 'x', b: 'y' });
    assert.throws(() => wordsFor(['a', 'b'], { a: 'x' }), /missing b/);
    assert.throws(() => wordsFor(['a'], { a: 'x', c: 'z' }), /extra c/);
    assert.ok(Object.isFrozen(wordsFor(['a'], { a: 'x' })));
});

test('wordsFor holds the levels and the ways a proposal ends: a member the server adds fails the page, not the user', () => {
    assert.throws(() => wordsFor([...enums.levels, 'extra'], { ask: 'a', add: 'b', change: 'c' }), /missing extra/);
    assert.throws(() => wordsFor(enums.proposalEnded, { accepted: 'a' }), /missing declined/);
});

test('a pattern is read as the server reads it, and a limit in seconds becomes milliseconds', () => {
    assert.ok(pattern('page').test('0123456789abcdef') && !pattern('page').test('0123456789ABCDEF') && !pattern('page').test('0123456789abcde'));
    assert.equal(ms('levelRenewS'), limits.levelRenewS * 1000);
});

test('fits reads a property the way the server does: a bool is no integer, a null is a value, a string is counted in characters', () => {
    assert.equal(fits({ type: 'integer' }, true), false);
    assert.equal(fits({ type: ['object', 'null'] }, null), true);
    assert.equal(fits({ type: 'object' }, null), false);
    assert.equal(fits({ type: 'string', maxLength: 2 }, '😀😀'), true);
    assert.equal(fits({ type: 'number', minimum: 0 }, NaN), false);
    assert.equal(fits({}, { any: 1 }), true);
});

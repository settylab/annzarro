/**
 * The outputs of the rules (static/js/panels/schema/rules.js): the option `approx` of an output, and the table of output names that
 * Python reads (annzarro/tests/data/rule_output_names.json; annzarro/tests/agent/plotspec/test_rule_outputs.py holds the reference
 * functions to it). The table lists, for every rule that has a reference function, each output the server gives: its kind and whether it
 * is `approx`. Rewrite it with `UPDATE_VECTORS=1 node --test annzarro/tests/js/rule-outputs.test.mjs` after a deliberate change.
 *
 * Run:  node --test annzarro/tests/js/rule-outputs.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { quiet } from './panel-schema-lib.mjs';

const { RULES, out } = await quiet('panels/schema/rules.js');
const FILE = new URL('../data/rule_output_names.json', import.meta.url);

/** `{rule id: {reference, outputs: {name: {kind, approx?}}}}`: the server's outputs of every rule that has a reference function. */
function table() {
    const rows = {};
    for (const [id, r] of Object.entries(RULES)) {
        if (!r.reference) continue;
        const outputs = {};
        for (const [name, o] of Object.entries(r.outputs)) if (o.by === 'server') outputs[name] = { kind: o.kind, ...(o.approx ? { approx: true } : {}) };
        rows[id] = { reference: r.reference, outputs };
    }
    return rows;
}

test('the table of output names Python reads is what the registry declares', () => {
    const now = table();
    if (process.env.UPDATE_VECTORS) fs.writeFileSync(FILE, JSON.stringify(now, null, 1) + '\n');
    assert.deepEqual(JSON.parse(fs.readFileSync(FILE, 'utf8')), JSON.parse(JSON.stringify(now)));
});

test('approx: a per-cell output of the tolerance class says so, and no other kind may', () => {
    const o = out('cells:float32', { approx: true });
    assert.equal(o.approx, true);
    assert.equal(o.kind, 'cells:float32');
    assert.equal(o.by, 'server');
    assert.ok(Object.isFrozen(o));
    assert.equal('approx' in out('cells:float32'), false, 'an exact output carries no approx at all');
    assert.equal('approx' in out('cells:float32', { approx: false }), false);
    for (const kind of ['int', 'float64', 'float32', 'approx', 'text', 'grid', 'int[]', 'text[]', 'float64[]']) {
        assert.throws(() => out(kind, { approx: true }), /cells: kind can be approx/, `${kind} cannot be approx`);
    }
    assert.throws(() => out('cells:int64', { approx: 'yes' }), /approx.*true or false/);
});

test('the approx outputs are the score of zscore_mean and of control_adjusted, and no other', () => {
    const found = [];
    for (const [id, r] of Object.entries(RULES)) for (const [name, o] of Object.entries(r.outputs)) if (o.approx) found.push(`${id}.${name}`);
    assert.deepEqual(found, ['score.zscore_mean.score', 'score.control_adjusted.score']);
    for (const id of ['score.mean', 'score.sum', 'score.fraction_of_genes', 'score.fraction_of_total']) assert.equal(RULES[id].outputs.score.approx, undefined, id);
});

test('every score method has outputs of its own, and the one rule per method keeps its kinds', () => {
    for (const id of ['score.zscore_mean', 'score.mean', 'score.sum', 'score.control_adjusted', 'score.fraction_of_genes', 'score.fraction_of_total']) {
        assert.equal(RULES[id].outputs.score.kind, 'cells:float32', id);
        assert.equal(RULES[id].outputs.genes_found.kind, 'int', id);
    }
    assert.equal(RULES['score.control_adjusted'].outputs.controls_used.kind, 'int');
    assert.notEqual(RULES['score.mean'].outputs, RULES['score.sum'].outputs, 'each method owns its outputs object');
});

test('every page output says in `at` what of the window it came from, and no server output does', () => {
    for (const [id, r] of Object.entries(RULES)) for (const [name, o] of Object.entries(r.outputs)) {
        assert.equal(o.by === 'page', Array.isArray(o.at), `${id}.${name}`);
    }
});

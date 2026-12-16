/**
 * The recipe of the score request the page makes from a stored signature configuration (``normalizeRecipe`` then ``serverRecipe``), for a table of
 * hand-made configurations, written to annzarro/tests/data/signature_recipe_vectors.json. The Python evaluator
 * (annzarro/agent/plotspec/page_recipe.py) is a port of this cleaning; annzarro/tests/agent/plotspec/test_signature_recipe.py holds it to this file.
 * `refuse` marks a configuration the port does not derive (a stored `offered` or `layers`): Python refuses it where the caller names no method and layer.
 * Rewrite the file with `UPDATE_VECTORS=1 node --test annzarro/tests/js/signature-recipe.test.mjs` after a deliberate change.
 *
 * Run:  node --test annzarro/tests/js/signature-recipe.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const G = await import('../../../static/js/utils/gene-signature.js');
const FILE = new URL('../data/signature_recipe_vectors.json', import.meta.url);

const CASES = [
    { name: 'defaults', raw: { genes: ['b', 'a'] } },
    { name: 'both sides count as up', raw: { genes: ['a', 'b'], down: ['b', 'c'] } },
    { name: 'names cleaned', raw: { genes: ['b', '', 'a', 'a', 3, null], down: 'c' } },
    { name: 'unicode order', raw: { genes: ['\u{1F600}', 'Ａ', 'z'] } },
    { name: 'clip zero', raw: { genes: ['a'], clip: 0 } },
    { name: 'clip text', raw: { genes: ['a'], clip: 'abc' } },
    { name: 'clip null', raw: { genes: ['a'], clip: null } },
    { name: 'clip kept', raw: { genes: ['a'], clip: 2.5 } },
    { name: 'seed negative', raw: { genes: ['a'], seed: -1 } },
    { name: 'seed whole float', raw: { genes: ['a'], seed: 3.0 } },
    { name: 'seed fraction', raw: { genes: ['a'], seed: 3.5 } },
    { name: 'seed kept', raw: { genes: ['a'], seed: 7 } },
    { name: 'detect_above negative', raw: { genes: ['a'], detect_above: -0.5 } },
    { name: 'detect_above text', raw: { genes: ['a'], detect_above: 'x' } },
    { name: 'detect_above kept', raw: { genes: ['a'], detect_above: 0.25 } },
    { name: 'bins whole float', raw: { genes: ['a'], bins: 12.0 } },
    { name: 'bins fraction', raw: { genes: ['a'], bins: 3.5 } },
    { name: 'bins out of range', raw: { genes: ['a'], bins: 1 } },
    { name: 'bins too many', raw: { genes: ['a'], bins: 201 } },
    { name: 'controls out of range', raw: { genes: ['a'], controls: 0 } },
    { name: 'controls kept', raw: { genes: ['a'], controls: 1000 } },
    { name: 'down_weight unknown', raw: { genes: ['a'], down: ['b'], down_weight: 'both' } },
    { name: 'down_weight side', raw: { genes: ['a'], down: ['b'], down_weight: 'side' } },
    { name: 'input empty', raw: { genes: ['a'], input: '' } },
    { name: 'input counts', raw: { genes: ['a'], input: 'counts' } },
    { name: 'method named', raw: { genes: ['a'], method: 'control_adjusted' } },
    { name: 'method unknown', raw: { genes: ['a'], method: 'median' } },
    { name: 'method old id', raw: { genes: ['a'], method: 'detected' } },
    { name: 'method override', raw: { genes: ['a'], method: 'sum' }, method: 'mean', layer: 'counts' },
    { name: 'offered list', raw: { genes: ['a'], offered: ['sum', 'mean'] }, refuse: true },
    { name: 'layers list', raw: { genes: ['a'], layers: ['counts', 'X'] }, refuse: true },
    { name: 'offered list, caller names both', raw: { genes: ['a'], offered: ['sum'], layers: ['counts'] }, method: 'mean', layer: 'X' }
];

function made(c) {
    const recipe = { ...G.normalizeRecipe(c.raw).recipe };
    if (c.method) recipe.method = c.method;
    if (c.layer) recipe.input = c.layer;
    return G.serverRecipe(recipe);
}

test('what the page makes of a stored configuration is the vectors Python reads', () => {
    const now = CASES.map((c) => ({ ...c, recipe: made(c) }));
    if (process.env.UPDATE_VECTORS) fs.writeFileSync(FILE, JSON.stringify(now, null, 1) + '\n');
    assert.deepEqual(JSON.parse(fs.readFileSync(FILE, 'utf8')), JSON.parse(JSON.stringify(now)));
});

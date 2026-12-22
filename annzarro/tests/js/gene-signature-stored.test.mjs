/**
 * What a Gene Signature and a Gene Table store of their score options (SO-2): parameters, and the `method`/`input` pair
 * a consumer without a layer resolves through. A link still loads with every consumer on the layer it had; the reserved
 * `methods` field (custom methods, after 0.8.0) is kept as stored.
 *
 * Run:  node --test annzarro/tests/js/gene-signature-stored.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const G = await import('../../../static/js/utils/gene-signature.js');
const O = await import('../../../static/js/utils/signature-options.js');
const C = await import('../../../static/js/utils/score-column.js');

const here = path.dirname(fileURLToPath(import.meta.url));
const golden = (name) => JSON.parse(fs.readFileSync(path.join(here, '..', 'data', 'golden', `${name}.json`), 'utf8'));
const recipe = (raw) => G.normalizeRecipe(raw).recipe;

test('a golden signature link loads on its method and layer, and round-trips', () => {
    const raw = golden('gene_signature_stored');
    const r = recipe(raw);
    assert.equal(r.method, 'sum', 'the stored method');
    assert.equal(r.input, 'logged', 'the stored input');
    assert.equal(r.clip, 3, 'parameters kept');
    const stored = G.storedRecipe(r);
    assert.equal(stored.method, 'sum');
    assert.equal(stored.input, 'logged');
    const again = recipe(JSON.parse(JSON.stringify(stored)));
    assert.deepEqual(again, r, 'reloading the new link gives the same recipe');
    assert.equal(G.recipeHash(again), G.recipeHash(r), 'and the same score key');
});

test('a consumer of the golden link saved without a layer is pinned to the layer it read before', () => {
    const r = recipe(golden('gene_signature_stored'));
    const plot = { color: { type: 'gene-score', key: 'gene-signature-S', column: 'mean' },
        x: { type: 'gene-score', key: 'gene-signature-S', column: 'sum', layer: 'X' } };
    const inputOf = (id) => (id === 'gene-signature-S' ? recipe(JSON.parse(JSON.stringify(G.storedRecipe(r)))).input : null);
    assert.equal(C.pinScoreLayers(plot, inputOf, () => ''), true);
    assert.equal(plot.color.layer, 'logged', 'the layer the old link drew');
    assert.equal(plot.x.layer, 'X', 'a stored layer is never moved');
});

test('a golden gene table keeps its pair', () => {
    const o = O.writableOptions(golden('gene_table_score_options'));
    assert.equal(o.method, 'mean');
    assert.equal(o.input, 'counts');
    assert.equal(O.isDefaultParams(o), true, 'parameters at their defaults');
    // read back as the panel reads its options (score-source-panels.js optionsOf)
    const read = O.normalizeOptions(JSON.parse(JSON.stringify(o)));
    assert.equal(read.method, 'mean');
    assert.equal(read.input, 'counts');
});

test('the reserved methods field (custom methods, after 0.8.0) is kept as stored and never reaches the server', () => {
    const custom = [{ id: 'c1', name: 'Mean weighted by logFC', base: 'mean', params: {}, weight: { type: 'var', key: 'logfoldchanges' } }];
    const r = recipe({ genes: ['A'], methods: custom });
    assert.deepEqual(G.storedRecipe(r).methods, custom);
    assert.equal('methods' in G.serverRecipe(r), false);
    assert.equal(G.recipeHash(r), G.recipeHash(recipe({ genes: ['A'] })), 'not in the score key');
    assert.equal('methods' in G.storedRecipe(recipe({ genes: ['A'] })), false, 'absent unless stored');
    assert.deepEqual(O.writableOptions({ methods: custom }).methods, custom, 'a gene table keeps it too');
});

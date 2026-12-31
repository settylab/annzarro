/**
 * What the Cell-Gene Plot's normaliser and style make of a stored configuration, as a shared vector file for the evaluator of the plot
 * specification's numbers (annzarro/agent/plotspec/evaluators/cellgene.py `_scaling_of`, `_centre_of`, after the port of the normaliser): the scaling that survives
 * `normalizeCellGene` (a z Scale under z-score mean is deleted) and the Center `barSettings` hands the colour bar (`styleOf`: a stored Center on a
 * diverging map, 0 on a signed colour with no map picked, else none). Every value is written by the page's own code.
 * annzarro/tests/agent/plotspec/test_numbers_cellgene_page.py holds the port to annzarro/tests/data/cell_gene_settings_vectors.json.
 *
 * Rewrite the file after a deliberate change with `UPDATE_VECTORS=1 node --test annzarro/tests/js/cell-gene-settings-vectors.test.mjs`.
 * Level L3 (not in an L1 manifest).
 *
 * Run:  node --test annzarro/tests/js/cell-gene-settings-vectors.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const O = await import('../../../static/js/panels/cell-gene/options.js');
const { normalizeCellGene } = await import('../../../static/js/panels/cell-gene/sections.js');

const FILE = new URL('../data/cell_gene_settings_vectors.json', import.meta.url);

const STATS = ['mean', 'zscore_mean', 'mean_vs_rest', 'fraction_of_cells', 'pct_expressing'];          // pct_expressing: an old id
const MAPS = [undefined, 'Reds', 'RdBu', 'Picnic', 'Bluered', 'Viridis', 'NoSuchMap'];
const SCALES = [undefined, 'none', 'z_groups', 'z_pooled', 'var'];
const CENTERS = [undefined, 0.2];

function cases() {
    const out = [];
    for (const stat of STATS) for (const colorScale of MAPS) for (const scale of SCALES) for (const center of CENTERS) {
        out.push({ color: { stat, layer: 'X' }, ...(colorScale ? { colorScale } : {}), ...(scale ? { scale } : {}), ...(center !== undefined ? { center } : {}) });
    }
    return out;
}

function compute() {
    return {
        _comment: 'Written by annzarro/tests/js/cell-gene-settings-vectors.test.mjs from the page\'s own code; do not edit.',
        cases: cases().map((raw) => {
            const { config } = normalizeCellGene(raw);
            const bar = O.barSettings(config);
            return { config: raw, scale: config.scale === undefined ? 'none' : config.scale, center: bar.center === undefined ? null : bar.center };
        })
    };
}

test('the settings vectors are what the page computes', () => {
    const now = compute();
    if (process.env.UPDATE_VECTORS) fs.writeFileSync(FILE, JSON.stringify(now, null, 1) + '\n');
    assert.deepEqual(JSON.parse(fs.readFileSync(FILE, 'utf8')), JSON.parse(JSON.stringify(now)));
    assert.ok(now.cases.some((c) => c.center === 0) && now.cases.some((c) => c.center === 0.2) && now.cases.some((c) => c.center === null));
    assert.ok(now.cases.some((c) => c.config.scale === 'z_groups' && c.scale === 'none'), 'a z Scale is dropped under z-score mean');
});

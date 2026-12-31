/**
 * Hover labels honour hoverInfo and format numbers.
 *
 * hoverInfo was saved in every plot config and link but never read, and the
 * colour value came out raw (3.347795285435495e-8). Headless on view E the
 * 'In table' trace now reads "...<br>c: %{marker.color:.4~g}" plus
 * "highres_celltype: HSC" for each point.
 *
 * Run:  node --test annzarro/tests/js/hover-info.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.document = {
    createElement: () => ({ style: {}, classList: { add() {}, remove() {} }, appendChild() {}, setAttribute() {} }),
    getElementById: () => null, addEventListener() {}, dispatchEvent() {}, querySelectorAll: () => []
};
const restyles = [];
globalThis.Plotly = new Proxy({}, { get: (_, k) => k === 'restyle' ? (gd, u, i) => { restyles.push([u, i]); return Promise.resolve(); } : () => Promise.resolve() });
globalThis.fetch = async () => ({ ok: false, statusText: 'test' });

const { applyHoverInfo, formatHoverValue, hoverTemplateFor } =
    await import('../../../static/js/panels/plot-utilities/plot-make.js');
const { hoverSaysIt } = await import('../../../static/js/panels/plot-utilities/hover-template.js');

test('numbers get 4 significant digits, missing values NA', () => {
    assert.equal(formatHoverValue(3.347795285435495e-8), '3.348e-8');
    assert.equal(formatHoverValue(10.210302257599338), '10.21');
    assert.equal(formatHoverValue(42), '42');
    assert.equal(formatHoverValue(null), 'NA');
    assert.equal(formatHoverValue(NaN), 'NA');
    assert.equal(formatHoverValue('HSC'), 'HSC');
});

test('templates format x, y, z and colour; categorical traces name their category', () => {
    const num = hoverTemplateFor({ marker: { color: [1], colorscale: 'RdBu' } }, { z: null }, { colorType: 'numerical' });
    assert.match(num, /x: %\{x:\.4~g\}<br>y: %\{y:\.4~g\}<br>c: %\{marker\.color:\.4~g\}/);
    const cat = hoverTemplateFor({ name: 'HSC', marker: { color: '#f00' } }, { z: { key: 'z' } }, { colorType: 'categorical', hoverExtra: [{}] });
    assert.match(cat, /z: %\{z:\.4~g\}<br>HSC%\{hovertext\}/);
});

test('the hover label names its values as the axes and the colour are named', () => {
    const settings = { x: { type: 'obsm', key: 'X_umap', column: '0' }, y: { type: 'obsm', key: 'X_umap', column: '1' }, color: { type: 'obs', key: 'leiden' } };
    const num = hoverTemplateFor({ marker: { color: [1], colorscale: 'RdBu' } }, settings, { colorType: 'numerical' });
    assert.equal(num, '%{text}<br>obsm.X_umap.0: %{x:.4~g}<br>obsm.X_umap.1: %{y:.4~g}<br>leiden: %{marker.color:.4~g}<extra></extra>');
    const cat = hoverTemplateFor({ name: '0', marker: { color: '#f00' } }, settings, { colorType: 'categorical' });
    assert.match(cat, /<br>leiden: 0<extra><\/extra>$/);
});

test('hoverInfo columns become per-point hovertext, matched by name', async () => {
    restyles.length = 0;
    const gd = { data: [
        { name: 'Not in table', meta: 'az-grey', text: ['c2', 'c0'] },
        { name: 'z', text: ['c1'], marker: { color: [0.5], colorscale: 'RdBu' } },
        { name: 'Focused cell', meta: 'az-focus', text: ['c1'] }
    ] };
    const data = { entities: 'cells', cells: ['c0', 'c1', 'c2'], colorType: 'numerical',
        hoverExtra: [{ label: 'highres_celltype', values: ['HSC', 'GMP', null] }, { label: 'score', values: [1.23456, 2, 3e-9] }] };
    await applyHoverInfo(gd, data, { z: null });
    const [[update, indices]] = restyles;
    assert.deepEqual(indices, [0, 1], 'the focused-cell marker is left alone');
    assert.deepEqual(update.hovertext[0], ['<br>highres_celltype: NA<br>score: 3e-9', '<br>highres_celltype: HSC<br>score: 1.235']);
    assert.deepEqual(update.hovertext[1], ['<br>highres_celltype: GMP<br>score: 2']);
});

test('a hover column that an axis or the colour already says gets no second line', () => {
    const obs = (key, column = '') => ({ type: 'obs', key, column });
    const settings = { x: { type: 'obsm', key: 'X_umap', column: '0' }, y: obs('n'), z: null, color: obs('kind') };
    const cat = { name: 'HSC', marker: { color: '#f00' } };
    const num = { marker: { color: [1], colorscale: 'RdBu' } };
    assert.equal(hoverSaysIt(obs('n'), settings, cat, {}), true);                                  // on an axis
    assert.equal(hoverSaysIt({ type: 'obsm', key: 'X_umap', column: '1' }, settings, cat, {}), false);   // another column of it
    assert.equal(hoverSaysIt(obs('kind'), settings, cat, { colorType: 'categorical' }), true);     // the colour's line
    assert.equal(hoverSaysIt(obs('kind'), settings, num, { colorType: 'numerical' }), true);
    assert.equal(hoverSaysIt(obs('kind'), settings, num, { colorLog: true }), false);              // log10 is another value
    assert.equal(hoverSaysIt(obs('kind'), settings, { name: 'Not in table', meta: 'az-grey', marker: {} }, { colorType: 'categorical' }), false);
    assert.equal(hoverSaysIt(obs('other'), settings, cat, { colorType: 'categorical' }), false);
});

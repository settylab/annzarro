/**
 * The background of an exported image (utils/export-background.js, design-next/transparent-export.md): an opaque paper unless asked
 * otherwise, a transparent layout, the background rects of an SVG, and the colour helpers.
 *
 * Run:  node --test annzarro/tests/js/export-background.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const B = await import('../../../static/js/utils/export-background.js');

test('colourAlpha reads rgba, hsla, transparent and hex with alpha; everything else is opaque', () => {
    assert.equal(B.colourAlpha('rgba(0,0,0,0)'), 0);
    assert.equal(B.colourAlpha('rgba(0, 0, 0, 0.5)'), 0.5);
    assert.equal(B.colourAlpha('hsla(10, 50%, 50%, 0)'), 0);
    assert.equal(B.colourAlpha('transparent'), 0);
    assert.equal(B.colourAlpha('#ffffff00'), 0);
    assert.equal(B.colourAlpha('#fff0'), 0);
    assert.equal(B.colourAlpha('#ffffffff'), 1);
    for (const opaque of ['#fff', '#1e1e1e', 'rgb(1,2,3)', 'rgba(1,2,3,1)', 'white', 'nonsense', undefined, null, 5]) assert.equal(B.colourAlpha(opaque), 1, String(opaque));
});

test('opaquePaper paints a paper with alpha below 1 and leaves an opaque or unset paper as the same object', () => {
    const clear = { paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: '#fff', width: 5 };
    assert.deepEqual(B.opaquePaper(clear, '#1e1e1e'), { paper_bgcolor: '#1e1e1e', plot_bgcolor: '#fff', width: 5 });
    assert.equal(clear.paper_bgcolor, 'rgba(0,0,0,0)', 'the input is not changed');
    const opaque = { paper_bgcolor: '#ffffff' };
    assert.equal(B.opaquePaper(opaque, '#000'), opaque);
    const unset = { width: 1 };
    assert.equal(B.opaquePaper(unset, '#000'), unset);
    assert.equal(B.opaquePaper(null, '#000'), null);
});

test('transparentLayout makes paper, plot, every scene and every legend transparent, and nothing else; the input is not changed', () => {
    const layout = {
        paper_bgcolor: '#fff', plot_bgcolor: '#eee', width: 400,
        scene: { bgcolor: '#111', xaxis: { backgroundcolor: '#222', showbackground: true } }, scene2: { camera: {} },
        legend: { bgcolor: '#fff', x: 1 }, legend2: { y: 2 }, annotations: [{ text: 'a', bgcolor: '#abc' }], xaxis: { gridcolor: '#ddd' }
    };
    const before = JSON.stringify(layout);
    const out = B.transparentLayout(layout);
    assert.equal(JSON.stringify(layout), before);
    assert.deepEqual([out.paper_bgcolor, out.plot_bgcolor], [B.TRANSPARENT, B.TRANSPARENT]);
    assert.equal(out.scene.bgcolor, B.TRANSPARENT);
    assert.equal(out.scene2.bgcolor, B.TRANSPARENT);
    assert.equal(out.scene.xaxis.backgroundcolor, '#222', 'the scene axes\' own backdrop stays');
    assert.equal(out.legend.bgcolor, B.TRANSPARENT);
    assert.equal(out.legend2.bgcolor, B.TRANSPARENT);
    assert.deepEqual(out.annotations, layout.annotations);
    assert.deepEqual(out.xaxis, layout.xaxis);
    assert.equal(out.width, 400);
    assert.equal(out.legend3, undefined, 'a legend that is not there is not made');
});

test('hasScene finds scene and sceneN', () => {
    assert.equal(B.hasScene({ scene: {} }), true);
    assert.equal(B.hasScene({ scene3: {} }), true);
    assert.equal(B.hasScene({ xaxis: {}, scenery: {} }), false);
    assert.equal(B.hasScene(null), false);
});

test('isLightColour: light text colours are above the line, dark and unreadable ones are not', () => {
    for (const c of ['#ffffff', '#eee', 'rgb(240,240,240)', '#e8e8e8']) assert.equal(B.isLightColour(c), true, c);
    for (const c of ['#000', '#222222', 'rgb(30,30,30)', '#808080', 'blue', undefined]) assert.equal(B.isLightColour(c), false, String(c));
});

// stripBackgroundRects reads and writes SVG with the page's DOMParser: it is tested in the browser (test_export_transparent.py)

// ---- the option's plumbing: the keys, the settings, the schemas

const { exportOptions, STYLE_KEYS, applyPreset, pickStyle } = await import('../../../static/js/panels/plot-utilities/plot-options.js');
const { exportSettings } = await import('../../../static/js/panels/plot-utilities/plot-style.js');
const { fieldOf, writeField, readField, resolveStyle } = await import('./helpers/plot-figures.mjs');
await import('../../../static/js/panels/plot-utilities/aesthetics-kinds.js');

test('exportOptions and exportSettings carry transparent: on unless the panel says false', () => {
    for (const on of [{}, { exportTransparent: true }, { exportTransparent: 'yes' }, null, undefined]) {
        assert.equal(exportOptions(on).transparent, true, JSON.stringify(on));
    }
    assert.equal('transparent' in exportOptions({ exportTransparent: false }), false);
    assert.equal(exportSettings({ exportTransparent: false }).exportTransparent, false);
    assert.equal(exportSettings({}).exportTransparent, true);
    // the other options are as they were
    assert.deepEqual(exportOptions({ exportTransparent: false }), { width: 1200, height: 800, scale: 2 });
});

test('the option travels with the look and a preset leaves it alone', () => {
    assert.ok(STYLE_KEYS.includes('exportTransparent'));
    const settings = { exportTransparent: false, showGrid: true };
    applyPreset(settings, 'publication', pickStyle({}));
    assert.equal(settings.exportTransparent, false);
});

for (const kind of ['cell-plot', 'gene-plot', 'cell-gene', 'cell-count']) {
    test(`${kind}: Transparent background is an Export check box, on by default, stored only when unticked`, () => {
        const field = fieldOf(kind, 'exportTransparent');
        assert.ok(field, 'the field exists');
        assert.equal(field.section, 'export');
        assert.equal(field.type, 'check');
        assert.equal(field.label, 'Transparent background');
        assert.equal(field.help, 'For PNG, WebP and SVG. JPEG has no transparency.');
        assert.equal(readField({}, field, kind), true, 'an untouched panel reads on');
        assert.equal(resolveStyle({}, kind).exportTransparent !== false, true);
        const off = writeField({}, field, false, kind);
        assert.equal(readField(off, field, kind), false);
        assert.equal(resolveStyle(off, kind).exportTransparent, false, 'an explicit off is kept');
        const on = writeField(off, field, true, kind);
        assert.equal(JSON.stringify(on), '{}', 'ticked again: nothing stored, no key left over');
        assert.equal(JSON.stringify(writeField({}, field, true, kind)), '{}');
    });
}

test('orderRootAttributes: the root element\'s attributes are in one fixed order, values untouched, the rest of the file as it was', async () => {
    const { orderRootAttributes } = await import('../../../static/js/utils/export-background.js');
    const a = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" class="main-svg" width="1200" height="800" style="" viewBox="0 0 1200 800"><defs id="x"/></svg>';
    const b = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" class="main-svg" width="1200" height="800" viewBox="0 0 1200 800" style=""><defs id="x"/></svg>';
    assert.equal(orderRootAttributes(a), orderRootAttributes(b));
    assert.equal(orderRootAttributes(b), '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1200" height="800" style="" viewBox="0 0 1200 800" class="main-svg"><defs id="x"/></svg>');
    assert.equal(orderRootAttributes('<g a="1"><svg b="2"/></g>'), '<g a="1"><svg b="2"/></g>', 'only the root');
    assert.equal(orderRootAttributes('not svg'), 'not svg');
});

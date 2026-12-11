/**
 * The image of a panel, decided once for the Export button and the headless export (utils/panel-image.js).
 *
 * Run:  node --test annzarro/tests/js/panel-image.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { imageOptions, panelImage, EXPORT_ADVICE } = await import('../../../static/js/utils/panel-image.js');

const PANEL = { width: 1200, height: 800, scale: 2, transparent: true };

test('the panel\'s own settings are the options when nothing overrides them', () => {
    assert.deepEqual(imageOptions(PANEL, 'png'), PANEL);
    assert.deepEqual(imageOptions(PANEL, 'png', null), PANEL);
    assert.deepEqual(imageOptions(PANEL, 'webp', {}), PANEL);
});

test('an SVG has scale 1 whatever the panel or the caller asks, and keeps its size', () => {
    assert.deepEqual(imageOptions(PANEL, 'svg'), { width: 1200, height: 800, scale: 1, transparent: true, glRatio: 2 });
    assert.equal(imageOptions(PANEL, 'svg', { scale: 3 }).scale, 1);
    assert.equal(imageOptions(PANEL, 'svg', { scale: 3 }).glRatio, 3, 'its WebGL layers are drawn at the Scale chosen');
    assert.equal(imageOptions(PANEL, 'png').glRatio, undefined);
    assert.equal(imageOptions(PANEL, 'svg', { width: 900 }).width, 900);
});

test('overrides replace size and scale; junk is ignored', () => {
    assert.deepEqual(imageOptions(PANEL, 'png', { width: 900, height: 600, scale: 1 }), { width: 900, height: 600, scale: 1, transparent: true });
    assert.deepEqual(imageOptions(PANEL, 'png', { width: 0, height: -5, scale: NaN }), PANEL);
    assert.deepEqual(imageOptions(PANEL, 'png', { width: '900' }), PANEL);
});

test('the transparent rule: on by the panel, off by an override, on by an override; the input is not changed', () => {
    const opaque = { width: 1200, height: 800, scale: 2 };
    assert.equal('transparent' in imageOptions(PANEL, 'png', { transparent: false }), false);
    assert.equal(imageOptions(opaque, 'png', { transparent: true }).transparent, true);
    assert.equal('transparent' in imageOptions(opaque, 'png'), false);
    assert.equal(PANEL.transparent, true);
    assert.deepEqual(opaque, { width: 1200, height: 800, scale: 2 });
});

const small = { _pointCount: 1000, data: [], __isLarge: false };

test('a full image is checked, made with the resolved options, and its value comes back', async () => {
    let seen = null;
    const r = await panelImage(small, 'svg', { options: PANEL, overrides: { width: 800 }, panel: 'p1', make: async (o) => { seen = o; return 'IMAGE'; } });
    assert.deepEqual(r, { value: 'IMAGE' });
    assert.deepEqual(seen, { width: 800, height: 800, scale: 1, transparent: true, glRatio: 2 });
});

test('an image "as shown" is not memory-checked, even for a size nobody could draw', async () => {
    const huge = { ...PANEL, width: 1e7, height: 1e7, scale: 50 };
    const r = await panelImage(small, 'png', { options: huge, how: 'shown', panel: 'p1', make: async () => 'SHOT' });
    assert.deepEqual(r, { value: 'SHOT' });
});

test('a refusal by the memory check comes back with the app\'s sentence, and nothing is drawn', async () => {
    let drawn = false;
    const huge = { ...PANEL, width: 1e7, height: 1e7, scale: 50 };
    const r = await panelImage(small, 'png', { options: huge, panel: 'p1', make: async () => { drawn = true; return 'IMAGE'; } });
    assert.equal(drawn, false);
    assert.ok(r.refused, 'refused');
    assert.equal(r.refused.check.verdict, 'block');
    assert.ok(r.refused.text.endsWith(EXPORT_ADVICE), r.refused.text);
    assert.equal(r.value, undefined);
});

test('an error of make is passed on, not turned into a refusal', async () => {
    await assert.rejects(panelImage(small, 'png', { options: PANEL, panel: 'p1', make: async () => { throw new Error('boom'); } }), /boom/);
});
